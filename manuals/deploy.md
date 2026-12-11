# 部署手册

## 云端微信（agent-wechat）
1. 宿主：1 核 1G 起，盘建议 16G+（镜像约 3.4G）。
2. 装 Docker，拉镜像，容器 restart=unless-stopped，
   会话数据与微信 home 挂 volume。
3. API token 文件属主与 CLI 运行用户一致，权限 600
   （属主错报 401）。
4. 出二维码，小号扫码；登录加载慢时勿重启容器，
   1G 内存+盘满时登录最脆，先清盘再扫。
5. 验：auth status、好友消息事件、回复端到端。

## 尾麟节点
见 docs/tailscale-setup.md。VM 只能出站 TCP，
连接测试走 CONNECT 代理，ping 不算数。
