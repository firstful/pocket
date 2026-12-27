package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ToolTextPolicyTest {

    @Test
    fun capUnderLimitReturnsUnchanged() {
        val text = "hello clipboard"
        assertEquals(text, ToolTextPolicy.cap(text, maxChars = 100))
    }

    @Test
    fun capExactlyAtLimitReturnsUnchanged() {
        val text = "12345"
        assertEquals(text, ToolTextPolicy.cap(text, maxChars = 5))
    }

    @Test
    fun capOverLimitTruncatesAndAppendsMarker() {
        val text = "abcdefghijklmnopqrstuvwxyz"
        val out = ToolTextPolicy.cap(text, maxChars = 10)
        assertTrue(out.startsWith("abcdefghij"))
        assertTrue(out.endsWith(ToolTextPolicy.TRUNCATED_MARKER))
        assertEquals("abcdefghij" + ToolTextPolicy.TRUNCATED_MARKER, out)
        assertFalse(out.contains("klmnopqrstuvwxyz"))
    }

    @Test
    fun capNegativeLimitTreatedAsZero() {
        val out = ToolTextPolicy.cap("hello", maxChars = -1)
        assertEquals(ToolTextPolicy.TRUNCATED_MARKER, out)
    }

    @Test
    fun capEmptyString() {
        assertEquals("", ToolTextPolicy.cap("", maxChars = 10))
    }

    @Test
    fun capDefaultLimitPinsTwelveThousand() {
        assertEquals(12_000, ToolTextPolicy.MAX_TOOL_TEXT_CHARS)
        val under = "x".repeat(12_000)
        assertEquals(under, ToolTextPolicy.cap(under))
        val over = "y".repeat(12_001)
        val out = ToolTextPolicy.cap(over)
        assertTrue(out.startsWith("y".repeat(12_000)))
        assertTrue(out.endsWith(ToolTextPolicy.TRUNCATED_MARKER))
        assertFalse(out.contains("y".repeat(12_001)))
    }

    @Test
    fun capZeroLimitReturnsMarkerOnly() {
        val out = ToolTextPolicy.cap("hello", maxChars = 0)
        assertEquals(ToolTextPolicy.TRUNCATED_MARKER, out)
    }
}
