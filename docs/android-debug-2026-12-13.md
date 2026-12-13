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

---

## 第二轮（同日续）：端口再轮换 + 中转口全占 + 对局实测

通道变化：无线调试端口 37477 → **39689**（旧端口 refused，机主在
手机上确认新端口）；悉尼全段扫描发现候选 10191 / 19439 / 27183 /
39689，逐个 adb 验活命中 39689（27183 为眼睛口，其余为其他监听，
开放 ≠ adb 的分型再次成立）。中转本地口 15557 / 15559 / 15560 /
15561 全被 ssh mux 陈旧转发占用（目标端口已过期），人工挪到
**15660 / 15661** 接上——写死一对备用口被实测证伪，代码债已修：
heal 改顺序试口分配器（15560 起成对递增、跳过有监听、写 state，
见下「代码债修复」）。

### 延迟（第二轮实测）

| 动作 | 实测 |
|---|---|
| `health` 全量自检 | 2.45–3.11s |
| 眼睛结构快照 | 0.13–0.41s（缓存命中档） |
| 点击落地（dispatch） | 0.44–0.85s |
| 小截图（415×924 JPEG） | 1.0–2.6s |
| eyes shot 超时 → screencap fallback | **57s，破 45s 硬顶**（事故，见下） |

### 事故：eyes shot fallback 57s 破顶

一次 eyes shot 超时后走 screencap fallback，eyes RPC 12s 超时 +
截图落盘 / pull / 转换各段串行累加，全程 57s。根因：`batch` 有
45s 预算守卫，单 `shot` 没有总预算。修复（v1.2.0）：`cmd_shot`
单 deadline 总预算守卫——默认 20s（`--full` 用 45s 硬顶），eyes
超时从预算切分；eyes 失败后先判剩余，剩余 <8s 直接报错换路、
不进 fallback；fallback 各段超时按剩余预算切分，且改直连已验
serial 的 adb（`shell()` 失败重试会把段超时翻倍）。离线测试覆盖
「预算近耗尽拒绝 fallback」路径。真机复测待下一轮驱动时回填。

### 眼睛槽位耗尽（多次）

第二轮对局期间槽位耗尽多次发生（旧 APK 槽位 4 + 无 SoTimeout，
中转抖动留半开死连接）。每次靠 adb 侧恢复：force-stop 眼睛 +
无障碍关→开（heal `eyes_recover()` 路径），恢复后快照验活。
对局被打断多次——根治仍是装 APK v1.2（槽位 8 + SoTimeout 60s +
keepAlive，源码已入仓，**待机主点安装**，vivo 安装拦截需身份
验证，不可远程绕过）。

### 保活核验（第二轮回读）

`adb_wifi_enabled=1`；`always_on_vpn_app=com.tailscale.ipn`、
lockdown=0；deviceidle 白名单含尾麟 + 眼睛；standby bucket 两者
均为 5（豁免）；RUN_IN_BACKGROUND allow；眼睛通知监听已绑定；
`wifi_sleep_policy=2`（永不休眠）；`stay_on_while_plugged_in`
改 7（AC|USB|无线插电常亮）；`screen_off_timeout=600000`
（10 分钟）。电量全程 91–100% 充电。整机重启仍**未实测**。
全文见 `manuals/keepalive.md`。

### 代码债修复（v1.2.0，离线测试 12 项全过）

- heal 备用中转口顺序试口分配器 `alloc_fallback_relay_pair()`：
  15560 起成对试、跳过被占、挂失败（口竞态）试下一对、成功写
  state；主口 eyes 被占时整对改走分配器；接管主口中转时 state
  记录切回主口对（防 phone.py 指着已死备用口）；`_spawn_relay`
  失败必杀自己挂的 ssh（漏杀会占死该对口）；state 里 relay pid
  改记真中转 pid（旧代码误记 mux pid）。
- phone `cmd_shot` 总预算守卫（见上事故节）。
- 离线测试 `phone-control/tests/test_v120_offline.py`：分配器
  跳占 / 达 15660 / 全占返回 None、spawn 失败杀 ssh、shot 预算
  拒绝 fallback、eyes 成功路径。不碰手机。

## 金铲铲「大橘大利」对局实录（同日，稳定传送门第 8 名）

首局完整对局驱动：微信授权登录（关注勾选未取消成、实名环节经
微信支付实名授权通过、隐私选项只留「参与排行榜」）→ 大橘大利
稳定传送门 → 卡组「疯狂射手」（暗裔之刃 3-5 / 2 星 C 位开局
2-3 / 反曲之弓 2-5，能量 7 ≤ 8，缺卡黑名单 10 张全避开）→
2-1 符文「破败之王」、4-2「剑之工匠」→ 血量 95（2-4）→ 77
（3-4）→ 32（4-4）→ 19 → 6 → **第 8 名，挑战失败**。结算截图
机主侧留档（不入仓）。

短板如实记（决策闭环分析见 `docs/decision-loop.md`）：

- 地上掉落球没捡（装备/金币散件漏收）；
- 装备没合、没上主 C（散件囤积，战力没兑现）；
- 备战席满（来牌无处放，合成与换阵卡死）；
- 贪经济升 8 太晚（4 阶段掉血期没锁血，32 血后无力回天）；
- 游戏 canvas 结构 0 元素，只能靠小截图 1.0–2.6s + 视觉判断
  闭环，单环超 1s（预算分析见 `docs/speed.md`）；
- 眼睛槽位楔死打断对局多次，靠 adb 恢复（见上）。

结论：通道与触点能打完整局，输在运营执行（捡球/合装/席位/升本
节奏）与 canvas 闭环延迟，不是通道断。策略库要点与下局检查
清单已沉淀进 `docs/decision-loop.md`。

---

## 第三轮（同日下午）：Clash TUN 断双路 + heal 判非己 bug

金铲铲第 7 把 4-2、血量 45 时手机被切桌面，Clash TUN
开启抢走尾麟路由，ADB 与眼睛双路同时断（安卓单 VPN
槽位），桌面停在原子组件页。分型：机主侧 VPN 抢占，
非手机掉线、非 heal 失效；heal relay 因此失败，如实
报分型不连环重试。按单驱动不抢机主手机，等关 Clash
后 heal 重进确认名次。**无线不掉要求**：无线调试常开
（当日端口 39689）、尾麟常开 VPN+白名单、wifi 不休眠、
驱动/对局期间不开 Clash TUN。

heal 边界 bug：中转主口 15557 被自家 kk ssh mux 转发
占用时，heal 占用者核验判「非己」拒绝接管，恢复停在
主口；正确路径是落到顺序试口分配器（15560 起成对
递增跳占）另挂一对。分配器已落地，本事故为真机触发
场景，绕行复测待回填。触点圆点可见
（show_touches=1 + pointer_location=1 双开回读、顶部
按钮偶被坐标条挡）与 7 把战绩见
`docs/jinchanchan-2026-12-13.md`。
