# wechat-bot skill

微信小号即 BOT：云端协议通道为主、真机双通道保底。
全文见 docs/wechat-bot.md，本页只留操作要点。

## 通道
- 云端：agent-wechat 容器（Docker，API 本地 6174），
  扫码登录小号，好友私聊事件推送，回复走 API。
- 真机保底：ClawBot 窗口（iLink 桥）+ 通知事件
  （NotificationListenerService → hook → 回复）。
- iLink 是独立 bot 身份，普通好友私聊不进桥；
  回复需 context_token，先收后发。

## 铁律
- 转交指令必须带链接/原文，不许只转标题。
- 扫码账号决定身份，绝不能用大号扫小号的码。
- 新增 binding 必须重启桥进程。
- 登录态掉线：守护自愈，修不好报机主扫码/确认。

## 云端桥（2026-12-11 接通）
- kk_cloud.py poll/send/status：SSH 复用 + daemon API 增量轮询，
  hook 5 秒唤醒侧聊，原文+链接无损，回复回 KK 窗口。
- 登录态看 /api/status/auth，不看 /api/status。
- KK 窗口即 Muse：本人指令直接执行，不回主聊天确认。

## 2026-12-12 运维要点
- 改昵称/头像云端无命令：走安卓机微信本地
  （推图相册→个人资料→裁剪确认），云端 lookup
  displayName + 截图双验才算完成。
- 掉线分型：出口故障≠真掉线；真掉线默认只报一句
  等手机确认，机主主动要求扫码才生成二维码
  （attempt 进行中 409 不连环重试；相册扫码被拒，
  须摄像头扫）。
- 群回复必须 --quote 原条，主动公告 --no-quote；
  发图发消息回读 localId 验回，不以 accepted 为准。
- 单驱动：同一手机一个驱动者；跨窗口转派回执原窗口。

## 2026-12-12 慢回复与全功能登记
- ack 闸门：先 ack 后实质，ack 链与生成链解耦；
  type49 分类进正常回复链；模型全挂 ack 兜底先行。
  实测 ack 2.53s。见 docs/wechat-bot.md。
- 全功能首轮登记：通过 6 / 部分 1（朋友圈）/
  受限 1（收藏 409）；未验证不声称。
