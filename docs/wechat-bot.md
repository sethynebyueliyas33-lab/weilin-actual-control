# 微信 BOT 窗口（双通道：ClawBot + 真机私聊监听）

机主需求（2026-12-11）：在微信里建一个接入 Muse 的 BOT 聊天
窗口——在微信里发消息，直接转到 Muse；Muse 的回复回到那个
微信窗口。随后加码：普通好友私聊小号也要通；最终拍板就在
安卓真机上搞，尾麟 + 底层控制（ADB/无障碍眼睛/通知监听）
自己操控。

## 根因（实测 + 全网核查）

iLink（微信 ClawBot 插件）扫码绑定的**不是账号本人**，而是
一个独立的 bot 身份：绑定后它作为「微信ClawBot」联系人出现
在扫码账号的会话列表里。后果：

- 普通好友私聊小号（大号→小号）**不进桥**，inbox 永远空；
- 只有发给「微信ClawBot」窗口的消息进桥；
- 回复必须携带入站消息的 context_token；对方没先发过消息时
  `send` 直接 HTTP 409：`user must message the bot first`；
- bot 只能被动回复、不能主动推送；只支持一对一，不进群。

这是平台设计，不是配置问题。证据：桥的 409 原文；社区
教程同口径（绑定后是普通联系人、先发一条解锁
context_token、只能回复不能主动找人）：
<https://dpharness.com/plugin/zyk-hj/dsh-chat-bridge>

allowlist 里的 wxid = 扫码账号本人（两个 binding 同值是因为
大号桥与小号桥扫的都是机主自己的账号体系）。

另一个真 bug：新增 binding 后旧的 `wx-bot run` 进程不带新
binding，必须重启进程，否则 poll 永远不跑、inbox 永远空。

## 最终形态：双通道，一个入口

监听 hook 5 秒一轮，双路检测，有新消息唤醒 Agent 侧聊处理，
只认机主本人，陌生人不执行不回复。

### 通道一：ClawBot 窗口（官方接口）

1. 桥上建 binding（`xiaohao`），机主用**微信2（小号）**扫码
   确认。扫码账号决定 BOT 落在哪个账号，必须用小号扫。
2. 机主在小号的「微信ClawBot」窗口发消息 = 下指令。
3. Agent `inbox pull` 领取 → 执行 → `send --binding xiaohao`
   纯文本回窗口 → `inbox ack`。
4. 实测（2026-12-11）：窗口发测试消息，10 秒内进 inbox，
   回复在窗口可见，端到端通。

### 通道二：普通好友私聊小号（真机闭环）

1. 常驻眼睛 APK 增加通知事件捕获
   （`TYPE_NOTIFICATION_STATE_CHANGED`）：微信新消息通知的
   标题/正文进队列，`{"cmd":"notifs"}` 排空。
2. hook 轮询排空并过滤微信包名，payload 带发送者与正文
   唤醒 Agent；正文被折叠截断时进会话小图截图读全文。
3. 回复走真机触点：打开微信2（默认直进分身）→ 进会话 →
   打字 → 发送 → 截图验气泡。
4. 实测：通知捕获链已用真实应用通知验证；大号→小号的
   实时触发等机主下一条消息验证（大号不在这台手机上，
   无法自发自收）。

## 备选路线评估（未采用）

- VM 装 Linux 微信/网页微信登小号：异地新设备 + 数据中心 IP
  登录，风控/封号风险高；网页版多数账号已不可用。
- 云手机/模拟器登小号：模拟器特征 + 异地登录同样高风险，
  外部云手机还要花钱。真机已全控，没必要拿号冒险。
  参考：<https://www.shuhaiyun.com/asy/299485.html>

## 安全边界

- 只认机主本人；陌生人消息不执行、不回复。
- 不接好友、不主动给任何人发消息；回复只回原窗口。
- 登录态过期不自动重登，报机主用小号重新扫码。
- 凭据只在桥的本地状态目录，不进仓库、不进聊天。

## 状态

- 双通道 hook 已启用，干跑静默通过（约 2.3 秒一轮）。
- ClawBot 通道端到端实测通；私聊通知通道机制通，
  实时触发待机主消息验证。
- 眼睛新版（通知捕获 + 设备端小图截图）已装并开无障碍；
  小图截图 22 秒 → 约 2 秒。

## 云端全权接入项目调研（2026-12-11 追加）

目标：大号给小号发消息 = 云端 Agent 直接收到并回复，
不依赖真机/尾麟常在线。逐个核查结论如下（价格为调研时
公开标价，未下单；登录小号前须机主确认风险）。

