from argparse import Namespace
import contextlib
import datetime
import io
import os
import tempfile
import unittest
from unittest.mock import patch

import fetch_trades


class QtyMultiplierTests(unittest.TestCase):
    def test_applies_qty_multiplier_without_changing_transaction_count(self):
        tradebook_trades = fetch_trades.extract_items(
            {
                "tradeBook": [
                    {
                        "tradeNumber": "123",
                        "symbol": "MCX:NATURALGAS26DECFUT",
                        "tradedQty": 1,
                    },
                    {
                        "tradeNumber": "456",
                        "symbol": "NSE:SBIN-EQ",
                        "tradedQty": 10,
                    },
                ]
            }
        )
        symbol_master = {
            "MCX:NATURALGAS26DECFUT": {"qtyMultiplier": 1250.0},
        }

        adjusted = fetch_trades.apply_mcx_qty_multipliers(
            tradebook_trades, symbol_master
        )

        self.assertEqual(len(adjusted), len(tradebook_trades))
        self.assertEqual([trade["tradeNumber"] for trade in adjusted], ["123", "456"])
        self.assertEqual(adjusted[0]["traded_qty"], 1250)
        self.assertEqual(adjusted[1]["traded_qty"], 10)

    def test_errors_when_mcx_multiplier_is_missing(self):
        tradebook_trades = [
            {"symbol": "MCX:NATURALGAS26DECFUT", "traded_qty": 1}
        ]

        with self.assertRaisesRegex(RuntimeError, "no entry"):
            fetch_trades.apply_mcx_qty_multipliers(tradebook_trades, {})

    @patch("fetch_trades.requests.get")
    def test_downloads_mcx_symbol_master(self, get):
        get.return_value.json.return_value = {
            "MCX:NATURALGAS26DECFUT": {"qtyMultiplier": 1250.0}
        }

        symbol_master = fetch_trades.get_mcx_symbol_master()

        self.assertEqual(
            symbol_master["MCX:NATURALGAS26DECFUT"]["qtyMultiplier"], 1250.0
        )
        get.assert_called_once_with(
            fetch_trades.MCX_SYMBOL_MASTER_URL, timeout=30
        )
        get.return_value.raise_for_status.assert_called_once_with()


class DebugLoggingTests(unittest.TestCase):
    @patch("fetch_trades.fyersModel.FyersModel")
    def test_pretty_prints_tradebook_response_to_log_not_console(self, model_class):
        response = {"s": "ok", "tradeBook": [{"symbol": "MCX:NATURALGAS26DECFUT"}]}
        model_class.return_value.tradebook.return_value = response
        stdout = io.StringIO()
        stderr = io.StringIO()

        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = os.path.join(temp_dir, "trade_fetch_debug.log")
            with patch.object(fetch_trades, "DEBUG_LOG_FILE", log_path):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    fetch_trades.get_trades(
                        "client", "token", datetime.date(2026, 11, 25), debug=True
                    )

            with open(log_path, encoding="utf-8") as log_file:
                log_contents = log_file.read()

        self.assertIn(
            'DEBUG: Fyers tradebook response:\n{\n  "s": "ok",',
            log_contents,
        )
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")

    @patch("fetch_trades.fyersModel.FyersModel")
    def test_pretty_prints_trade_history_request(self, model_class):
        model_class.return_value.tradehistory.return_value = {"s": "ok", "data": []}

        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = os.path.join(temp_dir, "trade_fetch_debug.log")
            with patch.object(fetch_trades, "DEBUG_LOG_FILE", log_path):
                fetch_trades.get_history_trades(
                    "client", "token", datetime.date(2026, 11, 25), debug=True
                )

            with open(log_path, encoding="utf-8") as log_file:
                log_contents = log_file.read()

        self.assertIn(
            'Requesting trade history page 1:\n{\n  "from_date": "2026-11-25",',
            log_contents,
        )

    def test_prints_log_filename_to_stdout_in_debug_mode(self):
        args = Namespace(
            date="2026-11-25",
            debug=True,
            client_id="client",
            token="token",
        )
        stdout = io.StringIO()

        with patch.object(fetch_trades, "parse_args", return_value=args):
            with patch.object(fetch_trades, "debug_print"):
                with patch.object(
                    fetch_trades, "get_trades", return_value={"tradeBook": []}
                ):
                    with patch.object(fetch_trades, "write_csv"):
                        with contextlib.redirect_stdout(stdout):
                            result = fetch_trades.main()

        self.assertEqual(result, 0)
        self.assertEqual(
            stdout.getvalue(),
            f"Debug log file: {fetch_trades.DEBUG_LOG_FILE}\n",
        )


if __name__ == "__main__":
    unittest.main()
