package com.sutliff.pocket.tools

import java.io.File

/**
 * Bounded formatting for `fs_list` output.
 *
 * Both `fs_list` implementations used to join every entry returned by
 * `listFiles()` into one string, so a directory with thousands of files
 * produced an unbounded string in the agent context/memory (the same class
 * of problem as the unbounded subprocess/file reads capped by
 * [BoundedProcessOutput] / `BoundedFileRead`). This pure-JVM policy caps
 * the shown entry count and character count, keeps the first entries in the
 * original format, and appends a truncation marker naming the total count.
 * A null or empty listing keeps the historical `(empty)` result.
 */
object FsListPolicy {

    const val MAX_FS_LIST_ENTRIES: Int = 500
    const val MAX_FS_LIST_CHARS: Int = 12_000

    private const val TRUNCATED_LINE_PREFIX = "...[fs_list truncated: showing first "

    fun formatEntries(
        files: Array<out File>?,
        maxEntries: Int = MAX_FS_LIST_ENTRIES,
        maxChars: Int = MAX_FS_LIST_CHARS,
    ): String {
        if (files.isNullOrEmpty()) return "(empty)"
        val entryCap = maxEntries.coerceAtLeast(0)
        val charCap = maxChars.coerceAtLeast(0)
        val sb = StringBuilder()
        var shown = 0
        var truncated = false
        for (f in files) {
            if (shown >= entryCap) {
                truncated = true
                break
            }
            val type = if (f.isDirectory) "DIR" else "FILE"
            val size = if (f.isFile) " (${f.length()} bytes)" else ""
            val line = "$type  ${f.name}$size"
            val nextLength = if (shown == 0) line.length else sb.length + 1 + line.length
            if (nextLength > charCap) {
                truncated = true
                break
            }
            if (shown > 0) sb.append("\n")
            sb.append(line)
            shown++
        }
        if (shown < files.size) truncated = true
        val marker = TRUNCATED_LINE_PREFIX + shown + " of " + files.size + " entries]"
        if (truncated) {
            if (sb.isNotEmpty()) sb.append("\n")
            sb.append(marker)
        }
        return sb.toString()
    }
}
