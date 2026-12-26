package com.sutliff.pocket.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Plain-JVM unit tests for [ProcessLogPolicy] -- the cap/rotation/tail
 * decisions that bound ProcessSupervisor's log pump and logTail reads.
 * No Android classes, no Context, no mocks: temp files only.
 */
class ProcessLogPolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    // --- shouldRotate ---

    @Test
    fun shouldRotateFalseWhenUnderCap() {
        assertFalse(ProcessLogPolicy.shouldRotate(bytesWritten = 100L, maxBytes = 1024L))
    }

    @Test
    fun shouldRotateTrueAtExactCap() {
        assertTrue(ProcessLogPolicy.shouldRotate(bytesWritten = 1024L, maxBytes = 1024L))
    }

    @Test
    fun shouldRotateTrueWhenOverCap() {
        assertTrue(ProcessLogPolicy.shouldRotate(bytesWritten = 2048L, maxBytes = 1024L))
    }

    @Test
    fun shouldRotateFalseForZeroWhenCapPositive() {
        assertFalse(ProcessLogPolicy.shouldRotate(bytesWritten = 0L, maxBytes = 256L))
    }

    @Test
    fun shouldRotateHonorsDefaultMaxLogBytes() {
        // Pin the shipped cap so it cannot silently drift.
        assertEquals(256L * 1024L, ProcessLogPolicy.MAX_LOG_BYTES)
        assertFalse(ProcessLogPolicy.shouldRotate(ProcessLogPolicy.MAX_LOG_BYTES - 1))
        assertTrue(ProcessLogPolicy.shouldRotate(ProcessLogPolicy.MAX_LOG_BYTES))
    }

    // --- capTail ---

    @Test
    fun capTailLeavesShortTextUnchanged() {
        assertEquals("hello", ProcessLogPolicy.capTail("hello", maxChars = 10))
    }

    @Test
    fun capTailLeavesExactLimitUnchanged() {
        assertEquals("12345", ProcessLogPolicy.capTail("12345", maxChars = 5))
    }

    @Test
    fun capTailKeepsLastCharsAndPrefixesMarkerWhenCut() {
        val out = ProcessLogPolicy.capTail("abcdefghij", maxChars = 4)
        assertEquals(ProcessLogPolicy.TRUNCATED_MARKER + "ghij", out)
        assertTrue(out.endsWith("ghij"))
        assertTrue(out.startsWith(ProcessLogPolicy.TRUNCATED_MARKER))
    }

    @Test
    fun capTailPrefixesMarkerWhenCallerSkippedBytes() {
        // wasTruncated=true means the file head was skipped even if the
        // decoded tail fits within maxChars.
        val out = ProcessLogPolicy.capTail("tail", maxChars = 10, wasTruncated = true)
        assertEquals(ProcessLogPolicy.TRUNCATED_MARKER + "tail", out)
    }

    @Test
    fun capTailNegativeMaxTreatedAsZero() {
        val out = ProcessLogPolicy.capTail("abc", maxChars = -1)
        assertEquals(ProcessLogPolicy.TRUNCATED_MARKER, out)
    }

    @Test
    fun capTailEmptyStringNotMarked() {
        assertEquals("", ProcessLogPolicy.capTail("", maxChars = 0, wasTruncated = false))
    }

    // --- readTail (bounded file read) ---

    @Test
    fun readTailMissingFileReturnsEmpty() {
        val missing = File(tmp.root, "nope.log")
        assertEquals("", ProcessLogPolicy.readTail(missing, maxChars = 100))
    }

    @Test
    fun readTailEmptyFileReturnsEmpty() {
        val f = tmp.newFile("empty.log")
        assertEquals("", ProcessLogPolicy.readTail(f, maxChars = 100))
    }

    @Test
    fun readTailSmallFileReturnsFullContent() {
        val f = tmp.newFile("small.log")
        f.writeText("line1\nline2\n")
        assertEquals("line1\nline2\n", ProcessLogPolicy.readTail(f, maxChars = 8000))
    }

    @Test
    fun readTailLargeFileReturnsOnlyBoundedTail() {
        val f = tmp.newFile("big.log")
        // Write content much larger than the tail window.
        val prefix = "A".repeat(5000)
        val suffix = "THE-TAIL"
        f.writeText(prefix + suffix)
        val out = ProcessLogPolicy.readTail(f, maxChars = 32)
        // Must not return the whole file; must include the tail and the marker.
        assertTrue(out.length < prefix.length)
        assertTrue(out.contains("THE-TAIL"))
        assertTrue(out.startsWith(ProcessLogPolicy.TRUNCATED_MARKER))
        // The bounded read never slurps the whole file into the result.
        assertFalse(out.contains("AAAAA" + "AAAAA" + "AAAAA"))
    }

    @Test
    fun readTailReadsAtMostTrailingWindowNotWholeFile() {
        val f = tmp.newFile("huge.log")
        // 300KB of 'x' then a small sentinel at the end.
        val big = "x".repeat(300 * 1024)
        val sentinel = "END-SENTINEL"
        f.writeText(big + sentinel)
        val out = ProcessLogPolicy.readTail(f, maxChars = 64)
        assertTrue(out.contains("END-SENTINEL"))
        assertTrue(out.startsWith(ProcessLogPolicy.TRUNCATED_MARKER))
        // Result is bounded (marker + <=64 chars of tail), nowhere near 300KB.
        assertTrue(out.length <= ProcessLogPolicy.TRUNCATED_MARKER.length + 64)
    }

    @Test
    fun readTailDefaultMaxCharsIsSane() {
        assertEquals(8000, ProcessLogPolicy.DEFAULT_TAIL_CHARS)
    }

    // --- rotatedName ---

    @Test
    fun rotatedNameAppendsDotOne() {
        val base = File("/tmp/services/foo_123.log")
        val rotated = ProcessLogPolicy.rotatedName(base)
        assertEquals("foo_123.log.1", rotated.name)
        assertEquals("/tmp/services", rotated.parentFile.path)
    }

    // --- sanitizeName (process name -> safe filename/id fragment) ---

    @Test
    fun sanitizeNameKeepsSafeChars() {
        assertEquals("hello-world_1.2", ProcessLogPolicy.sanitizeName("hello-world_1.2"))
    }

    @Test
    fun sanitizeNameReplacesSlashesAndSpaces() {
        assertEquals("foo_bar_baz", ProcessLogPolicy.sanitizeName("foo/bar baz"))
    }

    @Test
    fun sanitizeNameBlocksPathTraversal() {
        // Slashes are replaced; result is a single safe filename fragment (no dir separators).
        val out = ProcessLogPolicy.sanitizeName("../../etc/passwd")
        assertFalse(out.contains("/"))
        assertFalse(out.contains("\\"))
        assertTrue(out.contains("etc"))
        assertTrue(out.contains("passwd"))
    }

    @Test
    fun sanitizeNameFallsBackForEmpty() {
        assertEquals(ProcessLogPolicy.DEFAULT_PROCESS_NAME, ProcessLogPolicy.sanitizeName(""))
    }

    @Test
    fun sanitizeNameFallsBackForDotOnly() {
        assertEquals(ProcessLogPolicy.DEFAULT_PROCESS_NAME, ProcessLogPolicy.sanitizeName("."))
        assertEquals(ProcessLogPolicy.DEFAULT_PROCESS_NAME, ProcessLogPolicy.sanitizeName(".."))
        assertEquals(ProcessLogPolicy.DEFAULT_PROCESS_NAME, ProcessLogPolicy.sanitizeName("..."))
    }

    @Test
    fun sanitizeNameFallsBackForAllUnsafe() {
        // spaces/slashes become underscores then trimmed -> empty -> fallback
        assertEquals(ProcessLogPolicy.DEFAULT_PROCESS_NAME, ProcessLogPolicy.sanitizeName(" / "))
    }

    @Test
    fun sanitizeNameDefaultIsProc() {
        assertEquals("proc", ProcessLogPolicy.DEFAULT_PROCESS_NAME)
    }

    // --- resolveProcess (id/name/pid/prefix resolution used by stop/logTail/start-replace) ---

    private fun handle(id: String, name: String, pid: Long = -1L, startedAt: Long = 0L) =
        ProcessLogPolicy.ProcessHandle(id = id, name = name, pid = pid, startedAt = startedAt)

    @Test
    fun resolveProcessExactId() {
        val h = handle("web_100", "web", 42L)
        assertEquals(h, ProcessLogPolicy.resolveProcess(listOf(h), "web_100"))
    }

    @Test
    fun resolveProcessExactName() {
        val h = handle("web_100", "web", 42L)
        assertEquals(h, ProcessLogPolicy.resolveProcess(listOf(h), "web"))
    }

    @Test
    fun resolveProcessPidString() {
        val h = handle("web_100", "web", 42L)
        assertEquals(h, ProcessLogPolicy.resolveProcess(listOf(h), "42"))
    }

    @Test
    fun resolveProcessUniqueIdPrefix() {
        val h = handle("web_100", "web", 42L)
        assertEquals(h, ProcessLogPolicy.resolveProcess(listOf(h), "web_1"))
    }

    @Test
    fun resolveProcessEmptyQueryReturnsNull() {
        val h = handle("web_100", "web", 42L)
        assertEquals(null, ProcessLogPolicy.resolveProcess(listOf(h), ""))
    }

    @Test
    fun resolveProcessUnknownReturnsNull() {
        val h = handle("web_100", "web", 42L)
        assertEquals(null, ProcessLogPolicy.resolveProcess(listOf(h), "nope"))
    }

    @Test
    fun resolveProcessAmbiguousPrefixReturnsNull() {
        val a = handle("svc_100", "a", 1L)
        val b = handle("svc_200", "b", 2L)
        // both ids start with "svc_" so prefix "svc_" is ambiguous
        assertEquals(null, ProcessLogPolicy.resolveProcess(listOf(a, b), "svc_"))
    }

    @Test
    fun resolveProcessNamePrefersMostRecentlyStarted() {
        val old = handle("svc_100", "svc", 1L, startedAt = 100L)
        val recent = handle("svc_200", "svc", 2L, startedAt = 200L)
        assertEquals(recent, ProcessLogPolicy.resolveProcess(listOf(old, recent), "svc"))
    }

    @Test
    fun resolveProcessExactIdWinsOverName() {
        // an entry whose id is "svc" should win over another entry whose name is "svc"
        val byId = handle("svc", "other", 1L, startedAt = 100L)
        val byName = handle("svc_200", "svc", 2L, startedAt = 200L)
        assertEquals(byId, ProcessLogPolicy.resolveProcess(listOf(byId, byName), "svc"))
    }

    @Test
    fun resolveProcessPrefixDoesNotMatchMultiple() {
        val a = handle("web_1", "web", 1L)
        val b = handle("web_2", "api", 2L)
        // "web_" is a unique prefix? both start with "web_" -> ambiguous
        assertEquals(null, ProcessLogPolicy.resolveProcess(listOf(a, b), "web_"))
    }
}
