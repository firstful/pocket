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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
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
import com.sutliff.pocket.triggers.TriggerRule
import com.sutliff.pocket.triggers.TriggerSource
import com.sutliff.pocket.triggers.TriggerStore
import com.sutliff.pocket.ui.rememberAppScopedSaver
import kotlinx.coroutines.launch

/**
 * Trigger rules list: the entry point for add/edit.
 *
 * Every rule is a row (tap to edit, switch to enable/disable, delete from the
 * editor). Rules are persisted immediately on change so a receiver reading
 * DataStore always sees the latest state, with no "save" to forget; if that
 * write fails the screen shows a visible not-persisted error instead of
 * silently reverting later.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TriggersScreen(
    onNavigateBack: () -> Unit,
    onAddRule: (TriggerSource) -> Unit,
    onEditRule: (String) -> Unit
) {
    val context = appContext()
    val scope = rememberCoroutineScope()
    val saver = rememberAppScopedSaver()
    var rules by remember { mutableStateOf<List<TriggerRule>>(emptyList()) }
    var loaded by remember { mutableStateOf(false) }
    var addMenuOpen by remember { mutableStateOf(false) }
    var saveError by remember { mutableStateOf<String?>(null) }

    fun reload() {
        scope.launch {
            rules = TriggerStore.load(context)
            loaded = true
        }
    }
    LaunchedEffect(Unit) { reload() }

    fun persist(newRules: List<TriggerRule>) {
        rules = newRules
        // App-lifetime scope (task 108): the write survives leaving this
        // screen (reload stays composition-scoped — cancelling a stale read
        // is correct); the banner update is delivered on main only while
        // this composition is alive.
        saver.save({ TriggerStore.save(context, newRules) }) { ok ->
            saveError = if (ok) null
            else "Trigger changes could not be saved — the list shows the intended state, but DataStore write failed. Free device storage and toggle a rule again to retry."
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Triggers") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Back")
                    }
                }
            )
        },
        floatingActionButton = {
            Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (addMenuOpen) {
                    TriggerSource.entries.forEach { src ->
                        FloatingActionButton(onClick = { addMenuOpen = false; onAddRule(src) }) {
                            Text(src.label)
                        }
                    }
                }
                FloatingActionButton(onClick = { addMenuOpen = !addMenuOpen }) {
                    Icon(Icons.Default.Add, contentDescription = "Add trigger")
                }
            }
        }
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            item {
                Text(
                    "Triggers decide what Pocket is allowed to react to. A rule matches an inbound event (notification, SMS, call) by sender and body regex, then asks the agent with the prompt template. {sender} and {body} are filled in at fire time.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 8.dp)
                )
            }
            if (loaded && rules.isEmpty()) {
                item {
                    Text(
                        "No rules. Nothing will fire until you add one.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
            val saveMessage = saveError
            if (saveMessage != null) {
                item {
                    Text(
                        saveMessage,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                        modifier = Modifier.padding(vertical = 4.dp)
                    )
                }
            }
            items(rules, key = { it.id }) { rule ->
                val source = TriggerSource.fromKey(rule.source)
                Card(
                    modifier = Modifier.fillMaxWidth().clickable { onEditRule(rule.id) },
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(rule.name, style = MaterialTheme.typography.titleSmall)
                            Text(
                                "${source?.label ?: rule.source} · sender ${rule.senderPattern.take(24)} · body ${rule.bodyPattern.take(24)}",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                        Switch(
                            checked = rule.enabled,
                            onCheckedChange = { on ->
                                persist(rules.map { if (it.id == rule.id) it.copy(enabled = on) else it })
                            }
                        )
                    }
                }
            }
            item {
                TextButton(
                    onClick = {
                        // Restores the safe built-ins; useful after deleting everything.
                        persist(TriggerStore.defaultRules())
                    },
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Restore default rules") }
            }
        }
    }
}
