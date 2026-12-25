package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Plain-JVM unit tests for the bounded file-text read in [BoundedFileRead].
 * No Android classes, no mocks: TemporaryFolder fixtures only. Oversized
 * or missing store files must throw IllegalStateException so callers'
 * existing catch/null paths treat them as corrupt instead of OOMing.
 */
class BoundedFileReadTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun expectIllegalState(block: () -> Unit) {
        try {
            block()
            fail("expected IllegalStateException")
        } catch (_: IllegalStateException) {
            // expected: oversized/missing/dir treated as corrupt by callers
        }
    }

    private fun fileWith(name: String, content: String): File =
        File(tmp.root, name).apply { writeText(content, Charsets.UTF_8) }

    @Test
    fun readUnderLimitReturnsText() {
        val f = fileWith("small.json", "{\"ok\":true}")
        assertEquals("{\"ok\":true}", BoundedFileRead.readTextBounded(f, maxBytes = 1024L))
    }

    @Test
    fun readExactLimitReturnsText() {
        val f = fileWith("exact.json", "12345")
        assertEquals("12345", BoundedFileRead.readTextBounded(f, maxBytes = 5L))
    }

    @Test
    fun readOverLimitThrows() {
        val f = fileWith("over.json", "123456")
        expectIllegalState { BoundedFileRead.readTextBounded(f, maxBytes = 5L) }
    }

    @Test
    fun readMissingThrows() {
        val missing = File(tmp.root, "does-not-exist.json")
        expectIllegalState { BoundedFileRead.readTextBounded(missing, maxBytes = 1024L) }
    }

    @Test
    fun readEmptyFileReturnsEmptyString() {
        val f = fileWith("empty.json", "")
        assertEquals("", BoundedFileRead.readTextBounded(f, maxBytes = 1024L))
        assertEquals("", BoundedFileRead.readTextBounded(f, maxBytes = 0L))
    }

    @Test
    fun readDirectoryThrows() {
        expectIllegalState { BoundedFileRead.readTextBounded(tmp.root, maxBytes = 1024L) }
    }

    @Test
    fun readZeroCapNonEmptyThrows() {
        val f = fileWith("one.json", "x")
        expectIllegalState { BoundedFileRead.readTextBounded(f, maxBytes = 0L) }
    }

    @Test
    fun readUtf8TextRoundTrips() {
        val text = "héllo € \uD83D\uDE00"
        val f = fileWith("utf8.json", text)
        assertEquals(text, BoundedFileRead.readTextBounded(f, maxBytes = 1024L))
    }

    @Test
    fun defaultCapIsOneMiB() {
        assertEquals(1L * 1024L * 1024L, BoundedFileRead.DEFAULT_MAX_BYTES)
        assertTrue(BoundedFileRead.DEFAULT_MAX_BYTES > 0L)
    }
}
