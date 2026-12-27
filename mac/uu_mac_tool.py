#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
UU远程 macOS 会员一键工具 (4.49.1 / 4.51.0 / 4.53.0, Apple Silicon)
===========================================================
一个脚本搞定: 打补丁 -> ad-hoc 重签名 -> 清隔离属性。

在 Mac 上用法 (唯一需要跑的命令):
    sudo python3 uu_mac_tool.py
    # -> 自动体检 5 处补丁点, 显示状态, 确认后一次性完成:
    #    补丁 -> 重签名 -> 清隔离

其他:
    python3 uu_mac_tool.py --check     # 只体检
    python3 uu_mac_tool.py --restore   # 从 .orig 还原 + 重签名
    python3 uu_mac_tool.py <路径>      # 指定其它位置的主二进制

原理: 通配符锚点(自动适配版本搬家, adrp/bl 立即数用??通配)在 arm64 切片
定位 5 处补丁点, 必须唯一命中才写入; 打完自动回读校验。仅依赖 macOS 自带
python3/codesign/xattr, 无需 pip。

补丁语义 (详见 MAC_PATCH_REPORT.md):
    1 授权校验函数入口 -> ret (短路)
    2 会员类型双2判定 cset -> mov 0
    3/4 状态结构体 isVip 恒写 1 (两处构造点)
    5 isVip=1 + 画质等级字节 0xFE (最高档, 对应4K/144帧)

依赖: 仅 macOS 自带 python3 + codesign/xattr, 无需 pip 安装任何东西。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

FAT_MAGIC = b'\xca\xfe\xba\xbe'
CPU_ARM64 = 0x0100000C
DEFAULT_BIN = '/Applications/UURemote.app/Contents/MacOS/UURemote'

PATCHES = [
    ("vip_check_stub_ret",
     "fc6fbaa9fa6701a9f85f02a9f65703a9f44f04a9fd7b05a9fd430191ffc300d1f60300aa"
     "????????????????886a683868120036000080d2", 0,
     "fc6fbaa9fa6701a9f85f02a9f65703a9",
     "c0035fd61f2003d51f2003d51f2003d5"),
    ("member_type_cset_false",
     "bf0a00f1241b42fafb179f1a", 8, "fb179f1a", "1b008052"),
    ("isvip_set1_a",
     "0201d03c7c0200397b060039a88355b8682200b8a8c35578", 4,
     "7c0200397b060039a88355b8682200b8",
     "3c0080527c0200397b0600391f2003d5"),
    ("isvip_set1_b",
     "0b0150b8f3020039f8060039a80352b8e82200b8a8435278", 4,
     "f3020039f8060039a80352b8e82200b8",
     "33008052f3020039f80600391f2003d5"),
    ("isvip_and_quality",
     "21038052090100390105003917d500a916e101a919cd02a914e10039", 4,
     "090100390105003917d500a916e101a919cd02a914e10039",
     "290080520901003901050039c91f805209e100391f2003d5"),
]


def arm64_slice(data):
    if data[:4] != FAT_MAGIC:
        if struct.unpack('<I', data[4:8])[0] == CPU_ARM64:
            return (0, len(data))
        raise SystemExit('[!] 目标不是 arm64 Mach-O (Intel Mac 不支持此补丁)')
    n = struct.unpack('>I', data[4:8])[0]
    for i in range(n):
        o = 8 + i * 20
        if struct.unpack('>I', data[o:o + 4])[0] == CPU_ARM64:
            return (struct.unpack('>I', data[o + 8:o + 12])[0],
                    struct.unpack('>I', data[o + 12:o + 16])[0])
    raise SystemExit('[!] fat 里没有 arm64 切片')


def hexpat(s):
    b = s.replace(' ', '')
    return [None if b[i:i + 2] == '??' else int(b[i:i + 2], 16)
            for i in range(0, len(b), 2)]


def find_unique(data, lo, hi, pattern):
    hits, n = [], len(pattern)
    ff = next(i for i, x in enumerate(pattern) if x is not None)
    pos = lo
    while True:
        q = data.find(bytes([pattern[ff]]), pos, hi)
        if q < 0:
            return hits
        q -= ff
        if q < lo:
            pos = pos + 1
            continue
        if all(pattern[i] is None or data[q + i] == pattern[i] for i in range(n)):
            hits.append(q)
            if len(hits) > 1:
                return hits
            pos = q + 1
        else:
            pos = q + 1


