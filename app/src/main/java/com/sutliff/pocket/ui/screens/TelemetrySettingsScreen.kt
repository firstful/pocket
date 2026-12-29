package com.sutliff.pocket.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.data.TelemetryConfig
import com.sutliff.pocket.datastore.getTelemetryConfig
import com.sutliff.pocket.datastore.saveTelemetryConfig
import com.sutliff.pocket.ui.rememberAppScopedSaver

/** OTEL logs endpoint. Empty endpoint = off. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TelemetrySettingsScreen(onNavigateBack: () -> Unit) {
    val context = appContext()
    val saver = rememberAppScopedSaver()
    var telemetryConfig by remember { mutableStateOf(TelemetryConfig()) }
    var saveError by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(context) { telemetryConfig = getTelemetryConfig(context) }

    // Saves fire per keystroke; each result is consumed so a failed DataStore
    // write shows an inline banner instead of silently reverting on reload.
    // App-lifetime scope (task 108): navigating away mid-write must not
    // cancel the persistence; the banner update is delivered on main only
    // while this composition is alive.
    fun save() {
        val snapshot = telemetryConfig
        saver.save({ saveTelemetryConfig(context, snapshot) }) { ok ->
            saveError = if (ok) null
            else "Telemetry settings could not be saved — the endpoint field shows the intended value, but the DataStore write failed. Free device storage and edit it again to retry."
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Telemetry") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) { Icon(Icons.Default.ArrowBack, contentDescription = "Back") }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                "OTEL Logs JSON (otlp_json) posted to the endpoint below. Empty endpoint = off (no-op). Fire-and-forget, bounded queue (128). No PII.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            saveError?.let { msg ->
                Text(msg, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            OutlinedTextField(
                value = telemetryConfig.endpoint,
                onValueChange = {
                    telemetryConfig = telemetryConfig.copy(endpoint = it)
                    save()
                },
                label = { Text("OTEL ingest endpoint") },
                placeholder = { Text("https://your-otel-collector:4318/v1/logs") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            Text(
                if (telemetryConfig.endpoint.isNotBlank()) "Format: otlp_json (OTEL Logs)" else "Status: Off (empty endpoint)",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}
