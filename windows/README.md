# UU远程补丁提取报告

> 来源: `uu.exe`（UU远程补丁 4.5, 易语言 + VMProtect 壳 + 卡密网络验证）
> 目标: 网易 UU远程 GameViewer.exe 4.49.0.6162 (x64, 79,647,736 字节)
> 提取方式: 二进制 diff（uu.exe 自留备份 GameViewer.exe.bak vs 补丁后文件）
> 提取时间: 2026-12-09

## 补丁点清单（共 4 处 / 20 字节）

### 1. display_status_vip — 文件偏移 0xD17C7F（10 进制 13728895）
```
原始:  40 88 39           mov byte ptr [rcx], dil      ; 状态=0 (非VIP)
       40 88 79 08        mov byte ptr [rcx+8], dil    ; 标志=0 (非VIP)
补丁:  C6 01 01           mov byte ptr [rcx], 1        ; 状态=1 (VIP)
       C6 41 08 01        mov byte ptr [rcx+8], 1      ; 标志=1 (VIP)
```
作用: 构造"用户授权状态"结构体时，直接写入 VIP 身份。

### 2. member_type — 文件偏移 0xD1816F（10 进制 13730159）
```
原始:  40 88 39           mov byte ptr [rcx], dil
       40 88 79 08        mov byte ptr [rcx+8], dil
补丁:  C6 01 01           mov byte ptr [rcx], 1
       C6 41 08 01        mov byte ptr [rcx+8], 1
```
作用: 同上，第二处授权状态构造点（两处结构相同，分别位于两个函数）。

### 3. decision_block_lower — 文件偏移 0x934531（10 进制 9651505）
```
原始:  0F 84 A0 00 00 00  je 0x9345D7          ; ecx==-1 -> 走 blocked 分支
补丁:  E9 BF 00 00 00     jmp 0x9345F5         ; 无条件跳到"放行"路径
       90                 nop
```
作用: 成员等级映射函数里，把 `-1`（无会员/封禁）的分支改为直接跳到高等级出口，恒返回最高会员等级(2)。

### 4. decision_gate — 文件偏移 0xD1831B（10 进制 13730587）
```
原始:  74 15              je 0x918332          ; 非VIP时跳过授权分支
补丁:  90 90              nop; nop             ; 删除跳转, 恒走 VIP 分支
```
作用: 授权总闸门，NOP 掉"非 VIP 跳转"，让程序始终按 VIP 权限执行。

## 文件清单

| 文件 | 说明 |
|---|---|
| `GameViewer_4.49.0.6162_original.exe` | 打补丁前的原始文件（来自 uu.exe 自留的 .bak） |
| `GameViewer_4.49.0.6162_patched.exe` | uu.exe 打完补丁的现网文件 |
| `uu_gameviewer_patch.json` | 机器可读补丁定义（含上下文字节，可跨版本搜索适配） |
| `README.md` | 本报告 |

## SHA-256

- 原始: `281634973aa1c08ae22ee5462c1d50e61a15b53f7bfe50bfbd0b9ad17d283365` 之外的目标见 JSON 内
- 原始 GameViewer: 见 `uu_gameviewer_patch.json` 的 `sha256_original` 字段
- 补丁后 GameViewer: 见 `sha256_patched` 字段

## 适配说明

- JSON 里每个补丁点都带 `-16~+7` 的前置上下文字节（`find_bytes`），新版本 GameViewer 上可用模式搜索重新定位。
- 注意: GameViewer.exe 有 `.sig` 签名机制（GameViewerServer.exe.sig），主程序文件被修改后签名失效，更新/自校验可能触发重新下载。

---

## 追加：Windows 升级适配（2026-12-27）

Windows 端 UU远程 自动升级了，实测了新版并适配：

| 版本 | 文件大小 | 说明 |
|---|---|---|
| 4.49.0.6162 | 79,647,736 | 原版(已适配) |
| 4.52.0.7792 | 81,245,176 | 中途版本(锚点也命中) |
| **4.53.0.8416** | **81,293,304** | **当前最新(2026-12-27 实测通过)** |

**4 处补丁逻辑在新版完全未变，仅偏移搬家** —— 用锚点式定位（16 字节上下文 + 原始 7 字节），
在 4.53.0.8416 上 4/4 锚点唯一命中；反汇编确认补丁后指令语义与旧版逐条一致
（`mov [rcx],1 / [rcx+8],1`；`je → jmp mov eax,2`；`je → nop nop`）。

4.53.0.8416 新偏移（文件偏移）：

| 补丁点 | 4.53.0.8416 | 4.52.0.7792 | 4.49.0.6162 |
|---|---|---|---|
| display_status_vip | 0xD4C64F (13944399) | 0xD452DF (13914847) | 0xD17C7F (13728895) |
| member_type | 0xD4CB3F (13945663) | 0xD457CF (13916111) | 0xD1816F (13730159) |
| decision_block_lower | 0x955C41 (9788481) | 0x94E7E1 (9758689) | 0x934531 (9651505) |
| decision_gate | 0xD4CCEB (13946091) | 0xD4597B (13916539) | 0xD1831B (13730587) |

**工具变化**:
- `uu_vip_patch.py` / `UU_VIP_Patch.exe`: 由硬编码偏移改为**锚点式多版本** — 自动识别
  （大小判断版本 + 锚点唯一定位）。只读 `--check` 不再要求管理员权限。
- `uu_gameviewer_patch.json`: 增加 `versions` 三版偏移表 + 锚点定义。
- 新样本: `GameViewer_4.53.0.8416_original.exe`、`GameViewer_4.53.0.8416_patched.exe`
  （已打补丁副本, sha256 见下）。

**SHA-256 (4.53.0.8416)**:
- 原版: `2ed29ce55842cb877cc4e40aa431f23adde0458796b5f6816e60a2cc2ce9a76d`
- 补丁版: `cd107017d50d17e2600bdb9170c493430e437d894fa792007be53794b1d55d3b`
