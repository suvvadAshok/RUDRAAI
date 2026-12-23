package com.rudra.companion.aicontrol

import android.app.Activity
import android.content.Intent
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.rudra.companion.network.ApprovalDto
import com.rudra.companion.network.TaskDetailDto

/**
 * Ticket 15 — AI Control Timeline, Exact-Action Approval Inbox, Cancel & Global Emergency Stop.
 */
@Composable
fun TaskTimelineScreen(
    activeTask: TaskDetailDto?,
    selectedDeviceId: String?,
    statusNote: String?,
    isBusy: Boolean,
    onSubmitTask: (goal: String, mode: String) -> Unit,
    onRefreshTask: (taskId: String) -> Unit,
    onDecideApproval: (taskId: String, approval: ApprovalDto, decision: String) -> Unit,
    onCancelTask: (taskId: String) -> Unit,
    onEmergencyStop: () -> Unit,
) {
    var goalInput by remember { mutableStateOf("") }
    var selectedMode by remember { mutableStateOf("guide") }

    val voiceLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val spoken = result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
            if (!spoken.isNullOrBlank()) {
                goalInput = spoken
            }
        }
    }

    Column(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        // Persistent Global Emergency Stop control (Blueprint Section 5 & 9)
        Button(
            onClick = onEmergencyStop,
            colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("EMERGENCY STOP — Cancel Active Work & Block Queue")
        }

        OutlinedTextField(
            value = goalInput,
            onValueChange = { goalInput = it },
            label = { Text("Ask Rudra to run a bounded task") },
            placeholder = { Text("e.g., Check system status and list running apps") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = false,
            maxLines = 3,
        )

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("guide", "dry_run", "drive").forEach { mode ->
                FilterChip(
                    selected = selectedMode == mode,
                    onClick = { selectedMode = mode },
                    label = { Text(mode.uppercase()) },
                )
            }
        }

        Text(
            "Target Laptop: ${selectedDeviceId?.take(8) ?: "Backend Local"}",
            style = MaterialTheme.typography.labelSmall,
        )

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedButton(
                onClick = {
                    val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                        putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak a bounded Rudra command")
                    }
                    runCatching { voiceLauncher.launch(intent) }
                },
                enabled = !isBusy,
            ) {
                Text("Voice Input")
            }
            Button(
                onClick = {
                    if (goalInput.isNotBlank()) {
                        onSubmitTask(goalInput.trim(), selectedMode)
                    }
                },
                enabled = !isBusy && goalInput.isNotBlank(),
                modifier = Modifier.weight(1f),
            ) {
                Text(if (isBusy) "Working..." else "Submit (${selectedMode.uppercase()})")
            }
        }

        statusNote?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.secondary)
        }

        activeTask?.let { task ->
            HorizontalDivider()
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Task ${task.id.take(8)} • ${task.status.uppercase()}", style = MaterialTheme.typography.titleMedium)
                Row {
                    TextButton(onClick = { onRefreshTask(task.id) }) { Text("Refresh") }
                    if (task.status !in listOf("completed", "failed", "cancelled")) {
                        TextButton(onClick = { onCancelTask(task.id) }) {
                            Text("Cancel", color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
            }

            task.resultSummary?.let { Text("Result: $it", style = MaterialTheme.typography.bodySmall) }
            task.errorMessage?.let {
                Text("Error: $it", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            }

            // Pending Exact-Action Approvals
            val pendingApprovals = task.approvals.filter { it.decision == "pending" }
            pendingApprovals.forEach { ap ->
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)) {
                    Column(modifier = Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Approval Required (${ap.riskTier}): ${ap.summary}", style = MaterialTheme.typography.titleSmall)
                        Text("Tool: ${ap.toolName}", style = MaterialTheme.typography.bodySmall)
                        Text("Target: ${ap.targetSummary}", style = MaterialTheme.typography.bodySmall)
                        Text("Effect: ${ap.effectSummary}", style = MaterialTheme.typography.bodySmall)
                        Text("Hash: ${ap.targetHash.take(12)} • Expires: ${ap.expiresAt}", style = MaterialTheme.typography.labelSmall)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { onDecideApproval(task.id, ap, "approved") }) {
                                Text("Approve Exact Action")
                            }
                            OutlinedButton(onClick = { onDecideApproval(task.id, ap, "denied") }) {
                                Text("Deny")
                            }
                        }
                    }
                }
            }

            // Step Timeline
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.weight(1f)) {
                items(task.steps, key = { it.id }) { step ->
                    OutlinedCard(modifier = Modifier.fillMaxWidth()) {
                        Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(
                                "#${step.sequence} ${step.toolName} (${step.riskTier}) — ${step.status.uppercase()}",
                                style = MaterialTheme.typography.titleSmall,
                            )
                            Text("Expected: ${step.expectedResult}", style = MaterialTheme.typography.bodySmall)
                            step.errorMessage?.let {
                                Text("Note: $it", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
                            }
                        }
                    }
                }
            }
        }
    }
}
