package com.sutliff.pocket.triggers

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.telephony.TelephonyManager
import android.util.Log
import com.sutliff.pocket.AgentApp
import com.sutliff.pocket.datastore.readConfig
import com.sutliff.pocket.runtime.HeadlessAgentRuntime
import com.sutliff.pocket.telemetry.Telemetry
import kotlinx.coroutines.launch

class CallReceiver : BroadcastReceiver() {

    private val TAG = "CallReceiver"

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != TelephonyManager.ACTION_PHONE_STATE_CHANGED) return
        val state = intent.getStringExtra(TelephonyManager.EXTRA_STATE) ?: return
        val number = intent.getStringExtra(TelephonyManager.EXTRA_INCOMING_NUMBER) ?: "unknown"

        if (state != TelephonyManager.EXTRA_STATE_RINGING) return
        Log.d(TAG, "Incoming call from $number")

        // Keep the process alive until the (potentially multi-minute)
        // headless run finishes: receivers are recreated per broadcast,
        // so the work runs on the app-lifetime scope and this
        // PendingResult is finished in finally on every path below
        // (rule miss included) -- without it Android may reclaim the
        // process as soon as onReceive returns.
        val pending = goAsync()
        // Rules come from Settings > Triggers (TriggerStore).
        AgentApp.appScope.launch {
            var acquired = false
            try {
                val rule = TriggerStore.firstMatch(context, TriggerSource.CALL, number, state)
                if (rule != null) {
                    if (!AgentApp.headlessRunGate.tryAcquire()) {
                        Log.d(TAG, "Ignored call trigger from $number (headless agent session already running)")
                        Telemetry.log(context, "call_trigger_ignored_busy", mapOf("rule" to rule.name))
                        TriggerLog.append(context, TriggerLog.Entry(
                            ts = System.currentTimeMillis(), event = "ignored_busy", pkg = number,
                            preview = state.take(160)
                        ))
                    } else {
                        acquired = true
                        Telemetry.log(context, "call_trigger_matched", mapOf("from" to number))
                        startAgentSession(context, rule, number, state)
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "Trigger handling failed", e)
                Telemetry.logError(context, "CallReceiver", e)
            } finally {
                if (acquired) AgentApp.headlessRunGate.release()
                pending.finish()
            }
        }
    }

    private suspend fun startAgentSession(context: Context, rule: TriggerRule, number: String, state: String) {
        val prompt = rule.renderPrompt(number, state)
        val invocationId = InvocationStore.start(context, TriggerSource.CALL, rule, number, state, prompt)
        try {
            val runtime = HeadlessAgentRuntime(
                inferenceConfig = readConfig(context),
                workingDir = context.filesDir.absolutePath,
                appContext = context
            )
            runtime.run(
                sessionId = "call_${System.currentTimeMillis()}",
                prompt = prompt,
                onComplete = { result ->
                    Log.d(TAG, "Agent session completed: ${result.take(200)}")
                    InvocationStore.finish(context, invocationId, InvocationRecord.STATUS_COMPLETED, result)
                }
            )
        } catch (e: kotlinx.coroutines.CancellationException) {
            InvocationStore.finish(context, invocationId, InvocationRecord.STATUS_FAILED, "cancelled")
            throw e
        } catch (e: Exception) {
            Log.e(TAG, "Agent session failed", e)
            InvocationStore.finish(context, invocationId, InvocationRecord.STATUS_FAILED, e.message ?: e::class.java.simpleName)
            Telemetry.logError(context, "CallReceiver", e)
        }
    }
}
