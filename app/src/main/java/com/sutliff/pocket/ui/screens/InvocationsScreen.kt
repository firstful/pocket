package com.sutliff.pocket.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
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
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.triggers.InvocationRecord
import com.sutliff.pocket.triggers.InvocationStore
import com.sutliff.pocket.triggers.TriggerSource
import com.sutliff.pocket.ui.rememberAppScopedSaver
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Invocations: every agent run a trigger started, newest first.
 *
 * Tap a row to see the full prompt and the agent's answer. This is the "what
 * did it actually do" view: the trigger log shows matching decisions, this
 * shows the runs and their results.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun InvocationsScreen(onNavigateBack: () -> Unit) {
    val context = appContext()
    val scope = rememberCoroutineScope()
    val saver = rememberAppScopedSaver()
    // Store file IO runs on Dispatchers.IO, never on Main (111): the initial
    // read is an async load (composition-scoped, like other screen loads) and
    // Refresh dispatches through the composition scope + IO hop. Clear is a
    // WRITE, so it routes through the app-lifetime saver (114, task-108
    // pattern): navigating away mid-clear cannot cancel it.
    var records by remember { mutableStateOf<List<InvocationRecord>>(emptyList()) }
    LaunchedEffect(context) {
        records = withContext(Dispatchers.IO) { InvocationStore.read(context) }.asReversed()
    }
    var selected by remember { mutableStateOf<InvocationRecord?>(null) }
    val fmt = remember { SimpleDateFormat("MM-dd HH:mm:ss", Locale.US) }

    val current = selected
    if (current != null) {
        Scaffold(
            topBar = {
                TopAppBar(
                    title = { Text("Invocation") },
                    navigationIcon = {
                        IconButton(onClick = { selected = null }) { Icon(Icons.Default.ArrowBack, contentDescription = "Back") }
                    }
                )
            }
        ) { padding ->
            Column(
                modifier = Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Field("When", fmt.format(Date(current.ts)))
                Field("Status", current.status + (current.finishedTs?.let { " (took ${it - current.ts} ms)" } ?: ""))
                Field("Source", TriggerSource.fromKey(current.source)?.label ?: current.source)
                Field("Rule", current.ruleName)
                Field("Sender", current.sender.ifBlank { "—" })
                Field("Event", current.eventPreview.ifBlank { "—" })
                HorizontalDivider()
                Text("Prompt", style = MaterialTheme.typography.titleSmall)
                Text(current.prompt.ifBlank { "—" }, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
                Text("Result", style = MaterialTheme.typography.titleSmall)
                Text(current.result.ifBlank { if (current.status == InvocationRecord.STATUS_RUNNING) "still running…" else "—" },
                    style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace)
            }
        }
        return
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Invocations") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) { Icon(Icons.Default.ArrowBack, contentDescription = "Back") }
                },
                actions = {
                    TextButton(onClick = {
                        scope.launch {
                            records = withContext(Dispatchers.IO) { InvocationStore.read(context) }.asReversed()
                        }
                    }) { Text("Refresh") }
                    TextButton(onClick = {
                        saver.save({
                            withContext(Dispatchers.IO) { InvocationStore.clear(context) }
                            true
                        }) { ok ->
                            if (ok) records = emptyList()
                        }
                    }) { Text("Clear") }
                }
            )
        }
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            if (records.isEmpty()) {
                item {
                    Text(
                        "No invocations yet. Each time a trigger starts the agent, the run appears here with its prompt and result.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 8.dp)
                    )
                }
            }
            items(records, key = { it.id }) { rec ->
                Card(
                    modifier = Modifier.fillMaxWidth().clickable { selected = rec },
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                ) {
                    Column(modifier = Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                            Text(rec.ruleName, style = MaterialTheme.typography.titleSmall)
                            Text(
                                rec.status,
                                style = MaterialTheme.typography.labelSmall,
                                color = when (rec.status) {
                                    InvocationRecord.STATUS_FAILED -> MaterialTheme.colorScheme.error
                                    InvocationRecord.STATUS_RUNNING -> MaterialTheme.colorScheme.primary
                                    else -> MaterialTheme.colorScheme.onSurfaceVariant
                                }
                            )
                        }
                        Text(
                            "${fmt.format(Date(rec.ts))} · ${TriggerSource.fromKey(rec.source)?.label ?: rec.source} · ${rec.sender}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Text(rec.eventPreview.ifBlank { rec.prompt.take(80) }, style = MaterialTheme.typography.bodySmall, maxLines = 2)
                    }
                }
            }
        }
    }
}

@Composable
private fun Field(label: String, value: String) {
    Column {
        Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyMedium)
    }
}
