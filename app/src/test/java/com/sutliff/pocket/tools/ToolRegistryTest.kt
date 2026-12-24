package com.sutliff.pocket.tools

import com.sutliff.pocket.data.RemoteAgent
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * First JVM unit tests for Pocket: pure-logic coverage of [ToolRegistry]
 * and the public name sanitization of [RemoteAgentTool]. No Android
 * classes are instantiated here -- these run on the host JVM via
 * `:app:testDebugUnitTest` in CI before the release APK is assembled.
 */
class ToolRegistryTest {

    private class FakeTool(
        override val name: String,
        override val description: String = "fake tool $name",
        private val result: String = "ok",
    ) : Tool {
        override val parameters = buildJsonObject { put("type", "object") }
        override fun execute(args: Map<String, String>): String = result
    }

    private fun remoteTool(agentName: String): RemoteAgentTool =
        RemoteAgentTool(
            RemoteAgent(
                name = agentName,
                baseUrl = "https://example.invalid/v1",
                model = "test-model",
            )
        )

    @Test
    fun registerThenGetReturnsTool() {
        val registry = ToolRegistry()
        val tool = FakeTool("echo")
        registry.register(tool)
        assertEquals(tool, registry.get("echo"))
        assertEquals("ok", registry.get("echo")?.execute(emptyMap()))
    }

    @Test
    fun getUnknownToolReturnsNull() {
        val registry = ToolRegistry()
        registry.register(FakeTool("echo"))
        assertNull(registry.get("nope"))
    }

    @Test
    fun emptyRegistryHasNoDefinitions() {
        assertTrue(ToolRegistry().getToolDefinitions().isEmpty())
    }

    @Test
    fun definitionsCarryNameDescriptionAndParameters() {
        val registry = ToolRegistry()
        registry.register(FakeTool("echo"))
        registry.register(FakeTool("shout", description = "shout it"))
        val definitions = registry.getToolDefinitions()
        assertEquals(setOf("echo", "shout"), definitions.map { it.function.name }.toSet())
        val shout = definitions.single { it.function.name == "shout" }
        assertEquals("shout it", shout.function.description)
        assertTrue(shout.function.parameters.toString().contains("object"))
    }

    @Test
    fun registeringSameNameReplacesPreviousTool() {
        val registry = ToolRegistry()
        registry.register(FakeTool("echo", description = "first"))
        registry.register(FakeTool("echo", description = "second"))
        assertEquals("second", registry.get("echo")?.description)
        assertEquals(1, registry.getToolDefinitions().size)
    }

    @Test
    fun remoteAgentToolNameIsSanitized() {
        // sanitizeRemoteName: lowercase, a-z/0-9/_ kept, everything else
        // becomes '_', leading/trailing '_' trimmed, exposed as remote_<name>.
        val cases = mapOf(
            "My Agent" to "remote_my_agent",
            "Agent-2" to "remote_agent_2",
            "Agent_9-X" to "remote_agent_9_x",
            "__weird__" to "remote_weird",
            "123" to "remote_123",
            "plain" to "remote_plain",
        )
        for ((raw, expected) in cases) {
            assertEquals("sanitized name for '$raw'", expected, remoteTool(raw).name)
        }
    }

    @Test
    fun remoteAgentToolFallsBackToAgentWhenNameHasNoValidChars() {
        assertEquals("remote_agent", remoteTool("!!!").name)
        assertEquals("remote_agent", remoteTool("").name)
        assertEquals("remote_agent", remoteTool("___").name)
    }

    @Test
    fun remoteAgentToolDescriptionNamesTheAgent() {
        val tool = remoteTool("My Agent")
        assertTrue(tool.description.contains("My Agent"))
        assertTrue(tool.description.contains("https://example.invalid/v1"))
        assertTrue(tool.description.contains("test-model"))
    }

    @Test
    fun remoteAgentToolRejectsBlankPromptWithoutCallingRemote() {
        val tool = remoteTool("My Agent")
        assertTrue(tool.execute(emptyMap()).startsWith("Error:"))
        assertTrue(tool.execute(mapOf("prompt" to "  ")).startsWith("Error:"))
    }
}
