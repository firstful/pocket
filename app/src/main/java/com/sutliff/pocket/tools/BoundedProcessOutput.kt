package com.sutliff.pocket.tools

import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Bounded, timeout-enforced collection of a subprocess's merged stdout/stderr,
 * and bounded reads of HTTP/other input streams.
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
 * The same bounded-read idea applies to web_fetch/web_search response
 * bodies: `response.body()?.string()` reads the entire body into memory
 * before any truncation. [readBounded] caps the bytes read from an
 * [InputStream] so a large/hostile page cannot OOM the agent.
 *
 * The cap/format decisions are pure ([cap], [format], [readBounded]) so
 * they can be unit-tested on a plain JVM without Android or a real
 * subprocess/network.
 */
object BoundedProcessOutput {

    const val DEFAULT_MAX_CHARS: Int = 12_000
    const val DEFAULT_TIMEOUT_MS: Long = 30_000L
    const val TRUNCATED_MARKER: String = "\n...[output truncated]"

    /** Default cap for HTTP response bodies (web_search/web_fetch). */
    const val DEFAULT_MAX_BODY_BYTES: Int = 512_000

    /** Cap for HTTP error bodies surfaced in exception messages: the first
     * slice is all a caller ever displays, so a hostile/broken endpoint
     * cannot OOM the app via an unbounded error page. */
    const val DEFAULT_MAX_ERROR_BODY_BYTES: Int = 8_000

    /** Per-line cap for SSE streams read via [BoundedLineReader]: legitimate
     * data lines (a single output delta) are small; anything past this is
     * skipped and logged rather than parsed/emitted. */
    const val MAX_SSE_LINE_BYTES: Int = 1_000_000

    /** Overall OkHttp call timeouts (seconds): the connect/read/write
     * timeouts are idle-only, so a trickling endpoint that keeps sending
     * a byte every so often resets them forever and one agent turn could
     * hang indefinitely. The overall timeout bounds the whole call; on
     * expiry OkHttp raises an IOException through the existing
     * stream-collect guards to an Error event (no partial tool
     * execution). Values are generous so legit long streams/downloads
     * are unaffected: streaming LLM calls 600s (readTimeout is 120-300s
     * idle), artifact downloads 900s, single web fetches 60s
     * (connect 10s/read 20s), telemetry posts 30s. */
    const val STREAM_CALL_TIMEOUT_SECONDS: Long = 600L
    const val DOWNLOAD_CALL_TIMEOUT_SECONDS: Long = 900L
    const val WEB_CALL_TIMEOUT_SECONDS: Long = 60L
    const val TELEMETRY_CALL_TIMEOUT_SECONDS: Long = 30L

    /** Cap for the proot static binary download/bundled copy: the real
     * artifact is single-digit MiB, so 32 MiB is well above it while still
     * bounding a hostile/endless download stream. Used by
     * `runtime/ProotManager.kt` via [copyBounded]. */
    const val MAX_PROOT_DOWNLOAD_BYTES: Long = 32L * 1024L * 1024L

    /** Minimum plausible size for a preseeded proot binary file: the real
     * artifact is MiB-scale, so a file at/below this is an empty/stub
     * placeholder, not a usable seed. See [isPlausibleProotSeedLength]. */
    const val MIN_PROOT_SEED_BYTES: Long = 100_000L

    /**
     * Pure preseeded-proot seed length decision: a seed file is only
     * plausible when it is larger than [MIN_PROOT_SEED_BYTES] and no
     * larger than [maxBytes] (default [MAX_PROOT_DOWNLOAD_BYTES], the
     * same cap as downloads). Skipping over-cap seeds means a junk
     * multi-GB file pushed to e.g. /sdcard/Download/pocket-proot for
     * validation cannot fill app storage during the seed copy; the
     * caller then falls through to the download URLs. copyBounded
     * still enforces maxBytes during the actual copy (TOCTOU if the
     * file grows after this length check). A negative [maxBytes] is
     * treated as 0, so nothing is plausible. Pure JVM, unit-testable.
     */
    fun isPlausibleProotSeedLength(length: Long, maxBytes: Long = MAX_PROOT_DOWNLOAD_BYTES): Boolean =
        length > MIN_PROOT_SEED_BYTES && length <= maxBytes.coerceAtLeast(0L)

    /** Cap for the Alpine tar.gz download/bundled copy: the raw minirootfs
     * download is a few MiB and the CI-bundled provisioned rootfs tar.gz is
     * tens of MiB, so 256 MiB is well above both while still bounding a
     * hostile/endless download stream. Used by `runtime/ProotManager.kt`
     * via [copyBounded]. */
    const val MAX_ALPINE_TAR_BYTES: Long = 256L * 1024L * 1024L

    data class Result(
        val output: String,
        val exitCode: Int?,
        val timedOut: Boolean,
        val truncated: Boolean,
    )

    /** Result of a bounded stream read (e.g. an HTTP response body). */
    data class BoundedRead(val text: String, val truncated: Boolean)

