package com.sutliff.pocket.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [ToolCallPolicy]. No Android classes, no mocks:
 * pure merge/cap decisions for streamed tool-call fragments.
 */
class ToolCallPolicyTest {

    private fun tc(id: String = "c1", name: String = "exec", args: String = "", index: Int = 0) =
        ToolCall(id = id, function = FunctionCall(name = name, arguments = args), index = index)

    @Test
    fun mergeFirstFragmentCapsArgs() {
        val merged = ToolCallPolicy.mergeToolCall(null, tc(args = "0123456789"), maxArgChars = 5)
        // cap smaller than marker => hard-truncated to cap
        assertEquals(5, merged.function.arguments.length)
    }

    @Test
    fun mergeFirstFragmentCapsArgsWithRoomForMarker() {
        val merged = ToolCallPolicy.mergeToolCall(null, tc(args = "x".repeat(200)), maxArgChars = 80)
        assertEquals(80, merged.function.arguments.length)
        assertTrue(merged.function.arguments.endsWith(ToolCallPolicy.ARGS_TRUNCATED_MARKER))
    }

    @Test
    fun mergeDeltaFragmentsConcatenates() {
        val first = tc(args = "{\"cm")
        val second = tc(id = "c1", name = "exec", args = "d\":\"ls\"}")
        val merged = ToolCallPolicy.mergeToolCall(first, second, maxArgChars = 1024)
        assertEquals("{\"cmd\":\"ls\"}", merged.function.arguments)
        assertEquals("exec", merged.function.name)
        assertEquals("c1", merged.id)
    }

    @Test
    fun mergeCumulativeServerUsesIncoming() {
        val first = tc(args = "{\"cm")
        val cumulative = tc(args = "{\"cmd\":\"ls\"}")
        val merged = ToolCallPolicy.mergeToolCall(first, cumulative, maxArgChars = 1024)
        assertEquals("{\"cmd\":\"ls\"}", merged.function.arguments)
    }

    @Test
    fun mergeEmptyIncomingKeepsExisting() {
        val first = tc(args = "{\"cmd\":\"ls\"}")
        val merged = ToolCallPolicy.mergeToolCall(first, tc(args = ""), maxArgChars = 1024)
        assertEquals("{\"cmd\":\"ls\"}", merged.function.arguments)
    }

    @Test
    fun mergeEmptyExistingTakesIncomingCapped() {
        val merged = ToolCallPolicy.mergeToolCall(tc(args = ""), tc(args = "abcdef"), maxArgChars = 3)
        // cap smaller than marker => hard-truncated to cap
        assertEquals(3, merged.function.arguments.length)
    }

    @Test
    fun mergeCapsDeltaGrowth() {
        var acc: ToolCall? = null
        repeat(30) { i ->
            val frag = "frag$i:" + "x".repeat(4) // distinct per iteration so delta-appends (not equality no-op)
            acc = ToolCallPolicy.mergeToolCall(acc, tc(args = frag, name = "exec", id = "c1"), maxArgChars = 50)
        }
        val out = acc!!.function.arguments
        assertTrue("capped output should not exceed cap+marker", out.length <= 50 + ToolCallPolicy.ARGS_TRUNCATED_MARKER.length)
        assertTrue(out.contains(ToolCallPolicy.ARGS_TRUNCATED_MARKER))
    }

    @Test
    fun capArgumentsUnderLimitUnchanged() {
        assertEquals("hello", ToolCallPolicy.capArguments("hello", maxChars = 10))
    }

    @Test
    fun capArgumentsOverLimitTruncatesWithMarker() {
        val out = ToolCallPolicy.capArguments("0123456789", maxChars = 8)
        // cap smaller than marker length => hard-truncated to cap
        assertEquals(8, out.length)
        assertEquals("01234567", out)
    }

    @Test
    fun capArgumentsOverLimitWithRoomForMarker() {
        val cap = 50
        val input = "x".repeat(100)
        val out = ToolCallPolicy.capArguments(input, maxChars = cap)
        assertEquals(cap, out.length)
        assertTrue(out.endsWith(ToolCallPolicy.ARGS_TRUNCATED_MARKER))
        assertTrue(out.startsWith("xxxx"))
    }

    @Test
    fun capArgumentsNegativeClampedToZero() {
        val out = ToolCallPolicy.capArguments("abc", maxChars = -1)
        assertEquals("", out)
    }

    @Test
    fun mergePreservesIdAndNameFromIncomingWhenPresent() {
        val existing = tc(id = "old", name = "", args = "a")
        val incoming = tc(id = "new", name = "exec", args = "b")
        val merged = ToolCallPolicy.mergeToolCall(existing, incoming, maxArgChars = 1024)
        assertEquals("new", merged.id)
        assertEquals("exec", merged.function.name)
        assertEquals("ab", merged.function.arguments)
    }

    @Test
    fun constantsPinned() {
        assertEquals(64, ToolCallPolicy.MAX_TOOL_CALLS)
        assertEquals(256 * 1024, ToolCallPolicy.MAX_TOOL_CALL_ARGS_CHARS)
    }
}
