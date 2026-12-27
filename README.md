# UU远程 会员解锁补丁 (UU Remote VIP Patch)

**当前版本: v4.53.0**

| 平台 | 目标 | 版本 |
|---|---|---|
| Windows | `GameViewer.exe` (x64) | **4.53.0.8416** |
| macOS | `UURemote.app` (Apple Silicon) | **4.53.0** |

> 仅供个人学习与逆向技术研究；请支持正版。

---

## 目录结构

```
VERSION                    版本号
windows/
  uu_vip_patch.py          Windows 补丁工具 (锚点式, 多版本)
  UU_VIP_Patch.exe         Windows 免 Python 可执行版 (4.53.0)
  uu_gameviewer_patch.json 4 个锚点 + 版本偏移表
  WINDOWS_README.md        使用说明 (先看这个)
  README.md                逆向分析报告
mac/
  uu_mac_tool.py           macOS 一键工具 (补丁+重签名+清隔离)
  apply_patch_mac.py       macOS 分步补丁脚本
  patch_points.json        5 个补丁点 + 三版本偏移表
  使用说明.md              macOS 使用说明 (先看这个)
  README_MAC.md            macOS 工具文档
  MAC_PATCH_REPORT.md      macOS 逆向分析报告
CHANGELOG.md               版本历史
```

## v4.53.0 快速上手

### Windows (4.53.0.8416)

```
1. 退出 UU远程 (托盘图标右键 → 退出)
2. 右键 UU_VIP_Patch.exe → 以管理员身份运行 → [1] 打补丁
   (或: python uu_vip_patch.py)
   --check 只体检 / --restore 还原
```
4 处补丁 (每处 7 字节): 授权状态 VIP=1 (×2)、等级映射恒返回 2、总闸门 NOP。
新版偏移: 0xD4C64F / 0xD4CB3F / 0x955C41 / 0xD4CCEB
（工具已改锚点式，自动识别 4.49.0.6162 / 4.52.0.7792 / 4.53.0.8416）

### macOS (4.53.0)

```bash
sudo installer -pkg 官方包.pkg -target /        # 官方 4.53.0
sudo python3 uu_mac_tool.py                      # 补丁 + codesign + 清隔离
```
5 处补丁 (arm64): 授权函数 ret 短路、会员判定 mov 0、isVip=1 (×2)、isVip=1 + 等级 0xFE。
偏移表见 `mac/patch_points.json` (4.49.1/4.51.0/4.53.0)。

## 原理

网易的会员判定在客户端读取一个「授权状态结构体」的 VIP 布尔和等级字段。
补丁在该结构体构造处直接写 `isVip=1` / 最高档枚举，并将授权校验函数入口短路。
Windows 补丁 4 处 x86-64 指令（28 字节）；macOS 补丁 5 处 arm64 指令（只改 arm64 切片, Intel 不支持）。

## 锚点式设计

每个补丁点由「上下文指令 + 原始字节」锚点定位（Windows 16B+7B；macOS 用 `??` 通配 adrp/bl 立即数）。
全文件必须唯一命中才写入，0/多命中都中止不盲写；打完回读校验并识别"已补丁"态（幂等）。
版本升级只搬家不改逻辑时，通常零改动即可自动适配（本仓库 4.49→4.51→4.53 实测）。

## 免责声明

本仓库为逆向工程学习资料，仅供个人研究与兼容性分析。修改软件可能违反其用户协议；
因使用本工具产生的任何后果由使用者自行承担。
