# RUDRA Android Control Centre (`apps/android/`)

Native **Kotlin + Jetpack Compose** companion app implementing Blueprint Sections 4.3, 14, and 15:
- **Path A (Manual Remote Desktop):** One-tap handoff to **RustDesk** over Tailscale — works independently even when Rudra's AI backend is stopped.
- **Path B (AI Control Centre):** Per-device HMAC-SHA256 signed requests stored via `EncryptedSharedPreferences`, live paired-device online/offline dashboard, task submission (`guide` / `dry_run` / `drive`), step timeline, exact-action Approval Inbox cards (bound to `target_hash` + expiry), task Cancel, and persistent global **Emergency Stop**.

## Building Locally
1. Install **Android Studio (Ladybug+)** with **JDK 17** and **Android SDK 35**.
2. Open `apps/android/` directly in Android Studio (Gradle sync will download dependencies automatically).
3. Run on your Android device over USB/Wi-Fi debugging, or build an APK via `./gradlew assembleDebug`.
4. Pair with your Rudra backend over Tailscale using your one-time `RUDRA_API_TOKEN` in the **Pairing** tab.
