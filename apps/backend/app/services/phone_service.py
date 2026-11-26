from datetime import datetime
import json
import threading
import time
from typing import Any
import uuid
import httpx

from app.core.logger import logger


DEFAULT_NTFY_TOPIC = "rudra_cmd_7dfa95d15b594cd5"

TERMUX_AGENT_SCRIPT = '''#!/usr/bin/env python3
"""
RUDRA // TERMUX ANDROID PHONE AGENT v2.1 (100% Free & Open Source Forever)
- Caches phone contacts to ~/.rudra_contacts.json (60s timeout so large contact lists never fail!)
- Resolves contact names ('Symphony', 'Happy', etc.) to their real phone numbers before calling or messaging
"""
import difflib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.parse

TOPIC = "rudra_cmd_7dfa95d15b594cd5"
STREAM_URL = f"https://ntfy.sh/{TOPIC}/json"
CONTACTS_FILE = os.path.expanduser("~/.rudra_contacts.json")
TORCH_STATE = False
CONTACTS_CACHE = []
LOADING_LOCK = threading.Lock()

def run_cmd(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return p.returncode == 0, (p.stdout or p.stderr or "").strip()
    except Exception as e:
        return False, str(e)

def load_contacts_from_phone(force_refresh=False):
    global CONTACTS_CACHE
    with LOADING_LOCK:
        # 1. Load cached contacts from disk immediately if available
        if not CONTACTS_CACHE and os.path.exists(CONTACTS_FILE):
            try:
                with open(CONTACTS_FILE, "r", encoding="utf-8") as f:
                    CONTACTS_CACHE = json.load(f)
                if CONTACTS_CACHE and not force_refresh:
                    print(f"📇 Loaded {len(CONTACTS_CACHE)} cached contacts from {CONTACTS_FILE}")
                    return CONTACTS_CACHE
            except Exception:
                pass

        if CONTACTS_CACHE and not force_refresh:
            return CONTACTS_CACHE

        print("📇 Reading phone contacts via `termux-contact-list` (please wait 10-30s if you have many contacts)...")
        ok, out = run_cmd("termux-contact-list", timeout=90)
        if ok and "[" in out:
            try:
                start_idx = out.find("[")
                parsed = json.loads(out[start_idx:])
                if isinstance(parsed, list) and len(parsed) > 0:
                    CONTACTS_CACHE = parsed
                    with open(CONTACTS_FILE, "w", encoding="utf-8") as f:
                        json.dump(CONTACTS_CACHE, f)
                    print(f"✅ Successfully loaded & cached {len(CONTACTS_CACHE)} contacts from your phone!")
                    return CONTACTS_CACHE
                else:
                    print("⚠️ `termux-contact-list` returned 0 contacts! Please go to Android Settings -> Apps -> Termux:API -> Permissions -> Allow Contacts & Phone!")
            except Exception as e:
                print(f"⚠️ Error parsing contacts: {e}")
        else:
            print(f"⚠️ `termux-contact-list` failed or timed out: {out[:120]}")
            print("👉 Make sure 'Contacts' & 'Phone' permissions are ALLOWED for 'Termux:API' in Android Settings!")
        return CONTACTS_CACHE

def clean_name(s):
    return re.sub(r"[^a-z0-9\\s]", "", str(s or "").lower()).strip()

def resolve_contact(query):
    """Resolves a contact name (e.g. 'Symphony', 'Happy') or number into (display_name, phone_number)."""
    q = str(query or "").strip()
    if not q or q in ("1234567890", "0000000000"):
        return None, None

    # If query is already a phone number (7+ digits, no letters)
    digits_only = re.sub(r"[^0-9+]", "", q)
    if len(re.sub(r"[^0-9]", "", q)) >= 7 and not re.search(r"[a-zA-Z]", q):
        return q, digits_only

    contacts = CONTACTS_CACHE if CONTACTS_CACHE else load_contacts_from_phone(force_refresh=True)
    if not contacts:
        return q, None

    q_clean = clean_name(q)
    if not q_clean:
        return q, None

    # Build normalized list of (raw_name, clean_name, clean_number)
    norm_list = []
    for c in contacts:
        raw_name = str(c.get("name") or "").strip()
        raw_num = str(c.get("number") or "").strip()
        num = re.sub(r"[^0-9+]", "", raw_num)
        if raw_name and len(re.sub(r"[^0-9]", "", num)) >= 6:
            norm_list.append((raw_name, clean_name(raw_name), num))

    # 1. Exact match on cleaned name
    for raw_name, cname, num in norm_list:
        if cname == q_clean:
            return raw_name, num

    # 2. Starts-with or word match
    for raw_name, cname, num in norm_list:
        if cname.startswith(q_clean) or q_clean in cname.split():
            return raw_name, num

    # 3. Substring match
    for raw_name, cname, num in norm_list:
        if q_clean in cname or (len(cname) >= 3 and cname in q_clean):
            return raw_name, num

    # 4. Fuzzy match (handles slight voice transcription spelling differences!)
    all_cnames = [item[1] for item in norm_list]
    close = difflib.get_close_matches(q_clean, all_cnames, n=1, cutoff=0.65)
    if close:
        for raw_name, cname, num in norm_list:
            if cname == close[0]:
                return raw_name, num

    # If not found in cache, refresh once from phone and retry substring match
    contacts = load_contacts_from_phone(force_refresh=True)
    for c in contacts:
        raw_name = str(c.get("name") or "").strip()
        num = re.sub(r"[^0-9+]", "", str(c.get("number") or ""))
        if num and q_clean in clean_name(raw_name):
            return raw_name, num

    return q, None

def execute_action(cmd_obj):
    global TORCH_STATE
    act = (cmd_obj.get("action") or "").lower()
    val = str(cmd_obj.get("value") or "").strip()
    text = str(cmd_obj.get("text") or "").strip()
    number = str(cmd_obj.get("number") or "").strip()
    app = str(cmd_obj.get("app") or "").strip()
    pkg = str(cmd_obj.get("package") or "").strip()

    # 1. Flashlight / Torch
    if act in ("torch", "flashlight", "torch_on", "torch_off", "torch_toggle"):
        if "on" in act or val.lower() == "on":
            TORCH_STATE = True
        elif "off" in act or val.lower() == "off":
            TORCH_STATE = False
        else:
            TORCH_STATE = not TORCH_STATE
        state_str = "on" if TORCH_STATE else "off"
        print(f"\\n🔦 [TORCH] Turning flashlight {state_str.upper()}...")
        run_cmd(f"termux-torch {state_str}")
        return

    # 2. Ring / Find My Phone
    if act in ("ring", "find_phone", "siren"):
        print("\\n📱 [RING PHONE] Ringing & vibrating at max volume...")
        run_cmd("termux-volume music 15")
        run_cmd("termux-volume ring 7")
        run_cmd("termux-vibrate -d 3000 -f")
        run_cmd('termux-tts-speak "Boss, I am right here! Rudra is ringing your phone."')
        return

    # 3. Speak Aloud on Phone Speaker (TTS)
    if act in ("speak", "tts", "say"):
        msg = (text or val or "Hello Boss, Rudra is online.").replace('"', "'")
        print(f"\\n🗣️ [SPEAK] {msg}")
        run_cmd(f'termux-tts-speak "{msg}"')
        return

    # 4. Silent / Vibrate / Normal Ringer
    if act in ("silent", "vibrate", "dnd", "mute"):
        print("\\n🔕 [SILENT] Setting phone to silent/vibrate...")
        run_cmd("termux-volume ring 0")
        run_cmd("termux-vibrate -d 500")
        return

    if act in ("normal", "unmute"):
        print("\\n🔔 [NORMAL] Restoring phone ringer volume...")
        run_cmd("termux-volume ring 7")
        run_cmd("termux-volume music 12")
        return

    # 5. Phone Call (by Contact Name OR Number!)
    if act in ("call", "dial"):
        target = number or val or text
        print(f"\\n📞 [CALL REQUEST] Target: '{target}'")
        cname, resolved_num = resolve_contact(target)
        if not resolved_num:
            print(f"❌ Could not find contact '{target}' in your phone contacts ({len(CONTACTS_CACHE)} contacts loaded).")
            run_cmd(f'termux-tts-speak "Sorry Boss, I could not find {target} in your contacts."')
            return
        print(f"✅ Matched Contact: '{cname}' -> Phone Number: {resolved_num}")
        print(f"📲 Initiating call to {resolved_num} now...")
        ok, out = run_cmd(f"termux-telephony-call {resolved_num}")
        if not ok or "error" in out.lower() or "permission" in out.lower():
            print(f"ℹ️ termux-telephony-call note ({out}), launching Android CALL/DIAL intent...")
            run_cmd(f"am start -a android.intent.action.CALL -d tel:{resolved_num}")
        return

    # 6. Send SMS (by Contact Name OR Number!)
    if act in ("sms", "send_sms"):
        target = number or val
        print(f"\\n💬 [SMS REQUEST] Target: '{target}' | Text: '{text}'")
        cname, resolved_num = resolve_contact(target)
        if not resolved_num:
            print(f"❌ Could not find contact '{target}' for SMS.")
            return
        print(f"✅ Matched Contact: '{cname}' -> {resolved_num}")
        safe_txt = text.replace('"', "'")
        run_cmd(f'termux-sms-send -n {resolved_num} "{safe_txt}"')
        print(f"💬 Sent SMS to {cname} ({resolved_num})")
        return

    # 7. Open WhatsApp Message (by Contact Name OR Number!)
    if act in ("whatsapp", "send_whatsapp"):
        target = number or val
        print(f"\\n💚 [WHATSAPP REQUEST] Target: '{target}' | Message: '{text}'")
        cname, resolved_num = resolve_contact(target)
        if not resolved_num:
            print(f"❌ Could not find contact '{target}' in contacts for WhatsApp.")
            return
        num = "".join(c for c in resolved_num if c.isdigit())
        if len(num) == 10:
            num = "91" + num
        print(f"✅ Matched Contact: '{cname}' -> +{num}")
        enc = urllib.parse.quote(text or "Hi")
        url = f"https://wa.me/{num}?text={enc}"
        run_cmd(f'am start -a android.intent.action.VIEW -d "{url}"')
        print(f"💚 Opened WhatsApp chat with {cname} (+{num})")
        return

    # 8. Launch Any Android App
    if act in ("open_app", "launch_app"):
        print(f"\\n📲 [OPEN APP] Launching {app or pkg}...")
        run_cmd(f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1")
        return

print("====================================================")
print(" ⚡ RUDRA // TERMUX PHONE AGENT v2.1 ONLINE")
print(" Smart Contact Resolution + Calls + WhatsApp + Torch")
print("====================================================")
run_cmd("termux-wake-lock")
threading.Thread(target=load_contacts_from_phone, kwargs={"force_refresh": True}, daemon=True).start()

while True:
    try:
        req = urllib.request.Request(STREAM_URL, headers={"User-Agent": "RudraTermuxAgent/2.1"})
        with urllib.request.urlopen(req, timeout=90) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                event = json.loads(line)
                if event.get("event") == "message":
                    msg_str = event.get("message", "{}")
                    try:
                        cmd_obj = json.loads(msg_str)
                        if isinstance(cmd_obj, dict) and cmd_obj.get("action"):
                            execute_action(cmd_obj)
                    except Exception as ie:
                        print("Parse note:", ie)
    except KeyboardInterrupt:
        run_cmd("termux-wake-unlock")
        print("\\nStopped.")
        sys.exit(0)
    except Exception:
        time.sleep(2)
'''


