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
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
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
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.data.InferenceConfig
import com.sutliff.pocket.datastore.readConfig
import com.sutliff.pocket.datastore.saveInferenceConfig
import com.sutliff.pocket.ui.rememberAppScopedSaver

/** Inference server, generation knobs, system prompt, appearance. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun InferenceSettingsScreen(onNavigateBack: () -> Unit) {
    val context = appContext()
    val saver = rememberAppScopedSaver()
    var config by remember { mutableStateOf(InferenceConfig()) }
    var showApiKey by remember { mutableStateOf(false) }
    var saveError by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(context) { config = readConfig(context) }
    fun save() {
        val snapshot = config
        // App-lifetime scope: leaving this screen mid-write must not cancel
        // persistence (task 108); the banner update is delivered on main only
        // while this composition is alive.
        saver.save({ saveInferenceConfig(context, snapshot) }) { ok ->
            saveError = if (ok) null
            else "Inference settings could not be saved — the fields show the intended state, but the DataStore write failed. Free device storage and edit a field again to retry."
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Inference") },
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
            saveError?.let { msg ->
                Text(msg, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }
            Text("Inference server", style = MaterialTheme.typography.titleMedium)
            OutlinedTextField(
                value = config.baseUrl,
                onValueChange = { config = config.copy(baseUrl = it); save() },
                label = { Text("Base URL") },
                placeholder = { Text("http://llm.homelab.internal/v1") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = config.apiKey,
                onValueChange = { config = config.copy(apiKey = it); save() },
                label = { Text("API Key") },
                visualTransformation = if (showApiKey) androidx.compose.ui.text.input.VisualTransformation.None else PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                trailingIcon = {
                    IconButton(onClick = { showApiKey = !showApiKey }) {
                        Icon(
                            if (showApiKey) Icons.Default.VisibilityOff else Icons.Default.Visibility,
                            contentDescription = if (showApiKey) "Hide" else "Show"
                        )
                    }
                }
            )
            OutlinedTextField(
                value = config.model,
                onValueChange = { config = config.copy(model = it); save() },
                label = { Text("Model") },
                placeholder = { Text("auto") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )

            Text("Generation", style = MaterialTheme.typography.titleMedium)
            OutlinedTextField(
                value = config.temperature.toString(),
                onValueChange = { it.toFloatOrNull()?.let { t -> config = config.copy(temperature = t); save() } },
                label = { Text("Temperature") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = config.maxTokens.toString(),
                onValueChange = { it.toIntOrNull()?.let { t -> config = config.copy(maxTokens = t); save() } },
                label = { Text("Max Tokens") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = config.systemPrompt,
                onValueChange = { config = config.copy(systemPrompt = it); save() },
                label = { Text("System Prompt") },
                modifier = Modifier.fillMaxWidth(),
                minLines = 3,
                maxLines = 6
            )

            Text("Behaviour", style = MaterialTheme.typography.titleMedium)
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Stream responses")
                Switch(checked = config.stream, onCheckedChange = { config = config.copy(stream = it); save() })
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("Appearance")
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    listOf("System", "Dark", "Light").forEachIndexed { idx, label ->
                        FilterChip(
                            selected = config.darkMode == idx,
                            onClick = { config = config.copy(darkMode = idx); save() },
                            label = { Text(label) }
                        )
                    }
                }
            }

            Button(onClick = { save(); onNavigateBack() }, modifier = Modifier.fillMaxWidth()) { Text("Save") }
        }
    }
}