| 项目 | 收好友私聊 | 登录 | 封号风险 | 价格 | 维护 | 本 VM 可跑 |
| --- | --- | --- | --- | --- | --- | --- |
| Gewechat（iPad 协议） | 能 | 扫码 | 中（异地 IP 易封，要求同省服务器） | 框架免费，第三方 token ¥50–100/月 | 官方仓已声明「因相关法律原因不再维护及可用」 | 否：需 Docker 特权容器（本机无容器运行时）、推荐 4 核 8G，且出口 IP 非同省 |
| Wechaty + PadLocal | 能 | 扫码 + 付费 token | 中 | 约 ¥200/月、¥1200/年（另有 ¥299/年说法） | puppet 2022-06 后无发布，Wechaty 本体停滞 | Node 可跑，但 token 付费且上游停维护 |
| WeChatFerry / ComWeChat / vxbot 类 | 能 | Windows 微信客户端扫码 | 中（DLL 注入） | 免费 | WeChatFerry 已归档，锁微信 3.9.x | 否：必须常开 Windows + 指定版本 |
| wxauto | 能（轮询） | Windows 客户端 | 较低（UIA） | 免费 | 2025-10 停维护，微信 4.0.5 改 Qt Quick 后读不到控件树 | 否：Windows 专属且已失效 |
| itchat / itchat-uos / Web 协议 | 能（老号） | 网页扫码 | 高 | 免费 | 已弃；2017 年后注册账号登不了网页版，UOS 绕法 2022 年初失效 | 能跑但登不上 |
| 企业微信 / 微信客服 / 公众号 | 不能以小号身份收私聊 | 企业主体开通 | 无（官方） | 免费起，服务号认证 ¥300/年 | 官方维护 | 能跑，但身份变成企业/公众号，不是小号本人；企微机器人只对内部成员，外部个人微信无双向回调 |

证据：

- 个人微信无官方 API，五大官方 API 家族均不含个人号：
  <https://wechatapilabs.com/guide/wechat-api-overview/>
- 协议分类与风险（Web 高 / Pad 中 / PC Hook 中 / 安卓 RPA 较低）、
  PadLocal ¥200/月：<https://hydraxman.github.io/2026/03/05/openclaw-wechat-integration/>
- Gewechat 停维护声明、Docker 特权部署、4 核 8G 推荐：
  <https://@github.com/nobodycareme/-Gewechat>
- Gewechat 必须同省服务器：<https://toolerific.ai/ai-tools/opensource/alex-oos-ai-wechat-bot>
- 项目死亡清单（ItChat/Wechaty/wxauto/WeChatFerry/ItChat-UOS/
  PadLocal 最后维护时间）：<https://blog.liuyc.uk/2026/11/05/WeChat-Web-Watcher>
- wxauto 停维护与微信 4.0 控件树失效、WeChatFerry 锁 3.9.12.51（微信版本号，非 IP 地址）：
  <https://yage.ai/share/wechat-uia-platform-feasibility-survey-20260327.html>
- 企微官方机器人不支持外部个人微信双向对话：
  <https://www.cnblogs.com/taoshihan/p/20356242>

### 排序推荐

1. **维持真机双通道（现行）**：零成本、已实测、封号风险最低。
   代价是依赖安卓机在线。
2. **付费 iPad 协议（真要云端独立时）**：PadLocal 或 Gewe
   第三方 token ¥50–200/月 + 同省服务器。能真收好友私聊、
   云端常驻；代价是付费、异地/协议风控封号风险中、
   上游停维护随时可能断。需机主付费并用小号扫码。
3. **企业微信/公众号（换身份）**：官方零封号，但对话对象
   不再是小号本人，不符合「小号等于 Agent」的要求。

一句话：免费、云端、收好友私聊、还维护着的项目，
2026-12 调研时不存在。

## 第二轮深挖（2026-12-11 追加）：fork/商业协议/云手机/模拟器/注入

机主补充：云手机、模拟器都可。逐个核查（价格为调研时公开
标价，未下单；登录小号前须机主确认风险）：

