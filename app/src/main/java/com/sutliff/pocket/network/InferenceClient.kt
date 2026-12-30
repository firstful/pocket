package com.sutliff.pocket.network

import com.sutliff.pocket.data.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.invokeOnCancellation
import kotlinx.serialization.json.*
import okhttp3.*
import okhttp3.MediaType.Companion.toMediaType
import android.util.Log
import okhttp3.RequestBody.Companion.toRequestBody
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import com.sutliff.pocket.telemetry.Telemetry
import com.sutliff.pocket.tools.BoundedLineReader
import com.sutliff.pocket.tools.BoundedProcessOutput
import java.io.IOException
import java.util.concurrent.TimeUnit

class JsonObjectBuilder {
    private val map = mutableMapOf<String, JsonElement>()

    fun add(key: String, value: String) = apply { map[key] = JsonPrimitive(value) }
    fun add(key: String, value: Number) = apply { map[key] = JsonPrimitive(value) }
    fun add(key: String, value: Boolean) = apply { map[key] = JsonPrimitive(value) }
    fun add(key: String, value: JsonElement) = apply { map[key] = value }
    fun addIfNotNull(key: String, value: JsonElement?) = apply { if (value != null) map[key] = value }

    fun build(): JsonObject = JsonObject(map)
}

/**
 * Wire DTO for OpenAI chat completions — clean snake_case, no null fields,
 * no Android/internal fields (timestamp, camelCase toolCalls). The gateway
 * rejects the persisted ChatMessage shape with a 400
 * ("messages[0].toolCalls: cannot preserve this message field across
 * protocols"). Epoch at app startup: [SessionEpoch] increments on cold
 * start so old composite state never leaks into the new wire stream.
 * ChatMessage itself is unchanged (session persistence uses it as-is).
 */
@Serializable
data class WireMsg(
    val role: String,
    val content: String,
    val name: String? = null,
    @SerialName("tool_calls") val toolCalls: List<WireToolCall>? = null,
    @SerialName("tool_call_id") val toolCallId: String? = null
)

@Serializable
data class WireToolCall(
    val id: String,
    val type: String = "function",
    val function: WireFunction
)

@Serializable
data class WireFunction(
    val name: String,
    val arguments: String
)

object SessionEpoch {
    @Volatile var value: Int = 1
        private set
    fun next(): Int = ++value
}

class InferenceClient(private val config: InferenceConfig) {

    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .callTimeout(BoundedProcessOutput.STREAM_CALL_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
        // Drop nulls so the gateway never sees tool_calls:null / timestamp etc.
        // (it 400s on "cannot preserve this message field across protocols").
        explicitNulls = false
    }

