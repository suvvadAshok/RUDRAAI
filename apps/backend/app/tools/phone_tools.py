from app.services.phone_service import phone_service
from app.tools.registry import tool_registry


@tool_registry.register(
    name="control_android_phone",
    description=(
        "Full OS control of the user's Android phone via Wireless ADB. "
        "Supported actions: 'ring' (Find My Phone alarm), 'torch_on', 'torch_off', 'torch_toggle' (flashlight), "
        "'open_app' (pass ANY installed app name in 'app', e.g., 'WhatsApp', 'Spotify', 'YouTube', 'Camera', 'Maps', 'Swiggy', 'Zomato', 'GPay'), "
        "'lock' (lock screen), 'wake' (wake & swipe screen), 'home', 'back', 'volume_up', 'volume_down', "
        "'silent', 'normal', 'play_pause', 'next_track', 'wifi_on', 'wifi_off', 'bluetooth_on', 'bluetooth_off', "
        "'screenshot' (capture live phone screen), 'scroll_down', 'scroll_up', 'type_text', 'answer_call', 'end_call'."
    ),
)
def control_android_phone(
    action: str,
    value: str = "",
    text: str = "",
    app: str = "",
) -> dict:
    return phone_service.trigger_action(
        action=action,
        value=value,
        text=text,
        app=app,
    )


@tool_registry.register(
    name="call_or_message_on_phone",
    description=(
        "Places a phone call, sends an SMS text message, or opens a WhatsApp message on the user's Android phone "
        "via Termux. Set mode to 'call', 'sms', or 'whatsapp', pass the EXACT contact name (e.g. 'Mom', 'Sai') OR phone number in 'number' "
        "(NEVER invent a fake number like 1234567890 — pass the contact's name directly and the phone will look up the contact!), "
        "and the message body in 'text'."
    ),
)
def call_or_message_on_phone(
    mode: str,
    number: str,
    text: str = "",
) -> dict:
    mode_clean = mode.strip().lower()
    if mode_clean in ("call", "dial", "phone"):
        action = "call"
    elif mode_clean in ("whatsapp", "wa"):
        action = "whatsapp"
    else:
        action = "sms"
    return phone_service.trigger_action(
        action=action,
        number=number,
        text=text,
    )


@tool_registry.register(
    name="get_phone_status",
    description="Returns the live Wireless ADB connection status of the Android phone, phone model, Android version, live battery percentage, charging state, and recent phone commands.",
)
def get_phone_status() -> dict:
    return phone_service.get_status()
