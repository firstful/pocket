package com.sutliff.pocket.data

/**
 * Pure-JVM cap/trim decisions for [OutboxStore].
 *
 * Why: the outbox used to append unbounded messages and store full message
 * text. A large backlog (or a single huge message) can grow the on-disk JSON
 * past [BoundedFileRead.DEFAULT_MAX_BYTES] (1 MiB), which makes [OutboxStore.load]
 * reject the file as oversized; before this cap, load() silently returned empty
 * and the next add() overwrote the whole oversized file, losing the queue.
 *
 * [trim] caps per-message text and keeps only the newest [MAX_MESSAGES] entries
 * (oldest dropped) so the serialized outbox stays well under the 1 MiB read cap.
 * Pure JVM (no Android) so the decisions are unit-tested on the host JVM.
 */
object OutboxPolicy {

    /** Max queued messages kept on disk (oldest trimmed when exceeded). */
    const val MAX_MESSAGES: Int = 200

    /** Max chars kept per queued message text. */
    const val MAX_MESSAGE_TEXT_CHARS: Int = 4000

    /**
     * Normalize [messages] for durable storage: cap each message's text to
     * [maxTextChars] and keep only the newest [maxMessages] (oldest trimmed).
     * Order of the kept messages is preserved. Negative limits are coerced to 0.
     */
    fun trim(
        messages: List<QueuedMessage>,
        maxMessages: Int = MAX_MESSAGES,
        maxTextChars: Int = MAX_MESSAGE_TEXT_CHARS,
    ): List<QueuedMessage> {
        val msgLimit = if (maxMessages < 0) 0 else maxMessages
        val textLimit = if (maxTextChars < 0) 0 else maxTextChars
        if (msgLimit == 0) return emptyList()
        val capped = messages.map { msg ->
            if (msg.text.length <= textLimit) msg else msg.copy(text = msg.text.take(textLimit))
        }
        return if (capped.size <= msgLimit) capped else capped.takeLast(msgLimit)
    }
}
