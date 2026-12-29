package com.sutliff.pocket.tools

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.location.LocationManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.wifi.WifiManager
import android.os.BatteryManager
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.provider.ContactsContract
import android.provider.Settings
import android.provider.Telephony
import android.telephony.SmsManager
import android.telephony.TelephonyManager
import androidx.core.content.ContextCompat
import com.sutliff.pocket.permissions.SmsPermissions
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import kotlinx.serialization.json.putJsonArray

// ── Android Service Tools ────────────────────────────────────────────────────
// Each tool wraps an Android API and exposes it to the agent runtime.
// Tools that need a Context receive it via the ToolContext.

data class ToolContext(
    val context: Context,
    val appDir: String
)

class LocationTool : Tool {
    override val name = "location"
    override val description = "Get current device location (GPS or network). Returns latitude, longitude, accuracy. Requires Location opt-in in Settings > Permissions."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("provider") {
                put("type", "string")
                put("description", "gps or network (default: gps)")
            }
        }
    }

    override fun execute(args: Map<String, String>): String {
        return "Location tool requires ToolContext — use LocationToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        // Opt-in gate: Location is DISABLED BY DEFAULT (todo #424).
        // The tool is registered unconditionally (visible to the model) but
        // refuses to run until the user flips the Settings > Permissions toggle,
        // mirroring the SMS permission gate. Also fail closed if the OS
        // permission itself is not granted.
        val optIn = try {
            kotlinx.coroutines.runBlocking {
                com.sutliff.pocket.datastore.getPermissionOptIns(ctx.context)
            }
        } catch (e: Exception) {
            null
        }
        if (optIn?.locationEnabled != true) {
            return "Location is disabled. Ask the user to enable it in Settings > Permissions (Location opt-in)."
        }
        return try {
            val lm = ctx.context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
            val provider = args["provider"] ?: "gps"
            val loc = lm.getLastKnownLocation(provider)
                ?: lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)
                ?: return "No location available"
            buildString {
                appendLine("Latitude: ${loc.latitude}")
                appendLine("Longitude: ${loc.longitude}")
                appendLine("Accuracy: ${loc.accuracy}m")
                appendLine("Provider: ${loc.provider}")
                appendLine("Time: ${loc.time}")
            }
        } catch (e: SecurityException) {
            "Permission denied: ${e.message}"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class BatteryTool : Tool {
    override val name = "battery"
    override val description = "Get battery status: level, charging state, temperature, voltage."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {}
    }

    override fun execute(args: Map<String, String>): String {
        return "Battery tool requires ToolContext — use BatteryToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val bm = ctx.context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
            val level = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
            val status = bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_STATUS)
            val plugged = status == BatteryManager.BATTERY_STATUS_CHARGING
            val statusStr = when (status) {
                BatteryManager.BATTERY_STATUS_CHARGING -> "charging"
                BatteryManager.BATTERY_STATUS_DISCHARGING -> "discharging"
                BatteryManager.BATTERY_STATUS_FULL -> "full"
                else -> "unknown"
            }
            val pluggedStr = if (plugged) "AC" else "unplugged"
            buildString {
                appendLine("Level: $level%")
                appendLine("Status: $statusStr")
                appendLine("Plugged: $pluggedStr")
            }
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class WifiTool : Tool {
    override val name = "wifi"
    override val description = "Get Wi-Fi connection info or scan for nearby networks."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("action") {
                put("type", "string")
                put("description", "info or scan (default: info)")
            }
        }
    }

    override fun execute(args: Map<String, String>): String {
        return "WiFi tool requires ToolContext — use WifiToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val action = args["action"] ?: "info"
            val wm = ctx.context.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            when (action) {
                "info" -> {
                    val info = wm.connectionInfo
                    buildString {
                        appendLine("SSID: ${info.ssid}")
                        appendLine("BSSID: ${info.bssid}")
                        appendLine("RSSI: ${info.rssi} dBm")
                        appendLine("Link speed: ${info.linkSpeed} Mbps")
                        appendLine("Frequency: ${info.frequency} MHz")
                    }
                }
                "scan" -> {
                    val results = wm.scanResults
                    if (results.isEmpty()) return "No networks found"
                    ToolTextPolicy.cap(results.joinToString("\n") { r ->
                        "${r.SSID} (${r.level} dBm, ${r.frequency} MHz)"
                    })
                }
                else -> "Unknown action: $action"
            }
        } catch (e: SecurityException) {
            "Permission denied: ${e.message}"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class ClipboardTool : Tool {
    override val name = "clipboard"
    override val description = "Get or set clipboard content."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("action") {
                put("type", "string")
                put("description", "get or set (default: get)")
            }
            putJsonObject("text") {
                put("type", "string")
                put("description", "Text to set (required for set)")
            }
        }
    }

    override fun execute(args: Map<String, String>): String {
        return "Clipboard tool requires ToolContext — use ClipboardToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val cm = ctx.context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            when (args["action"] ?: "get") {
                "get" -> {
                    val clip = cm.primaryClip
                    if (clip == null || clip.itemCount == 0) return "Clipboard empty"
                    val raw = clip.getItemAt(0).text?.toString() ?: return "Clipboard empty"
                    ToolTextPolicy.cap(raw)
                }
                "set" -> {
                    val text = args["text"] ?: return "No text provided"
                    cm.setPrimaryClip(ClipData.newPlainText("agent", text))
                    "Clipboard set: ${ToolTextPolicy.cap(text)}"
                }
                else -> "Unknown action"
            }
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class VibrateTool : Tool {
    override val name = "vibrate"
    override val description = "Vibrate the device for a specified duration."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("duration") {
                put("type", "integer")
                put("description", "Duration in milliseconds (default: 500)")
            }
        }
    }

    override fun execute(args: Map<String, String>): String {
        return "Vibrate tool requires ToolContext — use VibrateToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val duration = args["duration"]?.toLong() ?: 500L
            val vibrator = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val vm = ctx.context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager
                vm.defaultVibrator
            } else {
                @Suppress("DEPRECATION")
                ctx.context.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                vibrator.vibrate(VibrationEffect.createOneShot(duration, VibrationEffect.DEFAULT_AMPLITUDE))
            } else {
                @Suppress("DEPRECATION")
                vibrator.vibrate(duration)
            }
            "Vibrated for ${duration}ms"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class NotificationTool : Tool {
    override val name = "notify"
    override val description = "Show a notification on the device."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("title") {
                put("type", "string")
                put("description", "Notification title")
            }
            putJsonObject("body") {
                put("type", "string")
                put("description", "Notification body text")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("title")); add(JsonPrimitive("body")) }
    }

    override fun execute(args: Map<String, String>): String {
        return "Notification tool requires ToolContext — use NotificationToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val title = args["title"] ?: return "No title"
            val body = args["body"] ?: return "No body"
            val channelId = "agent_notifications"
            val nm = ctx.context.getSystemService(Context.NOTIFICATION_SERVICE) as android.app.NotificationManager
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val channel = android.app.NotificationChannel(channelId, "Agent", android.app.NotificationManager.IMPORTANCE_DEFAULT)
                nm.createNotificationChannel(channel)
            }
            val notification = android.app.Notification.Builder(ctx.context, channelId)
                .setContentTitle(title)
                .setContentText(body)
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setAutoCancel(true)
                .build()
            nm.notify(System.currentTimeMillis().toInt(), notification)
            "Notification shown: $title"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class SmsReplyTool : Tool {
    override val name = "sms_reply"
    override val description = "Send an SMS reply to a phone number."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("to") {
                put("type", "string")
                put("description", "Phone number to send to")
            }
            putJsonObject("message") {
                put("type", "string")
                put("description", "SMS body text")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("to")); add(JsonPrimitive("message")) }
    }

    override fun execute(args: Map<String, String>): String {
        return "SMS tool requires ToolContext — use SmsReplyToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        // Opt-in gate: review Safety for full policy
        if (!SmsPermissions.isGranted(ctx.context)) {
            return SmsPermissions.DISABLED_MESSAGE
        }
        return try {
            val to = args["to"] ?: return "No phone number"
            val message = args["message"] ?: return "No message"
            val sms = SmsManager.getDefault()
            sms.sendTextMessage(to, null, message, null, null)
            "SMS sent to $to"
        } catch (e: SecurityException) {
            SmsPermissions.DISABLED_MESSAGE
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class SmsReadTool : Tool {
    override val name = "sms_read"
    override val description = "Read SMS messages from the device (requires SMS enabled in Settings > SMS permissions)."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("address") {
                put("type", "string")
                put("description", "Optional phone number to filter by (e.g. 6143540146)")
            }
            putJsonObject("limit") {
                put("type", "integer")
                put("description", "Max messages to return (default 20)")
            }
        }
    }

    override fun execute(args: Map<String, String>): String {
        return "SMS tool requires ToolContext — use SmsReadToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        if (!SmsPermissions.isGranted(ctx.context)) {
            return SmsPermissions.DISABLED_MESSAGE
        }
        return try {
            val address = args["address"]?.takeIf { it.isNotBlank() }
            val limit = args["limit"]?.toIntOrNull()?.coerceIn(1, 100) ?: 20
            val projection = arrayOf(
                Telephony.Sms._ID,
                Telephony.Sms.ADDRESS,
                Telephony.Sms.BODY,
                Telephony.Sms.DATE,
                Telephony.Sms.TYPE
            )
            val selection = address?.let { "${Telephony.Sms.ADDRESS} LIKE ?" }
            val selectionArgs = address?.let { arrayOf("%$address%") }
            val cursor = try {
                ctx.context.contentResolver.query(
                    Telephony.Sms.CONTENT_URI,
                    projection,
                    selection,
                    selectionArgs,
                    "${Telephony.Sms.DATE} DESC"
                )
            } catch (e: SecurityException) {
                return SmsPermissions.DISABLED_MESSAGE
            }
            val results = mutableListOf<String>()
            cursor?.use {
                while (it.moveToNext() && results.size < limit) {
                    val id = it.getLong(0)
                    val addr = it.getString(1) ?: ""
                    val body = it.getString(2) ?: ""
                    val date = it.getLong(3)
                    val type = it.getInt(4)
                    val typeStr = if (type == Telephony.Sms.MESSAGE_TYPE_INBOX) "inbox" else "sent"
                    results.add("[$id] $addr ($typeStr, $date): $body")
                }
            }
            if (results.isEmpty()) {
                return "No SMS messages found" + (address?.let { " for $it" } ?: "")
            }
            ToolTextPolicy.cap(results.joinToString("\n"))
        } catch (e: SecurityException) {
            SmsPermissions.DISABLED_MESSAGE
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class SmsInboxTool : Tool {
    override val name = "sms_inbox"
    override val description = "List recent SMS inbox messages."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("limit") {
                put("type", "integer")
                put("description", "Max messages to return (default 20)")
            }
        }
    }

    override fun execute(args: Map<String, String>): String {
        return "SMS tool requires ToolContext — use SmsInboxToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        // Delegate to SmsReadTool for consistent permission gating and query logic.
        return SmsReadTool().execute(mapOf("limit" to (args["limit"] ?: "20")), ctx)
    }
}

