"""Entry point bot sinyal trading Day Trading Lanjutan.

Alur per eksekusi:
1. Quick scan top koin (satu panggilan CoinGecko) untuk shortlist kandidat.
2. Deep scan Multi-Timeframe (MTF) untuk kandidat: HTF 4H/1D (trend bias) +
   LTF 1H/15M (entry/SL/TP) + konfluensi SMC, S&D/S&R, MACD/RSI, Whale/Volume.
3. Evaluasi sinyal dari sesi sebelumnya (performance tracking); hasil disimpan
   kembali ke history agar win-rate terkumulasi, ditambah ringkasan performa
   mingguan di pesan.
4. Kirim pesan ke Telegram (evaluasi di atas, lalu daftar sinyal dengan
   "Confluence Checklist"), lalu lampirkan gambar chart TradingView untuk
   SETIAP sinyal BUY/SELL sebagai album foto (level Entry/SL/TP) bila
   CHART_IMG_API_KEY tersedia, simpan sinyal sesi ini ke history.

Jadwal 2x sehari (GitHub Actions): 10:00 WIB (Sesi Pagi) & 16:00 WIB (Sesi Malam).
Jalankan sekali atau loop M15 dengan Python 3.12:
  & 'C:\Users\HP\AppData\Local\Programs\Python\Python312\python.exe' bot.py --loop
"""

import logging
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (ValueError, OSError):
        pass

from config import (
    EVALUATION_MAX_AGE_DAYS,
    EVALUATION_CHAT_ID,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TOP_COINS,
)
from data.history import (
    append_signals,
    current_session,
    format_evaluation,
    format_winrate_summary,
    load_entries,
    load_last_entry,
    pending_evaluation_entries,
    save_entries,
    session_label,
    update_results,
)
from data.cooldown import filter_signals, record_sent_signals
from data.market import coin_price_map, get_prices_for_ids, get_top_coins
from data.news_filter import active_blackout, claim_blackout_warning, format_warning
from signals.engine import ACTION_BUY, ACTION_SELL, format_message, rank_signals
from telegram_sender import TelegramSendError, send_media_group, send_telegram

from execution.chart_visualizer import generate_chart_url

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("signal-bot")
WIB = timezone(timedelta(hours=7))
EVALUATION_STATE_FILE = Path(__file__).resolve().parent / "data" / "evaluation_state.json"


def run_scan() -> tuple:
    """Quick scan -> shortlist -> deep scan MTF -> daftar sinyal final."""
    log.info("Mengambil top %d koin dari CoinGecko...", TOP_COINS)
    coins = get_top_coins()
    log.info("Ditemukan %d koin (setelah filter stablecoin).", len(coins))

    signals = rank_signals(coins)
    log.info("Terpilih %d sinyal terbaik.", len(signals))
    for sig in signals:
        log.info(
            "Sinyal %s -> %s (skor %+.1f) | HTF %s | %s",
            sig.symbol,
            sig.action,
            sig.score,
            sig.ht_bias or "-",
            " | ".join(f"{k}:{a}/{t}" for k, (a, t) in sig.checklist.items()) or "no-MTF",
        )
    return signals, coins


