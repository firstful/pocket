package com.sutliff.pocket.bridge

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [BridgeSessionAdmission] (task 81). Fresh
 * gate per test (no Android classes, no mocks): admission semantics
 * must come from the gate's locked set, not from service map state.
 */
class BridgeSessionAdmissionTest {

    @Test
    fun firstAdmitSucceedsAndIsRecorded() {
        val gate = BridgeSessionAdmission()
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        assertTrue(gate.isAdmitted("s1"))
        assertEquals(1, gate.activeCount())
    }

    @Test
    fun duplicateIdRejectedWhileRunning() {
        val gate = BridgeSessionAdmission()
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        assertEquals(BridgeSessionAdmissionDecision.Duplicate, gate.tryAdmit("s1"))
        // A rejected duplicate records nothing new and keeps the
        // original slot held exactly once.
        assertEquals(1, gate.activeCount())
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s2"))
    }

    @Test
    fun distinctIdsAdmitUpToCapThenAtCapacityRejected() {
        val gate = BridgeSessionAdmission()
        for (i in 1..BridgeSessionAdmission.MAX_CONCURRENT_BRIDGE_SESSIONS) {
            assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s$i"))
        }
        assertEquals(BridgeSessionAdmission.MAX_CONCURRENT_BRIDGE_SESSIONS, gate.activeCount())
        assertEquals(BridgeSessionAdmissionDecision.AtCapacity, gate.tryAdmit("overflow"))
        assertFalse(gate.isAdmitted("overflow"))
    }

    @Test
    fun duplicateAtCapacityStillReportsDuplicate() {
        val gate = BridgeSessionAdmission()
        for (i in 1..BridgeSessionAdmission.MAX_CONCURRENT_BRIDGE_SESSIONS) {
            gate.tryAdmit("s$i")
        }
        // Duplicate wins over capacity: the id is already running even
        // though no new slot would be available either.
        assertEquals(BridgeSessionAdmissionDecision.Duplicate, gate.tryAdmit("s1"))
    }

    @Test
    fun releaseFreesSlotForSameIdAndNewId() {
        val gate = BridgeSessionAdmission(maxConcurrent = 1)
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        assertEquals(BridgeSessionAdmissionDecision.AtCapacity, gate.tryAdmit("s2"))
        gate.release("s1")
        assertFalse(gate.isAdmitted("s1"))
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        gate.release("s1")
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s2"))
    }

    @Test
    fun releaseUnknownOrRepeatedIsHarmless() {
        val gate = BridgeSessionAdmission(maxConcurrent = 1)
        gate.release("never-admitted")
        assertEquals(0, gate.activeCount())
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        gate.release("s1")
        gate.release("s1")
        assertEquals(0, gate.activeCount())
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s2"))
    }

    @Test
    fun releaseOfOtherIdDoesNotFreeRunningSlot() {
        val gate = BridgeSessionAdmission(maxConcurrent = 1)
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        // Releasing an id that was never admitted must not clear the
        // running session's hold (the rejected-duplicate hazard).
        gate.release("s2")
        assertTrue(gate.isAdmitted("s1"))
        assertEquals(BridgeSessionAdmissionDecision.AtCapacity, gate.tryAdmit("s2"))
    }

    @Test
    fun blankIdsRejectedAndNotRecorded() {
        val gate = BridgeSessionAdmission()
        assertEquals(BridgeSessionAdmissionDecision.BlankId, gate.tryAdmit(""))
        assertEquals(BridgeSessionAdmissionDecision.BlankId, gate.tryAdmit("   "))
        assertEquals(0, gate.activeCount())
    }

    @Test
    fun zeroAndNegativeCapRejectEverything() {
        assertEquals(
            BridgeSessionAdmissionDecision.AtCapacity,
            BridgeSessionAdmission(maxConcurrent = 0).tryAdmit("s1")
        )
        assertEquals(
            BridgeSessionAdmissionDecision.AtCapacity,
            BridgeSessionAdmission(maxConcurrent = -1).tryAdmit("s1")
        )
    }

    @Test
    fun defaultCapIsFour() {
        assertEquals(4, BridgeSessionAdmission.MAX_CONCURRENT_BRIDGE_SESSIONS)
    }

    @Test
    fun instancesAreIndependent() {
        val a = BridgeSessionAdmission(maxConcurrent = 1)
        val b = BridgeSessionAdmission(maxConcurrent = 1)
        assertEquals(BridgeSessionAdmissionDecision.Admit, a.tryAdmit("s1"))
        assertEquals(BridgeSessionAdmissionDecision.Admit, b.tryAdmit("s1"))
    }

    @Test
    fun clearFreesAllSlots() {
        val gate = BridgeSessionAdmission(maxConcurrent = 1)
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
        gate.clear()
        assertEquals(0, gate.activeCount())
        assertFalse(gate.isAdmitted("s1"))
        assertEquals(BridgeSessionAdmissionDecision.Admit, gate.tryAdmit("s1"))
    }
}
