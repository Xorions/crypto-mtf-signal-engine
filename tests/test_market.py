"""Market API request pacing tests."""

import unittest
from unittest import mock

from data import market


class TestMarketRequestPacing(unittest.TestCase):
    def test_minimum_delay_is_applied_between_requests(self):
        response = mock.Mock()
        response.status_code = 200
        response.raise_for_status.return_value = None
        response.json.return_value = {"prices": []}
        with mock.patch.object(market, "_last_request_at", 10.0), mock.patch.object(
            market.time, "monotonic", side_effect=[10.1, 10.2]
        ), mock.patch.object(market.time, "sleep") as sleep, mock.patch.object(
            market.requests, "get", return_value=response
        ):
            market._get("https://example.test")
        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.1, places=8)


if __name__ == "__main__":
    unittest.main()
