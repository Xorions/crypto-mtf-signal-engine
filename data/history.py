"""Penyimpanan & evaluasi performa sinyal antar sesi (performance tracking).

Bot berjalan 2x sehari (Sesi Pagi 10:00 WIB dan Sesi Malam 16:00 WIB). Sinyal
yang dikirim disimpan di `data/history.json` dengan kunci (tanggal, sesi).
Setiap sesi HARUS dievaluasi pada sesi berikutnya: sesi Malam mengevaluasi
sinyal sesi Pagi (hari yang sama), sesi Pagi mengevaluasi sinyal sesi Malam
(hari sebelumnya).

Evaluasi membandingkan Entry/SL/TP dengan harga terkini (atau high/low 24j):
HIT TP1, HIT TP2, HIT SL, atau FLOATING. Prioritas hasil: HIT TP2 > HIT TP1 >
HIT SL > FLOATING karena urutan pencapaian level tak bisa diketahui dari
high/low saja.

Hasil evaluasi DISIMPAN KEMBALI ke history (field `result` per sinyal) agar
terkumulasi antar sesi — hasil final (TP1/TP2/SL) terkunci dan tidak pernah
diturunkan; FLOATING boleh ditingkatkan pada evaluasi berikutnya sampai usia
entri melewati EVALUATION_MAX_AGE_DAYS. Dari hasil tersimpan itu dihitung
ringkasan win-rate mingguan (`winrate_stats` / `format_winrate_summary`)
yang ditampilkan di briefing Telegram.
"""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from config import EVALUATION_MAX_AGE_DAYS, WINRATE_WINDOW_DAYS
from signals.engine import ACTION_BUY, ACTION_SELL, Signal, signal_levels

HISTORY_FILE = "data/history.json"

SESSION_PAGI = "PAGI"
SESSION_MALAM = "MALAM"
SESSION_ORDER = {SESSION_PAGI: 0, SESSION_MALAM: 1}
DEFAULT_SESSION = SESSION_PAGI
WIB_OFFSET = timedelta(hours=7)

RESULT_TP2 = "HIT TP2"
RESULT_TP1 = "HIT TP1"
RESULT_SL = "HIT SL"
RESULT_FLOATING = "FLOATING"

RESULTS_ORDER = (RESULT_TP2, RESULT_TP1, RESULT_SL, RESULT_FLOATING)

# Hasil yang dianggap tuntas (trade selesai) untuk statistik win-rate.
FINAL_RESULTS = (RESULT_TP2, RESULT_TP1, RESULT_SL)
_FINAL_RESULTS_SET = set(FINAL_RESULTS)

_RESULT_BADGE = {
    RESULT_TP2: "🎯",
    RESULT_TP1: "✅",
    RESULT_SL: "❌",
}

_SESSION_LABEL = {
    SESSION_PAGI: "Pagi (10:00 WIB)",
    SESSION_MALAM: "Malam (16:00 WIB)",
}


def _now_wib() -> datetime:
    return datetime.now(timezone(WIB_OFFSET))


def current_session() -> str:
    """Sesi saat ini berdasarkan jam lokal WIB (10:00 = PAGI, 16:00 = MALAM)."""
    return SESSION_PAGI if _now_wib().hour < 13 else SESSION_MALAM


def session_label(session: str) -> str:
    return _SESSION_LABEL.get(session, session or DEFAULT_SESSION)


@dataclass
class Eval:
    symbol: str
    action: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    result: str
    price: float


def load_entries() -> List[Dict[str, Any]]:
    """Seluruh entri history yang tersimpan di HISTORY_FILE."""
    try:
        with open(HISTORY_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    entries = data.get("entries", [])
    return entries if isinstance(entries, list) else []


def _save_entries(entries: List[Dict[str, Any]]) -> None:
    parent = os.path.dirname(HISTORY_FILE)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = HISTORY_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"entries": entries}, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, HISTORY_FILE)


