# 故障排查手册

| 症状 | 查 | 修 |
|---|---|---|
| SSH publickey 拒绝 | 密钥是否在目标机 authorized_keys | Instance Connect 加公钥 |
| AWS 登录后跳 incomplete | 是否登错账户 | 确认实例归属账户 |
| CLI 401 | token 文件属主 | 改属主+600 |
| 扫码后 logged out | 登录页是否识别账号、待手机确认 | 手机点确认后重验 |
| 盘 95%+ | 镜像/日志/journal | 清 apt 列表与日志，扩盘机主拍板 |
| wx-bot poll not running | 进程是否活 | 以进程为准，守护自动拉起 |
| 手机 ADB 掉线 | 无线调试端口是否变 | 重连新端口 |
