package com.sutliff.pocket.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.triggers.TriggerRule
import com.sutliff.pocket.triggers.TriggerSource
import com.sutliff.pocket.triggers.TriggerStore
import com.sutliff.pocket.ui.rememberAppScopedSaver

/**
 * Add/edit one trigger rule.
 *
 * [ruleId] null = add a new rule of [newSource]; otherwise edit the saved rule.
 * Persists on Save (and on Delete) and navigates back only when that write
 * succeeded; a failed write keeps the editor open with a visible error so the
 * user's input is not silently lost.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TriggerEditScreen(
    ruleId: String?,
    newSource: TriggerSource?,
    onNavigateBack: () -> Unit
) {
    val context = appContext()
    val saver = rememberAppScopedSaver()
    var rule by remember { mutableStateOf<TriggerRule?>(null) }
    var confirmDelete by remember { mutableStateOf(false) }
    var saveError by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(ruleId) {
        val rules = TriggerStore.load(context)
        rule = rules.firstOrNull { it.id == ruleId }
            ?: TriggerStore.newRule(newSource ?: TriggerSource.NOTIFICATION, rules)
    }

    val current = rule ?: return
    val errors = current.validationErrors()

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(if (ruleId == null) "New trigger" else "Edit trigger") },
                navigationIcon = {
                    IconButton(onClick = onNavigateBack) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "Back")
                    }
                },
                actions = {
                    if (ruleId != null) {
                        TextButton(onClick = { confirmDelete = true }) { Text("Delete") }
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
            OutlinedTextField(
                value = current.name,
                onValueChange = { rule = current.copy(name = it) },
                label = { Text("Name") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )

            Text("Source", style = MaterialTheme.typography.titleSmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TriggerSource.entries.forEach { src ->
                    FilterChip(
                        selected = current.source == src.key,
                        onClick = { rule = current.copy(source = src.key) },
                        label = { Text(src.label) }
                    )
                }
            }

            OutlinedTextField(
                value = current.senderPattern,
                onValueChange = { rule = current.copy(senderPattern = it) },
                label = { Text("Sender pattern (regex)") },
                placeholder = { Text(TriggerSource.fromKey(current.source)?.senderHint ?: ".*") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )

            OutlinedTextField(
                value = current.bodyPattern,
                onValueChange = { rule = current.copy(bodyPattern = it) },
                label = { Text("Body pattern (regex)") },
                placeholder = { Text("(?i).*keyword.*") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )

            OutlinedTextField(
                value = current.promptTemplate,
                onValueChange = { rule = current.copy(promptTemplate = it) },
                label = { Text("Prompt template") },
                modifier = Modifier.fillMaxWidth(),
                minLines = 3,
                maxLines = 8,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text)
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                AssistChip(onClick = { rule = current.copy(promptTemplate = current.promptTemplate + " {sender}") }, label = { Text("{sender}") })
                AssistChip(onClick = { rule = current.copy(promptTemplate = current.promptTemplate + " {body}") }, label = { Text("{body}") })
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("Enabled")
                Switch(checked = current.enabled, onCheckedChange = { rule = current.copy(enabled = it) })
            }

            if (errors.isNotEmpty()) {
                Text(
                    errors.joinToString("\n"),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error
                )
            }

            saveError?.let { msg ->
                Text(
                    msg,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error
                )
            }

            Button(
                onClick = {
                    // App-lifetime scope (task 108): the write must survive
                    // leaving this editor, and navigate-back only runs while
                    // the composition is still alive so a late success cannot
                    // pop a wrong backstack entry.
                    saver.save({
                        val rules = TriggerStore.load(context)
                        val updated = if (ruleId == null) rules + current
                        else rules.map { if (it.id == current.id) current else it }
                        TriggerStore.save(context, updated)
                    }) { ok ->
                        if (ok) onNavigateBack()
                        else saveError = "Could not save the trigger rule — it is not persisted. Fix device storage and try again."
                    }
                },
                enabled = errors.isEmpty(),
                modifier = Modifier.fillMaxWidth()
            ) { Text("Save") }

            OutlinedButton(onClick = onNavigateBack, modifier = Modifier.fillMaxWidth()) { Text("Cancel") }
        }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("Delete trigger?") },
            text = { Text("\"${current.name}\" will stop matching immediately.") },
            confirmButton = {
                TextButton(onClick = {
                    confirmDelete = false
                    // App-lifetime scope (task 108), see the Save button note.
                    saver.save({ TriggerStore.save(context, TriggerStore.load(context).filterNot { it.id == current.id }) }) { ok ->
                        if (ok) onNavigateBack()
                        else saveError = "Could not delete the trigger rule — it is still saved. Fix device storage and try again."
                    }
                }) { Text("Delete") }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = false }) { Text("Cancel") }
            }
        )
    }
}
