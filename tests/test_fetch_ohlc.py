import datetime
import csv
import os
import tempfile
import unittest
from unittest.mock import patch

import fetch_ohlc


class FetchCandlesTests(unittest.TestCase):
    @patch("fetch_ohlc.fyersModel.FyersModel")
    def test_requests_exchange_symbol_and_sorts_candles(self, model_class):
        fyers = model_class.return_value
        fyers.history.return_value = {
            "s": "ok",
            "candles": [
                [1700000060, 2, 3, 1, 2.5, 20],
                [1700000000, 1, 2, 0.5, 1.5, 10],
            ],
        }

        candles = fetch_ohlc.fetch_candles(
            "client",
            "token",
            "MCX:CRUDEOIL26DECFUT",
            "5",
            datetime.date(2026, 1, 1),
            datetime.date(2026, 1, 1),
        )

        self.assertEqual([candle[0] for candle in candles], [1700000000, 1700000060])
        fyers.history.assert_called_once_with(
            data={
                "symbol": "MCX:CRUDEOIL26DECFUT",
                "resolution": "5",
                "date_format": "1",
                "range_from": "2026-01-01",
                "range_to": "2026-01-01",
                "cont_flag": "0",
            }
        )

    @patch("fetch_ohlc.fyersModel.FyersModel")
    def test_splits_ranges_at_api_limit_without_duplicate_days(self, model_class):
        fyers = model_class.return_value
        fyers.history.return_value = {"s": "ok", "candles": []}

        fetch_ohlc.fetch_candles(
            "client",
            "token",
            "BSE:500325",
            "1",
            datetime.date(2026, 1, 1),
            datetime.date(2026, 4, 11),
        )

        requests = [call.kwargs["data"] for call in fyers.history.call_args_list]
        self.assertEqual(len(requests), 2)
        self.assertEqual(
            [(request["range_from"], request["range_to"]) for request in requests],
            [("2026-01-01", "2026-04-10"), ("2026-04-11", "2026-04-11")],
        )

    @patch("fetch_ohlc.fyersModel.FyersModel")
    def test_surfaces_fyers_api_errors(self, model_class):
        model_class.return_value.history.return_value = {
            "s": "error",
            "code": -99,
            "message": "Invalid symbol",
        }

        with self.assertRaisesRegex(RuntimeError, "Invalid symbol"):
            fetch_ohlc.fetch_candles(
                "client",
                "token",
                "NSE:UNKNOWN",
                "D",
                datetime.date(2026, 1, 1),
                datetime.date(2026, 1, 1),
            )


class WriteCsvTests(unittest.TestCase):
    def test_writes_ohlcv_columns_and_india_local_timestamp(self):
        candle = (0, 1, 2, 0.5, 1.5, 10)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "candles.csv")
            fetch_ohlc.write_csv(output_path, [candle])
            with open(output_path, newline="", encoding="utf-8") as output_file:
                rows = list(csv.reader(output_file))

        self.assertEqual(rows[0], list(fetch_ohlc.CSV_COLUMNS))
        self.assertEqual(
            rows[1],
            ["0", "1970-01-01T05:30:00+05:30", "1", "2", "0.5", "1.5", "10"],
        )


class ParseDateTests(unittest.TestCase):
    def test_rejects_noncanonical_iso_dates(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            fetch_ohlc.parse_date("20261101", "--from-date")


if __name__ == "__main__":
    unittest.main()
