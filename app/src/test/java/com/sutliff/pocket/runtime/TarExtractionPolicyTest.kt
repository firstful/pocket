package com.sutliff.pocket.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [TarExtractionPolicy] -- the expansion caps
 * bounding ProotManager.extractTarGzJava (entry count, cumulative
 * decompressed bytes, GNU longname/longlink payload). No Android
 * classes, no Context, no mocks, no real archives.
 */
class TarExtractionPolicyTest {

    // --- cap pins (shipped values cannot silently drift) ---

    @Test
    fun capPins() {
        assertEquals(100_000, TarExtractionPolicy.MAX_TAR_ENTRIES)
        assertEquals(2L * 1024L * 1024L * 1024L, TarExtractionPolicy.MAX_TAR_TOTAL_BYTES)
        assertEquals(1024L * 1024L, TarExtractionPolicy.MAX_TAR_LONGNAME_BYTES)
    }

    // --- exceedsEntryLimit ---

    @Test
    fun entryLimitFalseUnderDefaultCap() {
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(0))
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(1))
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(TarExtractionPolicy.MAX_TAR_ENTRIES - 1))
    }

    @Test
    fun entryLimitFalseAtExactDefaultCap() {
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(TarExtractionPolicy.MAX_TAR_ENTRIES))
    }

    @Test
    fun entryLimitTrueOverDefaultCap() {
        assertTrue(TarExtractionPolicy.exceedsEntryLimit(TarExtractionPolicy.MAX_TAR_ENTRIES + 1))
    }

    @Test
    fun entryLimitCustomMax() {
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(5, maxEntries = 5))
        assertTrue(TarExtractionPolicy.exceedsEntryLimit(6, maxEntries = 5))
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(0, maxEntries = 5))
    }

    @Test
    fun entryLimitNegativeMaxRejectsAnyEntry() {
        assertTrue(TarExtractionPolicy.exceedsEntryLimit(1, maxEntries = -1))
        assertFalse(TarExtractionPolicy.exceedsEntryLimit(0, maxEntries = -1))
    }

    // --- exceedsTotalBytes ---

    @Test
    fun totalBytesFalseWhenUnderCap() {
        assertFalse(TarExtractionPolicy.exceedsTotalBytes(0L, 0L))
        assertFalse(TarExtractionPolicy.exceedsTotalBytes(100L, 200L, maxBytes = 1024L))
    }

    @Test
    fun totalBytesFalseAtExactCap() {
        assertFalse(TarExtractionPolicy.exceedsTotalBytes(1024L, 0L, maxBytes = 1024L))
        assertFalse(TarExtractionPolicy.exceedsTotalBytes(512L, 512L, maxBytes = 1024L))
        assertFalse(
            TarExtractionPolicy.exceedsTotalBytes(
                TarExtractionPolicy.MAX_TAR_TOTAL_BYTES, 0L
            )
        )
    }

    @Test
    fun totalBytesTrueOverCap() {
        assertTrue(TarExtractionPolicy.exceedsTotalBytes(512L, 513L, maxBytes = 1024L))
        assertTrue(
            TarExtractionPolicy.exceedsTotalBytes(
                TarExtractionPolicy.MAX_TAR_TOTAL_BYTES, 1L
            )
        )
        assertTrue(TarExtractionPolicy.exceedsTotalBytes(0L, 1025L, maxBytes = 1024L))
    }

    @Test
    fun totalBytesNegativeEntrySizeRejected() {
        assertTrue(TarExtractionPolicy.exceedsTotalBytes(0L, -1L, maxBytes = 1024L))
    }

    @Test
    fun totalBytesNegativeMaxTreatedAsZero() {
        assertFalse(TarExtractionPolicy.exceedsTotalBytes(0L, 0L, maxBytes = -1L))
        assertTrue(TarExtractionPolicy.exceedsTotalBytes(0L, 1L, maxBytes = -1L))
    }

    @Test
    fun totalBytesNegativeTotalTreatedAsZero() {
        assertFalse(TarExtractionPolicy.exceedsTotalBytes(-100L, 50L, maxBytes = 1024L))
        assertTrue(TarExtractionPolicy.exceedsTotalBytes(-100L, 2000L, maxBytes = 1024L))
    }

    @Test
    fun totalBytesDoesNotOverflow() {
        // total + entry would overflow Long.MAX here; the check must not.
        assertTrue(
            TarExtractionPolicy.exceedsTotalBytes(
                Long.MAX_VALUE - 10L, 20L, maxBytes = Long.MAX_VALUE
            )
        )
        assertFalse(
            TarExtractionPolicy.exceedsTotalBytes(
                Long.MAX_VALUE - 10L, 10L, maxBytes = Long.MAX_VALUE
            )
        )
    }

    // --- exceedsLongNamePayload ---

    @Test
    fun longNamePayloadFalseUnderAndAtDefaultCap() {
        assertFalse(TarExtractionPolicy.exceedsLongNamePayload(0L))
        assertFalse(TarExtractionPolicy.exceedsLongNamePayload(100L))
        assertFalse(TarExtractionPolicy.exceedsLongNamePayload(TarExtractionPolicy.MAX_TAR_LONGNAME_BYTES))
    }

    @Test
    fun longNamePayloadTrueOverDefaultCap() {
        assertTrue(TarExtractionPolicy.exceedsLongNamePayload(TarExtractionPolicy.MAX_TAR_LONGNAME_BYTES + 1L))
        // The 12-octal-digit header can claim ~8 GiB; that must be rejected
        // before any ByteArray(size) allocation.
        assertTrue(TarExtractionPolicy.exceedsLongNamePayload(8L * 1024L * 1024L * 1024L))
    }

    @Test
    fun longNamePayloadNegativeSizeRejected() {
        assertTrue(TarExtractionPolicy.exceedsLongNamePayload(-1L))
    }

    @Test
    fun longNamePayloadCustomMax() {
        assertFalse(TarExtractionPolicy.exceedsLongNamePayload(10L, maxBytes = 10L))
        assertTrue(TarExtractionPolicy.exceedsLongNamePayload(11L, maxBytes = 10L))
        assertTrue(TarExtractionPolicy.exceedsLongNamePayload(1L, maxBytes = -1L))
        assertFalse(TarExtractionPolicy.exceedsLongNamePayload(0L, maxBytes = -1L))
    }
}