| 方案 | 收发好友私聊 | 登录 | 价格 | 维护 | 封号风险 | 本 VM 可跑 |
| --- | --- | --- | --- | --- | --- | --- |
| WTAPI（托管 iPad/Mac 协议 SaaS） | 能，HTTPS+Webhook 回调 | 注册领 token，控制台扫码 | 单号 ¥80/月（年付 ¥960、季付 ¥285），7 天全功能试用 | 在运营，公开价格与风控规范 | 中：协议风控，建议号龄≥3 个月、实名、忌分身多开；新设备 1–3 天朋友圈受限 | 能：纯 HTTPS 调用，无需自建 |
| GeWeAPI（Gewechat 商业版） | 能，HTTP+回调 | 注册取 token，后台扫码得 app_id | 控制台公示（调研未见公开单价） | 在运营（协议更新 2026-10） | 中：同 iPad 协议 | 能：纯 HTTP 调用 |
| wechat2ipad 协议（源码/租用） | 能，WS 消息同步 | 扫码 | 租 ¥200/月/号；私有化 ¥5k；源码 ¥10k；更新 ¥800/次 | 活跃（协议 8073 持续跟版） | 中 | 租用 SaaS 能调；私有化部署条件未核 |
| 云手机（红手指/雷电云/VMOS） | 能：真安卓环境装微信+眼睛 APK/无障碍 | 云机内扫码/账密登录小号 | 红手指 VIP ¥38/月、年卡活动 ¥216；雷电云标准型 ¥39/月；VMOS 按量 $0.005/分钟起 | 商业运营中 | 中高：云机 IP 段+设备指纹集中，微信对云手机环境风控严；到期清数据 | 不占 VM；需 ADB/API 接入（红手指支持 ADB/Root，高阶功能分级收费） |
| 本 VM 跑模拟器（waydroid/redroid/雷电/MuMu/Genymotion） | 理论能 | 扫码 | 免费/Genymotion 付费 | waydroid/redroid 维护中 | 高：模拟器特征+数据中心 IP | 否：实测本机 x86_64、无 /dev/kvm、无容器运行时、可用内存约 1.8G；waydroid 需内核模块，redroid 需 Docker，雷电/夜神/MuMu 是 Windows 版 |
| LSPosed 微信模块（微信Agent/WXEntry） | 能：进程内自动回复 | 真机 Root+LSPosed 启用模块，锁微信 8.0.80 | 免费版可用，VIP 打赏激活 | 活跃（2026-06 后新项目，跟版） | 中高：Root+Hook 特征，分身需单独勾作用域 | 不占 VM；前提是真机能 Root（现机未 Root，刷机有变砖/丢数据风险，须机主点头） |
| Frida/Magisk 注入 | 能 | Root 后注入 | 免费 | 工具维护中 | 高：注入特征明显 | 同上，需 Root |
| AutoJs/无障碍自动化 | 能（控件/坐标） | 真机开无障碍 | AutoJsPro 付费/破解版流传 | 原版停更 | 较低（与现行眼睛同类） | 已有自研眼睛 APK，等价且更贴合，不必引入 |
| 企业微信外部联系人 | 不能：官方机器人只对内部成员，外部个人微信无双向回调（2026 复核无新政策） | 企业主体 | 免费起 | 官方 | 无 | 身份不对，排除 |
| wxlink/wechat-link 类新项目 | 不能收好友私聊：全是 iLink Bot SDK 换皮 | 扫码 | 免费 | 活跃 | 低（官方 iLink） | 与现行 ClawBot 通道同物，无增量 |

证据：

- WTAPI 定价/试用/风控要求：<https://www.chuapi.com/>
- GeWeAPI 迁移与 token 流程：<https://pypi.org/project/opengewe/0.1.1/>
- wechat2ipad 租用/源码价格与跟版日志：
  <https://github.com/wechat2ipad/wechat-ipad-protocol>
- 红手指套餐与 ADB/Root：
  <https://www.gc.com.cn/news/2026yunshoujingxjbg.htm>
- 云手机横评与价格（红手指/雷电云/VMOS）：
  <https://multilogin.com/zh-cn/blog/top-cloud-phones-china/>
- waydroid 装微信的风控处理（IMEI 伪装、Root 检测封号）：
  <https://5eqn.vercel.app/2024/10/22/waydroid/>
- 微信Agent LSPosed 模块（自动回复、锁 8.0.80）：
  <https://github.com/Xposed-Modules-Repo/com.wechat.wechatai>
- WXEntry 模块（Root+LSPosed、分身作用域说明）：
  <https://github.com/vividbeacon43/io.github.vividbeacon43.wxentry>
- 企微官方不支持外部双向（复核）：
  <https://www.cnblogs.com/taoshihan/p/20356242>

### 第二轮排序推荐

1. **WTAPI 7 天免费试用（云端真收私聊的最短路）**：注册即得，
   纯 HTTPS+Webhook，本 VM 直接调；试用期验证大号发小号
   秒收+回复，通了再决定 ¥80/月。代价：小号扫码登录到
   第三方协议节点，封号风险中，须机主点头。
2. **云手机（红手指 ¥38/月起）+ 自研眼睛 APK**：真安卓环境，
   现行真机方案平移上云，不依赖家里安卓机在线；代价是
   月租+云机环境风控中高、ADB 接入可能要高阶套餐。
3. **维持真机双通道**：零成本最低风险，代价是依赖真机在线。
4. LSPosed 模块：能力最强但要 Root 现机，风险与收益不对等，
   除非机主主动要刷机。
5. 本 VM 模拟器：硬件条件不具备（无 KVM/容器/内存），排除。

一句话：能控制发消息的路有，且不止一条——最便宜的验证
是 WTAPI 免费试用 7 天，最稳的平移是云手机+眼睛 APK；
两者都要机主点头（扫码登录小号/付费）才动手。

## 2026-12-11 06:40 底层事件驱动升级（真机主线）