def evaluate_previous_session(coins: list) -> str:
    """Evaluasi sinyal sesi-sesi yang belum tuntas + ringkasan win-rate.

    Hasil evaluasi disimpan kembali ke `data/history.json` (field `result`
    per sinyal, hasil final terkunci) sehingga win-rate terkumulasi antar
    sesi — file ini di-commit ulang oleh GitHub Actions tiap sesi.
    """
    price_map = coin_price_map(coins)
    entries = load_entries()
    pending = pending_evaluation_entries(entries)

    missing_ids = sorted(
        {
            record.get("coin_id")
            for entry in pending
            for record in entry.get("signals", [])
            if record.get("coin_id") and record.get("coin_id") not in price_map
        }
    )
    if missing_ids:
        try:
            price_map.update(get_prices_for_ids(missing_ids))
        except Exception as exc:  # noqa: BLE001 - evaluasi tidak boleh menggagalkan briefing
            log.warning("Gagal mengambil harga evaluasi sesi sebelumnya: %s", exc)

    try:
        if update_results(entries, pending, price_map):
            save_entries(entries)
            log.info("Hasil evaluasi %d entri history diperbarui.", len(pending))
    except Exception as exc:  # noqa: BLE001 - pencatatan tidak boleh menggagalkan briefing
        log.warning("Gagal menyimpan hasil evaluasi ke history: %s", exc)

    # Tampilkan SELALU entri sesi terakhir (hasil per-sinyal lengkap dengan
    # badge TP/SL/FLOATING), selama usianya dalam jendela
    # EVALUATION_MAX_AGE_DAYS. Entri lebih tua dari itu dianggap basi dan
    # tidak diulang — mencegah evaluasi lama muncul terus-menerus saat sesi
    # baru belum menghasilkan sinyal BUY/SELL.
    prev_entry = load_last_entry(max_age_days=EVALUATION_MAX_AGE_DAYS)
    if prev_entry is not None:
        message = format_evaluation(prev_entry, price_map)
    elif not entries:
        message = (
            "<b>📊 EVALUASI SINYAL SESI SEBELUMNYA</b>\n"
            "🗓️ Belum ada data sesi sebelumnya."
        )
    else:
        message = (
            "<b>📊 EVALUASI SINYAL</b>\n"
            "🗓️ Belum ada sesi baru untuk dievaluasi — "
            "sinyal terakhir sudah tuntas/kedaluwarsa."
        )
    try:
        summary = format_winrate_summary(entries=entries)
    except Exception as exc:  # noqa: BLE001 - ringkasan tidak boleh menggagalkan briefing
        log.warning("Gagal membuat ringkasan performa: %s", exc)
        summary = ""
    if summary:
        message += "\n\n" + summary
    return message


def _fmt_num(value: float) -> str:
    """Format harga singkat tanpa kehilangan presisi koin micro-cap."""
    try:
        return f"{float(value):.8g}"
    except (TypeError, ValueError):
        return "-"


def _chart_caption(sig) -> str:
    arrow = "🟢" if sig.action == ACTION_BUY else "🔴"
    return (
        f"{arrow} <b>#{sig.symbol} {sig.action}</b> · TF {sig.ltf} · "
        f"Conf {sig.confidence}%\n"
        f"Entry {_fmt_num(sig.price)} | SL {_fmt_num(sig.sl)} | "
        f"TP1 {_fmt_num(sig.tp1)} | TP2 {_fmt_num(sig.tp2)}"
    )


def build_signal_charts(signals: list) -> list:
    """Buat URL chart untuk SETIAP sinyal BUY/SELL (best-effort).

    Sinyal yang gagal dibuat chart-nya (mis. koin micro-cap yang tidak
    terdaftar di bursa manapun yang didukung TradingView) dilewati tanpa
    menggagalkan sinyal lain.
    """
    charts = []
    for sig in signals:
        if sig.action not in (ACTION_BUY, ACTION_SELL):
            continue
        # ltf bisa berbentuk "1H/15M" — chart memakai timeframe pertama.
        timeframe = (sig.ltf or "1H").split("/")[0].strip()
        try:
            url = generate_chart_url(
                sig.symbol,
                sig.action,
                sig.price,
                sig.sl,
                sig.tp1,
                sig.tp2,
                timeframe=timeframe,
            )
        except Exception as exc:  # noqa: BLE001 - chart pelengkap, jangan crash
            log.warning("Gagal membuat chart %s: %s", sig.symbol, exc)
            url = None
        if not url:
            log.warning("Chart %s tidak tersedia — dilewati.", sig.symbol)
            continue
        charts.append({"image_url": url, "caption": _chart_caption(sig)})
    return charts


def _evaluation_already_sent(today: str) -> bool:
    try:
        state = json.loads(EVALUATION_STATE_FILE.read_text(encoding="utf-8"))
        return state.get("last_sent_date") == today
    except (OSError, ValueError, AttributeError):
        return False


def _mark_evaluation_sent(today: str) -> None:
    EVALUATION_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = EVALUATION_STATE_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps({"last_sent_date": today}, indent=2), encoding="utf-8")
    os.replace(temp, EVALUATION_STATE_FILE)


