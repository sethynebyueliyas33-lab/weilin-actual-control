# 尾麟实际控制

![version](https://img.shields.io/badge/version-v1.2.0-blue) ![license](https://img.shields.io/badge/license-MIT-green)

通过 Tailscale（尾麟）组网，让云端 AI Agent 实际控制一台安卓手机与一台 Windows 电脑（Windows 控制 2026-12-13 已恢复，常驻代理真机实测单命令 windows 1.01s）：看屏幕、点界面、打字、开应用、发消息。不是远程桌面串流，是结构化控制——界面元素树（UI Automation / UIAutomator）优先，坐标点击兜底，截图只作验证。

本仓库记录 2026-12-11 凌晨一夜的完整构建过程。协作模式贯穿全程：**人提出想法和要求，AI 设计并构建技术，实测验证，错误日志与修复一并留档。** 每个组件按同一条链记录：需求 → 技术设计 → 实现 → 错误日志与修复 → 实测验证。

## 分区导航

- `docs/` 实录与设计：[微信 BOT](docs/wechat-bot.md) · [速度](docs/speed.md) · [分析/决策闭环](docs/decision-loop.md) · [安卓调试实测 2026-12-13](docs/android-debug-2026-12-13.md) · [金铲铲大橘大利实录 2026-12-13](docs/jinchanchan-2026-12-13.md) · [Windows 控制实录 2026-12-13](docs/windows-control-record-2026-12-13.md) · [尾麟接入](docs/tailscale-setup.md) · 平台分支 `docs/platforms/`
- `skills/` 可直接装的技能：phone-control / pc-control / wechat-bot / weilin-guard，各一份 SKILL.md
- `manuals/` 手册：[部署](manuals/deploy.md) · [保活](manuals/keepalive.md) · [故障排查](manuals/troubleshooting.md) · [坐标与触点](manuals/coordinates-touch.md)
- `pc-control/` `phone-control/` 控制工具本体与源码

### phone-control Go 判定模块索引（8 个，纯函数移植自 phone.py / heal.py，各带单测）

| 模块 | 职责 | 文档 |
|---|---|---|
| `gesturepath-go` | 人手手势路径生成（缓动/轨迹） | [README](phone-control/gesturepath-go/README.md) |
| `healdecide-go` | 通道自愈判定（子命令与退出码） | [README](phone-control/healdecide-go/README.md) |
| `nodecompact-go` | 界面节点压缩判定 | [README](phone-control/nodecompact-go/README.md) |
| `portalloc-go` | 中转端口对分配与监听探测 | [README](phone-control/portalloc-go/README.md) |
| `relayident-go` | 中转监听进程身份校验 | [README](phone-control/relayident-go/README.md) |
| `shotbudget-go` | 截图时限/预算判定 | [README](phone-control/shotbudget-go/README.md) |
| `snapcheck-go` | 界面快照可用性判定 | [README](phone-control/snapcheck-go/README.md) |
| `uianodes-go` | uiautomator XML 节点解析 | [README](phone-control/uianodes-go/README.md) |

## 目录结构

```
weilin-actual-control/
├── README.md                  # 本文档：架构、构建实录、错误日志附录
├── CHANGELOG.md               # 版本变更（当前 v1.2.0）
├── RELEASE-NOTES-v1.2.0.md    # v1.2.0 发布说明（历版同名文件并存）
├── docs/
│   ├── tailscale-setup.md     # 尾麟下载/登录/批准/验在线全流程
│   ├── speed.md               # 速度标准（45s 硬顶）/实测延迟/1 秒闭环预算
│   ├── decision-loop.md       # 分析/决策闭环：三档决策/canvas 上限/策略表
│   ├── android-debug-2026-12-13.md  # 安卓调试两轮实测+对局实录
│   ├── jinchanchan-2026-12-13.md    # 金铲铲大橘大利 7 把实录+德玛预设
│   ├── windows-control-record-2026-12-13.md # Windows 恢复轮实录
│   ├── wechat-bot.md          # 微信 BOT 窗口：小号即 BOT，iLink 桥接入
│   └── platforms/
│       ├── windows.md         # Windows 分支（已实测）
│       ├── android.md         # 安卓分支（已实测，眼睛已装并开）
│       ├── iphone.md          # iPhone 分支（能力边界，操控不可行）
│       └── macos.md           # Mac 分支（设计完成，未实测）
├── manuals/
│   ├── deploy.md              # 部署手册
│   ├── keepalive.md           # 保活手册：核验表/重启链/恢复对比表
│   ├── troubleshooting.md     # 故障排查（错误/修复成对）
│   └── coordinates-touch.md   # 坐标与触点：分型/canvas 校准/按压点按
├── skills/                    # 可直接装的技能（phone/pc/wechat-bot/weilin-guard）
├── devices/
│   └── README.md              # 设备注册表与新设备接入清单
├── pc-control/
│   ├── pc.py                  # Windows 控制 CLI，一条命令一个动作
│   ├── install-agent.py       # 常驻 Agent 安装/卸载/状态（幂等）
│   ├── agent/
│   │   └── muse-pc-agent.ps1  # 常驻 Agent（PowerShell，桌面会话内隐藏运行）
│   └── SKILL.md               # Agent 操作手册（坑位与规则）
└── phone-control/
    ├── phone.py               # 安卓控制 CLI，接口与 pc.py 对齐
    ├── heal.py                # 通道自愈：端口发现/中转分配/眼睛恢复
    ├── muse-eyes-src/         # 眼睛 APK 源码（APK 二进制不入仓）
    ├── tests/                 # 离线测试（不碰手机）
    └── SKILL.md               # Agent 操作手册（坑位与规则）
```

## 平台分支总览

| 分支 | 状态 | 文档 |
|---|---|---|
| Windows | 已构建并实测；2026-12-13 机主恢复控制，常驻代理真机落地：ping 0.84s、windows 1.01s、batch5 2.60s、shot 1.98s（同日复验），无控制台窗口 | [docs/platforms/windows.md](docs/platforms/windows.md) |
| 安卓 | 已构建并实测；眼睛+ADB 双路、自愈三件套、保活核验、对局实录（v1.2.0） | [docs/platforms/android.md](docs/platforms/android.md) |
| iPhone | iOS 沙盒禁止远程操控；定位为数据/通知端，不做虚假承诺 | [docs/platforms/iphone.md](docs/platforms/iphone.md) |
| Mac | 与 Windows 同构的设计完成，未实测，跑通步骤已列明 | [docs/platforms/macos.md](docs/platforms/macos.md) |

尾麟下载、登录、设备批准、在线验证的完整流程见 [docs/tailscale-setup.md](docs/tailscale-setup.md)；后续新增被控设备按 [devices/README.md](devices/README.md) 的注册表与接入清单扩展。

## 总体架构

```mermaid
flowchart LR
    subgraph Cloud["云端 VM（AI Agent 所在）"]
        A["pc.py / phone.py<br/>一条命令一个动作"]
        H["heal.py + weilin-guard<br/>探活/自愈：端口发现·中转分配·眼睛恢复"]
    end
    subgraph Relay["同 tailnet 云端机（中转兜底）"]
        R["SSH -L 中转<br/>adb + eyes 双转发，本地口顺序试口分配"]
    end
    subgraph Tailnet["Tailscale 私有网"]
        T["加密隧道<br/>仅出站 TCP"]
    end
    subgraph PC["Windows 电脑"]
        S["OpenSSH Server<br/>防火墙仅放行尾麟网段"]
        G["常驻 Agent<br/>桌面会话 · 127.0.0.1:8765"]
        W["微信 / Steam / Chrome<br/>UIA 元素树"]
    end
    subgraph Phone["安卓手机"]
        E["眼睛 APK<br/>无障碍结构 + dispatchGesture 触点"]
        D["无线调试 ADB<br/>shell + 恢复通道，配对后免重复配对"]
        M["微信小号等应用 / 游戏 canvas"]
    end
    A --> T --> S --> G --> W
    A --> T --> E --> M
    A --> T --> D --> M
    A -.直连断时.-> R --> T
    H -.探活/自愈.-> A
```

设计约束（实测确认，非假设）：

- 云端 VM 的 Tailscale 客户端只能出站 TCP（经运行时代理 CONNECT），不能做出口节点、不接受入站、不托管服务。因此所有通道都是 VM 主动拨出：SSH 到电脑、ADB 到手机。
- 电脑端 SSH 只对尾麟网段 `100.64.0.0/10` 开放，公网不可达；密钥认证。
- 手机端双路：眼睛 APK（结构 + 触点，默认通道）与无线调试 ADB（shell + 恢复）独立探活、互为恢复路——平时 ADB 救眼睛，重启后推演靠眼睛救 ADB（整机重启未实测）。ADB 不支持 HTTP 代理，`phone.py` 内置本地 TCP 转发器；VM 直连断时 heal 经同 tailnet 云端机 SSH -L 中转双路，本地口顺序试口分配避开陈旧转发占用。
- 控制面与数据面分离：动作是结构化命令（点击坐标 / 元素名 / 文本），回执是结构化结果；截图 PNG 只在需要人眼验证时传输。

---

## 组件一：尾麟组网

**需求。** 云端 Agent 要能直达家里的电脑，不走公网暴露、不靠截图人工转达。

**技术设计。** 电脑、手机、云端 VM 加入同一 tailnet。VM 以客户端身份入网，只出站。

**实现。** 电脑先入网；VM 发现自己挂在另一个 tailnet 上（管理台里看不见、peer 列表为空），执行 `down` 擦除身份后重新 `up`，生成设备批准链接，管理员批准后入网，能看到电脑与其它节点。

**错误日志与修复。**

| 现象 | 原因 | 修复 |
|---|---|---|
| VM 在线但看不到任何 peer，管理台无此设备 | VM  enrolled 在错误的 tailnet | `down` 后重新 `up`，走设备批准链接入网 |
| 把 admin invite 链接当设备入网链接 | invite 是邀请人加入 tailnet，设备入网走 `up` 的批准链接 | 区分两种链接，设备只用批准链接 |
| 后半夜电脑突然不可达，`proxy closed during CONNECT` / `Connection closed by UNKNOWN port 65535` | 电脑端 Tailscale 掉线（管理台灰点），不是 VM 侧故障；VM 重入网后仍不可达，证伪了 VM 侧假设 | 以管理台在线状态（绿点/灰点）为第一判据；电脑端重新打开 Tailscale 开关 |

**实测验证。** 入网后 peer 列表可见电脑与手机；后续 SSH、ADB 全部经尾麟隧道完成，公网零暴露。尾麟偶发绕中继（DERP）时延迟明显上升，应对是减少往返次数（见组件四常驻 Agent），以及排查直连。

---

## 组件二：电脑端 SSH 通道

**需求。** 「你现在操控我的电脑打开一下 Steam」——组网只是路，还需要一扇门。

**技术设计。** Windows OpenSSH Server + 密钥认证 + 防火墙网段限制。探测先行：对电脑的 22/3389/80/443/3000/8080 端口逐个试连，全部超时，确认无任何服务监听后再装。

**实现。** 两条安装路线，第一条失败后切换：

1. 系统路线：`Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0`（DISM 在线下载组件）。
2. GitHub 路线：从 PowerShell/Win32-OpenSSH 官方仓库取最新 release 的 `OpenSSH-Win64.zip`，解压到 `C:\Program Files\OpenSSH`，运行自带 `install-sshd.ps1`，启动 sshd 并设自启，建防火墙规则 `OpenSSH-Server-In-TCP` 且 `RemoteAddress` 限定 `100.64.0.0/10`，VM 公钥写入 `C:\ProgramData\ssh\administrators_authorized_keys` 并收紧 ACL（仅 Administrators 与 SYSTEM）。

**错误日志与修复。**

```
The requested operation requires elevation
```
第一次在非管理员窗口执行，整串命令级联失败。修复：管理员窗口重跑。

```
Operation Running [oooooo
```
DISM 下载进度 5 分钟以上无任何推进。修复：放弃系统路线，改 GitHub 官方 zip 路线，一次成功，安装脚本输出 `sshd and ssh-agent services successfully installed`。

```
Input redirection is not supported
```
SSH 会话里 `timeout /t ... >nul` 直接报错。修复：延时放在本地做，不在远端 shell 里等。

**实测验证。** SSH 登录成功，`whoami` 返回电脑主机名与用户；sshd 自启；防火墙仅尾麟网段可达。

---

## 组件三：桌面会话 GUI 自动化

**需求。** 不只是跑命令，要真正操作图形界面：打开 Steam、打开微信发消息、甚至让电脑自己给 AI 发一条消息。

**技术设计。** 三个关键机制：

1. **会话隔离绕过**：SSH 登录落在 session 0，GUI 程序在那里启动对桌面用户不可见。用一次性计划任务 `schtasks /create ... /it`（interactive）在用户桌面会话（Console session 1）启动程序，启动后删除任务。
2. **UI Automation 优先**：按元素名定位（Chrome 聊天输入框是名为「消息」的 Edit 控件；微信有「进入微信」等命名按钮），`SetFocus` / `InvokePattern` 直接作用于元素，不依赖坐标。坐标点击为兜底，坐标从当次截图读取。
3. **中文输入走剪贴板**：保存原剪贴板 → `Set-Clipboard` → `SendKeys ^v` 粘贴 → 恢复原剪贴板。脚本本体以 base64 投递到电脑临时目录再执行，避开 cmd.exe 的引号与编码吞噬。

**实现。** PowerShell 脚本经 SSH 以 base64 写入 `%TEMP%`，计划任务在桌面会话隐藏运行，结果文件读回。截图用 `System.Drawing` 的 `CopyFromScreen`；点击用 user32 `SetCursorPos` + `mouse_event`。

**错误日志与修复。**

| 现象 | 原因 | 修复 |
|---|---|---|
| SSH 里启动的 GUI 程序「没反应」 | 程序落在 session 0，桌面上看不见 | 计划任务 `/it` 进桌面会话；以进程所在 Session 名为 Console 为验收标准 |
| 截图只有 1707×1067，聊天输入框永远截不到，点击坐标全偏 | 显示缩放 150%，PowerShell 非 DPI 感知时拿到逻辑分辨率，坐标差 1.5 倍 | 脚本头先 `SetProcessDPIAware()`，截图与坐标统一为物理像素 2560×1600 |
| 为找输入框把浏览器弄成全屏 + 67% 缩放 | DPI 误判下的连环试探 | 定位改走 UIA 后不再需要；动过的窗口状态必须恢复（F11 退出全屏、Ctrl+0 恢复缩放）写进操作规则 |
| `WScript.Shell.AppActivate("微信")` 返回 False，窗口拉不到前台 | AppActivate 按标题匹配不可靠，目标窗口在 Chrome 后面时失效 | 按窗口句柄激活：标题子串或进程名匹配 → 最小化则恢复 → `AttachThreadInput` + `SetForegroundWindow` → `GetForegroundWindow` 验真才算成功 |
| 微信登录按钮 UIA `Invoke` 无效 | 该按钮 Invoke 后未进入登录流程 | 物理坐标点击（1280, 927）成功，界面进入「正在进入」后完成登录 |
| 群聊第一条消息没发出去，第二条发了 | 粘贴时输入框焦点未稳定 | 点击后留足等待再粘贴；发送后截图验绿泡泡落地，缺失则补发 |
| 单引号里写 `$env:USERPROFILE` 写文件失败，报路径格式不支持 | 单引号字符串不展开变量 | 用 `Join-Path $env:USERPROFILE 'Desktop\...'` 拼接路径 |

**实测验证。**

- Steam 远程打开：进程验证在 Console 会话，窗口出现在桌面。
- 电脑给 AI 发消息：UIA 定位 Chrome 聊天输入框 → 聚焦 → 粘贴 → 回车，消息「卧槽，我是你的电脑，我自己给你发消息了」真实到达云端会话，闭环成立。
- 微信：远程打开、点击「进入微信」完成登录，给自己发送「卧槽，我是你的电脑，我在微信上给你发消息了」，并在群聊中回复两条，截图逐条验绿泡泡。
- UIA 元素树：微信窗口一次读出 176 个元素，矩形坐标为物理像素。
- 桌面文件投递：文本文件写入桌面并在记事本中打开展示。

---

## 组件四：PC 控制工具箱与常驻 Agent

**需求。** 「把这些副本全部打通直接复用」「不弹命令框」「速度加快一点，就像你自己控制云端浏览器一样」。三个明确指标：可复用、无窗口闪烁、低延迟。

**技术设计。** 两层：

1. **工具箱层** `pc.py`：一条命令一个动作（shot / click / type / key / open / windows / activate / uia / focus-edit / invoke / ps / ssh / batch），计划任务舞步、base64 投递、DPI 处理、清理全部内建。缺点是每动作多次 SSH 往返，实测 15–45 秒。
2. **常驻 Agent 层**：PowerShell Agent 隐藏运行在桌面会话，登录自启，只监听 `127.0.0.1:8765`；`pc.py` 经一条持久 SSH 隧道连接，行分隔 JSON 协议 + 共享令牌（两端文件均收紧权限，令牌永不打印）。程序集与 UIA 对象常驻预热，动作在进程内执行。Agent 不可用时自动回退工具箱层；Agent 明确报错（元素不存在等）不回退，避免掩盖真实错误。选 PowerShell 而非 Python：电脑端零安装依赖，UIA / 剪贴板 / SendKeys 均为原生能力。

**无窗口保证。** 计划任务不直接拉 PowerShell，改拉 `wscript.exe` 执行临时 .vbs，内部 `WScript.Shell.Run cmd, 0, False`（窗口样式 0 = SW_HIDE），控制台创建即隐藏。唯一允许出现的窗口是用户要求打开的应用本身。

**错误日志与修复。**

```
（现象）每次操控，桌面闪过一个命令窗口
```
`powershell.exe -WindowStyle Hidden` 从计划任务直接启动仍会闪一帧控制台。修复：wscript + SW_HIDE 启动链，控制台永不出现。此为硬性要求，写进操作手册防回归。

**实测验证。**

- 工具箱层：截图 2560×1600 PNG、窗口列表、激活微信、微信 UIA 树均实测通过。
- 常驻 Agent 层：构建期本地 mock 单动作 70–230ms、5 动作批量 100ms（mock 数字，不冒充真机）。**真机已补测（2026-12-13 恢复轮，经中转机跳板）**：windows 0.86–0.92s（Agent 侧 41–51ms）、batch5 2.84s、shot 2560×1600 3.0s，旧通道同日 14.7s；同日复验 ping 0.84s、windows 1.01s、batch5 2.60s、shot 1.98s，屏幕无控制台窗口。详见 `docs/windows-control-record-2026-12-13.md` 与 `manuals/troubleshooting.md` 常驻代理一节。

---

## 组件五：安卓手机控制

**需求。** 安卓小号手机同样纳入控制：远程点屏、打字、开微信小号。并且明确要求手机版副本与 Windows 版同构。

**技术设计。** 手机入尾麟 + 开发者选项无线调试 + ADB。ADB 不支持 HTTP 代理，`phone.py` 内置本地 TCP 转发器，经尾麟隧道中继到手机无线调试端口；转发目标变化自动检测并重启转发器。配对一次后免重复配对；连接端口在重启/开关无线调试后变化，只需更新端口。中文输入走 ADBKeyboard 广播（`input text` 不支持中文），安装前须机主同意，用完恢复原键盘。

**实现。** `phone.py` 15 个子命令与 `pc.py` 对齐：pair / connect / status / shot / click / swipe / type / key / open / windows / uia / tap-text / shell / install-ime / ime-restore。ADB 本体（platform-tools）随工具持久存放。

**错误日志与修复。**

```
error: protocol fault (couldn't read status message): Success
```
首次配对失败。配对码与端口均有效、对话框未关的情况下原样重试，成功：

```
Successfully paired to 127.0.0.1:<local-port> [guid=adb-...]
```

```
screencap did not return a PNG (screen off/locked?)
```
屏幕实际亮着。根因是截图输出前混入警告行，破坏了 PNG 头校验：

```
[Warning] Multiple displays were found, but no display id was specified!
```
修复：截取输出中 PNG 签名之后的数据。修复后截图成功，1260×2800，约 172KB。

| 现象 | 原因 | 修复 |
|---|---|---|
| 管理台里手机是灰点，云端看不到设备 | 尾麟装了登了但没打开连接开关 | 打开 App 内连接开关并允许 VPN 权限，变绿即入网 |
| `open 微信` 后微信没来到前台，仍停在设置页 | 国产 ROM 后台启动界面限制 | 待解：尝试显式组件启动 / 后台弹出界面权限，以 UI 树而非截图验证前台应用 |
| 一次截图 60 秒超时 | 尾麟绕中继时链路抖动 | 有界重试；截图降级为兜底手段（见组件六） |

```
Failure [INSTALL_PARSE_FAILED_NOT_APK: Failed to parse .../base.apk]
```
中文输入法 ADBKeyboard 首次安装失败。根因不在手机：下载地址写错，旧地址返回 404，下载到的是 9 字节的 `Not Found` 文本，被当作 APK 安装。修复：改用上游 v2.5-dev 的 `keyboardservice-debug.apk`（含安卓 16 适配），下载后校验文件类型再安装。修复后安装成功，中文广播输入实测可用，用完恢复原键盘。

应用分身选择框：国产 ROM 的应用分身使微信与微信小号共用同一包名，启动时弹出「选择要使用的应用」选择框（微信 / Ⅱ·微信），自动化若不处理会卡在选择框。修复：`open 微信` / `open 微信小号` 启动后检测选择框节点，按目标账号点选对应入口。实测进入小号并完成消息发送。

**实测验证。** 配对成功；连接成功，设备为安卓 16，电量 92%；截图 1260×2800 验证通过，画面确认「当前已连接」。构建期 mock 测试 8/8（转发器回环、隧道 CONNECT 格式、UIA XML 解析、键码/包名映射、ADB 二进制可用）。

---

## 组件六：「眼睛」——结构化屏幕共享（已落地，v1.2.0）

**需求。** 「能不能建个眼睛，不要只通过截图来进行视觉化控制手机？这样感觉很笨，还会产生大量的截图文件，磁盘又满了。」「就是全程视觉结构共享屏幕的那种意思。」

**技术设计。** 视觉主通道从像素切换为结构：

1. **结构层（已具备）**：UIAutomator 元素树——每个元素的文字、描述、类型、边界、可点击性。按文字找按钮、点完等待目标文字出现，全程零截图。单次 dump 实测约 1–3 秒。
2. **常驻眼睛层（已装并开）**：手机内无障碍服务 Agent，结构快照 + watch 缓存 + `dispatchGesture` 触点 + 设备端小截图，经尾麟 socket 同步到云端 eyesd 暖连接；快照 0.13–0.41s、点击 0.44–0.85s（2026-12-13 实测）。
3. **截图降级为兜底**：仅在结构层失明时使用（游戏、视频、Canvas 类界面）；单个滚动临时文件反复覆盖，不囤积，磁盘占用恒定。

**状态。** 眼睛已并入默认视觉与触点通道；槽位耗尽多次实录、heal 自动恢复兜底，APK v1.2（槽位 8 + SoTimeout 60s）源码入仓、**待机主点安装**。决策层（结构/像素 → 策略表/模型 → 触点）见 `docs/decision-loop.md`；canvas 面 0 元素靠小截图闭环 1.44–3.45s 起，1 秒闭环诚实标注做不到。PC 侧同理：UIA 元素树已是主通道，截图只作验证。

---

## 组件七：云端微信 KK 与 QQ 音乐卡（补记，2026-12-13）

**KK 意图分流。** 云端微信小号（KK）回复链做意图分流：
轻量媒体（发语音/表情/图/发歌）直接执行、不先发文字
认领，成功后不补文字说明，失败才一句说差在哪；实质
聊天走快道/分析分道。版本演进与三层同步（运行时
STYLE + 风格卡 + hook 提示）见 `docs/wechat-bot.md`
补记一节。原生功能优先：发歌/视频/文章优先微信原生
卡片，未验证不声称。

**QQ 音乐卡。** 点歌发歌走 QQ 音乐 API 搜正确版本 +
微信原生音乐卡，2026-12-13 实测通；微信里发歌只发
QQ 音乐卡，不发 Spotify 链接（机主群里令）。成功以
回读消息列表验回为准，不以发送接口返回为准。

**金铲铲实录入口。** 安卓 canvas 对局驱动（触点圆点
可见、站位拖拽、卖子/捡球/卡利息、海克斯、选秀）与
7 把战绩、Clash TUN 断通道事故、德玛西亚预设要点，
见 `docs/jinchanchan-2026-12-13.md`；前五未达如实记。

---

## 安全说明

- 电脑 SSH：密钥认证，防火墙仅放行尾麟网段 `100.64.0.0/10`，公网不可达；`administrators_authorized_keys` ACL 仅 Administrators 与 SYSTEM。
- 常驻 Agent：只监听本机回环，经 SSH 隧道访问；共享令牌两端文件收紧权限，永不打印、永不入仓库。
- 手机 ADB：无线调试配对制，未配对设备无法连接；连接端口随机轮换。
- 本仓库已清洗：无真实姓名、无用户名、无设备 IP、无邮箱、无令牌/密钥、无配对码、无群成员信息。代码中的 `<pc-tailnet-ip>`、`<phone-tailnet-ip>`、`<windows-user>` 为占位符，使用时替换为自己的值。
- 代发消息仅在机主明确要求时执行，口述内容原样发送；后台操控全程静音；动过的窗口/键盘状态事后恢复。

## 复现步骤（概要）

1. 电脑、手机、云端机器加入同一 tailnet，管理台确认全部绿点在线。
2. 电脑装 OpenSSH Server（GitHub Win32-OpenSSH 路线），防火墙限定尾麟网段，写入云端公钥。
3. 云端配置 SSH 经尾麟隧道连接，验证登录与 `whoami`。
4. 使用 `pc-control/pc.py`：先 `windows`、`shot` 只读验证，再 `open` / `activate` / `uia` 逐步放开动作；需要低延迟时跑 `install-agent.py install` 装常驻 Agent。
5. 手机开开发者选项与无线调试，配对码配对后 `phone.py connect <连接端口>`，`status` / `shot` / `uia` 只读验证。
6. 中文打字：PC 走剪贴板粘贴；手机装 ADBKeyboard（须机主同意），用完恢复原键盘。

## 性能数据汇总（仅实测）

| 项目 | 数字 | 条件 |
|---|---|---|
| PC 工具箱单动作 | 15–45 秒 | 多次 SSH 往返，尾麟链路 |
| PC 常驻 Agent 单命令 windows | 0.86–1.01s（Agent 侧 41–51ms） | 2026-12-13 真机，经中转机跳板 |
| PC 常驻 Agent ping / batch5 / shot | 0.84s / 2.60s / 1.98s | 2026-12-13 同日复验，无控制台窗口 |
| PC 常驻 Agent mock（构建期） | 70–230ms 墙钟，5 动作批量 100ms | 本地 mock，不冒充真机 |
| PC 截图 | 2560×1600 PNG | DPI 感知开启后 |
| PC UIA 元素树 | 微信窗口 176 个元素 | 单次读取 |
| 手机截图 | 1260×2800，约 172KB | 无线调试 ADB |
| 手机 UIA dump | 约 1–3 秒 | UIAutomator |
| 手机工具 mock 测试 | 8/8 通过 | 构建期 |
| 眼睛结构快照 | 0.13–0.41s | 2026-12-13 第二轮，缓存档 |
| 眼睛点击落地 | 0.44–0.85s | dispatchGesture，中转线路 |
| 小截图 415×924 | 1.0–2.6s | 设备端 JPEG |
| health 全量自检 | 2.45–3.11s | adb+眼睛+电量+前台 |
| 端口全段扫描发现 | 44.6s | 借道中转机扫临时端口段 |
| v1.2.0 离线测试 | 12/12 通过 | 分配器/预算守卫，不碰手机 |

## 附录：错误日志索引

正文各组件已内嵌完整错误与修复，此处仅索引便于检索：

- `The requested operation requires elevation` → 组件二
- DISM `Operation Running [oooooo` 长时间无推进 → 组件二
- `Input redirection is not supported` → 组件二
- session 0 GUI 不可见 → 组件三
- DPI 逻辑/物理分辨率坐标偏差 1.5 倍 → 组件三
- `AppActivate` 返回 False → 组件三
- `-WindowStyle Hidden` 仍闪控制台 → 组件四
- `proxy closed during CONNECT` / 电脑灰点掉线 → 组件一
- `error: protocol fault (couldn't read status message)` → 组件五
- screencap 警告行污染 PNG 头 → 组件五
- 国产 ROM 后台启动应用不到前台 → 组件五（待解）
- `INSTALL_PARSE_FAILED_NOT_APK`（ADBKeyboard 下载地址 404）→ 组件五
- 应用分身选择框拦截启动 → 组件五

## 已知待办（v1.2.0）

- 眼睛 APK v1.2 待机主点安装（vivo 安装拦截需身份验证）；装上前槽位耗尽靠 heal 自动恢复兜底。
- 整机重启全链路未实测；开机自举链为推演，见 `manuals/keepalive.md`。
- `cmd_shot` 总预算守卫真机复测待回填（离线测试已过）；canvas 闭环优化（区域裁剪/设备端判定/开环批量）未做。
- Mac 分支仍待补测（见平台分支总览）；金铲铲前五未达、第 7 把名次待 Clash 关闭后确认（见 `docs/jinchanchan-2026-12-13.md`）。

## 许可

MIT
