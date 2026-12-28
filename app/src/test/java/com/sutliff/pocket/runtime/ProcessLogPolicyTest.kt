package com.sutliff.pocket.runtime

import com.sutliff.pocket.tools.BoundedLineReader
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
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
        // The bounded read never slurps the whole file into the result: the
        // tail window itself legitimately holds 24 A's before THE-TAIL, so the
        // invariant is the bounded length (marker + <=32 chars), not A's absence.
        assertTrue(out.length <= ProcessLogPolicy.TRUNCATED_MARKER.length + 32)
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

    // --- log-pump line cap (OOM guard for newline-free process output) ---

    @Test
    fun logLineCapPinned() {
        // 256 KiB per line: generous for real log lines, bounded against floods.
        assertEquals(256 * 1024, ProcessLogPolicy.MAX_LOG_LINE_BYTES)
        assertTrue(ProcessLogPolicy.LINE_TRUNCATED_MARKER.isNotEmpty())
        assertTrue(ProcessLogPolicy.LINE_TRUNCATED_MARKER.contains("truncated"))
    }

    @Test
    fun boundedLineReaderUnderCapReturnsFullLine() {
        val input = "hello log line\n".toByteArray(Charsets.UTF_8)
        val reader = BoundedLineReader(ByteArrayInputStream(input), ProcessLogPolicy.MAX_LOG_LINE_BYTES)
        val read = reader.nextLine()
        assertTrue(read != null)
        assertEquals("hello log line", read!!.text)
        assertFalse(read.truncated)
        assertEquals(null, reader.nextLine())
    }

    @Test
    fun boundedLineReaderOverCapTruncatesAndKeepsPumpInSync() {
        // A newline-free flood larger than the cap must not be buffered whole.
        // The shared BoundedLineReader keeps only the capped prefix, reports
        // truncated=true, consumes the rest of the line to its newline, and the
        // next line is still readable (pump stays in sync).
        val cap = 32
        val longLine = "A".repeat(200) // > cap, newline-terminated
        val input = (longLine + "\nNEXT\n").toByteArray(Charsets.UTF_8)
        val reader = BoundedLineReader(ByteArrayInputStream(input), cap)

        val first = reader.nextLine()
        assertTrue(first != null)
        assertTrue("oversized line must be marked truncated", first!!.truncated)
        assertEquals(cap, first.text.toByteArray(Charsets.UTF_8).size)
        assertEquals("A".repeat(cap), first.text)
        // Pump writes the capped prefix + marker (not the whole line).
        val written = first.text + ProcessLogPolicy.LINE_TRUNCATED_MARKER
        assertTrue(written.contains(ProcessLogPolicy.LINE_TRUNCATED_MARKER))
        assertTrue(written.length < longLine.length)

        val second = reader.nextLine()
        assertTrue(second != null)
        assertEquals("NEXT", second!!.text)
        assertFalse(second.truncated)
        assertEquals(null, reader.nextLine())
    }

    // --- finished-log retention prune (planLogPrune / pruneFinishedLogs) ---

    private fun logFile(name: String, tag: String, mtime: Long): File {
        val f = File(tmp.root, name)
        f.writeText(tag)
        assertTrue("setLastModified must succeed for $name", f.setLastModified(mtime))
        return f
    }

    @Test
    fun maxFinishedLogsPinned() {
        assertEquals(20, ProcessLogPolicy.MAX_FINISHED_LOGS)
    }

    @Test
    fun logBaseIdMapsActiveAndBackup() {
        assertEquals("svc_100", ProcessLogPolicy.logBaseId("svc_100.log"))
        assertEquals("svc_100", ProcessLogPolicy.logBaseId("svc_100.log.1"))
        assertEquals(null, ProcessLogPolicy.logBaseId("notes.txt"))
        assertEquals(null, ProcessLogPolicy.logBaseId("svc_100.log.2"))
        assertEquals(null, ProcessLogPolicy.logBaseId(".log"))
        assertEquals(null, ProcessLogPolicy.logBaseId(".log.1"))
    }

    @Test
    fun planPruneKeepsRunningAndNewestFinished() {
        // Running group is the OLDEST but must be kept; newest 2 finished kept.
        val runningOld = logFile("run_1.log", "r", 1_000L)
        val finNew = logFile("fin_3.log", "a", 3_000L)
        val finMid = logFile("fin_2.log", "b", 2_000L)
        val finOld = logFile("fin_1.log", "c", 1_000L)
        val finOldBak = logFile("fin_1.log.1", "d", 900L)
        val planned = ProcessLogPolicy.planLogPrune(
            listOf(runningOld, finNew, finMid, finOld, finOldBak),
            runningIds = setOf("run_1"),
            maxFinished = 2
        )
        // Only the oldest finished group (both files) is pruned.
        assertEquals(listOf(finOld, finOldBak).sortedBy { it.name }, planned)
    }

    @Test
    fun planPruneGroupRecencyUsesNewestFileInGroup() {
        // fin_a's active log is old but its backup is newest: group recency
        // is the max mtime, so fin_a counts as newest and survives while
        // fin_b (all old) is pruned when keeping only 1 finished group.
        val aOld = logFile("fin_a.log", "a", 1_000L)
        val aBakNew = logFile("fin_a.log.1", "a1", 9_000L)
        val bMid = logFile("fin_b.log", "b", 5_000L)
        val planned = ProcessLogPolicy.planLogPrune(
            listOf(aOld, aBakNew, bMid),
            runningIds = emptySet(),
            maxFinished = 1
        )
        assertEquals(listOf(bMid), planned)
    }

    @Test
    fun planPruneIgnoresNonLogFiles() {
        val txt = logFile("notes.txt", "x", 500L)
        val otherBak = logFile("svc_1.log.2", "y", 400L)
        val keepNew = logFile("svc_9.log", "z", 9_000L)
        val planned = ProcessLogPolicy.planLogPrune(
            listOf(txt, otherBak, keepNew),
            runningIds = emptySet(),
            maxFinished = 0
        )
        // maxFinished=0 prunes every finished log group, but only log files.
        assertEquals(listOf(keepNew), planned)
    }

    @Test
    fun planPruneNegativeMaxTreatedAsZero() {
        val f = logFile("svc_1.log", "x", 100L)
        val planned = ProcessLogPolicy.planLogPrune(listOf(f), runningIds = emptySet(), maxFinished = -3)
        assertEquals(listOf(f), planned)
    }

    @Test
    fun pruneFinishedLogsDeletesOnlyPlanned() {
        val dir = tmp.newFolder("logs")
        fun inDir(name: String, mtime: Long): File {
            val f = File(dir, name)
            f.writeText(name)
            assertTrue(f.setLastModified(mtime))
            return f
        }
        val runLog = inDir("run_1.log", 1_000L) // running: oldest, still kept
        val newLog = inDir("fin_new.log", 9_000L)
        val newBak = inDir("fin_new.log.1", 8_000L)
        val oldLog = inDir("fin_old.log", 2_000L)
        val oldBak = inDir("fin_old.log.1", 1_500L)
        val stray = inDir("keepme.txt", 500L) // non-log: untouched
        val nested = File(dir, "sub")
        assertTrue(nested.mkdirs())
        val nestedLog = File(nested, "nested.log")
        nestedLog.writeText("nested")

        val deleted = ProcessLogPolicy.pruneFinishedLogs(dir, runningIds = setOf("run_1"), maxFinished = 1)
        assertEquals(2, deleted)
        assertTrue(runLog.exists())
        assertTrue(newLog.exists())
        assertTrue(newBak.exists())
        assertFalse(oldLog.exists())
        assertFalse(oldBak.exists())
        assertTrue(stray.exists())
        assertTrue(nestedLog.exists())
    }

    @Test
    fun pruneFinishedLogsMissingDirDeletesNothing() {
        assertEquals(0, ProcessLogPolicy.pruneFinishedLogs(File(tmp.root, "nope"), runningIds = emptySet()))
    }

    // --- managed-process count cap (shouldRejectNewStart) ---

    @Test
    fun maxManagedProcessesPinned() {
        assertEquals(16, ProcessLogPolicy.MAX_MANAGED_PROCESSES)
    }

    @Test
    fun shouldRejectNewStartUnderCapAllows() {
        assertFalse(ProcessLogPolicy.shouldRejectNewStart(currentCount = 0))
        assertFalse(ProcessLogPolicy.shouldRejectNewStart(currentCount = ProcessLogPolicy.MAX_MANAGED_PROCESSES - 1))
        assertFalse(ProcessLogPolicy.shouldRejectNewStart(currentCount = 2, max = 3))
    }

    @Test
    fun shouldRejectNewStartAtCapRejects() {
        assertTrue(ProcessLogPolicy.shouldRejectNewStart(currentCount = ProcessLogPolicy.MAX_MANAGED_PROCESSES))
        assertTrue(ProcessLogPolicy.shouldRejectNewStart(currentCount = ProcessLogPolicy.MAX_MANAGED_PROCESSES + 5))
        assertTrue(ProcessLogPolicy.shouldRejectNewStart(currentCount = 3, max = 3))
    }

    @Test
    fun shouldRejectNewStartZeroAndNegativeCapsRejectEverything() {
        assertTrue(ProcessLogPolicy.shouldRejectNewStart(currentCount = 0, max = 0))
        assertTrue(ProcessLogPolicy.shouldRejectNewStart(currentCount = 0, max = -1))
    }

    @Test
    fun boundedLineReaderOverCapWithoutNewlineStillReturnsCappedPrefix() {
        // A newline-free flood that never terminates: reader returns the capped
        // prefix at EOF, truncated=true (no unbounded buffer growth).
        val cap = 16
        val input = "B".repeat(100).toByteArray(Charsets.UTF_8) // no newline
        val reader = BoundedLineReader(ByteArrayInputStream(input), cap)
        val read = reader.nextLine()
        assertTrue(read != null)
        assertTrue(read!!.truncated)
        assertEquals("B".repeat(cap), read.text)
        assertEquals(null, reader.nextLine())
    }
}
