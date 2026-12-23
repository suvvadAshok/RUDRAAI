"""Native Windows SendInput OS input adapter with OUR_TAG marking and Esc human-interrupt guard (Freefall-inspired)."""
from __future__ import annotations

import ctypes
import os
import time
from typing import Any

# Distinctive dwExtraInfo tag ("RUDR") so RUDRA-injected input is distinguishable from human input
OUR_TAG = 0x52554452
VK_ESCAPE = 0x1B

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

WHEEL_DELTA = 120
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def is_escape_pressed() -> bool:
    """Returns True if the human user is pressing Esc to immediately take over control."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
    except Exception:
        return False


def _send_win_inputs(events: list[Any]) -> None:
    if os.name != "nt" or not events:
        return
    elem_cls: Any = type(events[0])
    arr = (elem_cls * len(events))(*events)
    ctypes.windll.user32.SendInput(len(events), ctypes.byref(arr), ctypes.sizeof(events[0]))


def _make_input_structs() -> tuple[Any, Any, Any, Any]:
    from ctypes import wintypes

    ulong_ptr = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ulong_ptr),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ulong_ptr),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]

    return MOUSEINPUT, KEYBDINPUT, _INPUT_UNION, INPUT


def _abs_coords(x: int, y: int) -> tuple[int, int]:
    user32 = ctypes.windll.user32
    vx = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
    vy = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    vw = max(1, int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)))
    vh = max(1, int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)))
    nx = int(((x - vx) * 65535) / max(1, vw - 1))
    ny = int(((y - vy) * 65535) / max(1, vh - 1))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def send_click(
    x: int,
    y: int,
    *,
    button: str = "left",
    clicks: int = 1,
    dry_run: bool = True,
) -> dict[str, Any]:
    if is_escape_pressed():
        return {"status": "interrupted", "error": "Human pressed Esc; automation yielded control immediately."}
    btn = (button or "left").strip().lower()
    if btn not in ("left", "right", "middle"):
        return {"status": "error", "error": f"Unsupported mouse button '{button}'."}
    n_clicks = max(1, min(int(clicks), 2))
    if dry_run or os.name != "nt":
        return {
            "status": "success",
            "simulated": True,
            "x": int(x),
            "y": int(y),
            "button": btn,
            "clicks": n_clicks,
            "tag": hex(OUR_TAG),
        }

    mouse_cls, _, union_cls, input_cls = _make_input_structs()
    nx, ny = _abs_coords(int(x), int(y))
    down_flag, up_flag = {
        "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
        "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
        "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
    }[btn]
    move_flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK

    events = [input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx, dy=ny, mouseData=0, dwFlags=move_flags, time=0, dwExtraInfo=OUR_TAG)))]
    for _ in range(n_clicks):
        events.append(input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx, dy=ny, mouseData=0, dwFlags=down_flag, time=0, dwExtraInfo=OUR_TAG))))
        events.append(input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx, dy=ny, mouseData=0, dwFlags=up_flag, time=0, dwExtraInfo=OUR_TAG))))
    _send_win_inputs(events)
    return {"status": "success", "simulated": False, "x": int(x), "y": int(y), "button": btn, "clicks": n_clicks}


def send_drag(x1: int, y1: int, x2: int, y2: int, *, dry_run: bool = True) -> dict[str, Any]:
    if is_escape_pressed():
        return {"status": "interrupted", "error": "Human pressed Esc; drag aborted."}
    if dry_run or os.name != "nt":
        return {"status": "success", "simulated": True, "from": [int(x1), int(y1)], "to": [int(x2), int(y2)]}

    mouse_cls, _, union_cls, input_cls = _make_input_structs()
    move_flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    nx1, ny1 = _abs_coords(int(x1), int(y1))
    nx2, ny2 = _abs_coords(int(x2), int(y2))
    _send_win_inputs([
        input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx1, dy=ny1, mouseData=0, dwFlags=move_flags, time=0, dwExtraInfo=OUR_TAG))),
        input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx1, dy=ny1, mouseData=0, dwFlags=MOUSEEVENTF_LEFTDOWN, time=0, dwExtraInfo=OUR_TAG))),
    ])
    time.sleep(0.06)
    _send_win_inputs([
        input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx2, dy=ny2, mouseData=0, dwFlags=move_flags, time=0, dwExtraInfo=OUR_TAG))),
        input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=nx2, dy=ny2, mouseData=0, dwFlags=MOUSEEVENTF_LEFTUP, time=0, dwExtraInfo=OUR_TAG))),
    ])
    return {"status": "success", "simulated": False, "from": [int(x1), int(y1)], "to": [int(x2), int(y2)]}


def send_scroll(direction: str = "down", amount: int = 3, *, dry_run: bool = True) -> dict[str, Any]:
    if is_escape_pressed():
        return {"status": "interrupted", "error": "Human pressed Esc; scroll aborted."}
    clean_dir = (direction or "down").strip().lower()
    if clean_dir not in ("up", "down"):
        return {"status": "error", "error": "direction must be 'up' or 'down'."}
    steps = max(1, min(int(amount), 10))
    if dry_run or os.name != "nt":
        return {"status": "success", "simulated": True, "direction": clean_dir, "amount": steps}

    mouse_cls, _, union_cls, input_cls = _make_input_structs()
    delta = WHEEL_DELTA * steps if clean_dir == "up" else -WHEEL_DELTA * steps
    _send_win_inputs([
        input_cls(type=INPUT_MOUSE, u=union_cls(mi=mouse_cls(dx=0, dy=0, mouseData=ctypes.c_ulong(delta).value, dwFlags=MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=OUR_TAG)))
    ])
    return {"status": "success", "simulated": False, "direction": clean_dir, "amount": steps}


def send_unicode_text(text: str, *, dry_run: bool = True) -> dict[str, Any]:
    """Types Unicode text (English, Telugu, symbols) via SendInput KEYEVENTF_UNICODE with Esc takeover check."""
    cleaned = (text or "")[:500]
    if not cleaned:
        return {"status": "error", "error": "Text to type cannot be empty."}
    if is_escape_pressed():
        return {"status": "interrupted", "error": "Human pressed Esc; typing aborted."}
    if dry_run or os.name != "nt":
        return {"status": "success", "simulated": True, "chars_typed": len(cleaned), "tag": hex(OUR_TAG)}

    _, key_cls, union_cls, input_cls = _make_input_structs()
    typed = 0
    for ch in cleaned:
        if is_escape_pressed():
            return {"status": "interrupted", "chars_typed": typed, "error": "Human pressed Esc mid-typing; aborted."}
        code = ord(ch)
        _send_win_inputs([
            input_cls(type=INPUT_KEYBOARD, u=union_cls(ki=key_cls(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=OUR_TAG))),
            input_cls(type=INPUT_KEYBOARD, u=union_cls(ki=key_cls(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=OUR_TAG))),
        ])
        typed += 1
    return {"status": "success", "simulated": False, "chars_typed": typed}
