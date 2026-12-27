package com.sutliff.pocket.triggers

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [TriggerLogPolicy.cap]. No Android classes, no
 * mocks: pure data-class in / data-class out. Guards the TriggerLog write cap
 * so a noisy caller cannot bloat the 100-entry log toward the 1 MiB bounded
 * read cap.
 */
class TriggerLogPolicyTest {

    private fun entry(
        ts: Long = 42L,
        event: String = "matched",
        pkg: String = "com.example.app",
        preview: String = "hello",
        detail: String = "ok",
    ): TriggerLog.Entry = TriggerLog.Entry(ts = ts, event = event, pkg = pkg, preview = preview, detail = detail)

    @Test
    fun underLimitUnchanged() {
        val e = entry()
        assertEquals(e, TriggerLogPolicy.cap(e))
    }

    @Test
    fun capsAllStringFields() {
        val out = TriggerLogPolicy.cap(
            entry(
                event = "e".repeat(100),
                pkg = "p".repeat(300),
                preview = "v".repeat(1000),
                detail = "d".repeat(2000),
            )
        )
        assertEquals("e".repeat(64), out.event)
        assertEquals("p".repeat(128), out.pkg)
        assertEquals("v".repeat(200), out.preview)
        assertEquals("d".repeat(500), out.detail)
        assertEquals(42L, out.ts)
    }

    @Test
    fun capsWithCustomLimits() {
        val out = TriggerLogPolicy.cap(
            entry(event = "event-name", pkg = "pkg-name", preview = "preview-text", detail = "detail-text"),
            maxEvent = 5, maxPkg = 3, maxPreview = 4, maxDetail = 2,
        )
        assertEquals("event", out.event)
        assertEquals("pkg", out.pkg)
        assertEquals("prev", out.preview)
        assertEquals("de", out.detail)
    }

    @Test
    fun exactLimitUnchanged() {
        val e = entry(event = "e".repeat(64), pkg = "p".repeat(128), preview = "v".repeat(200), detail = "d".repeat(500))
        assertEquals(e, TriggerLogPolicy.cap(e))
    }

    @Test
    fun emptyFieldsStayEmpty() {
        val e = entry(event = "", pkg = "", preview = "", detail = "")
        assertEquals(e, TriggerLogPolicy.cap(e))
    }

    @Test
    fun negativeLimitsCoercedToZero() {
        val out = TriggerLogPolicy.cap(entry(), maxEvent = -1, maxPkg = -2, maxPreview = -3, maxDetail = -4)
        assertEquals("", out.event)
        assertEquals("", out.pkg)
        assertEquals("", out.preview)
        assertEquals("", out.detail)
        assertEquals(42L, out.ts)
    }

    @Test
    fun preservesTimestampAndShortFields() {
        val out = TriggerLogPolicy.cap(entry(ts = 987L, preview = "short", detail = "d".repeat(600)))
        assertEquals(987L, out.ts)
        assertEquals("short", out.preview)
        assertEquals(500, out.detail.length)
    }

    @Test
    fun knownCallerShapesUnchanged() {
        // Mirror NotificationTriggerService usage: preview take(160)/take(120),
        // detail take(300), short event tokens -- all must survive the cap.
        val e = entry(event = "ignored_rate_limited", preview = "x".repeat(160), detail = "y".repeat(300))
        assertEquals(e, TriggerLogPolicy.cap(e))
    }

    @Test
    fun defaultConstantsArePinned() {
        assertEquals(64, TriggerLogPolicy.MAX_EVENT_CHARS)
        assertEquals(128, TriggerLogPolicy.MAX_PKG_CHARS)
        assertEquals(200, TriggerLogPolicy.MAX_PREVIEW_CHARS)
        assertEquals(500, TriggerLogPolicy.MAX_DETAIL_CHARS)
        assertTrue(TriggerLogPolicy.MAX_PREVIEW_CHARS >= 160)
        assertTrue(TriggerLogPolicy.MAX_DETAIL_CHARS >= 300)
    }
}
