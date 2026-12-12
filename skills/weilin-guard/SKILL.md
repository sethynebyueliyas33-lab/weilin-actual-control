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
