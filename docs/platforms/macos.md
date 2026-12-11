# Mac 分支

状态：**设计完成，未实测。** 当前没有 Mac 在控制环路内；本文档给出与 Windows 分支同构的设计与确切跑通步骤，有 Mac 时逐项执行并回填实测数字，不预支结论。

## 设计（与 Windows 分支同构）

```mermaid
flowchart LR
    A["云端 mac.py<br/>一条命令一个动作"] --> T["尾麟隧道"] --> S["macOS 远程登录 SSH<br/>仅尾麟网段"] --> G["常驻 Agent<br/>用户会话内"] --> W["应用界面<br/>Accessibility 元素树"]
```

| Windows 已验证机制 | Mac 对应设计 |
|---|---|
| OpenSSH Server + 密钥 + 防火墙限网段 | 系统设置开启「远程登录」，`pf` 或应用防火墙限定来源网段，密钥认证 |
| session 0 隔离 → 计划任务 `/it` 进桌面会话 | SSH 会话同样不在图形会话内；GUI 动作经 `launchctl asuser` / LaunchAgent 在用户会话执行 |
| UIAutomation 元素树 | Accessibility API（AXUIElement）元素树；需在「隐私与安全性 → 辅助功能」授权 Agent |
| SendKeys / 剪贴板粘贴中文 | CGEvent 注入按键；中文同样走剪贴板粘贴 |
| DPI 150% 坐标陷阱 | Retina 缩放同理：统一用点坐标还是像素坐标，实测后定版 |
| wscript SW_HIDE 无窗口 | LaunchAgent 后台运行，天然无窗口 |
| 常驻 Agent + JSON 协议 | 同协议复用，Agent 用 Swift 或 Python 实现，登录自启 |

## 跑通步骤（有 Mac 时执行）

1. Mac 装尾麟、同一账号登录、打开开关，管理台确认绿点。
2. 开启远程登录，写入云端公钥，防火墙限定尾麟网段；云端验证 SSH 登录。
3. 验证会话模型：SSH 里启动 GUI 应用是否可见；`launchctl asuser` 路线是否进图形会话。
4. 授权辅助功能，读一棵真实应用的 Accessibility 元素树，记录延迟。
5. 实现 `mac.py`（接口与 `pc.py` / `phone.py` 对齐）：shot / click / type / key / open / windows / activate / uia / shell。
6. 只读实测后逐步放开动作；延迟与截图尺寸回填 README 性能表；本文件状态改「已实测」。

## 已知风险（提前标注）

- macOS 辅助功能授权与屏幕录制授权都是 TCC 人工批准项，首次必须有人在 Mac 前点同意，无法纯远程完成。
- 系统大版本升级可能重置授权，Agent 需能检测并报告「授权丢失」而非静默失败。
- Apple Silicon 与 Intel 的坐标/缩放行为需分别验证。
