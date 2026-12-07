"""Tes unit untuk data/history.py: penyimpanan & evaluasi per sesi (PAGI/MALAM)
plus pencatatan hasil tuntas (HIT TP1/TP2/SL) dan statistik win-rate."""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import data.history as history
from signals.engine import ACTION_BUY, ACTION_SELL, Signal


def _signal(symbol, coin_id, action=ACTION_BUY, price=100.0, sl=None, tp1=None, tp2=None):
    return Signal(
        coin_id=coin_id,
        symbol=symbol,
        name=symbol,
        price=price,
        price_change_24h=0.0,
        score=4.0,
        action=action,
        confidence=80,
        sl=sl if sl is not None else price * 0.92,
        tp1=tp1 if tp1 is not None else price * 1.05,
        tp2=tp2 if tp2 is not None else price * 1.10,
    )


class SessionTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        history.HISTORY_FILE = os.path.join(self._tmp.name, "history.json")

    def tearDown(self):
        self._tmp.cleanup()


class TestSessions(SessionTestCase):
    def test_append_and_load_by_session(self):
        history.append_signals([_signal("BTC", "bitcoin")], session=history.SESSION_PAGI)
        entry = history.load_last_entry(session=history.SESSION_MALAM)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["session"], history.SESSION_PAGI)
        self.assertEqual(entry["signals"][0]["symbol"], "BTC")

    def test_same_session_overwrites(self):
        history.append_signals([_signal("BTC", "bitcoin", price=100.0)], session=history.SESSION_PAGI)
        history.append_signals([_signal("ETH", "ethereum", price=50.0)], session=history.SESSION_PAGI)
        entries = history.load_entries()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["signals"][0]["symbol"], "ETH")

    def test_malam_evaluates_pagi(self):
        history.append_signals([_signal("BTC", "bitcoin", price=100.0)], session=history.SESSION_PAGI)
        price_map = {
            "bitcoin": {"current_price": 112.0, "high_24h": 115.0, "low_24h": 99.0}
        }
        entry = history.load_last_entry(session=history.SESSION_MALAM)
        evals = history.evaluate_entry(entry, price_map)
        self.assertEqual(evals[0].result, history.RESULT_TP2)

    def test_pagi_evaluates_previous_day_malam(self):
        history.append_signals([_signal("BTC", "bitcoin", price=100.0)], session=history.SESSION_MALAM)
        entry = history.load_last_entry(session=history.SESSION_PAGI)
        self.assertEqual(entry["session"], history.SESSION_MALAM)

    def test_old_entry_without_session_defaults_pagi(self):
        history._save_entries(
            [
                {
                    "date": "2026-08-07",
                    "signals": [
                        {"coin_id": "x", "symbol": "X", "action": "BUY", "entry": 1, "sl": 0.9, "tp1": 1.05, "tp2": 1.1}
                    ],
                }
            ]
        )
        entry = history.load_last_entry(session=history.SESSION_MALAM)
        self.assertEqual(entry.get("session", history.DEFAULT_SESSION), history.DEFAULT_SESSION)

    def test_load_last_entry_respects_max_age_days(self):
        # Entri 10 hari lalu: tampil tanpa batas umur, None dengan jendela 3 hari.
        history._save_entries(
            [
                {
                    "date": _days_ago_wib(10),
                    "session": history.SESSION_MALAM,
                    "saved_at": "old",
                    "signals": [_record("OLD", "old")],
                }
            ]
        )
        self.assertIsNotNone(history.load_last_entry(session=history.SESSION_PAGI))
        self.assertIsNone(history.load_last_entry(session=history.SESSION_PAGI, max_age_days=3))


def _record(symbol, coin_id, action=ACTION_BUY, entry=100.0, sl=90.0, tp1=120.0, tp2=130.0, result=None):
    record = {
        "coin_id": coin_id,
        "symbol": symbol,
        "name": symbol,
        "action": action,
        "entry": entry,
        "sl": sl,
        "tp1": tp1,
        "tp2": tp2,
    }
    if result:
        record["result"] = result
    return record


