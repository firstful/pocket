package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class DirectorySizePolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun sizedFile(parent: File, name: String, size: Int): File =
        File(parent, name).apply { writeBytes(ByteArray(size)) }

    @Test
    fun missingRootIsZeroNotTruncated() {
        val missing = File(tmp.root, "nope")
        val result = DirectorySizePolicy.sizeOf(missing)
        assertEquals(0L, result.bytes)
        assertEquals(0, result.entriesSeen)
        assertFalse(result.truncated)
        assertEquals("0", DirectorySizePolicy.sizeText(missing))
        assertEquals("0", DirectorySizePolicy.sizeText(null))
    }

    @Test
    fun emptyDirIsZeroNotTruncated() {
        val dir = tmp.newFolder("empty")
        val result = DirectorySizePolicy.sizeOf(dir)
        assertEquals(0L, result.bytes)
        assertFalse(result.truncated)
        assertEquals("0", DirectorySizePolicy.sizeText(dir))
    }

    @Test
    fun singleFileRootCountsItsLength() {
        val f = tmp.newFile("solo.txt").apply { writeText("12345") }
        val result = DirectorySizePolicy.sizeOf(f)
        assertEquals(5L, result.bytes)
        assertFalse(result.truncated)
    }

    @Test
    fun underCapSumsAllFilesExactly() {
        val dir = tmp.newFolder("tree")
        val sub = File(dir, "sub").apply { mkdirs() }
        sizedFile(dir, "a.txt", 5)
        sizedFile(sub, "b.txt", 7)
        val result = DirectorySizePolicy.sizeOf(dir)
        assertEquals(12L, result.bytes)
        assertFalse(result.truncated)
        // root dir + a.txt + sub dir + b.txt, regardless of visit order.
        assertEquals(4, result.entriesSeen)
        val text = DirectorySizePolicy.sizeText(dir)
        assertEquals("12", text)
        assertFalse(text.contains("truncated"))
    }

    @Test
    fun exactlyAtCapIsCompleteNotTruncated() {
        val dir = tmp.newFolder("exact")
        sizedFile(dir, "a.txt", 3)
        sizedFile(dir, "b.txt", 4)
        // root + 2 files = 3 entries, exactly the cap.
        val result = DirectorySizePolicy.sizeOf(dir, maxEntries = 3)
        assertEquals(7L, result.bytes)
        assertEquals(3, result.entriesSeen)
        assertFalse(result.truncated)
    }

    @Test
    fun overCapTruncatesWithPartialBytesAndMarker() {
        val dir = tmp.newFolder("big")
        repeat(5) { sizedFile(dir, "f$it.txt", 10) }
        // root (dir, 0 bytes) + first 2 files (10 bytes each) = 3 seen, 20 bytes.
        val result = DirectorySizePolicy.sizeOf(dir, maxEntries = 3)
        assertTrue(result.truncated)
        assertEquals(3, result.entriesSeen)
        assertEquals(20L, result.bytes)
        val text = DirectorySizePolicy.sizeText(dir, maxEntries = 3)
        assertTrue(text.contains("truncated"))
        assertTrue(text.contains(">=20"))
        assertTrue(text.contains("after 3 entries"))
    }

    @Test
    fun overCapNestedChainDoesNotReachDeepFile() {
        val root = tmp.newFolder("chain")
        val sub1 = File(root, "sub1").apply { mkdirs() }
        val sub2 = File(sub1, "sub2").apply { mkdirs() }
        sizedFile(sub2, "deep.txt", 99)
        // root + sub1 seen (2 entries); sub2 triggers the cap before deep.txt.
        val result = DirectorySizePolicy.sizeOf(root, maxEntries = 2)
        assertTrue(result.truncated)
        assertEquals(2, result.entriesSeen)
        assertEquals(0L, result.bytes)
    }

    @Test
    fun zeroAndNegativeCapsTruncateNonemptyTree() {
        val dir = tmp.newFolder("capped")
        sizedFile(dir, "a.txt", 5)
        val zero = DirectorySizePolicy.sizeOf(dir, maxEntries = 0)
        assertTrue(zero.truncated)
        assertEquals(0L, zero.bytes)
        assertEquals(0, zero.entriesSeen)
        val negative = DirectorySizePolicy.sizeOf(dir, maxEntries = -5)
        assertTrue(negative.truncated)
        assertEquals(0L, negative.bytes)
    }

    @Test
    fun formatCompleteIsPlainNumber() {
        assertEquals(
            "42",
            DirectorySizePolicy.format(DirectorySizePolicy.SizeResult(42L, 3, false)),
        )
    }

    @Test
    fun formatTruncatedHasLowerBoundMarker() {
        val text = DirectorySizePolicy.format(DirectorySizePolicy.SizeResult(42L, 3, true))
        assertTrue(text.contains(">=42"))
        assertTrue(text.contains("truncated"))
        assertTrue(text.contains("after 3 entries"))
    }

    @Test
    fun capConstantPinned() {
        assertEquals(10_000, DirectorySizePolicy.MAX_WALK_ENTRIES)
    }
}
