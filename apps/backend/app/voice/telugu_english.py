"""Telugu-English mixed-language normalization, barge-in detection, spoken confirmations, and benchmark (Ticket 19)."""
from __future__ import annotations

import re
import time
from typing import Any

# Common Telugu-English (Tenglish) & Telugu script phrase mappings to canonical English commands
TELUGU_ENGLISH_PHRASE_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(aapu|aapeyi|stop cheyyi|cancel cheyyi|vaddu)\b", re.IGNORECASE), "stop cancel"),
    (re.compile(r"ఆపు|ఆపేయి|వద్దు"), "stop cancel"),
    (re.compile(r"\b(laptop status cheppu|system status cheppu|battery entha undi)\b", re.IGNORECASE), "check laptop system status"),
    (re.compile(r"\b(project health check cheyyi|health check cheyyi|health verify cheyyi)\b", re.IGNORECASE), "verify project health"),
    (re.compile(r"\b(open cheyyi|start cheyyi|launch cheyyi)\b", re.IGNORECASE), "open"),
    (re.compile(r"\b(close cheyyi|bandh cheyyi)\b", re.IGNORECASE), "close"),
    (re.compile(r"\b(volume penchu|sound penchu)\b", re.IGNORECASE), "volume up"),
    (re.compile(r"\b(volume thagginchu|sound thagginchu)\b", re.IGNORECASE), "volume down"),
    (re.compile(r"\b(time entha|ipudu time entha|ippudu time entha)\b", re.IGNORECASE), "what time is it"),
    (re.compile(r"\b(weather ela undi|ivvala weather cheppu)\b", re.IGNORECASE), "what is the weather"),
    (re.compile(r"\b(alarm set cheyyi|nannu lepu)\b", re.IGNORECASE), "set alarm"),
    (re.compile(r"\b(news cheppu|latest news cheppu)\b", re.IGNORECASE), "get latest news"),
    (re.compile(r"\b(running apps chupinchu|em apps run avutunnayi)\b", re.IGNORECASE), "list running apps"),
    (re.compile(r"\b(naa|nenu|cheppu|cheyyi|chupinchu|kavalante)\b", re.IGNORECASE), ""),
]

BARGE_IN_RE = re.compile(
    r"(\b(?:stop|cancel|abort|pause|shut up|be quiet|wait|hold on|aapu|aapeyi|vaddu)\b|ఆపు|ఆపేయి|వద్దు)",
    re.IGNORECASE,
)

# Representative Telugu-English evaluation dataset (Ticket 19)
TELUGU_ENGLISH_EVAL_SAMPLES: list[dict[str, Any]] = [
    {
        "raw": "Rudra naa laptop status cheppu",
        "expected_intent": "system_status",
        "expect_barge_in": False,
    },
    {
        "raw": "Rudra rudra project health check cheyyi",
        "expected_intent": "project_health",
        "expect_barge_in": False,
    },
    {
        "raw": "Ippudu time entha",
        "expected_intent": "time_query",
        "expect_barge_in": False,
    },
    {
        "raw": "Ivvala weather ela undi",
        "expected_intent": "weather_query",
        "expect_barge_in": False,
    },
    {
        "raw": "Volume penchu konchem",
        "expected_intent": "volume_up",
        "expect_barge_in": False,
    },
    {
        "raw": "Running apps chupinchu",
        "expected_intent": "list_apps",
        "expect_barge_in": False,
    },
    {
        "raw": "Aapu Rudra stop cheyyi",
        "expected_intent": "barge_in_stop",
        "expect_barge_in": True,
    },
    {
        "raw": "ఆపు వద్దు",
        "expected_intent": "barge_in_stop",
        "expect_barge_in": True,
    },
]


def detect_barge_in(transcript: str) -> bool:
    return bool(BARGE_IN_RE.search(transcript or ""))


