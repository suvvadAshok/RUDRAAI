package com.rudra.companion

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.rudra.companion.aicontrol.TaskTimelineScreen
import com.rudra.companion.chat.ChatBubbleItem
import com.rudra.companion.chat.ChatScreen
import com.rudra.companion.devices.DeviceDashboardScreen
import com.rudra.companion.network.PairedDevice
import com.rudra.companion.network.RudraApiClient
import com.rudra.companion.network.TaskDetailDto
import com.rudra.companion.notifications.NotificationHelper
import com.rudra.companion.remote.RustDeskHandoff
import com.rudra.companion.security.CredentialStore
import com.rudra.companion.security.RudraCredentials
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        NotificationHelper.ensureChannels(this)
        val store = CredentialStore(this)

        setContent {
            MaterialTheme {
                RudraCompanionApp(store)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RudraCompanionApp(store: CredentialStore) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var creds by remember { mutableStateOf(store.load()) }
    val api = remember { RudraApiClient { creds } }

    var activeTab by remember { mutableIntStateOf(0) }
    var devices by remember { mutableStateOf<List<PairedDevice>>(emptyList()) }
    var selectedTargetDevice by remember { mutableStateOf<String?>(null) }
    var activeTask by remember { mutableStateOf<TaskDetailDto?>(null) }
    var chatMessages by remember { mutableStateOf<List<ChatBubbleItem>>(emptyList()) }
    var chatConversationId by remember { mutableStateOf<String?>(null) }
    var chatPersona by remember { mutableStateOf("jarvis") }
    var statusMessage by remember { mutableStateOf<String?>(null) }
    var isOffline by remember { mutableStateOf(false) }
    var isBusy by remember { mutableStateOf(false) }

    fun refreshDevices() {
        scope.launch {
            isBusy = true
            api.listDevices().fold(
                onSuccess = {
                    devices = it
                    isOffline = false
                    statusMessage = null
                },
                onFailure = {
                    isOffline = true
                    statusMessage = "Backend unreachable or unpaired: ${it.message}"
                },
            )
            isBusy = false
        }
    }

    LaunchedEffect(creds.deviceId, creds.baseUrl) {
        if (creds.deviceId.isNotBlank()) refreshDevices()
    }

    Scaffold(
        topBar = {
            TopAppBar(title = { Text("RUDRA Control Centre") })
        },
        bottomBar = {
            NavigationBar {
                NavigationBarItem(selected = activeTab == 0, onClick = { activeTab = 0 }, icon = {}, label = { Text("Chat") })
                NavigationBarItem(selected = activeTab == 1, onClick = { activeTab = 1 }, icon = {}, label = { Text("AI Tasks") })
                NavigationBarItem(selected = activeTab == 2, onClick = { activeTab = 2 }, icon = {}, label = { Text("Devices") })
                NavigationBarItem(selected = activeTab == 3, onClick = { activeTab = 3 }, icon = {}, label = { Text("Pairing") })
            }
        },
    ) { padding ->
        Column(modifier = Modifier.padding(padding).fillMaxSize()) {
            if (isOffline) {
                Surface(color = MaterialTheme.colorScheme.errorContainer, modifier = Modifier.fillMaxWidth()) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text("Backend Offline — Manual RustDesk Still Available", style = MaterialTheme.typography.labelMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            TextButton(onClick = ::refreshDevices) { Text("Reconnect") }
                            TextButton(onClick = { RustDeskHandoff.launchRustDesk(context) }) { Text("RustDesk") }
                        }
                    }
                }
            }
            Box(modifier = Modifier.weight(1f)) {
            when (activeTab) {
                0 -> ChatScreen(
                    messages = chatMessages,
                    persona = chatPersona,
                    isBusy = isBusy,
                    isPaired = creds.deviceId.isNotBlank(),
                    statusNote = statusMessage,
                    onPersonaChange = { chatPersona = it },
                    onSendMessage = { text ->
                        scope.launch {
                            isBusy = true
                            val userMsg = ChatBubbleItem(id = "u-${System.currentTimeMillis()}", isUser = true, text = text)
                            chatMessages = chatMessages + userMsg
                            api.sendAgentChat(text, chatPersona, chatConversationId).fold(
                                onSuccess = { reply ->
                                    isOffline = false
                                    statusMessage = null
                                    if (reply.conversationId.isNotBlank()) chatConversationId = reply.conversationId
                                    chatMessages = chatMessages + ChatBubbleItem(
                                        id = "a-${System.currentTimeMillis()}",
                                        isUser = false,
                                        text = reply.response,
                                        tools = reply.toolsExecuted,
                                    )
                                },
                                onFailure = {
                                    statusMessage = "Chat failed: ${it.message}"
                                },
                            )
                            isBusy = false
                        }
                    },
                )

                2 -> DeviceDashboardScreen(
                    devices = devices,
                    selectedDeviceId = selectedTargetDevice,
                    statusMessage = statusMessage,
                    isLoading = isBusy,
                    onRefresh = ::refreshDevices,
                    onSelectDevice = { selectedTargetDevice = it },
                    onRevokeDevice = { id ->
                        scope.launch {
                            api.revokeDevice(id)
                            refreshDevices()
                        }
                    },
                )

                1 -> TaskTimelineScreen(
                    activeTask = activeTask,
                    selectedDeviceId = selectedTargetDevice,
                    statusNote = statusMessage,
                    isBusy = isBusy,
                    onSubmitTask = { goal, mode ->
                        scope.launch {
                            isBusy = true
                            api.createTask(goal, mode, selectedTargetDevice).fold(
                                onSuccess = {
                                    activeTask = it
                                    isOffline = false
                                    statusMessage = null
                                    if (it.status == "awaiting_approval") {
                                        NotificationHelper.notifyTaskEvent(
                                            context,
                                            "Approval Required",
                                            "Task ${it.id.take(8)} awaits your exact confirmation.",
                                        )
                                    } else if (it.status == "failed") {
                                        NotificationHelper.notifyTaskEvent(
                                            context,
                                            "Rudra Task Failed",
                                            it.errorMessage ?: "Task ${it.id.take(8)} failed.",
                                        )
                                    }
                                },
                                onFailure = {
                                    isOffline = true
                                    statusMessage = "Submit failed: ${it.message}"
                                },
                            )
                            isBusy = false
                        }
                    },
                    onRefreshTask = { tid ->
                        scope.launch {
                            api.getTask(tid).onSuccess { activeTask = it }
                        }
                    },
                    onDecideApproval = { tid, ap, decision ->
                        scope.launch {
                            isBusy = true
                            api.decideApproval(tid, ap.id, decision, ap.targetHash).fold(
                                onSuccess = { activeTask = it },
                                onFailure = { statusMessage = "Approval error: ${it.message}" },
                            )
                            isBusy = false
                        }
                    },
                    onCancelTask = { tid ->
                        scope.launch {
                            api.cancelTask(tid).onSuccess { activeTask = it }
                        }
                    },
                    onEmergencyStop = {
                        scope.launch {
                            api.triggerEmergencyStop().fold(
                                onSuccess = { msg ->
                                    statusMessage = msg
                                    activeTask?.let { api.getTask(it.id).onSuccess { t -> activeTask = t } }
                                },
                                onFailure = { statusMessage = "Emergency stop error: ${it.message}" },
                            )
                        }
                    },
                )

                3 -> PairingSettingsScreen(
                    current = creds,
                    statusMessage = statusMessage,
                    onPair = { baseUrl, label, bootstrapToken, hfToken, challengeId, pairingCode ->
                        scope.launch {
                            isBusy = true
                            val updated = creds.copy(
                                baseUrl = baseUrl.trim().trimEnd('/'),
                                hfSpaceToken = hfToken.trim(),
                            )
                            creds = updated
                            store.save(updated)
                            api.pairThisPhone(label, bootstrapToken, challengeId, pairingCode).fold(
                                onSuccess = { (devId, devSecret) ->
                                    val paired = updated.copy(deviceId = devId, deviceSecret = devSecret)
                                    creds = paired
                                    store.save(paired)
                                    isOffline = false
                                    statusMessage = "Paired securely as device ${devId.take(8)}!"
                                    refreshDevices()
                                },
                                onFailure = { statusMessage = "Pairing failed: ${it.message}" },
                            )
                            isBusy = false
                        }
                    },
                    onRotate = {
                        if (creds.deviceId.isNotBlank()) {
                            scope.launch {
                                isBusy = true
                                api.rotateDeviceCredentials(creds.deviceId).fold(
                                    onSuccess = { newSecret ->
                                        val rotated = creds.copy(deviceSecret = newSecret)
                                        creds = rotated
                                        store.save(rotated)
                                        statusMessage = "Rotated signing key securely for ${creds.deviceId.take(8)}."
                                    },
                                    onFailure = { statusMessage = "Rotation failed: ${it.message}" },
                                )
                                isBusy = false
                            }
                        }
                    },
                    onClear = {
                        store.clearDeviceSecret()
                        creds = store.load()
                        statusMessage = "Cleared local device credentials."
                    },
                )
            }
            }
        }
    }
}

