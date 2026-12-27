#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
UU远程 macOS 会员补丁应用器 (支持 4.49.1 / 4.51.0 / 4.53.0, arm64)
==========================================================
给官方原版 UURemote 主二进制打 5 处补丁, 与 manjunhong 解锁版逐字节一致。

定位方式: 通配符锚点(固定字节 + ?? 通配 adrp/bl 立即数), 全切片必须唯一命中,
任何一处 0 命中或多命中都会中止, 不会盲写。

用法 (在 Mac 上):
  python3 apply_patch_mac.py /Applications/UURemote.app/Contents/MacOS/UURemote
  python3 apply_patch_mac.py <路径> --check     # 只体检
  python3 apply_patch_mac.py <路径> --restore   # 从 .orig 还原

打完补丁必须重签名 (arm64 不重签会闪退):
  codesign -f -s - /Applications/UURemote.app/Contents/MacOS/UURemote
  xattr -dr com.apple.quarantine /Applications/UURemote.app

补丁语义:
  1 vip_check_stub_ret      授权校验函数入口 -> ret (整体短路)
  2 member_type_cset_false  会员类型双2判定 cset -> mov 0 (恒 false)
  3 isvip_set1_a            会员状态结构体A: isVip=1, 屏蔽服务器等级写入
  4 isvip_set1_b            会员状态结构体B: 同上
  5 isvip_and_quality       状态结构体C: isVip=1 + 画质等级字节(+0x38)=0xFE(最高档)
