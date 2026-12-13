# 尾麟实际控制 v1.2.0

自愈三件套 + 触点全 dispatch + 保活核验体系 + 决策闭环。
2026-12-12/13 两日实战沉淀与两轮安卓调试实测合并发布；
眼睛 APK 本体同为 v1.2（versionCode 3），仓库版与 APK 版对齐。

## 硬性标准（不变）

- 指令到落地 ≤45 秒硬顶，常规秒级；`batch` 与 `shot` 均有
  总预算守卫。
- 不重复操作：一遍打通；单驱动者规则；状态变化才报、正常静默。
- 只读探活走 TCP，禁周期调用 `tailscale status`。

## 新增能力

- **端口变化自动发现**：无线调试端口轮换（实录 43047 → 41389、
  37477 → 39689）时 heal 借道同 tailnet 云端机扫临时端口段，
  候选逐个 adb 验活（开放 ≠ adb），全段扫 44.6s，命中写回
  state。已知端口验活 0.9s。
- **备用中转口顺序试口分配器**：中转本地口被陈旧 ssh 转发
  占满（实录 15557/15559/15560/15561 全占）时，从 15560 起
  成对递增试口、跳过被占、挂失败试下一对、成功写 state；
  不再写死一对备用口，不碰占用者本体。
- **眼睛楔死自动恢复**：槽位耗尽（多次实录）时 heal
  eyes_recover——force-stop + 无障碍关→开 + 快照元素 >0 验活，
  静默无弹窗；check 不再让「中转 adb 通」掩盖眼睛楔死。
- **触点全量 dispatchGesture**：tap/swipe/flick/fling/
  longpress/edge 等眼睛优先、adb 回退；游戏 canvas 禁 adb
  注入（象棋 10 局根因实录）。
- **保活核验体系**：核验表两轮回读（always-on VPN、白名单、
  bucket=5、wifi_sleep=2、插电常亮 7 等）；重启硬限制与眼睛
  自举开机链推演（未实测标注）；恢复对比表。
- **分析/决策闭环文档**：三档决策与延迟差、结构面闭环
  0.57–1.26s、canvas 面 1.44–3.45s 起诚实上限；金铲铲
  大橘大利策略库要点与首局复盘检查清单。

## 修复

- `see/screen/find/wait-text/tap-text` 眼睛快照优先
  （5.2–6.0s → live 0.85–1.07s / 缓存 0.11–0.41s）；
  eyesd 命令连接 12s 超时防死连接挂锁。
- **eyes shot fallback 57s 破顶**：`cmd_shot` 总预算守卫——
  单 deadline（默认 20s，`--full` 45s 硬顶），eyes 失败先判
  剩余、<8s 不进 screencap fallback，各段超时按剩余切分。
- heal `_spawn_relay` 失败必杀自己挂的 ssh（漏杀占死本地口）；
  relay pid 记真值；接管主口中转时 state 切回主口对。
- 离线测试 12 项全过（`phone-control/tests/test_v120_offline.py`，
  不碰手机）。

## 实测（2026-12-13 第二轮，中转线路）

- health 2.45–3.11s；结构快照 0.13–0.41s；点击 0.44–0.85s；
  小截图 415×924 1.0–2.6s；电量 91–100% 充电全程。
- 金铲铲大橘大利稳定门完整一局：第 8 名挑战失败。通道打完
  全局，短板在运营（没捡球、装备没合没上主 C、备战席满、
  升 8 太晚）与 canvas 闭环延迟，如实记于
  `docs/android-debug-2026-12-13.md` 与 `docs/decision-loop.md`。

## 已知待办 / 未实测

- **眼睛 APK v1.2 待机主点安装**（vivo 安装拦截需身份验证，
  不可远程绕过）；本包只含 APK 源码（`phone-control/muse-eyes-src/`），
  不含 APK 二进制。装上前槽位耗尽靠 heal 自动恢复兜底。
- **整机重启全链路未实测**：重启后无线调试默认关，眼睛自举
  开开关 + heal 扫端口为推演，可能需机主解锁一次。
- `cmd_shot` 预算守卫真机复测、canvas 闭环优化（区域裁剪
  截图 / 设备端判定 / 开环批量）待后续回填。
- PC 常驻 Agent 真机速度、Mac 分支仍待补测。

详见 `CHANGELOG.md`、`docs/android-debug-2026-12-13.md`、
`manuals/keepalive.md`、`docs/speed.md`、`docs/decision-loop.md`。
