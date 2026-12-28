package com.sutliff.pocket.data

/**
 * Pure-JVM cap for streamed assistant content accumulation.
 *
 * AgentSessionManager (rook + main chat loops) and HeadlessAgentRuntime append
 * every SSE content delta into a StringBuilder. BoundedLineReader caps each
 * SSE *line* and SessionPolicy caps the session at save time, but a trickle
 * (or runaway) stream can still grow the in-memory builder without bound
 * because OkHttp readTimeout is idle-only (a trickle resets it). This policy
 * bounds total accumulated content chars in memory and at persistence.
 *
 * Cap is aligned under [SessionPolicy.MAX_SESSION_BYTES] (4 MiB) so capped
 * content can never by itself overflow the session read cap. Pure JVM (no
 * Android) so the append/cap decisions are unit-tested on the host JVM.
 */
object StreamContentPolicy {

    /**
     * Max accumulated streamed content chars. 4M chars, aligned under the 4 MiB
     * session size cap (and well within a single heap allocation on device).
     */
    const val MAX_STREAM_CONTENT_CHARS: Int = 4 * 1024 * 1024

    /** Marker appended once to the builder when the cap is first reached. */
    const val TRUNCATED_MARKER: String = "\n...[stream content truncated]"

    /**
     * Append [delta] to [builder] up to [maxChars] total content. Returns the
     * portion actually appended (may be empty, never larger than [delta]); callers
     * should emit only this portion to the UI. When the cap is crossed the kept
     * prefix of [delta] plus [TRUNCATED_MARKER] is appended to [builder] (so the
     * marker is persisted in the final/stored message) and further deltas are
     * dropped. The stream must still be drained by the caller.
     */
    fun appendBounded(
        builder: StringBuilder,
        delta: String,
        maxChars: Int = MAX_STREAM_CONTENT_CHARS,
    ): String {
        if (delta.isEmpty()) return ""
        val cap = if (maxChars < 0) 0 else maxChars
        val remaining = cap - builder.length
        if (remaining <= 0) return ""
        if (delta.length <= remaining) {
            builder.append(delta)
            return delta
        }
        val slice = delta.substring(0, remaining)
        builder.append(slice)
        builder.append(TRUNCATED_MARKER)
        return slice
    }
}
