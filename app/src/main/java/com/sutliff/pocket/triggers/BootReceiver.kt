package com.sutliff.pocket.triggers

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.sutliff.pocket.AgentApp
import com.sutliff.pocket.bridge.AgentBridgeService
import com.sutliff.pocket.telemetry.Telemetry

class BootReceiver : BroadcastReceiver() {
    private val TAG = "BootReceiver"

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            Log.d(TAG, "Boot completed, starting AgentBridgeService")
            Telemetry.log(context, "boot_completed")
            // Guarded start (task 125): on Android 12+ a background
            // BroadcastReceiver start can be rejected with
            // BackgroundServiceStartNotAllowedException and throw here,
            // crashing the process at boot with no retry. Mirror the
            // AgentApp.onCreate shape: log the rejection and flag
            // AgentApp.bridgeStartPending so MainActivity retries the
            // start once the app is foreground.
            try {
                context.startService(Intent(context, AgentBridgeService::class.java))
            } catch (e: Exception) {
                Telemetry.logError(context, "bridge_start_blocked", e)
                AgentApp.bridgeStartPending = true
            }
        }
    }
}