- 眼睛 APK v1.1 新增正规 NotificationListenerService（NotifListener）：
  系统通知事件 → 共享队列 → `{"cmd":"notifs"}` 排空 → hook 5 秒轮询
  唤醒 worker → 真机在 KK 窗口打字回复。回消息与跑其他任务并行分区，
  不截图轮询。启用：`enabled_notification_listeners` 写入 +
  `cmd notification allow_listener`；设置页显示「允许」。
- 实测：listener 连接后 active notifications 全量入队（含 shell 测试
  通知、无线调试通知 user=1）；hook 每 5 秒排空队列，空排空不等于坏。
- 止血实录：Lamin 未读 8 条（在？/回得慢/两条视频指令）逐条在 KK
  窗口回复并截图验绿气泡；视频指令分别转交点评与混剪侧聊。
- 坐标铁律：眼睛小图 415×924，点按全尺寸 1260×2800，换算 ×3.03，
  小图坐标绝不直接点（曾误进公众号/服务号）。会话行高约 175px，
  发送键 (1160,2555)，输入框 (565,2615)，返回 (70,190)。
- 项目调研：免费云端收私聊项目不存在（Gewechat/PadLocal 停维护、
  注入类要 Windows、网页版已死）；agent-wechat 协议自托管为备选，
  封号风险中高，未装。真机双通道为正路。

## 设计原则：砍掉中间层（2026-12-11 机主链路分析）

纯视觉转指令要过四五条链路：机主发消息 → 出口 VPN →
视觉转代码 → 转发其他聊天 → 反馈 → 再回机主，每层都丢
信息（链接截断、原文改写、上下文丢失）。目标架构就是砍掉
中间层：消息以代码/数据形态直达 Agent（协议/通知事件/
回调），指令原文 + 链接无损传递。免费云端/自建底层要
解决的正是这一层，而不是把视觉操控做得更熟练。

## 第三轮：免费路深挖 + 自建评估（2026-12-11）

机主定调：要免费的，不行就从底层架构自己建；不想让安卓机
常开机、不想只凭视觉操控回复。

### agent-wechat（thisnick/agent-wechat）实测

- 形态：开源（MIT）原生微信协议客户端，Rust daemon
  （`wx serve`）直连微信，不需要官方客户端运行；收好友
  私聊、事件推送、REST+WS API。不是 iPad 协议租用，
  是完整逆向的独立客户端。
- 部署：`npm install -g @agent-wechat/cli`，`wx daemon
  start` 无需 Docker（Docker 只是推荐隔离方式）。
- 本 VM 实测（2026-12-11）：daemon 成功启动，RSS 约
  28 MB，doctor 全 OK；建账号槽成功；`wx auth login`
  （含 `--force-qr`、交互式终端）约 1.6 秒返回
  `login_failed`、无二维码、无 serviceCode 明细。
  本机出口是数据中心代理 IP、DNS 返回 fake-IP，
  长连接域名 TCP 可达但 HTTPS 不通——登录请求大概率
  死在出口环境（机房 IP 风控或代理不兼容原生 socket）。
- 结论：软件本身免费、活跃（498 star、4 天前更新）、
  资源占用极低，卡点只在宿主出口 IP。换一台国内住宅/
  同省出口的常开机器（哪怕 1 核 1G）大概率就能扫码
  登录。封号风险：协议客户端中风险，异地机房 IP 叠加
  更高；登录前须机主扫码并确认。
- 证据：<https://github.com/thisnick/agent-wechat>、
  <https://thisnick.github.io/agent-wechat/start/run/>

### Gewechat fork / 其他开源 iPad 协议

- Gewechat 官方仓只剩 Java 客户端存档，服务端与 Docker
  镜像已撤，无可直跑的 fork 二进制；商业版 GeWeAPI 付费。
- wechat2ipad / yuntu-wechat-ipad 等活跃协议实现均为
  租用/源码付费（¥200/月起、源码 ¥5k–10k），无免费版。
- 结论：开源免费的 iPad 协议服务端不存在；免费路只剩
  agent-wechat 这类原生协议客户端。

### MuMu 模拟器宿主评估（机主问：MuMu 不是能用微信吗）

- MuMu 跑微信确实可以（ARM 转译），但宿主必须是
  Windows/macOS 且要虚拟化支持与数 GB 内存。
- 本 VM：无 /dev/kvm、可用内存约 1.8G、Linux，跑不了。
- AWS 悉尼 t3.micro（1 核 1G、Linux、无嵌套虚拟化）：
  跑 MuMu 不行，证据即规格本身（MuMu 12 官方要求
  Windows + VT-x/AMD-V + 4G+ 内存）。
- 免费服务器清单核查：Vyce mini-01（1 核 2G、网络层
  够不到 IPv4）、Hax IPv6 VPS（需机主 Telegram 注册）、
  Oracle/Azure/GCP 免费档均卡机主本人绑卡注册；
  无现成 Windows/大内存免费机。
