# UU远程 macOS 会员解锁 — 补丁包 (支持 4.49.1 / 4.51.0 / 4.53.0)

在 Mac 上给官方原版打补丁、复刻 manjunhong 解锁版（VIP + 高清画质）的全部材料。
**最新已适配：4.53.0（2026-12-27 验证，5/5 锚点唯一命中）**

## 包内文件

| 文件 | 说明 |
|---|---|
| `uu_mac_tool.py` | ★★ 一键工具：体检 → 打补丁 → codesign 重签名 → 清 quarantine |
| `apply_patch_mac.py` | 仅做字节补丁那一步（分步用；锚点定位，自动备份，可还原，幂等） |
| `patch_points.json` | 5 个补丁点的机器定义（锚点+字节，含 4.49.1/4.51.0/4.53.0 各版偏移表） |
| `MAC_PATCH_REPORT.md` | 完整逆向分析报告（含反汇编、三版偏移对照） |
| `official/uuyc_4.53.0_nochannel.pkg` | 官方 4.53.0 原版安装包（96MB） |
| `samples/UURemote_official_4530` | 官方 4.53.0 主二进制样本（核对用） |

官方 pkg 直链（可随时重新下载）：
- 4.53.0（当前最新）：`https://a56.gdl.netease.com/uuyc_4.53.0_nochannel.pkg`
- 4.51.0：`https://a56.gdl.netease.com/uuyc_4.51.0_nochannel.pkg`
- 4.49.1：`https://a56.gdl.netease.com/uuyc_4.49.1_nochannel.pkg`
- 官方最新版跳转 API：`https://api.nrd.nie.163.com/api/v1/release/dl/4?channel=gwqd`（302 → 当前版 pkg）

## 快速开始（推荐：官方 pkg 安装后一键打补丁）

```bash
# 1. 安装官方 pkg, 得到 /Applications/UURemote.app
sudo installer -pkg official/uuyc_4.53.0_nochannel.pkg -target /

# 2. 一键解锁 (打补丁 + 重签名 + 清隔离)
sudo python3 uu_mac_tool.py

# 完成。打开 UURemote, VIP 与高清画质生效 (左上角红横幅/会员卡空白属正常)
```

分步方式（等价）：

```bash
python3 apply_patch_mac.py /Applications/UURemote.app/Contents/MacOS/UURemote
codesign -f -s - /Applications/UURemote.app/Contents/MacOS/UURemote   # 必须! arm64 不重签闪退
xattr -dr com.apple.quarantine /Applications/UURemote.app
```

其他命令：

```bash
python3 uu_mac_tool.py --check     # 只体检
python3 uu_mac_tool.py --restore   # 从 .orig 还原(自动重签)
python3 apply_patch_mac.py <路径> --check / --restore
```

## 定位原理

每个补丁点用「上下文指令 + 原始字节」组成的锚点在全 arm64 切片内搜索，**必须唯一命中**才写入；对随位置变化的 `adrp`/`bl` 立即数用 `??` 通配。因此小版本升级（函数搬家）通常能自动适配；0 命中或多命中都会中止，绝不会盲写坏文件。

已在 **4.49.1 / 4.51.0 / 4.53.0** 三个版本的官方主二进制上实测：5/5 锚点唯一命中，打完补丁重复运行显示"全部已生效"。

## 5 处补丁语义（arm64，脚本按锚点自动定位）

| # | 名称 | 改法 | 语义 |
|---|---|---|---|
| 1 | vip_check_stub_ret | 函数序言 → `ret`+nop×3 | 授权校验函数短路 |
| 2 | member_type_cset_false | `cset w27,eq` → `mov w27,#0` | 会员类型判定恒 false |
| 3 | isvip_set1_a | 前置 `mov w28,#1`，原写入保留，等级写入 nop | isVip=1，屏蔽服务器等级 |
| 4 | isvip_set1_b | 同 3（`mov w19,#1`） | 另一处构造点 |
| 5 | isvip_and_quality | isVip=1 + 结构体+0x38 写 `0xFE` | VIP + 画质等级拉满 |

只改 arm64 切片（x86_64 不生效 = 仅 Apple Silicon）。详见 `MAC_PATCH_REPORT.md`。

## 升级新版本怎么办

先跑 `--check`：
- 全部「已补丁/待补丁」→ 直接打，完事
- 出现 `锚点未命中 —— 版本不受支持` → 逻辑改了，需要拿新版官方 pkg 重新 diff 适配（找 WorkBuddy）

## 4.53.0 已适配的补丁偏移（arm64 切片内，供人工核对）

| 名称 | 4.49.1 | 4.51.0 | 4.53.0 |
|---|---|---|---|
| vip_check_stub_ret | 0x156374 | 0x15b1dc | 0x162904 |
| member_type_cset_false | 0x2340bc | 0x1fc50d8 | 0x246764 |
| isvip_set1_a | 0x6bc5f4 | 0x24785dc | 0x6fdd34 |
| isvip_set1_b | 0x6bd19c | 0x2479184 | 0x6fe8dc |
| isvip_and_quality | 0xdc4d5c | 0x2ba4678 | 0xe4b378 |

（4.53.0 文件内的 fat 切片起点 = 0x1de4000，切片内偏移 + 0x1de4000 = 文件偏移。）