def seconds_until_next_m15(now: datetime = None) -> float:
    """Seconds to the next quarter-hour boundary plus the required 15s delay."""
    now = now or datetime.now(WIB)
    if now.tzinfo is None:
        now = now.replace(tzinfo=WIB)
    now = now.astimezone(WIB)
    minute_floor = (now.minute // 15) * 15
    target = now.replace(minute=minute_floor, second=15, microsecond=0)
    if target <= now:
        target += timedelta(minutes=15)
    return max(0.0, (target - now).total_seconds())


def run_cycle(now: datetime = None) -> int:
    now = (now or datetime.now(WIB)).astimezone(WIB)
    session = current_session()

    # Kalender berita hanya memblokir scan sinyal; evaluasi tetap bisa berjalan
    # pada siklus berikutnya setelah jendela blackout selesai.
    event = active_blackout()
    if event:
        if claim_blackout_warning(event):
            try:
                send_telegram(format_warning(event))
            except TelegramSendError as exc:
                log.warning("Peringatan blackout gagal dikirim: %s", exc)
        log.info("Scan dilewati karena blackout berita USD: %s", event.get("title"))
        return 0

    try:
        signals, coins = run_scan()
    except Exception as exc:  # noqa: BLE001 - laporkan error apa pun agar terlihat di CI
        log.error("Gagal menjalankan scan: %s", exc)
        return 1

    try:
        evaluation = evaluate_previous_session(coins)
    except Exception as exc:  # noqa: BLE001
        log.warning("Gagal mengevaluasi sesi sebelumnya: %s", exc)
        evaluation = (
            "<b>📊 EVALUASI SINYAL SESI SEBELUMNYA</b>\n🗓️ Gagal memuat data evaluasi."
        )

    signals = filter_signals(signals, now)
    timestamp = now.strftime("%A, %d %b %Y, %H:%M WIB")
    body = format_message(
        signals, timestamp, len(coins), session_label=session_label(session)
    )
    today = now.strftime("%Y-%m-%d")
    send_daily_evaluation = now.hour >= 7 and not _evaluation_already_sent(today)

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log.warning("Kredensial belum diisi di .env - hasil hanya ditampilkan di konsol.")
        if send_daily_evaluation:
            print("\n" + evaluation + "\n")
        print("\n" + body + "\n")
        return 0

    try:
        if send_daily_evaluation:
            send_telegram(evaluation, chat_id=EVALUATION_CHAT_ID)
            _mark_evaluation_sent(today)
        # Briefing teks penuh dulu (sendMessage), lalu album chart untuk
        # setiap sinyal BUY/SELL (caption ringkas per chart).
        send_telegram(body)
        charts = build_signal_charts(signals)
        if charts:
            log.info("Mengirim %d gambar chart...", len(charts))
            send_media_group(charts)
        append_signals(signals, session=session)
        record_sent_signals(signals, now)
        log.info("Pesan terkirim ke Telegram & history sinyal (%s) tersimpan.", session)
        return 0
    except TelegramSendError as exc:
        log.error("Gagal mengirim: %s", exc)
        return 1


def run_loop() -> int:
    """Run forever on each closed M15 candle (quarter hour + 15 seconds)."""
    log.info("Mode loop M15 aktif; jadwal tiap xx:00/15/30/45:15 WIB.")
    while True:
        try:
            delay = seconds_until_next_m15()
            log.info("Siklus berikutnya dalam %.1f detik.", delay)
            time.sleep(delay)
            run_cycle()
        except Exception:  # noqa: BLE001 - temporary failure must not kill 24/7 loop
            log.exception("Siklus loop gagal; proses tetap hidup untuk jadwal berikutnya.")


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Pure signal and chart assistant")
    parser.add_argument("--loop", action="store_true", help="jalankan terus pada jadwal candle M15")
    args = parser.parse_args(argv)
    if args.loop:
        return run_loop()
    try:
        return run_cycle()
    except Exception:  # noqa: BLE001
        log.exception("Siklus scan gagal")
        return 1


if __name__ == "__main__":
    sys.exit(main())
