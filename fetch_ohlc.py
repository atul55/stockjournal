#!/usr/bin/env python3
"""Download historical Fyers candles for one symbol to a CSV file."""
from __future__ import annotations

import argparse
import csv
import datetime
import os
import re
import sys
from typing import Any, Dict, List, Tuple

from dotenv import load_dotenv
from fyers_apiv3 import fyersModel

CSV_COLUMNS = ("timestamp", "datetime_ist", "open", "high", "low", "close", "volume")
RESOLUTIONS = (
    "5S", "10S", "15S", "30S", "45S",
    "1", "2", "3", "5", "10", "15", "20", "30", "60", "120", "240",
    "D", "1D", "1W", "1M",
)
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def parse_args() -> argparse.Namespace:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Download historical Fyers OHLC candles to CSV"
    )
    parser.add_argument(
        "--symbol", required=True,
        help="Fyers symbol, including exchange prefix (e.g. NSE:SBIN-EQ)",
    )
    parser.add_argument(
        "--resolution", required=True, choices=RESOLUTIONS,
        help="Candle timeframe: seconds, minutes, D/1D, 1W, or 1M",
    )
    parser.add_argument("--from-date", required=True, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--to-date", required=True, help="End date (YYYY-MM-DD)")
    parser.add_argument(
        "--output",
        help="Output CSV path (default: symbol_resolution_from_to.csv)",
    )
    parser.add_argument(
        "--client-id", default=os.environ.get("FYERS_CLIENT_ID"),
        help="Fyers client ID (env FYERS_CLIENT_ID)",
    )
    parser.add_argument(
        "--token", default=os.environ.get("FYERS_ACCESS_TOKEN"),
        help="Fyers access token (env FYERS_ACCESS_TOKEN)",
    )
    return parser.parse_args()


def maximum_request_days(resolution: str) -> int:
    if resolution in ("5S", "10S", "15S", "30S", "45S"):
        return 30
    if resolution in ("D", "1D", "1W", "1M"):
        return 366
    return 100


def fetch_candles(
    client_id: str,
    token: str,
    symbol: str,
    resolution: str,
    start_date: datetime.date,
    end_date: datetime.date,
) -> List[Tuple[int, Any, Any, Any, Any, Any]]:
    """Fetch the requested range in chunks within Fyers' per-request limits."""
    fyers = fyersModel.FyersModel(
        token=token,
        is_async=False,
        client_id=client_id,
        log_path="",
    )
    max_days = maximum_request_days(resolution)
    candles_by_timestamp: Dict[int, Tuple[int, Any, Any, Any, Any, Any]] = {}
    chunk_start = start_date

    while chunk_start <= end_date:
        chunk_end = min(
            chunk_start + datetime.timedelta(days=max_days - 1),
            end_date,
        )
        request = {
            "symbol": symbol,
            "resolution": resolution,
            "date_format": "1",
            "range_from": chunk_start.isoformat(),
            "range_to": chunk_end.isoformat(),
            "cont_flag": "0",
        }
        response = fyers.history(data=request)
        if not isinstance(response, dict):
            raise RuntimeError("Unexpected response from Fyers Historical Data API")
        if response.get("s") == "error":
            code = response.get("code", "unknown")
            message = response.get("message", "Fyers API request failed")
            raise RuntimeError(f"Fyers API error ({code}): {message}")

        candles = response.get("candles")
        if not isinstance(candles, list):
            raise RuntimeError(
                "Unexpected Fyers Historical Data response: expected a 'candles' list"
            )
        for candle in candles:
            if not isinstance(candle, (list, tuple)) or len(candle) < 6:
                raise RuntimeError("Unexpected candle format in Fyers response")
            try:
                timestamp = int(candle[0])
            except (TypeError, ValueError, OverflowError) as error:
                raise RuntimeError("Invalid candle timestamp in Fyers response") from error
            candles_by_timestamp[timestamp] = (
                timestamp, candle[1], candle[2], candle[3], candle[4], candle[5]
            )

        chunk_start = chunk_end + datetime.timedelta(days=1)

    return [candles_by_timestamp[key] for key in sorted(candles_by_timestamp)]


def default_output_path(
    symbol: str, resolution: str, start_date: str, end_date: str
) -> str:
    safe_symbol = re.sub(r"[^A-Za-z0-9._-]+", "_", symbol)
    return f"{safe_symbol}_{resolution}_{start_date}_{end_date}.csv"


def write_csv(
    output_path: str,
    candles: List[Tuple[int, Any, Any, Any, Any, Any]],
) -> None:
    with open(output_path, "w", newline="", encoding="utf-8") as output_file:
        writer = csv.writer(output_file, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for timestamp, open_price, high, low, close, volume in candles:
            timestamp_datetime = datetime.datetime.fromtimestamp(timestamp, IST)
            writer.writerow(
                (
                    timestamp,
                    timestamp_datetime.isoformat(timespec="seconds"),
                    open_price,
                    high,
                    low,
                    close,
                    volume,
                )
            )


def parse_date(value: str, option: str) -> datetime.date:
    try:
        parsed_date = datetime.date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{option} must be in YYYY-MM-DD format") from error
    if parsed_date.isoformat() != value:
        raise ValueError(f"{option} must be in YYYY-MM-DD format")
    return parsed_date


def main() -> int:
    args = parse_args()
    if not args.client_id:
        print("Missing Fyers client ID. Set FYERS_CLIENT_ID or pass --client-id",
              file=sys.stderr)
        return 2
    if not args.token:
        print("Missing Fyers access token. Set FYERS_ACCESS_TOKEN or pass --token",
              file=sys.stderr)
        return 2
    try:
        start_date = parse_date(args.from_date, "--from-date")
        end_date = parse_date(args.to_date, "--to-date")
        if start_date > end_date:
            raise ValueError("--from-date must be on or before --to-date")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    output_path = args.output or default_output_path(
        args.symbol, args.resolution, args.from_date, args.to_date
    )
    try:
        candles = fetch_candles(
            args.client_id,
            args.token,
            args.symbol,
            args.resolution,
            start_date,
            end_date,
        )
        write_csv(output_path, candles)
    except Exception as error:
        print(f"Error downloading or writing OHLC data: {error}", file=sys.stderr)
        return 3

    print(f"Wrote {len(candles)} candle(s) to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
