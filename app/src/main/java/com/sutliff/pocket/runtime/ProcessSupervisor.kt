package com.sutliff.pocket.runtime

import android.content.Context
import android.util.Log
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
        val id = "%s_%d".format(name, System.currentTimeMillis())
        val dir = logsDir(context)
        val logFile = File(dir, "$id.log")
        val process = ProcessBuilder(pm.buildCommand(command, cwd))
            .redirectErrorStream(true)
            .start()
        val pid = try {
            val f = process.javaClass.getDeclaredField("pid")
            f.isAccessible = true
            (f.get(process) as Number).toLong()
        } catch (e: Exception) { -1L }

        // Pump stdout/stderr into the log file on a daemon thread.
        Thread({
            try {
                process.inputStream.bufferedReader().use { r ->
                    logFile.bufferedWriter().use { w ->
                        r.forEachLine { line ->
                            w.write(line); w.newLine(); w.flush()
                        }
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
                running.remove(id)
                meta.remove(id)
            } catch (_: Exception) {}
        }, "pocket-reaper-$id").apply { isDaemon = true }.start()

        val m = Managed(id, name, command, cwd, pid, logFile.absolutePath, System.currentTimeMillis())
        running[id] = process
        meta[id] = m
        counter.incrementAndGet()
        Log.i(TAG, "started $id pid=$pid cmd=$command")
        return m
    }

    fun list(): List<Managed> = meta.values.sortedByDescending { it.startedAt }

    fun isAlive(id: String): Boolean = running[id]?.isAlive == true

    fun stop(idOrPid: String): String {
        val id = running.keys.firstOrNull { it == idOrPid }
            ?: running.keys.firstOrNull { it.startsWith(idOrPid) }
            ?: meta.values.firstOrNull { it.pid.toString() == idOrPid }?.id
            ?: return "not found: $idOrPid"
        val p = running.remove(id) ?: return "not running: $id"
        p.destroy()
        try { p.waitFor(3, java.util.concurrent.TimeUnit.SECONDS) } catch (_: Exception) {}
        if (p.isAlive) p.destroyForcibly()
        meta.remove(id)
        return "stopped $id"
    }

    fun logTail(idOrName: String, maxChars: Int = 8000): String {
        val m = meta.values.firstOrNull { it.id == idOrName || it.name == idOrName || it.pid.toString() == idOrName }
            ?: return "not found: $idOrName"
        val f = File(m.logPath)
        if (!f.exists()) return "no log yet: ${m.logPath}"
        val text = f.readText()
        return if (text.length > maxChars) text.takeLast(maxChars) else text
    }

    fun stopAll() {
        running.keys.toList().forEach { stop(it) }
    }
}
