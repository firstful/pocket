package com.sutliff.pocket.data

/**
 * Pure-JVM policy for streamed tool-call fragment accumulation.
 *
 * Streaming servers emit tool calls as fragments (id+name first, then argument
 * tails; sometimes cumulative; sometimes with blank ids). Runtimes must merge
 * fragments (not raw-add them) and cap both the number of tool calls and the
 * accumulated argument size so a runaway/malicious stream cannot OOM the agent
 * or produce unbounded persisted messages. No Android deps — safe for host JVM
 * unit tests.
 */
object ToolCallPolicy {
    /** Max distinct tool calls accumulated per assistant turn. */
    const val MAX_TOOL_CALLS: Int = 64

    /** Max chars of a single tool call's accumulated arguments JSON. */
    const val MAX_TOOL_CALL_ARGS_CHARS: Int = 256 * 1024

    /** Marker appended when arguments are truncated at the cap. */
    const val ARGS_TRUNCATED_MARKER: String = "\n...[tool_call arguments truncated]"

    /**
     * Cap an arguments string to [maxChars] chars total. When truncated, the
     * result keeps the leading prefix and appends [ARGS_TRUNCATED_MARKER] so
     * the truncation is explicit (the JSON will be malformed, which the
     * guarded dispatch surfaces as an Error: tool result — never executed).
     */
    fun capArguments(arguments: String, maxChars: Int = MAX_TOOL_CALL_ARGS_CHARS): String {
        val cap = if (maxChars < 0) 0 else maxChars
        if (arguments.length <= cap) return arguments
        val marker = ARGS_TRUNCATED_MARKER
        if (cap <= marker.length) return arguments.substring(0, cap)
        return arguments.substring(0, cap - marker.length) + marker
    }

    /**
     * Merges a streamed tool-call fragment into the accumulated call.
     * Handles both delta-style servers (argument tails) and cumulative
     * servers (full args each time). The merged arguments are capped at
     * [maxArgChars].
     */
    fun mergeToolCall(
        existing: ToolCall?,
        incoming: ToolCall,
        maxArgChars: Int = MAX_TOOL_CALL_ARGS_CHARS
    ): ToolCall {
        if (existing == null) {
            return incoming.copy(
                function = incoming.function.copy(
                    arguments = capArguments(incoming.function.arguments, maxArgChars)
                )
            )
        }
        val existingArgs = existing.function.arguments
        val incomingArgs = incoming.function.arguments
        val arguments = when {
            incomingArgs.isEmpty() -> existingArgs
            existingArgs.isEmpty() -> capArguments(incomingArgs, maxArgChars)
            incomingArgs == existingArgs -> existingArgs
            incomingArgs.startsWith(existingArgs) -> incomingArgs // cumulative server
            else -> existingArgs + incomingArgs                   // delta fragments
        }
        return existing.copy(
            id = incoming.id.ifBlank { existing.id },
            function = existing.function.copy(
                name = incoming.function.name.ifBlank { existing.function.name },
                arguments = capArguments(arguments, maxArgChars)
            )
        )
    }
}