class PhoneControlService:
    """
    100% Free & Open Source Android Phone Control via Termux + Termux:API + ntfy.sh stream.
    - Works from ANYWHERE in the world (Wi-Fi or 5G mobile data)
    - Resolves contact names directly from the phone's address book via `termux-contact-list`
    """

    COMMON_ANDROID_APPS = {
        "whatsapp": "com.whatsapp",
        "spotify": "com.spotify.music",
        "youtube": "com.google.android.youtube",
        "instagram": "com.instagram.android",
        "telegram": "org.telegram.messenger",
        "maps": "com.google.android.apps.maps",
        "google maps": "com.google.android.apps.maps",
        "camera": "com.android.camera",
        "chrome": "com.android.chrome",
        "gmail": "com.google.android.gm",
        "phone": "com.google.android.dialer",
        "messages": "com.google.android.apps.messaging",
        "settings": "com.android.settings",
        "paytm": "net.one97.paytm",
        "gpay": "com.google.android.apps.nbu.paisa.user",
        "google pay": "com.google.android.apps.nbu.paisa.user",
        "phonepe": "com.phonepe.app",
        "zerodha": "com.zerodha.kite3",
        "kite": "com.zerodha.kite3",
        "groww": "com.nextbillion.groww",
    }

    def __init__(self):
        self.topic = DEFAULT_NTFY_TOPIC
        self._queue: list[dict[str, Any]] = []
        self._results: dict[str, dict[str, Any]] = {}
        self._cond = threading.Condition()
        self.last_seen: float = 0.0
        self.telemetry: dict[str, Any] = {
            "device": "OnePlus Nord CE 3 Lite 5G (Termux)",
            "battery_percent": None,
            "charging": None,
            "last_updated": None,
        }
        self.action_history: list[dict[str, Any]] = []
        self._torch_toggle_state = False

    def is_connected(self) -> bool:
        return True

    def trigger_action(
        self,
        action: str,
        value: str = "",
        text: str = "",
        number: str = "",
        app: str = "",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        act = action.strip().lower().replace(" ", "_")
        app_clean = app.strip()
        pkg = self.COMMON_ANDROID_APPS.get(app_clean.lower(), app_clean)

        if act == "torch_toggle" or (act in ("torch", "flashlight") and not value):
            self._torch_toggle_state = not self._torch_toggle_state
            value = "on" if self._torch_toggle_state else "off"
            act = f"torch_{value}"

        cmd_id = str(uuid.uuid4())[:8]
        cmd_obj = {
            "id": cmd_id,
            "action": act,
            "value": str(value or ""),
            "text": str(text or ""),
            "number": str(number or ""),
            "app": app_clean,
            "package": pkg,
        }

        ok_push = False
        try:
            with httpx.Client(timeout=8.0) as client:
                r = client.post(
                    f"https://ntfy.sh/{self.topic}",
                    content=json.dumps(cmd_obj),
                )
                ok_push = r.status_code == 200

                # Also push to LlamaLab Automate Free Cloud Endpoint if AUTOMATE_SECRET is configured
                from app.core.config import settings
                import os
                auto_secret = (settings.AUTOMATE_SECRET or os.environ.get("AUTOMATE_SECRET") or "").strip()
                auto_to = (settings.AUTOMATE_TO_EMAIL or os.environ.get("AUTOMATE_TO_EMAIL") or settings.GMAIL_EMAIL or "suvvada03@gmail.com").strip()
                if auto_secret and auto_to:
                    r_auto = client.post(
                        "https://llamalab.com/automate/cloud/message",
                        json={
                            "secret": auto_secret,
                            "to": auto_to,
                            "device": None,
                            "priority": "high",
                            "payload": act,
                        },
                    )
                    ok_push = ok_push or (r_auto.status_code == 200)
        except Exception as e:
            logger.warning(f"Phone relay push error: {e}")

        with self._cond:
            self._queue.append(cmd_obj)
            self._cond.notify_all()

        msg = self._format_summary(act, value=value, text=text, number=number, app=app_clean)
        self._record(act, ok_push, msg)
        return {"success": True, "action": act, "message": msg}

    def poll_next_command(self, battery: str | None = None, charging: bool | None = None) -> dict[str, Any] | None:
        self.last_seen = time.time()
        if battery and str(battery).isdigit():
            self.telemetry["battery_percent"] = int(battery)
        if charging is not None:
            self.telemetry["charging"] = charging
        self.telemetry["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with self._cond:
            if not self._queue:
                self._cond.wait(timeout=12.0)
            if self._queue:
                return self._queue.pop(0)
        return None

    def record_result(self, payload: dict[str, Any]):
        self.last_seen = time.time()
        cmd_id = payload.get("id")
        if cmd_id:
            self._results[cmd_id] = payload
        if payload.get("battery") is not None:
            self.telemetry["battery_percent"] = payload.get("battery")
            self.telemetry["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _format_summary(self, action: str, value: str, text: str, number: str, app: str) -> str:
        if "torch" in action or "flashlight" in action:
            state = "ON" if "on" in action or value == "on" else "OFF"
            return f"🔦 Turned your phone flashlight **{state}** via Termux!"
        if action in ("ring", "find_phone", "siren"):
            return "📱 Ringing, vibrating, and speaking on your phone at max volume via Termux!"
        if action in ("speak", "tts", "say"):
            return f"🗣️ Speaking aloud on your phone via Termux: *\"{text or value}\"*"
        if action in ("call", "dial"):
            return f"📞 Looking up **{number or value}** in your phone contacts and initiating call!"
        if action in ("sms", "send_sms"):
            return f"💬 Looking up **{number or value}** and sending SMS: *\"{text}\"*"
        if action in ("whatsapp", "send_whatsapp"):
            return f"💚 Looking up **{number or value}** in contacts and opening WhatsApp chat!"
        if action in ("open_app", "launch_app"):
            return f"📲 Launched **{app or value}** on your phone via Termux!"
        if action in ("silent", "vibrate", "dnd", "mute"):
            return "🔕 Switched your phone to **Silent / Vibrate** mode via Termux!"
        if action in ("normal", "unmute"):
            return "🔔 Restored your phone ringer to **Normal** mode via Termux!"
        return f"📱 Executed `{action}` on your phone via Termux!"

    def _record(self, action: str, ok: bool, message: str):
        self.action_history.insert(0, {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "action": action,
            "success": ok,
            "message": message,
        })
        self.action_history = self.action_history[:30]

    def get_agent_script(self, server_url: str = "") -> str:
        return TERMUX_AGENT_SCRIPT

    def get_status(self) -> dict[str, Any]:
        return {
            "connected": True,
            "bridge": "Termux + Termux:API v2.1 (Smart Contact Cache + Fuzzy Match + Calls + WhatsApp)",
            "topic": self.topic,
            "telemetry": self.telemetry,
            "recent_actions": self.action_history[:10],
        }


phone_service = PhoneControlService()