- MuMu 云手机/云电脑：无长期免费额度，试用后付费，
  且云机环境风控中高。微信官方帮助页明示模拟器
  操作是封号因素之一：
  <https://help.wechat.com/cgi-bin/micromsg-bin/oshelpcenter?opcode=2&id=1208117b2mai141125rqqrjj&lang=en&plat=2&Channel=helpcenter>

### 安卓机本机 Muse app 中转评估（机主点子）

- 设想：安卓机上有 Muse app 同账号，KK 收到消息 →
  通知/分享/无障碍喂给本机 Muse → 同账号会话直达
  云端。Muse 各端同账号会话确实互通。
- 问题：把消息喂进本机 Muse app 仍要 UI 自动化
  （打开 app、点输入框、粘贴、发送），链路比现行
  「通知事件 → hook → VM」更长，且回复回 KK 还得
  再走一遍真机打字；分享入口是否接受微信文本分享
  未实测（单驱动者，手机线有专人）。
- 结论：不砍层、反加层，不采用。现行通知事件通道
  已是数据形态直达。

### 自建协议客户端评估

- 从零逆向微信协议：登录、心跳、长连接同步、加解密、
  设备指纹，单人以周/月计，且微信版本更新即可能失效，
  维护成本最高。agent-wechat 已是现成的自建成果
  （作者一周逆向 + 持续跟版），自己再建一遍无收益。
- 真正自建的落点是宿主与出口：给 agent-wechat 一台
  免费/已有的常开机器 + 干净出口 IP，daemon 28 MB，
  1 核 1G 足够。

### 第三轮结论

1. 免费路存在且只差宿主出口：agent-wechat daemon
   本 VM 已跑通到登录前一步，死在机房代理出口。
   下一步二选一：(a) 在已有免费机（如悉尼机，但
   境外机房 IP 风控更高）或机主电脑上跑 daemon
   扫码验证；(b) 机主提供一台国内常开设备/出口。
2. MuMu 路：无免费宿主，排除。
3. 自建协议：不重复造轮子，用 agent-wechat；
   自建部分是部署与事件接入层（daemon 事件 →
   Agent → 回复），登录通了即可接。
4. 保底仍是真机双通道（通知事件驱动，已通）。

## 悉尼机部署实测（2026-12-11）

- 宿主选定已有悉尼云机（1 核 1G）：装 Docker 跑
  agent-wechat 容器版镜像，API 本地端口 ready，
  二维码截图验活，机主用小号扫码。
- 扫码后登录加载阶段微信进程无响应被健康监控
  重启，重启后登录页已识别小号账号（头像+昵称），
  点 Log In 需手机端确认登录；确认前 auth status
  为 logged out。教训：1G 内存 + 盘 98% 时登录最脆。
- 持久化：会话数据与微信 home 均为 Docker volume，
  容器 restart 策略设 unless-stopped；API token 文件
  属主须与 CLI 运行用户一致（root 属主导致 CLI 401，
  改属主+600 后恢复）。
- 磁盘：6.8G 盘用 98%（剩约 180M），清 apt 列表/
  日志/journal 后剩约 394M（95%）；镜像本身 3.4G
  是大头，无悬空镜像可清。长期跑建议扩盘到 16G+
  （花钱项，机主拍板），并考虑加 swap。
- cookies/登录态保活体系：定时任务每 30 分钟检测
  尾麟节点、电脑/安卓机/悉尼机连接、agent-wechat
  登录态、wx-bot binding、X cookies 备份新鲜度、
  AWS 控制台登录态；正常静默，掉线自愈或报机主
  扫码/确认。

## 常驻动态守护（2026-12-11）
连接/cookies 维护不是定时任务，是 24 小时常驻动态守护：VM 上 systemd 服务 `weilin-guard`（Restart=always），正本与重装脚本在 `~/workspace/tools/weilin-guard/`（环境替换清 /etc 后跑 install.sh 恢复）。探活+自愈：Tailscale 30s、wx-bot 60s（进程死自动拉起；status 的 poll 字段不可靠，以进程为准）、电脑 SSH/安卓机/悉尼机 agent-wechat 容器 180s（容器死自动 restart、手机掉线自动 connect/warm）、X cookies 备份轮换 1h。状态变化写 alerts.jsonl，cron 只作拉起与转报兜底。实测：杀守护进程 systemd 自动拉起，杀 wx-bot 守护自动拉回。

## 设计原则：砍中间层（2026-12-11 机主定）

纯视觉转指令要过四五条链路：机主发消息 → 出口 VPN →
截图视觉识别 → 转成代码 → 转发其他会话 → 反馈 →
再回复机主。每层都丢信息，实测丢过视频链接（只转了
标题，原片定位不到）。目标架构：消息以数据形态直达
Agent，原文+链接无损，处理完直接回复。协议客户端
（agent-wechat）与通知事件通道都是这个原则的落地；
视觉只作验证，不作数据通道。

