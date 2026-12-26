package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class FsListPolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun file(name: String, contents: String = ""): File =
        tmp.newFile(name).apply { writeText(contents) }

    @Test
    fun nullListingIsEmpty() {
        assertEquals("(empty)", FsListPolicy.formatEntries(null))
    }

    @Test
    fun emptyListingIsEmpty() {
        assertEquals("(empty)", FsListPolicy.formatEntries(emptyArray()))
    }

    @Test
    fun underCapShowsAllWithDirFileAndSizeFormat() {
        val dir = tmp.newFolder("sub")
        val a = file("a.txt", "hello") // 5 bytes
        val out = FsListPolicy.formatEntries(arrayOf(dir, a))
        assertEquals("DIR  sub\nFILE  a.txt (5 bytes)", out)
        assertFalse(out.contains("truncated"))
    }

    @Test
    fun exactlyAtEntryCapIsNotTruncated() {
        val files = Array(3) { file("f$it.txt") }
        val out = FsListPolicy.formatEntries(files, maxEntries = 3)
        assertEquals(3, out.lines().size)
        assertFalse(out.contains("truncated"))
    }

    @Test
    fun overEntryCapKeepsFirstWithTruncationMarkerAndTotal() {
        val files = Array(5) { file("f$it.txt") }
        val out = FsListPolicy.formatEntries(files, maxEntries = 2)
        val lines = out.lines()
        assertEquals(3, lines.size)
        assertTrue(lines[0].contains("f0.txt"))
        assertTrue(lines[1].contains("f1.txt"))
        assertTrue(lines[2].contains("truncated"))
        assertTrue(lines[2].contains("first 2 of 5"))
        assertFalse(out.contains("f2.txt"))
    }

    @Test
    fun charCapTruncatesWithMarker() {
        val files = Array(4) { file("a-very-long-filename-$it.txt") }
        val out = FsListPolicy.formatEntries(files, maxChars = 40)
        assertTrue(out.contains("truncated"))
        assertTrue(out.contains("of 4"))
        assertFalse(out.contains("filename-3"))
    }

    @Test
    fun zeroCapsShowOnlyMarker() {
        val files = arrayOf(file("x.txt"))
        val out = FsListPolicy.formatEntries(files, maxEntries = 0, maxChars = 0)
        assertTrue(out.startsWith("...[fs_list truncated"))
        assertTrue(out.contains("first 0 of 1"))
    }

    @Test
    fun negativeCapsAreClampedLikeZero() {
        val files = arrayOf(file("x.txt"))
        val out = FsListPolicy.formatEntries(files, maxEntries = -3, maxChars = -1)
        assertTrue(out.contains("first 0 of 1"))
    }

    @Test
    fun capConstantsPinned() {
        assertEquals(500, FsListPolicy.MAX_FS_LIST_ENTRIES)
        assertEquals(12_000, FsListPolicy.MAX_FS_LIST_CHARS)
    }
}
