package com.sutliff.pocket.bridge

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.sutliff.pocket.runtime.ProotManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.io.File

/**
 * Debug-only ADB hook for validation.
 * Usage:
 *   adb shell am broadcast -n com.sutliff.pocket/.bridge.DebugExecReceiver \
 *     -a com.sutliff.pocket.DEBUG_EXEC --es cmd "echo hi" --es cwd /workspace
 * Output is written to /sdcard/Download/pocket_debug_exec.txt and logcat tag PocketDebugExec.
 */
class DebugExecReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != "com.sutliff.pocket.DEBUG_EXEC") return
        val cmd = intent.getStringExtra("cmd") ?: return
        val cwd = intent.getStringExtra("cwd") ?: "/workspace"
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val pm = ProotManager(context.applicationContext)
                if (!pm.isReady()) pm.ensureReady()
                val result = if (pm.isReady()) {
                    val pb = ProcessBuilder(pm.buildCommand(cmd, cwd))
                    val proc = pb.redirectErrorStream(true).start()
                    val out = proc.inputStream.bufferedReader().readText()
                    val rc = proc.waitFor()
                    "rc=$rc\n$out"
                } else {
                    "proot not ready"
                }
                Log.i("PocketDebugExec", result.take(4000))
                try {
                    val f = File("/sdcard/Download/pocket_debug_exec.txt")
                    f.writeText(result)
                } catch (e: Exception) {
                    Log.w("PocketDebugExec", "could not write sdcard: ${e.message}")
                }
                // Also write to app-accessible cache (for logcat reference)
                try {
                    File(context.cacheDir, "pocket_debug_exec.txt").writeText(result)
                } catch (_: Exception) {}
            } catch (e: Exception) {
                Log.e("PocketDebugExec", "error: ${e.message}", e)
            } finally {
                pending.finish()
            }
        }
    }
}
