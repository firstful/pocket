package com.sutliff.pocket.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.sutliff.pocket.AgentApp
import com.sutliff.pocket.appContext
import com.sutliff.pocket.datastore.SeedConfig
import com.sutliff.pocket.datastore.applyImportedConfig
import com.sutliff.pocket.network.ConfigImportClient
import com.sutliff.pocket.network.ConfigImportResult
import com.sutliff.pocket.network.InsecureConfigUrlException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json

/**
 * Fetch configuration from a passphrase-protected HTTPS endpoint.
 *
 * The passphrase lives ONLY in in-memory Compose state — never in
 * SavedStateHandle, logcat, crash reports, or telemetry. It is cleared
 * immediately after every attempt while the screen is still composed;
 * after disposal the (orphaned) state writes are dropped instead.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ConfigImportSettingsScreen(onNavigateBack: () -> Unit) {
    val context = appContext()
    // Task 113: the import dispatch lives on the app-lifetime scope below, so
    // leaving the composition must not cancel it. This flag only gates the
    // UI-state writes (notice/passphrase-clear/busy) after disposal -- the
    // AppScopedSaver pattern (task 108); the import itself always completes.
    val importAlive = remember { mutableStateOf(true) }
    DisposableEffect(Unit) {
        onDispose { importAlive.value = false }
    }
    var importUrl by remember { mutableStateOf("https://pocket-cfg.homelab.internal/config") }
    var importPassphrase by remember { mutableStateOf("") }
    var importShowPassphrase by remember { mutableStateOf(false) }
    var importNotice by remember { mutableStateOf<String?>(null) }
    var importBusy by remember { mutableStateOf(false) }

    fun runConfigImport() {
        if (importBusy) return
        val url = importUrl
        val phrase = importPassphrase
        importBusy = true
        importNotice = null
        // Task 113: dispatch on the app-lifetime scope (task-108 precedent),
        // not the composition scope: back-press/rotation mid-import must not
        // cancel fetch+applyImportedConfig halfway (some config blocks saved,
        // IMPORTED_VERSION_KEY written last never lands = silent partial
        // apply). The work below always runs to completion; only the
        // UI-state writes are dropped after disposal. Task-76 CancellationException
        // rethrows inside are kept (they guard any other cancellation source).
        AgentApp.appScope.launch {
            try {
                val notice = withContext(Dispatchers.IO) {
                    try {
                        when (val result = ConfigImportClient.fetchConfig(url, phrase)) {
                            is ConfigImportResult.Success -> {
                                try {
                                    val seed = Json { ignoreUnknownKeys = true }
                                        .decodeFromString<SeedConfig>(result.configJson)
                                    val applied = applyImportedConfig(context, seed)
                                    if (applied) "Config imported successfully."
                                    else "Config already up to date (same version)."
                                } catch (e: kotlinx.coroutines.CancellationException) {
                                    throw e
                                } catch (e: Exception) {
                                    "Import failed: invalid config payload (${e.message ?: "unknown"})."
                                }
                            }
                            ConfigImportResult.WrongPassphrase -> "Incorrect passphrase."
                            ConfigImportResult.RateLimited -> "Too many attempts — please wait and try again."
                            is ConfigImportResult.NetworkError -> "Network error: ${result.error.message ?: "unknown"}"
                            ConfigImportResult.InvalidResponse -> "The endpoint returned an invalid response."
                        }
                    } catch (e: InsecureConfigUrlException) {
                        "Import blocked: ${e.message}"
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        "Import failed: ${e.message ?: "unknown error"}"
                    }
                }
                withContext(Dispatchers.Main) {
                    if (importAlive.value) importNotice = notice
                }
            } finally {
                withContext(NonCancellable + Dispatchers.Main) {
                    if (importAlive.value) {
                        importPassphrase = ""
                        importBusy = false
                    }
                }
            }
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Config import") },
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
                "Fetch configuration from an HTTPS endpoint with a passphrase. The passphrase is sent only in the request body and is cleared immediately after the attempt.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            OutlinedTextField(
                value = importUrl,
                onValueChange = { importUrl = it },
                label = { Text("Config URL (HTTPS only)") },
                placeholder = { Text("https://pocket-cfg.homelab.internal/config") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            OutlinedTextField(
                value = importPassphrase,
                onValueChange = { importPassphrase = it },
                label = { Text("Passphrase") },
                visualTransformation = if (importShowPassphrase) VisualTransformation.None else PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                trailingIcon = {
                    IconButton(onClick = { importShowPassphrase = !importShowPassphrase }) {
                        Icon(
                            if (importShowPassphrase) Icons.Default.VisibilityOff else Icons.Default.Visibility,
                            contentDescription = if (importShowPassphrase) "Hide" else "Show"
                        )
                    }
                }
            )
            Button(
                onClick = { runConfigImport() },
                enabled = !importBusy && importPassphrase.isNotEmpty(),
                modifier = Modifier.fillMaxWidth()
            ) { Text(if (importBusy) "Importing…" else "Import config") }
            importNotice?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
        }
    }
}
