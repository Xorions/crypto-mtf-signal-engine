"""High impact USD news blackout with a small persistent feed cache.

Feed: Forex Factory's public weekly JSON calendar. Event timestamps are UTC.
If the feed is unavailable and no usable cache exists, the filter fails open
and logs a warning so a calendar outage cannot silently halt the signal bot.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import requests

from config import REQUEST_TIMEOUT

log = logging.getLogger("signal-bot.news")
CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
DATA_DIR = Path(__file__).resolve().parent
CACHE_PATH = DATA_DIR / "news_calendar_cache.json"
STATE_PATH = DATA_DIR / "news_filter_state.json"
CACHE_TTL = timedelta(minutes=30)
BLACKOUT = timedelta(minutes=45)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _parse_time(value: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _load_events(now: datetime) -> list:
    cached = _read_json(CACHE_PATH, {})
    fetched_at = _parse_time(cached.get("fetched_at", "")) if isinstance(cached, dict) else None
    if fetched_at and now - fetched_at < CACHE_TTL and isinstance(cached.get("events"), list):
        return cached["events"]
    try:
        response = requests.get(CALENDAR_URL, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("format feed kalender bukan list")
        events = [
            event for event in payload
            if isinstance(event, dict)
            and str(event.get("country", "")).upper() == "USD"
            and str(event.get("impact", "")).lower() in ("high", "red folder")
            and _parse_time(event.get("date", ""))
        ]
        _write_json(CACHE_PATH, {"fetched_at": now.isoformat(), "events": events})
        return events
    except (requests.RequestException, ValueError) as exc:
        log.warning("Feed kalender berita gagal: %s", exc)
        if isinstance(cached, dict) and isinstance(cached.get("events"), list):
            return cached["events"]
        return []


def active_blackout(now: Optional[datetime] = None) -> Optional[dict]:
    """Return first active high-impact USD event, or None outside blackout."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    for event in _load_events(now):
        event_time = _parse_time(event.get("date", ""))
        if event_time and abs((now - event_time).total_seconds()) <= BLACKOUT.total_seconds():
            return event
    return None


def claim_blackout_warning(event: dict, now: Optional[datetime] = None) -> bool:
    """Persist one warning claim per event so M15 cycles cannot spam Telegram."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    event_time = _parse_time(event.get("date", ""))
    event_key = f"{event.get('title', 'USD news')}|{event_time.isoformat() if event_time else ''}"
    state = _read_json(STATE_PATH, {})
    warned = state.get("warned", {}) if isinstance(state, dict) else {}
    if event_key in warned:
        return False
    cutoff = now - timedelta(days=14)
    warned = {
        key: stamp for key, stamp in warned.items()
        if (_parse_time(stamp) or datetime.min.replace(tzinfo=timezone.utc)) >= cutoff
    }
    warned[event_key] = now.isoformat()
    _write_json(STATE_PATH, {"warned": warned})
    return True


def format_warning(event: dict) -> str:
    """Telegram HTML warning with the event time shown in UTC."""
    event_time = _parse_time(event.get("date", ""))
    when = event_time.strftime("%d %b %H:%M UTC") if event_time else "sekarang"
    title = str(event.get("title") or "High impact USD news")
    return (
        "⚠️ <b>BLACKOUT BERITA USD</b>\n"
        f"{title} · {when}\n"
        "Pemindaian sinyal baru dijeda selama 45 menit sebelum dan sesudah rilis."
    )
