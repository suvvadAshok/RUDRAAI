"""
Always-On Siri / "Hey Google"-Style Hands-Free Wake Word Engine for RUDRA AI.

Features:
- Continuous zero-gap listening on a persistent microphone stream (zero audio drop gaps).
- Calibrates ambient room noise once on start with dynamic energy tracking (0% CPU/network during silence).
- Recognizes natural Indian & international English variants ("Hey Rudra", "Ok Rudra", "Rudra", "Rudhra", "Hey Jarvis", "Jarvis").
- Supports BOTH:
    1) One-shot commands: "Hey Rudra, open Chrome" / "Rudra what time is it"
    2) Wake-then-speak:   "Hey Rudra" -> rising Siri chime + glowing orb -> speak command
- Built-in TTS echo guard so RUDRA never hears or triggers on its own spoken replies.
"""
import re
import threading
import time
from typing import Callable


WAKE_PATTERNS = [
    r"\b(?:hey|ok|okay|hi|hello|yo)\s+(?:rudra|rudhra|roodra|rudr|rudraa|jarvis)\b",
    r"\b(?:rudra|rudhra|roodra|rudraa|jarvis)\b",
]
WAKE_REGEX = re.compile("|".join(WAKE_PATTERNS), re.IGNORECASE)


def play_chime(kind: str = "wake") -> None:
    """Plays subtle, pleasant Siri/Google-style harmonic tones on Windows."""
    def _beep():
        try:
            import winsound
            if kind == "wake":
                # Rising two-tone activation chime (A5 -> D6)
                winsound.Beep(880, 75)
                winsound.Beep(1175, 110)
            elif kind == "captured":
                # Soft crisp confirmation ping (C6)
                winsound.Beep(1046, 70)
            elif kind == "dismiss":
                # Gentle low dismiss tone (E5 -> C5)
                winsound.Beep(659, 65)
                winsound.Beep(523, 85)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


def extract_wake_command(text: str) -> tuple[bool, str]:
    """
    Checks if `text` contains a Rudra/Jarvis wake word.
    Returns `(triggered, remaining_command)`.
    """
    if not text:
        return False, ""
    match = WAKE_REGEX.search(text)
    if not match:
        return False, ""
    after = text[match.end():].strip(" ,.!?:;-")
    # Drop tiny filler words if the user just said "Hey Rudra um"
    if len(after) <= 2 or after.lower() in ("um", "uh", "hmm", "please"):
        return True, ""
    return True, after


class WakeWordEngine:
    def __init__(
        self,
        on_command: Callable[[str], None],
        on_wake_listening: Callable[[], None],
        on_wake_idle: Callable[[], None],
        on_status_change: Callable[[str], None] | None = None,
        should_pause: Callable[[], bool] | None = None,
        language: str = "en-IN",
    ):
        self.on_command = on_command
        self.on_wake_listening = on_wake_listening
        self.on_wake_idle = on_wake_idle
        self.on_status_change = on_status_change
        self.should_pause = should_pause or (lambda: False)
        self.language = language

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.running = False

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self.running = True
        self._thread = threading.Thread(target=self._run_loop, name="RudraWakeWord", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.running = False
        self._stop_event.set()

    def _transcribe(self, recognizer, audio) -> str:
        """Fast speech-to-text using Google Web Speech (en-IN for accurate 'Rudra' recognition)."""
        try:
            import speech_recognition as sr
            return (recognizer.recognize_google(audio, language=self.language) or "").strip()
        except Exception as e:
            # UnknownValueError is normal for ambient noise / non-speech
            if type(e).__name__ != "UnknownValueError":
                try:
                    return (recognizer.recognize_google(audio, language="en-US") or "").strip()
                except Exception:
                    pass
            return ""

    def _run_loop(self) -> None:
        try:
            import speech_recognition as sr
        except Exception as e:
            if self.on_status_change:
                self.on_status_change(f"Mic unavailable: {e}")
            self.running = False
            return

        recognizer = sr.Recognizer()
        recognizer.energy_threshold = 280
        recognizer.dynamic_energy_threshold = True
        recognizer.dynamic_energy_adjustment_damping = 0.15
        recognizer.dynamic_energy_ratio = 1.4
        recognizer.pause_threshold = 0.65
        recognizer.non_speaking_duration = 0.35
        recognizer.phrase_threshold = 0.25

        while not self._stop_event.is_set():
            try:
                with sr.Microphone() as source:
                    # Calibrate once per mic session so ambient noise is filtered cleanly
                    recognizer.adjust_for_ambient_noise(source, duration=0.6)
                    if self.on_status_change:
                        self.on_status_change("listening_standby")

                    while not self._stop_event.is_set():
                        # Pause listening while Rudra is speaking or processing a request
                        if self.should_pause():
                            time.sleep(0.15)
                            continue

                        try:
                            audio = recognizer.listen(source, timeout=1.5, phrase_time_limit=6)
                        except sr.WaitTimeoutError:
                            continue

                        if self._stop_event.is_set() or self.should_pause():
                            continue

                        heard = self._transcribe(recognizer, audio)
                        if not heard:
                            continue

                        triggered, inline_cmd = extract_wake_command(heard)
                        if not triggered:
                            continue

                        # Wake word detected!
                        play_chime("wake")

                        if inline_cmd:
                            # Flow A: One-shot ("Hey Rudra, open YouTube")
                            self.on_command(inline_cmd)
                            continue

                        # Flow B: Wake-then-speak ("Hey Rudra" -> chime -> listen for command)
                        self.on_wake_listening()
                        time.sleep(0.22)  # let activation chime finish so mic doesn't hear beep

                        captured_cmd = ""
                        try:
                            cmd_audio = recognizer.listen(source, timeout=6.0, phrase_time_limit=12.0)
                            if not self._stop_event.is_set():
                                captured_cmd = self._transcribe(recognizer, cmd_audio)
                        except sr.WaitTimeoutError:
                            captured_cmd = ""

                        if captured_cmd:
                            play_chime("captured")
                            self.on_command(captured_cmd)
                        else:
                            play_chime("dismiss")
                            self.on_wake_idle()

            except Exception as e:
                if self.on_status_change:
                    self.on_status_change(f"mic_retry:{e}")
                time.sleep(2.0)

        self.running = False