def save_entries(entries: List[Dict[str, Any]]) -> None:
    """Simpan kembali seluruh entri history (publik, dipakai bot.py)."""
    _save_entries(entries)


def append_signals(signals: List[Signal], session: Optional[str] = None) -> None:
    """Simpan sinyal BUY/SELL yang dikirim sesi ini ke history.

    Satu kunci (tanggal, sesi) selalu menghasilkan satu evaluasi — entri dengan
    kunci yang sama ditimpa bila bot dijalankan ulang di sesi yang sama.
    """
    session = session or current_session()
    records: List[Dict[str, Any]] = []
    for sig in signals:
        if sig.action not in (ACTION_BUY, ACTION_SELL):
            continue
        sl, tp1, tp2 = signal_levels(sig)
        records.append(
            {
                "coin_id": sig.coin_id,
                "symbol": sig.symbol,
                "name": sig.name,
                "action": sig.action,
                "entry": sig.price,
                "sl": sl,
                "tp1": tp1,
                "tp2": tp2,
                "confidence": sig.confidence,
            }
        )
    if not records:
        return
    now = _now_wib()
    date = now.strftime("%Y-%m-%d")
    entries = [
        e
        for e in load_entries()
        if not (e.get("date") == date and e.get("session", DEFAULT_SESSION) == session)
    ]
    entries.append(
        {
            "date": date,
            "session": session,
            "saved_at": now.isoformat(timespec="seconds"),
            "signals": records,
        }
    )
    _save_entries(entries)


def _entry_key(entry: Dict[str, Any]) -> tuple:
    return (
        str(entry.get("date", "")),
        SESSION_ORDER.get(entry.get("session", DEFAULT_SESSION), -1),
    )


def load_last_entry(
    session: Optional[str] = None, max_age_days: Optional[int] = None
) -> Optional[Dict[str, Any]]:
    """Entri sesi terakhir yang BUKAN sesi berjalan (untuk dievaluasi).

    Bila `max_age_days` diisi, entri lebih tua dari jendela itu diabaikan
    (return None) — mencegah evaluasi lama ditampilkan terus-menerus saat
    sesi baru belum menghasilkan sinyal BUY/SELL.
    """
    session = session or current_session()
    today = _now_wib().strftime("%Y-%m-%d")
    candidates = [
        e
        for e in load_entries()
        if not (e.get("date") == today and e.get("session", DEFAULT_SESSION) == session)
    ]
    if not candidates:
        return None
    candidates.sort(key=_entry_key, reverse=True)
    newest = candidates[0]
    if max_age_days is not None:
        entry_dt = _entry_date(newest)
        if entry_dt is None:
            return None
        if (_now_wib() - entry_dt) >= timedelta(days=max_age_days):
            return None
    return newest


def _evaluate_one(record: Dict[str, Any], price_info: Dict[str, float]) -> Eval:
    symbol = str(record.get("symbol", "?"))
    action = str(record.get("action", ACTION_BUY))
    entry = float(record.get("entry") or 0)
    sl = float(record.get("sl") or 0)
    tp1 = float(record.get("tp1") or 0)
    tp2 = float(record.get("tp2") or 0)
    current = float((price_info or {}).get("current_price") or 0)

    if current <= 0 or entry <= 0:
        return Eval(symbol, action, entry, sl, tp1, tp2, RESULT_FLOATING, current)

    high = float((price_info or {}).get("high_24h") or 0) or current
    low = float((price_info or {}).get("low_24h") or 0) or current

    if action == ACTION_SELL:
        if low <= tp2:
            result = RESULT_TP2
        elif low <= tp1:
            result = RESULT_TP1
        elif high >= sl:
            result = RESULT_SL
        else:
            result = RESULT_FLOATING
    else:
        if high >= tp2:
            result = RESULT_TP2
        elif high >= tp1:
            result = RESULT_TP1
        elif low <= sl:
            result = RESULT_SL
        else:
            result = RESULT_FLOATING
    return Eval(symbol, action, entry, sl, tp1, tp2, result, current)