    /** Request-serialization instance: no null fields on the wire. */
    private val wireJson = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
        explicitNulls = false
    }

    fun streamChat(
        messages: List<ChatMessage>,
        tools: List<ToolDefinition>? = null,
        // Optional phase observer: SENDING = request written / waiting for response headers,
        // WAITING = connected, waiting for the first token. Invoked on the flow's IO dispatcher.
        onPhase: ((AgentStatus) -> Unit)? = null
    ): Flow<StreamChunk> = flow {
        val requestBody = buildChatRequest(messages, tools, stream = true)
        val request = Request.Builder()
            .url("${config.baseUrl}/chat/completions")
            .apply {
                if (config.apiKey.isNotEmpty()) {
                    header("Authorization", "Bearer ${config.apiKey}")
                }
            }
            .post(requestBody.toString().toRequestBody("application/json".toMediaType()))
            .build()

        onPhase?.invoke(AgentStatus.SENDING)
        Log.d("PocketNet", "streamChat: executing request url=${config.baseUrl}/chat/completions")
        val call = client.newCall(request)
        // Cancel the blocking OkHttp call when the collector coroutine is cancelled (e.g. user
        // Stop) so a blocked execute()/nextLine() read does not wait for the idle readTimeout
        // or the overall callTimeout, holding the connection and IO thread meanwhile (118).
        currentCoroutineContext()[Job]?.invokeOnCancellation { call.cancel() }
        try {
            call.execute().use { response ->
                val contentType = response.header("Content-Type") ?: "(none)"
                Log.d("PocketNet", "streamChat: response code=${response.code} content-type=$contentType")
                if (!response.isSuccessful) {
                    val errBody = response.body?.byteStream()?.use {
                        BoundedProcessOutput.readBounded(it, BoundedProcessOutput.DEFAULT_MAX_ERROR_BODY_BYTES)
                    }?.text
                    val errMsg = "HTTP ${response.code} $contentType: ${errBody?.take(500)}"
                    Log.e("PocketNet", "streamChat: $errMsg")
                    com.sutliff.pocket.AgentApp.instance?.let {
                        Telemetry.logError(it, "streamChat_http", IOException(errMsg))
                    }
                    throw IOException(errMsg)
                }
                onPhase?.invoke(AgentStatus.WAITING)

                val lineReader = BoundedLineReader(response.body?.byteStream() ?: throw IOException("Empty response body"))
                var lineCount = 0
                var dataCount = 0
                var firstDataLogged = false
                while (true) {
                    val read = lineReader.nextLine() ?: break
                    lineCount++
                    if (read.truncated) {
                        Log.w("PocketNet", "streamChat: skip oversized SSE line #$lineCount (> ${BoundedProcessOutput.MAX_SSE_LINE_BYTES} bytes)")
                        continue
                    }
                    val line = read.text
                    if (line.startsWith("data: ")) {
                        val data = line.removePrefix("data: ").trim()
                        if (data == "[DONE]") { Log.d("PocketNet", "streamChat: [DONE] after $lineCount lines ($dataCount data)"); break }
                        dataCount++
                        if (!firstDataLogged) {
                            Log.d("PocketNet", "streamChat: first data (${data.length} bytes): ${data.take(500)}")
                            firstDataLogged = true
                        }
                        try {
                            val chunk = json.decodeFromString(StreamChunk.serializer(), data)
                            emit(chunk)
                        } catch (e: kotlinx.coroutines.CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            Log.w("PocketNet", "streamChat: skip malformed chunk: ${e.message} :: ${data.take(500)}")
                        }
                    } else if (line.isNotBlank()) {
                        // Non-SSE line (e.g. a 200-with-error JSON body) — log it loud.
                        Log.w("PocketNet", "streamChat: non-data line #$lineCount (${line.length}b): ${line.take(500)}")
                    }
                }
                Log.d("PocketNet", "streamChat: loop done, lines=$lineCount data=$dataCount")
            }
        } catch (e: IOException) {
            // A post-cancel call.cancel() surfaces as an IOException out of execute()/nextLine();
            // translate it to CancellationException so the collect guards see cancellation, not a
            // stream error (51/52/57). Genuine IO failures (active job) propagate unchanged.
            currentCoroutineContext().ensureActive()
            throw e
        }
    }.flowOn(Dispatchers.IO)

    fun nonStreamChat(
        messages: List<ChatMessage>,
        tools: List<ToolDefinition>? = null
    ): ChatMessage {
        val requestBody = buildChatRequest(messages, tools, stream = false)
        val request = Request.Builder()
            .url("${config.baseUrl}/chat/completions")
            .apply {
                if (config.apiKey.isNotEmpty()) {
                    header("Authorization", "Bearer ${config.apiKey}")
                }
            }
            .post(requestBody.toString().toRequestBody("application/json".toMediaType()))
            .build()

        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                throw IOException("HTTP ${response.code}: ${response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it, BoundedProcessOutput.DEFAULT_MAX_ERROR_BODY_BYTES) }?.text}")
            }

            val responseBody = response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it) }?.text
                ?: throw IOException("Empty response")
            val parsed = json.parseToJsonElement(responseBody).jsonObject
            val choice = parsed["choices"]?.jsonArray?.firstOrNull()?.jsonObject
                ?: throw IOException("No choices in response")
            val message = choice["message"]?.jsonObject
                ?: throw IOException("No message in response")

            return ChatMessage(
                role = message["role"]?.jsonPrimitive?.content ?: "assistant",
                content = message["content"]?.jsonPrimitive?.content ?: "",
                toolCalls = message["tool_calls"]?.jsonArray?.map { tc ->
                    ToolCall(
                        id = tc.jsonObject["id"]?.jsonPrimitive?.content ?: "",
                        type = tc.jsonObject["type"]?.jsonPrimitive?.content ?: "function",
                        function = FunctionCall(
                            name = tc.jsonObject["function"]?.jsonObject?.get("name")?.jsonPrimitive?.content ?: "",
                            arguments = tc.jsonObject["function"]?.jsonObject?.get("arguments")?.jsonPrimitive?.content ?: ""
                        )
                    )
                }
            )
        }
    }

    fun listModels(): List<String> {
        val request = Request.Builder()
            .url("${config.baseUrl}/models")
            .apply {
                if (config.apiKey.isNotEmpty()) {
                    header("Authorization", "Bearer ${config.apiKey}")
                }
            }
            .get()
            .build()

        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) return emptyList()

            val body = response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it) }?.text ?: return emptyList()
            return try {
                val parsed = json.parseToJsonElement(body).jsonObject
                parsed["data"]?.jsonArray?.map { it.jsonObject["id"]?.jsonPrimitive?.content ?: "" } ?: emptyList()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                emptyList()
            }
        }
    }

    private fun buildChatRequest(
        messages: List<ChatMessage>,
        tools: List<ToolDefinition>?,
        stream: Boolean
    ): JsonObject {
        // Wire mapper: normalize ChatMessage → WireMsg (clean snake_case, no nulls).
        // wireJson has explicitNulls=false so absent tool_calls/tool_call_id are
        // omitted entirely — the gateway's stateful-history validator rejects
        // null toolCalls fields even on non-assistant messages.
        val toolNameById = mutableMapOf<String, String>()
        messages.forEach { m ->
            m.toolCalls?.forEach { tc ->
                val id = tc.id.takeIf { it.isNotBlank() } ?: return@forEach
                val name = tc.function.name.takeIf { it.isNotBlank() } ?: return@forEach
                toolNameById[id] = name
            }
        }
        val wireMessages = messages.mapNotNull { m ->
            val resolvedToolCallId = m.toolCallId?.takeIf { it.isNotBlank() }
            val resolvedName = m.name?.takeIf { it.isNotBlank() }
                ?: if (m.role == "tool") resolvedToolCallId?.let { toolNameById[it] } else null
            // Drop malformed tool results: gateway requires tool_call_id and resolvable name.
            if (m.role == "tool" && (resolvedToolCallId == null || resolvedName == null)) {
                Log.w("PocketNet", "wire: dropping malformed tool message (missing id/name)")
                return@mapNotNull null
            }
            val cleanedToolCalls = m.toolCalls?.takeIf { it.isNotEmpty() }?.mapNotNull { tc ->
                val id = tc.id.takeIf { it.isNotBlank() } ?: return@mapNotNull null
                val fnName = tc.function.name.takeIf { it.isNotBlank() } ?: return@mapNotNull null
                WireToolCall(
                    id = id,
                    type = tc.type.ifBlank { "function" },
                    function = WireFunction(
                        name = fnName,
                        arguments = tc.function.arguments
                    )
                )
            }?.takeIf { it.isNotEmpty() }
            WireMsg(
                role = m.role,
                content = m.content,
                name = resolvedName,
                toolCalls = cleanedToolCalls,
                toolCallId = resolvedToolCallId
            )
        }
        return JsonObjectBuilder()
            .add("model", config.model)
            .add("messages", wireJson.encodeToJsonElement(wireMessages))
            .add("temperature", config.temperature)
            .add("max_tokens", config.maxTokens)
            .add("stream", stream)
            .addIfNotNull("tools", tools?.let { wireJson.encodeToJsonElement(it) })
            .build()
    }
}