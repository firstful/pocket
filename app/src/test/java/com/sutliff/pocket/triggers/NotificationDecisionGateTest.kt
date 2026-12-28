package com.sutliff.pocket.triggers

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [NotificationDecisionGate] (task 79). Fresh
 * gate per test (no Android classes, no mocks): the service holds one
 * instance, so exclusivity must come from the gate's compare-and-set
 * claim, not from caller-thread state.
 */
class NotificationDecisionGateTest {

    @Test
    fun firstAcquireSucceedsSecondAcquireFails() {
        val gate = NotificationDecisionGate()
        assertFalse(gate.isInFlight())
        assertTrue(gate.tryAcquire())
        assertTrue(gate.isInFlight())
        assertFalse(gate.tryAcquire())
        assertTrue(gate.isInFlight())
    }

    @Test
    fun releaseThenReacquireSucceeds() {
        val gate = NotificationDecisionGate()
        assertTrue(gate.tryAcquire())
        gate.release()
        assertFalse(gate.isInFlight())
        assertTrue(gate.tryAcquire())
        assertTrue(gate.isInFlight())
    }

    @Test
    fun doubleReleaseIsHarmlessAndReacquirable() {
        val gate = NotificationDecisionGate()
        assertTrue(gate.tryAcquire())
        gate.release()
        gate.release()
        assertFalse(gate.isInFlight())
        assertTrue(gate.tryAcquire())
    }

    @Test
    fun releaseWithoutAcquireIsHarmless() {
        val gate = NotificationDecisionGate()
        gate.release()
        assertFalse(gate.isInFlight())
        assertTrue(gate.tryAcquire())
    }

    @Test
    fun instancesAreIndependent() {
        // Two gates never block each other: the bound comes from the
        // service holding ONE instance, not from static state.
        val a = NotificationDecisionGate()
        val b = NotificationDecisionGate()
        assertTrue(a.tryAcquire())
        assertTrue(b.tryAcquire())
    }
}
