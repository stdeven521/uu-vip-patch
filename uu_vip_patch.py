#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
UU远程 (GameViewer) VIP 补丁工具 v2
支持版本:
  4.49.0.6162  (大小 79,647,736)   内置偏移表
  4.51.0.7252  (大小 80,210,936)   内置偏移表
  其它版本    自动按特征字节搜索重新定位补丁点 (v2 新增)

用法:
  python uu_vip_patch.py                 # 自动查找并打补丁
  python uu_vip_patch.py --path "C:\\...\\GameViewer.exe"
  python uu_vip_patch.py --restore       # 从 .bak 还原
  python uu_vip_patch.py --check         # 只体检不修改

原理 (4 处补丁):
  1) 授权状态构造 A: mov [rcx],dil / mov [rcx+8],dil -> mov [rcx],1 / mov [rcx+8],1 (VIP=1)
  2) 授权状态构造 B: 同上                                                          (VIP=1)
  3) 会员等级映射:   je blocked -> jmp mov eax,2                                   (等级恒最高)
  4) 授权总闸门:     je 跳过VIP -> nop; nop                                        (恒走VIP)
"""

import argparse
import ctypes
import hashlib
import os
import re
import shutil
import sys

TARGET_FILE = "GameViewer.exe"


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """以管理员权限重新启动自身 (通过 ShellExecute 'runas')。"""
    params = " ".join(f'"{a}"' if " " in a else a for a in sys.argv[1:])
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, f'"{sys.argv[0]}" {params}', None, 1)
    if ret <= 32:
        print("[!] 需要管理员权限: 请右键'以管理员身份运行', 或在管理员终端里执行")
        sys.exit(9)
    sys.exit(0)  # 提权重启后本进程退出


# ---------------------------------------------------------------------------
# 补丁点定义
# ---------------------------------------------------------------------------
VIPFLAG_ORIG = bytes.fromhex("40883940887908")   # mov [rcx],dil; mov [rcx+8],dil
VIPFLAG_NEW = bytes.fromhex("C60101C6410801")    # mov byte [rcx],1; mov byte [rcx+8],1
LEVELMAP_ORIG = bytes.fromhex("0F84A0000000")    # je blocked (rel32 = +0xA0)
GATE_ORIG = bytes.fromhex("7415")                # je short +0x15 (跳过VIP)
GATE_NEW = bytes.fromhex("9090")                 # nop; nop

PATCH_DESC = {
    "vipflag_a": "授权状态构造A: [rcx]=1, [rcx+8]=1 (VIP标志位)",
    "vipflag_b": "授权状态构造B: [rcx]=1, [rcx+8]=1 (VIP标志位)",
    "level_map": "会员等级映射: 无条件跳 mov eax,2 (最高等级)",
    "gate": "授权总闸门: 删除'非VIP跳转'",
}
PATCH_ORDER = ("vipflag_a", "vipflag_b", "level_map", "gate")

# 已验证的版本布局: 文件大小 -> {补丁点名: 文件偏移}
OFFSETS_BY_SIZE = {
    79647736: {  # 4.49.0.6162
        "vipflag_a": 0xD17C7F,
        "vipflag_b": 0xD1816F,
        "level_map": 0x934531,
        "gate": 0xD1831B,
    },
    80210936: {  # 4.51.0.7252
        "vipflag_a": 0xD2ACAF,
        "vipflag_b": 0xD2B19F,
        "level_map": 0x93B9F1,
        "gate": 0xD2B34B,
    },
}
SIZES_BY_VER = {79647736: "4.49.0.6162", 80210936: "4.51.0.7252"}

JE_REL = 0xA0           # je blocked 的 rel32 距离 (已知版本)
BLOCKED_TO_EAX2 = 0x1E  # blocked 段之后到 mov eax,2 的距离 (4.49/4.51 相同)
EAX2 = b"\xB8\x02\x00\x00\x00"   # mov eax,2 (最高等级)
EAXM1 = b"\xB8\xFF\xFF\xFF\xFF"  # mov eax,-1 (blocked 返回值)

# 特征搜索模式 (v2): 用上下文精确定位, 避免误匹配
RE_A_ORIG = re.compile(rb"\x89\x78\x10\x40\x88\x39\x40\x88\x79\x08")
RE_A_PATCHED = re.compile(rb"\x89\x78\x10\xC6\x01\x01\xC6\x41\x08\x01")
RE_B_ORIG = re.compile(rb"\x89\x78\x08\x40\x88\x39\x40\x88\x79\x08")
RE_B_PATCHED = re.compile(rb"\x89\x78\x08\xC6\x01\x01\xC6\x41\x08\x01")
RE_GATE_ORIG = re.compile(rb"\x74\x15\x38\x59\x08\x74\x07")
RE_GATE_PATCHED = re.compile(rb"\x90\x90\x38\x59\x08\x74\x07")


def find_gameviewer():
    """自动查找 GameViewer.exe 安装路径。"""
    candidates = [
        r"C:\Program Files\Netease\GameViewer\bin\GameViewer.exe",
        r"C:\Program Files (x86)\Netease\GameViewer\bin\GameViewer.exe",
    ]
    # 从注册表 App Paths / 卸载项 找
    try:
        import winreg
        for hive, key in [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\GameViewer.exe"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\GameViewer"),
        ]:
            try:
                with winreg.OpenKey(hive, key) as k:
                    val, _ = winreg.QueryValueEx(k, "")
                    if val and os.path.isfile(val):
                        candidates.insert(0, val)
            except OSError:
                pass
    except ImportError:
        pass
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _slice(data, off, n):
    return bytes(data[off:off + n])


def level_map_new_bytes(data, off):
    """校验未补丁的 level_map 点 (off 处 je +0xA0 -> mov eax,-1, +0x1E 处 mov eax,2)。
    合法则返回补丁字节 E9 disp32 90, 否则 None。"""
    if _slice(data, off, 6) != LEVELMAP_ORIG:
        return None
    blocked = off + 6 + JE_REL
    if _slice(data, blocked, 5) != EAXM1:
        return None
    eax2 = blocked + BLOCKED_TO_EAX2
    if _slice(data, eax2, 5) != EAX2:
        return None
    disp = eax2 - (off + 5)
    return b"\xE9" + disp.to_bytes(4, "little", signed=True) + b"\x90"


def level_map_patched_ok(data, off):
    """校验已补丁的 level_map 点: E9 disp32 90 且跳转目标为 mov eax,2。"""
    if off + 6 > len(data) or data[off] != 0xE9 or data[off + 5] != 0x90:
        return False
    disp = int.from_bytes(_slice(data, off + 1, 4), "little", signed=True)
    return _slice(data, off + 5 + disp, 5) == EAX2


def gate_patched_ok(data, off):
    """校验已补丁的 gate 点: 9090 且后续上下文符合原 je 点结构。"""
    return _slice(data, off, 8) == GATE_NEW + bytes.fromhex("38590874")


def scan_locate(data):
    """特征搜索定位 4 个补丁点 (用于未知版本)。
    返回 (offsets, errors)。"""
    offsets, errors = {}, []

    for name, re_o, re_p in (("vipflag_a", RE_A_ORIG, RE_A_PATCHED),
                             ("vipflag_b", RE_B_ORIG, RE_B_PATCHED)):
        mo, mp = list(re_o.finditer(data)), list(re_p.finditer(data))
        if len(mo) == 1 and not mp:
            offsets[name] = mo[0].start() + 3
        elif len(mp) == 1 and not mo:
            offsets[name] = mp[0].start() + 3
        else:
            errors.append(f"{name}: 特征匹配 原{len(mo)}/补丁{len(mp)}, 无法唯一定位")

    # level_map: 链式校验 (je -> mov eax,-1 -> +0x1E mov eax,2), 全文件应唯一
    c_o = [m.start() for m in re.finditer(re.escape(LEVELMAP_ORIG), data)
           if level_map_new_bytes(data, m.start()) is not None]
    c_p = [m.start() for m in re.finditer(b"\xE9", data)
           if level_map_patched_ok(data, m.start())]
    if len(c_o) == 1 and not c_p:
        offsets["level_map"] = c_o[0]
    elif len(c_p) == 1 and not c_o:
        offsets["level_map"] = c_p[0]
    else:
        errors.append(f"level_map: 特征匹配 原{len(c_o)}/补丁{len(c_p)}, 无法唯一定位")

    go, gp = list(RE_GATE_ORIG.finditer(data)), list(RE_GATE_PATCHED.finditer(data))
    if len(go) == 1 and not gp:
        offsets["gate"] = go[0].start()
    elif len(gp) == 1 and not go:
        offsets["gate"] = gp[0].start()
    else:
        errors.append(f"gate: 特征匹配 原{len(go)}/补丁{len(gp)}, 无法唯一定位")

    return offsets, errors


def locate_all(data):
    """统一定位: 优先文件大小查表, 否则特征搜索。
    返回 (offsets, source)。source: 'table'|'scan'。失败直接 sys.exit。"""
    size = len(data)
    if size in OFFSETS_BY_SIZE:
        return OFFSETS_BY_SIZE[size], "table"
    print("\n[i] 文件大小不在已知版本表, 尝试特征搜索定位补丁点...")
    offsets, errors = scan_locate(data)
    if errors:
        print("[!] 特征搜索失败:")
        for e in errors:
            print("    -", e)
        print("[!] 该版本补丁点结构可能已变化, 放弃修改")
        sys.exit(4)
    print("[OK] 特征搜索成功, 已定位全部 4 个补丁点")
    return offsets, "scan"


def judge(data, name, off):
    """判定补丁点状态: 'orig' | 'patched' | 'mismatch'。"""
    if name in ("vipflag_a", "vipflag_b"):
        cur = _slice(data, off, 7)
        if cur == VIPFLAG_ORIG:
            return "orig"
        if cur == VIPFLAG_NEW:
            return "patched"
        return "mismatch"
    if name == "gate":
        cur = _slice(data, off, 2)
        if cur == GATE_ORIG:
            return "orig"
        if cur == GATE_NEW and gate_patched_ok(data, off):
            return "patched"
        return "mismatch"
    # level_map
    if level_map_new_bytes(data, off) is not None:
        return "orig"
    if level_map_patched_ok(data, off):
        return "patched"
    return "mismatch"


def apply_patch(data, name, off):
    """写入单个补丁点。返回 True 成功。"""
    if name in ("vipflag_a", "vipflag_b"):
        data[off:off + 7] = VIPFLAG_NEW
        return True
    if name == "gate":
        data[off:off + 2] = GATE_NEW
        return True
    new = level_map_new_bytes(data, off)
    if new is None:
        return False
    data[off:off + 6] = new
    return True


def main():
    ap = argparse.ArgumentParser(description="UU远程 GameViewer VIP 补丁工具 v2")
    ap.add_argument("--path", help="GameViewer.exe 完整路径 (默认自动查找)")
    ap.add_argument("--restore", action="store_true", help="从 .bak 还原原始文件")
    ap.add_argument("--check", action="store_true", help="只体检, 不修改文件")
    args = ap.parse_args()

    print("=" * 62)
    print("UU远程 GameViewer VIP 补丁工具 v2")
    print("内置支持: " + ", ".join(sorted(SIZES_BY_VER.values())) + " (其余版本自动特征搜索)")
    print("=" * 62)

    # 定位目标
    path = args.path or find_gameviewer()
    if not path:
        print("[!] 找不到 GameViewer.exe, 请用 --path 指定完整路径")
        sys.exit(1)
    print(f"目标: {path}")
    size = os.path.getsize(path)
    print(f"版本: {SIZES_BY_VER.get(size, f'未知 (大小 {size})')}")

    data = bytearray(open(path, "rb").read())
    offsets, source = locate_all(data)

    # 文件所在目录受保护时需要管理员权限
    writable = True
    try:
        with open(path, "r+b"):
            pass
    except PermissionError:
        writable = False
    if not writable and not is_admin():
        print("\n[i] 文件所在目录需要管理员权限, 正在请求提权...")
        relaunch_as_admin()

    # ---- 还原模式 ----
    if args.restore:
        bak = path + ".bak"
        if not os.path.isfile(bak):
            print(f"[!] 找不到备份 {bak}")
            sys.exit(3)
        shutil.copy2(bak, path)
        print(f"[OK] 已还原原始文件 (来源: {bak})")
        return

    # ---- 体检: 逐点判定状态 ----
    states = {name: judge(data, name, offsets[name]) for name in PATCH_ORDER}
    print("\n=== 补丁状态 ===" + (" (特征搜索定位)" if source == "scan" else ""))
    n_ok = n_done = n_bad = 0
    for name in PATCH_ORDER:
        st = states[name]
        tag = {"orig": "待补丁", "patched": "已补丁", "mismatch": "不匹配"}[st]
        print(f"[{tag}] {name:<12} @{hex(offsets[name])}   {PATCH_DESC[name]}")
        if st == "orig":
            n_ok += 1
        elif st == "patched":
            n_done += 1
        else:
            n_bad += 1
    print(f"统计: 已补丁 {n_done} 处 / 待补丁 {n_ok} 处 / 不匹配 {n_bad} 处")

    if n_bad:
        print("\n[!] 存在不匹配的补丁点 (版本不符或文件已改), 放弃修改")
        sys.exit(4)

    if args.check or n_done == len(PATCH_ORDER):
        if n_done == len(PATCH_ORDER):
            print("\n全部补丁已生效, 无需操作 (用 --restore 可还原)")
        return

    # ---- 写入补丁 ----
    bak = path + ".bak"
    if not os.path.isfile(bak):
        shutil.copy2(path, bak)
        print(f"\n[OK] 原始文件已备份 -> {bak}")
    else:
        print(f"\n[i] 备份已存在: {bak} (不覆盖)")

    for name in PATCH_ORDER:
        if states[name] == "orig":
            if not apply_patch(data, name, offsets[name]):
                print(f"[!] {name}: 写入失败")
                sys.exit(5)
    tmp = path + ".patching"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except PermissionError:
        if os.path.isfile(tmp):
            os.remove(tmp)
        print("[!] 写入被拒绝: GameViewer 可能正在运行, 请先退出 UU远程 (托盘图标右键退出) 再试")
        sys.exit(6)
    print(f"[OK] 补丁完成: {path}")
    print(f"     SHA-256 (patched): {sha256(path)}")

    # 校验
    data2 = open(path, "rb").read()
    bad = [n for n in PATCH_ORDER if judge(data2, n, offsets[n]) != "patched"]
    if not bad:
        print("[OK] 校验通过: 4/4 补丁点已生效")
    else:
        print("[!] 校验异常, 未生效补丁点:", bad)
        sys.exit(5)


if __name__ == "__main__":
    main()
