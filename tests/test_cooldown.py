"""Persistent cooldown tests use a temporary JSON file."""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from data import cooldown


class TestCooldown(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path_patch = mock.patch.object(cooldown, "COOLDOWN_FILE", Path(self.temp.name) / "cooldown.json")
        self.path_patch.start()
        self.now = datetime(2026, 12, 7, 4, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.path_patch.stop()
        self.temp.cleanup()

    def test_record_persists_absolute_utc_timestamp_and_pair(self):
        cooldown.record_sent_signals([SimpleNamespace(symbol="btc", action="BUY")], self.now)
        raw = json.loads(cooldown.COOLDOWN_FILE.read_text(encoding="utf-8"))
        self.assertEqual(raw["BTC|BUY"], self.now.isoformat(timespec="seconds"))
        self.assertTrue(cooldown.is_on_cooldown("BTC", "BUY", self.now + timedelta(hours=3)))
        self.assertFalse(cooldown.is_on_cooldown("BTC", "SELL", self.now + timedelta(hours=3)))

    def test_cooldown_expires_at_four_hours(self):
        cooldown.record_sent_signals([SimpleNamespace(symbol="ETH", action="SELL")], self.now)
        self.assertFalse(cooldown.is_on_cooldown("ETH", "SELL", self.now + timedelta(hours=4)))

    def test_wib_aware_timestamp_is_normalized_to_utc(self):
        wib = timezone(timedelta(hours=7))
        local_now = self.now.astimezone(wib)
        cooldown.record_sent_signals([SimpleNamespace(symbol="SOL", action="BUY")], local_now)
        self.assertTrue(cooldown.is_on_cooldown("SOL", "BUY", self.now + timedelta(minutes=5)))

    def test_filter_removes_only_duplicate_direction(self):
        cooldown.record_sent_signals([SimpleNamespace(symbol="BTC", action="BUY")], self.now)
        signals = [
            SimpleNamespace(symbol="BTC", action="BUY"),
            SimpleNamespace(symbol="BTC", action="SELL"),
            SimpleNamespace(symbol="ETH", action="NEUTRAL"),
        ]
        result = cooldown.filter_signals(signals, self.now + timedelta(minutes=15))
        self.assertEqual(result, signals[1:])


if __name__ == "__main__":
    unittest.main()
