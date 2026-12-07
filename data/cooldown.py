"""Persistent per (symbol, direction) cooldown for distributed M15 runs."""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional

from config import SIGNAL_COOLDOWN_HOURS

COOLDOWN_FILE = Path(__file__).resolve().parent / "cooldown.json"


def _utc_now(now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _load() -> dict:
    try:
        payload = json.loads(COOLDOWN_FILE.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save(payload: dict) -> None:
    COOLDOWN_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = COOLDOWN_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, COOLDOWN_FILE)


def _key(symbol: str, direction: str) -> str:
    return f"{str(symbol).strip().upper()}|{str(direction).strip().upper()}"


def is_on_cooldown(symbol: str, direction: str, now: Optional[datetime] = None) -> bool:
    """Whether the exact symbol/direction pair was recorded within cooldown."""
    stamp = _load().get(_key(symbol, direction))
    try:
        sent_at = datetime.fromisoformat(stamp)
        if sent_at.tzinfo is None:
            sent_at = sent_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    age = _utc_now(now) - sent_at.astimezone(timezone.utc)
    return timedelta(0) <= age < timedelta(hours=SIGNAL_COOLDOWN_HOURS)


def filter_signals(signals: Iterable, now: Optional[datetime] = None) -> list:
    """Remove BUY/SELL duplicates in cooldown; NEUTRAL watchlist is unaffected."""
    output = []
    seen = set()
    for signal in signals:
        direction = str(getattr(signal, "action", "")).upper()
        symbol = getattr(signal, "symbol", "")
        key = _key(symbol, direction)
        if direction in ("BUY", "SELL"):
            if key in seen or is_on_cooldown(symbol, direction, now):
                continue
            seen.add(key)
        output.append(signal)
    return output


def record_sent_signals(signals: Iterable, now: Optional[datetime] = None) -> None:
    """Record signal timestamps after a successful Telegram message send."""
    timestamp = _utc_now(now).isoformat(timespec="seconds")
    payload = _load()
    for signal in signals:
        direction = str(getattr(signal, "action", "")).upper()
        if direction in ("BUY", "SELL"):
            payload[_key(getattr(signal, "symbol", ""), direction)] = timestamp
    _save(payload)
