package com.sutliff.pocket.bridge

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.sutliff.pocket.tools.AndroidToolRegistry
import com.sutliff.pocket.tools.ToolContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import java.io.File

/**
 * Debug-only ADB hook that invokes a registered Pocket tool by name,
 * exercising the same tool layer the agent uses (pkg/disk/serve/exec/...).
 *
 *   adb shell am broadcast -n com.sutliff.pocket/.bridge.DebugToolReceiver \
 *     -a com.sutliff.pocket.DEBUG_TOOL --es tool pkg \
 *     --es args '{"action":"install","packages":"py3-flask"}'
 *
 * Result -> logcat tag PocketDebugTool + /sdcard/Download/pocket_debug_tool.txt
 *
 * Manifest-gated by android.permission.DUMP (same as DebugExecReceiver):
 * the shell user broadcasting via `adb shell am broadcast` holds DUMP,
 * ordinary apps do not, so they cannot deliver this intent.
 */
class DebugToolReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != "com.sutliff.pocket.DEBUG_TOOL") return
        val toolName = intent.getStringExtra("tool") ?: return
        val argsJson = intent.getStringExtra("args") ?: "{}"
        val pending = goAsync()
        Thread {
            var result = ""
            try {
                try {
                    val args = mutableMapOf<String, String>()
                    val obj: JsonObject = Json.parseToJsonElement(argsJson).jsonObject
                    for ((k, v) in obj) {
                        args[k] = if (v is JsonPrimitive) v.content else v.toString()
                    }
                    val registry = AndroidToolRegistry(
                        ToolContext(context.applicationContext, context.filesDir.absolutePath)
                    )
                    val tool = registry.get(toolName)
                        ?: throw IllegalArgumentException("unknown tool: $toolName")
                    result = tool.execute(args)
                } catch (e: Exception) {
                    result = "error: ${e.message}"
                    Log.e("PocketDebugTool", "failed", e)
                }
                Log.i("PocketDebugTool", "[$toolName] ${result.take(8000)}")
                runCatching { File(context.cacheDir, "debug_tool_result.txt").writeText(result) }
                runCatching { File("/sdcard/Download/pocket_debug_tool.txt").writeText(result) }
                // Expose the notification-trigger activity log for ADB-side verification.
                runCatching {
                    val entries = com.sutliff.pocket.triggers.TriggerLog.read(context)
                    val lines = entries.joinToString("\n") { e ->
                        "${e.ts} ${e.event} [${e.pkg}] ${e.preview.take(100)} ${e.detail.take(120)}"
                    }
                    File("/sdcard/Download/pocket_trigger_log.txt").writeText(lines)
                }
            } finally {
                pending.finish()
            }
        }.start()
    }
}
