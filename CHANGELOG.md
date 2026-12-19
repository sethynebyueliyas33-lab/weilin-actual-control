# Changelog

本项目遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased] - 2026-12-18

- Guard egress flap classification (new-connection down vs tunnel
  down vs genuine logout), KK login-age keepalive (>=72h warn,
  trust-invalid immediate QR), 6h full-scan + promise ledger,
  media-send lessons (caption trim readback, container /tmp 64M
  compress-first, running != landed), disk guard 68%/70% rule.
  See `docs/guard-egress-kk-keepalive-2026-12-18.md`.

## [1.2.0] - 2026-12-13

自愈三件套 + 触点全 dispatch + 保活核验体系 + 决策闭环文档。
硬标准不变：指令到落地 ≤45s、不重复操作、单驱动。眼睛 APK
本体 v1.2（versionCode 3）与仓库版对齐；APK 待机主点安装，
整机重启未实测。详见 `RELEASE-NOTES-v1.2.0.md`。

### 下午增量（2026-12-13，金铲铲 7 把 + 通道事故）

- **金铲铲大橘大利 7 把实录**（`docs/jinchanchan-2026-12-13.md`）：
  战绩 7/6/6/8/8/7，第 7 把 4-2 血量 45 时 Clash 断线
  名次未确认，前五未达如实；触点圆点可见
  （show_touches=1 + pointer_location=1 双开回读，代价
  顶部按钮偶被坐标条挡）；站位拖拽落格坦克前排射手
  后排、卖子（信息页出售实测）、捡球点法球金球优先、
  卡利息 10–50、3-2 升 6/3-6 升 7/4 阶段冲 8、合装备
  拖到棋子生效、选秀屏障后点中心、海克斯 2-1 定方向/
  3-2 补短板/4-2 增援；输因囤金 67 没转战力/装备晚/
  备战席满/眼睛卡 51 秒丢回合；阵容码导入按钮点不开
  疑需剪贴板，未编造阵容码。
- **抖音学习德玛预设摘入**：十一德玛 13 能量只能未知场
  （与缺卡黑名单含流浪的救世者/时间引擎保险的冲突如实
  标注）、棋子表、运营线、瑞兹装备（朔极+纳什+珠光）、
  选秀优先级、没铲转七德玛薇恩；未核实项标注。
- **Clash TUN 断通道事故**：手机 Clash TUN 抢尾麟路由，
  ADB/眼睛双路断；heal relay 失败分型；heal 15557 被
  kk ssh mux 占用判非己不接管的边界 bug 定位（应走
  顺序试口分配器另挂）；无线调试端口 39689 与无线不掉
  要求（常开/白名单/wifi 不休眠/对局不开 TUN）。
- **README 过时项补齐**：Windows 已恢复常驻代理真机
  实测（windows 1.01s、ping 0.84s、batch5 2.60s、shot
  1.98s）替换停用/mock 口径；安卓调试速度数据在性能表；
  KK 意图分流与 QQ 音乐卡（2026-12-13 实测通、微信发歌
  只发 QQ 音乐卡）补记；phone SKILL 补 heal/槽位/端口
  发现/Clash TUN/show_touches。

### 新增

- **分析/决策闭环文档**（`docs/decision-loop.md`）：三档决策
  （本地策略表/本地判定/模型决策）延迟差、结构面闭环
  0.57–1.26s、canvas 面 1.44–3.45s 起的诚实上限；金铲铲
  大橘大利首局实录（稳定门第 8 名）短板与下局检查清单；
  大橘大利策略库要点（黑名单 10 张、传送门能量、运营节奏、
  疯狂射手专线）。
- **保活核验体系**：核验表两轮回读（adb_wifi=1、always-on
  VPN lockdown=0、白名单、bucket=5、RUN_IN_BACKGROUND allow、
  通知监听绑定、wifi_sleep=2、插电常亮 7、熄屏 600000）；
  重启关无线调试硬限制与眼睛自举开机链推演（未实测标注）；
  恢复对比表。见 `manuals/keepalive.md`。
- **坐标与触点正手册**：触点分型（结构/canvas/视频面）、
  canvas 格点校准法、按压式点按、坐标换算 ×3.03。
- **安卓平台页按实测重写**、README 架构图（眼睛+ADB 双路、
  中转、heal 自愈环）与目录树补齐、weilin-guard skill 补
  核验清单与恢复决策树。

### 修复（第二轮实测 + 代码债）

- **端口再轮换 37477 → 39689**：借道全段扫描候选
  10191/19439/27183/39689 逐个 adb 验活命中；中转本地口
  15557/15559/15560/15561 全被陈旧转发占，人工挪
  15660/15661 接上。
