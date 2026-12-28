package com.sutliff.pocket.runtime

/**
 * Pure-JVM expansion caps for the pure-Java tar.gz extractor in
 * [ProotManager.extractTarGzJava].
 *
 * Why: the compressed download/bundled copy is already capped
 * (256 MiB, `BoundedProcessOutput.MAX_ALPINE_TAR_BYTES`), but gzip
 * expansion is unbounded -- a zero-filled tar compresses roughly
 * 1000:1, so a small or trusted-looking archive could expand to many
 * GiB on disk (filling app storage during first launch) or to a
 * huge number of tiny entries (inode/metadata exhaustion). Worse,
 * the GNU longname/longlink branch allocated `ByteArray(size)` from
 * the 12-octal-digit header (~8 GiB max) before reading anything,
 * so one crafted header could OOM the app instantly.
 *
 * These decisions are pure so they can be unit-tested on a plain JVM
 * without Android, a real archive, or ProotManager's Context.
 *
 * The caps are generous for the real artifacts (an Alpine minirootfs
 * is a few thousand files and well under 1 GiB decompressed once
 * provisioned packages are included) while still bounding a hostile
 * archive. The system-tar fast path in `extractTarGz()` has no
 * equivalent cap and is a documented residual: there the compressed
 * download cap and available device storage are the only bounds.
 */
object TarExtractionPolicy {

    /** Max tar entries (every non-terminal header, metadata included). */
    const val MAX_TAR_ENTRIES: Int = 100_000

    /** Max cumulative decompressed payload bytes across all entries. */
    const val MAX_TAR_TOTAL_BYTES: Long = 2L * 1024L * 1024L * 1024L

    /** Max GNU longname/longlink (`L`/`K`) payload bytes allocated at once. */
    const val MAX_TAR_LONGNAME_BYTES: Long = 1024L * 1024L

    /**
     * True when [entryCount] (1-based, including the entry being
     * examined) exceeds [maxEntries]. A negative [maxEntries] is
     * treated as 0, so any entry exceeds a non-positive cap.
     */
    fun exceedsEntryLimit(entryCount: Int, maxEntries: Int = MAX_TAR_ENTRIES): Boolean {
        val limit = if (maxEntries < 0) 0 else maxEntries
        return entryCount > limit
    }

    /**
     * True when adding an entry payload of [entrySize] bytes to the
     * running [totalBytes] would exceed [maxBytes]. A negative
     * [entrySize] is always rejected; a negative [maxBytes] is treated
     * as 0 and a negative [totalBytes] as 0. The comparison avoids
     * `totalBytes + entrySize` so it cannot overflow.
     */
    fun exceedsTotalBytes(totalBytes: Long, entrySize: Long, maxBytes: Long = MAX_TAR_TOTAL_BYTES): Boolean {
        if (entrySize < 0L) return true
        val limit = if (maxBytes < 0L) 0L else maxBytes
        val base = if (totalBytes < 0L) 0L else totalBytes
        return entrySize > limit - base
    }

    /**
     * True when a GNU longname/longlink payload of [size] bytes must
     * be rejected BEFORE allocating `ByteArray(size)`. A negative
     * [size] is rejected; a negative [maxBytes] is treated as 0.
     */
    fun exceedsLongNamePayload(size: Long, maxBytes: Long = MAX_TAR_LONGNAME_BYTES): Boolean {
        val limit = if (maxBytes < 0L) 0L else maxBytes
        return size < 0L || size > limit
    }
}
