package com.sutliff.pocket.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

/** One row in the settings hub. */
data class SettingsEntry(
    val title: String,
    val summary: String,
    val onClick: () -> Unit
)

/**
 * Settings hub: categories, each opening its own screen.
 *
 * This replaces the single 700-line scrolling page. Each section is a separate
 * screen so a long form (inference, remote agents, permissions, triggers,
 * telemetry, import) is not buried in one scroll and can grow independently.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    onNavigateBack: () -> Unit,
    onNavigateToInference: () -> Unit,
    onNavigateToAgents: () -> Unit,
    onNavigateToPermissions: () -> Unit,
    onNavigateToTriggers: () -> Unit,
    onNavigateToInvocations: () -> Unit,
    onNavigateToTelemetry: () -> Unit,
    onNavigateToImport: () -> Unit,
    onNavigateToWhatsNew: () -> Unit
) {
    val entries = listOf(
        SettingsEntry("Inference", "Server URL, API key, model, generation, system prompt, appearance", onNavigateToInference),
        SettingsEntry("Remote agents", "OpenAI-shaped backends callable as remote_<name> tools", onNavigateToAgents),
        SettingsEntry("Permissions", "SMS, location and notification-listener opt-ins (all off by default)", onNavigateToPermissions),
        SettingsEntry("Triggers", "What Pocket reacts to: rules for notifications, SMS and calls", onNavigateToTriggers),
        SettingsEntry("Invocations", "Every agent run a trigger started, with its prompt and result", onNavigateToInvocations),
        SettingsEntry("Telemetry", "OTEL logs endpoint", onNavigateToTelemetry),
        SettingsEntry("Config import", "Fetch configuration from a passphrase-protected HTTPS endpoint", onNavigateToImport),
        SettingsEntry("What's new", "Release notes for recent Pocket versions", onNavigateToWhatsNew)
    )

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Settings") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Back")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            entries.forEach { entry ->
                Card(
                    modifier = Modifier.fillMaxWidth().clickable(onClick = entry.onClick),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(16.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(entry.title, style = MaterialTheme.typography.titleMedium)
                            Text(
                                entry.summary,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                        Icon(Icons.Default.KeyboardArrowRight, contentDescription = null)
                    }
                }
            }
        }
    }
}
