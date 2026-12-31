package com.sutliff.pocket.agent

import android.content.Context
import android.util.Log
import com.sutliff.pocket.data.*
import com.sutliff.pocket.datastore.BuiltinHermes
import com.sutliff.pocket.datastore.getEnabledRemoteAgents
import com.sutliff.pocket.datastore.getPermissionOptIns
import com.sutliff.pocket.datastore.resolveRemoteAgent
import com.sutliff.pocket.network.InferenceClient
import com.sutliff.pocket.network.RemoteAgentClient
import com.sutliff.pocket.permissions.NotificationOptIns
import com.sutliff.pocket.permissions.SmsPermissions
import com.sutliff.pocket.tools.AndroidToolRegistry
import com.sutliff.pocket.tools.AtomicFileWrite
import com.sutliff.pocket.tools.BoundedFileRead
import com.sutliff.pocket.tools.RemoteAgentTool
import com.sutliff.pocket.tools.StaleTempPolicy
import com.sutliff.pocket.tools.ToolContext
import com.sutliff.pocket.tools.ToolRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.*
import kotlinx.serialization.encodeToString
import kotlinx.serialization.decodeFromString
import java.io.File

sealed class AgentEvent {
    data class ContentDelta(val text: String) : AgentEvent()
    data class ToolCallStart(val toolCall: ToolCall) : AgentEvent()
    data class ToolCallResult(val toolCallId: String, val result: String) : AgentEvent()
    data class MessageComplete(val message: ChatMessage) : AgentEvent()
    data class Error(val message: String) : AgentEvent()
}

class AgentSessionManager(private val context: Context) {
    companion object {
        /** Cap for on-disk session JSON reads; oversized sessions are treated as corrupt (load returns null). */
        const val MAX_SESSION_BYTES: Long = 4L * 1024L * 1024L
    }

    private val json = Json { ignoreUnknownKeys = true }
    private val sessionsDir = File(context.filesDir, "sessions").apply { mkdirs() }

    private var currentSessionId: String = ""
    private var currentSessionMeta: ChatSession? = null
    private var currentMessages: MutableList<ChatMessage> = mutableListOf()
    private var currentConfig: InferenceConfig = InferenceConfig()

    // Session-store functions are suspend and run their file IO (bounded
    // read, trim+encode, atomic write, newest-N decode) on Dispatchers.IO so
    // Main/caller dispatchers never block on session persistence (110).
    suspend fun createSession(): ChatSession {
        val session = ChatSession(
            id = "session_${System.currentTimeMillis()}",
            title = "New Session"
        )
        saveSession(session)
        return session
    }

    suspend fun loadSession(sessionId: String): ChatSession? = withContext(Dispatchers.IO) {
        val file = File(sessionsDir, "$sessionId.json")
        if (!file.exists()) return@withContext null
        try {
            json.decodeFromString<ChatSession>(BoundedFileRead.readTextBounded(file, MAX_SESSION_BYTES))
        } catch (e: kotlinx.coroutines.CancellationException) {
            throw e
        } catch (e: Exception) {
            // Quarantine corrupt/oversized session so it is preserved for inspection and
            // does not remain a dead file that future reads keep tripping over.
            quarantineCorrupt(file)
            null
        }
    }

    suspend fun saveSession(session: ChatSession = ChatSession(id = currentSessionId, title = "Session", messages = currentMessages)) {
        withContext(Dispatchers.IO) {
            val file = File(sessionsDir, "${session.id}.json")
            try {
                val capped = SessionPolicy.trimToFit(session, json, MAX_SESSION_BYTES)
                // Atomic tmp+rename: a crash mid-write keeps the previous complete file.
                AtomicFileWrite.writeTextAtomic(file, json.encodeToString(capped))
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                // Best effort: keep the previous file rather than throwing into UI paths.
                Log.w("AgentSessionManager", "saveSession failed for ${session.id}", e)
            }
        }
    }

    private fun quarantineCorrupt(target: File) {
        try {
            if (!target.exists()) return
            val quarantined = File(target.parentFile, target.name + ".corrupt." + System.currentTimeMillis())
            if (target.renameTo(quarantined)) {
                Log.w("AgentSessionManager", "quarantined corrupt session ${target.name} -> ${quarantined.name}")
            } else {
                // Best effort: remove the corrupt/oversized file so future reads can recover.
                target.delete()
                Log.w("AgentSessionManager", "deleted corrupt session ${target.name} (quarantine rename failed)")
            }
            CorruptQuarantinePolicy.pruneCorruptSiblings(target)
        } catch (_: Exception) {
            // Best effort: never throw into UI/call paths.
        }
    }

