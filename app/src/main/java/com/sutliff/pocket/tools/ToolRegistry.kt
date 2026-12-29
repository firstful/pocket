package com.sutliff.pocket.tools

import com.sutliff.pocket.data.*
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlinx.serialization.json.putJsonObject
import kotlinx.serialization.json.putJsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add

interface Tool {
    val name: String
    val description: String
    val parameters: JsonObject
    fun execute(args: Map<String, String>): String
}


class ToolRegistry {
    private val tools = mutableMapOf<String, Tool>()

    fun register(tool: Tool) {
        tools[tool.name] = tool
    }

    fun get(name: String): Tool? = tools[name]

    fun getToolDefinitions(): List<ToolDefinition> {
        return tools.values.map { tool ->
            ToolDefinition(
                function = ToolFunction(
                    name = tool.name,
                    description = tool.description,
                    parameters = tool.parameters
                )
            )
        }
    }
}

// ── Built-in Tools (run on Android, shell out to proot env) ──────────────────

private const val PROOT_DIR = "proot"
private const val ALPINE_DIR = "alpine"

class ExecTool : Tool {
    override val name = "exec"
    override val description = "Execute a shell command in the Alpine Linux proot environment."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("command") {
                put("type", "string")
                put("description", "Shell command to execute")
            }
            putJsonObject("cwd") {
                put("type", "string")
                put("description", "Working directory")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("command")) }
    }

    override fun execute(args: Map<String, String>): String {
        val command = args["command"] ?: return "Error: no command"
        val cwd = args["cwd"] ?: "/root"
        val ctx = com.sutliff.pocket.AgentApp.instance
        if (ctx != null) {
            val pm = com.sutliff.pocket.runtime.ProotManager(ctx)
            if (pm.isReady()) {
                return try {
                    val pb = ProcessBuilder(pm.buildCommand(command))
                    val process = pb.redirectErrorStream(true).start()
                    BoundedProcessOutput.runBoundedToString(process)
                } catch (e: Exception) {
                    "Error: ${e.message}"
                }
            }
        }
        // Fallback: run on host Android
        return try {
            val process = ProcessBuilder(*command.split(" ").toTypedArray())
                .redirectErrorStream(true)
                .start()
            BoundedProcessOutput.runBoundedToString(process)
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class FsReadTool : Tool {
    override val name = "fs_read"
    override val description = "Read a file from the filesystem. Supports offset/limit for large files."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("path") {
                put("type", "string")
                put("description", "File path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
            }
            putJsonObject("offset") {
                put("type", "integer")
                put("description", "Byte offset to start reading from")
            }
            putJsonObject("limit") {
                put("type", "integer")
                put("description", "Max bytes to read (default 8192)")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("path")) }
    }

    override fun execute(args: Map<String, String>): String {
        val path = args["path"] ?: return "Error: no path"
        // Parse offset/limit inside try with toIntOrNull/coerceIn: a
        // non-numeric or negative value from the model must clamp to a
        // safe read, never throw NumberFormatException out of the tool.
        return try {
            val offset = args["offset"]?.toIntOrNull()?.coerceAtLeast(0) ?: 0
            val limit = args["limit"]?.toIntOrNull()?.coerceIn(0, 1048576) ?: 8192
            val app = com.sutliff.pocket.AgentApp.instance
                ?: return "Error: sandbox unavailable (app context missing)"
            val file = resolveSandboxPath(path, app)
            if (!file.exists()) return "File not found: $path"
            java.io.RandomAccessFile(file, "r").use { raf ->
                raf.seek(offset.toLong())
                val buffer = ByteArray(limit)
                val read = raf.read(buffer)
                // EOF (and limit == 0): read is -1/0, not a length to pass
                // to String(...) -- return empty instead of throwing.
                if (read <= 0) "" else String(buffer, 0, read)
            }
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class FsListTool : Tool {
    override val name = "fs_list"
    override val description = "List directory contents on the filesystem."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("path") {
                put("type", "string")
                put("description", "Directory path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("path")) }
    }

    override fun execute(args: Map<String, String>): String {
        val path = args["path"] ?: return "Error: no path"
        // resolveSandboxPath throws on sandbox escape; surface it as a
        // tool error instead of crashing the agent loop.
        return try {
            val app = com.sutliff.pocket.AgentApp.instance
                ?: return "Error: sandbox unavailable (app context missing)"
            val dir = resolveSandboxPath(path, app)
            if (!dir.exists() || !dir.isDirectory) return "Not a directory: $path"
            FsListPolicy.formatEntries(dir.listFiles())
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class FsWriteTool : Tool {
    override val name = "fs_write"
    override val description = "Write content to a file."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("path") {
                put("type", "string")
                put("description", "File path under the app sandbox (filesDir/cacheDir/app-specific external files, or /tmp, /workspace, /disks mappings); paths outside are rejected")
            }
            putJsonObject("content") {
                put("type", "string")
                put("description", "Content to write")
            }
            putJsonObject("append") {
                put("type", "boolean")
                put("description", "Append instead of overwrite")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("path")); add(JsonPrimitive("content")) }
    }

    override fun execute(args: Map<String, String>): String {
        val path = args["path"] ?: return "Error: no path"
        val content = args["content"] ?: ""
        val append = args["append"]?.toBoolean() ?: false
        return try {
            val app = com.sutliff.pocket.AgentApp.instance
                ?: return "Error: sandbox unavailable (app context missing)"
            val file = resolveSandboxPath(path, app)
            file.parentFile?.mkdirs()
            if (append) {
                // Append keeps the streaming writer: an atomic rewrite
                // would need an unbounded read of the existing content
                // first. Append never truncates, so a crash mid-append
                // preserves the prior content (task 117).
                java.io.FileWriter(file, true).use { it.write(content) }
            } else {
                // Overwrite atomically (task 117): a crash mid-write
                // keeps the previous complete file instead of tearing it.
                AtomicFileWrite.writeTextAtomic(file, content)
            }
            "Wrote ${content.length} chars to $path"
        } catch (e: Exception) {
            "Error: ${e.message}"
        }
    }
}

class HealthCheckTool : Tool {
    override val name = "health"
    override val description = "Check the proot Alpine environment and filesystem health."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {}
    }

    override fun execute(args: Map<String, String>): String {
        val app = com.sutliff.pocket.AgentApp.instance
        val appDir = app?.filesDir?.absolutePath ?: "/data/local/tmp/pocket"
        val prootDir = java.io.File(appDir, PROOT_DIR)
        val alpineDir = java.io.File(appDir, ALPINE_DIR)
        return buildString {
            appendLine("Proot dir: ${prootDir.absolutePath} (exists: ${prootDir.exists()})")
            appendLine("Alpine dir: ${alpineDir.absolutePath} (exists: ${alpineDir.exists()})")
            appendLine("Android version: ${android.os.Build.VERSION.RELEASE}")
            appendLine("Device: ${android.os.Build.MODEL}")
        }
    }
}

fun DefaultToolRegistry(): ToolRegistry {
    val registry = ToolRegistry()
    registry.register(ExecTool())
    registry.register(FsReadTool())
    registry.register(FsListTool())
    registry.register(FsWriteTool())
    registry.register(HealthCheckTool())
    registry.register(WebSearchTool())
    registry.register(WebFetchTool())
    registry.register(WebRenderTool())
    return registry
}

/** Sanitizes a remote-agent name into a valid tool-name suffix (a-z, 0-9, _). */
private fun sanitizeRemoteName(name: String): String {
    val cleaned = name.lowercase().map { c -> if (c in 'a'..'z' || c in '0'..'9' || c == '_') c else '_' }.joinToString("")
    return cleaned.trim('_').ifEmpty { "agent" }
}

/**
 * Tool that delegates to any configured [RemoteAgent] (generic registry entry).
 * Exposed to the primary LLM as `remote_<name>`. Executes a blocking
 * non-streaming call and returns the full assistant text.
 */
class RemoteAgentTool(private val remote: RemoteAgent) : Tool {
    override val name: String = "remote_${sanitizeRemoteName(remote.name)}"
    override val description: String =
        "Delegate a task to the remote agent '${remote.name}' (${remote.baseUrl.trimEnd('/')}, endpoint ${remote.endpoint}, model ${remote.model}). " +
            "Provide a self-contained prompt/task description."
    override val parameters = buildJsonObject {
        put("type", "object")
        putJsonObject("properties") {
            putJsonObject("prompt") {
                put("type", "string")
                put("description", "Complete task/prompt for the remote agent")
            }
        }
        putJsonArray("required") { add(JsonPrimitive("prompt")) }
    }

    override fun execute(args: Map<String, String>): String {
        val prompt = args["prompt"]?.takeIf { it.isNotBlank() }
            ?: return "Error: no prompt provided for remote '${remote.name}'"
        return try {
            com.sutliff.pocket.network.RemoteAgentClient(remote).nonStream(prompt)
        } catch (e: Exception) {
            "Error from remote '${remote.name}': ${e.message}"
        }
    }
}
