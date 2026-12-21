package com.rudra.companion.devices

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.rudra.companion.network.PairedDevice
import com.rudra.companion.remote.RustDeskHandoff

/**
 * Ticket 14 — Device Dashboard: paired device list, live online/offline status,
 * revocation, and independent manual remote desktop handoff to RustDesk.
 */
@Composable
fun DeviceDashboardScreen(
    devices: List<PairedDevice>,
    selectedDeviceId: String?,
    statusMessage: String?,
    isLoading: Boolean,
    onRefresh: () -> Unit,
    onSelectDevice: (String) -> Unit,
    onRevokeDevice: (String) -> Unit,
) {
    val context = LocalContext.current
    var handoffNote by remember { mutableStateOf<String?>(null) }

    Column(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        // Path A — Independent Manual Remote Desktop (works even if Rudra AI is stopped)
        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)) {
            Column(modifier = Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Path A — Manual Remote Desktop", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Connect directly to your Windows laptop via Tailscale + RustDesk. Independent of Rudra AI backend.",
                    style = MaterialTheme.typography.bodySmall,
                )
                Button(
                    onClick = {
                        handoffNote = RustDeskHandoff.launchRustDesk(context).fold(
                            onSuccess = { it },
                            onFailure = { it.message ?: "Unable to launch RustDesk." },
                        )
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Open RustDesk Manual Session")
                }
                handoffNote?.let { Text(it, style = MaterialTheme.typography.labelSmall) }
            }
        }

        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text("Paired Devices (${devices.size})", style = MaterialTheme.typography.titleMedium)
            TextButton(onClick = onRefresh, enabled = !isLoading) {
                Text(if (isLoading) "Refreshing..." else "Refresh")
            }
        }

        statusMessage?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        }

        if (devices.isEmpty()) {
            Text(
                "No paired devices found yet. Pair this phone in the Pairing tab or start your Windows Agent.",
                style = MaterialTheme.typography.bodyMedium,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(devices, key = { it.id }) { dev ->
                    val isSelected = dev.id == selectedDeviceId
                    ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                Text(dev.label, style = MaterialTheme.typography.titleSmall)
                                val badge = when {
                                    dev.status != "active" -> "REVOKED"
                                    dev.online -> "ONLINE (WS)"
                                    else -> "OFFLINE"
                                }
                                Text(
                                    badge,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (dev.online) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                                )
                            }
                            Text("Type: ${dev.deviceType} • ID: ${dev.id.take(8)}", style = MaterialTheme.typography.bodySmall)
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                if (dev.status == "active" && dev.deviceType == "windows_agent") {
                                    OutlinedButton(onClick = { onSelectDevice(dev.id) }) {
                                        Text(if (isSelected) "Target Selected" else "Select as AI Target")
                                    }
                                }
                                if (dev.status == "active") {
                                    TextButton(onClick = { onRevokeDevice(dev.id) }) {
                                        Text("Revoke", color = MaterialTheme.colorScheme.error)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
