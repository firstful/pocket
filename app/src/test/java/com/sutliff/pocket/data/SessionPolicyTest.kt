package com.sutliff.pocket.data

import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Plain-JVM unit tests for [SessionPolicy.trimToFit]. No Android classes, no mocks:
 * pure data-class in / data-class out. Guards the session write cap so a long
 * conversation cannot grow a session JSON past the bounded read cap (which would
 * make it permanently unreadable and silently skipped by the session store).
 */
class SessionPolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private val json = Json { ignoreUnknownKeys = true }

    private fun msg(content: String, role: String = "user", ts: Long = 1L): ChatMessage =
        ChatMessage(role = role, content = content, timestamp = ts)

    private fun session(vararg msgs: ChatMessage, id: String = "s1", title: String = "Title"): ChatSession =
        ChatSession(id = id, title = title, messages = msgs.toList(), createdAt = 100L, updatedAt = 200L)

    private fun encodedSize(s: ChatSession): Long = json.encodeToString(s).toByteArray(Charsets.UTF_8).size.toLong()

    @Test
    fun underLimitPreservesSession() {
        val s = session(msg("hello", ts = 1), msg("world", role = "assistant", ts = 2))
        val out = SessionPolicy.trimToFit(s, json, maxBytes = SessionPolicy.MAX_SESSION_BYTES)
        assertEquals(s, out)
    }

    @Test
    fun trimsOldestMessagesUntilItFits() {
        val s = session(
            msg("oldest-".repeat(200), ts = 1),
            msg("middle-".repeat(200), ts = 2),
            msg("latest", role = "assistant", ts = 3),
        )
        val fullSize = encodedSize(s)
        val withoutOldest = encodedSize(s.copy(messages = s.messages.drop(1)))
        // Pick a limit that excludes the full session but fits after dropping the oldest.
        val limit = (fullSize + withoutOldest) / 2
        assertTrue("precondition: full must exceed limit", fullSize > limit)
        assertTrue("precondition: without-oldest must fit", withoutOldest <= limit)

        val out = SessionPolicy.trimToFit(s, json, maxBytes = limit)
        assertEquals(listOf(2L, 3L), out.messages.map { it.timestamp })
        assertEquals("latest", out.messages.last().content)
        assertTrue(encodedSize(out) <= limit)
    }

    @Test
    fun keepsAtLeastLatestMessageWhenStillOverLimit() {
        val s = session(
            msg("old-".repeat(200), ts = 1),
            msg("latest-".repeat(200), role = "assistant", ts = 2),
        )
        // Limit smaller than even the single-latest-message session: best-effort returns latest.
        val onlyLatest = s.copy(messages = listOf(s.messages.last()))
        val limit = encodedSize(onlyLatest) - 1

        val out = SessionPolicy.trimToFit(s, json, maxBytes = limit)
        assertEquals(1, out.messages.size)
        assertEquals(2L, out.messages[0].timestamp)
        assertEquals(s.messages.last().content, out.messages[0].content)
    }

    @Test
    fun emptyMessagesReturnsAsIs() {
        val s = session()
        val out = SessionPolicy.trimToFit(s, json, maxBytes = 10)
        assertEquals(s, out)
    }

    @Test
    fun preservesMetadataWhenTrimming() {
        val s = ChatSession(
            id = "sess-42",
            title = "My Chat",
            messages = listOf(msg("a".repeat(500), ts = 1), msg("b".repeat(500), ts = 2), msg("c", ts = 3)),
            createdAt = 111L,
            updatedAt = 222L,
            archived = true,
            pinned = true,
        )
        val keepLastTwo = encodedSize(s.copy(messages = s.messages.drop(1)))
        val full = encodedSize(s)
        val limit = (full + keepLastTwo) / 2
        val out = SessionPolicy.trimToFit(s, json, maxBytes = limit)
        assertEquals("sess-42", out.id)
        assertEquals("My Chat", out.title)
        assertEquals(111L, out.createdAt)
        assertEquals(222L, out.updatedAt)
        assertTrue(out.archived)
        assertTrue(out.pinned)
        assertEquals(3L, out.messages.last().timestamp)
    }

    @Test
    fun dropsOneByOneFromFrontPreservingOrder() {
        val msgs = (1L..6L).map { msg("message-$it-".repeat(100), ts = it) }
        val s = session(*msgs.toTypedArray())
        // Force it down to the last 2.
        val lastTwo = encodedSize(s.copy(messages = s.messages.takeLast(2)))
        val lastThree = encodedSize(s.copy(messages = s.messages.takeLast(3)))
        val limit = (lastThree + lastTwo) / 2
        val out = SessionPolicy.trimToFit(s, json, maxBytes = limit)
        assertEquals(listOf(5L, 6L), out.messages.map { it.timestamp })
        assertTrue(encodedSize(out) <= limit)
    }

    @Test
    fun exactLimitUnchanged() {
        val s = session(msg("hello", ts = 1), msg("world", ts = 2))
        val exact = encodedSize(s)
        val out = SessionPolicy.trimToFit(s, json, maxBytes = exact)
        assertEquals(s, out)
    }

    @Test
    fun singleMessageOverLimitIsReturnedBestEffort() {
        val s = session(msg("x".repeat(500), ts = 9))
        val out = SessionPolicy.trimToFit(s, json, maxBytes = 10)
        assertEquals(1, out.messages.size)
        assertEquals(9L, out.messages[0].timestamp)
    }

    @Test
    fun negativeLimitTreatedAsZeroKeepsLatestOnly() {
        val s = session(msg("a".repeat(200), ts = 1), msg("b".repeat(200), ts = 2))
        val out = SessionPolicy.trimToFit(s, json, maxBytes = -1)
        assertEquals(1, out.messages.size)
        assertEquals(2L, out.messages[0].timestamp)
    }

    @Test
    fun defaultMaxSessionBytesIsPinned() {
        assertEquals(4L * 1024L * 1024L, SessionPolicy.MAX_SESSION_BYTES)
    }

    private fun sessionFile(dir: File, name: String, mtime: Long): File =
        File(dir, name).apply {
            writeText("{}")
            check(setLastModified(mtime))
        }

    @Test
    fun selectNewestByMtimeReturnsNewestFirstUnderCap() {
        val dir = tmp.newFolder("listed")
        val oldest = sessionFile(dir, "a_old.json", 1_000L)
        val newest = sessionFile(dir, "c_new.json", 3_000L)
        val middle = sessionFile(dir, "b_mid.json", 2_000L)
        val out = SessionPolicy.selectNewestByMtime(arrayOf(oldest, newest, middle))
        assertEquals(listOf(newest, middle, oldest), out)
    }

    @Test
    fun selectNewestByMtimeCapsAtNewestFiles() {
        val dir = tmp.newFolder("capped")
        val files = (1..5).map { i -> sessionFile(dir, "s$i.json", i * 1_000L) }
        val out = SessionPolicy.selectNewestByMtime(files.toTypedArray(), maxFiles = 2)
        assertEquals(listOf(files[4], files[3]), out)
    }

    @Test
    fun selectNewestByMtimeIgnoresNonSessionFiles() {
        val dir = tmp.newFolder("mixed")
        val keep = sessionFile(dir, "keep.json", 2_000L)
        val noteFile = sessionFile(dir, "note.txt", 9_000L)
        val quarantined = sessionFile(dir, "bad.json.corrupt.123", 8_000L)
        val dirNamedJson = File(dir, "folder.json").apply {
            mkdirs()
            check(setLastModified(7_000L))
        }
        val out = SessionPolicy.selectNewestByMtime(
            arrayOf(noteFile, quarantined, dirNamedJson, keep)
        )
        assertEquals(listOf(keep), out)
    }

    @Test
    fun selectNewestByMtimeNullAndEmptyAreEmpty() {
        assertEquals(emptyList<File>(), SessionPolicy.selectNewestByMtime(null))
        assertEquals(emptyList<File>(), SessionPolicy.selectNewestByMtime(emptyArray()))
    }

    @Test
    fun selectNewestByMtimeZeroAndNegativeCapsSelectNothing() {
        val dir = tmp.newFolder("zero")
        val f = sessionFile(dir, "only.json", 1_000L)
        assertEquals(emptyList<File>(), SessionPolicy.selectNewestByMtime(arrayOf(f), maxFiles = 0))
        assertEquals(emptyList<File>(), SessionPolicy.selectNewestByMtime(arrayOf(f), maxFiles = -3))
    }

    @Test
    fun selectNewestByMtimeEqualMtimeTieBreaksByName() {
        val dir = tmp.newFolder("ties")
        val b = sessionFile(dir, "b.json", 5_000L)
        val a = sessionFile(dir, "a.json", 5_000L)
        val out = SessionPolicy.selectNewestByMtime(arrayOf(b, a))
        assertEquals(listOf(a, b), out)
    }

    @Test
    fun defaultMaxSessionFilesPerListIsPinned() {
        assertEquals(50, SessionPolicy.MAX_SESSION_FILES_PER_LIST)
    }
}
