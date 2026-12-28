package com.sutliff.pocket.triggers

import java.util.concurrent.atomic.AtomicBoolean

/**
 * Pure-JVM one-at-a-time gate for headless agent runs started by
 * [SmsTriggerReceiver] / [CallReceiver] (task 75).
 *
 * Receivers are recreated per broadcast, so a per-instance flag would be
 * useless; callers hold ONE app-lifetime instance (see
 * `AgentApp.headlessRunGate`) shared by both receivers. [tryAcquire]
 * claims the single slot with a compare-and-set; a matching broadcast
 * that loses the claim is ignored (busy) instead of stacking another
 * overlapping multi-minute proot/LLM session. [release] frees the slot
 * and is harmless to call repeatedly / without a prior acquire.
 *
 * Pure JVM (no Android classes) so the claim/release semantics are
 * covered by plain-JVM unit tests with a fresh instance per test.
 */
class HeadlessRunGate {

    private val running = AtomicBoolean(false)

    /** Claims the single run slot; false if a run already holds it. */
    fun tryAcquire(): Boolean = running.compareAndSet(false, true)

    /** Frees the run slot. Safe to call when not held / more than once. */
    fun release() {
        running.set(false)
    }

    fun isRunning(): Boolean = running.get()
}
