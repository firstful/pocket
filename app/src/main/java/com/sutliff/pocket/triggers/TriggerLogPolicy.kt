package com.sutliff.pocket.triggers

/**
 * Pure-JVM cap/trim decisions for [TriggerLog] entry fields.
 *
 * Why: TriggerLog.append() used to persist [TriggerLog.Entry] fields as-is.
 * Callers currently .take() previews/details, but the store was undefended:
 * a noisy or future caller could bloat the 100-entry log toward the 1 MiB
 * on-disk read cap (BoundedFileRead.readTextBounded), causing the log to be
 * rejected as oversized and then quarantined/lost on the next read. Capping
 * at the store boundary keeps the log durable regardless of caller behaviour.
 *
 * Caps are >= current caller usage (NotificationTriggerService takes
 * preview 160/120, detail 300; event strings are short fixed tokens).
 * Pure JVM (no Android) so the decisions are unit-tested on the host JVM.
 */
object TriggerLogPolicy {

    /** Max chars kept for the event token (known values are short, e.g. "ignored_rate_limited"). */
    const val MAX_EVENT_CHARS: Int = 64

    /** Max chars kept for the source package name. */
    const val MAX_PKG_CHARS: Int = 128

    /** Max chars kept for the notification/event preview. >= caller take(160). */
    const val MAX_PREVIEW_CHARS: Int = 200

    /** Max chars kept for the detail/result text. >= caller take(300). */
    const val MAX_DETAIL_CHARS: Int = 500

    /**
     * Return a copy of [entry] with string fields capped to the store limits.
     * [ts] is preserved unchanged. Negative limits are coerced to 0.
     */
    fun cap(
        entry: TriggerLog.Entry,
        maxEvent: Int = MAX_EVENT_CHARS,
        maxPkg: Int = MAX_PKG_CHARS,
        maxPreview: Int = MAX_PREVIEW_CHARS,
        maxDetail: Int = MAX_DETAIL_CHARS,
    ): TriggerLog.Entry {
        val e = if (maxEvent < 0) 0 else maxEvent
        val p = if (maxPkg < 0) 0 else maxPkg
        val pr = if (maxPreview < 0) 0 else maxPreview
        val d = if (maxDetail < 0) 0 else maxDetail
        return entry.copy(
            event = entry.event.take(e),
            pkg = entry.pkg.take(p),
            preview = entry.preview.take(pr),
            detail = entry.detail.take(d),
        )
    }
}
