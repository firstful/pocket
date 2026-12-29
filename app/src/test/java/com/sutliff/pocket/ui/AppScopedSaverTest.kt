package com.sutliff.pocket.ui

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pure-JVM tests for [AppScopedSaver] (task 108): persistence launches run on
 * an app-lifetime scope (navigation cannot cancel them) while result delivery
 * is gated on composition liveness and posted on the injected main context.
 *
 * No Android types are touched: the work scope, "main" context, and liveness
 * flag are constructor-injected so the class loads and runs on a plain JVM.
 */
class AppScopedSaverTest {

    private val workScope = CoroutineScope(SupervisorJob() + Dispatchers.Unconfined)
    // Unconfined dispatchers make every launch/delivery synchronous on the
    // test thread -- no Android main looper needed for this pure-JVM harness.
    private val mainContext = Dispatchers.Unconfined

    @After
    fun tearDown() {
        workScope.cancel()
    }

    @Test
    fun successIsDeliveredWhileAlive() {
        var delivered: Boolean? = null
        AppScopedSaver(workScope, mainContext, isAlive = { true })
            .save({ true }) { ok -> delivered = ok }
        assertEquals(true, delivered)
    }

    @Test
    fun failureResultIsDeliveredWhileAlive() {
        var delivered: Boolean? = null
        AppScopedSaver(workScope, mainContext, isAlive = { true })
            .save({ false }) { ok -> delivered = ok }
        assertEquals(false, delivered)
    }

    @Test
    fun thrownExceptionReportsFailureNotFakeSuccess() {
        var delivered: Boolean? = null
        AppScopedSaver(workScope, mainContext, isAlive = { true })
            .save({ throw IllegalStateException("DataStore IO") }) { ok -> delivered = ok }
        assertEquals(false, delivered)
    }

    @Test
    fun deadCompositionNeverReceivesResult() {
        var delivered: Boolean? = null
        AppScopedSaver(workScope, mainContext, isAlive = { false })
            .save({ true }) { ok -> delivered = ok }
        assertEquals(null, delivered)
    }

    @Test
    fun saveRunsEvenAfterScopeWouldBeGoneFromComposition() {
        // The whole point of task 108: the block executes on the app-lifetime
        // work scope, not a composable scope, so a "navigation" (liveness
        // flipping false) between start and delivery cannot cancel the write.
        var alive = true
        var blockStarted = false
        var blockFinished = false
        val finished = CompletableDeferred<Unit>()
        var delivered: Boolean? = null
        AppScopedSaver(workScope, mainContext, isAlive = { alive })
            .save({
                blockStarted = true
                // simulate the save completing after the screen left
                alive = false
                blockFinished = true
                finished.complete(Unit)
                true
            }) { ok -> delivered = ok }
        assertTrue("save block must run on the app-lifetime scope", blockStarted)
        assertTrue("save block must run to completion after disposal", blockFinished)
        assertTrue("deferred result must complete", finished.isCompleted)
        assertEquals("result must be dropped for a dead composition", null, delivered)
    }

    @Test
    fun cancellationIsRethrownNotReportedAsFailure() {
        // A genuinely cancelled write must NOT surface as `false` (fake
        // failure) or invoke the result at all; AppScopedSaver rethrows
        // CancellationException, and SupervisorJob keeps the app scope alive.
        var delivered: Boolean? = null
        AppScopedSaver(workScope, mainContext, isAlive = { true })
            .save({ throw kotlinx.coroutines.CancellationException("simulated stop") }) { ok -> delivered = ok }
        assertEquals(null, delivered)
        assertTrue("rethrown cancellation must not tear down the app-lifetime scope",
            workScope.coroutineContext[kotlinx.coroutines.Job]!!.isActive)
    }
}
