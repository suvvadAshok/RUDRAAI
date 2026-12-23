package com.rudra.companion.network

import com.rudra.companion.security.RequestSigner
import com.rudra.companion.security.RudraCredentials
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class PairedDevice(
    val id: String,
    val label: String,
    val deviceType: String,
    val status: String,
    val online: Boolean,
    val connectedViaWs: Boolean,
)

data class TaskStepDto(
    val id: String,
    val sequence: Int,
    val toolName: String,
    val riskTier: String,
    val status: String,
    val expectedResult: String,
    val errorMessage: String?,
)

data class ApprovalDto(
    val id: String,
    val stepId: String,
    val toolName: String,
    val summary: String,
    val targetSummary: String,
    val targetHash: String,
    val effectSummary: String,
    val riskTier: String,
    val decision: String,
    val expiresAt: String,
)

data class TaskDetailDto(
    val id: String,
    val goal: String,
    val status: String,
    val mode: String,
    val resultSummary: String?,
    val errorMessage: String?,
    val steps: List<TaskStepDto>,
    val approvals: List<ApprovalDto>,
)

data class ChatReplyDto(
    val conversationId: String,
    val response: String,
    val toolsExecuted: List<String>,
    val model: String,
)

class RudraApiClient(private val credsProvider: () -> RudraCredentials) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .build()

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    private suspend fun signedRequest(
        method: String,
        path: String,
        body: JSONObject? = null,
        bootstrapToken: String? = null,
    ): Result<JSONObject> = withContext(Dispatchers.IO) {
        val creds = credsProvider()
        val url = "${creds.baseUrl.trimEnd('/')}$path"
        val bodyBytes = body?.toString()?.toByteArray(Charsets.UTF_8) ?: ByteArray(0)

        val builder = Request.Builder().url(url)
        // If connecting to a Private Hugging Face Space, attach HF Space bearer token via Authorization
        // while using X-Rudra-Token or per-device HMAC headers for Rudra's own API auth.
        if (creds.hfSpaceToken.isNotBlank() && url.contains(".hf.space", ignoreCase = true)) {
            builder.header("Authorization", "Bearer ${creds.hfSpaceToken.trim()}")
        }
        if (!bootstrapToken.isNullOrBlank()) {
            builder.header("X-Rudra-Token", bootstrapToken.trim())
            if (creds.hfSpaceToken.isBlank()) {
                builder.header("Authorization", "Bearer ${bootstrapToken.trim()}")
            }
        } else if (creds.deviceId.isNotBlank() && creds.deviceSecret.isNotBlank()) {
            val signed = RequestSigner.signHeaders(
                deviceId = creds.deviceId,
                deviceSecret = creds.deviceSecret,
                method = method,
                path = path,
                bodyBytes = bodyBytes,
            )
            signed.forEach { (k, v) -> builder.header(k, v) }
        }

        when (method.uppercase()) {
            "GET" -> builder.get()
            "POST" -> builder.post(bodyBytes.toRequestBody(jsonMedia))
            else -> builder.method(method.uppercase(), bodyBytes.toRequestBody(jsonMedia))
        }

        try {
            http.newCall(builder.build()).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    return@withContext Result.failure(IllegalStateException("HTTP ${resp.code}: $text"))
                }
                Result.success(if (text.isBlank()) JSONObject() else JSONObject(text))
            }
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    suspend fun pairThisPhone(
        label: String,
        bootstrapApiToken: String,
        challengeId: String? = null,
        pairingCode: String? = null,
    ): Result<Pair<String, String>> {
        val payload = JSONObject().put("label", label).put("device_type", "android")
        if (!challengeId.isNullOrBlank() && !pairingCode.isNullOrBlank()) {
            payload.put("challenge_id", challengeId.trim()).put("pairing_code", pairingCode.trim())
        }
        return signedRequest("POST", "/api/v2/devices/pair", payload, bootstrapToken = bootstrapApiToken).map { json ->
            val id = json.getJSONObject("device").getString("id")
            val secret = json.getString("device_secret")
            id to secret
        }
    }

    suspend fun rotateDeviceCredentials(deviceId: String): Result<String> {
        return signedRequest("POST", "/api/v2/devices/$deviceId/rotate", JSONObject()).map { json ->
            json.getString("device_secret")
        }
    }

    suspend fun listDevices(): Result<List<PairedDevice>> {
        return signedRequest("GET", "/api/v2/devices").map { json ->
            val arr = json.optJSONArray("devices") ?: JSONArray()
            (0 until arr.length()).map { i ->
                val o = arr.getJSONObject(i)
                PairedDevice(
                    id = o.getString("id"),
                    label = o.getString("label"),
                    deviceType = o.optString("device_type", "windows_agent"),
                    status = o.optString("status", "active"),
                    online = o.optBoolean("online", false),
                    connectedViaWs = o.optBoolean("connected_via_ws", false),
                )
            }
        }
    }

    suspend fun revokeDevice(deviceId: String): Result<Unit> {
        return signedRequest("POST", "/api/v2/devices/$deviceId/revoke", JSONObject()).map { }
    }

    suspend fun createTask(goal: String, mode: String, targetDeviceId: String?): Result<TaskDetailDto> {
        val payload = JSONObject()
            .put("goal", goal)
            .put("mode", mode)
        if (!targetDeviceId.isNullOrBlank()) {
            payload.put("target_device_id", targetDeviceId)
        }
        return signedRequest("POST", "/api/v2/tasks", payload).map(::parseTask)
    }

    suspend fun getTask(taskId: String): Result<TaskDetailDto> {
        return signedRequest("GET", "/api/v2/tasks/$taskId").map(::parseTask)
    }

    suspend fun decideApproval(
        taskId: String,
        approvalId: String,
        decision: String,
        expectedTargetHash: String,
    ): Result<TaskDetailDto> {
        val payload = JSONObject()
            .put("approval_id", approvalId)
            .put("decision", decision)
            .put("expected_target_hash", expectedTargetHash)
        return signedRequest("POST", "/api/v2/tasks/$taskId/approve", payload).map(::parseTask)
    }

    suspend fun cancelTask(taskId: String): Result<TaskDetailDto> {
        val payload = JSONObject().put("reason", "Cancelled from Android Companion")
        return signedRequest("POST", "/api/v2/tasks/$taskId/cancel", payload).map(::parseTask)
    }

    suspend fun triggerEmergencyStop(): Result<String> {
        return signedRequest("POST", "/api/v2/emergency-stop", JSONObject()).map {
            it.optString("message", "Emergency stop activated.")
        }
    }

    suspend fun sendAgentChat(
        message: String,
        persona: String = "jarvis",
        conversationId: String? = null,
    ): Result<ChatReplyDto> {
        val payload = JSONObject()
            .put("message", message)
            .put("persona", persona)
        if (!conversationId.isNullOrBlank()) {
            payload.put("conversation_id", conversationId)
        }
        return signedRequest("POST", "/api/v1/agent/chat", payload).map { json ->
            val toolsArr = json.optJSONArray("tools_executed") ?: JSONArray()
            val tools = (0 until toolsArr.length()).mapNotNull { i ->
                toolsArr.optJSONObject(i)?.optString("tool")?.ifBlank { null }
            }
            ChatReplyDto(
                conversationId = json.optString("conversation_id", ""),
                response = json.optString("response", "Done."),
                toolsExecuted = tools,
                model = json.optString("model", ""),
            )
        }
    }

    private fun parseTask(json: JSONObject): TaskDetailDto {
        val stepsArr = json.optJSONArray("steps") ?: JSONArray()
        val steps = (0 until stepsArr.length()).map { i ->
            val s = stepsArr.getJSONObject(i)
            TaskStepDto(
                id = s.getString("id"),
                sequence = s.getInt("sequence"),
                toolName = s.getString("tool_name"),
                riskTier = s.optString("risk_tier", "R1"),
                status = s.optString("status", "pending"),
                expectedResult = s.optString("expected_result", ""),
                errorMessage = s.optString("error_message").ifBlank { null },
            )
        }
        val appArr = json.optJSONArray("approvals") ?: JSONArray()
        val approvals = (0 until appArr.length()).map { i ->
            val a = appArr.getJSONObject(i)
            ApprovalDto(
                id = a.getString("id"),
                stepId = a.getString("step_id"),
                toolName = a.getString("tool_name"),
                summary = a.optString("summary", ""),
                targetSummary = a.optString("target_summary", ""),
                targetHash = a.optString("target_hash", ""),
                effectSummary = a.optString("effect_summary", ""),
                riskTier = a.optString("risk_tier", "R2"),
                decision = a.optString("decision", "pending"),
                expiresAt = a.optString("expires_at", ""),
            )
        }
        return TaskDetailDto(
            id = json.getString("id"),
            goal = json.getString("goal"),
            status = json.getString("status"),
            mode = json.optString("mode", "guide"),
            resultSummary = json.optString("result_summary").ifBlank { null },
            errorMessage = json.optString("error_message").ifBlank { null },
            steps = steps,
            approvals = approvals,
        )
    }
}
