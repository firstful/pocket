package com.sutliff.pocket.triggers

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class NotificationWindowPolicyTest {

    @Test
    fun firstCallNoKeyNoPreviousAllows() {
        val d = NotificationWindowPolicy.decide(
            nowMs = 1_000L,
            lastForKeyMs = null,
            lastHandledMs = 0L,
        )
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun duplicateWithinWindowSuppressed() {
        val now = 200_000L
        val lastKey = now - (NotificationWindowPolicy.DEDUPE_WINDOW_MS - 1)
        val d = NotificationWindowPolicy.decide(now, lastKey, lastHandledMs = 0L)
        assertEquals(NotificationWindowPolicy.Decision.Duplicate, d)
    }

    @Test
    fun duplicateAtExactWindowBoundaryAllows() {
        val now = 200_000L
        val lastKey = now - NotificationWindowPolicy.DEDUPE_WINDOW_MS
        val d = NotificationWindowPolicy.decide(now, lastKey, lastHandledMs = 0L)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun duplicateOverWindowAllows() {
        val now = 200_000L
        val lastKey = now - (NotificationWindowPolicy.DEDUPE_WINDOW_MS + 1)
        val d = NotificationWindowPolicy.decide(now, lastKey, lastHandledMs = 0L)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun rateLimitedWithinWindowSuppressed() {
        val now = 200_000L
        val lastHandled = now - (NotificationWindowPolicy.MIN_INTERVAL_MS - 1)
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = null, lastHandledMs = lastHandled)
        assertEquals(NotificationWindowPolicy.Decision.RateLimited, d)
    }

    @Test
    fun rateLimitedAtExactWindowBoundaryAllows() {
        val now = 200_000L
        val lastHandled = now - NotificationWindowPolicy.MIN_INTERVAL_MS
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = null, lastHandledMs = lastHandled)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun rateLimitedOverWindowAllows() {
        val now = 200_000L
        val lastHandled = now - (NotificationWindowPolicy.MIN_INTERVAL_MS + 1)
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = null, lastHandledMs = lastHandled)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun backwardStepNegativeDeltaForKeyAllows() {
        // Clock jumped backward: now is before the stored key stamp. A naive
        // (now-last) < WINDOW check would be negative < WINDOW == true forever,
        // silently suppressing triggers. Policy must treat as expired/allow.
        val lastKey = 500_000L
        val now = 100_000L // backward step
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = lastKey, lastHandledMs = 0L)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun backwardStepNegativeDeltaForRateLimitAllows() {
        val lastHandled = 500_000L
        val now = 100_000L // backward step
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = null, lastHandledMs = lastHandled)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun backwardStepNegativeDeltaForBothAllows() {
        val now = 100_000L
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = 500_000L, lastHandledMs = 500_000L)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun duplicateTakesPrecedenceOverRateLimitWhenBothInsideWindow() {
        val now = 200_000L
        val lastKey = now - 1_000L
        val lastHandled = now - 1_000L
        val d = NotificationWindowPolicy.decide(now, lastForKeyMs = lastKey, lastHandledMs = lastHandled)
        assertEquals(NotificationWindowPolicy.Decision.Duplicate, d)
    }

    @Test
    fun negativeLastHandledMeansNoPrevious() {
        val d = NotificationWindowPolicy.decide(50_000L, lastForKeyMs = null, lastHandledMs = -1L)
        assertEquals(NotificationWindowPolicy.Decision.Proceed, d)
    }

    @Test
    fun pruneCutoffNullWhenSmall() {
        assertNull(NotificationWindowPolicy.pruneCutoff(nowMs = 500_000L, size = 200))
        assertNull(NotificationWindowPolicy.pruneCutoff(nowMs = 500_000L, size = 0))
    }

    @Test
    fun pruneCutoffWhenOverThreshold() {
        val now = 500_000L
        val cutoff = NotificationWindowPolicy.pruneCutoff(nowMs = now, size = 201)
        assertEquals(now - NotificationWindowPolicy.DEDUPE_WINDOW_MS, cutoff)
    }

    @Test
    fun pruneCutoffKeepsInWindowEntry() {
        // entry at now-60s is within 120s window => value >= cutoff => not pruned
        val now = 500_000L
        val cutoff = NotificationWindowPolicy.pruneCutoff(now, size = 999)!!
        val inWindow = now - 60_000L
        assert(inWindow >= cutoff)
    }

    @Test
    fun pruneCutoffRemovesOldEntry() {
        val now = 500_000L
        val cutoff = NotificationWindowPolicy.pruneCutoff(now, size = 999)!!
        val old = now - NotificationWindowPolicy.DEDUPE_WINDOW_MS - 1
        assert(old < cutoff)
    }

    @Test
    fun pruneCutoffKeepsFutureStampedAnomaly() {
        // Future-stamped entry (clock anomaly) should NOT be pruned as "old".
        val now = 500_000L
        val cutoff = NotificationWindowPolicy.pruneCutoff(now, size = 999)!!
        val futureStamped = now + 60_000L
        assert(futureStamped >= cutoff)
    }
}
