# 保活手册

常驻守护 weilin-guard 24h 动态维护：连接、cookies、
登录态。探活周期与自愈见 skills/weilin-guard。
原则：状态变化才报，正常静默；能自愈不打扰机主，
需扫码/确认/充电才报。cookies 只探活与备份轮换，
绝不打印凭据。

## Tailscale 登录保活（2026-12-11）
- 守护新增 tailscale_peers 检查（300s）：VM 登录态 + pc/phone/urfilter TCP 探活（CONNECT 3130，ping 无效）；node key 默认 180 天到期，龄 >150 天告警报管理员在 admin console 关 expiry。
- 安卓机 Tailscale 常驻：always_on_vpn_app=com.tailscale.ipn（始终开启 VPN，lockdown=0 不断网）、deviceidle 白名单、RUN_IN_BACKGROUND/RUN_ANY_IN_BACKGROUND allow、standby bucket active。vivo 自启动无标准 appops，靠 always-on + 白名单兜底；不杀进程验证（断联铁律），设置已回读确认。
- 恢复即执行队列：~/workspace/tools/weilin-guard/pending-actions.md（phone/pc 恢复触发，单驱动者执行）。
- 微信登录确认会过期：确认页失效需云端重跑 auth login 再点，点确认自己控制安卓机做、不问人。

## 守护演进（2026-12-11 至 12-12 实战）

- 定位不变：24 小时常驻动态维护，**不是定时任务**；
  定时任务只作兜底拉起与转报，不承担维护本身。
- 环境替换是头号罢工原因：运行环境替换会杀守护进程、清 /etc、
  清 /tmp。守护靠 systemd `Restart=always` 自愈进程级死亡；
  /etc 被清时由兜底定时任务跑 install.sh 重装拉起。
  2026-12-11 至 12-12 多次环境替换后均靠此恢复，
  恢复本身不报机主，只报修不好的状态变化。
- 告警防重复：状态变化写 alerts.jsonl，未报标记 `reported=false`；
  兜底转报后改 `reported=true`。同一故障只报一次，
  抖断/恢复的瞬时记录合并成一句话，不连环刷屏。
- 禁止周期查 status：守护探活只用 TCP 探活推断 peer 在线，
  绝不周期调用 `tailscale status`（审批卡洪水根因，
  见 troubleshooting 手册）。探活线程独立带超时，
  单项卡住不拖死整个守护。
- 出口借道：VM 原生出口上游死亡、但到云端机的长连接还活时，
  流量经云端机借道出口；守护每 2 分钟巡检借道链路，
  断了自动重挂，原生出口恢复后自动切回。
  借道期间云端登录态判据不变，出口故障不误判为掉线。
- 停用标记短路：模块停用（如 Windows 控制停用）时写停用标记，
  守护检查到标记直接跳过该模块——不探活、不 bootstrap、
  不排队；探活名单同步移除。解除停用只认机主一句话。
- 发送不丢：云端发送失败进持久队列，恢复后自动重发；
  入站消息恢复后增量补回。队列文件与状态文件放持久目录，
  不放 /tmp。
