package com.sutliff.pocket.runtime

import com.sutliff.pocket.data.*
import com.sutliff.pocket.datastore.getEnabledRemoteAgents
import com.sutliff.pocket.network.InferenceClient
import com.sutliff.pocket.tools.AndroidToolRegistry
import com.sutliff.pocket.tools.RemoteAgentTool
import com.sutliff.pocket.tools.ToolContext
import com.sutliff.pocket.tools.ToolRegistry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.*

class HeadlessAgentRuntime(
    private val inferenceConfig: InferenceConfig,
    private val workingDir: String,
    private val appContext: android.content.Context
) {
    private val json = Json { ignoreUnknownKeys = true }
    private val toolRegistry: ToolRegistry by lazy {
        AndroidToolRegistry(ToolContext(appContext, workingDir)).apply {
            try {
                val remotes = kotlinx.coroutines.runBlocking { getEnabledRemoteAgents(appContext) }
                remotes.forEach { remote -> register(RemoteAgentTool(remote)) }
            } catch (e: Exception) { /* ignore — built-ins still work */ }
        }
    }

    suspend fun run(
        sessionId: String,
        prompt: String,
        onComplete: (String) -> Unit
    ) {
        val messages = mutableListOf(
            ChatMessage(role = "system", content = inferenceConfig.systemPrompt),
            ChatMessage(role = "user", content = prompt)
        )

        val client = InferenceClient(inferenceConfig)
        val tools = toolRegistry.getToolDefinitions()

        var currentMessages = messages
        var rounds = 0
        var contentBuilder = StringBuilder()
        val maxRounds = 10

        while (rounds < maxRounds) {
            val stream = client.streamChat(currentMessages, tools)
            // Merge streamed tool-call fragments (id+name first, arg tails later;
            // sometimes cumulative, sometimes blank ids) keyed in arrival order,
            // and cap count/arg size so a runaway stream cannot OOM the runtime
            // or persist malformed/unbounded tool calls.
            val toolCalls = LinkedHashMap<String, ToolCall>()
            var lastToolId: String? = null
            var autoIdCounter = 0

            contentBuilder = StringBuilder()
            var streamError: String? = null
            try {
                stream.collect { chunk ->
                    chunk.choices.firstOrNull()?.delta?.let { delta ->
                        delta.content?.let { StreamContentPolicy.appendBounded(contentBuilder, it) }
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
                        }
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                streamError = e.message ?: "stream error"
            }

            if (streamError != null) {
                val partial = contentBuilder.toString()
                onComplete(if (partial.isNotBlank()) partial else "Error: $streamError")
                return
            }

            if (toolCalls.isEmpty()) {
                onComplete(contentBuilder.toString())
                return
            }

            val mergedToolCalls = toolCalls.values.toList()
            currentMessages = currentMessages.toMutableList().apply {
                add(ChatMessage(
                    role = "assistant",
                    content = contentBuilder.toString(),
                    toolCalls = mergedToolCalls
                ))
            }

            for (toolCall in mergedToolCalls) {
                val tool = toolRegistry.get(toolCall.function.name)
                // Malformed tool-call args (invalid JSON, a non-object
                // payload, ...) or a throwing tool must not crash the
                // (headless) session: surface them as an Error: tool
                // result (still added below as the tool message),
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
                    "Error: tool '${toolCall.function.name}' failed: ${e.message}"
                }
                currentMessages = currentMessages.toMutableList().apply {
                    add(ChatMessage(
                        role = "tool",
                        content = result,
                        toolCallId = toolCall.id
                    ))
                }
            }

            rounds++
        }

        onComplete("Error: reached tool-call round limit ($maxRounds rounds) without a final response")
    }
}
