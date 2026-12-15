package muse.eyes

import java.nio.charset.StandardCharsets
import java.security.MessageDigest

/**
 * Pure-function layer extracted from EyesService.java (first Kotlin cut).
 *
 * No Android dependencies: every function here is a verbatim semantic port
 * of the Java original, so it can be unit-tested on a plain JVM and later
 * called from EyesService without behaviour drift. EyesService.java stays
 * authoritative until the APK build chain picks this file up and a device
 * smoke test passes (snapshot elements>0, gesture, shot).
 */
object EyesPure {
    const val MAX_TEXT = 200

    /**
     * Port of EyesService.cap: null -> "", trim, truncate to MAX_TEXT.
     * Java String.trim() strips chars <= U+0020 only; Kotlin's trim()
     * strips Unicode whitespace, which would drift. Use the explicit
     * predicate to stay byte-for-byte identical.
     */
    @JvmStatic
    fun cap(cs: CharSequence?): String {
        if (cs == null) return ""
        val s = cs.toString().trim { it <= ' ' }
        return if (s.length > MAX_TEXT) s.substring(0, MAX_TEXT) else s
    }

    /** Port of EyesService.shortClass: substring after the last '.'. */
    @JvmStatic
    fun shortClass(cs: CharSequence?): String {
        if (cs == null) return ""
        val s = cs.toString()
        val dot = s.lastIndexOf('.')
        return if (dot >= 0) s.substring(dot + 1) else s
    }

    /**
     * Port of EyesService.sha256: lowercase hex SHA-256 of UTF-8 bytes,
     * falling back to Integer.toHexString(hashCode) on any failure.
     * Kotlin String.hashCode() is the Java hash, so the fallback matches.
     */
    @JvmStatic
    fun sha256(s: String): String {
        return try {
            val digest = MessageDigest.getInstance("SHA-256")
                .digest(s.toByteArray(StandardCharsets.UTF_8))
            val sb = StringBuilder(digest.size * 2)
            for (by in digest) sb.append(String.format("%02x", by))
            sb.toString()
        } catch (e: Exception) {
            Integer.toHexString(s.hashCode())
        }
    }

    /**
     * Constant-time token comparison, extracted from
     * EyesService.tokenMatches (which already used MessageDigest.isEqual;
     * the JSON parsing stays in the service, only the compare moves here).
     * Note isEqual early-exits on length mismatch; that matches the Java
     * original exactly.
     */
    @JvmStatic
    fun tokenEquals(given: String, expected: String): Boolean =
        MessageDigest.isEqual(
            given.toByteArray(StandardCharsets.UTF_8),
            expected.toByteArray(StandardCharsets.UTF_8),
        )
}
