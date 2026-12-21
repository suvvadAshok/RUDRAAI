package com.rudra.companion.remote

import android.content.Context
import android.content.Intent
import android.net.Uri

/**
 * Path A — Manual Remote Desktop Handoff (RustDesk).
 * Deliberately independent of Rudra's AI backend so manual access always works even if AI is offline.
 */
object RustDeskHandoff {
    private const val RUSTDESK_PACKAGE = "com.carriez.flutter_hbb"

    fun launchRustDesk(context: Context, handoffUri: String = "rustdesk://connect"): Result<String> {
        return try {
            val launchIntent = context.packageManager.getLaunchIntentForPackage(RUSTDESK_PACKAGE)
            if (launchIntent != null) {
                launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(launchIntent)
                Result.success("Opened RustDesk for independent manual remote control.")
            } else {
                val uriIntent = Intent(Intent.ACTION_VIEW, Uri.parse(handoffUri)).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(uriIntent)
                Result.success("Launched RustDesk URI handoff.")
            }
        } catch (e: Exception) {
            Result.failure(
                IllegalStateException(
                    "RustDesk is not installed on this Android phone. Install RustDesk + Tailscale per docs/remote-access-runbook.md."
                )
            )
        }
    }
}
