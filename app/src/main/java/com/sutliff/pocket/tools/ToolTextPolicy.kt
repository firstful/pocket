package com.sutliff.pocket.tools

/**
 * Pure-JVM cap for tool-produced text so a large clipboard or SMS thread
 * cannot flood agent context/memory. Mirrors the bounded-output discipline
 * used for fs_list/contacts/exec/web bodies.
 *
 * Kept Android-free and tiny so the cap decision is unit-testable on a
 * plain JVM (no device, no Robolectric).
 */
object ToolTextPolicy {
    const val MAX_TOOL_TEXT_CHARS: Int = 12_000
    const val TRUNCATED_MARKER: String = "\n...[text truncated]"

    /**
     * Cap [text] to [maxChars] chars, appending [TRUNCATED_MARKER] when cut.
     * A negative [maxChars] is treated as 0. Returns [text] unchanged when it
     * already fits.
     */
    fun cap(text: String, maxChars: Int = MAX_TOOL_TEXT_CHARS): String {
        val limit = maxChars.coerceAtLeast(0)
        if (text.length <= limit) return text
        return text.take(limit) + TRUNCATED_MARKER
    }
}
