# UU远程 macOS 4.49.1 会员补丁 — 逆向分析报告

- **补丁包**: `UU远程4.49.1（MAC版）会员解锁高清画质.pkg`（作者 manjunhong，2026-12-02 制作，NodeLoc 论坛流传）
- **对比基准**: 官方原版 `https://a56.gdl.netease.com/uuyc_4.49.1_nochannel.pkg`（93.5MB）
- **方法**: xar → cpio 提取双版本 app，全文件哈希定位差异文件 → Mach-O 段级字节 diff → capstone 反汇编还原语义

## 结论一览

官方原版 vs 补丁版：**只有主二进制 `Contents/MacOS/UURemote` 的 arm64 切片被改了 5 处代码**（其余 16 个差异文件全部是重签名导致的 CodeDirectory/CodeResources 变化）。x86_64 切片 **0 处代码补丁** —— 这就是"仅支持 Apple Silicon、Intel 不支持"的原因（Intel 上补丁不生效）。

作者改完后用自签证书 **"UU Patch Signer"**（2026-12-02）全量重签名，postinstall 仅执行 `xattr -dr com.apple.quarantine` 清除隔离属性。无卡密、无网络验证、无守护进程 —— 比 Windows 版 uu.exe 简单粗暴得多：整个 app 直接替换安装。

## arm64 五处补丁（VA 基于 0x100000000）

### 1. `0x100156374` — 函数整体 stub 为 ret
```
官方: stp x28,x27,[sp,#-0x60]!  ; 正常函数序言(保存6个寄存器+栈帧)
补丁: ret + 3×nop
```
某个授权/校验函数被整个短路（被指针表间接调用）。返回默认零值 = 放行。

### 2. `0x1002340bc` — 会员判定强制 false
```
官方: cset w27, eq    ; w27 = (x21==2 && x25==2), 判断会员类型是否双2
补丁: mov w27, #0     ; 恒 0
```
配合上下文 `bl stub` + 后续分支：这是"非会员限制"判定的取反，强制走无限制路径。

### 3/4. `0x1006bc5f4` 与 `0x1006bd19c` — 会员状态结构体字段恒置 1
```
官方: strb w28, [x19]          ; [obj+0] = 服务器返回的 VIP 布尔
补丁: mov w28, #1; strb w28    ; 恒写 1
（0x6bd19c 同型, 另一处构造点）
```
与 Windows 版 `display_status_vip / member_type` 完全同思路：授权状态结构体第一个字节（isVip）写死为 1。

### 5. `0x100dc4d5c` — VIP 位 + 画质等级
```
官方: strb w9,[x8] ... ldur w8,[x29,#-0xa8]; stur w8,[x19,#2]
补丁: mov w9,#1; strb w9,[x8]              ; isVip=1
      ... mov w9,#0xfe; strb w9,[x8,#0x38] ; 偏移0x38字节 = 0xFE(254)
```
除 isVip=1 外，把结构体 +0x38 处的画质/等级字节直接写 **0xFE** —— 对应 pkg 名里的"解锁高清画质"（4K144/真彩等最高档枚举）。

## 复现方式（给原版打同款补丁）

| # | arm64 文件偏移 | 原始字节 | 补丁字节 |
|---|---|---|---|
| 1 | 0x156374 | fc6fbaa9fa6701a9f85f02a9f65703a9 | c0035fd61f2003d51f2003d51f2003d5 |
| 2 | 0x2340bc | fb179f1a | 1b008052 |
| 3 | 0x6bc5f4 | 7c020039 | 3c008052 (后随原指令) |
| 4 | 0x6bd19c | f3020039 | 33008052 |
| 5 | 0xdc4d5c | 090100390105003917d500a916e101a919cd02a914e10039 | 290080520901003901050039c91f805209e100391f2003d5 |

注意：偏移是 cpio 内文件的偏移（= Mach-O fat 内 arm64 切片起点 0x1d10000 + 段内偏移）。打完补丁**必须重签名**（`codesign -f -s -`，ad-hoc 即可），否则 arm64 强制签名校验会直接闪退。

## 与 Windows 版补丁对比

