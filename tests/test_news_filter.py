"""Tes kalender blackout tanpa akses jaringan."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from data import news_filter


class TestNewsFilter(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.cache = mock.patch.object(news_filter, "CACHE_PATH", root / "cache.json")
        self.state = mock.patch.object(news_filter, "STATE_PATH", root / "state.json")
        self.cache.start()
        self.state.start()

    def tearDown(self):
        self.state.stop()
        self.cache.stop()
        self.temp.cleanup()

    def test_filters_usd_high_impact_and_detects_45_minute_window(self):
        events = [
            {"country": "USD", "impact": "High", "title": "CPI", "date": "2026-12-07T10:00:00Z"},
            {"country": "EUR", "impact": "High", "title": "ECB", "date": "2026-12-07T10:00:00Z"},
            {"country": "USD", "impact": "Low", "title": "Other", "date": "2026-12-07T10:00:00Z"},
        ]
        response = mock.Mock()
        response.json.return_value = events
        response.raise_for_status.return_value = None
        with mock.patch.object(news_filter.requests, "get", return_value=response):
            now = datetime(2026, 12, 7, 10, 45, tzinfo=timezone.utc)
            self.assertEqual(news_filter.active_blackout(now)["title"], "CPI")
            self.assertIsNone(news_filter.active_blackout(datetime(2026, 12, 7, 10, 46, tzinfo=timezone.utc)))

    def test_warning_claim_is_once_per_event_and_persistent(self):
        event = {"title": "FOMC", "date": "2026-12-07T10:00:00Z"}
        now = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
        self.assertTrue(news_filter.claim_blackout_warning(event, now))
        self.assertFalse(news_filter.claim_blackout_warning(event, now))

    def test_feed_failure_fails_open(self):
        with mock.patch.object(news_filter.requests, "get", side_effect=news_filter.requests.ConnectionError("offline")):
            self.assertIsNone(news_filter.active_blackout(datetime.now(timezone.utc)))


if __name__ == "__main__":
    unittest.main()
