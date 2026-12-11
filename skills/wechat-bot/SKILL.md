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
