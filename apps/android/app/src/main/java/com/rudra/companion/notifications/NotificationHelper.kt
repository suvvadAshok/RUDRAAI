package com.rudra.companion.notifications

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build

object NotificationHelper {
    const val CHANNEL_APPROVALS = "rudra_approvals"

    fun ensureChannels(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val ch = NotificationChannel(
                CHANNEL_APPROVALS,
                "RUDRA Approvals & Task Alerts",
                NotificationManager.IMPORTANCE_HIGH,
            ).apply {
                description = "Exact-action approval requests and completed task summaries."
            }
            mgr.createNotificationChannel(ch)
        }
    }
}