class ContactsTool : Tool {
    override val name = "contacts"
    override val description = "Search contacts by name (bounded: limit arg, default 50, max 100)."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("query") {
                put("type", "string")
                put("description", "Name to search for")
            }
            putJsonObject("limit") {
                put("type", "integer")
                put("description", "Max contacts to return (default 50, max 100)")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("query")) }
    }

    override fun execute(args: Map<String, String>): String {
        return "Contacts tool requires ToolContext — use ContactsToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val query = args["query"] ?: return "No query"
            // Bounded cursor iteration (ContactsPolicy): a broad %query%
            // search must not materialise every matching contact row.
            val limit = ContactsPolicy.resolveLimit(args["limit"]?.toIntOrNull())
            val results = mutableListOf<String>()
            var truncated = false
            val cursor = ctx.context.contentResolver.query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                arrayOf(
                    ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
                    ContactsContract.CommonDataKinds.Phone.NUMBER
                ),
                "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ?",
                arrayOf("%$query%"),
                null
            )
            cursor?.use {
                while (it.moveToNext()) {
                    if (results.size >= limit) {
                        truncated = true
                        break
                    }
                    val name = it.getString(0) ?: continue
                    val number = it.getString(1) ?: continue
                    results.add("$name: $number")
                }
            }
            if (results.isEmpty()) return "No contacts found for '$query'"
            ContactsPolicy.format(results, truncated)
        } catch (e: SecurityException) {
            "Permission denied: ${e.message}"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class DeviceInfoTool : Tool {
    override val name = "device_info"
    override val description = "Get device information: model, brand, Android version, API level."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {}
    }

    override fun execute(args: Map<String, String>): String {
        return "DeviceInfo tool requires ToolContext — use DeviceInfoToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return buildString {
            appendLine("Model: ${Build.MODEL}")
            appendLine("Brand: ${Build.BRAND}")
            appendLine("Device: ${Build.DEVICE}")
            appendLine("Android: ${Build.VERSION.RELEASE}")
            appendLine("API: ${Build.VERSION.SDK_INT}")
            appendLine("Manufacturer: ${Build.MANUFACTURER}")
        }
    }
}

