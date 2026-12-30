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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.BuildConfig
import com.sutliff.pocket.data.ChangelogEntry
import com.sutliff.pocket.data.allChangelogEntries

/**
 * "What's New" screen — shows recent changelog entries. Accessible from Settings
 * so users can review release notes anytime.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WhatsNewScreen(onNavigateBack: () -> Unit) {
    val context = LocalContext.current
    // Task 127: changelog asset reads are file IO (suspend + Dispatchers.IO
    // inside loadChangelog) — load in a LaunchedEffect instead of `remember {}`
    // so composition never blocks the main thread (ChatScreen task-61 precedent).
    var entries by remember { mutableStateOf<List<ChangelogEntry>>(emptyList()) }
    LaunchedEffect(Unit) { entries = allChangelogEntries(context) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("What's new") },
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
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                "Current version: ${BuildConfig.VERSION_NAME} (vc${BuildConfig.VERSION_CODE})",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (entries.isEmpty()) {
                Text(
                    "No changelog entries available.",
                    style = MaterialTheme.typography.bodyMedium
                )
            } else {
                entries.forEach { entry ->
                    ChangelogEntryCard(entry)
                }
            }
        }
    }
}

@Composable
fun ChangelogEntryCard(entry: ChangelogEntry) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            val header = buildString {
                append("v${entry.versionName.ifBlank { entry.versionCode.toString() }}")
                append(" (vc${entry.versionCode})")
                if (entry.date.isNotBlank()) {
                    append(" — ${entry.date}")
                }
            }
            Text(header, style = MaterialTheme.typography.titleSmall)
            entry.changes.forEach { change ->
                Text(
                    "• $change",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}