- **heal 备用中转口顺序试口分配器**：不再写死 15560/15561，
  15560 起成对递增跳占、挂失败试下一对、成功写 state；
  主口 eyes 被占整对走分配器；接管主口时 state 切回主口对；
  `_spawn_relay` 失败必杀自己挂的 ssh；relay pid 记真值。
- **phone `cmd_shot` 总预算守卫**：eyes shot 超时 fallback
  57s 破 45s 硬顶事故修复——单 deadline（默认 20s，`--full`
  45s），失败先判剩余、<8s 不进 fallback，各段超时按剩余
  切分。离线测试 12 项全过
  （`phone-control/tests/test_v120_offline.py`），真机复测待回填。
- **眼睛槽位耗尽多次**（对局期间）：force-stop + 无障碍
  关→开恢复，health 2.45–3.11s、快照 0.13–0.41s、点击
  0.44–0.85s、小截图 1.0–2.6s 第二轮延迟入档。
- **金铲铲对局实录**：微信授权登录、稳定门、疯狂射手卡组
  （能量 7≤8、黑名单全避开）、血量 95→77→32→19→6 第 8 名；
  短板如实记（没捡球/装备没合没上主 C/备战席满/升 8 太晚/
  canvas 闭环超 1s/槽位楔死打断）。见
  `docs/android-debug-2026-12-13.md` 第二轮。

### 修复（第一轮调试线）

- **速度**：see/screen/find/wait-text/tap-text 改眼睛快照优先
  （5.2–6.0s → live 0.85–1.07s/缓存 0.11s）；快照缓存 30s
  报旧结构改 live 绕缓存+5s 上限；eyesd 命令连接加 12s 超时
  防死连接挂锁（shot >60s → 2.3–3.8s）；shell 缓存 serial、
  ensure 先查 adb devices；ping 改测中转 RTT（中位 505ms）。
- **触点**：swipe/flick/fling/longpress/edge 全改眼睛
  dispatchGesture 优先（原 adb motionevent），桌面实测换页/
  编辑态真生效；棋盘禁 adb 注入规矩不变。
- **眼睛槽位耗尽**：APK 连接槽位 4 被半开死连接占满
  （Recv-Q 51、gesture/ping 全挂）；现场 force-stop+无障碍
  静默重启恢复。APK v1.2 源码槽位 8+SoTimeout 60s 已构建，
  安装待机主点身份验证；heal 新增 eyes_recover 自动恢复、
  check 不再掩盖眼睛楔死、快照验活要求元素 >0。
- **端口变化自动发现**：中转口被 mux 占住且手机端口过期时
  不再放弃——借道悉尼扫临时端口段、候选 adb 验活、
  备用本地口另挂（第二轮改顺序试口分配器，见上）。实测全段扫 44.6s 唯一命中。
- **自启/静默核验**：尾麟常开 VPN+白名单+standby 豁免+
  状态通知静默；眼睛无障碍绑定+通知 ignore；无线调试
  常开+7 天超时。整机重启未实测（标注）。
  全文见 `docs/android-debug-2026-12-13.md`。

### 新增（2026-12-12/13 实战沉淀）

- **Windows 常驻代理真机落地**：OpenSSH 可选功能安装、
  防火墙 profile、VM 直连断走云端机中转、命令行太长
  分块写入，错误/修复成对；实测单指令 0.86–0.92s
  （旧通道同日 14.7s）、5 动作批 2.84s、截图 3.0s。
  见 `manuals/troubleshooting.md`。

- **触点失控根因与修复**：adb shell input 注入在象棋
  棋盘层中途失效（菜单有效棋盘无效），眼睛 APK
  dispatchGesture 稳定；phone.py click/tap 改眼睛优先、
  adb 回退，连验 3 步 + 83 步赢局全程验证。
- **象棋人机测试全程**：10 局（36 输/28/20/22/16/32/
  38/36/55 弃/83 赢），送车陷阱、触点冻结清缓存续局、
  vivo AI 浮窗停用、速度数据（eyes click 约 0.55s、
  截图回读约 15s 瓶颈、平均约 38s/步）。
- **无线调试端口变更**：43047→41389 旧端口重连失败
  分型，守护自动中转按新端口覆盖；stale ssh mux 占
  中转端口按精确 PID+cmdline 核验清理，禁 pkill
  模式匹配。
- **前台抢占与单驱动**：抖音被其他任务拉到前台实录；
  安卓单驱动归尾麟窗口，其他任务转派不直接驱动。
- **云端慢回复修复**：ack 闸门反转、type49 分类、
  模型全挂 ack 兜底，实测 ack 2.53s。