class NetworkTool : Tool {
    override val name = "network"
    override val description = "Get network connectivity status and type."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {}
    }

    override fun execute(args: Map<String, String>): String {
        return "Network tool requires ToolContext — use NetworkToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val cm = ctx.context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
            val network = cm.activeNetwork ?: return "No active network"
            val caps = cm.getNetworkCapabilities(network) ?: return "No capabilities"
            buildString {
                appendLine("Connected: true")
                appendLine("WiFi: ${caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)}")
                appendLine("Cellular: ${caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)}")
                appendLine("Ethernet: ${caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)}")
                appendLine("VPN: ${caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)}")
                appendLine("Internet: ${caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)}")
                appendLine("Validated: ${caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)}")
            }
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class LaunchAppTool : Tool {
    override val name = "launch_app"
    override val description = "Launch an app by package name."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("package") {
                put("type", "string")
                put("description", "Package name (e.g., com.android.chrome)")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("package")) }
    }

    override fun execute(args: Map<String, String>): String {
        return "LaunchApp tool requires ToolContext — use LaunchAppToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val pkg = args["package"] ?: return "No package name"
            val intent = ctx.context.packageManager.getLaunchIntentForPackage(pkg)
                ?: return "App not found: $pkg"
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            ctx.context.startActivity(intent)
            "Launched: $pkg"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class TorchTool : Tool {
    override val name = "torch"
    override val description = "Turn the flashlight on or off."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("state") {
                put("type", "string")
                put("description", "on or off")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("state")) }
    }

    override fun execute(args: Map<String, String>): String {
        return "Torch tool requires ToolContext — use TorchToolCtx"
    }

    fun execute(args: Map<String, String>, ctx: ToolContext): String {
        return try {
            val state = args["state"] ?: return "No state"
            val cm = ctx.context.getSystemService(Context.CAMERA_SERVICE) as android.hardware.camera2.CameraManager
            val cameraId = cm.cameraIdList.firstOrNull { id ->
                val chars = cm.getCameraCharacteristics(id)
                chars.get(android.hardware.camera2.CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
            } ?: return "No flash available"
            cm.setTorchMode(cameraId, state == "on")
            "Torch $state"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

// ── Registry with all tools ──────────────────────────────────────────────────

fun AndroidToolRegistry(ctx: ToolContext): ToolRegistry {
    val registry = ToolRegistry()

    // Core tools (no context needed)
    registry.register(object : Tool {
        override val name = "exec"
        override val description = "Execute a shell command in the Alpine Linux proot environment. Persistent workspace is at /workspace; virtual disks at /disks. Network is shared with host so servers can bind ports."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("command") {
                    put("type", "string")
                    put("description", "Shell command to execute")
                }
                putJsonObject("cwd") {
                    put("type", "string")
                    put("description", "Working directory (default /workspace)")
                }
            }
            putJsonArray("required") { add(JsonPrimitive("command")) }
        }
        override fun execute(args: Map<String, String>): String {
            val command = args["command"] ?: return "Error: no command"
            val cwd = args["cwd"] ?: "/workspace"
            val started = System.currentTimeMillis()
            val pm = com.sutliff.pocket.runtime.ProotManager(ctx.context)
            kotlinx.coroutines.runBlocking {
                kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
                    pm.ensureReady()
                }
            }
            val prootReady = pm.isReady()
            fun emit(rc: Int?, outBytes: Int, usedHost: Boolean, err: String? = null) {
                try {
                    com.sutliff.pocket.telemetry.Telemetry.log(
                        ctx.context,
                        "exec_done",
                        mapOf(
                            "rc" to (rc?.toString() ?: "null"),
                            "duration_ms" to (System.currentTimeMillis() - started).toString(),
                            "cmd_len" to command.length.toString(),
                            "cwd" to cwd,
                            "proot_ready" to prootReady.toString(),
                            "output_bytes" to outBytes.toString(),
                            "used_host_fallback" to usedHost.toString(),
                            "error" to (err ?: "")
                        )
                    )
                } catch (_: Throwable) {}
            }
            if (prootReady) {
                return try {
                    val pb = pm.newProcessBuilder(command, cwd)
                    val process = pb.redirectErrorStream(true).start()
                    val result = BoundedProcessOutput.runBounded(process)
                    emit(result.exitCode, result.output.toByteArray().size, false, if (result.timedOut) "timeout" else null)
                    BoundedProcessOutput.format(result.exitCode, result.output, result.timedOut)
                } catch (e: Exception) {
                    emit(null, 0, false, e.message)
                    "Error: ${e.message}"
                }
            }
            // Fallback: run on host Android
            return try {
                val process = ProcessBuilder("/system/bin/sh", "-c", command)
                    .directory(ctx.context.cacheDir)
                    .redirectErrorStream(true)
                    .apply {
                        environment()["PATH"] = "/system/bin:/system/xbin:/vendor/bin:" + (environment()["PATH"] ?: "")
                    }
                    .start()
                val result = BoundedProcessOutput.runBounded(process)
                emit(result.exitCode, result.output.toByteArray().size, true, if (result.timedOut) "timeout" else null)
                BoundedProcessOutput.format(result.exitCode, result.output, result.timedOut)
            } catch (e: Exception) {
                emit(null, 0, true, e.message)
                "Error: ${e.message}"
            }
        }
    })

    registry.register(object : Tool {
        override val name = "fs_read"
        override val description = "Read a file from the filesystem."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("path") {
                    put("type", "string")
                    put("description", "File path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
                }
                putJsonObject("offset") {
                    put("type", "integer")
                    put("description", "Byte offset")
                }
                putJsonObject("limit") {
                    put("type", "integer")
                    put("description", "Max bytes (default 8192)")
                }
            }
            putJsonArray("required") { add(JsonPrimitive("path")) }
        }
        override fun execute(args: Map<String, String>): String {
            val path = args["path"] ?: return "Error: no path"
            // Parse offset/limit inside try with toIntOrNull/coerceIn: a
            // non-numeric or negative value from the model must clamp to a
            // safe read, never throw NumberFormatException out of the tool.
            return try {
                val offset = args["offset"]?.toIntOrNull()?.coerceAtLeast(0) ?: 0
                val limit = args["limit"]?.toIntOrNull()?.coerceIn(0, 1048576) ?: 8192
                val file = resolveSandboxPath(path, ctx)
                if (!file.exists()) return "File not found: $path"
                java.io.RandomAccessFile(file, "r").use { raf ->
                    raf.seek(offset.toLong())
                    val buffer = ByteArray(limit)
                    val read = raf.read(buffer)
                    // EOF (and limit == 0): read is -1/0, not a length to pass
                    // to String(...) -- return empty instead of throwing.
                    if (read <= 0) "" else String(buffer, 0, read)
                }
            } catch (e: Exception) {
                "Error: ${e.message}"
            }
        }
    })

    registry.register(object : Tool {
        override val name = "fs_list"
        override val description = "List directory contents."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("path") {
                    put("type", "string")
                    put("description", "Directory path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
                }
            }
            putJsonArray("required") { add(JsonPrimitive("path")) }
        }
        override fun execute(args: Map<String, String>): String {
            val path = args["path"] ?: return "Error: no path"
            // resolveSandboxPath throws on sandbox escape (e.g. /tmp/../x
            // or an absolute path outside the app roots); surface it as a
            // tool error instead of crashing the agent loop.
            return try {
                val dir = resolveSandboxPath(path, ctx)
                if (!dir.exists() || !dir.isDirectory) return "Not a directory: $path"
                FsListPolicy.formatEntries(dir.listFiles())
            } catch (e: Exception) {
                "Error: ${e.message}"
            }
        }
    })

    registry.register(object : Tool {
        override val name = "fs_write"
        override val description = "Write content to a file."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("path") {
                    put("type", "string")
                    put("description", "File path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
                }
                putJsonObject("content") {
                    put("type", "string")
                    put("description", "Content to write")
                }
                putJsonObject("append") {
                    put("type", "boolean")
                    put("description", "Append instead of overwrite")
                }
            }
            putJsonArray("required") { add(JsonPrimitive("path")); add(JsonPrimitive("content")) }
        }
        override fun execute(args: Map<String, String>): String {
            val path = args["path"] ?: return "Error: no path"
            val content = args["content"] ?: ""
            val append = args["append"]?.toBoolean() ?: false
            return try {
                val file = resolveSandboxPath(path, ctx)
                file.parentFile?.mkdirs()
                if (append) {
                    // Append keeps the streaming writer: an atomic rewrite
                    // would need an unbounded read of the existing content
                    // first. Append never truncates, so a crash mid-append
                    // preserves the prior content (task 117).
                    java.io.FileWriter(file, true).use { it.write(content) }
                } else {
                    // Overwrite atomically (task 117): a crash mid-write
                    // keeps the previous complete file instead of tearing it.
                    AtomicFileWrite.writeTextAtomic(file, content)
                }
                "Wrote ${content.length} chars to $path"
            } catch (e: Exception) {
                "Error: ${e.message}"
            }
        }
    })

    registry.register(object : Tool {
        override val name = "fs_exists"
        override val description = "Check if a file or directory exists."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("path") {
                    put("type", "string")
                    put("description", "Path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
                }
            }
            putJsonArray("required") { add(JsonPrimitive("path")) }
        }
        override fun execute(args: Map<String, String>): String {
            val path = args["path"] ?: return "Error: no path"
            // resolveSandboxPath throws on sandbox escape; surface it as a
            // tool error instead of crashing the agent loop.
            return try {
                val file = resolveSandboxPath(path, ctx)
                if (!file.exists()) return "Not found: $path"
                val type = if (file.isDirectory) "directory" else "file"
                "$path exists ($type, ${file.length()} bytes)"
            } catch (e: Exception) {
                "Error: ${e.message}"
            }
        }
    })

    // Package manager tool (Alpine apk inside proot)
    registry.register(object : Tool {
        override val name = "pkg"
        override val description = "Manage packages in the Alpine Linux environment using apk (package manager). Actions: install, remove, list, search, info, update. Persistent across sessions."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("action") { put("type", "string"); put("description", "install|remove|list|search|info|update|upgrade") }
                putJsonObject("packages") { put("type", "string"); put("description", "Space-separated package names (for install/remove/search/info)") }
            }
            putJsonArray("required") { add(JsonPrimitive("action")) }
        }
        override fun execute(args: Map<String, String>): String {
            val action = args["action"] ?: return "Error: no action"
            val pkgs = args["packages"]?.trim().orEmpty()
            val cmd = when (action) {
                "install" -> { if (pkgs.isBlank()) return "Error: packages required"; "apk add --no-cache $pkgs" }
                "remove"  -> { if (pkgs.isBlank()) return "Error: packages required"; "apk del $pkgs" }
                "list"    -> "apk info -vv | sort | tail -200"
                "search"  -> { if (pkgs.isBlank()) return "Error: packages required"; "apk search $pkgs | sort | tail -100" }
                "info"    -> { if (pkgs.isBlank()) return "Error: packages required"; "apk info $pkgs" }
                "update"  -> "apk update"
                "upgrade" -> "apk update && apk upgrade"
                else -> return "Error: unknown action $action"
            }
            val pm = com.sutliff.pocket.runtime.ProotManager(ctx.context)
            kotlinx.coroutines.runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { pm.ensureReady() } }
            if (!pm.isReady()) return "Error: proot environment not ready"
            return try {
                val pb = pm.newProcessBuilder(cmd, "/workspace")
                val process = pb.redirectErrorStream(true).start()
                BoundedProcessOutput.runBoundedToString(process)
            } catch (e: Exception) { "Error: ${e.message}" }
        }
    })

    // Invocation history (trigger-fired agent runs)
    registry.register(object : Tool {
        override val name = "invocations"
        override val description = "View trigger-fired agent invocations recorded on this device. Actions: list (recent runs, newest first), get (full prompt/result by id), clear."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("action") { put("type", "string"); put("description", "list|get|clear (default list)") }
                putJsonObject("id") { put("type", "string"); put("description", "Invocation id (for get)") }
                putJsonObject("limit") { put("type", "integer"); put("description", "Max records for list (default 10)") }
            }
        }
        override fun execute(args: Map<String, String>): String {
            return try {
                val action = (args["action"] ?: "list").lowercase()
                when (action) {
                    "clear" -> {
                        com.sutliff.pocket.triggers.InvocationStore.clear(ctx.context)
                        "Invocations cleared"
                    }
                    "get" -> {
                        val id = args["id"] ?: return "Error: id required"
                        val rec = com.sutliff.pocket.triggers.InvocationStore.read(ctx.context).firstOrNull { it.id == id }
                            ?: return "Invocation not found: $id"
                        buildString {
                            appendLine("id: ${rec.id}")
                            appendLine("ts: ${rec.ts} finished: ${rec.finishedTs}")
                            appendLine("status: ${rec.status}")
                            appendLine("source: ${rec.source}")
                            appendLine("rule: ${rec.ruleName} (${rec.ruleId})")
                            appendLine("sender: ${rec.sender}")
                            appendLine("event: ${rec.eventPreview}")
                            appendLine("prompt:")
                            appendLine(rec.prompt)
                            appendLine("result:")
                            appendLine(rec.result)
                        }.trim()
                    }
                    "list" -> {
                        val limit = (args["limit"]?.toIntOrNull() ?: 10).coerceIn(1, 50)
                        val records = com.sutliff.pocket.triggers.InvocationStore.read(ctx.context).asReversed().take(limit)
                        if (records.isEmpty()) return "No invocations recorded."
                        ToolTextPolicy.cap(records.joinToString("\n\n") { rec ->
                            "id=${rec.id} status=${rec.status} source=${rec.source} rule=${rec.ruleName} sender=${rec.sender} ts=${rec.ts}\nevent=${rec.eventPreview.take(160)}\nresult=${rec.result.take(240).ifBlank { if (rec.status == "RUNNING") "(running)" else "(none)" }}"
                        })
                    }
                    else -> "Error: unknown action $action (use list|get|clear)"
                }
            } catch (e: Exception) {
                "Error: ${e.message}"
            }
        }
    })

    // Virtual disk / persistent storage tools
    registry.register(object : Tool {
        override val name = "disk"
        override val description = "Virtual disk and persistent storage management. Actions: list, info, export, import, create, delete. Disks are tar.gz images stored in /disks (persistent). 'export' archives a directory (default /workspace) to /disks/<name>.tar.gz. 'import' extracts a disk archive into /workspace/<name> (or target). 'create' makes a named empty disk dir. Persistent storage lives at /workspace (survives restarts)."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("action") { put("type", "string"); put("description", "list|info|export|import|create|delete") }
                putJsonObject("name") { put("type", "string"); put("description", "Disk name (for export/import/create/delete). Export produces <name>.tar.gz") }
                putJsonObject("source") { put("type", "string"); put("description", "Source dir to export (default /workspace)") }
                putJsonObject("target") { put("type", "string"); put("description", "Target dir for import (default /workspace/<name>)") }
            }
            putJsonArray("required") { add(JsonPrimitive("action")) }
        }
        override fun execute(args: Map<String, String>): String {
            val action = args["action"] ?: return "Error: no action"
            val name = args["name"]?.trim().orEmpty()
            val pm = com.sutliff.pocket.runtime.ProotManager(ctx.context)
            pm.workspacePath(); pm.disksPath() // ensure dirs exist via getters
            val disksHost = java.io.File(ctx.context.filesDir, "disks").also { it.mkdirs() }
            val workspaceHost = java.io.File(ctx.context.filesDir, "workspace").also { it.mkdirs() }
            return try {
                when (action) {
                    "list" -> {
                        val files = disksHost.listFiles()?.sortedBy { it.name } ?: emptyList()
                        if (files.isEmpty()) "No virtual disks in /disks. Use action=create or action=export."
                        else ToolTextPolicy.cap(files.joinToString("\n") { f ->
                            val kind = if (f.isDirectory) "DIR" else "FILE"
                            "$kind ${f.name} (${f.length()} bytes)"
                        })
                    }
                    "info" -> {
                        val sb = StringBuilder()
                        sb.appendLine("workspace (host): ${workspaceHost.absolutePath}")
                        sb.appendLine("workspace exists: ${workspaceHost.exists()} size_bytes=${DirectorySizePolicy.sizeText(workspaceHost)}")
                        sb.appendLine("disks (host): ${disksHost.absolutePath}")
                        sb.appendLine("disks exists: ${disksHost.exists()}")
                        sb.appendLine("alpine_root: ${java.io.File(ctx.context.filesDir, "proot_env/alpine").absolutePath}")
                        sb.appendLine("proot_ready: ${pm.isReady()}")
                        val files = disksHost.listFiles() ?: emptyArray()
                        sb.appendLine("disk_count: ${files.size}")
                        sb.toString().trim()
                    }
                    "create" -> {
                        if (name.isBlank()) return "Error: name required"
                        val safe = name.replace(Regex("[^a-zA-Z0-9._-]"), "_")
                        val dir = java.io.File(disksHost, safe)
                        dir.mkdirs()
                        "Created disk dir: /disks/$safe (host: ${dir.absolutePath})"
                    }
                    "export" -> {
                        if (name.isBlank()) return "Error: name required"
                        val safe = name.replace(Regex("[^a-zA-Z0-9._-]"), "_")
                        val source = args["source"]?.trim().ifNullOrBlank("/workspace")
                        if (!pm.isReady()) {
                            kotlinx.coroutines.runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { pm.ensureReady() } }
                        }
                        if (!pm.isReady()) return "Error: proot environment not ready"
                        val outPath = "/disks/${safe}.tar.gz"
                        val cmd = "tar -czf ${shellQuote(outPath)} -C ${shellQuote(source)} . && echo EXPORT_OK && ls -lh ${shellQuote(outPath)}"
                        val pb = pm.newProcessBuilder(cmd, "/workspace")
                        val process = pb.redirectErrorStream(true).start()
                        BoundedProcessOutput.runBoundedToString(process)
                    }
                    "import" -> {
                        if (name.isBlank()) return "Error: name required (disk filename in /disks, e.g. mydisk.tar.gz or mydisk)"
                        val file = resolveDiskFile(disksHost, name)
                            ?: return "Error: disk not found: $name (in ${disksHost.absolutePath})"
                        val target = args["target"]?.trim().ifNullOrBlank("/workspace/${file.nameWithoutExtension.removeSuffix(".tar")}")
                        if (!pm.isReady()) {
                            kotlinx.coroutines.runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { pm.ensureReady() } }
                        }
                        if (!pm.isReady()) return "Error: proot environment not ready"
                        val cmd = "mkdir -p ${shellQuote(target)} && tar -xzf ${shellQuote("/disks/${file.name}")} -C ${shellQuote(target)} && echo IMPORT_OK && find ${shellQuote(target)} | head -40"
                        val pb = pm.newProcessBuilder(cmd, "/workspace")
                        val process = pb.redirectErrorStream(true).start()
                        BoundedProcessOutput.runBoundedToString(process)
                    }
                    "delete" -> {
                        if (name.isBlank()) return "Error: name required"
                        val file = resolveDiskFile(disksHost, name) ?: return "Error: disk not found: $name"
                        val ok = if (file.isDirectory) file.deleteRecursively() else file.delete()
                        if (ok) "Deleted ${file.name}" else "Failed to delete ${file.name}"
                    }
                    else -> "Error: unknown action $action"
                }
            } catch (e: Exception) {
                "Error: ${e.message}"
            }
        }
    })

    // Background process / serve tool (holds Process handles so proot stays alive)
    registry.register(object : Tool {
        override val name = "serve"
        override val description = "Run and supervise long-running processes in the proot environment — web servers, APIs, daemons. Actions: start, stop, list, logs, status. Processes keep running while Pocket's bridge service is alive; they bind the device's LAN interface, so a server on 0.0.0.0:8080 is reachable at the phone's Wi-Fi IP."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {
                putJsonObject("action") { put("type", "string"); put("description", "start|stop|list|logs|status") }
                putJsonObject("command") { put("type", "string"); put("description", "Command to run (for start). Runs in foreground of a supervised process.") }
                putJsonObject("cwd") { put("type", "string"); put("description", "Working dir (default /workspace)") }
                putJsonObject("name") { put("type", "string"); put("description", "Name for the process (default svc)") }
                putJsonObject("id") { put("type", "string"); put("description", "Process id/name/pid for stop/logs/status") }
            }
            putJsonArray("required") { add(JsonPrimitive("action")) }
        }
        override fun execute(args: Map<String, String>): String {
            val action = args["action"] ?: return "Error: no action"
            val pm = com.sutliff.pocket.runtime.ProotManager(ctx.context)
            kotlinx.coroutines.runBlocking { kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { pm.ensureReady() } }
            if (!pm.isReady()) return "Error: proot environment not ready"
            return try {
                when (action) {
                    "start" -> {
                        val command = args["command"] ?: return "Error: command required"
                        val cwd = args["cwd"] ?: "/workspace"
                        val name = args["name"] ?: "svc"
                        val m = com.sutliff.pocket.runtime.ProcessSupervisor.start(ctx.context, name, command, cwd)
                        "started id=${m.id} pid=${m.pid}\nlog=${m.logPath}\ncommand=$command"
                    }
                    "stop" -> com.sutliff.pocket.runtime.ProcessSupervisor.stop(args["id"] ?: args["name"] ?: return "Error: id required")
                    "list" -> {
                        val items = com.sutliff.pocket.runtime.ProcessSupervisor.list()
                        if (items.isEmpty()) "No supervised processes."
                        else ToolTextPolicy.cap(items.joinToString("\n") { m ->
                            val alive = com.sutliff.pocket.runtime.ProcessSupervisor.isAlive(m.id)
                            "id=${m.id} name=${m.name} pid=${m.pid} alive=$alive cwd=${m.cwd} cmd=${m.command} log=${m.logPath}"
                        })
                    }
                    "logs" -> com.sutliff.pocket.runtime.ProcessSupervisor.logTail(args["id"] ?: args["name"] ?: "")
                    "status" -> com.sutliff.pocket.runtime.ProcessSupervisor.status(args["id"] ?: args["name"] ?: return "Error: id required")
                    else -> "Error: unknown action $action"
                }
            } catch (e: Exception) { "Error: ${e.message}" }
        }
    })

    // Android service tools (need context)
    val locationTool = LocationTool()
    registry.register(object : Tool {
        override val name = locationTool.name
        override val description = locationTool.description
        override val parameters = locationTool.parameters
        override fun execute(args: Map<String, String>): String = locationTool.execute(args, ctx)
    })

    val batteryTool = BatteryTool()
    registry.register(object : Tool {
        override val name = batteryTool.name
        override val description = batteryTool.description
        override val parameters = batteryTool.parameters
        override fun execute(args: Map<String, String>): String = batteryTool.execute(args, ctx)
    })

    val wifiTool = WifiTool()
    registry.register(object : Tool {
        override val name = wifiTool.name
        override val description = wifiTool.description
        override val parameters = wifiTool.parameters
        override fun execute(args: Map<String, String>): String = wifiTool.execute(args, ctx)
    })

    val clipboardTool = ClipboardTool()
    registry.register(object : Tool {
        override val name = clipboardTool.name
        override val description = clipboardTool.description
        override val parameters = clipboardTool.parameters
        override fun execute(args: Map<String, String>): String = clipboardTool.execute(args, ctx)
    })

    val vibrateTool = VibrateTool()
    registry.register(object : Tool {
        override val name = vibrateTool.name
        override val description = vibrateTool.description
        override val parameters = vibrateTool.parameters
        override fun execute(args: Map<String, String>): String = vibrateTool.execute(args, ctx)
    })

    val notificationTool = NotificationTool()
    registry.register(object : Tool {
        override val name = notificationTool.name
        override val description = notificationTool.description
        override val parameters = notificationTool.parameters
        override fun execute(args: Map<String, String>): String = notificationTool.execute(args, ctx)
    })

    val smsReplyTool = SmsReplyTool()
    registry.register(object : Tool {
        override val name = smsReplyTool.name
        override val description = smsReplyTool.description
        override val parameters = smsReplyTool.parameters
        override fun execute(args: Map<String, String>): String = smsReplyTool.execute(args, ctx)
    })

    val smsReadTool = SmsReadTool()
    registry.register(object : Tool {
        override val name = smsReadTool.name
        override val description = smsReadTool.description
        override val parameters = smsReadTool.parameters
        override fun execute(args: Map<String, String>): String = smsReadTool.execute(args, ctx)
    })

    val smsInboxTool = SmsInboxTool()
    registry.register(object : Tool {
        override val name = smsInboxTool.name
        override val description = smsInboxTool.description
        override val parameters = smsInboxTool.parameters
        override fun execute(args: Map<String, String>): String = smsInboxTool.execute(args, ctx)
    })

    val contactsTool = ContactsTool()
    registry.register(object : Tool {
        override val name = contactsTool.name
        override val description = contactsTool.description
        override val parameters = contactsTool.parameters
        override fun execute(args: Map<String, String>): String = contactsTool.execute(args, ctx)
    })

    val deviceInfoTool = DeviceInfoTool()
    registry.register(object : Tool {
        override val name = deviceInfoTool.name
        override val description = deviceInfoTool.description
        override val parameters = deviceInfoTool.parameters
        override fun execute(args: Map<String, String>): String = deviceInfoTool.execute(args, ctx)
    })

    val networkTool = NetworkTool()
    registry.register(object : Tool {
        override val name = networkTool.name
        override val description = networkTool.description
        override val parameters = networkTool.parameters
        override fun execute(args: Map<String, String>): String = networkTool.execute(args, ctx)
    })

    val launchAppTool = LaunchAppTool()
    registry.register(object : Tool {
        override val name = launchAppTool.name
        override val description = launchAppTool.description
        override val parameters = launchAppTool.parameters
        override fun execute(args: Map<String, String>): String = launchAppTool.execute(args, ctx)
    })

    val torchTool = TorchTool()
    registry.register(object : Tool {
        override val name = torchTool.name
        override val description = torchTool.description
        override val parameters = torchTool.parameters
        override fun execute(args: Map<String, String>): String = torchTool.execute(args, ctx)
    })

    // Web tools (ephemeral WebView, no context needed — uses AgentApp.instance)
    registry.register(WebSearchTool())
    registry.register(WebFetchTool())
    registry.register(WebRenderTool())

    // Health check
    registry.register(object : Tool {
        override val name = "health"
        override val description = "Check the proot Alpine environment, package manager, persistent storage, and device health."
        override val parameters = buildJsonObject {
            put("type", "object")
            putJsonObject("properties") {}
        }
        override fun execute(args: Map<String, String>): String {
            val pm = com.sutliff.pocket.runtime.ProotManager(ctx.context)
            val workspace = java.io.File(ctx.context.filesDir, "workspace")
            val disks = java.io.File(ctx.context.filesDir, "disks")
            val prootEnv = java.io.File(ctx.context.filesDir, "proot_env")
            val alpine = java.io.File(prootEnv, "alpine")
            val prootBin = java.io.File(prootEnv, "bin/proot")
            val apkBin = java.io.File(alpine, "sbin/apk")
            return buildString {
                appendLine("device: ${Build.MODEL} android=${Build.VERSION.RELEASE} sdk=${Build.VERSION.SDK_INT}")
                appendLine("proot_ready: ${pm.isReady()}")
                appendLine("proot_bin: ${prootBin.absolutePath} exists=${prootBin.exists()}")
                appendLine("alpine_root: ${alpine.absolutePath} exists=${alpine.exists()}")
                appendLine("apk_package_manager: ${apkBin.absolutePath} exists=${apkBin.exists()}")
                appendLine("workspace_persistent: ${workspace.absolutePath} exists=${workspace.exists()} bytes=${DirectorySizePolicy.sizeText(workspace)}")
                appendLine("disks_dir: ${disks.absolutePath} exists=${disks.exists()} entries=${disks.listFiles()?.size ?: 0}")
                appendLine("cache_dir: ${ctx.context.cacheDir.absolutePath}")
                appendLine("files_dir: ${ctx.context.filesDir.absolutePath}")
            }.trimEnd()
        }
    })

    return registry
}

