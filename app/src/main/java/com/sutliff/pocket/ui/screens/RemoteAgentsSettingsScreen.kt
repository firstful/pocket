package com.sutliff.pocket.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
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
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.data.RemoteAgent
import com.sutliff.pocket.datastore.BuiltinHermes
import com.sutliff.pocket.datastore.getRemoteAgents
import com.sutliff.pocket.datastore.saveRemoteAgents
import com.sutliff.pocket.ui.rememberAppScopedSaver

/** Remote (OpenAI-shaped) agent backends exposed to the primary agent as tools. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RemoteAgentsSettingsScreen(onNavigateBack: () -> Unit) {
    val context = appContext()
    val saver = rememberAppScopedSaver()
    var remoteAgents by remember { mutableStateOf<List<RemoteAgent>>(emptyList()) }
    var saveError by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(context) { remoteAgents = getRemoteAgents(context) }

    fun persist(list: List<RemoteAgent>) {
        remoteAgents = list
        // App-lifetime scope so navigating away mid-write cannot cancel
        // persistence (task 108); result delivered on main only while alive.
        saver.save({ saveRemoteAgents(context, list) }) { ok ->
            saveError = if (ok) null
            else "Remote agent changes could not be saved — the list shows the intended state, but the DataStore write failed. Free device storage and edit a field again to retry."
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Remote agents") },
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
                "OpenAI-shaped backends (e.g. Hermes /v1/responses). Enabled remotes are callable by the primary agent as tools remote_<name>. Use @rook to delegate to the 'rook'/'hermes' entry. No secret is baked into the APK — the API key lives only on this device.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            saveError?.let { msg ->
                Text(msg, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            if (remoteAgents.isEmpty()) {
                Text(
                    "No remotes configured. Add the built-in Hermes defaults below, or fill in your own backend. Built-in defaults: http://hermes-gateway.homelab.internal:8642, model hermes-agent (API key still must be entered).",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                OutlinedButton(
                    onClick = { persist(listOf(BuiltinHermes.copy(apiKey = ""))) },
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Add built-in Hermes defaults") }
            }
            remoteAgents.forEachIndexed { idx, agent ->
                RemoteAgentEditor(
                    agent = agent,
                    onChange = { updated ->
                        val list = remoteAgents.toMutableList()
                        list[idx] = updated
                        persist(list)
                    },
                    onRemove = {
                        val list = remoteAgents.toMutableList()
                        list.removeAt(idx)
                        persist(list)
                    }
                )
            }
            if (remoteAgents.isNotEmpty()) {
                OutlinedButton(
                    onClick = {
                        persist(remoteAgents + RemoteAgent(
                            name = "agent${remoteAgents.size + 1}",
                            baseUrl = "",
                            endpoint = "responses",
                            model = "",
                            apiKey = "",
                            enabled = true
                        ))
                    },
                    modifier = Modifier.fillMaxWidth()
                ) { Text("Add remote agent") }
            }
        }
    }
}

@Composable
private fun RemoteAgentEditor(
    agent: RemoteAgent,
    onChange: (RemoteAgent) -> Unit,
    onRemove: () -> Unit
) {
    var showKey by remember { mutableStateOf(false) }
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("remote_${agent.name.ifBlank { "?" }}", style = MaterialTheme.typography.titleSmall)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Enabled")
                    Switch(checked = agent.enabled, onCheckedChange = { onChange(agent.copy(enabled = it)) })
                    Spacer(Modifier.width(8.dp))
                    TextButton(onClick = onRemove) { Text("Remove") }
                }
            }
            OutlinedTextField(
                value = agent.name,
                onValueChange = { onChange(agent.copy(name = it)) },
                label = { Text("Name") },
                placeholder = { Text("rook / hermes / openclaw") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = agent.baseUrl,
                onValueChange = { onChange(agent.copy(baseUrl = it)) },
                label = { Text("Base URL") },
                placeholder = { Text("http://hermes-gateway.homelab.internal:8642") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = agent.endpoint,
                onValueChange = { onChange(agent.copy(endpoint = it)) },
                label = { Text("Endpoint (responses | chat_completions)") },
                placeholder = { Text("responses") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = agent.model,
                onValueChange = { onChange(agent.copy(model = it)) },
                label = { Text("Model") },
                placeholder = { Text("hermes-agent") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = agent.apiKey,
                onValueChange = { onChange(agent.copy(apiKey = it)) },
                label = { Text("API Key (stored on-device only)") },
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                trailingIcon = {
                    IconButton(onClick = { showKey = !showKey }) {
                        Icon(
                            if (showKey) Icons.Default.VisibilityOff else Icons.Default.Visibility,
                            contentDescription = if (showKey) "Hide" else "Show"
                        )
                    }
                }
            )
        }
    }
}