_WIB_TZ = timezone(timedelta(hours=7))
_FIXED_NOW = datetime(2026, 8, 24, 12, 0, tzinfo=_WIB_TZ)


def _days_ago_wib(days: int) -> str:
    return (datetime.now(_WIB_TZ) - timedelta(days=days)).strftime("%Y-%m-%d")


class TestRecordResults(SessionTestCase):
    def test_update_results_persists_hit_tp(self):
        history._save_entries(
            [
                {
                    "date": _days_ago_wib(1),
                    "session": history.SESSION_PAGI,
                    "saved_at": "2026-08-20T10:00:00+07:00",
                    "signals": [_record("BTC", "bitcoin")],
                }
            ]
        )
        entries = history.load_entries()
        pending = history.pending_evaluation_entries(entries, session=history.SESSION_MALAM)
        self.assertEqual(len(pending), 1)
        price_map = {"bitcoin": {"current_price": 125.0, "high_24h": 131.0, "low_24h": 95.0}}
        self.assertTrue(history.update_results(entries, pending, price_map))
        history.save_entries(entries)
        with open(history.HISTORY_FILE, encoding="utf-8") as fh:
            stored = json.load(fh)
        signal = stored["entries"][0]["signals"][0]
        self.assertEqual(signal["result"], history.RESULT_TP2)
        self.assertEqual(signal["result_price"], 125.0)

    def test_final_result_locked_not_downgraded(self):
        history._save_entries(
            [
                {
                    "date": _days_ago_wib(1),
                    "session": history.SESSION_PAGI,
                    "saved_at": "2026-08-20T10:00:00+07:00",
                    "signals": [_record("BTC", "bitcoin", tp1=120.0, tp2=130.0)],
                }
            ]
        )
        entries = history.load_entries()
        pending = history.pending_evaluation_entries(entries, session=history.SESSION_MALAM)
        # Evaluasi pertama: kena TP1.
        pm_tp = {"bitcoin": {"current_price": 121.0, "high_24h": 121.5, "low_24h": 99.0}}
        self.assertTrue(history.update_results(entries, pending, pm_tp))
        history.save_entries(entries)
        # Evaluasi kedua (sesi berikutnya): harga jatuh ke SL — tidak boleh menurunkan hasil.
        entries = history.load_entries()
        from data.history import Eval

        evals = [
            Eval(
                symbol="BTC",
                action=ACTION_BUY,
                entry=100.0,
                sl=90.0,
                tp1=120.0,
                tp2=130.0,
                result=history.RESULT_SL,
                price=89.0,
            )
        ]
        self.assertFalse(history._apply_results(entries[0], evals))
        self.assertEqual(entries[0]["signals"][0]["result"], history.RESULT_TP1)

    def test_floating_upgraded_later(self):
        history._save_entries(
            [
                {
                    "date": _days_ago_wib(1),
                    "session": history.SESSION_PAGI,
                    "saved_at": "2026-08-20T10:00:00+07:00",
                    "signals": [_record("ETH", "ethereum")],
                }
            ]
        )
        entries = history.load_entries()
        pending = history.pending_evaluation_entries(entries, session=history.SESSION_MALAM)
        pm_mid = {"ethereum": {"current_price": 105.0, "high_24h": 106.0, "low_24h": 98.0}}
        # Evaluasi pertama mencatat FLOATING (dari tanpa hasil) — dihitung perubahan.
        self.assertTrue(history.update_results(entries, pending, pm_mid))
        self.assertEqual(entries[0]["signals"][0].get("result"), history.RESULT_FLOATING)
        history.save_entries(entries)

        pending = history.pending_evaluation_entries(entries, session=history.SESSION_PAGI)
        pm_tp = {"ethereum": {"current_price": 122.0, "high_24h": 123.0, "low_24h": 100.0}}
        self.assertTrue(history.update_results(entries, pending, pm_tp))
        self.assertEqual(entries[0]["signals"][0]["result"], history.RESULT_TP1)

    def test_pending_excludes_resolved_current_and_stale(self):
        today = _days_ago_wib(0)
        old = _days_ago_wib(10)
        history._save_entries(
            [
                {  # tuntas → tidak pending
                    "date": _days_ago_wib(2),
                    "session": history.SESSION_PAGI,
                    "saved_at": "a",
                    "signals": [_record("A", "a", result=history.RESULT_SL)],
                },
                {  # entri sesi berjalan (hari ini, PAGI) → tidak pending
                    "date": today,
                    "session": history.SESSION_PAGI,
                    "saved_at": "b",
                    "signals": [_record("B", "b")],
                },
                {  # terlalu tua → tidak pending
                    "date": old,
                    "session": history.SESSION_PAGI,
                    "saved_at": "c",
                    "signals": [_record("C", "c")],
                },
                {  # belum tuntas & segar → pending
                    "date": _days_ago_wib(1),
                    "session": history.SESSION_MALAM,
                    "saved_at": "d",
                    "signals": [_record("D", "d")],
                },
            ]
        )
        entries = history.load_entries()
        pending = history.pending_evaluation_entries(entries, session=history.SESSION_PAGI)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["saved_at"], "d")


