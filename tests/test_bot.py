"""Tes unit untuk bot.py: pemilihan entri evaluasi & chart per sinyal (mock, tanpa network)."""

import unittest
from datetime import datetime
from unittest import mock

import bot
from signals.engine import ACTION_BUY, ACTION_NEUTRAL, ACTION_SELL, Signal


def _signal(symbol="BTC", coin_id="bitcoin", action=ACTION_BUY, price=100.0):
    return Signal(
        coin_id=coin_id,
        symbol=symbol,
        name=symbol,
        price=price,
        price_change_24h=0.0,
        score=4.0,
        action=action,
        confidence=80,
        sl=price * 0.95,
        tp1=price * 1.05,
        tp2=price * 1.10,
    )


class TestBuildSignalCharts(unittest.TestCase):
    def test_chart_for_every_buy_sell_signal(self):
        signals = [
            _signal("BTC", "bitcoin", action=ACTION_BUY),
            _signal("ETH", "ethereum", action=ACTION_NEUTRAL),  # NEUTRAL dilewati
            _signal("SOL", "solana", action=ACTION_SELL),
        ]
        with mock.patch.object(
            bot, "generate_chart_url", side_effect=["u1", "u3"]
        ) as gen:
            charts = bot.build_signal_charts(signals)

        self.assertEqual(gen.call_count, 2)
        self.assertEqual([c["image_url"] for c in charts], ["u1", "u3"])
        self.assertIn("#BTC BUY", charts[0]["caption"])
        self.assertIn("#SOL SELL", charts[1]["caption"])

    def test_mtf_timeframe_uses_first_part(self):
        sig = _signal()
        sig.ltf = "1H/15M"
        with mock.patch.object(bot, "generate_chart_url", return_value="u") as gen:
            bot.build_signal_charts([sig])
        self.assertEqual(gen.call_args.kwargs["timeframe"], "1H")

    def test_generator_exception_is_swallowed(self):
        sig = _signal()
        with mock.patch.object(
            bot, "generate_chart_url", side_effect=RuntimeError("boom")
        ):
            charts = bot.build_signal_charts([sig])
        self.assertEqual(charts, [])


class TestEvaluatePreviousSession(unittest.TestCase):
    """Evaluasi selalu menampilkan entri sesi terakhir (dalam jendela umur)."""

    def _run(self, entries, pending, last_entry="SENTINEL", **overrides):
        # Referensi disimpan sendiri — mock.patch.multiple tidak mengembalikan
        # mock yang dilewatkan eksplisit dalam dict hasilnya.
        if last_entry == "SENTINEL":
            last_entry = mock.Mock()
        mocks = {
            "coin_price_map": mock.Mock(return_value={}),
            "get_prices_for_ids": mock.Mock(return_value={}),
            "load_entries": mock.Mock(return_value=entries),
            "pending_evaluation_entries": mock.Mock(return_value=pending),
            "update_results": mock.Mock(return_value=False),
            "save_entries": mock.Mock(),
            "load_last_entry": mock.Mock(return_value=last_entry),
            "format_evaluation": mock.Mock(return_value="EVAL"),
            "format_winrate_summary": mock.Mock(return_value=""),
        }
        mocks.update(overrides)
        with mock.patch.multiple(bot, **mocks):
            message = bot.evaluate_previous_session([])
        return message, mocks

    def test_shows_last_session_entry_with_final_results(self):
        newest = {
            "date": "2026-08-24",
            "session": "PAGI",
            "signals": [{"symbol": "UNI"}],
        }
        message, mocks = self._run(
            entries=[{"date": "old"}], pending=[], last_entry=newest
        )
        self.assertEqual(message, "EVAL")
        # Entri terakhir ditampilkan apa pun hasilnya (final pun tetap tampil).
        mocks["format_evaluation"].assert_called_once_with(newest, {})
        args, kwargs = mocks["load_last_entry"].call_args
        self.assertEqual(kwargs.get("max_age_days"), 3)

    def test_fallback_when_last_entry_too_old(self):
        message, mocks = self._run(
            entries=[{"date": "x"}], pending=[], last_entry=None
        )
        self.assertIn("Belum ada sesi baru", message)
        mocks["format_evaluation"].assert_not_called()

    def test_message_when_history_empty(self):
        message, _ = self._run(entries=[], pending=[], last_entry=None)
        self.assertIn("Belum ada data", message)

    def test_backfills_missing_coin_prices(self):
        pending = [
            {
                "date": "2026-08-23",
                "session": "MALAM",
                "signals": [{"coin_id": "rare-coin", "symbol": "RARE"}],
            }
        ]
        backfill = mock.Mock(return_value={"rare-coin": {"current_price": 1.0}})
        _, mocks = self._run(
            entries=[{"date": "old"}],
            pending=pending,
            get_prices_for_ids=backfill,
        )
        backfill.assert_called_once_with(["rare-coin"])


class TestM15Schedule(unittest.TestCase):
    def test_delay_to_next_boundary_plus_fifteen_seconds(self):
        wib = bot.WIB
        now = datetime(2026, 12, 7, 12, 14, 59, tzinfo=wib)
        self.assertEqual(bot.seconds_until_next_m15(now), 16)

    def test_exact_run_instant_advances_to_next_quarter(self):
        wib = bot.WIB
        now = datetime(2026, 12, 7, 12, 0, 15, tzinfo=wib)
        self.assertEqual(bot.seconds_until_next_m15(now), 900)

    def test_evaluation_state_is_once_per_local_date(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(bot, "EVALUATION_STATE_FILE", Path(tmp) / "state.json"):
                self.assertFalse(bot._evaluation_already_sent("2026-12-07"))
                bot._mark_evaluation_sent("2026-12-07")
                self.assertTrue(bot._evaluation_already_sent("2026-12-07"))
                self.assertFalse(bot._evaluation_already_sent("2026-12-08"))


if __name__ == "__main__":
    unittest.main()
