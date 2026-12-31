package com.sutliff.pocket.tools

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/**
 * Plain-JVM unit tests for [StaleTempPolicy]. No Android classes, no mocks:
 * pure name-shape/staleness decisions plus real temp-dir files for plan and
 * prune (age boundary, `.corrupt.` non-match, nested-dir confinement, missing
 * dir). Mirrors the retention-test pattern of CorruptQuarantinePolicyTest.
 */
class StaleTempPolicyTest {

    @get:Rule
    val tmp = TemporaryFolder()

    @Test
    fun capIsOneHour() {
        assertEquals(60L * 60L * 1000L, StaleTempPolicy.MAX_TEMP_AGE_MS)
    }

    @Test
    fun tempNameShapeMatchesOnlyAtomicWriteTemps() {
        assertTrue(StaleTempPolicy.isStaleTempName("sess.json.tmp.123456789"))
        assertTrue(StaleTempPolicy.isStaleTempName("pocket_trigger_log.json.tmp.42"))
        // Quarantine siblings, plain stores, and non-digit suffixes never match.
        assertFalse(StaleTempPolicy.isStaleTempName("sess.json.corrupt.123"))
        assertFalse(StaleTempPolicy.isStaleTempName("sess.json"))
        assertFalse(StaleTempPolicy.isStaleTempName("sess.tmp.abc"))
        assertFalse(StaleTempPolicy.isStaleTempName("sess.tmp."))
        assertFalse(StaleTempPolicy.isStaleTempName("tmp.123"))
        assertFalse(StaleTempPolicy.isStaleTempName("sess.json.tmp.123.bak"))
    }

    @Test
    fun isStaleTempRequiresAgeStrictlyOverCap() {
        val now = 1_700_000_000_000L
        val maxAge = 1_000L
        assertTrue(StaleTempPolicy.isStaleTemp("a.tmp.1", now - 1_001L, now, maxAgeMs = maxAge))
        assertFalse(StaleTempPolicy.isStaleTemp("a.tmp.1", now - 1_000L, now, maxAgeMs = maxAge))
        assertFalse(StaleTempPolicy.isStaleTemp("a.tmp.1", now - 500L, now, maxAgeMs = maxAge))
        // Old but not temp-shaped: never stale.
        assertFalse(StaleTempPolicy.isStaleTemp("a.corrupt.1", now - 999_999L, now, maxAgeMs = maxAge))
        assertFalse(StaleTempPolicy.isStaleTemp("a.json", now - 999_999L, now, maxAgeMs = maxAge))
    }

    private fun seedDir(now: Long): Map<String, File> {
        val stale = tmp.newFile("old.json.tmp.111")
        stale.setLastModified(now - 2L * 60L * 60L * 1000L)
        val fresh = tmp.newFile("live.json.tmp.222")
        fresh.setLastModified(now)
        val corrupt = tmp.newFile("outbox.json.corrupt.333")
        corrupt.setLastModified(now - 10L * 60L * 60L * 1000L)
        val plain = tmp.newFile("outbox.json")
        plain.setLastModified(now - 10L * 60L * 60L * 1000L)
        val nestedDir = tmp.newFolder("nested")
        val nestedTemp = File(nestedDir, "deep.json.tmp.444")
        nestedTemp.writeText("x")
        nestedTemp.setLastModified(now - 10L * 60L * 60L * 1000L)
        val dirNamedTemp = tmp.newFolder("dir.tmp.555")
        dirNamedTemp.setLastModified(now - 10L * 60L * 60L * 1000L)
        return mapOf(
            "stale" to stale, "fresh" to fresh, "corrupt" to corrupt,
            "plain" to plain, "nestedTemp" to nestedTemp, "dirNamedTemp" to dirNamedTemp
        )
    }

    @Test
    fun planListsOnlyStaleRegularDirectChildren() {
        val now = System.currentTimeMillis()
        val files = seedDir(now)
        val plan = StaleTempPolicy.planStaleTempDeletes(tmp.root, now)
        assertEquals(listOf("old.json.tmp.111"), plan.map { it.name })
    }

    @Test
    fun planMissingDirIsEmpty() {
        val missing = File(tmp.root, "nope")
        assertTrue(StaleTempPolicy.planStaleTempDeletes(missing, System.currentTimeMillis()).isEmpty())
    }

    @Test
    fun pruneStaleTempsDeletesOnlyStaleAndCounts() {
        val now = System.currentTimeMillis()
        val files = seedDir(now)
        val deleted = StaleTempPolicy.pruneStaleTemps(tmp.root)
        // Only the stale temp is deleted; fresh temp, .corrupt sibling, plain
        // store, nested child and a DIRECTORY named like a temp all survive.
        assertEquals(1, deleted)
        assertFalse(files.getValue("stale").exists())
        assertTrue(files.getValue("fresh").exists())
        assertTrue(files.getValue("corrupt").exists())
        assertTrue(files.getValue("plain").exists())
        assertTrue(files.getValue("nestedTemp").exists())
        assertTrue(files.getValue("dirNamedTemp").isDirectory)
    }

    @Test
    fun pruneStaleTempsHandlesMissingAndNullDir() {
        assertEquals(0, StaleTempPolicy.pruneStaleTemps(File(tmp.root, "absent")))
        assertEquals(0, StaleTempPolicy.pruneStaleTemps(null))
    }

    @Test
    fun pruneHonoursRealDefaultCap() {
        val now = System.currentTimeMillis()
        val justStale = tmp.newFile("a.json.tmp.1")
        justStale.setLastModified(now - (StaleTempPolicy.MAX_TEMP_AGE_MS + 120_000L))
        val justFresh = tmp.newFile("b.json.tmp.2")
        justFresh.setLastModified(now - (StaleTempPolicy.MAX_TEMP_AGE_MS - 120_000L))
        val deleted = StaleTempPolicy.pruneStaleTemps(tmp.root)
        assertEquals(1, deleted)
        assertFalse(justStale.exists())
        assertTrue(justFresh.exists())
    }
}