    // Bounded listing: only the newest session files by mtime are decoded
    // per call (SessionPolicy.selectNewestByMtime), so resume/drawer cost
    // does not grow with the total number of retained sessions. Files
    // outside the window are never deleted and stay loadable by id.
    private suspend fun decodeListedSessions(): List<ChatSession> = withContext(Dispatchers.IO) {
        // Best-effort GC of AtomicFileWrite temps orphaned by process death (task 131);
        // stale (>1h) only, so concurrent-instance in-flight temps are never touched.
        StaleTempPolicy.pruneStaleTemps(sessionsDir)
        SessionPolicy.selectNewestByMtime(sessionsDir.listFiles())
            .mapNotNull { f ->
                try {
                    json.decodeFromString<ChatSession>(BoundedFileRead.readTextBounded(f, MAX_SESSION_BYTES))
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    quarantineCorrupt(f)
                    null
                }
            }
    }

    suspend fun listSessions(): List<ChatSession> {
        return decodeListedSessions()
            .filter { !it.archived }
            .sortedByDescending { it.updatedAt }
    }

    suspend fun listArchivedSessions(): List<ChatSession> {
        return decodeListedSessions()
            .filter { it.archived }
            .sortedByDescending { it.updatedAt }
    }

    suspend fun archiveSession(sessionId: String) {
        withContext(Dispatchers.IO) {
            val f = File(sessionsDir, "$sessionId.json")
            if (f.exists()) {
                try {
                    val session = json.decodeFromString<ChatSession>(BoundedFileRead.readTextBounded(f, MAX_SESSION_BYTES))
                    saveSession(session.copy(archived = true))
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    quarantineCorrupt(f)
                }
            }
        }
    }

    suspend fun unarchiveSession(sessionId: String) {
        withContext(Dispatchers.IO) {
            val f = File(sessionsDir, "$sessionId.json")
            if (f.exists()) {
                try {
                    val session = json.decodeFromString<ChatSession>(BoundedFileRead.readTextBounded(f, MAX_SESSION_BYTES))
                    saveSession(session.copy(archived = false))
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    quarantineCorrupt(f)
                }
            }
        }
    }

    suspend fun pinSession(sessionId: String) {
        withContext(Dispatchers.IO) {
            val f = File(sessionsDir, "$sessionId.json")
            if (f.exists()) {
                try {
                    val session = json.decodeFromString<ChatSession>(BoundedFileRead.readTextBounded(f, MAX_SESSION_BYTES))
                    saveSession(session.copy(pinned = true))
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    quarantineCorrupt(f)
                }
            }
        }
    }

    suspend fun unpinSession(sessionId: String) {
        withContext(Dispatchers.IO) {
            val f = File(sessionsDir, "$sessionId.json")
            if (f.exists()) {
                try {
                    val session = json.decodeFromString<ChatSession>(BoundedFileRead.readTextBounded(f, MAX_SESSION_BYTES))
                    saveSession(session.copy(pinned = false))
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    quarantineCorrupt(f)
                }
            }
        }
    }

    suspend fun deleteSession(sessionId: String) {
        withContext(Dispatchers.IO) {
            File(sessionsDir, "$sessionId.json").delete()
        }
    }

