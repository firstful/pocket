package com.sutliff.pocket.triggers

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony
import android.util.Log
import com.sutliff.pocket.AgentApp
import com.sutliff.pocket.datastore.readConfig
import com.sutliff.pocket.runtime.HeadlessAgentRuntime
import com.sutliff.pocket.telemetry.Telemetry
import kotlinx.coroutines.launch

class SmsTriggerReceiver : BroadcastReceiver() {

    private val TAG = "SmsTriggerReceiver"

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return

        // Opt-in gate (todo #424): SMS triggers are DISABLED BY DEFAULT.
        // No SMS prompt at launch; the user opts in via Settings > SMS permissions.
        if (!com.sutliff.pocket.permissions.SmsPermissions.isGranted(context)) {
            Log.d(TAG, "SMS trigger received but SMS not opted in — ignoring")
            return
        }

        val messages = Telephony.Sms.Intents.getMessagesFromIntent(intent) ?: return
        val fullBody = messages.joinToString("") { it.messageBody ?: "" }
        val sender = messages.firstOrNull()?.originatingAddress ?: "unknown"

        Log.d(TAG, "SMS from $sender: $fullBody")

        // Keep the process alive until the (potentially multi-minute)
        // headless run finishes: receivers are recreated per broadcast,
        // so the work runs on the app-lifetime scope and this
        // PendingResult is finished in finally on every path below
        // (rule miss included) -- without it Android may reclaim the
        // process as soon as onReceive returns.
        val pending = goAsync()
        // Rules come from Settings > Triggers (TriggerStore). An invalid or
        // empty list simply matches nothing.
        AgentApp.appScope.launch {
            var acquired = false
            try {
                val rule = TriggerStore.firstMatch(context, TriggerSource.SMS, sender, fullBody)
                if (rule != null) {
                    if (!AgentApp.headlessRunGate.tryAcquire()) {
                        Log.d(TAG, "Ignored SMS trigger from $sender (headless agent session already running)")
                        Telemetry.log(context, "sms_trigger_ignored_busy", mapOf("rule" to rule.name))
                        TriggerLog.append(context, TriggerLog.Entry(
                            ts = System.currentTimeMillis(), event = "ignored_busy", pkg = sender,
                            preview = fullBody.take(160)
                        ))
                    } else {
                        acquired = true
                        Log.d(TAG, "Trigger matched: ${rule.name}, starting agent session")
                        Telemetry.log(context, "sms_trigger_matched", mapOf("rule" to rule.name))
                        startAgentSession(context, rule, sender, fullBody)
                    }
                }
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "Trigger handling failed", e)
                Telemetry.logError(context, "SmsTriggerReceiver", e)
            } finally {
                if (acquired) AgentApp.headlessRunGate.release()
                pending.finish()
            }
        }
    }

    private suspend fun startAgentSession(context: Context, rule: TriggerRule, sender: String, body: String) {
        val prompt = rule.renderPrompt(sender, body)

        val invocationId = InvocationStore.start(context, TriggerSource.SMS, rule, sender, body, prompt)
        try {
            val runtime = HeadlessAgentRuntime(
                inferenceConfig = readConfig(context),
                workingDir = context.filesDir.absolutePath,
                appContext = context
            )
            runtime.run(
                sessionId = "sms_${System.currentTimeMillis()}",
                prompt = prompt,
                onComplete = { result ->
                    Log.d(TAG, "Agent session completed: ${result.take(200)}")
                    InvocationStore.finish(context, invocationId, InvocationRecord.STATUS_COMPLETED, result)
                    // Send SMS reply with the result (truncated to SMS limits)
                    try {
                        val reply = result.trim().take(1400) // multi-part safe
                        val sms = android.telephony.SmsManager.getDefault()
                        if (reply.length > 160) {
                            val parts = sms.divideMessage(reply)
                            sms.sendMultipartTextMessage(sender, null, parts, null, null)
                        } else {
                            sms.sendTextMessage(sender, null, reply, null, null)
                        }
                        Log.d(TAG, "SMS reply sent to $sender")
                        Telemetry.log(context, "sms_reply_sent", mapOf("to" to sender))
                    } catch (e: kotlinx.coroutines.CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        Log.e(TAG, "Failed to send SMS reply", e)
                        // Fall back to a notification
                        try {
                            val nm = context.getSystemService(Context.NOTIFICATION_SERVICE) as android.app.NotificationManager
                            val notification = android.app.Notification.Builder(context, "agent_notifications")
                                .setContentTitle("Pocket agent reply")
                                .setContentText(result.take(100))
                                .setSmallIcon(android.R.drawable.ic_dialog_info)
                                .setAutoCancel(true)
                                .build()
                            nm.notify(System.currentTimeMillis().toInt(), notification)
                        } catch (ignored: kotlinx.coroutines.CancellationException) {
                            throw ignored
                        } catch (ignored: Exception) { }
                    }
                }
            )
        } catch (e: kotlinx.coroutines.CancellationException) {
            InvocationStore.finish(context, invocationId, InvocationRecord.STATUS_FAILED, "cancelled")
            throw e
        } catch (e: Exception) {
            Log.e(TAG, "Agent session failed", e)
            InvocationStore.finish(context, invocationId, InvocationRecord.STATUS_FAILED, e.message ?: e::class.java.simpleName)
            Telemetry.logError(context, "SmsTriggerReceiver", e)
        }
    }
}
