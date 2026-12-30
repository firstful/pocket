package com.sutliff.pocket.triggers

import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.util.Log
import com.sutliff.pocket.datastore.getPermissionOptIns
import com.sutliff.pocket.datastore.readConfig
import com.sutliff.pocket.runtime.HeadlessAgentRuntime
import com.sutliff.pocket.telemetry.Telemetry
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

class NotificationTriggerService : NotificationListenerService() {

    private val TAG = "NotificationTriggerService"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val sessionRunning = AtomicBoolean(false)
    private val recent = ConcurrentHashMap<String, Long>()

    // Bounds queued decisions (task 79): a Service is a singleton
    // instance, so this one gate covers every posted notification.
    // The slot is claimed on the callback thread BEFORE the decision
    // coroutine is launched, so a notification flood drops (and logs)
    // here instead of queueing unbounded decision coroutines.
    private val decisionGate = NotificationDecisionGate()

    // Serializes the opt-in / rule-match / dedupe / rate-limit / CAS decision
    // so concurrent notifications cannot race it now that the suspending
    // DataStore reads run asynchronously on scope (task 66). The lock is
    // only held for the decision itself: the agent run is launched inside
    // startAgentSession and does not hold it.
    private val decisionMutex = Mutex()

    companion object {
        /** Deliberate command token default lives in TriggerStore. */
        private const val DEDUPE_WINDOW_MS = 120_000L
        private const val MIN_INTERVAL_MS = 10_000L
        @Volatile private var lastHandledAtMs: Long = 0L
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null) return

        val pkg = sbn.packageName ?: return
        if (pkg == packageName) return // never react to our own notifications

        val extras = sbn.notification?.extras
        val title = extras?.getCharSequence("android.title")?.toString()?.trim().orEmpty()
        val text = extras?.getCharSequence("android.text")?.toString()?.trim().orEmpty()
        val fullText = "$title $text".trim()
        if (fullText.isBlank()) return

        // Claim the single decision slot before launching: the busy
        // path returns here and never launches, so the finally release
        // inside the launched coroutine can only free this decision's
        // own hold. Deliberately no TriggerLog/telemetry record on the
        // busy path -- a per-drop file write would let a flood force
        // work per notification, defeating the bound.
        if (!decisionGate.tryAcquire()) {
            Log.d(TAG, "Ignored notification from $pkg (notification decision already in flight)")
            return
        }