class TestWinrate(SessionTestCase):
    def _seed(self):
        history._save_entries(
            [
                {
                    "date": "2026-08-20",
                    "session": history.SESSION_PAGI,
                    "saved_at": "x1",
                    "signals": [
                        _record("TP2", "tp2", result=history.RESULT_TP2),
                        _record("SL", "sl", result=history.RESULT_SL),
                        _record("FLOAT", "float"),
                    ],
                },
                {
                    "date": "2026-08-21",
                    "session": history.SESSION_MALAM,
                    "saved_at": "x2",
                    "signals": [
                        _record(
                            "SELLTP1",
                            "selltp1",
                            action=ACTION_SELL,
                            entry=100.0,
                            sl=110.0,
                            tp1=80.0,
                            tp2=70.0,
                            result=history.RESULT_TP1,
                        )
                    ],
                },
                {
                    "date": "2026-08-01",
                    "session": history.SESSION_PAGI,
                    "saved_at": "x3",
                    "signals": [_record("OLD", "old", result=history.RESULT_TP2)],  # di luar jendela 7 hari
                },
            ]
        )

    def test_winrate_stats_math_and_window(self):
        self._seed()
        stats = history.winrate_stats(now=_FIXED_NOW)
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["closed"], 3)
        self.assertEqual(stats["floating"], 1)
        self.assertEqual(stats["tp2"], 1)
        self.assertEqual(stats["tp1"], 1)
        self.assertEqual(stats["sl"], 1)
        self.assertAlmostEqual(stats["win_rate"], 2 / 3 * 100.0)
        # TP2 BUY: 0.5*(2R)+0.5*(3R) = 2.5 · SL: -1.0 · TP1 SELL: +2.0 → rata-rata 1.1667
        self.assertAlmostEqual(stats["expectancy"], (2.5 - 1.0 + 2.0) / 3.0)

    def test_format_winrate_summary_contains_numbers(self):
        self._seed()
        text = history.format_winrate_summary(now=_FIXED_NOW)
        self.assertIn("PERFORMA SINYAL 7 HARI TERAKHIR", text)
        self.assertIn("Win rate: 67%", text)
        self.assertIn("Ekspektasi: +1.17R/trade", text)
        self.assertIn("Mengambang: 1", text)

    def test_format_winrate_summary_empty(self):
        text = history.format_winrate_summary()
        self.assertIn("Belum ada sinyal", text)


if __name__ == "__main__":
    unittest.main()
