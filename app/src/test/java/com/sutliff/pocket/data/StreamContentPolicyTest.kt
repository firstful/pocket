package com.sutliff.pocket.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [StreamContentPolicy.appendBounded]. No Android classes,
 * no mocks: pure StringBuilder append-cap decisions. Guards the streamed-content
 * accumulation cap so a trickle/runaway SSE stream cannot grow the in-memory
 * content builder (or the persisted message) without bound.
 */
class StreamContentPolicyTest {

    @Test
    fun underCapAppendsAndReturnsFullDelta() {
        val b = StringBuilder()
        val appended = StreamContentPolicy.appendBounded(b, "hello", maxChars = 100)
        assertEquals("hello", appended)
        assertEquals("hello", b.toString())
    }

    @Test
    fun exactCapAppendsWithoutMarker() {
        val b = StringBuilder()
        val appended = StreamContentPolicy.appendBounded(b, "12345", maxChars = 5)
        assertEquals("12345", appended)
        assertEquals("12345", b.toString())
        assertFalse(b.toString().contains(StreamContentPolicy.TRUNCATED_MARKER))
    }

    @Test
    fun overCapAppendsSliceAndMarkerReturnsSliceOnly() {
        val b = StringBuilder("123")
        val appended = StreamContentPolicy.appendBounded(b, "ABCDE", maxChars = 5)
        assertEquals("AB", appended) // only the portion that fit
        val out = b.toString()
        assertTrue(out.startsWith("123AB"))
        assertTrue(out.endsWith(StreamContentPolicy.TRUNCATED_MARKER))
        assertEquals("123AB" + StreamContentPolicy.TRUNCATED_MARKER, out)
    }

    @Test
    fun subsequentAppendsAfterCapReturnEmptyAndDoNotGrow() {
        val b = StringBuilder()
        StreamContentPolicy.appendBounded(b, "ABCDE", maxChars = 3)
        val sizeAfterCap = b.length
        val appended = StreamContentPolicy.appendBounded(b, "more", maxChars = 3)
        assertEquals("", appended)
        assertEquals(sizeAfterCap, b.length)
        // marker appears only once
        val out = b.toString()
        assertEquals(1, out.windowed(StreamContentPolicy.TRUNCATED_MARKER.length).count { it == StreamContentPolicy.TRUNCATED_MARKER })
    }

    @Test
    fun emptyDeltaIsNoOp() {
        val b = StringBuilder("hi")
        val appended = StreamContentPolicy.appendBounded(b, "", maxChars = 10)
        assertEquals("", appended)
        assertEquals("hi", b.toString())
    }

    @Test
    fun negativeCapTreatedAsZero() {
        val b = StringBuilder()
        val appended = StreamContentPolicy.appendBounded(b, "hello", maxChars = -1)
        assertEquals("", appended)
        assertEquals("", b.toString())
    }

    @Test
    fun capConstantAlignedUnderSessionCap() {
        // 4M chars, aligned under the 4 MiB session size cap.
        assertEquals(4 * 1024 * 1024, StreamContentPolicy.MAX_STREAM_CONTENT_CHARS)
        assertTrue(StreamContentPolicy.MAX_STREAM_CONTENT_CHARS <= SessionPolicy.MAX_SESSION_BYTES.toInt())
    }

    @Test
    fun singleHugeDeltaIsCapped() {
        val b = StringBuilder()
        val big = "x".repeat(500)
        val appended = StreamContentPolicy.appendBounded(b, big, maxChars = 100)
        assertEquals(100, appended.length)
        assertEquals("x".repeat(100), appended)
        assertEquals("x".repeat(100) + StreamContentPolicy.TRUNCATED_MARKER, b.toString())
    }

    @Test
    fun multipleSmallDeltasCapAtBoundary() {
        val b = StringBuilder()
        val a1 = StreamContentPolicy.appendBounded(b, "aaa", maxChars = 5)
        val a2 = StreamContentPolicy.appendBounded(b, "bbb", maxChars = 5)
        val a3 = StreamContentPolicy.appendBounded(b, "ccc", maxChars = 5)
        assertEquals("aaa", a1)
        assertEquals("bb", a2)
        assertEquals("", a3)
        assertEquals("aaabb" + StreamContentPolicy.TRUNCATED_MARKER, b.toString())
    }
}