def evaluate_entry(
    entry: Optional[Dict[str, Any]], price_map: Dict[str, Dict[str, float]]
) -> List[Eval]:
    """Evaluasi semua sinyal pada `entry` dengan peta harga terkini."""
    if not entry:
        return []
    evals: List[Eval] = []
    for record in entry.get("signals", []):
        info = price_map.get(str(record.get("coin_id", "")), {})
        evals.append(_evaluate_one(record, info))
    return evals


# --- Pencatatan hasil evaluasi & win-rate -------------------------------------


def _stored_result(record: Dict[str, Any]) -> str:
    return str(record.get("result") or "")


def _result_rank(result: str) -> int:
    """Semakin kecil semakin baik (TP2 > TP1 > SL > FLOATING > kosong)."""
    try:
        return RESULTS_ORDER.index(result)
    except ValueError:
        return len(RESULTS_ORDER)


def _entry_date(entry: Dict[str, Any]) -> Optional[datetime]:
    try:
        naive = datetime.strptime(str(entry.get("date", "")), "%Y-%m-%d")
    except ValueError:
        return None
    return naive.replace(tzinfo=timezone(WIB_OFFSET))


def pending_evaluation_entries(
    entries: Optional[List[Dict[str, Any]]] = None,
    session: Optional[str] = None,
    max_age_days: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Entri yang masih perlu dievaluasi (ada sinyal belum tuntas).

    Entri sesi berjalan hari ini dikecualikan (baru saja dibuat), dan entri
    lebih tua dari `max_age_days` dibiarkan mengambang selamanya agar daftar
    evaluasi tidak membesar tanpa batas.
    """
    session = session or current_session()
    max_age = EVALUATION_MAX_AGE_DAYS if max_age_days is None else max_age_days
    now = _now_wib()
    today = now.strftime("%Y-%m-%d")
    pending: List[Dict[str, Any]] = []
    for entry in load_entries() if entries is None else entries:
        if entry.get("date") == today and entry.get("session", DEFAULT_SESSION) == session:
            continue
        entry_dt = _entry_date(entry)
        if entry_dt is None or (now - entry_dt) >= timedelta(days=max_age):
            continue
        if any(_stored_result(r) not in _FINAL_RESULTS_SET for r in entry.get("signals", [])):
            pending.append(entry)
    pending.sort(key=_entry_key)
    return pending


def _apply_results(entry: Dict[str, Any], evals: List[Eval]) -> bool:
    """Terapkan hasil evaluasi ke record sinyal (hanya upgrade, tak pernah turun).

    Hasil final (TP1/TP2/SL) terkunci; FLOATING boleh ditingkatkan pada
    evaluasi berikutnya. Return True bila ada perubahan.
    """
    changed = False
    for record, ev in zip(entry.get("signals", []), evals):
        previous = _stored_result(record)
        if previous in _FINAL_RESULTS_SET:
            continue
        if _result_rank(ev.result) < _result_rank(previous):
            record["result"] = ev.result
            record["result_price"] = ev.price
            record["result_at"] = _now_wib().isoformat(timespec="seconds")
            changed = True
    return changed


def update_results(
    entries: List[Dict[str, Any]],
    pending: List[Dict[str, Any]],
    price_map: Dict[str, Dict[str, float]],
) -> bool:
    """Evaluasi entri pending lalu simpan hasilnya ke dalam `entries`.

    Return True bila ada hasil baru yang tersimpan (caller yang menyimpan file).
    """
    changed = False
    for ref in pending:
        target = _find_entry(entries, ref)
        if target is None:
            continue
        if _apply_results(target, evaluate_entry(ref, price_map)):
            changed = True
    return changed


def _find_entry(
    entries: List[Dict[str, Any]], ref: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    key = (
        ref.get("date"),
        ref.get("session", DEFAULT_SESSION),
        ref.get("saved_at"),
    )
    for entry in entries:
        candidate = (
            entry.get("date"),
            entry.get("session", DEFAULT_SESSION),
            entry.get("saved_at"),
        )
        if candidate == key:
            return entry
    return None


def _trade_r_multiple(record: Dict[str, Any], result: str) -> float:
    """Hasil trade dalam satuan R (risiko = |entry − SL|).

    TP1 → full TP1. TP2 → 50% TP1 + 50% TP2 (mencerminkan exit executor Bybit).
    SL → -1R. Nilai tak valid → 0.0 (netral).
    """
    try:
        entry = float(record.get("entry") or 0)
        sl = float(record.get("sl") or 0)
        tp1 = float(record.get("tp1") or 0)
        tp2 = float(record.get("tp2") or 0)
        action = str(record.get("action") or ACTION_BUY)
    except (TypeError, ValueError):
        return 0.0
    risk = abs(entry - sl)
    if risk <= 0 or entry <= 0:
        return 0.0
    sign = -1.0 if action == ACTION_SELL else 1.0

    def _level_r(level: float) -> Optional[float]:
        return sign * (level - entry) / risk if level > 0 else None

    if result == RESULT_SL:
        return -1.0
    if result == RESULT_TP1:
        return _level_r(tp1) or 0.0
    if result == RESULT_TP2:
        r_tp1, r_tp2 = _level_r(tp1), _level_r(tp2)
        if r_tp1 is None and r_tp2 is None:
            return 0.0
        if r_tp1 is None:
            return r_tp2 or 0.0
        if r_tp2 is None:
            return r_tp1
        return 0.5 * r_tp1 + 0.5 * r_tp2
    return 0.0


def winrate_stats(
    entries: Optional[List[Dict[str, Any]]] = None,
    days: Optional[int] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Statistik performa sinyal dalam jendela `days` hari terakhir.

    Hanya sinyal bertanda hasil dari `record_results`/`update_results` yang
    dihitung tuntas; sisanya FLOATING/mengambang. Ekspektasi = rata-rata R
    per trade tuntas (TP2 dihitung 50%/50% seperti exit autotrade).
    """
    window = WINRATE_WINDOW_DAYS if days is None else days
    now = now or _now_wib()
    cutoff = now - timedelta(days=window)
    counts = {RESULT_TP2: 0, RESULT_TP1: 0, RESULT_SL: 0}
    total = closed = 0
    floating = 0
    r_sum = 0.0
    dates: List[str] = []
    for entry in load_entries() if entries is None else entries:
        entry_dt = _entry_date(entry)
        if entry_dt is None or entry_dt < cutoff:
            continue
        dates.append(str(entry.get("date", "")))
        for record in entry.get("signals", []):
            total += 1
            result = _stored_result(record)
            if result in counts:
                counts[result] += 1
                closed += 1
                r_sum += _trade_r_multiple(record, result)
            elif not result or result == RESULT_FLOATING:
                floating += 1
    wins = counts[RESULT_TP1] + counts[RESULT_TP2]
    return {
        "days": window,
        "total": total,
        "closed": closed,
        "floating": floating,
        "tp2": counts[RESULT_TP2],
        "tp1": counts[RESULT_TP1],
        "sl": counts[RESULT_SL],
        "win_rate": (wins / closed * 100.0) if closed else None,
        "expectancy": (r_sum / closed) if closed else None,
        "first_date": min(dates) if dates else "",
        "last_date": max(dates) if dates else "",
    }


def _result_label(ev: Eval) -> str:
    if ev.result == RESULT_FLOATING:
        if ev.price <= 0:
            return "⏳ FLOATING (no data)"
        pct = (ev.price - ev.entry) / ev.entry * 100
        return f"⏳ FLOATING ({pct:+.1f}%)"
    level = {
        RESULT_TP2: ev.tp2,
        RESULT_TP1: ev.tp1,
        RESULT_SL: ev.sl,
    }[ev.result]
    pct = (level - ev.entry) / ev.entry * 100
    return f"{_RESULT_BADGE[ev.result]} {ev.result} ({pct:+.1f}%)"


def format_evaluation(
    entry: Optional[Dict[str, Any]], price_map: Dict[str, Dict[str, float]]
) -> str:
    """Ringkasan evaluasi sinyal sesi sebelumnya, diletakkan di atas pesan."""
    if not entry:
        return "<b>📊 EVALUASI SINYAL SESI SEBELUMNYA</b>\n🗓️ Belum ada data sesi sebelumnya."

    date_display = str(entry.get("date", ""))
    try:
        date_display = datetime.strptime(date_display, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        pass

    prev_session = str(entry.get("session", DEFAULT_SESSION))
    evals = evaluate_entry(entry, price_map)
    counts = {result: 0 for result in RESULTS_ORDER}
    for ev in evals:
        counts[ev.result] = counts.get(ev.result, 0) + 1

    lines = [
        "<b>📊 EVALUASI SINYAL SESI SEBELUMNYA</b>",
        f"🗓️ {date_display} · Sesi {session_label(prev_session)}",
        (
            f"🎯 HIT TP2: {counts[RESULT_TP2]} · ✅ HIT TP1: {counts[RESULT_TP1]} · "
            f"❌ HIT SL: {counts[RESULT_SL]} · ⏳ FLOATING: {counts[RESULT_FLOATING]}"
        ),
    ]
    if not evals:
        lines.append("Tidak ada sinyal BUY/SELL untuk dievaluasi.")
        return "\n".join(lines)

    lines.append("━━━━━━━━━━━━")
    for index, ev in enumerate(evals, start=1):
        lines.append(f"{index}. #{ev.symbol} ({ev.action}) → {_result_label(ev)}")
    return "\n".join(lines)


def format_winrate_summary(
    days: Optional[int] = None,
    entries: Optional[List[Dict[str, Any]]] = None,
    now: Optional[datetime] = None,
) -> str:
    """Ringkasan win-rate mingguan dari hasil evaluasi yang tersimpan.

    Ditampilkan di briefing setelah blok evaluasi sesi sebelumnya. Hasil
    dihitung dari field `result` pada data/history.json (bukan harga live),
    sehingga terkumulasi antar sesi.
    """
    stats = winrate_stats(entries=entries, days=days, now=now)
    window = stats["days"]
    header = f"<b>📈 PERFORMA SINYAL {window} HARI TERAKHIR</b>"
    if stats["total"] == 0:
        return f"{header}\n🗓️ Belum ada sinyal dalam {window} hari terakhir."

    lines = [header]
    try:
        first = datetime.strptime(stats["first_date"], "%Y-%m-%d").strftime("%d %b")
        last = datetime.strptime(stats["last_date"], "%Y-%m-%d").strftime("%d %b %Y")
        if first and last:
            lines.insert(1, f"🗓️ {first} – {last}")
    except ValueError:
        pass

    lines.append(
        f"Sinyal: {stats['total']} · Tuntas: {stats['closed']} · "
        f"⏳ Mengambang: {stats['floating']}"
    )
    lines.append(
        f"🎯 TP2: {stats['tp2']} · ✅ TP1: {stats['tp1']} · ❌ SL: {stats['sl']}"
    )

    if stats["win_rate"] is None:
        verdict = "⏳ Belum ada sinyal tuntas untuk menghitung win rate."
    else:
        verdict = (
            f"✅ Win rate: {stats['win_rate']:.0f}% ({stats['tp1'] + stats['tp2']}"
            f"/{stats['closed']} tuntas)"
        )
        if stats["expectancy"] is not None:
            verdict += f" · 📊 Ekspektasi: {stats['expectancy']:+.2f}R/trade"
    lines.append(verdict)
    return "\n".join(lines)
