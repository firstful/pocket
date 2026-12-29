package com.sutliff.pocket.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import com.sutliff.pocket.AgentApp
import kotlinx.coroutines.CoroutineContext
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * App-lifetime persistence seam for settings/trigger saves (task 108).
 *
 * `rememberCoroutineScope()` launches are cancelled when the user navigates
 * away or rotates mid-save, so the DataStore/TriggerStore write can be lost
 * silently -- the cancellation twin of the IO-failure loss that tasks 105-107
 * made visible. Settings and trigger screens route their persistence launches
 * (writes only) through this saver, which dispatches on the app-lifetime
 * [AgentApp.appScope] (task-64 precedent), so leaving the screen cannot drop
 * the write.
 *
 * The result is delivered on the main dispatcher only while the calling
 * composition is still attached (checked before and after the main-thread
 * hop): a success callback like TriggerEditScreen's navigate-back can never
 * pop a backstack entry after the user already left, and UI-state banner
 * writes stay on the main thread. Loads deliberately stay in the composition
 * scope -- cancelling a stale read on disposal is correct behavior.
 *
 * Non-cancellation exceptions thrown by the block are reported as `false`
 * (failed persistence), never as a fake success.
 */
class AppScopedSaver internal constructor(
    private val workScope: CoroutineScope,
    private val mainContext: CoroutineContext,
    private val isAlive: () -> Boolean,
) {
    /**
     * Runs [block] (a suspend save returning true on success) on the
     * app-lifetime scope and invokes [onResult] with the outcome on the main
     * dispatcher, only if the composition is still alive at delivery time.
     */
    fun save(block: suspend () -> Boolean, onResult: (Boolean) -> Unit) {
        workScope.launch {
            val ok = try {
                block()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                false
            }
            if (isAlive()) {
                withContext(mainContext) {
                    if (isAlive()) onResult(ok)
                }
            }
        }
    }
}

/**
 * Composition-scoped handle to [AppScopedSaver]: alive from first composition
 * until disposal. After the owning screen leaves composition the flag flips
 * false and pending results are dropped (the save itself still completes on
 * the app-lifetime scope).
 */
@Composable
fun rememberAppScopedSaver(): AppScopedSaver {
    val alive = remember { mutableStateOf(true) }
    DisposableEffect(Unit) {
        onDispose { alive.value = false }
    }
    return remember { AppScopedSaver(AgentApp.appScope, Dispatchers.Main) { alive.value } }
}
