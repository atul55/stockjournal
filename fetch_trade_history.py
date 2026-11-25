#!/usr/bin/env python3
"""Fetch historical Fyers trades for a specific date."""
from __future__ import annotations

import argparse
import csv
import datetime
import os
import sys
from typing import Any, Dict, List

from dotenv import load_dotenv

from fetch_trades import (
    COLUMNS,
    DEBUG_LOG_FILE,
    get_history_trades,
    select_trade_columns,
    sort_items,
)


def parse_args() -> argparse.Namespace:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Fetch historical Fyers trades for a given date"
    )
    parser.add_argument("--date", required=True, help="Date in YYYY-MM-DD format")
    parser.add_argument("--debug", action="store_true",
                        help="Write request and response details to trade_fetch_debug.log")
    parser.add_argument("--client-id", default=os.environ.get("FYERS_CLIENT_ID"),
                        help="Fyers client ID (env FYERS_CLIENT_ID)")
    parser.add_argument("--token", default=os.environ.get("FYERS_ACCESS_TOKEN"),
                        help="Fyers access token (env FYERS_ACCESS_TOKEN)")
    return parser.parse_args()


def get_history(
    client_id: str, token: str, target_date: datetime.date, debug: bool = False
) -> List[Dict[str, Any]]:
    return get_history_trades(client_id, token, target_date, debug=debug)


def write_csv(items: List[Dict[str, Any]]) -> None:
    writer = csv.DictWriter(
        sys.stdout, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(select_trade_columns(item) for item in sort_items(items))


def main() -> int:
    args = parse_args()
    if args.debug:
        print(f"Debug log file: {DEBUG_LOG_FILE}")
    if not args.client_id:
        print("Missing Fyers client ID. Set FYERS_CLIENT_ID or pass --client-id",
              file=sys.stderr)
        return 2
    if not args.token:
        print("Missing Fyers access token. Set FYERS_ACCESS_TOKEN or pass --token",
              file=sys.stderr)
        return 2
    try:
        target_date = datetime.datetime.strptime(args.date, "%Y-%m-%d").date()
    except ValueError:
        print("Date must be in YYYY-MM-DD format", file=sys.stderr)
        return 2

    try:
        trades = get_history(
            args.client_id, args.token, target_date, debug=args.debug
        )
    except Exception as error:
        print(f"Error fetching trade history: {error}", file=sys.stderr)
        return 3

    write_csv(trades)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