    /**
     * Runs one user turn against the gateway.
     *
     * @param onStatus optional observer for send-pipeline phases (SENDING / WAITING from the
     *   HTTP client; the UI derives STREAMING from the first ContentDelta). Invoked on the
     *   IO dispatcher — callers must hop to their own state holder safely.
     * @param onEvent stream of content/tool/message events for this turn.
     */
    suspend fun run(
        sessionId: String,
        userMessage: String,
        onStatus: (AgentStatus) -> Unit = {},
        onEvent: (AgentEvent) -> Unit
    ) {
        currentSessionId = sessionId
        val loaded = loadSession(sessionId)
        val meta = loaded ?: ChatSession(id = sessionId, title = "New Session")
        // Derive a human-readable title from the first user message (keeps createdAt intact).
        currentSessionMeta = if (
            userMessage.isNotBlank() &&
            (meta.title.isBlank() || meta.title == "New Session" || meta.title == "Session")
        ) {
            meta.copy(title = deriveTitle(userMessage))
        } else {
            meta
        }
        currentMessages = meta.messages.toMutableList()
        currentMessages.add(ChatMessage(role = "user", content = userMessage))

        // ── Opt-in state as system notes: SMS / location / notifications ──
        // Models explain the disabled-by-default behaviour instead of silently failing.
        val optIns = getPermissionOptIns(context)
        val notes = mutableListOf<String>()
        notes += SmsPermissions.systemPromptNote(context)
        notes += "Location tool is ${if (optIns.locationEnabled) "enabled" else "disabled"} by default. " +
            "Tell the user to enable it in Settings > Permissions if they ask for location tasks."
        notes += "Notification-listener triggers are ${if (optIns.notificationListenerEnabled && NotificationOptIns.isListenerEnabled(context)) "enabled" else "disabled"} by default. " +
            "When enabled, Pocket only acts on explicit command tokens (@pocket /pocket !pocket !agent), dedupes/rate-limits, runs one session at a time, and records activity in Settings > Permissions > Trigger activity. " +
            "If the user asks to act on notifications, instruct them to enable Notification access in Settings > Permissions (grants system Notification Listener access, which can read all app notifications)."
        val messagesForModel = listOf(ChatMessage(role = "system", content = notes.joinToString("\n"))) + currentMessages

        // ── Remote-agent route: @rook prefix → registry entry (rook/hermes) ──
        val trimmed = userMessage.trim()
        if (trimmed.startsWith("@rook", ignoreCase = true)) {
            val rookInput = trimmed.substring(5).trim().ifEmpty { "Hello" }
            val remote = resolveRemoteAgent(context, "rook")
            val client = if (remote != null) RemoteAgentClient(remote) else null
            if (client == null || remote == null) {
                onEvent(AgentEvent.Error("No remote agent 'rook' configured. Add one in Settings > Remote Agents (name + base URL + API key), or use the built-in Hermes defaults."))
                saveCurrentSession()
                onStatus(AgentStatus.IDLE)
                return
            }
            if (remote.apiKey.isEmpty()) {
                Log.w("PocketAgent", "remote 'rook' has empty apiKey — request will be unauthenticated")
            }
            val contentBuilder = StringBuilder()
            try {
                onStatus(AgentStatus.SENDING)
                client.streamResponses(rookInput, onPhase = onStatus).collect { delta ->
                    val appended = StreamContentPolicy.appendBounded(contentBuilder, delta)
                    if (appended.isNotEmpty()) onEvent(AgentEvent.ContentDelta(appended))
                }
                val finalMsg = ChatMessage(role = "assistant", content = contentBuilder.toString())
                currentMessages.add(finalMsg)
                onEvent(AgentEvent.MessageComplete(finalMsg))
                saveCurrentSession()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e("PocketAgent", "remote 'rook' stream error", e)
                onEvent(AgentEvent.Error(e.message ?: "Rook connection error"))
                // persist whatever we got
                if (contentBuilder.isNotEmpty()) {
                    val partial = ChatMessage(role = "assistant", content = contentBuilder.toString())
                    currentMessages.add(partial)
                    onEvent(AgentEvent.MessageComplete(partial))
                }
                saveCurrentSession()
            } finally {
                onStatus(AgentStatus.IDLE)
            }
            return
        }

        val config = currentConfig
        val toolRegistry: ToolRegistry = AndroidToolRegistry(ToolContext(context, context.filesDir.absolutePath ))
        // Expose every enabled remote as a tool (remote_<name>) appended to the built-ins.
        getEnabledRemoteAgents(context).forEach { remote ->
            toolRegistry.register(RemoteAgentTool(remote))
        }
        val client = InferenceClient(config)
        val tools = toolRegistry.getToolDefinitions()

        var rounds = 0
        val maxRounds = 10
        var contentBuilder = StringBuilder()
        // Wire list: never persisted, rebuilt each run() so it never leaks into session JSON.
        var wireMessages: List<ChatMessage> = messagesForModel

        try {
            while (rounds < maxRounds) {
                val stream = client.streamChat(wireMessages, tools, onPhase = onStatus)

                // Tool calls arrive as fragmented deltas (id+name first, then argument tails,
                // possibly with blank ids). Accumulate them per call, in arrival order, so the UI
                // and the persisted assistant message both see complete, valid JSON arguments.
                val toolCalls = LinkedHashMap<String, ToolCall>()
                var lastToolId: String? = null
                var autoIdCounter = 0

                contentBuilder = StringBuilder()
                var streamError: String? = null
                try {
                    stream.collect { chunk ->
                        try {
                            chunk.choices.firstOrNull()?.delta?.let { delta ->
                                delta.content?.let {
                                    val appended = StreamContentPolicy.appendBounded(contentBuilder, it)
                                    if (appended.isNotEmpty()) onEvent(AgentEvent.ContentDelta(appended))
                                }
                                delta.toolCalls?.forEach { fragment ->
                                    val explicitId = fragment.id
                                    val key = if (explicitId.isNotBlank()) {
                                        lastToolId = explicitId
                                        explicitId
                                    } else {
                                        lastToolId
                                            ?: "call_auto_${autoIdCounter++}".also { generated -> lastToolId = generated }
                                    }
                                    if (key !in toolCalls && toolCalls.size >= ToolCallPolicy.MAX_TOOL_CALLS) {
                                        return@forEach
                                    }
                                    val merged = ToolCallPolicy.mergeToolCall(toolCalls[key], fragment.copy(id = key))
                                    toolCalls[key] = merged
                                    onEvent(AgentEvent.ToolCallStart(merged))
                                }
                            }
                        } catch (e: kotlinx.coroutines.CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            Log.e("PocketAgent", "stream.collect inner error", e)
                            onEvent(AgentEvent.Error(e.message ?: "stream error"))
                        }
                    }
                } catch (e: kotlinx.coroutines.CancellationException) {
                    throw e
                } catch (e: Exception) {
                    Log.e("PocketAgent", "stream.collect outer error", e)
                    streamError = e.message ?: "connection error"
                    onEvent(AgentEvent.Error(streamError ?: "connection error"))
                }

                if (streamError != null) {
                    // Broken stream: persist whatever partial content arrived, but do NOT
                    // fake normal completion and do NOT execute possibly-partial tool calls.
                    val partial = contentBuilder.toString()
                    if (partial.isNotBlank()) {
                        val partialMsg = ChatMessage(role = "assistant", content = partial)
                        currentMessages.add(partialMsg)
                        onEvent(AgentEvent.MessageComplete(partialMsg))
                    }
                    saveCurrentSession()
                    return
                }

                if (toolCalls.isEmpty()) {
                    val finalMsg = ChatMessage(
                        role = "assistant",
                        content = contentBuilder.toString()
                    )
                    currentMessages.add(finalMsg)
                    onEvent(AgentEvent.MessageComplete(finalMsg))
                    saveCurrentSession()
                    return
                }

                val assistantMsg = ChatMessage(
                    role = "assistant",
                    content = contentBuilder.toString(),
                    toolCalls = toolCalls.values.toList()
                )
                currentMessages.add(assistantMsg)
                wireMessages = wireMessages + assistantMsg
                onEvent(AgentEvent.MessageComplete(assistantMsg))

                for (toolCall in toolCalls.values) {
                    val tool = toolRegistry.get(toolCall.function.name)
                    // Malformed tool-call args (invalid JSON, a non-object
                    // payload, ...) or a throwing tool must not crash the
                    // session: surface them as an Error: tool result (still
                    // emitted below as the tool message + ToolCallResult),
                    // mirroring DebugToolReceiver's guarded dispatch.
                    val result = try {
                        if (tool != null) {
                            val args = if (toolCall.function.arguments.isBlank()) {
                                emptyMap()
                            } else {
                                json.parseToJsonElement(toolCall.function.arguments).jsonObject.mapValues { (_, v) ->
                                    if (v is JsonPrimitive) v.content else v.toString()
                                }
                            }
                            withContext(Dispatchers.IO) { tool.execute(args) }
                        } else {
                            "Error: Unknown tool '${toolCall.function.name}'"
                        }
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        Log.e("PocketAgent", "tool '${toolCall.function.name}' failed", e)
                        "Error: tool '${toolCall.function.name}' failed: ${e.message}"
                    }

                    val toolMsg = ChatMessage(
                        role = "tool",
                        content = result,
                        toolCallId = toolCall.id
                    )
                    currentMessages.add(toolMsg)
                    wireMessages = wireMessages + toolMsg
                    onEvent(AgentEvent.ToolCallResult(toolCall.id, result))
                }

                rounds++
            }

            val limitMsg = ChatMessage(
                role = "assistant",
                content = "Error: reached tool-call round limit ($maxRounds rounds) without a final response"
            )
            currentMessages.add(limitMsg)
            onEvent(AgentEvent.MessageComplete(limitMsg))
            saveCurrentSession()
        } finally {
            onStatus(AgentStatus.IDLE)
        }
    }


    private fun deriveTitle(userMessage: String): String {
        val singleLine = userMessage.trim().replace(Regex("\\s+"), " ")
        return if (singleLine.length <= 40) singleLine else singleLine.take(39) + "…"
    }

    /** Persists the current turn without clobbering the session's title/createdAt. */
    private suspend fun saveCurrentSession() {
        val meta = currentSessionMeta
            ?: ChatSession(id = currentSessionId, title = "Session")
        saveSession(
            meta.copy(
                messages = currentMessages.toList(),
                updatedAt = System.currentTimeMillis()
            )
        )
    }

    fun updateConfig(config: InferenceConfig) {
        currentConfig = config
    }

    fun getCurrentMessages(): List<ChatMessage> = currentMessages.toList()
}
