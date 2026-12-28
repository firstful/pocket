package com.sutliff.pocket.triggers

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Plain-JVM unit tests for [HeadlessRunGate] (task 75). Fresh gate per
 * test (no Android classes, no mocks): the receivers share one
 * app-lifetime instance, so exclusivity must come from the gate's
 * compare-and-set claim, not from receiver instance state.
 */
class HeadlessRunGateTest {

    @Test
    fun firstAcquireSucceedsSecondAcquireFails() {
        val gate = HeadlessRunGate()
        assertFalse(gate.isRunning())
        assertTrue(gate.tryAcquire())
        assertTrue(gate.isRunning())
        assertFalse(gate.tryAcquire())
        assertTrue(gate.isRunning())
    }

    @Test
    fun releaseThenReacquireSucceeds() {
        val gate = HeadlessRunGate()
        assertTrue(gate.tryAcquire())
        gate.release()
        assertFalse(gate.isRunning())
        assertTrue(gate.tryAcquire())
        assertTrue(gate.isRunning())
    }

    @Test
    fun doubleReleaseIsHarmlessAndReacquirable() {
        val gate = HeadlessRunGate()
        assertTrue(gate.tryAcquire())
        gate.release()
        gate.release()
        assertFalse(gate.isRunning())
        assertTrue(gate.tryAcquire())
    }

    @Test
    fun releaseWithoutAcquireIsHarmless() {
        val gate = HeadlessRunGate()
        gate.release()
        assertFalse(gate.isRunning())
        assertTrue(gate.tryAcquire())
    }

    @Test
    fun instancesAreIndependent() {
        // Two gates never block each other: exclusivity comes from
        // sharing ONE app-lifetime instance, not from static state.
        val a = HeadlessRunGate()
        val b = HeadlessRunGate()
        assertTrue(a.tryAcquire())
        assertTrue(b.tryAcquire())
    }
}
