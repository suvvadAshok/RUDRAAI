import ctypes
import os
import platform
import subprocess
import threading
import time
import uuid
from typing import Literal

from app.core.logger import logger
from app.schemas.health_monitor import HealthAlertItem, HealthMonitorConfig, HealthMonitorStatus

# Windows API Structures for Idle Detection
class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint),
        ("dwTime", ctypes.c_uint),
    ]


class HealthMonitorService:
    def __init__(self):
        self.config = HealthMonitorConfig()
        self.is_running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

        # Session metrics
        self.session_start_time = time.time()
        self.last_active_time = time.time()
        self.current_session_seconds = 0.0
        self.total_daily_seconds = 0.0
        
        # Timestamps of last alerts
        self.last_eye_break_time = time.time()
        self.last_hydration_time = time.time()
        self.last_posture_time = time.time()
        
        # In-memory alerts queue
        self.alerts: list[HealthAlertItem] = []
        self.active_window_title = "Unknown"

    def get_idle_seconds(self) -> float:
        """Returns the number of seconds since the user last touched mouse or keyboard on Windows."""
        try:
            lii = LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
                return max(0.0, millis / 1000.0)
        except Exception:
            pass
        return 0.0

    def get_active_window(self) -> str:
        """Gets the title of the currently focused foreground window."""
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                return buff.value
        except Exception:
            pass
        return "Desktop / Workspace"

    def start_daemon(self):
        """Starts the background monitor loop (Windows desktop only; skipped on headless Linux cloud)."""
        if platform.system().lower() != "windows":
            logger.info("Health & Screen Monitor skipped on headless cloud container.")
            return
        if self.is_running:
            return
        self.is_running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._thread.start()
        logger.info("Health & Screen Monitor Daemon started.")

    def stop_daemon(self):
        """Stops the background monitor loop."""
        self.is_running = False
        self._stop_event.set()
        logger.info("Health & Screen Monitor Daemon stopped.")

    def _monitor_loop(self):
        """Periodic background evaluation loop."""
        while not self._stop_event.is_set():
            time.sleep(10)
            if not self.config.enabled:
                continue

            try:
                idle_sec = self.get_idle_seconds()
                self.active_window_title = self.get_active_window()

                if idle_sec < self.config.idle_threshold_seconds:
                    # User is actively working
                    self.current_session_seconds += 10
                    self.total_daily_seconds += 10
                    self.last_active_time = time.time()
                    
                    # Check triggers
                    self._check_health_triggers()
                else:
                    # User is away / idle -> reset session if away for > 5 minutes
                    if idle_sec > 300:
                        self.current_session_seconds = 0.0
            except Exception as e:
                logger.warning(f"Error in health monitor loop: {e}")

    def _check_health_triggers(self):
        now = time.time()

        # 1. 20-20-20 Eye Break Check
        eye_interval_sec = self.config.eye_break_interval_minutes * 60
        if (now - self.last_eye_break_time) >= eye_interval_sec:
            self._create_alert(
                alert_type="eye_break",
                jarvis_title="Optic Fatigue Prevention",
                jarvis_msg="Sir, you have completed 20 minutes of continuous screen focus. Please observe an object 20 feet away for 20 seconds.",
                comp_title="Rest your cute eyes! 👀",
                comp_msg="Babe, you've been staring at the screen for 20 minutes straight! Close your eyes or look out the window for 20 seconds, please?",
            )
            self.last_eye_break_time = now

        # 2. Hydration Check
        water_interval_sec = self.config.hydration_interval_minutes * 60
        if (now - self.last_hydration_time) >= water_interval_sec:
            self._create_alert(
                alert_type="hydration",
                jarvis_title="Hydration Protocol",
                jarvis_msg="Sir, optimal cognitive function requires hydration. Time for a glass of water.",
                comp_title="Time for Water! 💧",
                comp_msg="Don't forget to drink some water, darling! Staying hydrated keeps your energy high and brain sharp! 💕",
            )
            self.last_hydration_time = now

        # 3. Posture & Stretch Check
        posture_interval_sec = self.config.posture_interval_minutes * 60
        if (now - self.last_posture_time) >= posture_interval_sec:
            self._create_alert(
                alert_type="posture",
                jarvis_title="Biomechanical Posture Alert",
                jarvis_msg="Sir, spinal ergonomics check. Please straighten your back and rotate your shoulders.",
                comp_title="Sit up straight, handsome! ✨",
                comp_msg="Hey, check your posture! Roll your shoulders back and do a quick stretch. I want your back feeling great! 🥰",
            )
            self.last_posture_time = now

    def _create_alert(self, alert_type: str, jarvis_title: str, jarvis_msg: str, comp_title: str, comp_msg: str):
        persona = self.config.persona
        title = comp_title if persona == "companion" else jarvis_title
        msg = comp_msg if persona == "companion" else jarvis_msg

        alert = HealthAlertItem(
            id=str(uuid.uuid4())[:8],
            type=alert_type,
            title=title,
            message=msg,
            timestamp=time.time(),
            persona=persona,
            dismissed=False,
        )
        self.alerts.append(alert)
        # Keep latest 30 alerts
        self.alerts = self.alerts[-30:]

        logger.info(f"Generated Proactive Health Alert [{persona}]: {title} - {msg}")
        self._send_windows_toast(title, msg)

    def _send_windows_toast(self, title: str, message: str):
        """Sends a native Windows Toast notification."""
        try:
            # Clean single quotes
            clean_title = title.replace("'", "").replace('"', "")
            clean_msg = message.replace("'", "").replace('"', "")
            
            ps_script = f"""
            [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
            [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
            $template = @"
            <toast>
                <visual>
                    <binding template="ToastGeneric">
                        <text>{clean_title}</text>
                        <text>{clean_msg}</text>
                    </binding>
                </visual>
            </toast>
"@
            $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
            $xml.LoadXml($template)
            $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
            [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("Rudra AI").Show($toast)
            """
            subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_script], shell=True)
        except Exception as e:
            logger.debug(f"Could not send Windows toast: {e}")

    def get_status(self) -> HealthMonitorStatus:
        now = time.time()
        idle_sec = self.get_idle_seconds()
        
        return HealthMonitorStatus(
            is_running=self.is_running,
            is_user_idle=idle_sec >= self.config.idle_threshold_seconds,
            idle_seconds=round(idle_sec, 1),
            current_session_seconds=round(self.current_session_seconds, 1),
            current_session_minutes=round(self.current_session_seconds / 60, 1),
            total_daily_minutes=round(self.total_daily_seconds / 60, 1),
            active_window=self.active_window_title,
            last_eye_break_minutes_ago=round((now - self.last_eye_break_time) / 60, 1),
            last_hydration_minutes_ago=round((now - self.last_hydration_time) / 60, 1),
            last_posture_minutes_ago=round((now - self.last_posture_time) / 60, 1),
            active_alerts=[a for a in self.alerts if not a.dismissed],
            config=self.config,
        )

    def update_config(self, new_config: HealthMonitorConfig) -> HealthMonitorConfig:
        self.config = new_config
        return self.config

    def dismiss_alert(self, alert_id: str) -> bool:
        for a in self.alerts:
            if a.id == alert_id:
                a.dismissed = True
                return True
        return False


health_monitor_service = HealthMonitorService()
