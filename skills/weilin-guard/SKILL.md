# weilin-guard skill

24 小时常驻动态守护，不是定时任务。全文见
manuals/keepalive.md 与 docs/wechat-bot.md 守护节。

## 探活与自愈
- Tailscale 30s、wx-bot 60s（进程死自动拉起，
  status 的 poll 字段不可靠以进程为准）、电脑 SSH/
  安卓机/云端容器 180s、cookies 备份轮换 1h。
- 状态变化写 alerts.jsonl；正常静默，修不好才报。
- systemd Restart=always；环境替换清 /etc 后跑
  install.sh 恢复；cron 只作拉起与转报兜底。
