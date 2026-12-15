# EyesService Kotlin 化评估

对象：`phone-control/muse-eyes-src/EyesService.java`（616 行，单文件
AccessibilityService，端口 27183 本地 socket 服务）。

## 结构盘点

| 区块 | 内容 | 耦合 |
| --- | --- | --- |
| 生命周期 | onServiceConnected/onUnbind/onDestroy/onInterrupt | Android 框架回调 |
| 事件与通知 | onAccessibilityEvent、captureNotif、drainNotifs、addNotif | AccessibilityEvent、静态通知队列 |
| 快照 | refresh、walk（BFS、MAX_NODES=400、MAX_TEXT=200）、cap、shortClass、sha256 | AccessibilityNodeInfo 树、org.json |
| 服务端 | startServer/stopServer/handle、tokenMatches、currentJson、watch | ServerSocket、行协议、token 校验 |
| 动作 | easedPath、doGesture（dispatchGesture 回调）、doShot（takeScreenshot 回调） | GestureDescription、HardwareBuffer、异步回调 |

## 结论：暂不全量 Kotlin 化，先切纯逻辑层

1. **没有可验证的 Kotlin 工具链**：本机只有 JDK 17 + Android SDK
   （cmdline-tools 里仅 kotlin-stdlib jar，无 kotlinc）。无编译验证的
   616 行转换等于盲写，违反「真跑验证再交付」。
2. **风险面不在语言**：楔死/误判类故障出在快照判定与守护门禁
   （已由 snapcheck-go 在守护侧覆盖），不在 Java 语法。Kotlin 化
   不修任何已知故障。
3. **回调与生命周期密集**：gesture/screenshot 异步回调、服务重绑、
   静态 running 标志，转换时最容易引入行为漂移，且只能真机验。

## 可落地的最小切片（kotlinc 到位后第一刀）

把无 Android 依赖的纯函数抽成 `EyesPure.kt`（object），Java 侧调用
不变、行为逐字对照：

- `cap(CharSequence?)`：trim + MAX_TEXT 截断
- `shortClass(CharSequence?)`：取最后一个 `.` 之后
- `sha256(String)`：十六进制摘要
- token 比较：改恒时比较（MessageDigest.isEqual），顺带修时序面

配套 JVM 单测（不依赖 Android 运行时）：空/超长/无点类名/摘要
已知向量/token 等长不等长。验收：kotlinc 编译 + 单测全过 +
与 Java 版差分用例一致，再进 APK 构建链真机冒烟（snapshot
elements>0、gesture、shot 各一次）。

## 前置条件

- 装 kotlinc（或 Gradle Kotlin 插件）并纳入 muse-eyes 构建脚本，
  构建产物仍单 APK、签名不变。
- 转换顺序：纯函数 → JSON 组装 → socket 层 → 生命周期/回调最后，
  每步可单独回滚到 Java 版。
