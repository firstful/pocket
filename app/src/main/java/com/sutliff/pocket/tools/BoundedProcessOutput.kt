package com.sutliff.pocket.tools

import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Bounded, timeout-enforced collection of a subprocess's merged stdout/stderr.
 *
 * Why this exists: the agent's exec/pkg/disk tools used to do
 * `process.inputStream.bufferedReader().readText()` followed by
 * `process.waitFor()` with no timeout and no size cap. A command that
 * produces unbounded output OOMs the app; a command that hangs (or never
 * closes stdout) hangs the agent session forever. This helper drains the
 * stream on a daemon thread (so a chatty process never blocks on a full
 * pipe), keeps at most [maxChars] in memory, enforces a wall-clock
 * timeout, and kills the process on timeout.
 *
 * The cap/format decisions are pure ([cap], [format]) so they can be
 * unit-tested on a plain JVM without Android or a real subprocess.
 */
object BoundedProcessOutput {

    const val DEFAULT_MAX_CHARS: Int = 12_000
    const val DEFAULT_TIMEOUT_MS: Long = 30_000L
    const val TRUNCATED_MARKER: String = "\n...[output truncated]"

    data class Result(
        val output: String,
        val exitCode: Int?,
        val timedOut: Boolean,
        val truncated: Boolean,
    )

    /**
     * Pure cap decision: return at most [maxChars] chars of [text] and
     * append [TRUNCATED_MARKER] when the text was cut. A negative [maxChars]
     * is treated as 0. The returned boolean is true only when truncation
     * actually happened.
     */
    fun cap(text: String, maxChars: Int = DEFAULT_MAX_CHARS): Pair<String, Boolean> {
        val limit = if (maxChars < 0) 0 else maxChars
        if (text.length <= limit) return text to false
        return text.take(limit) + TRUNCATED_MARKER to true
    }

    /**
     * Pure format decision: render the tool-facing result string.
     * Timed-out runs report `Exit code: Timeout` (exit code is unknown /
     * meaningless after a kill). Non-timed-out runs report the numeric
     * exit code, or `unknown` if no code is available.
     */
    fun format(exitCode: Int?, output: String, timedOut: Boolean): String {
        val code = if (timedOut) "Timeout" else (exitCode?.toString() ?: "unknown")
        return "Exit code: $code\n$output"
    }

    /**
     * Run-to-completion collection with a size cap and a wall-clock timeout.
     *
     * The process's stdout must already be merged with stderr by the caller
     * (`redirectErrorStream(true)`) for a single-stream drain; this method
     * reads [Process.getInputStream].
     */
    fun runBounded(
        process: Process,
        maxChars: Int = DEFAULT_MAX_CHARS,
        timeoutMs: Long = DEFAULT_TIMEOUT_MS,
    ): Result {
        val sb = StringBuilder(minOf(maxChars.coerceAtLeast(0), 4096))
        val truncated = AtomicBoolean(false)
        val lock = Any()
        val readerThread = Thread({
            try {
                process.inputStream.bufferedReader().use { reader ->
                    val buf = CharArray(4096)
                    while (true) {
                        val n = reader.read(buf)
                        if (n <= 0) break
                        synchronized(lock) {
                            val limit = maxChars.coerceAtLeast(0)
                            val remaining = limit - sb.length
                            if (remaining > 0) {
                                sb.append(buf, 0, minOf(n, remaining))
                            }
                            if (n > remaining) {
                                truncated.set(true)
                            }
                        }
                        // keep draining even after the cap so the process never
                        // blocks on a full pipe; we just stop storing.
                    }
                }
            } catch (_: Exception) {
                // stream closed on kill / process exit — normal
            }
        }, "pocket-bounded-read")
        readerThread.isDaemon = true
        readerThread.start()

        val finished = try {
            process.waitFor(timeoutMs, TimeUnit.MILLISECONDS)
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
            false
        } catch (_: Exception) {
            false
        }

        if (!finished) {
            try { process.destroyForcibly() } catch (_: Exception) {}
            try { process.waitFor(2, TimeUnit.SECONDS) } catch (_: Exception) {}
        }

        // Let the drain thread flush whatever the process produced before
        // exit/kill. Once the process is dead the pipe closes and the
        // reader unblocks, so this join is bounded in practice.
        try { readerThread.join(1000) } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
        } catch (_: Exception) {}

        val (output, wasTruncated) = synchronized(lock) {
            val raw = sb.toString()
            val t = truncated.get()
            if (t) (raw + TRUNCATED_MARKER) to true else raw to false
        }

        return if (!finished) {
            Result(output = output, exitCode = null, timedOut = true, truncated = wasTruncated)
        } else {
            val rc = try { process.exitValue() } catch (_: Exception) { null }
            Result(output = output, exitCode = rc, timedOut = false, truncated = wasTruncated)
        }
    }

    /**
     * Convenience: run bounded and return the formatted tool-facing string
     * (`Exit code: <code|Timeout|unknown>\n<output>`). This is the single
     * entry point sync tool paths should use instead of readText()+waitFor().
     */
    fun runBoundedToString(
        process: Process,
        maxChars: Int = DEFAULT_MAX_CHARS,
        timeoutMs: Long = DEFAULT_TIMEOUT_MS,
    ): String {
        val r = runBounded(process, maxChars, timeoutMs)
        return format(r.exitCode, r.output, r.timedOut)
    }
}
