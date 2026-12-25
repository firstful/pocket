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
    fun capAtWebRenderScaleTruncatesWithMarker() {
        // Live web_render extraction cap scale (WebRenderManager's
        // MAX_EXTRACTED_CHARS mirrors this 512_000 cap; the Android-facing
        // const itself is pinned by static-checks, not loaded here).
        val big = "x".repeat(512_000 + 1234)
        val (out, truncated) = BoundedProcessOutput.cap(big, maxChars = 512_000)
        assertTrue(truncated)
        assertEquals(512_000 + BoundedProcessOutput.TRUNCATED_MARKER.length, out.length)
        assertTrue(out.endsWith(BoundedProcessOutput.TRUNCATED_MARKER))
        assertTrue(out.startsWith("xxxx"))
    }

    @Test
    fun capAtWebRenderScaleExactLimitUnchanged() {
        val exact = "y".repeat(512_000)
        val (out, truncated) = BoundedProcessOutput.cap(exact, maxChars = 512_000)
        assertFalse(truncated)
        assertEquals(exact, out)
    }

    @Test
    fun defaultsAreSane() {
        assertEquals(12_000, BoundedProcessOutput.DEFAULT_MAX_CHARS)
        assertEquals(30_000L, BoundedProcessOutput.DEFAULT_TIMEOUT_MS)
        assertTrue(BoundedProcessOutput.TRUNCATED_MARKER.contains("truncated"))
        assertEquals(512_000, BoundedProcessOutput.DEFAULT_MAX_BODY_BYTES)
        assertEquals(8_000, BoundedProcessOutput.DEFAULT_MAX_ERROR_BODY_BYTES)
        assertEquals(1_000_000, BoundedProcessOutput.MAX_SSE_LINE_BYTES)
    }

    // --- readBounded (HTTP body / InputStream cap, pure JVM) ---

    @Test
    fun readBoundedLeavesSmallBodyUnchanged() {
        val input = "hello world".toByteArray(Charsets.UTF_8).inputStream()
        val r = BoundedProcessOutput.readBounded(input, maxBytes = 1024)
        assertEquals("hello world", r.text)
        assertFalse(r.truncated)
    }

    @Test
    fun readBoundedExactLimitIsNotTruncated() {
        val bytes = "12345".toByteArray(Charsets.UTF_8)
        val r = BoundedProcessOutput.readBounded(bytes.inputStream(), maxBytes = 5)
        assertEquals("12345", r.text)
        assertFalse(r.truncated)
    }

    @Test
    fun readBoundedOverLimitIsTruncatedAndCapped() {
        val bytes = "abcdefghij".toByteArray(Charsets.UTF_8) // 10 bytes
        val r = BoundedProcessOutput.readBounded(bytes.inputStream(), maxBytes = 4)
        assertTrue(r.truncated)
        assertEquals("abcd", r.text)
        assertEquals(4, r.text.toByteArray(Charsets.UTF_8).size)
    }

    @Test
    fun readBoundedEmptyStream() {
        val r = BoundedProcessOutput.readBounded(ByteArray(0).inputStream(), maxBytes = 64)
        assertEquals("", r.text)
        assertFalse(r.truncated)
    }

    @Test
    fun readBoundedZeroMaxBytesNonEmptyIsTruncatedEmpty() {
        val r = BoundedProcessOutput.readBounded("abc".toByteArray().inputStream(), maxBytes = 0)
        assertTrue(r.truncated)
        assertEquals("", r.text)
    }

    @Test
    fun readBoundedNegativeMaxBytesTreatedAsZero() {
        val r = BoundedProcessOutput.readBounded("abc".toByteArray().inputStream(), maxBytes = -5)
        assertTrue(r.truncated)
        assertEquals("", r.text)
    }

    @Test
    fun readBoundedUtf8MultiByteBoundaryDoesNotThrow() {
        // "é" is U+00E9, encoded as 2 bytes in UTF-8 (0xC3 0xA9).
        // Cutting at 1 byte splits the code point; decoding must not throw
        // and must return a bounded string (replacement char is acceptable).
        val bytes = "aébc".toByteArray(Charsets.UTF_8) // a, 0xC3,0xA9, b, c = 5 bytes
        val r = BoundedProcessOutput.readBounded(bytes.inputStream(), maxBytes = 2)
        assertTrue(r.truncated)
        // Must not throw and must be within the byte budget when re-encoded as
        // a prefix decision (the raw kept bytes are exactly 2). The decoded
        // text may contain a replacement char for the split lead byte.
        assertTrue(r.text.isNotEmpty())
        // The kept raw bytes were "a" + lead byte of "é" -> decoded leniently.
        // Critically: no exception, and it's capped (not the full string).
        assertTrue(r.text.length <= 2)
    }

    @Test
    fun readBoundedUtf8ExactMultibyteCharBoundary() {
        // 3-byte char '€' (E2 82 AC) fits exactly.
        val bytes = "€ok".toByteArray(Charsets.UTF_8) // 3 + 1 + 1 = 5 bytes
        val r = BoundedProcessOutput.readBounded(bytes.inputStream(), maxBytes = 3)
        assertTrue(r.truncated)
        assertEquals("€", r.text)
    }

    // --- BoundedLineReader (SSE line cap, pure JVM) ---

    private fun readAllLines(input: String, maxBytes: Int): List<BoundedProcessOutput.BoundedRead> {
        val reader = BoundedLineReader(input.toByteArray(Charsets.UTF_8).inputStream(), maxBytes = maxBytes)
        val out = mutableListOf<BoundedProcessOutput.BoundedRead>()
        while (true) {
            val line = reader.nextLine() ?: break
            out.add(line)
        }
        return out
    }

    @Test
    fun lineReaderYieldsLinesThenNullAtEof() {
        val lines = readAllLines("a\nb\n", maxBytes = 1024)
        assertEquals(2, lines.size)
        assertEquals("a", lines[0].text)
        assertFalse(lines[0].truncated)
        assertEquals("b", lines[1].text)
        assertFalse(lines[1].truncated)
    }

    @Test
    fun lineReaderFinalLineWithoutNewlineAtEof() {
        val lines = readAllLines("abc", maxBytes = 1024)
        assertEquals(1, lines.size)
        assertEquals("abc", lines[0].text)
        assertFalse(lines[0].truncated)
    }

    @Test
    fun lineReaderEmptyStreamIsImmediateNull() {
        val lines = readAllLines("", maxBytes = 1024)
        assertTrue(lines.isEmpty())
    }

    @Test
    fun lineReaderBlankLinesAreEmptyNotNull() {
        val lines = readAllLines("\n\n", maxBytes = 1024)
        assertEquals(2, lines.size)
        assertEquals("", lines[0].text)
        assertFalse(lines[0].truncated)
        assertEquals("", lines[1].text)
    }

    @Test
    fun lineReaderStripsTrailingCrForCrlf() {
        val lines = readAllLines("data: x\r\nnext\r\n", maxBytes = 1024)
        assertEquals("data: x", lines[0].text)
        assertEquals("next", lines[1].text)
    }

    @Test
    fun lineReaderOverLimitLineIsTruncatedAndNextLineIntact() {
        // Oversized line: only the first maxBytes are kept (flagged), the
        // rest is consumed to its newline, and the following line reads clean.
        val lines = readAllLines("abcdefgh\nzz\n", maxBytes = 4)
        assertEquals(2, lines.size)
        assertEquals("abcd", lines[0].text)
        assertTrue(lines[0].truncated)
        assertEquals("zz", lines[1].text)
        assertFalse(lines[1].truncated)
    }

    @Test
    fun lineReaderExactLimitLineIsNotTruncated() {
        val lines = readAllLines("abcd\n", maxBytes = 4)
        assertEquals(1, lines.size)
        assertEquals("abcd", lines[0].text)
        assertFalse(lines[0].truncated)
    }

    @Test
    fun lineReaderLongLineSpanningChunksStaysBounded() {
        // 20,000-char line forces multiple 8 KiB refills; cap keeps 1024
        // bytes and the line after it is still read correctly.
        val lines = readAllLines("x".repeat(20_000) + "\nnext\n", maxBytes = 1024)
        assertEquals(2, lines.size)
        assertTrue(lines[0].truncated)
        assertEquals(1024, lines[0].text.length)
        assertEquals("next", lines[1].text)
        assertFalse(lines[1].truncated)
    }

    @Test
    fun lineReaderLongLineUnderCapSpanningChunksIsWhole() {
        val big = "y".repeat(9_000)
        val lines = readAllLines(big + "\nz\n", maxBytes = 100_000)
        assertEquals(2, lines.size)
        assertEquals(big, lines[0].text)
        assertFalse(lines[0].truncated)
        assertEquals("z", lines[1].text)
    }

    @Test
    fun lineReaderZeroMaxBytesMarksNonEmptyLineTruncated() {
        val lines = readAllLines("abc\n\n", maxBytes = 0)
        assertEquals(2, lines.size)
        assertEquals("", lines[0].text)
        assertTrue(lines[0].truncated)
        assertEquals("", lines[1].text)
        assertFalse(lines[1].truncated)
    }

    @Test
    fun lineReaderUtf8AtCapBoundaryDoesNotThrow() {
        // '€' is 3 UTF-8 bytes; cap 3 keeps it whole, rest of line truncated.
        val lines = readAllLines("€ok\n", maxBytes = 3)
        assertEquals(1, lines.size)
        assertEquals("€", lines[0].text)
        assertTrue(lines[0].truncated)
    }

    @Test
    fun readBoundedLargeStreamIsBounded() {
        // Simulate a large/hostile body: 2 MiB of 'x' but cap at 1024 bytes.
        val big = ByteArray(2 * 1024 * 1024) { 'x'.code.toByte() }
        val r = BoundedProcessOutput.readBounded(big.inputStream(), maxBytes = 1024)
        assertTrue(r.truncated)
        assertEquals(1024, r.text.length)
        assertTrue(r.text.all { it == 'x' })
    }
}
