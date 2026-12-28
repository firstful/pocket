package com.sutliff.pocket.bridge

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.sutliff.pocket.runtime.ProotManager
import com.sutliff.pocket.tools.BoundedProcessOutput
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.io.File

/**
 * Debug-only ADB hook for on-device validation.
 *
 *   adb shell am broadcast -n com.sutliff.pocket/.bridge.DebugExecReceiver \
 *     -a com.sutliff.pocket.DEBUG_EXEC --es cmd "echo hi" --es cwd /workspace
 *   add --ez host true to run on the Android host shell instead of proot.
 *   add --ez provision true to force proot bootstrap.
 *
 * Result is written to /sdcard/Download/pocket_debug_exec.txt and logcat tag PocketDebugExec.
 */
class DebugExecReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != "com.sutliff.pocket.DEBUG_EXEC") return
        val cmd = intent.getStringExtra("cmd") ?: return
        val cwd = intent.getStringExtra("cwd") ?: "/workspace"
        val host = intent.getBooleanExtra("host", false)
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            var result = ""
            try {
                try {
                    if (host) {
                        val pb = ProcessBuilder("/system/bin/sh", "-c", cmd)
                        pb.directory(context.filesDir)
                        pb.redirectErrorStream(true)
                        val proc = pb.start()
                        result = "HOST " + BoundedProcessOutput.runBoundedToString(proc)
                    } else {
                        val pm = ProotManager(context.applicationContext)
                        pm.ensureReady()
                        result = if (pm.isReady()) {
                            val pb = pm.newProcessBuilder(cmd, cwd)
                            val proc = pb.redirectErrorStream(true).start()
                            BoundedProcessOutput.runBoundedToString(proc)
                        } else {
                            "proot not ready"
                        }
                    }
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    result = "error: ${e.message}"
                    Log.e("PocketDebugExec", "error", e)
                }
                Log.i("PocketDebugExec", result.take(6000))
                try { File("/sdcard/Download/pocket_debug_exec.txt").writeText(result) } catch (_: Exception) {}
                try { File(context.cacheDir, "pocket_debug_exec.txt").writeText(result) } catch (_: Exception) {}
            } finally {
                pending.finish()
            }
        }
    }
}
