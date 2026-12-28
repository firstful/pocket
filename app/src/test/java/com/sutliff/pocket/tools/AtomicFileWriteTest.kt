package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Plain-JVM unit tests for the atomic tmp+rename store write in
 * [AtomicFileWrite]. No Android classes, no mocks: TemporaryFolder
 * fixtures only. The target must always end up holding the complete new
 * content (never a torn/partial write) and no temp file may be left
 * behind, since the stores read the target back on every load.
 */
class AtomicFileWriteTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun listing(): List<String> = tmp.root.listFiles()?.map { it.name }?.sorted() ?: emptyList()

    @Test
    fun writeCreatesNewFileWithExactContent() {
        val target = File(tmp.root, "store.json")
        AtomicFileWrite.writeTextAtomic(target, "{\"ok\":true}")
        assertEquals("{\"ok\":true}", target.readText(Charsets.UTF_8))
    }

    @Test
    fun overwriteReplacesContentFully() {
        val target = File(tmp.root, "store.json").apply {
            writeText("a much longer previous content that must not linger", Charsets.UTF_8)
        }
        AtomicFileWrite.writeTextAtomic(target, "new")
        assertEquals("new", target.readText(Charsets.UTF_8))
    }

    @Test
    fun noTempFileLeftBehindAfterSuccess() {
        val target = File(tmp.root, "store.json")
        AtomicFileWrite.writeTextAtomic(target, "payload")
        assertEquals(listOf("store.json"), listing())
    }

    @Test
    fun sequentialWritesKeepLastContentAndNoResidue() {
        val target = File(tmp.root, "store.json")
        AtomicFileWrite.writeTextAtomic(target, "first")
        AtomicFileWrite.writeTextAtomic(target, "second")
        AtomicFileWrite.writeTextAtomic(target, "third")
        assertEquals("third", target.readText(Charsets.UTF_8))
        assertEquals(listOf("store.json"), listing())
    }

    @Test
    fun emptyTextWritesEmptyFile() {
        val target = File(tmp.root, "store.json")
        AtomicFileWrite.writeTextAtomic(target, "")
        assertTrue(target.isFile)
        assertEquals("", target.readText(Charsets.UTF_8))
    }

    @Test
    fun unicodeContentRoundTrips() {
        val target = File(tmp.root, "store.json")
        val text = "{\"msg\":\"héllo wörld — ✓\"}"
        AtomicFileWrite.writeTextAtomic(target, text)
        assertEquals(text, target.readText(Charsets.UTF_8))
    }
}