"""
import argparse, os, shutil, struct, sys

FAT_MAGIC = b'\xca\xfe\xba\xbe'
CPU_ARM64 = 0x0100000C

# (名称, 锚点hex(??=通配), 补丁目标相对锚点偏移, 原始块, 补丁块)
PATCHES = [
    ("vip_check_stub_ret",
     "fc6fbaa9fa6701a9f85f02a9f65703a9f44f04a9fd7b05a9fd430191ffc300d1f60300aa"
     "????????????????886a683868120036000080d2",
     0,
     "fc6fbaa9fa6701a9f85f02a9f65703a9",
     "c0035fd61f2003d51f2003d51f2003d5"),
    ("member_type_cset_false",
     "bf0a00f1241b42fafb179f1a",
     8,
     "fb179f1a",
     "1b008052"),
    ("isvip_set1_a",
     "0201d03c7c0200397b060039a88355b8682200b8a8c35578",
     4,
     "7c0200397b060039a88355b8682200b8",
     "3c0080527c0200397b0600391f2003d5"),
    ("isvip_set1_b",
     "0b0150b8f3020039f8060039a80352b8e82200b8a8435278",
     4,
     "f3020039f8060039a80352b8e82200b8",
     "33008052f3020039f80600391f2003d5"),
    ("isvip_and_quality",
     "21038052090100390105003917d500a916e101a919cd02a914e10039",
     4,
     "090100390105003917d500a916e101a919cd02a914e10039",
     "290080520901003901050039c91f805209e100391f2003d5"),
]

def arm64_slice(data):
    if data[:4] != FAT_MAGIC:
        if struct.unpack('<I', data[4:8])[0] == CPU_ARM64:
            return (0, len(data))
        raise SystemExit('[!] thin Mach-O 非 arm64')
    n = struct.unpack('>I', data[4:8])[0]
    for i in range(n):
        o = 8 + i*20
        if struct.unpack('>I', data[o:o+4])[0] == CPU_ARM64:
            return (struct.unpack('>I', data[o+8:o+12])[0],
                    struct.unpack('>I', data[o+12:o+16])[0])
    raise SystemExit('[!] fat 无 arm64 切片')

def hexpat(s):
    b = s.replace(' ', '')
    return [None if b[i:i+2] == '??' else int(b[i:i+2], 16) for i in range(0, len(b), 2)]

def find_unique(data, lo, hi, pattern):
    hits, n = [], len(pattern)
    ff = next(i for i, x in enumerate(pattern) if x is not None)
    pos = lo
    while True:
        q = data.find(bytes([pattern[ff]]), pos, hi)
        if q < 0:
            break
        q -= ff
        if q < lo:
            pos = lo if pos <= q else pos + 1
            continue
        if all(pattern[i] is None or data[q+i] == pattern[i] for i in range(n)):
            hits.append(q)
            if len(hits) > 1:
                return hits
            pos = q + 1
        else:
            pos = q + 1
    return hits

def main():
    ap = argparse.ArgumentParser(description='UU远程 macOS 会员补丁 (4.49.1/4.51.0, arm64)')
    ap.add_argument('target', help='UURemote 主二进制 (Contents/MacOS/UURemote)')
    ap.add_argument('--check', action='store_true', help='只体检不修改')
    ap.add_argument('--restore', action='store_true', help='从 .orig 还原')
    args = ap.parse_args()
    t = args.target

    if args.restore:
        if os.path.isfile(t + '.orig'):
            shutil.copy2(t + '.orig', t)
            print(f'[OK] 已还原 {t}')
        else:
            sys.exit(f'[!] 无备份 {t}.orig')
        return

    data = bytearray(open(t, 'rb').read())
    base, size = arm64_slice(bytes(data))
    end = base + size
    print(f'arm64 切片: 文件 {base:#x} + {size:#x}')

    todo, done = [], 0
    print('\n=== 体检 ===')
    for name, pat, tgt_off, orig_h, patched_h in PATCHES:
        obytes = bytes.fromhex(orig_h)
        pbytes = bytes.fromhex(patched_h)
        # 锚点中原始块所在段 (补丁后原始块变补丁块, 长度一致, 构造补丁态锚点)
        pat_norm = pat.replace(' ', '')
        orig_seq = orig_h
        patched_seq = patched_h
        hits = find_unique(bytes(data), base, end, hexpat(pat))
        if len(hits) == 1:
            off = hits[0] + tgt_off
            cur = bytes(data[off:off+len(obytes)])
            if cur == obytes:
                todo.append((name, off, pbytes))
                print(f'[ 待补丁 ] {name:<26} @ {off:#x}')
            elif cur == pbytes:
                done += 1
                print(f'[ 已补丁 ] {name:<26} @ {off:#x}')
            else:
                sys.exit(f'[!] {name}: 锚点命中但目标字节异常 {cur.hex()}')
            continue
        if len(hits) > 1:
            sys.exit(f'[!] {name}: 锚点命中多处, 无法唯一定位')
        # 未命中 -> 试补丁态锚点 (把锚点里的原始块替换成补丁块)
        if orig_seq in pat_norm:
            p_hits = find_unique(bytes(data), base, end,
                                 hexpat(pat_norm.replace(orig_seq, patched_seq)))
            if len(p_hits) == 1:
                done += 1
                print(f'[ 已补丁 ] {name:<26} @ {p_hits[0]+tgt_off:#x}')
                continue
        sys.exit(f'[!] {name}: 锚点未命中 —— 版本不受支持, 需重新适配')

    if not todo:
        print(f'\n全部 {done}/5 已生效, 无需修改。')
        return
    if args.check:
        print(f'\n--check: 待补丁 {len(todo)} 处 / 已补丁 {done} 处')
        return

    shutil.copy2(t, t + '.orig')
    print(f'\n[OK] 已备份 {t}.orig')
    for name, off, pbytes in todo:
        data[off:off+len(pbytes)] = pbytes
        print(f'[PATCH] {name} @ {off:#x}')
    tmp = t + '.patching'
    with open(tmp, 'wb') as f:
        f.write(bytes(data))
    os.replace(tmp, t)

    chk = open(t, 'rb').read()
    for name, off, pbytes in todo:
        assert chk[off:off+len(pbytes)] == pbytes, name
    print(f'\n[OK] 补丁完成并回读校验通过: 本次 {len(todo)} 处 (此前已生效 {done} 处)')
    print('  必须重签名, 否则 arm64 闪退:')
    print(f'    codesign -f -s - "{t}"')
    app = os.path.dirname(os.path.dirname(os.path.dirname(t)))
    if os.path.basename(app).endswith('.app'):
        print(f'    xattr -dr com.apple.quarantine "{app}"')

if __name__ == '__main__':
    main()
