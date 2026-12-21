# RUDRA Phase 2 — Manual Phone-to-Windows Remote Desktop Runbook (Ticket 08)

> **Design rule (Blueprint Section 4.1):** Manual remote desktop (Path A) must remain completely independent of Rudra's AI backend. Even if FastAPI, Ollama, or the Windows AI agent is stopped, your Android phone must still be able to view and control your Windows laptop securely.

---

## 1. Prerequisites & Installation

### Private Network (Tailscale)
1. **Windows laptop:** Install Tailscale from [tailscale.com/download/windows](https://tailscale.com/download/windows) and sign in.
2. **Android phone:** Install **Tailscale** from Google Play and sign in to the same tailnet.
3. Verify both devices appear **Connected** in the Tailscale admin console and note the laptop's Tailscale IP (`100.x.y.z`).
4. Optional security hardening: enable Tailscale ACLs so only your personal devices can reach each other.

### Manual Remote Desktop (RustDesk)
1. **Windows laptop:** Install RustDesk from [rustdesk.com](https://rustdesk.com).
   - Enable **Install as a Service** so it survives lock screen / restarts.
   - Set a **strong permanent password** (do not rely only on temporary passwords) and restrict access to **Direct IP Access** over your Tailscale interface (`100.x.y.z:21118`) whenever possible.
2. **Android phone:** Install **RustDesk** from the official release / store.
3. Save your laptop's Tailscale IP (`100.x.y.z`) as a favorite entry inside RustDesk on Android (credentials remain stored only inside RustDesk, never in Rudra's API or logs).

---

## 2. Connectivity Proof Checklist (Blueprint Section 4.4)

Run and record each test before marking Phase 2 complete:

| # | Test Case | Pass Condition | Verified |
|---|---|---|---|
| 1 | **Pairing & Tailnet** | Windows laptop and Android phone see each other over Tailscale (`ping <tailscale-ip>` succeeds). | [ ] |
| 2 | **Same Wi-Fi Session** | Android RustDesk connects to Windows; screen, mouse, keyboard, clipboard, and file transfer work. | [ ] |
| 3 | **Mobile Data Session** | Switch Android off Wi-Fi to 4G/5G mobile data; session connects and remains responsive. | [ ] |
| 4 | **Network Change & Reconnect** | Toggle Wi-Fi <-> mobile data mid-session; RustDesk reconnects cleanly. | [ ] |
| 5 | **App & Laptop Restart** | Restart Android app and reboot Windows laptop; remote session recovers predictably after login/boot. | [ ] |
| 6 | **Independent of Rudra AI** | Stop `uvicorn` / `floating_widget.py` / Windows AI agent completely; RustDesk manual control STILL works end-to-end. | [ ] |
| 7 | **Offline Honesty** | Put laptop to sleep or disconnect network; Android clearly reports unreachable/offline (no false success). | [ ] |

---

## 3. Power, Sleep & Wake-on-LAN Limitations

- **Sleeping / Hibernated / Powered-Off Laptop:** Neither Tailscale nor RustDesk can wake a laptop that is asleep, hibernated, or powered off unless dedicated Wake-on-LAN (WoL) over Ethernet + an always-on LAN peer (e.g., router or Raspberry Pi) is configured.
- **Recommended Windows Power Settings (when remote access is expected):**
  - **Plugged in:** Set "Put the computer to sleep" to **Never** (keep "Turn off the display" at 5–10 minutes to save power).
  - **On battery:** Keep normal sleep settings so the laptop does not drain unexpectedly; accept that remote access requires the laptop to be awake.
- **Interactive Desktop Session:** Windows UI automation and screen capture require an unlocked or active interactive desktop session (`Default`). If Windows is locked (`Win+L`), RustDesk can still unlock the screen manually using your Windows credentials.
