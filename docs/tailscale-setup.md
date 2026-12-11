# 尾麟（Tailscale）下载与使用全流程

四平台通用前置：所有被控设备与云端控制端先加入同一 tailnet，之后的一切控制通道（SSH / ADB / Agent）都在尾麟隧道内完成，公网零暴露。

## 1. 下载（官方渠道）

| 平台 | 下载 |
|---|---|
| Windows | https://tailscale.com/download/windows |
| macOS | https://tailscale.com/download/mac |
| Android | https://tailscale.com/download/android （Google Play 或官方 APK） |
| iOS | https://tailscale.com/download/ios （App Store） |
| Linux | https://tailscale.com/download/linux |

只用官方渠道。第三方打包的「尾麟」安装包一律不用。

## 2. 安装与登录

1. 安装后打开应用，用同一个账号登录所有设备（同一 tailnet 的前提）。
2. 打开连接开关。Android / iOS 首次会弹系统 VPN 权限，点允许。
3. 登录 ≠ 在线。装了、登了、但开关没开，设备在管理台是**灰点**，云端完全够不着——这是实测踩过的坑（手机与电脑各一次）。**绿点才算入网。**

## 3. 设备批准

若 tailnet 开启了设备批准，新设备入网需要管理员批准：

- 电脑/手机 App 登录后若提示等待批准，去管理台 https://login.tailscale.com/admin/machines 批准该设备。
- 云端 VM 以客户端身份入网时，`up` 命令会给出设备批准链接，管理员打开链接批准即可。
- 注意区分：admin invite 链接是邀请**人**加入 tailnet；设备入网用的是设备批准链接，两者不可混用。

## 4. 验证在线

1. 管理台设备列表：目标设备绿点。
2. 云端 peer 列表能看到目标设备及其尾麟 IP（`100.64.0.0/10` 网段）。
3. 用真实 TCP 连接验证服务可达（如 SSH 端口），不要用 ping——尾麟隧道只承载 TCP，ICMP/UDP 不通不代表设备离线。

## 5. 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| 管理台灰点 | 应用未打开连接开关，或被系统后台杀掉 | 打开开关；安卓在电池设置里给尾麟加白名单并允许自启 |
| 云端看不到任何 peer | 云端 enrolled 在错误的 tailnet | 云端 `down` 擦除身份后重新 `up`，走批准链接入正确的网 |
| 连接时好时坏、延迟忽高忽低 | 未能直连，流量绕 DERP 中继 | 减少往返次数（常驻 Agent / 批量命令）；检查两端 NAT 与防火墙，争取直连 |
| `proxy closed during CONNECT` | 目标设备尾麟掉线（灰点） | 先看管理台在线状态，再排查其它层 |
| 想用某台设备做出口节点但云端选不了 | 云端 VM 客户端只出站 TCP，不支持 exit node | 出口需求走其它方案，不依赖 VM 客户端 |

## 6. 安全基线

- 被控端服务（SSH 等）防火墙只放行尾麟网段 `100.64.0.0/10`。
- 密钥/配对制认证，不用弱口令。
- 不再使用的设备及时在管理台删除；云端身份可 `down` 擦除后重新批准入网。
