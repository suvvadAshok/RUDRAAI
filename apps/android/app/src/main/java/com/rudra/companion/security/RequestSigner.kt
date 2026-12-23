package com.rudra.companion.security

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * Canonical HMAC-SHA256 request signer matching `apps/backend/app/safety/devices.py`.
 * Format: "{timestamp}.{nonce}.{METHOD}.{path}.{sha256(body)}"
 */
object RequestSigner {
    private val random = SecureRandom()

    fun sha256Hex(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        return digest.joinToString("") { "%02x".format(it) }
    }

    fun generateNonce(): String {
        val bytes = ByteArray(12)
        random.nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    fun signHeaders(
        deviceId: String,
        deviceSecret: String,
        method: String,
        path: String,
        bodyBytes: ByteArray = ByteArray(0),
    ): Map<String, String> {
        val ts = (System.currentTimeMillis() / 1000L).toString()
        val nonce = generateNonce()
        val bodyHash = sha256Hex(bodyBytes)
        val canonical = "$ts.$nonce.${method.uppercase()}.$path.$bodyHash"

        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(deviceSecret.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        val sig = mac.doFinal(canonical.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }

        return mapOf(
            "X-Device-Id" to deviceId,
            "X-Timestamp" to ts,
            "X-Nonce" to nonce,
            "X-Signature" to sig,
        )
    }
}

data class RudraCredentials(
    val baseUrl: String,
    val deviceId: String,
    val deviceSecret: String,
    val hfSpaceToken: String = "",
)

class CredentialStore(context: Context) {
    companion object {
        const val DEFAULT_CLOUD_URL = "https://suvvada1403-rudra-ai.hf.space"
        const val DEFAULT_TAILSCALE_URL = "http://100.64.0.1:8000"
    }

    private val prefs = EncryptedSharedPreferences.create(
        context,
        "rudra_secure_prefs",
        MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build(),
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )

    fun load(): RudraCredentials = RudraCredentials(
        baseUrl = prefs.getString("base_url", DEFAULT_CLOUD_URL) ?: DEFAULT_CLOUD_URL,
        deviceId = prefs.getString("device_id", "") ?: "",
        deviceSecret = prefs.getString("device_secret", "") ?: "",
        hfSpaceToken = prefs.getString("cloud_space_token", "") ?: "",
    )

    fun save(creds: RudraCredentials) {
        prefs.edit()
            .putString("base_url", creds.baseUrl.trim().trimEnd('/'))
            .putString("device_id", creds.deviceId.trim())
            .putString("device_secret", creds.deviceSecret.trim())
            .putString("cloud_space_token", creds.hfSpaceToken.trim())
            .apply()
    }

    fun clearDeviceSecret() {
        prefs.edit().remove("device_id").remove("device_secret").apply()
    }
}
