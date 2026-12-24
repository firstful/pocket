package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for the pure cap/format decisions in
 * [BoundedProcessOutput]. No Android classes, no subprocesses -- the
 * timeout/kill/drain behaviour is enforced by the helper's structure
 * (see static-checks) and exercised on device/CI; these tests pin the
 * truncation and "Exit code: Timeout" formatting contract that the
 * agent tools rely on.
 */
class BoundedProcessOutputTest {

    @Test
    fun capLeavesShortOutputUnchanged() {
        val (out, truncated) = BoundedProcessOutput.cap("hello", maxChars = 12)
        assertEquals("hello", out)
        assertFalse(truncated)
    }

    @Test
    fun capLeavesExactLimitUnchanged() {
        val (out, truncated) = BoundedProcessOutput.cap("12345", maxChars = 5)
        assertEquals("12345", out)
        assertFalse(truncated)
    }

    @Test
    fun capTruncatesOverLimitAndAppendsMarker() {
        val (out, truncated) = BoundedProcessOutput.cap("abcdefghij", maxChars = 4)
        assertTrue(truncated)
        assertTrue(out.startsWith("abcd"))
        assertEquals("abcd" + BoundedProcessOutput.TRUNCATED_MARKER, out)
        assertTrue(out.endsWith(BoundedProcessOutput.TRUNCATED_MARKER))
    }

    @Test
    fun capZeroMaxCharsYieldsOnlyMarkerWhenInputNonEmpty() {
        val (out, truncated) = BoundedProcessOutput.cap("abc", maxChars = 0)
        assertTrue(truncated)
        assertEquals(BoundedProcessOutput.TRUNCATED_MARKER, out)
    }

    @Test
    fun capNegativeMaxCharsTreatedAsZero() {
        val (out, truncated) = BoundedProcessOutput.cap("abc", maxChars = -10)
        assertTrue(truncated)
        assertEquals(BoundedProcessOutput.TRUNCATED_MARKER, out)
    }

    @Test
    fun capEmptyStringIsNeverTruncated() {
        val (out, truncated) = BoundedProcessOutput.cap("", maxChars = 0)
        assertEquals("", out)
        assertFalse(truncated)
    }

    @Test
    fun formatReportsTimeout() {
        val s = BoundedProcessOutput.format(exitCode = null, output = "partial", timedOut = true)
        assertEquals("Exit code: Timeout\npartial", s)
    }

    @Test
    fun formatReportsNumericExitCode() {
        val s = BoundedProcessOutput.format(exitCode = 42, output = "ok", timedOut = false)
        assertEquals("Exit code: 42\nok", s)
    }

    @Test
    fun formatReportsUnknownWhenNoExitCodeAndNotTimedOut() {
        val s = BoundedProcessOutput.format(exitCode = null, output = "", timedOut = false)
        assertEquals("Exit code: unknown\n", s)
    }

    @Test
    fun formatTimeoutWinsOverExitCode() {
        // A killed process may have no meaningful exit code; timeout must be explicit.
        val s = BoundedProcessOutput.format(exitCode = 137, output = "boom", timedOut = true)
        assertTrue(s.startsWith("Exit code: Timeout\n"))
        assertTrue(s.contains("boom"))
    }

    @Test
    fun defaultsAreSane() {
        assertEquals(12_000, BoundedProcessOutput.DEFAULT_MAX_CHARS)
        assertEquals(30_000L, BoundedProcessOutput.DEFAULT_TIMEOUT_MS)
        assertTrue(BoundedProcessOutput.TRUNCATED_MARKER.contains("truncated"))
    }
}
