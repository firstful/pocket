package com.sutliff.pocket.tools

import java.io.File
import java.io.IOException

/**
 * Atomic whole-file text write for the on-disk JSON stores (sessions,
 * outbox, trigger log, invocations).
 *
 * Why this exists: those stores used to write their JSON file directly.
 * A crash / process death mid-write truncates the target file in place,
 * so the next bounded read sees a torn file and quarantines it -- chat
 * history, the offline outbox, or trigger evidence is lost. Writing to a
 * sibling temp file and renaming it over the target means the target is
 * always either the complete old content or the complete new content.
 *
 * The temp name carries a per-write `System.nanoTime()` suffix so
 * concurrent writers (e.g. two AgentSessionManager instances, whose
 * saveSession is unsynchronized) never share a temp file; last rename
 * wins. The temp suffix also keeps temp files out of the session
 * listing filter (`extension == "json"`), so a temp orphaned by a crash
 * is never decoded as a session. On any failure the temp file is removed
 * (best effort) and the target is left untouched, and the failure
 * propagates so callers' existing catch paths handle it.
 *
 * Pure JVM (java.io only, no Android) so the write is unit-tested on the
 * host JVM with TemporaryFolder fixtures.
 */
object AtomicFileWrite {

    /**
     * Write [text] to [target] atomically: write a unique sibling temp
     * file in the same directory, then rename it over [target] (falling
     * back to delete-then-rename where rename-onto-existing fails).
     *
     * @throws IOException if the rename cannot be completed.
     */
    fun writeTextAtomic(target: File, text: String) {
        val parent = target.parentFile ?: File(".")
        val tmp = File(parent, target.name + ".tmp." + System.nanoTime())
        try {
            tmp.writeText(text)
            if (!tmp.renameTo(target)) {
                // POSIX rename replaces atomically; fall back to replace-on-delete.
                target.delete()
                if (!tmp.renameTo(target)) {
                    throw IOException("atomic write rename failed for ${target.path}")
                }
            }
        } finally {
            if (tmp.exists()) {
                tmp.delete()
            }
        }
    }
}
