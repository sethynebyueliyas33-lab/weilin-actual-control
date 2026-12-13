# 安卓调试线实测报告（2026-12-13）

通道：悉尼中转（adb 本地 15557 → 手机无线调试端口 37477，
眼睛本地 15559 → 手机 27183）；VM 直连路径当时断（15555 offline）。
单驱动、静音无弹窗；未发任何消息。目标：秒级、45s 硬顶。

## 1) 速度

修复前 → 修复后（同通道实测）：

| 动作 | 修复前 | 修复后 |
|---|---|---|
| `see` 结构 | 5.2–6.0s（走 uiautomator dump） | live 眼睛快照 0.85–1.07s；缓存 0.11–0.14s |
| `shot` 小截图 | 一次 >60s 超时 | 2.3–3.8s，94–98KB，415×924 |
| `click` 落地 | 1.27s（眼睛） | 1.10–1.39s（眼睛 dispatch） |
| `ping` | 15s 超时（测已断的直连隧道） | 5.08s；中转 adb shell RTT 中位 505ms |
| `health` | 5.83s | 2.46–2.49s |
| `warm` | — | 1.35s |

慢因与修复：

- `see/screen/find/wait-text/tap-text` 还在付 uiautomator dump 的钱，
  眼睛快照只要约 0.1s。改眼睛优先、dump 回退（`_fast_snapshot`）。
- 眼睛快照缓存 30s 会在切 App 后报旧结构（桌面上报抖音元素）。
  改 live 请求绕缓存、缓存上限 5s；live 约 0.9s 仍是秒级。
- eyesd 命令连接无超时：一根死连接挂住 readline + 全局锁，
  所有 RPC 排队（shot >60s）。命令连接加 12s 超时、过期重连。
- `shell()` 每次重探中转（约 1s/次）。进程内缓存已验 serial，
  失败才强制重验一次；`ensure_connected` 先查 `adb devices`
  （本地快查），中转抖动时不再误落到已断的直连转发器。
- `ping` 改测真正承载动作的路：中转 adb RTT + 眼睛 ping，
  直连隧道只做 3s 探活并如实报 down。
- `shot` 限时：眼睛 RPC 12s、screencap 回退各段收紧，
  总时长不再突破 45s 顶。

## 2) 触点（眼睛 dispatchGesture）

- click/tap：眼睛优先（原有），1.1s，`ok:true`。
- swipe / flick / fling / longpress / edge：原走 adb motionevent，
  本轮全部改眼睛优先、adb 回退（APK 本就支持 swipe/longpress/fling，
  带 easedPath 手弧）。游戏/画布棋盘禁 adb input 注入的规矩不变。
- 实测（桌面安全区）：swipe-up 1.16s 且页面真换（52→16 元素）；
  flick-down 0.83s；longpress 600ms 共 3.64s 且真进桌面编辑态
  （60 元素）；BACK/HOME 0.65–0.73s 回桌面验过。

## 3) 稳定性 / 自愈

当场抓到真故障：眼睛 APK 连接槽位只有 4 且客户端 socket 无超时，
中转掉线留下的半开死连接把槽位占满——27183 Recv-Q=51、
大量 CLOSE_WAIT，snapshot 缓存还活但 gesture/ping 全挂，
`settings put` 同值不重启进程救不回来。

- 现场恢复：杀本地 eyesd + `am force-stop` 眼睛 + 无障碍关→开
  静默重启，pid 换新后 health/see/click 全验通。
- APK 源码修复（v1.2，versionCode 3，已构建）：槽位 4→8、
  `setSoTimeout(60000)` 回收死连接、`setKeepAlive(true)`。
  **安装待机主在手机上点一次身份验证**（vivo 安装拦截，
  不绕过）；装上前由 heal 侧兜底。
- heal.py 修复：
  - `check` 不再让「中转 adb 通」掩盖眼睛楔死；快照验活要求
    元素数 >0（0 元素/包名 None 不再算 OK）。
  - 新增 `eyes_recover()`：adb 还通而眼睛楔死时直接
    force-stop + 无障碍重启 + 快照验活，不进端口扫描。
  - 中转重挂时同时转发眼睛端口（15559），不再只挂 adb。
  - **端口变化自动发现**：旧逻辑在中转口被 ssh mux 占住且目标
    端口过期时直接放弃。改借道悉尼在尾麟网内扫手机临时端口段，
    候选逐个挂中转以 adb shell 验活，新端口写回 state，
    本地改用备用口 15560/15561（phone.py 读 state 里的口）。
    实测：已知端口验活 0.9s；故意给错端口全段扫 44.6s，
    唯一候选即当前无线调试端口。
- eyesd 被杀后下一次 `see` 自动拉起：冷 6.04s、再测 0.11s，
  单实例无重复。`heal.py check` 0.20s OK；`heal.py relay`
  接管现有中转不重复挂。

## 4) 常用动作整批

微信2进 KK 会话 → 抖音 → 返回桌面，6 步整批 12.84s，
不发消息：`go kk-chat` 7.00s（开微信2+点会话行，眼睛 tap）、
`see` 0.57s（微信包名确认；聊天页结构 0 元素是已知树盲）、
`open 抖音` 2.12s、`see` 0.88s（抖音底栏元素确认）、
HOME 0.67s、`see` 1.60s（桌面底栏确认）。

## 5) 开机自启 / 后台静默核验

只读核验，未重启整机（重启项标注未实测）：

- 尾麟：`always_on_vpn_app=com.tailscale.ipn`（常开 VPN 即
  开机自启机制），有 BOOT_COMPLETED 接收器，前台服务运行中；
  deviceidle 白名单内、standby bucket=5（豁免）、
  RUN_IN_BACKGROUND / RUN_ANY_IN_BACKGROUND 均为 allow。
  状态通知 importance=2、SILENT、无声无震；health 通道
  importance=4（报错时可能出声，未改，留机主定）。
- 眼睛 APK：无 BOOT_COMPLETED 接收器，靠无障碍服务 +
  通知监听由系统绑定（已启用），即其自启机制；
  deviceidle 白名单内、standby bucket=5、后台 allow；
  POST_NOTIFICATION=ignore，完全静默、无通知记录。
  `am kill` 杀不掉（无障碍服务受系统保护，pid 不变）；
  force-stop 后 heal 静默重启已实测恢复（见第 3 节）。
- 无线调试：`adb_wifi_enabled=1`、`adb_enabled=1`、
  `adb_allowed_connection_time=604800000`（7 天）。
  vivo 重启后无线调试自动关是系统限制，未实测重启；
  端口变化由 heal 自动发现兜底（见第 3 节）。
- 尾麟进程未做杀进程实测：杀 VPN 会断当前通道本身，
  恢复不可控，标注未实测；其常开 VPN + 前台服务 +
  白名单/豁免即防杀证据。

## 待机主一步

眼睛 APK v1.2 已构建好，在手机上点一次身份验证完成安装，
槽位耗尽从根上消失；在此之前 heal 自动恢复兜底。
