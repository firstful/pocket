package com.sutliff.pocket.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [OutboxPolicy.trim]. No Android classes, no mocks:
 * pure data-class in / data-class out. Guards the outbox write cap so a large
 * backlog or oversized message cannot grow outbox.json past the bounded read cap.
 */
class OutboxPolicyTest {

    private fun msg(text: String, ts: Long = 1L, session: String = "s1"): QueuedMessage =
        QueuedMessage(sessionId = session, text = text, timestamp = ts)

    @Test
    fun underLimitPreservesMessages() {
        val msgs = listOf(msg("a", 1), msg("b", 2), msg("c", 3))
        val out = OutboxPolicy.trim(msgs, maxMessages = 200, maxTextChars = 4000)
        assertEquals(msgs, out)
    }

    @Test
    fun trimsOldestWhenOverMaxMessages() {
        val msgs = (1L..5L).map { msg("m$it", ts = it) }
        val out = OutboxPolicy.trim(msgs, maxMessages = 3, maxTextChars = 4000)
        assertEquals(listOf("m3", "m4", "m5"), out.map { it.text })
        assertEquals(listOf(3L, 4L, 5L), out.map { it.timestamp })
    }

    @Test
    fun capsPerMessageText() {
        val long = "x".repeat(50)
        val out = OutboxPolicy.trim(listOf(msg(long, 7)), maxMessages = 200, maxTextChars = 10)
        assertEquals(1, out.size)
        assertEquals("x".repeat(10), out[0].text)
        assertEquals(7L, out[0].timestamp)
        assertEquals("s1", out[0].sessionId)
    }

    @Test
    fun exactLimitUnchanged() {
        val msgs = (1L..3L).map { msg("m$it", ts = it) }
        val out = OutboxPolicy.trim(msgs, maxMessages = 3, maxTextChars = 100)
        assertEquals(listOf("m1", "m2", "m3"), out.map { it.text })
    }

    @Test
    fun emptyListReturnsEmpty() {
        assertTrue(OutboxPolicy.trim(emptyList(), maxMessages = 200, maxTextChars = 4000).isEmpty())
    }

    @Test
    fun zeroMaxMessagesReturnsEmpty() {
        val out = OutboxPolicy.trim(listOf(msg("a", 1)), maxMessages = 0, maxTextChars = 4000)
        assertTrue(out.isEmpty())
    }

    @Test
    fun negativeLimitsCoercedToZero() {
        val out = OutboxPolicy.trim(listOf(msg("hello", 1)), maxMessages = -1, maxTextChars = -5)
        assertTrue(out.isEmpty())
    }

    @Test
    fun textExactlyAtLimitUnchanged() {
        val exact = "a".repeat(4000)
        val out = OutboxPolicy.trim(listOf(msg(exact, 1)), maxMessages = 200, maxTextChars = 4000)
        assertEquals(exact, out[0].text)
    }

    @Test
    fun trimsCountAndCapsTextTogether() {
        val msgs = (1L..4L).map { msg("msg-$it-" + "z".repeat(20), ts = it) }
        val out = OutboxPolicy.trim(msgs, maxMessages = 2, maxTextChars = 8)
        assertEquals(2, out.size)
        assertEquals(listOf(3L, 4L), out.map { it.timestamp })
        // each text capped to 8 chars
        assertTrue(out.all { it.text.length == 8 })
        assertEquals("msg-3-zz", out[0].text)
        assertEquals("msg-4-zz", out[1].text)
    }

    @Test
    fun defaultConstantsArePinned() {
        assertEquals(200, OutboxPolicy.MAX_MESSAGES)
        assertEquals(4000, OutboxPolicy.MAX_MESSAGE_TEXT_CHARS)
    }
}