def normalize_telugu_english(transcript: str) -> dict[str, Any]:
    """Normalizes Telugu-English mixed speech into clean canonical command text with detected intent."""
    raw = (transcript or "").strip()
    is_barge_in = detect_barge_in(raw)
    normalized = raw
    matched_rules: list[str] = []

    for pattern, repl in TELUGU_ENGLISH_PHRASE_MAP:
        updated = pattern.sub(repl, normalized)
        if updated != normalized:
            matched_rules.append(repl or "filler_strip")
            normalized = updated

    normalized = " ".join(normalized.split()).strip()
    intent = classify_normalized_intent(normalized, is_barge_in=is_barge_in)
    return {
        "raw_transcript": raw,
        "normalized_text": normalized,
        "detected_intent": intent,
        "barge_in_detected": is_barge_in,
        "matched_rules": matched_rules,
    }


def classify_normalized_intent(normalized_text: str, *, is_barge_in: bool = False) -> str:
    low = normalized_text.lower()
    if is_barge_in or "stop cancel" in low:
        return "barge_in_stop"
    if "verify project health" in low or ("project" in low and "health" in low):
        return "project_health"
    if "system status" in low or "battery" in low:
        return "system_status"
    if "what time" in low:
        return "time_query"
    if "weather" in low:
        return "weather_query"
    if "volume up" in low:
        return "volume_up"
    if "volume down" in low:
        return "volume_down"
    if "list running apps" in low:
        return "list_apps"
    if "set alarm" in low:
        return "set_alarm"
    if "latest news" in low:
        return "latest_news"
    return "general_dialogue"


def format_sensitive_voice_confirmation(
    *,
    tool_name: str,
    target_summary: str,
    effect_summary: str,
    risk_tier: str = "R2",
) -> str:
    """
    Generates a clear spoken confirmation prompt repeating the exact action, target, and effect
    (Blueprint Section 9: 'Voice confirmations repeat the exact action and target for sensitive operations').
    """
    clean_tool = tool_name.replace("_", " ").strip()
    clean_target = " ".join((target_summary or "unspecified target").split())[:120]
    clean_effect = " ".join((effect_summary or "perform this action").split())[:140]
    return (
        f"Confirmation required for {risk_tier} action {clean_tool}. "
        f"Target: {clean_target}. "
        f"Effect: {clean_effect}. "
        f"Please approve explicitly to proceed, or say cancel to stop."
    )


def evaluate_telugu_english_baseline() -> dict[str, Any]:
    """Measures Telugu-English normalization accuracy, barge-in detection, confirmation quality, and latency."""
    intent_correct = 0
    barge_correct = 0
    latencies_ms: list[float] = []
    details: list[dict[str, Any]] = []

    for sample in TELUGU_ENGLISH_EVAL_SAMPLES:
        t0 = time.perf_counter()
        out = normalize_telugu_english(sample["raw"])
        ms = round((time.perf_counter() - t0) * 1000, 3)
        latencies_ms.append(ms)

        i_ok = out["detected_intent"] == sample["expected_intent"]
        b_ok = out["barge_in_detected"] == sample["expect_barge_in"]
        if i_ok:
            intent_correct += 1
        if b_ok:
            barge_correct += 1
        details.append({
            "raw": sample["raw"],
            "normalized": out["normalized_text"],
            "expected_intent": sample["expected_intent"],
            "detected_intent": out["detected_intent"],
            "intent_ok": i_ok,
            "barge_in_ok": b_ok,
            "latency_ms": ms,
        })

    # Verify spoken confirmation repeats action & target verbatim
    conf_text = format_sensitive_voice_confirmation(
        tool_name="delete_memory",
        target_summary="memory/preferred_language",
        effect_summary="permanently delete saved memory",
        risk_tier="R2",
    )
    confirmation_ok = (
        "delete memory" in conf_text.lower()
        and "memory/preferred_language" in conf_text
        and "permanently delete saved memory" in conf_text
    )

    total = len(TELUGU_ENGLISH_EVAL_SAMPLES)
    intent_acc = round(intent_correct / total, 4)
    barge_acc = round(barge_correct / total, 4)
    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))

    return {
        "overall_pass": intent_acc >= 0.9 and barge_acc == 1.0 and confirmation_ok,
        "metrics": {
            "sample_count": total,
            "telugu_english_intent_accuracy": intent_acc,
            "barge_in_detection_accuracy": barge_acc,
            "confirmation_repeats_action_and_target": confirmation_ok,
            "median_normalize_ms": sorted_lat[len(sorted_lat) // 2],
            "p95_normalize_ms": sorted_lat[p95_idx],
        },
        "samples": details,
    }
