package com.rudra.companion.chat

import android.app.Activity
import android.content.Intent
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

data class ChatBubbleItem(
    val id: String,
    val isUser: Boolean,
    val text: String,
    val tools: List<String> = emptyList(),
)

/**
 * Natural-language conversational Chat screen powered by /api/v1/agent/chat.
 * Automatically controls the connected Windows laptop when laptop tools are requested.
 */
@Composable
fun ChatScreen(
    messages: List<ChatBubbleItem>,
    persona: String,
    isBusy: Boolean,
    isPaired: Boolean,
    statusNote: String?,
    onPersonaChange: (String) -> Unit,
    onSendMessage: (String) -> Unit,
) {
    var inputText by remember { mutableStateOf("") }

    val voiceLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            val spoken = result.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()
            if (!spoken.isNullOrBlank()) {
                inputText = spoken
            }
        }
    }

    val quickPrompts = listOf(
        "Check my laptop system status",
        "List running apps on my laptop",
        "Give me my daily briefing",
        "Play Telugu melody songs on YouTube",
    )

    Column(modifier = Modifier.fillMaxSize().padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Persona:", style = MaterialTheme.typography.labelLarge)
            FilterChip(
                selected = persona == "jarvis",
                onClick = { onPersonaChange("jarvis") },
                label = { Text("Jarvis") },
            )
            FilterChip(
                selected = persona == "companion",
                onClick = { onPersonaChange("companion") },
                label = { Text("Companion") },
            )
        }

        if (!isPaired) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)) {
                Text(
                    "Open the Pairing tab first to connect your phone to RUDRA.",
                    modifier = Modifier.padding(12.dp),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }

        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            items(quickPrompts) { prompt ->
                AssistChip(
                    onClick = {
                        if (!isBusy && isPaired) onSendMessage(prompt)
                    },
                    label = { Text(prompt) },
                )
            }
        }

        LazyColumn(
            modifier = Modifier.weight(1f).fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (messages.isEmpty()) {
                item {
                    OutlinedCard(modifier = Modifier.fillMaxWidth()) {
                        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text("Talk to RUDRA", style = MaterialTheme.typography.titleMedium)
                            Text(
                                "Type or speak any instruction — ask questions, check news/stocks, set alarms, or control your connected Windows laptop.",
                                style = MaterialTheme.typography.bodySmall,
                            )
                        }
                    }
                }
            }
            items(messages, key = { it.id }) { msg ->
                val container = if (msg.isUser) {
                    MaterialTheme.colorScheme.primaryContainer
                } else {
                    MaterialTheme.colorScheme.surfaceVariant
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = if (msg.isUser) Arrangement.End else Arrangement.Start,
                ) {
                    Card(
                        colors = CardDefaults.cardColors(containerColor = container),
                        modifier = Modifier.fillMaxWidth(0.88f),
                    ) {
                        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(
                                if (msg.isUser) "You" else "RUDRA (${persona.replaceFirstChar { it.uppercase() }})",
                                style = MaterialTheme.typography.labelSmall,
                            )
                            if (msg.tools.isNotEmpty()) {
                                Text(
                                    "Tools: ${msg.tools.joinToString(", ")}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                            Text(msg.text, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }
        }

        statusNote?.let {
            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedTextField(
                value = inputText,
                onValueChange = { inputText = it },
                placeholder = { Text("Message RUDRA...") },
                modifier = Modifier.weight(1f),
                maxLines = 3,
            )
            OutlinedButton(
                onClick = {
                    val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                        putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak to RUDRA")
                    }
                    runCatching { voiceLauncher.launch(intent) }
                },
                enabled = !isBusy && isPaired,
            ) {
                Text("Mic")
            }
            Button(
                onClick = {
                    val clean = inputText.trim()
                    if (clean.isNotEmpty()) {
                        inputText = ""
                        onSendMessage(clean)
                    }
                },
                enabled = !isBusy && isPaired && inputText.isNotBlank(),
            ) {
                Text(if (isBusy) "..." else "Send")
            }
        }
    }
}
