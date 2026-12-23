#!/usr/bin/env python3
"""
RUDRA 100% Local Voice & System Controller (Freefall-inspired, Local-First & Policy-Guarded).

Features:
- Connects directly to the local RUDRA FastAPI backend (http://127.0.0.1:8000) — zero cloud latency or 60s proxy timeouts.
- Push-to-Talk microphone mode with visible `[MIC ACTIVE]` banner (no silent background recording) + instant keyboard `--text` mode.
- Local Faster-Whisper STT (when installed) with automatic fallback to backend `/api/v1/voice/listen` or keyboard input.
- Telugu-English mixed-language normalization + barge-in stop words (`stop`, `cancel`, `aapu`, `ఆపు`).
- Explicit spoken/typed confirmation gate for sensitive R2 system actions (`sleep`, `lock`, `close`, `clipboard read`).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import os
import re
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "apps" / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.voice.telugu_english import (  # noqa: E402
    format_sensitive_voice_confirmation,
    normalize_telugu_english,
)

SENSITIVE_ACTION_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("sleep_laptop", re.compile(r"\b(sleep\s+laptop|put\s+laptop\s+to\s+sleep|hibernate)\b", re.IGNORECASE), "put the Windows laptop to sleep"),
    ("lock_laptop", re.compile(r"\b(lock\s+laptop|lock\s+my\s+laptop|lock\s+screen|lock\s+pc)\b", re.IGNORECASE), "lock the Windows desktop session"),
    ("close_browser_tab", re.compile(r"\bclose\s+(?:the\s+)?(?!this\b|current\b).+\s+tab\b", re.IGNORECASE), "close the matching browser tab"),
    ("get_clipboard_text", re.compile(r"\b(read|show|get|what(?:'s|\s+is)\s+in)\s+(?:my\s+)?clipboard\b", re.IGNORECASE), "read text from your clipboard (redacting secrets)"),
    ("close_application", re.compile(r"^(?:please\s+)?(?:close|kill|exit|terminate|quit)\s+(?!tab\b).+", re.IGNORECASE), "close the matching running application"),
]


def load_local_env(env_path: Path | None = None) -> dict[str, str]:
    path = env_path or (ROOT_DIR / ".env")
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def resolve_api_token(cli_token: str = "") -> str:
    if cli_token.strip():
        return cli_token.strip()
    env_tok = os.environ.get("RUDRA_API_TOKEN", "").strip()
    if env_tok:
        return env_tok
    return load_local_env().get("RUDRA_API_TOKEN", "").strip()


def detect_sensitive_command(text: str) -> tuple[str, str] | None:
    """Returns (tool_name, effect_summary) if the command triggers an R2 confirmation gate."""
    cleaned = (text or "").strip()
    for tool_name, pattern, effect in SENSITIVE_ACTION_PATTERNS:
        if pattern.search(cleaned):
            return tool_name, effect
    return None


def prepare_utterance(raw_text: str) -> dict[str, Any]:
    """Runs Telugu-English normalization and barge-in detection on raw voice or text input."""
    norm = normalize_telugu_english(raw_text)
    command_text = norm["normalized_text"] if norm["matched_rules"] and norm["normalized_text"] else raw_text.strip()
    return {
        "raw": raw_text.strip(),
        "command": command_text,
        "barge_in": bool(norm["barge_in_detected"]),
        "detected_intent": norm["detected_intent"],
        "matched_rules": norm["matched_rules"],
    }


def record_push_to_talk_wav(seconds: float = 5.0, sample_rate: int = 16000) -> bytes | None:
    """Records bounded mono 16kHz PCM audio via sounddevice with a visible [MIC ACTIVE] indicator."""
    try:
        import numpy as np  # type: ignore[import-untyped]
        import sounddevice as sd  # type: ignore[import-untyped]
    except ImportError:
        return None

    print(f"\n[MIC ACTIVE] Listening for {seconds:.1f}s... Speak now! (Say 'stop' or 'aapu' to cancel)")
    try:
        frames = int(sample_rate * max(1.0, min(seconds, 15.0)))
        audio = sd.rec(frames, samplerate=sample_rate, channels=1, dtype="int16")
        sd.wait()
        print("[MIC OFF] Processing speech locally...")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(np.asarray(audio, dtype=np.int16).tobytes())
        return buf.getvalue()
    except Exception as exc:
        print(f"[MIC OFF] Microphone capture failed: {exc}")
        return None


def transcribe_local_wav(wav_bytes: bytes, model_size: str = "base") -> str:
    """Transcribes WAV bytes 100% locally using faster-whisper if installed."""
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-untyped]
    except ImportError:
        return ""

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav_bytes)
            tmp_path = tf.name
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(tmp_path, vad_filter=True)
        return " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
    except Exception as exc:
        print(f"[STT] Local Faster-Whisper transcription failed: {exc}")
        return ""
    finally:
        if tmp_path and os.path.exists(tmp_path):
            with contextlib.suppress(OSError):
                os.remove(tmp_path)


class LocalRudraClient:
    """HTTP client talking directly to local RUDRA FastAPI backend (127.0.0.1:8000)."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8000",
        api_token: str = "",
        persona: str = "jarvis",
        speak: bool = False,
        timeout: float = 45.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_token = api_token.strip()
        self.persona = persona
        self.speak = speak
        self.timeout = timeout
        self.conversation_id: str | None = None

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_token:
            headers["X-Rudra-Token"] = self.api_token
            headers["Authorization"] = f"Bearer {self.api_token}"
        return headers

    def check_health(self) -> dict[str, Any]:
        try:
            resp = httpx.get(f"{self.base_url}/api/v1/health", timeout=5.0)
            return {"ok": resp.status_code == 200, "status_code": resp.status_code, "body": resp.json()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def send_interrupt(self, reason: str = "voice_barge_in") -> dict[str, Any]:
        try:
            resp = httpx.post(
                f"{self.base_url}/api/v2/voice/interrupt",
                headers=self._headers(),
                json={"reason": reason},
                timeout=8.0,
            )
            return resp.json() if resp.status_code == 200 else {"status": "error", "http_status": resp.status_code}
        except Exception as exc:
            return {"status": "error", "error": str(exc)}

    def listen_via_backend(self, duration_seconds: int = 5) -> str:
        print(f"\n[MIC ACTIVE] Listening via local RUDRA backend for {duration_seconds}s...")
        try:
            resp = httpx.post(
                f"{self.base_url}/api/v1/voice/listen",
                headers=self._headers(),
                json={"duration_seconds": duration_seconds},
                timeout=duration_seconds + 15.0,
            )
            print("[MIC OFF] Transcription complete.")
            if resp.status_code == 200:
                return str(resp.json().get("text") or "").strip()
        except Exception as exc:
            print(f"[MIC OFF] Backend voice listen unavailable: {exc}")
        return ""

    def speak_reply(self, text: str) -> None:
        if not self.speak or not text.strip():
            return
        plain = re.sub(r"[*_`#]", "", text).strip()[:400]
        with contextlib.suppress(Exception):
            httpx.post(
                f"{self.base_url}/api/v1/voice/speak",
                headers=self._headers(),
                json={"text": plain},
                timeout=15.0,
            )

    def send_command(self, raw_text: str, *, auto_confirm: bool = False) -> dict[str, Any]:
        prep = prepare_utterance(raw_text)
        if not prep["raw"]:
            return {"status": "empty", "response": ""}

        if prep["barge_in"]:
            res = self.send_interrupt("local_voice_barge_in")
            return {
                "status": "interrupted",
                "response": "Barge-in detected: cancelled active speech/output immediately.",
                "interrupt": res,
            }

        command = prep["command"]
        sensitive = detect_sensitive_command(command)
        if sensitive and not auto_confirm:
            tool_name, effect = sensitive
            prompt_text = format_sensitive_voice_confirmation(
                tool_name=tool_name,
                target_summary=command,
                effect_summary=effect,
                risk_tier="R2",
            )
            print(f"\n[CONFIRMATION REQUIRED] {prompt_text}")
            self.speak_reply(prompt_text)
            try:
                ans = input("Type 'yes' to approve (or anything else to cancel): ").strip().lower()
            except EOFError:
                ans = ""
            if ans not in ("y", "yes", "approve", "ok", "confirm"):
                return {"status": "cancelled", "response": f"Cancelled R2 action '{tool_name}'."}

        payload: dict[str, Any] = {
            "message": command,
            "persona": self.persona,
        }
        if self.conversation_id:
            payload["conversation_id"] = self.conversation_id

        try:
            resp = httpx.post(
                f"{self.base_url}/api/v1/agent/chat",
                headers=self._headers(),
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                return {"status": "error", "http_status": resp.status_code, "response": f"Backend returned HTTP {resp.status_code}: {resp.text[:200]}"}
            data = resp.json()
            self.conversation_id = data.get("conversation_id") or self.conversation_id
            reply = str(data.get("response") or "")
            self.speak_reply(reply)
            return {
                "status": "success",
                "normalized_command": command,
                "response": reply,
                "tools_executed": data.get("tools_executed") or [],
            }
        except Exception as exc:
            return {"status": "error", "response": f"Could not reach local RUDRA backend at {self.base_url}: {exc}"}


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="RUDRA 100% Local Voice & System Controller (Push-to-Talk + Text Fallback).",
    )
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Local RUDRA backend base URL.")
    parser.add_argument("--token", default="", help="RUDRA API token (defaults to RUDRA_API_TOKEN from env/.env).")
    parser.add_argument("--persona", default="jarvis", choices=["jarvis", "companion"], help="Assistant persona.")
    parser.add_argument("--voice", action="store_true", help="Enable Push-to-Talk local microphone mode.")
    parser.add_argument("--text", action="store_true", help="Force interactive keyboard text mode.")
    parser.add_argument("--speak", action="store_true", help="Speak assistant replies aloud via local TTS.")
    parser.add_argument("--record-seconds", type=float, default=5.0, help="Push-to-Talk capture window in seconds.")
    parser.add_argument("--whisper-model", default="base", help="Local faster-whisper model size (tiny/base/small).")
    parser.add_argument("--once", default="", help="Execute a single command and exit.")
    parser.add_argument("--auto-confirm", action="store_true", help="Auto-approve R2 confirmations (for scripted/test runs).")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    token = resolve_api_token(args.token)
    client = LocalRudraClient(
        base_url=args.url,
        api_token=token,
        persona=args.persona,
        speak=args.speak,
    )

    if args.once:
        outcome = client.send_command(args.once, auto_confirm=args.auto_confirm)
        print(outcome.get("response", ""))
        return 0 if outcome.get("status") in ("success", "interrupted", "cancelled") else 1

    health = client.check_health()
    print("=" * 68)
    print("  RUDRA 100% Local Voice & System Controller")
    print(f"  Backend: {client.base_url} ({'ONLINE' if health.get('ok') else 'OFFLINE'})")
    print("  Safety:  Press Esc anytime during UI automation to take back control.")
    print("  Mode:    Push-to-Talk Voice" if (args.voice and not args.text) else "  Mode:    Interactive Local Keyboard (type 'voice' to speak, 'exit' to quit)")
    print("=" * 68)

    use_voice = bool(args.voice and not args.text)
    while True:
        try:
            if use_voice:
                prompt = input("\nPress [Enter] to record voice, type a command, or 'exit': ").strip()
                if prompt.lower() in ("exit", "quit", "bye"):
                    break
                if prompt:
                    utterance = prompt
                else:
                    wav = record_push_to_talk_wav(seconds=args.record_seconds)
                    utterance = transcribe_local_wav(wav, model_size=args.whisper_model) if wav else ""
                    if not utterance:
                        utterance = client.listen_via_backend(duration_seconds=int(args.record_seconds))
                    if not utterance:
                        print("Could not hear speech clearly. Try again or type your command.")
                        continue
                    print(f"You (voice): {utterance}")
            else:
                utterance = input("\nYou > ").strip()
                if utterance.lower() in ("exit", "quit", "bye"):
                    break
                if utterance.lower() == "voice":
                    wav = record_push_to_talk_wav(seconds=args.record_seconds)
                    utterance = transcribe_local_wav(wav, model_size=args.whisper_model) if wav else ""
                    if not utterance:
                        utterance = client.listen_via_backend(duration_seconds=int(args.record_seconds))
                    if not utterance:
                        print("Voice capture unavailable or silent. Continue typing commands.")
                        continue
                    print(f"You (voice): {utterance}")
        except (KeyboardInterrupt, EOFError):
            print("\nExiting RUDRA Local Controller.")
            break

        if not utterance:
            continue
        outcome = client.send_command(utterance, auto_confirm=args.auto_confirm)
        print(f"\nRUDRA > {outcome.get('response', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
