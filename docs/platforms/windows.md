# Windows 分支

状态：**已构建并实测**（2026-12-11 凌晨全程跑通；2026-12-13 恢复轮实录见 [../windows-control-record-2026-12-13.md](../windows-control-record-2026-12-13.md)：OpenSSH 重装与防火墙网段修复、VM 直连卡死改中转跳板、界面控制秒级验证、Muse4AI 远程配置与 app.asar 补丁、守护断连恢复）。

## 能力矩阵

| 能力 | 状态 | 方式 |
|---|---|---|
| 远程命令 | ✅ 实测 | OpenSSH Server，密钥认证，防火墙限尾麟网段 |
| 打开应用到桌面 | ✅ 实测 | 计划任务 `/it` 进桌面会话（绕 session 0） |
| 看屏幕 | ✅ 实测 | 截图 2560×1600（DPI 感知）；UIA 元素树为主通道 |
| 点击/打字/按键 | ✅ 实测 | UIA 元素定位优先；坐标点击兜底；中文走剪贴板粘贴 |
| 无窗口操控 | ✅ 已修复 | wscript + SW_HIDE 启动链，控制台永不出现 |
| 低延迟常驻 Agent | ⚠️ mock 实测，真机待补 | 桌面会话常驻进程 + 持久 SSH 隧道 + JSON 协议 |

## 构建链（需求 → 设计 → 实现 → 验证）

完整实录见仓库根 README「组件二 / 三 / 四」。要点：

1. 尾麟入网并确认绿点（见 ../tailscale-setup.md）。
2. OpenSSH Server：系统 DISM 路线卡死后改 GitHub Win32-OpenSSH 官方 zip 路线；sshd 自启；防火墙 `RemoteAddress` 限定 `100.64.0.0/10`；公钥写入 `administrators_authorized_keys` 并收紧 ACL。
3. GUI 自动化：base64 投递 PowerShell 脚本，计划任务 `/it` 在桌面会话隐藏运行；`SetProcessDPIAware()` 统一物理像素；UIA 按元素名定位。
4. 工具箱 `pc-control/pc.py` 一条命令一个动作；常驻 Agent 见 `pc-control/agent/` 与 `pc-control/install-agent.py`。

## 已验证的真实任务

- 远程打开 Steam，进程验证在 Console 会话。
- 电脑自己给云端 AI 发消息（UIA 定位聊天输入框 → 粘贴 → 回车，消息真实到达）。
- 远程打开微信、完成登录、给自己发消息、群聊回复，逐条截图验绿泡泡。
- 文件投递到桌面并打开展示。

## 待补测

电脑尾麟重连后：安装常驻 Agent，跑只读实测（agent-status / windows / shot / activate / uia），记录真机延迟并回填 README 性能表；同时目视确认全程无窗口闪烁。
