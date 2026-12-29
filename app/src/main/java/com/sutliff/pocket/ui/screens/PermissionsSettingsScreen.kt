package com.sutliff.pocket.ui.screens

import android.Manifest
import android.content.Intent
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.data.PermissionOptIns
import com.sutliff.pocket.datastore.getPermissionOptIns
import com.sutliff.pocket.datastore.savePermissionOptIns
import com.sutliff.pocket.permissions.NotificationOptIns
import com.sutliff.pocket.permissions.SmsPermissions
import com.sutliff.pocket.telemetry.Telemetry
import com.sutliff.pocket.triggers.TriggerLog
import com.sutliff.pocket.ui.rememberAppScopedSaver
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Opt-in toggles for sensitive device access + the trigger activity log. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PermissionsSettingsScreen(onNavigateBack: () -> Unit) {
    val context = appContext()
    val saver = rememberAppScopedSaver()
    val scope = rememberCoroutineScope()
    var smsGranted by remember(context) { mutableStateOf(SmsPermissions.isGranted(context)) }
    var smsNotice by remember { mutableStateOf<String?>(null) }
    var optIns by remember { mutableStateOf(PermissionOptIns()) }
    var saveError by remember { mutableStateOf<String?>(null) }
    var notifNotice by remember { mutableStateOf<String?>(null) }
    var notifListenerGranted by remember(context) { mutableStateOf(NotificationOptIns.isListenerEnabled(context)) }
    // TriggerLog file IO runs on Dispatchers.IO, never on Main (111): initial
    // read joins the async load effect; Refresh dispatches via scope + IO.
    // Clear is a WRITE, so it routes through the saver below (114).
    var triggerLog by remember { mutableStateOf<List<TriggerLog.Entry>>(emptyList()) }

    LaunchedEffect(context) {
        optIns = getPermissionOptIns(context)
        triggerLog = withContext(Dispatchers.IO) { TriggerLog.read(context) }
    }

    fun saveOptIns(newOptIns: PermissionOptIns) {
        optIns = newOptIns
        // App-lifetime scope so navigating away mid-write cannot cancel
        // persistence (task 108); result delivered on main only while alive.
        saver.save({ savePermissionOptIns(context, newOptIns) }) { ok ->
            saveError = if (ok) null
            else "Opt-in changes could not be saved — the toggles show the intended state, but the DataStore write failed. Free device storage and toggle again to retry."
        }
    }

    val locationPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { _ ->
        notifNotice = "Location permission result received — toggle Location opt-in above to also enable the agent tool."
    }
    val smsPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { _ ->
        smsGranted = SmsPermissions.isGranted(context)
        smsNotice = if (smsGranted) "SMS permissions granted." else "SMS is disabled — toggle again to retry."
        Telemetry.log(context, "sms_opt_in", mapOf("granted" to smsGranted.toString()))
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Permissions") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) { Icon(Icons.Default.ArrowBack, contentDescription = "Back") }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            Text(
                "Nothing is requested at launch. Each area is opt-in and disabled by default — flip a toggle here to grant it, or revoke it in Android Settings > Apps > Pocket > Permissions.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            saveError?.let { msg ->
                Text(msg, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }

            Text("SMS permissions", style = MaterialTheme.typography.titleMedium)
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("SMS tools")
                    Text(
                        if (smsGranted) "Granted — SMS tools are enabled." else "Disabled by default. SMS tools are opt-in.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Switch(
                    checked = smsGranted,
                    onCheckedChange = { enable ->
                        if (enable) {
                            smsPermissionLauncher.launch(SmsPermissions.REQUIRED_PERMISSIONS)
                        } else {
                            smsNotice = "To disable SMS, revoke it in Android Settings > Apps > Pocket > Permissions > SMS."
                            smsGranted = SmsPermissions.isGranted(context)
                        }
                    }
                )
            }
            Text("State: ${SmsPermissions.stateLabel(context)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            smsNotice?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }

            Text("Location", style = MaterialTheme.typography.titleMedium)
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Location tool")
                    Text(
                        if (optIns.locationEnabled) "Enabled — location tool is active." else "Disabled by default. Location tool is opt-in.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Switch(
                    checked = optIns.locationEnabled,
                    onCheckedChange = { enable ->
                        if (enable) {
                            locationPermissionLauncher.launch(
                                arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
                            )
                        }
                        saveOptIns(optIns.copy(locationEnabled = enable))
                    }
                )
            }
            Text(
                "Blast radius: Pocket can read your device's last-known location when the agent calls the location tool.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            Text("Notification triggers", style = MaterialTheme.typography.titleMedium)
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Notification listener")
                    Text(
                        if (notifListenerGranted && optIns.notificationListenerEnabled) "Enabled — triggers active." else "Disabled by default. Notification triggers are opt-in.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Switch(
                    checked = optIns.notificationListenerEnabled,
                    onCheckedChange = { enable ->
                        if (enable) {
                            try {
                                context.startActivity(
                                    Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS).apply {
                                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                                    }
                                )
                                notifNotice = "Grant Pocket in the system screen, then return here. If already granted, triggers activate immediately."
                            } catch (e: Exception) {
                                notifNotice = "Could not open system settings: ${e.message}"
                            }
                        }
                        saveOptIns(optIns.copy(notificationListenerEnabled = enable))
                        notifListenerGranted = NotificationOptIns.isListenerEnabled(context)
                    }
                )
            }
            Text("State: ${NotificationOptIns.stateLabel(context)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(
                "Blast radius: grants system Notification Listener access (can read titles/bodies from all apps). Pocket ignores its own notifications and only acts on rules you define in Settings > Triggers. Matches are deduped/rate-limited and run one at a time.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            notifNotice?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }

            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Trigger activity (recent)", style = MaterialTheme.typography.titleSmall)
                Row {
                    TextButton(onClick = {
                        scope.launch {
                            triggerLog = withContext(Dispatchers.IO) { TriggerLog.read(context) }
                        }
                    }) { Text("Refresh") }
                    TextButton(onClick = {
                        saver.save({
                            withContext(Dispatchers.IO) { TriggerLog.clear(context) }
                            true
                        }) { ok ->
                            if (ok) triggerLog = emptyList()
                        }
                    }) { Text("Clear") }
                }
            }
            if (triggerLog.isEmpty()) {
                Text(
                    "No trigger activity recorded yet. When enabled, matched/ignored/started/completed events appear here.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            } else {
                val fmt = remember { java.text.SimpleDateFormat("MM-dd HH:mm:ss", java.util.Locale.US) }
                triggerLog.takeLast(20).asReversed().forEach { e ->
                    val line = buildString {
                        append(fmt.format(java.util.Date(e.ts))); append("  "); append(e.event)
                        if (e.pkg.isNotBlank()) { append("  ["); append(e.pkg); append("]") }
                        if (e.preview.isNotBlank()) { append("\n"); append(e.preview.take(140)) }
                        if (e.detail.isNotBlank()) { append("\n→ "); append(e.detail.take(200)) }
                    }
                    Text(line, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(vertical = 4.dp))
                }
            }
        }
    }
}
