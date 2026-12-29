package com.sutliff.pocket.datastore

import android.content.Context
import android.util.Log
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import com.sutliff.pocket.data.InferenceConfig
import com.sutliff.pocket.data.TelemetryConfig
import com.sutliff.pocket.data.PermissionOptIns
import com.sutliff.pocket.data.RemoteAgent
import com.sutliff.pocket.crypto.KeystoreWrap

val Context.dataStore by preferencesDataStore(name = "agent_config")

private const val TAG = "DataStoreHelper"

private val INFERENCE_CONFIG_KEY = stringPreferencesKey("inference_config")
private val REMOTE_AGENTS_KEY = stringPreferencesKey("remote_agents")
private val TELEMETRY_CONFIG_KEY = stringPreferencesKey("telemetry_config")
private val PERMISSION_OPT_INS_KEY = stringPreferencesKey("permission_opt_ins")

suspend fun saveInferenceConfig(context: Context, config: InferenceConfig) {
    // Wrap the secret before it is serialized to DataStore. KeystoreWrap is
    // idempotent (already-wrapped values pass through) so a save of a value
    // that came from a read can never double-wrap it.
    val toPersist = config.copy(apiKey = KeystoreWrap.wrap(config.apiKey))
    val json = Json { ignoreUnknownKeys = true }
    val jsonString = json.encodeToString(InferenceConfig.serializer(), toPersist)
    context.dataStore.edit { prefs ->
        prefs[INFERENCE_CONFIG_KEY] = jsonString
    }
}

suspend fun getInferenceConfig(context: Context): Flow<InferenceConfig> {
    return context.dataStore.data.map { prefs ->
        val jsonString = prefs[INFERENCE_CONFIG_KEY] ?: ""
        if (jsonString.isEmpty()) {
            InferenceConfig()
        } else {
            val decoded = try {
                Json { ignoreUnknownKeys = true }
                    .decodeFromString(InferenceConfig.serializer(), jsonString)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.w(TAG, "corrupt inference config; falling back to defaults", e)
                return@map InferenceConfig()
            }
            // Unwrap before any consumer uses the key for auth. Legacy
            // plaintext (no enc:v1: prefix) is returned unchanged. An
            // invalidated Keystore key must not brick launch/settings/triggers:
            // clear just the apiKey and keep the rest of the config.
            val apiKey = try {
                KeystoreWrap.unwrap(decoded.apiKey)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.w(TAG, "inference apiKey unwrap failed; keeping config with empty apiKey", e)
                ""
            }
            decoded.copy(apiKey = apiKey)
        }
    }
}

suspend fun readConfig(context: Context): InferenceConfig {
    return try {
        getInferenceConfig(context).first()
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "inference config DataStore read failed; falling back to defaults", e)
        InferenceConfig()
    }
}

private val CURRENT_SESSION_ID_KEY = stringPreferencesKey("current_session_id")

/** Last active session id, persisted so the app can resume it across restarts. */
suspend fun getCurrentSessionId(context: Context): String? {
    return try {
        context.dataStore.data.first()[CURRENT_SESSION_ID_KEY]
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "current session id DataStore read failed; falling back to null", e)
        null
    }
}

suspend fun setCurrentSessionId(context: Context, sessionId: String) {
    context.dataStore.edit { prefs ->
        prefs[CURRENT_SESSION_ID_KEY] = sessionId
    }
}

// ── Remote agents (generic registry) ──────────────────────────────────────────

/** Built-in fallback for @rook / rook and hermes lookups when nothing is configured. */
val BuiltinHermes = RemoteAgent(
    name = "rook",
    baseUrl = "http://hermes-gateway.homelab.internal:8642",
    endpoint = "responses",
    model = "hermes-agent",
    apiKey = "", // No secret in APK — user enters it in Settings.
    enabled = true
)

