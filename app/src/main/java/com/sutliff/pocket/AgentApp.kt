package com.sutliff.pocket

import android.app.Activity
import android.app.Application
import android.content.Intent
import java.lang.ref.WeakReference
import com.sutliff.pocket.bridge.AgentBridgeService
import com.sutliff.pocket.datastore.seedConfigBlocking
import com.sutliff.pocket.telemetry.Telemetry
import com.sutliff.pocket.triggers.HeadlessRunGate
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

class AgentApp : Application() {

    override fun onCreate() {
        super.onCreate()
        instance = this
        // Apply a build-time seed config (assets/config.seed.json) if present & new.
        // No-op on the public build (no asset). See datastore/SeedConfig.kt.
        seedConfigBlocking(this)
        Telemetry.log(this, "app_create")
        // Start the bridge service on app launch. On Android 12+ this can be
        // rejected when the process is restored in the background (install /
        // update restore) — BackgroundServiceStartNotAllowedException. Catch it
        // and let MainActivity retry once the app is actually foreground.
        bridgeStartPending = try {
            startService(Intent(this, AgentBridgeService::class.java))
            false
        } catch (e: Exception) {
            Telemetry.logError(this, "bridge_start_blocked", e)
            true
        }
    }

    companion object {
        @Volatile
        var instance: AgentApp? = null
        /** Foreground Activity (if any) — used to host detached WebViews so
         *  their renderer is not suspended (see WebTools). */
        @Volatile
        var foregroundActivity: WeakReference<Activity>? = null
        /** Set when the initial service start was rejected; retried from MainActivity.onResume. */
        @Volatile
        var bridgeStartPending: Boolean = false
        /** App-lifetime scope for async BroadcastReceiver work (task 64).
         *  Receivers are recreated per broadcast, so work launched on an
         *  instance scope dies with the instance; this scope outlives them
         *  (paired with goAsync()/finish() so the process is kept alive
         *  until the launched block completes). */
        val appScope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        /** Shared one-at-a-time gate for receiver-started headless runs
         *  (task 75). Receivers are recreated per broadcast, so the gate
         *  must live here at app lifetime: SmsTriggerReceiver and
         *  CallReceiver tryAcquire() after a rule match (busy triggers
         *  are dropped) and release() in finally only if acquired. */
        val headlessRunGate: HeadlessRunGate = HeadlessRunGate()
    }
}
