package com.sutliff.pocket.triggers

import java.util.concurrent.atomic.AtomicBoolean

/**
 * Pure-JVM one-in-flight gate for notification-trigger decisions (task 79).
 *
 * `NotificationTriggerService` is a singleton service instance, so one
 * gate held by the service covers every posted notification. The caller
 * claims the single slot before launching the async decision; a
 * notification that loses the claim is dropped (and logged) instead of
 * queueing another coroutine behind the decision lock. Each queued
 * decision would otherwise cost an opt-in read plus a rule load/decode
 * and per-rule regex compile, so an app flooding notifications could
 * grow that queue without bound. The slot is freed when the decision
 * completes; the gate does not cover the agent run itself (that stays
 * governed by the service's separate running-session flag), so later
 * decisions still evaluate dedupe/rate-limit/busy exactly as before.
 *
 * Pure JVM (no Android classes) so the claim/release semantics are
 * covered by plain-JVM unit tests with a fresh instance per test.
 */
class NotificationDecisionGate {

    private val inFlight = AtomicBoolean(false)

    /** Claims the single decision slot; false if a decision is in flight. */
    fun tryAcquire(): Boolean = inFlight.compareAndSet(false, true)

    /** Frees the decision slot. Safe to call when not held / more than once. */
    fun release() {
        inFlight.set(false)
    }

    fun isInFlight(): Boolean = inFlight.get()
}
