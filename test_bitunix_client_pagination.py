import unittest
from bitunix_client import BitunixClient


class FakeBitunixClient(BitunixClient):
    def __init__(self, candles):
        super().__init__()
        self.candles = candles
        self.calls = []

    def get_kline(self, symbol, interval="1h", limit=100, start_time=None,
                  end_time=None, kline_type="LAST_PRICE"):
        self.calls.append({
            "limit": limit, "start_time": start_time, "end_time": end_time
        })
        rows = self.candles
        if start_time is not None:
            rows = [x for x in rows if x["time"] >= int(start_time)]
        if end_time is not None:
            rows = [x for x in rows if x["time"] <= int(end_time)]
        return rows[-limit:]


class KlineHistoryPaginationTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"time": i, "open": 1, "high": 2, "low": 0, "close": 1}
            for i in range(500)
        ]

    def test_date_range_with_both_bounds_pages_backward(self):
        client = FakeBitunixClient(self.rows)
        result = client.get_kline_history(
            "BTCUSDT", interval="1h", total=450, start_time=50, end_time=499
        )
        self.assertEqual([x["time"] for x in result], list(range(50, 500)))
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(client.calls[0]["end_time"], 499)
        self.assertEqual(client.calls[1]["end_time"], 299)
        self.assertEqual(client.calls[2]["end_time"], 99)
        self.assertTrue(all(x["start_time"] is None for x in client.calls))

    def test_start_only_keeps_forward_pagination_for_live(self):
        client = FakeBitunixClient(self.rows)
        result = client.get_kline_history(
            "BTCUSDT", interval="1h", total=100, start_time=400
        )
        self.assertEqual([x["time"] for x in result], list(range(400, 500)))
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.calls[0]["start_time"], 400)
        self.assertIsNone(client.calls[0]["end_time"])

    def test_range_stops_at_start_boundary_and_deduplicates(self):
        client = FakeBitunixClient(self.rows)
        result = client.get_kline_history(
            "BTCUSDT", interval="1h", total=1000, start_time=450, end_time=499
        )
        self.assertEqual([x["time"] for x in result], list(range(450, 500)))
        self.assertEqual(len(result), 50)


if __name__ == "__main__":
    unittest.main()
