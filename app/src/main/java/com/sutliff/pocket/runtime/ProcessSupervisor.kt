package com.sutliff.pocket.runtime

import android.content.Context
import android.util.Log
import com.sutliff.pocket.tools.BoundedLineReader
import com.sutliff.pocket.tools.isAtOrUnder
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/**
 * Keeps long-running proot processes (web servers, daemons) alive for the
 * lifetime of the app process.
 *
 * Why not `nohup ... &`: proot is a ptrace tracer. When the process proot
 * exec'd exits, proot exits, and backgrounded descendants are left untraced
 * and get killed. The reliable pattern is to hold the [Process] handle in the
 * app process (kept alive by AgentBridgeService) and stream its output to a
 * log file.
 *
 * Log growth is bounded: the pump rotates the active log to a single ".1"
 * backup when it exceeds [ProcessLogPolicy.MAX_LOG_BYTES] (so total on-disk
 * use is ~2x that cap per process), and [logTail] reads only the trailing
 * bytes via [ProcessLogPolicy.readTail] (never a whole-file read).
 * Finished processes' logs are pruned best-effort (see
 * [pruneFinishedLogFiles]) on start/stop/reaper-exit so restarts cannot
 * accumulate dead log files without limit.
 *
 * The number of simultaneously managed processes is capped at
 * [ProcessLogPolicy.MAX_MANAGED_PROCESSES]: [start] rejects a new
 * process once the cap is reached (checked after same-name
 * replacement, before launch), so a runaway serve-start loop cannot
 * spawn unbounded proot processes, pump/reaper threads, or logs
 * (running logs are always kept by the finished-log prune).
 */
object ProcessSupervisor {

    private const val TAG = "PocketProc"

    data class Managed(
        val id: String,
        val name: String,
        val command: String,
        val cwd: String,
        val pid: Long,
        val logPath: String,
        val startedAt: Long
    )

    private val running = ConcurrentHashMap<String, Process>()
    private val meta = ConcurrentHashMap<String, Managed>()
    private val counter = AtomicInteger(0)

    fun logsDir(context: Context): File =
        File(context.filesDir, "services").also { it.mkdirs() }

    fun start(context: Context, name: String, command: String, cwd: String): Managed {
        val pm = ProotManager(context)
        val safeName = ProcessLogPolicy.sanitizeName(name)
        // Replace any existing same-name managed process so a name restart does not
        // leak the old process (orphan + port conflict) while name-based control
        // resolves ambiguously.
        meta.values.filter { it.name == safeName }.map { it.id }.forEach { existingId ->
            Log.i(TAG, "replacing existing same-name process name=$safeName oldId=$existingId")
            stop(existingId)
        }
        // Cap simultaneously managed processes (after same-name replacement
        // freed its slot, before launch): a runaway distinct-name start loop
        // must not spawn unbounded proot processes/threads/logs. The serve
        // tool try/catch surfaces this require() as an "Error: ..." result.
        require(!ProcessLogPolicy.shouldRejectNewStart(meta.size)) {
            "too many managed processes: ${meta.size} running (max ${ProcessLogPolicy.MAX_MANAGED_PROCESSES}); stop one first"
        }
        val id = "%s_%d".format(safeName, System.currentTimeMillis())
        val dir = logsDir(context)
        val logFile = File(dir, "$id.log")
        val canonicalDir = dir.canonicalFile
        val canonicalLog = logFile.canonicalFile
        require(canonicalLog.isAtOrUnder(canonicalDir) && canonicalLog.path != canonicalDir.path) {
            "process log escapes logsDir: $name"
        }
        val process = pm.newProcessBuilder(command, cwd)
            .redirectErrorStream(true)
            .start()
        val pid = try {
            val f = process.javaClass.getDeclaredField("pid")
            f.isAccessible = true
            (f.get(process) as Number).toLong()
        } catch (e: Exception) { -1L }

        val m = Managed(id, safeName, command, cwd, pid, logFile.absolutePath, System.currentTimeMillis())
        // Register before starting the reaper: a fast-exiting process can be
        // reaped before registration completes and then be re-added below as a
        // dead ghost that consumes the managed-process cap and stays listed.
        running[id] = process
        meta[id] = m

        // Pump stdout/stderr into the log file on a daemon thread.
        // Bounded: when the active log reaches ProcessLogPolicy.MAX_LOG_BYTES
        // it is rotated to a single .1 backup and a fresh file is started, so a
        // chatty service cannot fill app storage. Lines are read via
        // BoundedLineReader (bounded per-line, no whole-line unbounded read) so a
        // newline-free flood cannot OOM the app: an oversized line is
        // truncated to MAX_LOG_LINE_BYTES with a marker and the rest of the
        // line is consumed to its newline (pump stays in sync).
        Thread({
            try {
                process.inputStream.use { raw ->
                    val reader = BoundedLineReader(raw, ProcessLogPolicy.MAX_LOG_LINE_BYTES)
                    var writer = logFile.bufferedWriter()
                    var bytesWritten = logFile.length()
                    try {
                        while (true) {
                            val read = reader.nextLine() ?: break
                            val line = if (read.truncated) {
                                read.text + ProcessLogPolicy.LINE_TRUNCATED_MARKER
                            } else {
                                read.text
                            }
                            val lineBytes = line.toByteArray(Charsets.UTF_8).size + 1
                            if (ProcessLogPolicy.shouldRotate(bytesWritten + lineBytes.toLong()) && bytesWritten > 0) {
                                try { writer.flush(); writer.close() } catch (_: Exception) {}
                                val backup = ProcessLogPolicy.rotatedName(logFile)
                                try { if (backup.exists()) backup.delete() } catch (_: Exception) {}
                                try { logFile.renameTo(backup) } catch (_: Exception) {}
                                writer = logFile.bufferedWriter()
                                bytesWritten = 0L
                            }
                            writer.write(line)
                            writer.newLine()
                            writer.flush()
                            bytesWritten += lineBytes.toLong()
                        }
                    } finally {
                        try { writer.flush(); writer.close() } catch (_: Exception) {}
                    }
                }
            } catch (e: Exception) {
                Log.w(TAG, "log pump ended for $id: ${e.message}")
            }
        }, "pocket-proc-$id").apply { isDaemon = true }.start()

        // Reap when it exits.
        Thread({
            try {
                val rc = process.waitFor()
                Log.i(TAG, "process $id exited rc=$rc")
                // Remove only if we still own this exact process/meta. A
                // fast-exiting process may race start() registration, and a
                // future same-id replacement must not be clobbered.
                val removed = running.remove(id, process)
                val metaRemoved = meta.remove(id, m)
                if (removed || metaRemoved) {
                    pruneFinishedLogFiles(dir)
                }
            } catch (_: Exception) {}
        }, "pocket-reaper-$id").apply { isDaemon = true }.start()

        counter.incrementAndGet()
        pruneFinishedLogFiles(dir)
        Log.i(TAG, "started $id pid=$pid cmd=$command")
        return m
    }