        // Capture the fields the async decision needs before handing off:
        // the DataStore reads below (opt-in flag, then trigger rules) are
        // suspending, so they must not block this listener callback thread.
        val notificationKey = sbn.key
        scope.launch {
            try {
                handleNotification(pkg, notificationKey, fullText)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "Notification handling failed", e)
            } finally {
                decisionGate.release()
            }
        }
    }

    private suspend fun handleNotification(pkg: String, notificationKey: String?, fullText: String) {
        decisionMutex.withLock {
            // Opt-in gate (todo #424): notification triggers are DISABLED BY DEFAULT.
            // Both the DataStore flag AND the system Notification Listener grant are
            // required; Settings > Permissions explains the blast radius.
            val optIn = try {
                getPermissionOptIns(applicationContext)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                null
            }
            if (optIn?.notificationListenerEnabled != true ||
                !com.sutliff.pocket.permissions.NotificationOptIns.isListenerEnabled(applicationContext)
            ) {
                Log.d(TAG, "Notification received but notification opt-in off — ignoring")
                return@withLock
            }

            // Rules come from Settings > Triggers (TriggerStore). The default rule
            // keeps the explicit command-token behaviour (@pocket /pocket !pocket
            // !agent), which avoids firing on casual mentions of "pocket"/"agent".
            val rule = TriggerStore.firstMatch(applicationContext, TriggerSource.NOTIFICATION, pkg, fullText)
            if (rule == null) {
                Log.d(TAG, "Ignored notification from $pkg (no matching trigger rule)")
                return@withLock
            }

            val dedupeKey = "$pkg|$notificationKey|${fullText.hashCode()}"
            val now = System.currentTimeMillis()
            val last = recent[dedupeKey]
            if (last != null && (now - last) < DEDUPE_WINDOW_MS) {
                Log.d(TAG, "Ignored duplicate notification from $pkg within dedupe window")
                TriggerLog.append(applicationContext, TriggerLog.Entry(
                    ts = now, event = "ignored_duplicate", pkg = pkg, preview = fullText.take(160)
                ))
                return@withLock
            }
            if ((now - lastHandledAtMs) < MIN_INTERVAL_MS) {
                Log.d(TAG, "Ignored notification from $pkg (rate limited)")
                TriggerLog.append(applicationContext, TriggerLog.Entry(
                    ts = now, event = "ignored_rate_limited", pkg = pkg, preview = fullText.take(160)
                ))
                return@withLock
            }
            if (!sessionRunning.compareAndSet(false, true)) {
                Log.d(TAG, "Ignored notification from $pkg (agent session already running)")
                TriggerLog.append(applicationContext, TriggerLog.Entry(
                    ts = now, event = "ignored_busy", pkg = pkg, preview = fullText.take(160)
                ))
                return@withLock
            }

            recent[dedupeKey] = now
            lastHandledAtMs = now
            // best-effort prune
            if (recent.size > 200) {
                val cutoff = now - DEDUPE_WINDOW_MS
                recent.entries.removeIf { it.value < cutoff }
            }

            Log.d(TAG, "Notification trigger matched from $pkg: ${fullText.take(120)}")
            Telemetry.log(applicationContext, "notification_trigger_matched", mapOf("rule" to "command_token", "pkg" to pkg))
            TriggerLog.append(applicationContext, TriggerLog.Entry(
                ts = now, event = "matched", pkg = pkg, preview = fullText.take(160)
            ))

            startAgentSession(rule, pkg, fullText)
        }
    }

    private fun startAgentSession(rule: TriggerRule, pkg: String, fullText: String) {
        scope.launch {
            val prompt = rule.renderPrompt(pkg, fullText)
            val invocationId = InvocationStore.start(
                applicationContext, TriggerSource.NOTIFICATION, rule, pkg, fullText, prompt
            )
            try {
                val config = readConfig(applicationContext)
                val runtime = HeadlessAgentRuntime(
                    inferenceConfig = config,
                    workingDir = applicationContext.filesDir.absolutePath,
                    appContext = applicationContext
                )
                TriggerLog.append(applicationContext, TriggerLog.Entry(
                    ts = System.currentTimeMillis(), event = "agent_started", pkg = pkg, preview = fullText.take(160)
                ))
                runtime.run(
                    sessionId = "notif_${System.currentTimeMillis()}",
                    prompt = prompt,
                    onComplete = { agentResult ->
                        Log.d(TAG, "Agent session completed: ${agentResult.take(200)}")
                        InvocationStore.finish(applicationContext, invocationId, InvocationRecord.STATUS_COMPLETED, agentResult)
                        TriggerLog.append(applicationContext, TriggerLog.Entry(
                            ts = System.currentTimeMillis(), event = "agent_completed", pkg = pkg,
                            preview = fullText.take(120), detail = agentResult.take(300)
                        ))
                        // Post a notification with the result
                        try {
                            val nm = getSystemService(NOTIFICATION_SERVICE) as android.app.NotificationManager
                            val channel = "agent_notifications"
                            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                                nm.createNotificationChannel(
                                    android.app.NotificationChannel(channel, "Agent", android.app.NotificationManager.IMPORTANCE_DEFAULT)
                                )
                            }
                            val notification = android.app.Notification.Builder(applicationContext, channel)
                                .setContentTitle("Pocket agent reply")
                                .setContentText(agentResult.take(100))
                                .setSmallIcon(android.R.drawable.ic_dialog_info)
                                .setAutoCancel(true)
                                .build()
                            nm.notify(System.currentTimeMillis().toInt(), notification)
                        } catch (ignored: kotlinx.coroutines.CancellationException) {
                            throw ignored
                        } catch (ignored: Exception) { }
                    }
                )
            } catch (e: kotlinx.coroutines.CancellationException) {
                InvocationStore.finish(applicationContext, invocationId, InvocationRecord.STATUS_FAILED, "cancelled")
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "Agent session failed", e)
                InvocationStore.finish(applicationContext, invocationId, InvocationRecord.STATUS_FAILED, e.message ?: e::class.java.simpleName)
                Telemetry.logError(applicationContext, "NotificationTriggerService", e)
                TriggerLog.append(applicationContext, TriggerLog.Entry(
                    ts = System.currentTimeMillis(), event = "agent_failed", pkg = pkg,
                    preview = fullText.take(120), detail = (e.message ?: e::class.java.simpleName).take(300)
                ))
            } finally {
                sessionRunning.set(false)
            }
        }
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }
}
