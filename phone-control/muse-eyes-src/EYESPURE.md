# EyesPure.kt — EyesService 纯函数层（Kotlin 第一刀）

`EyesService.java`（616 行 AccessibilityService）Kotlin 化的最小切片，
评估见 `docs/eyes-kotlin-assessment.md`：不全量转换，先抽无 Android
依赖的纯函数，行为逐字对照 Java 原版。

## 内容

| 函数 | Java 原版 | 说明 |
| --- | --- | --- |
| `cap(CharSequence?)` | `EyesService.cap` | null→""、trim、截断 MAX_TEXT=200 |
| `shortClass(CharSequence?)` | `EyesService.shortClass` | 取最后一个 `.` 之后 |
| `sha256(String)` | `EyesService.sha256` | UTF-8 摘要小写 hex，失败回退 hashCode hex |
| `tokenEquals(given, expected)` | `EyesService.tokenMatches` 的比较部分 | `MessageDigest.isEqual` 恒时比较；JSON 解析仍留在 service |

语义细节（差分用例覆盖）：

- `cap` 的 trim 必须用 Java 语义（只剥 ≤U+0020）：Kotlin `trim()` 剥
  Unicode 空白，U+00A0 会被误剥，已用显式谓词 `trim { it <= ' ' }` 对齐。
- `sha256` 回退分支用 `Integer.toHexString(hashCode)`，Kotlin 与 Java
  的 String hash 一致。
- `tokenEquals` 长度不等时 `isEqual` 提前返回，与原版一致（原版已是
  恒时比较，本刀只抽取不改行为）。

## 验证

- `EyesPureTest.kt`：纯 JVM 单测（无 Android 运行时、无框架），
  空/超长/无点类名/摘要已知向量/token 等长不等长，共 24 项检查，
  退出码 0 全过。
- 与 Java 原版差分：同批用例两边输出逐字一致（见提交记录）。

编译运行（需 kotlinc 或 kotlin-compiler-embeddable + JDK 17）：

```sh
kotlinc EyesPure.kt EyesPureTest.kt -include-runtime -d eyespure-test.jar
java -jar eyespure-test.jar
```

## 接入状态

未接入 APK 构建链，`EyesService.java` 仍权威。接入前置：构建脚本
纳入 kotlinc、产物仍单 APK 签名不变、真机冒烟（snapshot
elements>0、gesture、shot 各一次）。转换顺序：纯函数 → JSON 组装 →
socket 层 → 生命周期/回调最后，每步可单独回滚。