def scan(data, base, end):
    """返回 (todo, done, errors)"""
    todo, done = [], 0
    for name, pat, tgt_off, orig_h, patched_h in PATCHES:
        ob, pb = bytes.fromhex(orig_h), bytes.fromhex(patched_h)
        hits = find_unique(data, base, end, hexpat(pat))
        if len(hits) == 1:
            off = hits[0] + tgt_off
            cur = bytes(data[off:off + len(ob)])
            if cur == ob:
                todo.append((name, off, pb))
            elif cur == pb:
                done += 1
            else:
                raise SystemExit(f'[!] {name}: 目标字节异常 {cur.hex()}')
        elif len(hits) > 1:
            raise SystemExit(f'[!] {name}: 锚点不唯一({len(hits)}处), 中止')
        else:
            pn = pat.replace(' ', '')
            if orig_h in pn:
                h2 = find_unique(data, base, end, hexpat(pn.replace(orig_h, patched_h)))
                if len(h2) == 1:
                    done += 1
                    continue
            raise SystemExit(f'[!] {name}: 锚点未命中 —— 版本不受支持, 需重新适配')
    return todo, done


def run(cmd):
    print('  $', ' '.join(cmd))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        print(f'  [skip] 命令不存在: {cmd[0]} (Mac 上才会执行)')
        return False
    if r.returncode != 0:
        print(r.stdout.strip())
        print(r.stderr.strip())
    return r.returncode == 0


def do_check(t, data, base, end):
    todo, done = scan(data, base, end)
    print('\n=== 体检 ===')
    pn = {n: (o, pb) for n, o, pb in todo}
    for name, *_ in PATCHES:
        if name in pn:
            print(f'[ 待补丁 ] {name}')
        else:
            print(f'[ 已补丁 ] {name}')
    print(f'统计: 已补丁 {done} / 待补丁 {len(todo)}')
    return todo, done


def main():
    ap = argparse.ArgumentParser(description='UU远程 macOS 会员一键工具')
    ap.add_argument('target', nargs='?', default=DEFAULT_BIN,
                    help=f'UURemote 主二进制 (默认 {DEFAULT_BIN})')
    ap.add_argument('--check', action='store_true', help='只体检')
    ap.add_argument('--restore', action='store_true', help='还原并重签名')
    ap.add_argument('--yes', action='store_true', help='免确认')
    args = ap.parse_args()
    t = args.target

    if not os.path.isfile(t):
        sys.exit(f'[!] 找不到 {t}\n    请先安装官方 pkg (official/ 目录), 或用参数指定路径')

    # ---- 还原 ----
    if args.restore:
        bak = t + '.orig'
        if not os.path.isfile(bak):
            sys.exit(f'[!] 无备份 {bak}')
        shutil.copy2(bak, t)
        print(f'[OK] 已还原: {t}')
        app = os.path.dirname(os.path.dirname(os.path.dirname(t)))
        run(['codesign', '-f', '-s', '-', t])
        if os.path.basename(app).endswith('.app'):
            run(['xattr', '-dr', 'com.apple.quarantine', app])
        return

    data = bytearray(open(t, 'rb').read())
    base, size = arm64_slice(bytes(data))
    print(f'目标: {t}\narm64 切片: {base:#x} + {size:#x}')
    todo, done = do_check(t, data, base, base + size)

    if args.check:
        return
    if not todo:
        print('\n全部补丁已生效。如需重做: --restore 后再跑。')
        return

    if not args.yes:
        try:
            if input('\n确认打补丁? [Y/n] ').strip().lower() == 'n':
                return
        except EOFError:
            pass

    # 1) 备份 + 写补丁
    if not os.path.isfile(t + '.orig'):
        shutil.copy2(t, t + '.orig')
        print(f'[OK] 已备份 {t}.orig')
    for name, off, pb in todo:
        data[off:off + len(pb)] = pb
        print(f'[PATCH] {name} @ {off:#x}')
    tmp = t + '.patching'
    with open(tmp, 'wb') as f:
        f.write(bytes(data))
    os.replace(tmp, t)

    # 2) 回读校验
    chk = open(t, 'rb').read()
    for name, off, pb in todo:
        assert chk[off:off + len(pb)] == pb, name
    print(f'[OK] 补丁写入并校验通过 ({len(todo)} 处)')

    # 3) 重签名 (arm64 必须)
    print('\n=== 重签名 (ad-hoc) ===')
    if sys.platform == 'darwin':
        if not run(['codesign', '-f', '-s', '-', '--timestamp=none', t]):
            sys.exit('[!] codesign 失败')
        # 整包再签一遍兜底 (对 app 内其它资源无害)
        app = os.path.dirname(os.path.dirname(os.path.dirname(t)))
        if os.path.basename(app).endswith('.app'):
            run(['codesign', '--force', '--deep', '-s', '-', app])
    else:
        print('  [skip] 非 macOS 环境, codesign/xattr 跳过 (补丁已写入)')
        app = ''

    # 4) 清隔离
    print('\n=== 清除隔离属性 ===')
    if os.path.basename(app).endswith('.app'):
        run(['xattr', '-dr', 'com.apple.quarantine', app])
    else:
        run(['xattr', '-dr', 'com.apple.quarantine', t])

    print('\n==========================')
    print('[✓] 完成! 打开 UU远程, VIP 与高清画质已解锁。')
    print('    (左上角红色横幅/会员卡空白属正常; 自动更新后需重跑本工具)')


if __name__ == '__main__':
    main()