| | Windows (uu.exe) | macOS (pkg) |
|---|---|---|
| 授权方式 | 卡密+网络验证（106.53.146.23:9008） | 无验证，一次性替换安装 |
| 补丁目标 | GameViewer.exe 4.49.0.6162 | UURemote.app 4.49.1 |
| 实现 | 运行时工具 + 文件改写 | 整个 app 预打补丁打包 |
| 补丁手法 | 4 处（mov/je→jmp/nop） | 5 处（同套路：stub 函数+VIP位恒1+画质枚举） |
| 反检测 | 需保活验证 | 仅清 quarantine |

思路完全一致：把"是否会员"布尔和"会员等级"字段在构造点直接写死。

---

## 追加：4.51.0 适配（2026-12-18）

官方 4.51.0（build 642）主二进制实测：**5 处补丁点逻辑完全未变**，仅地址搬家。
通配符锚点（`??` 屏蔽 adrp/bl 立即数）在两版上均唯一命中。

| 补丁点 | 4.49.1 (arm64 切片内) | 4.51.0 (arm64 切片内) |
|---|---|---|
| vip_check_stub_ret | 0x156374 | 0x15b1dc |
| member_type_cset_false | 0x2340bc | 0x1fc50d8 |
| isvip_set1_a | 0x6bc5f4 | 0x24785dc |
| isvip_set1_b | 0x6bd19c | 0x2479184 |
| isvip_and_quality | 0xdc4d5c | 0x2ba4678 |

（注意：member_type 锚点为 `cmp x21,#2 / ccmp x25,#2 / cset w27,eq` 指令序列，跨版本唯一）

`apply_patch_mac.py` 已同时支持两版：脚本按锚点自动定位，打完自动回读校验，重复运行幂等（识别"已补丁"态）。
官方 4.51.0 pkg 直链：`https://a56.gdl.netease.com/uuyc_4.51.0_nochannel.pkg`

---

## 追加：4.53.0 适配（2026-12-27）

官方最新版 **4.53.0**（`uuyc_4.53.0_nochannel.pkg`, 96MB）主二进制提取后实测：
**5 处补丁逻辑完全未变，仅地址搬家**，通配锚点在 4.53.0 上全部唯一命中。
（arm64 切片：fat 起点 0x1de4000, 大小 0x1c33d60；主二进制 60,915,040 字节）

| 补丁点 | 4.49.1 | 4.51.0 | 4.53.0（切片内） | 4.53.0 文件偏移 |
|---|---|---|---|---|
| vip_check_stub_ret | 0x156374 | 0x15b1dc | **0x162904** | 0x1f46904 |
| member_type_cset_false | 0x2340bc | 0x1fc50d8 | **0x246764** | 0x202a764 |
| isvip_set1_a | 0x6bc5f4 | 0x24785dc | **0x6fdd34** | 0x24e1d34 |
| isvip_set1_b | 0x6bd19c | 0x2479184 | **0x6fe8dc** | 0x24e28dc |
| isvip_and_quality | 0xdc4d5c | 0x2ba4678 | **0xe4b378** | 0x2c2f378 |

打完 4.53.0 补丁后的反汇编验证（capstone）与 4.49.1/4.51.0 完全同型：

```
0x100162904: c0035fd6   ret                  ; 授权校验函数整体短路
0x100246764: 1b008052   mov w27, #0          ; 会员类型判定恒 false
0x1006fdd34: 3c008052   mov w28, #1          ; isVip=1 (A)
0x1006fe8dc: 33008052   mov w19, #1          ; isVip=1 (B)
0x100e4b378: 29008052   mov w9, #1           ; isVip=1 + 0x38 字节 0xFE (画质拉满)
```

工具（uu_mac_tool.py / apply_patch_mac.py）无需改代码即可支持 4.53.0（锚点自动适配）；
`patch_points.json` 已补 4.53.0 偏移表。官方 4.53.0 pkg 直链：
`https://a56.gdl.netease.com/uuyc_4.53.0_nochannel.pkg`
（官方最新版跳转 API：`https://api.nrd.nie.163.com/api/v1/release/dl/4?channel=gwqd` → 302 指向当前版）