## 容器版修正与通道对比

- 早期记录「agent-wechat 无 Docker daemon」是错的：
  本 VM 跑通的是 npm CLI 壳，悉尼机实测为容器版，
  需 Docker + 镜像（约 3.4G），API 本地端口 6174。
  1 核 1G 能跑，但登录阶段最脆（见上）。
- 通道对比：真机双通道（ClawBot 窗口 + 通知事件）
  零成本、已通，依赖安卓机常开机；云端协议通道
  独立于电脑/手机开关机，iPhone 大号发小号云端直收，
  前提是容器与登录态常活——由常驻守护保活。
  两条并存，云端为主、真机保底。

## AWS 登录与加钥匙实录（2026-12-11）

想法：云端部署先要进已有悉尼机。实现链与错误成对：

| 错误 | 根因 | 修复 |
|---|---|---|
| SSH `Permission denied (publickey)` | VM 未存悉尼机私钥 | 控制台 Instance Connect 加公钥 |
| 保存的 root 密码被拒 | 密码已变更未更新 | 忘记密码重置，验证码走邮箱，机主点重置链接设新密码 |
| 登录后 EC2/IAM 跳 `billing/signup/incomplete` | 登的是另一账户，设置未完成/免费计划限制 | 实例在机主 Chrome 已登录的账户里，换该会话操作 |
| 终端打开后命令未执行 | 浏览器代理拒绝终端输入 | 换共享标签页任务执行，输出 `KEY_ADDED_OK` 验回 |

结论：多账户时先确认实例归属账户再登录；最高权限
IAM + 记住登录为机主定规。凭据只进安全储存，不进
聊天与仓库。

## 持续升级修复日志（不断联铁律）

机主定规：升级修复全程不断联、不影响正常使用；守护/容器
先保活再切换，手机操作避开正在用的窗口，静音不弹，
可能断联的操作先备回滚路。

| 项 | 实测 | 处置 |
|---|---|---|
| agent-wechat 登录 | 容器日志停在 `login_phone_confirm` 循环步进 | 等机主手机确认，不重启容器保住会话 |
| 悉尼机磁盘 | 6.8G 用 95%，剩 393M；Docker 2.3G、/usr 2.7G | journal 压至 20M、删临时截图；扩盘到 16G 需机主批（花钱） |
| 安卓 ADB | DOWN，守护重试 connect | 与手机任务单驱动协调，不双占 |
| 电脑 SSH | 离线（Tailscale 未连） | 守护盯恢复即报 |
| wx-bot muse | expired 需扫码，xiaohao 正常 | 报机主扫码，不动 xiaohao |

## 扩盘实录（2026-12-11）

EBS 卷 8→16 GiB（控制台 Modify volume，在线），SSH 在线扩：`growpart /dev/nvme0n1 1`（CHANGED size 14677983→31455199 扇区）+ `resize2fs /dev/nvme0n1p1`（on-line resizing，3931899 个 4k 块）。结果 df：6.8G/95%/剩 386M → 15G/44%/剩 8.2G。不断联不重启，Hysteria2 进程与 agent-wechat 容器（Up 30 分钟）全程存活。注：扩盘期间机器 load 曾冲到 48，SSH 明显变慢，systemctl 查询超时，进程级探活（pgrep/docker ps）可靠。

## 2026-12-11 登录崩溃根因与 swap 修复 + Termux 登悉尼

- 现象：扫码/确认登录成功进 chat 后约 2 分钟 WeChat 进程崩溃，health monitor 重启后回到 logged_out（LoginAccount），反复三次。
- 根因：t3.micro 909MB 内存、无 swap，WeChatAppEx 多进程反复拉起，load 冲 16-48，a11y 超时。
- 修复：加 2G swapfile（fstab 持久化），swap 吸收约 600MB 后 load 回落 0.4-0.9；重新 auth login，手机微信2点确认，auth status 保持 logged in；chats find/messages list 读到好友历史与链接，messages send 成功——云端收发端到端通。
- 安卓 Termux：官方 v0.118.3 arm64；中继 adb push 约 0.5MB/s；pm install 须放 /data/local/tmp（/sdcard fuse 被 SELinux 拒）；vivo 拦截点继续安装；pkg install openssh 10.6p2（镜像慢）；手机生成 ed25519 密钥，公钥经 /sdcard 导出加进服务器 authorized_keys，Termux 内 SSH 登录 whoami/hostname 截图验。

## 2026-12-11 KK 云端消息桥接通（Muse 整个接入微信）

