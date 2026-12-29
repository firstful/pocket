package com.sutliff.pocket.triggers

import android.content.Context
import android.util.Log
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.sutliff.pocket.datastore.dataStore
import kotlinx.coroutines.flow.first
import kotlinx.serialization.Serializable
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/**
 * One user-visible automation rule for an inbound event.
 *
 * [source] is WHAT arrives, [filter] narrows it, [promptTemplate] decides what
 * the agent is asked to do. {sender} and {body} are substituted at fire time.
 *
 * Stored as JSON in DataStore (same pattern as RemoteAgent), so adding fields
 * later is backward compatible via ignoreUnknownKeys + defaults.
 */
@Serializable
data class TriggerRule(
    val id: String,
    val name: String,
    /** TriggerSource.key: notification | sms | call */
    val source: String = TriggerSource.NOTIFICATION.key,
    /** Regex applied to the sender (package name, phone number, ...). */
    val senderPattern: String = ".*",
    /** Regex applied to the body/message text. */
    val bodyPattern: String = ".*",
    val promptTemplate: String = "From {sender}: {body}",
    val enabled: Boolean = true
) {
    fun matches(sender: String, body: String): Boolean = try {
        sender.matches(Regex(senderPattern, RegexOption.IGNORE_CASE)) &&
            body.matches(Regex(bodyPattern, RegexOption.IGNORE_CASE))
    } catch (_: Exception) {
        // An invalid user regex must never crash a receiver; treat as no match.
        false
    }

    fun renderPrompt(sender: String, body: String): String =
        promptTemplate.replace("{sender}", sender).replace("{body}", body)

    /** Compile-time validation for the editor UI. Empty list = valid. */
    fun validationErrors(): List<String> = buildList {
        if (name.isBlank()) add("Name is required")
        if (TriggerSource.fromKey(source) == null) add("Unknown source")
        for ((label, pattern) in listOf("Sender pattern" to senderPattern, "Body pattern" to bodyPattern)) {
            try {
                Regex(pattern)
            } catch (e: Exception) {
                add("$label is not a valid regex: ${e.message?.substringBefore('\n')}")
            }
        }
        if (promptTemplate.isBlank()) add("Prompt template is required")
    }
}

/** What can fire a trigger. Adding a source = one enum entry + one receiver. */
enum class TriggerSource(val key: String, val label: String, val senderHint: String) {
    NOTIFICATION("notification", "Notification", "com.example.chat (package name)"),
    SMS("sms", "SMS", "+15551234567 or .* for anyone"),
    CALL("call", "Phone call", "+15551234567 or .* for anyone");

    companion object {
        fun fromKey(key: String): TriggerSource? = entries.firstOrNull { it.key == key }
    }
}

/**
 * Persistence + matching for [TriggerRule].
 *
 * Defaults: an empty rule list means ONLY the built-in command token fires the
 * notification path (the historical safe behaviour) and nothing fires for SMS
 * or calls beyond the legacy keyword rule. Defaults only apply when no rules
 * of any kind have been saved, so a user who deletes every SMS rule really
 * disables SMS automation instead of silently getting the default back.
 * A corrupt/undecodable stored value instead fails closed (empty list +
 * Log.w): defaults must never resurrect rules the user deleted.
 */
object TriggerStore {
    private const val TAG = "TriggerStore"
    private val KEY = stringPreferencesKey("trigger_rules")
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    fun defaultRules(): List<TriggerRule> = listOf(
        TriggerRule(
            id = "default-notification",
            name = "Notification command token",
            source = TriggerSource.NOTIFICATION.key,
            // The token is what makes a notification an explicit command.
            bodyPattern = "(?i)(^|\\s)(@pocket|/pocket|!pocket|!agent)\\b.*",
            promptTemplate = "Notification from {sender}: {body}\n\nProcess this notification and take appropriate action."
        ),
        TriggerRule(
            id = "default-sms",
            name = "SMS keyword",
            source = TriggerSource.SMS.key,
            bodyPattern = "(?i).*(agent|run|exec).*",
            promptTemplate = "SMS from {sender}: {body}\n\nProcess this message and take appropriate action."
        ),
        TriggerRule(
            id = "default-call",
            name = "Any incoming call",
            source = TriggerSource.CALL.key,
            promptTemplate = "Incoming phone call from {sender}. Decide whether to answer, decline, or take a message."
        )
    )

    suspend fun load(context: Context): List<TriggerRule> {
        return try {
            val raw = context.dataStore.data.first()[KEY] ?: return defaultRules()
            json.decodeFromString<List<TriggerRule>>(raw)
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.w(TAG, "corrupt trigger rules; failing closed with no rules", e)
            emptyList()
        }
    }

    // Fail-soft (tasks 105/106): TriggersScreen/TriggerEditScreen call this from
    // scope.launch, so a DataStore IO failure (disk full) must be logged, not
    // crash the UI. Returns false on failure so both screens can show visible
    // persistence-failure feedback instead of silently reverting later (the
    // editor navigates back only on success). CancellationException still
    // propagates (structured-concurrency contract).
    suspend fun save(context: Context, rules: List<TriggerRule>): Boolean {
        return try {
            context.dataStore.edit { prefs -> prefs[KEY] = json.encodeToString(rules) }
            true
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            Log.w(TAG, "trigger rules save failed; rules not persisted", e)
            false
        }
    }

    /** First enabled rule of [source] that matches, in list order. */
    suspend fun firstMatch(context: Context, source: TriggerSource, sender: String, body: String): TriggerRule? =
        load(context).firstOrNull { it.enabled && it.source == source.key && it.matches(sender, body) }

    fun newRule(source: TriggerSource, existing: List<TriggerRule>): TriggerRule =
        TriggerRule(
            id = "rule-${System.currentTimeMillis()}",
            name = "New ${source.label.lowercase()} rule",
            source = source.key
        )
}