- **微信全功能首轮登记**：通过 6 / 部分 1 / 受限 1，
  未验证不声称。见 `docs/wechat-bot.md`。

- **审批卡洪水根因与铁律**：常驻守护周期调用 `tailscale status`
  约每 37 秒触发一张手机确认卡（approval_denied 实录）；禁止
  周期查 status，改 TCP 探活推断；连接器 down 抹身份绝不断开。
  见 `manuals/troubleshooting.md`、`skills/weilin-guard/`。
- **Windows 入口被挡分型**：22 超时=防火墙丢包，OpenSSH 只勾
  专用、tailnet 网卡属公用 profile 为典型坑；Windows 控制
  改为可选模块+停用开关设计（守护不探 PC）。
- **安卓双路通道与中转恢复**：眼睛/ADB 独立探活；VM 路径断时
  经同 tailnet 云端机 SSH -L 中转 ADB，实测恢复推图换头像。
- **云端微信运维**：改名/头像走安卓本地+云端双验；掉线分型
  （出口故障≠真掉线、排队不丢、扫码二维码生成口径）；
  群发送引用规则与回读 localId 验回。见 `docs/wechat-bot.md`。
- **守护演进**：环境替换兜底拉起、alerts 防重复报、出口借道
  巡检重挂、停用标记短路。见 `manuals/keepalive.md`。
- **单驱动与汇报**：同机单驱动、跨窗口转派回执原窗口、
  批量逐项报进度。
- **游戏/画布类应用操控**（天天象棋人机两局实测）：画布
  0 无障碍元素、格点坐标实测校准+绿点核对；普通 tap/click
  游戏不认，必须按压式点按 `input swipe X Y X Y 150`、
  两次按压落子；未完成对局弹窗同理；触摸层中途冻结
  杀进程重进恢复、局面不丢；ADB/眼睛双路交替断与重连
  分型；落子验步数递增、非法目标静默忽略；中炮对屏风马
  车一平二送车陷阱连踩两次的落子前检查；长操控电量
  41%→22%/小时；screencap 落盘 pull 与小图坐标 ×3.03。
  见 `manuals/troubleshooting.md` 游戏一节、
  `phone-control/SKILL.md` 按压式点按规则。
- **安卓通道自动中转维护**：通道老掉根因是 VM 直连手机
  路径断、手机本身活着（云端机探活 open 可证）；守护
  直连失败且探活 open 时自动挂 SSH -L 固定本地端口
  中转、adb 验活判 OK 不误报；已有监听接管防重复、
  进程只按 PID 精确管理（pkill 模式匹配误杀自己
  实录）。见 `manuals/troubleshooting.md` 自动中转一节。
- **触点失常日志**（天天象棋续录）：通道通、菜单层认
  按压，但棋盘层触点整体不认、选中绿点卡死不释放，
  步数不变；tap/眼睛 click/120–300ms 按压/拖拽/
  杀进程重进两轮均无效。判断为游戏棋盘层触摸状态
  卡死，非通道断、非坐标错；dispatchGesture 轨迹、
  motionevent DOWN/UP 分离、清缓存、弃旧局、重启
  手机为待验证方向；触点失常与通道断分型报告，
  禁止让机主手动点屏验证。见
  `manuals/troubleshooting.md` 触点失常一节。

## [1.1.0] - 2026-12-11

速度第一档 + 眼睛并入 + 默认微信2。机主立硬标准：指令到落地
≤45s、不重复操作、一遍打通。

### 新增

- **速度标准文档**（`docs/speed.md`）：45s 硬顶与预算守卫、不重复
  操作机制、借鉴项目清单（scrcpy 设备端编码、openatx/uiautomator2
  + minicap/minitouch 常驻 agent 通道）、改前/改后实测延迟表。
- **常驻眼睛正式并入默认视觉通道**：APK 已装并开无障碍，结构
  事件推送；新增 `shot` 命令（设备端降采样 JPEG，待机主身份
  验证装新版）；眼睛源码入仓（`phone-control/muse-eyes-src/`，
  令牌不在仓内）。
- **`phone.py record`**：视频面实录（设备端 H.264，720×1600）。
  视频播放页眼睛结构 0 元素结论入档。
- **默认微信2**：系统默认使用设为分身应用，永不弹选择框；
  `open 微信` 进分身，打开耗时 11.3s → 3.67s。

### 错误日志

- 全屏 PNG 截图约 40s（原始像素过中继）；vivo 安装拦截需机主
  身份验证；父子代理同机撞车；安卓 16 剪贴板 shell 不可读及
  粘贴读取法。详见 `docs/speed.md`。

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
