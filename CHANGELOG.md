# Changelog

本项目遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-12-11

首个正式版本。2026-12-11 凌晨一夜构建：人提出想法与要求，AI 设计并构建技术，实测验证，错误日志与修复一并留档。

### 新增

- **尾麟组网全流程文档**（`docs/tailscale-setup.md`）：五平台官方下载、登录、设备批准、绿点/灰点在线判据、常见故障表、安全基线。
- **Windows 分支（已实测）**：OpenSSH Server 安装（GitHub Win32-OpenSSH 路线，防火墙限定尾麟网段 `100.64.0.0/10`）、SSH 经尾麟隧道控制、计划任务 `/IT` 桌面会话 GUI 启动、UIA 元素树 + 剪贴板粘贴自动化、DPI 感知物理坐标。
- **pc-control 工具箱**（`pc-control/pc.py`）：一条命令一个动作——截图、点击、打字、按键、开应用、窗口列表、按标题激活、UIA 元素树、PowerShell/SSH 通道；无弹窗启动（隐藏窗口包装，屏幕零闪烁）。
- **PC 常驻 Agent**（`pc-control/agent/` + `install-agent.py`）：桌面会话常驻、本地监听、令牌文件、批量动作；本地 mock 实测单动作 70–230ms、5 动作批量 100ms。真机安装待电脑尾麟重连后补测。
- **安卓分支（已实测）**：尾麟入网、开发者选项无线调试配对、ADB 经隧道转发连接（ADB 不支持代理，内置本地 TCP 转发器）、截图验证。
- **phone-control 工具箱**（`phone-control/phone.py`）：接口与 pc.py 对齐——pair / connect / status / shot / click / swipe / type / key / open / windows / uia / tap-text / shell / install-ime / ime-restore；结构化视觉命令（see / find / wait-text / state）与单文件滚动截图（不囤积截图文件）。
- **中文输入**：ADBKeyboard 广播输入（v2.5-dev，含安卓 16 适配），安装须机主同意，用完恢复原键盘；实测微信小号消息发送。
- **应用分身处理**：微信/微信小号共用包名时的选择框自动点选。
- **iPhone 分支文档**：如实记录 iOS 沙盒能力边界——尾麟可入网、数据可同步，远程操控其他应用不可行。
- **Mac 分支文档**：同构设计（尾麟 + SSH + 辅助功能脚本）与跑通步骤，标注未实测。
- **设备注册表**（`devices/README.md`）：已接入设备清单与新设备接入模板，后续设备直接套用。
- **错误日志附录**：全部真实错误原文、根因、修复与验证结果，含 DISM 卡死、session 0 不可见、DPI 坐标偏差、配对 protocol fault、screencap 警告行污染 PNG 头、ADBKeyboard 下载 404 导致的 `INSTALL_PARSE_FAILED_NOT_APK` 等。

### 已知限制（V1 范围外）

- 「眼睛」常驻无障碍服务（结构化屏幕实时共享）构建中，V1.1 目标；V1 视觉以 UIAutomator 结构树为主、截图兜底。
- PC 常驻 Agent 真机速度待电脑重连尾麟后补测（当前为 mock 数据）。
- Mac 分支未实测；iPhone 操控受 iOS 系统限制不可行。
- 国产 ROM 后台启动应用到前台的限制仍在攻关（见 README 组件五）。
