package com.sutliff.pocket.bridge

/** Admission outcomes for starting a bridge agent session (task 81). */
enum class BridgeSessionAdmissionDecision { Admit, Duplicate, AtCapacity, BlankId }

/**
 * Pure-JVM admission policy for `AgentBridgeService.runAgentSession`
 * (task 81).
 *
 * `runAgentSession` currently has no callers in the tree (the service
 * binder is never bound; the service's real role is foreground
 * keep-alive). If it is ever wired up, starting a session must be
 * bounded: each admitted run is a multi-minute LLM + proot session,
 * so concurrent runs are capped, an already-running session id is
 * rejected instead of overwriting the running entry, and blank ids
 * are rejected instead of colliding on one map key. [tryAdmit]
 * performs the blank / duplicate / capacity checks and records the
 * id atomically under one lock, so two racing callers cannot both
 * slip past the cap.
 *
 * [release] frees a slot and is harmless for unknown ids or repeated
 * calls. A rejected attempt records nothing and must NOT release --
 * releasing on a duplicate attempt would free the slot of the run
 * that is actually in progress. The service calls release only in
 * the launched coroutine's `finally`, after removing the session
 * entry from its active map (remove-then-release ordering: a new
 * admission for the same id can only happen after the old entry is
 * gone, so the old finally can never remove a newer entry).
 *
 * Pure JVM (no Android classes) so admission semantics are covered
 * by plain-JVM unit tests with a fresh instance per test.
 */
class BridgeSessionAdmission(
    private val maxConcurrent: Int = MAX_CONCURRENT_BRIDGE_SESSIONS
) {
    private val lock = Any()
    private val admitted = LinkedHashSet<String>()

    /**
     * Tries to admit [sessionId]: blank ids and ids already running
     * are rejected, as are new ids once [MAX_CONCURRENT_BRIDGE_SESSIONS]
     * sessions are running. An admitted id is recorded until
     * [release] is called for it.
     */
    fun tryAdmit(sessionId: String): BridgeSessionAdmissionDecision = synchronized(lock) {
        val limit = maxConcurrent.coerceAtLeast(0)
        when {
            sessionId.isBlank() -> BridgeSessionAdmissionDecision.BlankId
            sessionId in admitted -> BridgeSessionAdmissionDecision.Duplicate
            admitted.size >= limit -> BridgeSessionAdmissionDecision.AtCapacity
            else -> {
                admitted.add(sessionId)
                BridgeSessionAdmissionDecision.Admit
            }
        }
    }

    /** Frees the slot held by [sessionId]. Safe for unknown ids / repeats. */
    fun release(sessionId: String) {
        synchronized(lock) { admitted.remove(sessionId) }
    }

    fun isAdmitted(sessionId: String): Boolean = synchronized(lock) { sessionId in admitted }

    fun activeCount(): Int = synchronized(lock) { admitted.size }

    /** Frees every slot (service teardown). */
    fun clear() {
        synchronized(lock) { admitted.clear() }
    }

    companion object {
        /**
         * Max concurrent bridge agent sessions. Each admitted run is a
         * full multi-minute LLM + proot session, far heavier
         * than the process-supervisor entries it can spawn, and the
         * bridge is a keep-alive service, not a dispatch path -- four
         * concurrent runs is generous headroom over the current
         * zero callers while still bounding memory, threads, and
         * proot processes a wired-up caller could stack up.
         */
        const val MAX_CONCURRENT_BRIDGE_SESSIONS = 4
    }
}