- 现象：云端已登录、好友消息进数据库，但机主发消息无人回。
- 根因：只有登录和收发 API，没有事件→agent 桥；消息躺在 daemon 数据库里没人轮询唤醒。
- 修复：VM 侧 `kk_cloud.py`（SSH ControlMaster 复用连接，token 只在悉尼机本地读）轮询 daemon API：`GET /api/chats` 增量比对 lastMsgLocalId，新消息 `GET /api/messages/<chatId>` 取原文+链接，`POST /api/messages/send {chatId,text}` 回复。接入既有 hook（5 秒一轮）作云端主通道，wake 微信小助手侧聊直接执行、回复回 KK 窗口；ClawBot 与真机通知降为兜底，云端已回不重复。
- 坑：`GET /api/status` 的 loginState 显示 logged_out 不可信，登录态以 `GET /api/status/auth` 为准。
- 实测：机主 09:04 CST 两条消息云端已收，桥接通后回复送达；云端 poll 暖连接约 0.8-1.4s，send 约 5.3s（容器内 UI 发送），hook 一轮约 4.3s。带链接消息原文含完整 URL 无损（历史群邀请链接验证），实时链接轮待机主发一条验。
- 守护：weilin-guard 新增 kk_cloud_login 检查（180s，掉线告警不重启容器保会话）。尾麟状态只走 CLI，不弹确认卡。

## 2026-12-11 升级 agent-wechat native 4.6.0（最新版全功能接入）

机主令：去 GitHub 找微信最新版本放库里、所有最新功能全部接入。
上游 thisnick/agent-wechat（https://github.com/thisnick/agent-wechat），
镜像 ghcr.io/thisnick/agent-wechat-native:latest = 4.6.0
（revision 49e1525，与上游 main 一致；正式 release v4.5.0）。

- 现状查清：云端跑的是旧版 v2.4.1，4.6.0 镜像早已拉到悉尼机未切。
- 升级：停容器 → 备份 data 卷 + profile + compose/server.toml
  （悉尼 ~/kk-backup-20261211-pre460，data 20M / profile 120M）→
  旧容器改名 agent-wechat-native-241-rollback 保留 →
  同参数（host 网络、uid 10001、只读 rootfs、台湾出口 machine-id、
  token secret 挂载）起 latest 容器。compose.yaml 已改 latest。
  本机无 docker compose 插件，手动 docker run 重建，参数与 compose 一致。
- 结果：daemon ready，账号自动 reconnecting → online，免扫码；
  kk_cloud.py status logged_in，chats/messages 正常。
- 全功能面（wx CLI，kk_cloud.py wx 直通）：messages（文本/引用/@/撤回/
  拍一拍/图/文件/视频/语音/链接卡/音乐卡/名片/群接龙/转发/公众号文章
  抽 Markdown）、stickers（Saved 表情包列表/发送/保存/官方包）、
  moments（朋友圈读/赞/评论/发帖/下载）、favorites（收藏/标签/笔记）、
  chats（置顶/免打扰/折叠/已读）、contacts（备注/隐私/标签/好友请求）、
  groups（建群/改名/公告/成员/群昵称/二维码）、calls（语音视频通话）、
  transfers（待收转账列表）、events（事件流）、media-jobs。
  kk_cloud.py 新增 file/video/share/music/pat/recall/wx 命令。
- 实测：version 4.6.0；stickers list 读到 2 个 Saved 表情；
  moments list --limit 1 读到机主朋友圈视频帖；
  favorites list 报 profile_unavailable（409，待同步后复验，不假装通）。
- 坑：升级可改 data 格式、旧版打不开新 data，回滚必须连备份一起恢复，
  不能只切回旧镜像。掉线规矩不变：不发二维码，报机主手机点登录。

## 2026-12-12 云端运维实录（改名/头像/掉线分型/群发送）

### 改昵称与头像：云端做不到，必须走安卓机本地

- 事实：agent-wechat native 的 wx CLI 没有自改昵称/头像命令，云端无 GUI。
  资料变更只能在安卓机微信本地完成，云端负责回读核验。
- 实测流程（2026-12-12 两次成功）：头像图推到手机相册
  （`adb push` 到 `/sdcard/Pictures/` + 媒体库扫描广播）→ 微信
  「我」→ 个人资料 → 名字改名保存 / 头像从相册选图 → 裁剪确认 →
  双验：云端 `contacts lookup <self-id>` 的 `displayName` 已更新，
  且个人资料页截图显示新头像。只验一边不算完成。
- 错误日志：输入法组字状态下 ASCII 名字不会直接落进输入框，
  需点选候选词确认后再保存；保存前截图核对名字原文。
- 边界：只改小号自己的昵称和头像，不动签名、微信号，不发消息，
  不动大号。改名前先确认当前账号是小号再动手。

### 掉线分型：出口故障 ≠ 真掉线（铁律）

- 出口故障：云端机到微信服务器的网络出口断时，登录态是「未知」，
  不是掉线。此时绝不误报「点一下登录」；发送进队列不丢，
  出口恢复后自动重发并补回断线期间消息。