    /**
     * Read at most [maxBytes] bytes from [inputStream] and decode as UTF-8.
     *
     * Reads in chunks and stops storing once the cap is reached; it probes
     * one extra byte to report [BoundedRead.truncated] accurately, then
     * returns without draining the rest of the stream (the caller owns the
     * stream/response lifecycle). A negative [maxBytes] is treated as 0.
     *
     * This is the OOM-safe replacement for `response.body()?.string()`:
     * memory use is bounded to roughly [maxBytes] regardless of body size.
     */
    fun readBounded(inputStream: InputStream, maxBytes: Int = DEFAULT_MAX_BODY_BYTES): BoundedRead {
        val limit = maxBytes.coerceAtLeast(0)
        val out = ByteArrayOutputStream(minOf(limit.coerceAtLeast(1), 8192))
        val buf = ByteArray(8192)
        var remaining = limit
        while (remaining > 0) {
            val toRead = minOf(buf.size, remaining)
            val n = inputStream.read(buf, 0, toRead)
            if (n <= 0) {
                return BoundedRead(out.toByteArray().toString(Charsets.UTF_8), truncated = false)
            }
            out.write(buf, 0, n)
            remaining -= n
        }
        // Cap reached (or limit was 0). Probe one byte to know if there was more.
        val extra = inputStream.read()
        val truncated = extra != -1
        return BoundedRead(out.toByteArray().toString(Charsets.UTF_8), truncated = truncated)
    }

    /**
     * Copy [inputStream] to [outputStream] in chunks, refusing to write
     * more than [maxBytes] bytes in total. Returns the byte count copied.
     * Throws [IllegalStateException] as soon as the source produces more
     * than [maxBytes] (the over-cap chunk is not written), so the caller
     * can treat the destination as a partial file and delete it. A
     * negative [maxBytes] is treated as 0. This is the bounded
     * replacement for an unbounded stream-to-file copy: a hostile or
     * endless download (OkHttp readTimeout is idle-only, so a trickling
     * peer never times out) cannot fill app storage without limit.
     * Pure JVM (java.io only), unit-testable over ByteArray streams.
     */
    fun copyBounded(inputStream: InputStream, outputStream: OutputStream, maxBytes: Long): Long {
        val limit = maxBytes.coerceAtLeast(0L)
        val buf = ByteArray(8192)
        var total = 0L
        while (true) {
            val n = inputStream.read(buf)
            if (n < 0) break
            if (n == 0) continue
            if (total + n > limit) {
                throw IllegalStateException("bounded copy exceeds $limit bytes")
            }
            outputStream.write(buf, 0, n)
            total += n
        }
        return total
    }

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

/**
 * Stateful bounded line reader over an [InputStream] (e.g. an OkHttp SSE
 * response-body stream): yields one line at a time without ever holding
 * more than [maxBytes] bytes of that line in memory. A whole-line read
 * (OkHttp's `readUtf8Line()`) buffers an entire line before returning,
 * so a peer that never sends a newline can grow memory without bound;
 * this reader scans incoming chunks for the newline byte, stores at
 * most [maxBytes] of the line, and consumes the rest of an oversized
 * line up to its newline, reporting [BoundedProcessOutput.BoundedRead]
 * with `truncated = true` so callers can skip and log it instead of
 * parsing or emitting a partial line. Bytes past a newline within the
 * same read chunk are retained for the next call. A trailing CR is
 * stripped (CRLF endings), matching OkHttp line semantics. Returns
 * null at EOF when no further data remains. Pure JVM (java.io only),
 * so it is unit-testable over a ByteArrayInputStream.
 */
class BoundedLineReader(
    private val inputStream: InputStream,
    private val maxBytes: Int = BoundedProcessOutput.MAX_SSE_LINE_BYTES,
) {
    private val buf = ByteArray(8192)
    private var pos = 0
    private var limit = 0
    private var eof = false

    fun nextLine(): BoundedProcessOutput.BoundedRead? {
        val limitBytes = maxBytes.coerceAtLeast(0)
        val out = ByteArrayOutputStream(minOf(limitBytes.coerceAtLeast(1), 8192))
        var truncated = false
        var sawData = false
        while (true) {
            if (pos >= limit) {
                if (eof) break
                val n = inputStream.read(buf)
                if (n < 0) {
                    eof = true
                    break
                }
                if (n == 0) continue
                pos = 0
                limit = n
            }
            var i = pos
            while (i < limit && buf[i] != NEWLINE_BYTE) i++
            if (i > pos) {
                sawData = true
                val remaining = limitBytes - out.size()
                if (remaining > 0) {
                    val take = minOf(i - pos, remaining)
                    out.write(buf, pos, take)
                    if (take < i - pos) truncated = true
                } else {
                    truncated = true
                }
                pos = i
            }
            if (i < limit) {
                pos = i + 1
                return finish(out, truncated)
            }
        }
        if (!sawData) return null
        return finish(out, truncated)
    }

    private fun finish(
        out: ByteArrayOutputStream,
        truncated: Boolean,
    ): BoundedProcessOutput.BoundedRead {
        var bytes = out.toByteArray()
        if (!truncated && bytes.isNotEmpty() && bytes[bytes.size - 1] == CR_BYTE) {
            bytes = bytes.copyOf(bytes.size - 1)
        }
        return BoundedProcessOutput.BoundedRead(bytes.toString(Charsets.UTF_8), truncated)
    }

    private companion object {
        val NEWLINE_BYTE: Byte = '\n'.code.toByte()
        val CR_BYTE: Byte = '\r'.code.toByte()
    }
}
