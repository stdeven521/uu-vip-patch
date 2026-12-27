# UU远程 Windows 会员补丁 — 使用说明 (4.53.0.8416)

> 适用：Windows x64，网易 UU远程（GameViewer.exe）**4.53.0.8416**（也兼容 4.49.0.6162 / 4.52.0.7792）
> 效果：会员 VIP 授权判定（同 Windows 版 uu.exe 的 4 处补丁）
> 日期：2026-12-27

## 包内文件

| 文件 | 说明 |
|---|---|
| `UU_VIP_Patch.exe` | ★ 一键工具（PyInstaller 打包，无需 Python；右键→以管理员身份运行） |
| `uu_vip_patch.py` | 同功能 Python 源码（需 Python 3） |
| `uu_gameviewer_patch.json` | 4 个锚点定义 + 三版本偏移表 |
| `GameViewer_4.53.0.8416_patched.exe` | **已经打好补丁的 GameViewer.exe 副本**（可直接覆盖） |
| `README.md` | 逆向分析报告（补丁原理、反汇编） |

## 两种用法（都要管理员权限）

**方式 A（推荐）：工具一键打补丁**

```text
1) 先退出 UU远程（托盘图标右键 → 退出）
2) 右键 UU_VIP_Patch.exe → "以管理员身份运行"
3) 菜单选 [1] 打补丁   （自动备份 GameViewer.exe.bak, 写完回读校验 4/4）
   菜单 [3] 只体检可随时看状态, [2] 可从 .bak 还原
```

命令行等价：

```text
UU_VIP_Patch.exe --check          # 只体检(无需管理员)
UU_VIP_Patch.exe                  # 打补丁(需管理员)
UU_VIP_Patch.exe --restore        # 还原
```

**方式 B：直接覆盖已打补丁副本**

```text
1) 退出 UU远程
2) 管理员命令行:
   copy /y "GameViewer_4.53.0.8416_patched.exe" "C:\Program Files\Netease\GameViewer\bin\GameViewer.exe"
```

## 说明

- 工具为**锚点式定位**：16 字节上下文 + 原始 7 字节 → 全文件唯一命中才写入；
  0 命中 / 多命中会中止（不会盲写）。已实测 4.53.0.8416 4/4 命中、补丁后字节校验通过。
- 4 处补丁（每处 7 字节）：
  1. `display_status_vip` 授权状态构造 A → VIP=1
  2. `member_type`        授权状态构造 B → VIP=1
  3. `decision_block_lower` 等级映射 je → jmp mov eax,2（恒最高等级）
  4. `decision_gate` 总闸门 je → nop nop
- 新版 4.53.0.8416 偏移：0xD4C64F / 0xD4CB3F / 0x955C41 / 0xD4CCEB
- 升级（自动更新）后补丁会被覆盖 → 退出后重新跑工具即可（锚点若仍命中）。
- UU远程 自动更新可能覆盖 GameViewer.exe，需要用管理员权限写 `Program Files`。
- SHA-256:
  - 原版 4.53.0.8416: `2ed29ce55842cb877cc4e40aa431f23adde0458796b5f6816e60a2cc2ce9a76d`
  - 补丁版: `cd107017d50d17e2600bdb9170c493430e437d894fa792007be53794b1d55d3b`