@Composable
private fun PairingSettingsScreen(
    current: RudraCredentials,
    statusMessage: String?,
    onPair: (baseUrl: String, label: String, bootstrapToken: String, hfToken: String, challengeId: String, pairingCode: String) -> Unit,
    onRotate: () -> Unit,
    onClear: () -> Unit,
) {
    var baseUrl by remember(current.baseUrl) { mutableStateOf(current.baseUrl) }
    var label by remember { mutableStateOf("My Android Phone") }
    var bootstrapToken by remember { mutableStateOf("") }
    var hfToken by remember(current.hfSpaceToken) { mutableStateOf(current.hfSpaceToken) }
    var challengeId by remember { mutableStateOf("") }
    var pairingCode by remember { mutableStateOf("") }
    val ctx = LocalContext.current

    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text("Pair Android Companion", style = MaterialTheme.typography.titleMedium)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(
                selected = baseUrl.contains(".hf.space", ignoreCase = true),
                onClick = { baseUrl = CredentialStore.DEFAULT_CLOUD_URL },
                label = { Text("Cloud HF Space") },
            )
            FilterChip(
                selected = !baseUrl.contains(".hf.space", ignoreCase = true),
                onClick = { baseUrl = CredentialStore.DEFAULT_TAILSCALE_URL },
                label = { Text("Tailscale Local") },
            )
        }
        OutlinedTextField(value = baseUrl, onValueChange = { baseUrl = it }, label = { Text("Rudra Backend URL") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = label, onValueChange = { label = it }, label = { Text("Phone Label") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = bootstrapToken, onValueChange = { bootstrapToken = it }, label = { Text("RUDRA_API_TOKEN (bootstrap)") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = hfToken, onValueChange = { hfToken = it }, label = { Text("HF Token (only if Space is Private)") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = challengeId, onValueChange = { challengeId = it }, label = { Text("Challenge ID (optional one-time)") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = pairingCode, onValueChange = { pairingCode = it }, label = { Text("Pairing Code (optional one-time)") }, modifier = Modifier.fillMaxWidth())

        Button(
            onClick = { onPair(baseUrl, label, bootstrapToken, hfToken, challengeId, pairingCode) },
            enabled = baseUrl.isNotBlank() && bootstrapToken.isNotBlank(),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("Pair Device & Store Encrypted Key")
        }

        if (current.deviceId.isNotBlank()) {
            Text("Paired Device ID: ${current.deviceId}", style = MaterialTheme.typography.labelMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = onRotate) { Text("Rotate Key") }
                OutlinedButton(onClick = onClear) { Text("Clear Local Credentials") }
            }
        }

        OutlinedButton(
            onClick = {
                val url = "https://github.com/suvvadAshok/RUDRAAI/releases/latest/download/rudra-companion-cloud.apk"
                runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
            },
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("Download Latest APK Update")
        }

        statusMessage?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
    }
}
