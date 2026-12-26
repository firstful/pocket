package com.sutliff.pocket.tools

/**
 * Bounded limit/format for `contacts` output.
 *
 * `ContactsTool` used to iterate the whole contacts cursor and join every
 * matching row into one string, so a broad name search (`%query%`) returned
 * every contact row into the agent context/memory (the same class of
 * problem capped by [FsListPolicy] / `BoundedProcessOutput` elsewhere).
 * This pure-JVM policy resolves the caller-supplied `limit` arg
 * (default [DEFAULT_CONTACTS], clamped to 1..[MAX_CONTACTS]) and formats
 * at most that many already-collected `"name: number"` entries under a
 * character cap, appending a truncation marker when the caller peeked a
 * further row (or the char cap cut the output). The cursor loop itself
 * lives in `ContactsTool` (Android), which breaks as soon as the limit is
 * reached and one more row exists -- it never materialises more rows than
 * the limit.
 */
object ContactsPolicy {

    const val MAX_CONTACTS: Int = 100
    const val DEFAULT_CONTACTS: Int = 50
    const val MAX_CONTACTS_CHARS: Int = 12_000

    private const val TRUNCATED_LINE_PREFIX = "...[contacts truncated: showing first "

    fun resolveLimit(requested: Int?): Int =
        (requested ?: DEFAULT_CONTACTS).coerceIn(1, MAX_CONTACTS)

    fun format(
        entries: List<String>,
        truncated: Boolean = false,
        maxChars: Int = MAX_CONTACTS_CHARS,
    ): String {
        if (entries.isEmpty()) return ""
        val charCap = maxChars.coerceAtLeast(0)
        val sb = StringBuilder()
        var shown = 0
        var wasTruncated = truncated
        for (entry in entries) {
            val nextLength = if (shown == 0) entry.length else sb.length + 1 + entry.length
            if (nextLength > charCap) {
                wasTruncated = true
                break
            }
            if (shown > 0) sb.append("\n")
            sb.append(entry)
            shown++
        }
        if (shown < entries.size) wasTruncated = true
        if (wasTruncated) {
            if (sb.isNotEmpty()) sb.append("\n")
            sb.append(TRUNCATED_LINE_PREFIX).append(shown).append(" contacts]")
        }
        return sb.toString()
    }
}
