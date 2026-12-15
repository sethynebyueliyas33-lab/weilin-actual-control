package muse.eyes

/**
 * Plain-JVM tests for EyesPure (no Android runtime, no test framework).
 * Run: compile with EyesPure.kt, then `java muse.eyes.EyesPureTestKt`.
 * Exit code 0 = all pass, 1 = first failure printed.
 */
private var checks = 0

private fun eq(name: String, actual: Any?, expected: Any?) {
    checks++
    if (actual != expected) {
        System.err.println("FAIL $name: expected=<$expected> actual=<$actual>")
        kotlin.system.exitProcess(1)
    }
}

fun main() {
    // cap: null / empty / trim / truncate / boundary
    eq("cap null", EyesPure.cap(null), "")
    eq("cap empty", EyesPure.cap(""), "")
    eq("cap trim", EyesPure.cap("  hello \t\n"), "hello")
    eq("cap inner space kept", EyesPure.cap(" a b "), "a b")
    eq("cap exact 200", EyesPure.cap("x".repeat(200)).length, 200)
    eq("cap 201 -> 200", EyesPure.cap("x".repeat(201)).length, 200)
    eq("cap trim before truncate", EyesPure.cap("  " + "y".repeat(205)).length, 200)
    // Java trim semantics: U+00A0 (nbsp) is > U+0020, must NOT be stripped.
    eq("cap nbsp kept (Java trim)", EyesPure.cap("\u00A0hi\u00A0"), "\u00A0hi\u00A0")
    eq("cap CharSequence", EyesPure.cap(StringBuilder(" sb ")), "sb")

    // shortClass: dotted / no dot / trailing dot / null / empty
    eq("shortClass null", EyesPure.shortClass(null), "")
    eq("shortClass empty", EyesPure.shortClass(""), "")
    eq("shortClass dotted", EyesPure.shortClass("android.widget.TextView"), "TextView")
    eq("shortClass no dot", EyesPure.shortClass("TextView"), "TextView")
    eq("shortClass trailing dot", EyesPure.shortClass("a.b."), "")
    eq("shortClass leading dot", EyesPure.shortClass(".Foo"), "Foo")

    // sha256: known vectors (empty, abc) + utf8 multibyte stability
    eq(
        "sha256 empty", EyesPure.sha256(""),
        "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    )
    eq(
        "sha256 abc", EyesPure.sha256("abc"),
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    )
    eq("sha256 hex len", EyesPure.sha256("你好").length, 64)
    eq("sha256 deterministic", EyesPure.sha256("你好"), EyesPure.sha256("你好"))

    // tokenEquals: equal / unequal same length / unequal length / empty
    eq("token equal", EyesPure.tokenEquals("s3cret", "s3cret"), true)
    eq("token unequal same len", EyesPure.tokenEquals("s3cret", "s3creu"), false)
    eq("token unequal len", EyesPure.tokenEquals("s3cret", "s3cret!"), false)
    eq("token empty both", EyesPure.tokenEquals("", ""), true)
    eq("token empty given", EyesPure.tokenEquals("", "x"), false)

    println("EyesPureTest: $checks checks PASS")
}
