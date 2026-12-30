package com.sutliff.pocket.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Plain-JVM unit tests for [CorruptQuarantinePolicy]. No Android classes, no mocks:
 * pure selection logic plus real temp-dir files for prune/confinement. Guards that
 * corrupt-quarantine retention keeps the newest N siblings per base name and never
 * touches non-matching/confined-out files.
 */
class CorruptQuarantinePolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun corrupt(base: String, ts: Long, mtime: Long? = null): File {
        val f = tmp.newFile("$base.corrupt.$ts")
        if (mtime != null) f.setLastModified(mtime)
        return f
    }

    @Test
    fun isCorruptQuarantineMatchesOnlySuffixedSibling() {
        assertTrue(CorruptQuarantinePolicy.isCorruptQuarantine("outbox.json.corrupt.123", "outbox.json"))
        assertFalse(CorruptQuarantinePolicy.isCorruptQuarantine("outbox.json", "outbox.json"))
        assertFalse(CorruptQuarantinePolicy.isCorruptQuarantine("outbox.json.corrupt.", "outbox.json"))
        assertFalse(CorruptQuarantinePolicy.isCorruptQuarantine("other.json.corrupt.123", "outbox.json"))
        assertFalse(CorruptQuarantinePolicy.isCorruptQuarantine("outbox.json.corrupt.123.bak", "outbox.json"))
    }

    @Test
    fun planPruneKeepsNewestByMtime() {
        val base = "outbox.json"
        val old = corrupt(base, 100, mtime = 1000L)
        val mid = corrupt(base, 200, mtime = 2000L)
        val newest = corrupt(base, 300, mtime = 3000L)
        val extra = corrupt(base, 400, mtime = 4000L)

        val toDelete = CorruptQuarantinePolicy.planPrune(listOf(old, mid, newest, extra), base, maxKeep = 2)
        assertEquals(listOf(old.name, mid.name), toDelete.map { it.name })
    }

    @Test
    fun planPruneIgnoresNonMatchingFiles() {
        val base = "outbox.json"
        val c1 = corrupt(base, 100, mtime = 1000L)
        val c2 = corrupt(base, 200, mtime = 2000L)
        val other = tmp.newFile("other.json.corrupt.999")
        other.setLastModified(9000L)
        val plain = tmp.newFile("outbox.json")
        plain.setLastModified(9000L)

        val toDelete = CorruptQuarantinePolicy.planPrune(listOf(c1, c2, other, plain), base, maxKeep = 1)
        assertEquals(listOf(c1.name), toDelete.map { it.name })
    }

    @Test
    fun planPruneNegativeMaxKeepsNone() {
        val base = "trigger_log.json"
        val a = corrupt(base, 1, mtime = 100L)
        val b = corrupt(base, 2, mtime = 200L)
        val toDelete = CorruptQuarantinePolicy.planPrune(listOf(a, b), base, maxKeep = -1)
        assertEquals(listOf(a.name, b.name), toDelete.map { it.name })
    }

    @Test
    fun planPruneTieBreaksByNameDesc() {
        val base = "invocations.json"
        val a = corrupt(base, 100, mtime = 5000L)
        val b = corrupt(base, 200, mtime = 5000L)
        val c = corrupt(base, 300, mtime = 5000L)
        // same mtime -> name desc keeps 300,200; deletes 100
        val toDelete = CorruptQuarantinePolicy.planPrune(listOf(a, b, c), base, maxKeep = 2)
        assertEquals(listOf(a.name), toDelete.map { it.name })
    }

    @Test
    fun pruneCorruptSiblingsDeletesOnlyOldMatches() {
        val base = "outbox.json"
        val target = File(tmp.root, base)
        target.writeText("live")
        val old = corrupt(base, 1, mtime = 1000L)
        val mid = corrupt(base, 2, mtime = 2000L)
        val keep1 = corrupt(base, 3, mtime = 3000L)
        val keep2 = corrupt(base, 4, mtime = 4000L)
        val keep3 = corrupt(base, 5, mtime = 5000L)
        val keep4 = corrupt(base, 6, mtime = 6000L)
        val keep5 = corrupt(base, 7, mtime = 7000L)
        val other = tmp.newFile("other.json.corrupt.9")
        other.setLastModified(9000L)

        val deleted = CorruptQuarantinePolicy.pruneCorruptSiblings(target, maxKeep = 5)
        assertEquals(2, deleted)
        assertFalse(old.exists())
        assertFalse(mid.exists())
        assertTrue(keep1.exists())
        assertTrue(keep5.exists())
        assertTrue(other.exists())
        assertTrue(target.exists())
    }

    @Test
    fun pruneCorruptSiblingsNoopWhenMissingParent() {
        val missing = File(tmp.root, "nosuch/outbox.json")
        assertEquals(0, CorruptQuarantinePolicy.pruneCorruptSiblings(missing))
    }
}
