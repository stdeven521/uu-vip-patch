#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
UU远程 (GameViewer) Windows VIP 补丁工具 — 多版本锚点式 (4.49.0.6162 / 4.52.0.7792 / 4.53.0.8416)
====================================================================================
来源: 从 uu.exe (UU远程补丁4.5) 提取的 4 处补丁点重新实现, 升级为锚点自动定位。

用法:
  python uu_vip_patch.py                 # 双击=交互菜单
  python uu_vip_patch.py --path "C:\\...\\GameViewer.exe"
  python uu_vip_patch.py --restore       # 从 .bak 还原
  python uu_vip_patch.py --check         # 只体检不修改

原理 (4 处补丁, 每处 7 字节):
  1) display_status_vip   mov [rcx],dil / [rcx+8],dil -> mov [rcx],1 / [rcx+8],1 (VIP=1)
  2) member_type          同上 (第二处授权构造点)
  3) decision_block_lower je blocked -> jmp mov eax,2 (等级映射恒返回最高等级2)
  4) decision_gate        je(非VIP跳转) -> nop nop (总闸门恒走VIP)

锚点 = 16 字节上下文 + 原始 7 字节; 全文件必须唯一命中; 0/多命中都中止不盲写。
支持版本(按大小/锚点自动识别): 4.49.0.6162 (79,647,736 B) / 4.52.0.7792 (81,245,176 B) / 4.53.0.8416 (81,293,304 B)
"""

import argparse
import ctypes
import hashlib
import os
import shutil
import sys


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """以管理员权限重新启动自身 (通过 ShellExecute 'runas')。"""
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, " ".join(sys.argv[1:])
    else:
        exe, params = sys.executable, f'"{sys.argv[0]}" ' + " ".join(sys.argv[1:])
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    if ret <= 32:
        print("[!] 需要管理员权限: 请右键'以管理员身份运行', 或在管理员终端里执行")
        sys.exit(9)
    sys.exit(0)  # 提权重启后本进程退出


# ---------------------------------------------------------------------------
# 补丁定义 (锚点式: 跨版本自动定位, 无需硬编码偏移)
# 锚点 = 上下文(16B) + 原始字节(7B); 目标字节在锚点末尾 len(orig) 处
# ---------------------------------------------------------------------------
KNOWN_VERSIONS = {
    79647736: "4.49.0.6162",
    81245176: "4.52.0.7792",
    81293304: "4.53.0.8416",
}

PATCHES = [
    ("display_status_vip",
     "574881ec40010000488bd933ff89781040883940887908",
     "40883940887908",
     "c60101c6410801",
     "授权状态构造A: [rcx]=1, [rcx+8]=1 (VIP标志位)"),
    ("member_type",
     "574881ec40010000488bd933ff89780840883940887908",
     "40883940887908",
     "c60101c6410801",
     "授权状态构造B: [rcx]=1, [rcx+8]=1 (VIP标志位)"),
    ("decision_block_lower",
     "81ec400100008bd933ff89780883f9ff0f84a000000085",
     "0f84a000000085",
     "e9bf0000009085",
     "会员等级映射: 无条件跳 mov eax,2 (最高等级)"),
    ("decision_gate",
     "899c2470010000899c2484010000381974153859087407",
     "74153859087407",
     "90903859087407",
     "授权总闸门: 删除'非VIP跳转'"),
]


def _find_all(data, needle):
    out, pos = [], 0
    while True:
        q = data.find(needle, pos)
        if q < 0:
            return out
        out.append(q)
        pos = q + 1


def scan(data):
    """锚点定位. 返回 (todo, done, version_tag)
    todo: [(name, off, patch_bytes, desc)]; done: int;
    任一锚点 0/多命中或字节异常 -> SystemExit."""
    size = len(data)
    vtag = KNOWN_VERSIONS.get(size, "unknown-version")
    todo, done = [], 0
    for name, anchor_h, orig_h, patch_h, desc in PATCHES:
        anchor = bytes.fromhex(anchor_h)
        orig = bytes.fromhex(orig_h)
        patch = bytes.fromhex(patch_h)
        hits = _find_all(data, anchor)
        if len(hits) == 1:
            tgt = hits[0] + len(anchor) - len(orig)
            todo.append((name, tgt, patch, desc))
            continue
        if len(hits) > 1:
            raise SystemExit(f"[!] {name}: 锚点不唯一({len(hits)}处), 中止")
        # 可能已是补丁态: 把锚点尾部 orig 替换为 patch 再找
        anchor_p = anchor[:-len(orig)] + patch
        hits2 = _find_all(data, anchor_p)
        if len(hits2) == 1:
            done += 1
            continue
        raise SystemExit(f"[!] {name}: 锚点未命中 —— 版本不受支持, 需重新适配")
    return todo, done, vtag


def find_gameviewer():
    """自动查找 GameViewer.exe 安装路径。"""
    candidates = [
        r"C:\Program Files\Netease\GameViewer\bin\GameViewer.exe",
        r"C:\Program Files (x86)\Netease\GameViewer\bin\GameViewer.exe",
    ]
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


def interactive_menu():
    """双击运行时的交互菜单。"""
    while True:
        print()
        print("=" * 62)
        print("  UU远程 GameViewer VIP 补丁工具 (Windows, 多版本)")
        print("=" * 62)
        print("  [1] 打补丁        [2] 还原原始文件")
        print("  [3] 只体检        [0] 退出")
        try:
            choice = input("  请选择: ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if choice == "0":
            return
        if choice in ("1", "2", "3"):
            extra = ["--restore"] if choice == "2" else (["--check"] if choice == "3" else [])
            try:
                run(extra, interactive=True)
            except SystemExit:
                pass
            print()
            try:
                input("  按回车返回菜单...")
            except (EOFError, KeyboardInterrupt):
                return


def main():
    if len(sys.argv) == 1:
        interactive_menu()
        return
    run()


def run(argv=None, interactive=False):
    if argv is None:
        argv = sys.argv[1:]
    ap = argparse.ArgumentParser(description="UU远程 GameViewer VIP 补丁工具 (Windows 多版本)")
    ap.add_argument("--path", help="GameViewer.exe 完整路径 (默认自动查找)")
    ap.add_argument("--restore", action="store_true", help="从 .bak 还原原始文件")
    ap.add_argument("--check", action="store_true", help="只体检, 不修改文件")
    args = ap.parse_args(argv)

    print("=" * 62)
    print("UU远程 GameViewer VIP 补丁工具 (Windows, 锚点式多版本)")
    print("=" * 62)

    path = args.path or find_gameviewer()
    if not path:
        print("[!] 找不到 GameViewer.exe, 请用 --path 指定完整路径")
        sys.exit(1)
    print(f"目标: {path}")

    data = bytearray(open(path, "rb").read())
    size = len(data)
    vtag = KNOWN_VERSIONS.get(size, "unknown-version")
    print(f"文件大小: {size:,} B  ({'匹配版本 ' + vtag if vtag != 'unknown-version' else '未知大小, 将按锚点定位'})")

    def ensure_writable():
        """只有在需要写入时才检查管理员权限 (只读的 --check 不需要)。"""
        try:
            with open(path, "r+b"):
                return True
        except PermissionError:
            pass
        if is_admin():
            return True
        print("\n[i] 文件所在目录需要管理员权限 (Program Files)")
        if interactive:
            print("[i] 请右键本程序 -> '以管理员身份运行' 后再操作")
            return False
        print("[i] 正在请求提权 (会弹出 UAC 确认对话框, 请点'是')...")
        relaunch_as_admin()  # 不返回
        return True

    # ---- 还原模式 ----
    if args.restore:
        bak = path + ".bak"
        if not os.path.isfile(bak):
            print(f"[!] 找不到备份 {bak}")
            sys.exit(3)
        if not ensure_writable():
            return
        shutil.copy2(bak, path)
        print(f"[OK] 已还原原始文件 (来源: {bak})")
        return

    # ---- 体检 ----
    todo, done, vtag = scan(bytes(data))
    print("\n=== 补丁状态 ===")
    todo_names = {t[0] for t in todo}
    for name, anchor_h, orig_h, patch_h, desc in PATCHES:
        if name in todo_names:
            print(f"[待补丁] {name:<20} {desc}")
        else:
            print(f"[已补丁] {name:<20} {desc}")
    print(f"统计: 已补丁 {done} 处 / 待补丁 {len(todo)} 处")

    if args.check:
        if not todo:
            print("\n全部补丁已生效。")
        return
    if not todo:
        print("\n全部补丁已生效, 无需操作 (用 --restore 可还原)")
        return

    # ---- 写入补丁 ----
    if not ensure_writable():
        return
    bak = path + ".bak"
    if not os.path.isfile(bak):
        shutil.copy2(path, bak)
        print(f"\n[OK] 原始文件已备份 -> {bak}")
    else:
        print(f"\n[i] 备份已存在: {bak} (不覆盖)")

    for name, off, patch, _ in todo:
        data[off:off + len(patch)] = patch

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

    # 回读校验
    todo2, done2, _ = scan(open(path, "rb").read())
    if not todo2 and done2 == len(PATCHES):
        print(f"[OK] 校验通过: {len(PATCHES)}/{len(PATCHES)} 补丁点已生效")
    else:
        print("[!] 校验异常: 还有", [t[0] for t in todo2], "未生效")
        sys.exit(5)


if __name__ == "__main__":
    main()