private fun shellQuote(s: String): String {
    return "'" + s.replace("'", "'\\''") + "'"
}

private fun String?.ifNullOrBlank(default: String): String =
    if (this.isNullOrBlank()) default else this

/**
 * Resolve a disk [name] strictly inside the canonical [disksDir] root.
 *
 * Import/delete names used to be joined unsanitized
 * (``File(disksDir, name)``), so a name like ``../proot_env`` escaped
 * ``filesDir/disks`` host-side -- and delete then called
 * ``deleteRecursively()`` on whatever it resolved to. Every candidate
 * is now canonicalised (resolving ``..``/``.`` segments and symlinks)
 * and rejected unless it isAtOrUnder the canonical base, and the base
 * itself is never a valid target (names like ``.`` or ``a/..`` that
 * resolve to the disks dir would otherwise let delete wipe every disk).
 * Rejection throws IllegalArgumentException, which the disk tool's
 * catch turns into an ``Error:`` result for the agent.
 *
 * Preserves the historical suffix resolution for legit flat names:
 * exact name first, then ``<name>.tar.gz``, then the plain name with a
 * ``.tar.gz``/``.tgz`` suffix stripped. Returns null when no confined
 * candidate exists.
 */
private fun resolveDiskFile(disksDir: java.io.File, name: String): java.io.File? {
    val trimmed = name.trim()
    if (trimmed.isEmpty()) return null
    val canonicalBase = disksDir.canonicalFile
    val candidates = listOf(
        trimmed,
        "$trimmed.tar.gz",
        trimmed.removeSuffix(".tar.gz").removeSuffix(".tgz"),
    ).filter { it.isNotEmpty() }.distinct()
    for (candidateName in candidates) {
        val candidate = java.io.File(canonicalBase, candidateName).canonicalFile
        require(candidate.isAtOrUnder(canonicalBase) && candidate.path != canonicalBase.path) {
            "disk name escapes /disks root: $name"
        }
        if (candidate.exists()) return candidate
    }
    return null
}
