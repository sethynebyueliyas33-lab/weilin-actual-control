# weilin-guard skill

24 小时常驻动态守护，不是定时任务。全文见
manuals/keepalive.md 与 docs/wechat-bot.md 守护节。

## 探活与自愈
- peer TCP 探活（禁止周期调用 tailscale status，
  见下）、wx-bot 60s（进程死自动拉起，
  status 的 poll 字段不可靠以进程为准）、电脑 SSH/
  安卓机/云端容器 180s、cookies 备份轮换 1h。
- 状态变化写 alerts.jsonl；正常静默，修不好才报。
- systemd Restart=always；环境替换清 /etc 后跑
  install.sh 恢复；cron 只作拉起与转报兜底。

## 2026-12-12 增补
- 铁律：常驻/轮询禁止周期调 `tailscale status`——
  2026-12-11 实录约每 37 秒触发一张手机确认卡
  （approval_denied），状态查看走不弹卡脚本/TCP 探活。
- 连接器 down 抹 VM tailnet 身份，绝不断开。
- 环境替换杀守护+清 /etc：兜底定时跑 install.sh 拉起，
  alerts reported 标记防重复报，恢复不刷屏。
- 出口借道：原生出口死、长连接活时经云端机借道，
  每 2 分钟巡检重挂，原生恢复自动切回。
- 停用标记短路：模块停用后不探活、不 bootstrap、
  探活名单移除（如 Windows 控制停用后不探 PC）。
- 出口故障≠真掉线：出口断时登录态未知、发送排队，
  绝不误报点登录。

## 2026-12-13 增补：安卓保活核验与恢复决策树

保活核验清单（只读回读，逐项对值；全文 `manuals/keepalive.md`）：

- 无线调试 `adb_wifi_enabled=1`；尾麟 `always_on_vpn_app=
  com.tailscale.ipn`、lockdown=0；
- deviceidle 白名单含尾麟 + 眼睛；standby bucket 两者 =5；
- RUN_IN_BACKGROUND allow；眼睛无障碍 + 通知监听系统绑定；
- `wifi_sleep_policy=2`；`stay_on_while_plugged_in=7`；
  `screen_off_timeout=600000`。
- 整机重启未实测：重启后无线调试默认关，眼睛自举开开关 +
  heal 扫端口为推演链，不报「已验证」；可能需机主解锁一次。

恢复决策树（heal 分型，守护只调用不自创恢复动作）：

1. 眼睛快照元素 >0 → 通，静默。
2. 快照挂但中转 adb 通 → 眼睛楔死（槽位耗尽）：heal
   eyes_recover（force-stop + 无障碍关→开 + 快照验活）。
   根治装眼睛 APK v1.2，待机主点安装，守护不催、不绕过。
3. 中转监听在但 adb 不通、非我方进程 → 陈旧转发占口：
   heal 借道扫手机新端口 + 顺序试口分配备用对（15560 起
   成对跳占）另挂，不碰占用者；清理只按精确 PID + cmdline。
4. 旧端口 refused、手机在网 → 端口轮换：heal 借道全段扫
   （44.6s）候选逐个 adb 验活，开放 ≠ adb。
5. 借道探活 timeout、双路断 → 手机不在网/断网：分型报
   一句，不扫描不连环告警；网络恢复后 heal 自动重连。
6. 出口故障 ≠ 手机掉线：VM 隧道不通先分型（对照节点双探），
   不误报手机离线、不计手机失败。

铁律不变：探活纯 TCP，禁周期 `tailscale status`；单驱动，
守护恢复与对局/驱动任务互斥交接；状态变化才报，正常静默。
