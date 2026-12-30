import io
import os
import queue
import threading
import wave
from typing import Any, Literal

from app.core.config import settings
from app.core.logger import logger
from app.schemas.voice import VoiceListenResponse, VoiceSpeakResponse, VoiceStatusResponse


class VoiceService:
    def __init__(self):
        self._tts_queue = queue.Queue()
        self._tts_thread = threading.Thread(target=self._tts_worker, daemon=True)
        self._tts_thread.start()

        self.jarvis_voice_id = None
        self.companion_voice_id = None
        self._detect_voices()

        # Lazy-loaded on first STT request so server startup stays fast and low-RAM
        self.whisper_model = None
        self._whisper_lock = threading.Lock()

    def _detect_voices(self):
        """Scans installed system voices to set optimal Jarvis and Companion voice profiles."""
        try:
            import pyttsx3
            engine = pyttsx3.init()
            raw_voices: Any = engine.getProperty("voices")
            voices: list[Any] = list(raw_voices) if isinstance(raw_voices, (list, tuple)) else []

            male_voices = []
            female_voices = []

            for v in voices:
                v_name = v.name.lower()
                if any(tag in v_name for tag in ["zira", "hazel", "female", "eva", "catherine", "helen"]):
                    female_voices.append(v.id)
                elif any(tag in v_name for tag in ["david", "george", "male", "mark", "richard"]):
                    male_voices.append(v.id)

            if male_voices:
                self.jarvis_voice_id = male_voices[0]
            elif voices:
                self.jarvis_voice_id = voices[0].id

            if female_voices:
                self.companion_voice_id = female_voices[0]
            elif len(voices) > 1:
                self.companion_voice_id = voices[1].id
            elif voices:
                self.companion_voice_id = voices[0].id

            logger.info(f"Detected TTS voices - Jarvis: {self.jarvis_voice_id}, Companion: {self.companion_voice_id}")
            engine.stop()
        except Exception as e:
            logger.warning(f"Voice detection error: {e}")

    def _tts_worker(self):
        """Background worker consuming TTS speech tasks sequentially without UI freeze."""
        while True:
            item = self._tts_queue.get()
            if not item:
                break
            text, persona, rate, volume = item
            try:
                import pyttsx3
                engine = pyttsx3.init()

                # Select voice
                voice_id = self.companion_voice_id if persona == "companion" else self.jarvis_voice_id
                if voice_id:
                    engine.setProperty("voice", voice_id)

                engine.setProperty("rate", rate)
                engine.setProperty("volume", volume)

                logger.info(f"Speaking aloud ({persona}): {text[:50]}...")
                engine.say(text)
                engine.runAndWait()
                engine.stop()
            except Exception as e:
                logger.warning(f"TTS playback error: {e}")
            finally:
                self._tts_queue.task_done()

    def _get_whisper_model(self):
        """Lazily loads Faster-Whisper only when STT transcription is actually requested."""
        if self.whisper_model is not None:
            return self.whisper_model
        with self._whisper_lock:
            if self.whisper_model is None:
                try:
                    from faster_whisper import WhisperModel
                    threads = max(1, int(getattr(settings, "OLLAMA_NUM_THREAD", 4) or 4))
                    self.whisper_model = WhisperModel(
                        "base",
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=threads,
                    )
                    logger.info(f"Faster-Whisper STT model loaded on demand (cpu_threads={threads}, int8).")
                except Exception as e:
                    logger.warning(f"Faster-Whisper lazy load skipped: {e}")
        return self.whisper_model

    def speak(
        self,
        text: str,
        persona: Literal["jarvis", "companion"] = "jarvis",
        rate: int = 175,
        volume: float = 1.0,
    ) -> VoiceSpeakResponse:
        """Queues text to be spoken aloud by the local voice engine."""
        if not text.strip():
            return VoiceSpeakResponse(success=False, message="Empty text.", persona=persona)

        # Persona speech tuning
        rate = 165 if persona == "companion" else 180

        self._tts_queue.put((text, persona, rate, volume))
        return VoiceSpeakResponse(
            success=True,
            message="Speech queued successfully.",
            persona=persona,
        )

    def listen_and_transcribe(self, timeout: int = 6, phrase_time_limit: int = 10) -> VoiceListenResponse:
        """Listens to user microphone and transcribes speech into text."""
        # 1. Try SpeechRecognition with PyAudio Microphone
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            recognizer.energy_threshold = 300
            recognizer.dynamic_energy_threshold = True

            with sr.Microphone() as source:
                logger.info("Listening to microphone via PyAudio...")
                recognizer.adjust_for_ambient_noise(source, duration=0.6)
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)

                # Check Faster-Whisper first (loaded lazily on first voice request)
                model = self._get_whisper_model()
                if model:
                    try:
                        wav_data = audio.get_wav_data()
                        wav_stream = io.BytesIO(wav_data)
                        segments, _info = model.transcribe(wav_stream, beam_size=1, vad_filter=True)
                        text = " ".join([seg.text for seg in segments]).strip()
                        if text:
                            logger.info(f"Faster-Whisper transcribed: '{text}'")
                            return VoiceListenResponse(success=True, transcription=text, confidence=1.0)
                    except Exception as we:
                        logger.warning(f"Faster-Whisper transcription fallback: {we}")

                # Fallback to Google speech recognizer
                try:
                    recognize_google = getattr(recognizer, "recognize_google", None)
                    if not callable(recognize_google):
                        return VoiceListenResponse(success=False, transcription="", error="Google STT recognizer unavailable.")
                    text = str(recognize_google(audio))
                    logger.info(f"Google STT transcribed: '{text}'")
                    return VoiceListenResponse(success=True, transcription=text, confidence=0.95)
                except sr.UnknownValueError:
                    return VoiceListenResponse(success=False, transcription="", error="Could not understand audio.")
                except sr.RequestError:
                    return VoiceListenResponse(success=False, transcription="", error="Speech recognition service unavailable.")

        except Exception as e:
            logger.warning(f"PyAudio mic recording attempt fallback to sounddevice: {e}")

            # 2. Sounddevice Direct Recording Fallback
            try:
                import sounddevice as sd
                samplerate = 16000
                duration = min(6, phrase_time_limit)
                logger.info(f"Recording {duration}s via sounddevice fallback...")
                audio_data = sd.rec(int(duration * samplerate), samplerate=samplerate, channels=1, dtype='int16')
                sd.wait()

                wav_stream = io.BytesIO()
                with wave.open(wav_stream, 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(samplerate)
                    wf.writeframes(audio_data.tobytes())
                wav_stream.seek(0)

                model = self._get_whisper_model()
                if model:
                    segments, _info = model.transcribe(wav_stream, beam_size=1, vad_filter=True)
                    text = " ".join([seg.text for seg in segments]).strip()
                    if text:
                        return VoiceListenResponse(success=True, transcription=text, confidence=1.0)
                return VoiceListenResponse(success=False, transcription="", error="No speech detected.")
            except Exception as sde:
                logger.warning(f"Sounddevice recording error: {sde}")
                return VoiceListenResponse(success=False, transcription="", error=f"Microphone error: {e!s}")

    def get_status(self) -> VoiceStatusResponse:
        voices_list: list[str] = []
        try:
            import pyttsx3
            engine = pyttsx3.init()
            raw_voices: Any = engine.getProperty("voices")
            if isinstance(raw_voices, (list, tuple)):
                voices_list = [str(v.name) for v in raw_voices]
            engine.stop()
        except Exception:
            pass

        return VoiceStatusResponse(
            tts_engine="pyttsx3 / Windows SAPI5",
            voices_available=voices_list,
            default_jarvis_voice=str(self.jarvis_voice_id or "Default Male"),
            default_companion_voice=str(self.companion_voice_id or "Default Female"),
            stt_available=self.whisper_model is not None or True,
        )

    @staticmethod
    def clean_text_for_speech(text: str) -> str:
        """Strips markdown symbols, tool badges, URLs, and emojis for smooth natural TTS speech."""
        import re
        if not text:
            return "Done."
        cleaned = re.sub(r"⚙️\s*_Executed.*?_\n*", "", text)
        cleaned = re.sub(r"https?://\S+", "", cleaned)
        cleaned = re.sub(r"[*_`#~>|━─•]", " ", cleaned)
        cleaned = re.sub(r"[^\x00-\x7F°%]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned[:900] or "Done."

    def synthesize_to_wav(
        self,
        text: str,
        persona: Literal["jarvis", "companion"] = "jarvis",
    ) -> str | None:
        """Synthesizes speech into a temporary WAV file for sending to the user's phone on Telegram."""
        import tempfile
        spoken_text = self.clean_text_for_speech(text)
        if not spoken_text:
            return None
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass
        try:
            import pyttsx3
            fd, wav_path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            engine = pyttsx3.init()
            voice_id = self.companion_voice_id if persona == "companion" else self.jarvis_voice_id
            if voice_id:
                engine.setProperty("voice", voice_id)
            engine.setProperty("rate", 165 if persona == "companion" else 180)
            engine.setProperty("volume", 1.0)
            engine.save_to_file(spoken_text, wav_path)
            engine.runAndWait()
            engine.stop()
            if os.path.isfile(wav_path) and os.path.getsize(wav_path) > 100:
                return wav_path
        except Exception as e:
            logger.warning(f"TTS file synthesis error: {e}")
        return None


voice_service = VoiceService()
