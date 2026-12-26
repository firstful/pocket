package com.sutliff.pocket.data

import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [SessionPolicy.trimToFit]. No Android classes, no mocks:
 * pure data-class in / data-class out. Guards the session write cap so a long
 * conversation cannot grow a session JSON past the bounded read cap (which would
 * make it permanently unreadable and silently skipped by the session store).
 */
class SessionPolicyTest {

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
}