    fun list(): List<Managed> = meta.values.sortedByDescending { it.startedAt }

    fun isAlive(id: String): Boolean = running[id]?.isAlive == true

    fun stop(idOrPid: String): String {
        val id = resolveId(idOrPid) ?: return "not found: $idOrPid"
        val finishedDir = meta[id]?.logPath?.let { File(it).parentFile }
        val p = running.remove(id)
        if (p != null) {
            p.destroy()
            try { p.waitFor(3, java.util.concurrent.TimeUnit.SECONDS) } catch (_: Exception) {}
            if (p.isAlive) p.destroyForcibly()
        }
        meta.remove(id)
        if (finishedDir != null) pruneFinishedLogFiles(finishedDir)
        return if (p != null) "stopped $id" else "not running: $id"
    }

    /**
     * Best-effort prune of finished-process logs in [dir] (running
     * processes' logs plus the newest finished groups are kept, see
     * [ProcessLogPolicy.pruneFinishedLogs]). Never crashes the
     * supervisor: any failure is logged and ignored.
     */
    private fun pruneFinishedLogFiles(dir: File) {
        try {
            val deleted = ProcessLogPolicy.pruneFinishedLogs(dir, running.keys + meta.keys)
            if (deleted > 0) Log.i(TAG, "pruned $deleted finished process log file(s) from ${dir.name}")
        } catch (e: Exception) {
            Log.w(TAG, "finished process log prune failed (ignored): ${e.message}")
        }
    }

    fun logTail(idOrName: String, maxChars: Int = ProcessLogPolicy.DEFAULT_TAIL_CHARS): String {
        val m = resolveManaged(idOrName) ?: return "not found: $idOrName"
        val f = File(m.logPath)
        if (!f.exists()) return "no log yet: ${m.logPath}"
        return ProcessLogPolicy.readTail(f, maxChars)
    }

    fun status(idOrName: String): String {
        val m = resolveManaged(idOrName) ?: return "not found: $idOrName"
        val alive = isAlive(m.id)
        return "id=${m.id} pid=${m.pid} alive=$alive uptime_ms=${System.currentTimeMillis() - m.startedAt} log=${m.logPath}"
    }

    /** Resolve a query (id/name/pid/prefix) to a managed id, or null. */
    private fun resolveId(query: String): String? = resolveManaged(query)?.id

    /** Resolve a query (id/name/pid/prefix) to a managed record, or null. */
    private fun resolveManaged(query: String): Managed? {
        val handle = ProcessLogPolicy.resolveProcess(meta.values.map { it.toHandle() }, query)
            ?: return null
        return meta[handle.id]
    }

    private fun Managed.toHandle(): ProcessLogPolicy.ProcessHandle =
        ProcessLogPolicy.ProcessHandle(id = id, name = name, pid = pid, startedAt = startedAt)

    fun stopAll() {
        running.keys.toList().forEach { stop(it) }
    }
}