suspend fun getRemoteAgents(context: Context): List<RemoteAgent> {
    val jsonString = try {
        context.dataStore.data.first()[REMOTE_AGENTS_KEY]
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "remote agents DataStore read failed; falling back to empty registry", e)
        return emptyList()
    } ?: return emptyList()
    val decoded = try {
        Json { ignoreUnknownKeys = true }
            .decodeFromString<List<RemoteAgent>>(jsonString)
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "corrupt remote agents config; falling back to empty registry", e)
        return emptyList()
    }
    // Unwrap each stored secret; legacy plaintext passes through unchanged.
    // One invalidated Keystore key must not wipe the whole registry: clear
    // only that agent's apiKey and preserve the others.
    return decoded.map { agent ->
        try {
            agent.copy(apiKey = KeystoreWrap.unwrap(agent.apiKey))
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.w(TAG, "remote agent '${agent.name}' apiKey unwrap failed; keeping agent with empty apiKey", e)
            agent.copy(apiKey = "")
        }
    }
}

/** Enabled remotes, in the order they were saved. */
suspend fun getEnabledRemoteAgents(context: Context): List<RemoteAgent> =
    getRemoteAgents(context).filter { it.enabled }

/**
 * Resolve a registry entry by alias (case-insensitive).
 * Returns the first configured entry whose name matches [alias], else null.
 */
suspend fun resolveRemoteAgent(context: Context, alias: String): RemoteAgent? {
    val agents = getRemoteAgents(context)
    return agents.firstOrNull { it.name.equals(alias, ignoreCase = true) }
        ?: when (alias.lowercase()) {
            "rook", "hermes" -> BuiltinHermes
            else -> null
        }
}

suspend fun saveRemoteAgents(context: Context, agents: List<RemoteAgent>) {
    // Wrap each agent secret before serialization. Idempotent for values that
    // are already wrapped (e.g. an agent read from a prior getRemoteAgents).
    val toPersist = agents.map { it.copy(apiKey = KeystoreWrap.wrap(it.apiKey)) }
    val jsonString = Json { ignoreUnknownKeys = true; encodeDefaults = true }
        .encodeToString(toPersist)
    context.dataStore.edit { prefs ->
        prefs[REMOTE_AGENTS_KEY] = jsonString
    }
}

// ── Telemetry config ──────────────────────────────────────────────────────────

suspend fun getTelemetryConfig(context: Context): TelemetryConfig {
    val jsonString = try {
        context.dataStore.data.first()[TELEMETRY_CONFIG_KEY]
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "telemetry config DataStore read failed; falling back to defaults", e)
        return TelemetryConfig()
    } ?: return TelemetryConfig()
    return try {
        Json { ignoreUnknownKeys = true }
            .decodeFromString<TelemetryConfig>(jsonString)
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "corrupt telemetry config; falling back to defaults", e)
        TelemetryConfig()
    }
}

suspend fun saveTelemetryConfig(context: Context, config: TelemetryConfig) {
    val jsonString = Json { ignoreUnknownKeys = true; encodeDefaults = true }
        .encodeToString(config)
    context.dataStore.edit { prefs ->
        prefs[TELEMETRY_CONFIG_KEY] = jsonString
    }
}

// ── Permission opt-ins ────────────────────────────────────────────────────────

suspend fun getPermissionOptIns(context: Context): PermissionOptIns {
    val jsonString = try {
        context.dataStore.data.first()[PERMISSION_OPT_INS_KEY]
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "permission opt-ins DataStore read failed; falling back to defaults", e)
        return PermissionOptIns()
    } ?: return PermissionOptIns()
    return try {
        Json { ignoreUnknownKeys = true }
            .decodeFromString<PermissionOptIns>(jsonString)
    } catch (e: kotlinx.coroutines.CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "corrupt permission opt-ins; falling back to defaults", e)
        PermissionOptIns()
    }
}

suspend fun savePermissionOptIns(context: Context, optIns: PermissionOptIns) {
    val jsonString = Json { ignoreUnknownKeys = true; encodeDefaults = true }
        .encodeToString(optIns)
    context.dataStore.edit { prefs ->
        prefs[PERMISSION_OPT_INS_KEY] = jsonString
    }
}