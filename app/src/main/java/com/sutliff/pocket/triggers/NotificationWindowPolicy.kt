package com.sutliff.pocket.triggers

/**
 * Pure-JVM dedupe/rate-limit decision for notification triggers (task 134).
 *
 * Uses a monotonic time source (caller passes SystemClock.elapsedRealtime()) so a
 * wall-clock step (cold boot with stale RTC then NTP, manual time/timezone edit)
 * cannot make an elapsed delta negative and suppress triggers forever. No Android
 * imports so the decision math is plain-JVM testable.
 */
object NotificationWindowPolicy {
    const val DEDUPE_WINDOW_MS = 120_000L
    const val MIN_INTERVAL_MS = 10_000L
    /** Only prune the dedupe map when it grows beyond this size (matches service). */
    const val PRUNE_SIZE_THRESHOLD = 200

    enum class Decision {
        Proceed,
        Duplicate,
        RateLimited,
    }

    /**
     * Decide whether a notification should proceed.
     *
     * A negative elapsed delta (now < stored) means the clock source jumped
     * backward or the stored stamp is invalid; treat the stored stamp as EXPIRED
     * (allow) rather than "still inside the window" (which would suppress
     * triggers forever until the clock catches up).
     *
     * [lastHandledMs] <= 0 means "no previous handled notification" (allow).
     */
    fun decide(nowMs: Long, lastForKeyMs: Long?, lastHandledMs: Long): Decision {
        if (lastForKeyMs != null) {
            val delta = nowMs - lastForKeyMs
            if (delta >= 0 && delta < DEDUPE_WINDOW_MS) return Decision.Duplicate
        }
        if (lastHandledMs > 0) {
            val delta = nowMs - lastHandledMs
            if (delta >= 0 && delta < MIN_INTERVAL_MS) return Decision.RateLimited
        }
        return Decision.Proceed
    }

    /**
     * Prune cutoff (monotonic ms) for the recent-dedupe map, or null when the map
     * is small enough to skip pruning. Entries older than the dedupe window are
     * removed; an anomalous future-stamped entry (value > now, clock anomaly) is
     * >= cutoff and is NOT removed, which is the safe choice.
     */
    fun pruneCutoff(nowMs: Long, size: Int): Long? {
        if (size <= PRUNE_SIZE_THRESHOLD) return null
        return nowMs - DEDUPE_WINDOW_MS
    }
}