- 真掉线：`auth status` 明确 `authenticated=false` 且
  `connection=disconnected`，且出口正常，才判真掉线。
  默认只报一句等机主在手机点确认，不主动发二维码。
- 机主主动要求重新扫码时才生成二维码：触发 `auth login`
  （strategy 有 `saved-device` 设备信任确认与 `qr` 扫码两种）；
  登录 attempt 进行中再触发会返回 `operation_in_progress`（409），
  不要连环重试，先等当前 attempt 结束或取它已生成的二维码
  （容器内 qr 目录的 PNG）。相册扫码会被微信拒绝
  （「无法识别，可直接使用摄像头扫码」），必须摄像头扫。
- 恢复验回：`auth status` 为 `authenticated=true` +
  `connection=online` 后，再 poll 补回消息、drain 发送队列，
  三项都验才算恢复。2026-12-12 实测：扫码后约 1 分钟恢复，
  断线期间无积压、队列为空、无丢失。
- 登录态判据不变：看 `/api/status/auth`，不看 `/api/status`
  的 `loginState`（会误报 logged_out）。

### 群发送与验回口径

- 群回复必须引用原条（`--quote <localId>`）；主动公告才用
  `--no-quote`，不带引用会被桥拒绝（`quote_required_group`）。
- 发图、发消息一律回读消息列表验回：以回读到的 localId +
  `isSelf=true` + 内容原文为准，不以发送接口返回 `accepted` 为准。
- 发前核对群名与群 ID 对应关系，别发错群；群 ID 只用占位符
  记录在文档里，真实 ID 不进仓。
- 机主在群里要图要东西直接发，不等、不解释系统问题；
  配一句短的自然回复即可（2026-12-12 实测补发自拍图）。

### 单驱动与跨窗口转派

- 同一台手机同一时刻只有一个驱动者；父子代理、多个聊天窗口
  不许同时驱动同一台设备，撞车是已发生的真实事故。
- 跨窗口转派的任务（改头像、发群消息等）完成后回执原窗口：
  做了什么、验回证据（localId/截图/回读值），不在无关窗口汇报。
- 批量任务逐项报进度，不等全部完成再报；某一项卡住立刻报卡点。

## 2026-12-12 云端慢回复修复（ack 闸门）

- **现象**：云端小号收到消息后长时间无任何回应，
  机主体感「死了」；实质回复生成慢时更明显。
- **根因分型**：慢不在通道（poll 增量轮询正常），
  在回复链的 ack（先回一句确认收到）闸门逻辑反转——
  本应先 ack 再生成实质回复，实际等实质回复就绪
  才一起发；另有消息类型分类问题：type49 类消息
  被误分类，导致部分消息不进回复链；模型全挂时
  无兜底，ack 与实质回复双双缺席。
- **修复**：ack 闸门反转回「先 ack、后实质」；
  type49 分类修正进正常回复链；模型全挂时 ack
  兜底先行，实质回复恢复后补发，队列不丢。
- **实测验证**：修复后 ack 实测 2.53s 到达；
  实质回复随后送达并回读验回。只记时延数字与
  机制，不记录私聊内容。
- **教训**：体感速度 = ack 时延，不是实质回复时延；
  ack 链与生成链必须解耦，任一模型故障不得拖住 ack。

## 微信全功能首轮实操登记表结论（2026-12-12）

云端小号全功能逐项实操登记，结论口径：实测通过才
写通过，未验证不声称。

- **通过 6 项**：私聊收发、群聊引用回复、图片发送
  回读验回、改昵称/头像（安卓本地+云端双验）、
  掉线分型与扫码恢复、发送队列断线不丢恢复重发。
- **部分 1 项**：朋友圈——列表可读，发布链路部分
  环节受限，按实测范围使用，不夸大。
- **受限 1 项**：收藏列表接口报 profile_unavailable
  （409），待同步后复验，不假装通。
- 登记表持续更新：新功能先实操登记再写进文档，
  错误原文与正确结果成对留档。

## 2026-12-13 补记：KK 意图分流与 QQ 音乐卡

- **KK 意图分流**：轻量媒体（发语音/表情/图/发歌）直接
  执行、不先发文字认领，第一个输出就是媒体本身，成功
  后不补文字说明，失败才一句说差在哪；实质聊天走
  快道/分析分道，ack 闸门不回滚。三层同步：运行时
  STYLE/分类逻辑 + 风格卡 + hook 提示，改一处同步三处，
  配置生效以写入回读 + 运行时版本 + 行为测试三步验收。
- **QQ 音乐卡**：点歌发歌走 QQ 音乐 API 搜正确版本 +
  微信原生音乐卡，2026-12-13 实测通；微信里发歌只发
  QQ 音乐卡，不发 Spotify 链接。原生功能优先（发歌/
  视频/文章优先微信原生卡片/官方入口），成功路径登记、
  未验证不声称；发送以回读消息列表验回为准。
