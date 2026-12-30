package com.sutliff.pocket.network

import com.sutliff.pocket.data.AgentStatus
import com.sutliff.pocket.tools.BoundedLineReader
import com.sutliff.pocket.tools.BoundedProcessOutput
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
import okhttp3.RequestBody.Companion.toRequestBody
import android.util.Log
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * Client for the Hermes gateway OpenAI *Responses* API used to talk to Rook.
 * Endpoint: http://hermes-gateway.homelab.internal:8642/v1/responses, model hermes-agent, auth via user-entered apiKey (NO secret in BuildConfig).
 *
 * Exposes a streaming flow of text deltas (strings) plus a non-streaming helper.
 */
class RookClient(
    val baseUrl: String = "http://hermes-gateway.homelab.internal:8642",
    private val apiKey: String = "",
    private val model: String = "hermes-agent"
) {
    private val client = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(300, TimeUnit.SECONDS)
        .writeTimeout(30, TimeUnit.SECONDS)
        .callTimeout(BoundedProcessOutput.STREAM_CALL_TIMEOUT_SECONDS, TimeUnit.SECONDS)
        .build()

    private val json = Json { ignoreUnknownKeys = true }

    /**
     * Streams text deltas from the Responses API. Emits one String per
     * `response.output_text.delta` event. onPhase is invoked on the IO dispatcher.
     */
    fun streamResponses(
        input: String,
        onPhase: ((AgentStatus) -> Unit)? = null
    ): Flow<String> = flow {
        val body = JsonObjectBuilder()
            .add("model", model)
            .add("input", input)
            .add("stream", true)
            .build()

        val request = Request.Builder()
            .url("$baseUrl/v1/responses")
            .apply {
                if (apiKey.isNotEmpty()) header("Authorization", "Bearer $apiKey")
            }
            .post(body.toString().toRequestBody("application/json".toMediaType()))
            .build()

        onPhase?.invoke(AgentStatus.SENDING)
        Log.d("RookClient", "streamResponses: executing url=$baseUrl/v1/responses")
        val call = client.newCall(request)
        // Cancel the blocking OkHttp call when the collector coroutine is cancelled (e.g. user
        // Stop / trigger teardown) so a blocked execute()/nextLine() read does not wait for the idle
        // readTimeout or the overall callTimeout, holding the connection and IO thread meanwhile (118).
        currentCoroutineContext()[Job]?.invokeOnCancellation { call.cancel() }
        try {
            call.execute().use { response ->
                Log.d("RookClient", "streamResponses: code=${response.code}")
                if (!response.isSuccessful) {
                    val err = response.body?.byteStream()?.use {
                        BoundedProcessOutput.readBounded(it, BoundedProcessOutput.DEFAULT_MAX_ERROR_BODY_BYTES)
                    }?.text ?: "HTTP ${response.code}"
                    throw IOException("HTTP ${response.code}: $err")
                }
                onPhase?.invoke(AgentStatus.WAITING)

                val lineReader = BoundedLineReader(response.body?.byteStream() ?: throw IOException("Empty response body"))
                var emitted = false
                while (true) {
                    val read = lineReader.nextLine() ?: break
                    if (read.truncated) {
                        Log.w("RookClient", "skip oversized SSE line (> ${BoundedProcessOutput.MAX_SSE_LINE_BYTES} bytes)")
                        continue
                    }
                    val line = read.text
                    if (line.startsWith("data: ")) {
                        val data = line.removePrefix("data: ").trim()
                        if (data == "[DONE]") break
                        try {
                            val obj = json.parseToJsonElement(data).jsonObject
                            val type = obj["type"]?.jsonPrimitive?.content
                            if (type == "response.output_text.delta") {
                                val delta = obj["delta"]?.jsonPrimitive?.content
                                if (!delta.isNullOrEmpty()) {
                                    if (!emitted) {
                                        emitted = true
                                        onPhase?.invoke(AgentStatus.STREAMING)
                                    }
                                    emit(delta)
                                }
                            }
                        } catch (e: kotlinx.coroutines.CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            Log.w("RookClient", "skip malformed SSE: ${e.message}")
                        }
                    }
                }
            }
        } catch (e: IOException) {
            // A post-cancel call.cancel() surfaces as an IOException out of execute()/nextLine();
            // translate it to CancellationException so the collect guards see cancellation, not a
            // stream error (51/52/57). Genuine IO failures (active job) propagate unchanged.
            currentCoroutineContext().ensureActive()
            throw e
        }
    }.flowOn(Dispatchers.IO)

    /**
     * Non-streaming call; returns the full assistant text.
     */
    fun nonStreamResponses(input: String): String {
        val body = JsonObjectBuilder()
            .add("model", model)
            .add("input", input)
            .add("stream", false)
            .build()

        val request = Request.Builder()
            .url("$baseUrl/v1/responses")
            .apply {
                if (apiKey.isNotEmpty()) header("Authorization", "Bearer $apiKey")
            }
            .post(body.toString().toRequestBody("application/json".toMediaType()))
            .build()

        client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                throw IOException("HTTP ${response.code}: ${response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it, BoundedProcessOutput.DEFAULT_MAX_ERROR_BODY_BYTES) }?.text}")
            }
            val responseBody = response.body?.byteStream()?.use { BoundedProcessOutput.readBounded(it) }?.text
                ?: throw IOException("Empty response")
            val parsed = json.parseToJsonElement(responseBody).jsonObject
            val output = parsed["output"]?.jsonArray ?: return ""
            for (item in output) {
                val obj = item.jsonObject
                if (obj["type"]?.jsonPrimitive?.content == "message") {
                    val content = obj["content"]?.jsonArray ?: continue
                    for (c in content) {
                        val co = c.jsonObject
                        if (co["type"]?.jsonPrimitive?.content == "output_text") {
                            return co["text"]?.jsonPrimitive?.content ?: ""
                        }
                    }
                }
            }
            return ""
        }
    }
}

// Reuse the existing builder (same package).
// JsonObjectBuilder is defined in InferenceClient.kt.