#!/usr/bin/env python3
"""Fetch trades from Fyers API for a specific date.

Usage:
  python fetch_trades.py --date 2026-08-14

Requirements: set `FYERS_CLIENT_ID` and `FYERS_ACCESS_TOKEN` in `.env` or use the command-line options.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import datetime
import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv
from fyers_apiv3 import fyersModel

COLUMNS = (
    "option_contract",
    "side",
    "trade_price",
    "",
    "orderDateTime",
    "",
    "",
    "",
    "traded_qty",
    "symbol",
)
OPTION_SYMBOL_RE = re.compile(
    r"^(?P<underlying>[A-Z]+?)(?P<year>\d{2})"
    r"(?P<month>1[0-2]|0?[1-9]|[OND])"
    r"(?P<day>0[1-9]|[12]\d|3[01])"
    r"(?P<strike>\d{4,})(?P<right>CE|PE)$"
)
MONTH_PATTERN = r"(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
MONTHLY_OPTION_SYMBOL_RE = re.compile(
    rf"^(?P<underlying>[A-Z][A-Z0-9]*?)(?P<year>\d{{2}})"
    rf"(?P<month>{MONTH_PATTERN})(?P<strike>\d+)(?P<right>CE|PE)$"
)
FUTURE_SYMBOL_RE = re.compile(
    rf"^(?P<underlying>[A-Z][A-Z0-9]*?)(?P<year>\d{{2}})"
    rf"(?P<month>{MONTH_PATTERN})FUT$"
)
HISTORY_PAGE_SIZE = 100
DEBUG_LOG_FILE = "trade_fetch_debug.log"
MCX_SYMBOL_MASTER_URL = "https://public.fyers.in/sym_details/MCX_COM_sym_master.json"


def parse_args() -> argparse.Namespace:
    load_dotenv()
    p = argparse.ArgumentParser(description="Fetch trades from Fyers API for a given date")
    p.add_argument("--date", required=True, help="Date in YYYY-MM-DD format to fetch trades for")
    p.add_argument("--debug", action="store_true",
                   help=f"Write debug details to {DEBUG_LOG_FILE}")
    p.add_argument("--client-id", default=os.environ.get("FYERS_CLIENT_ID"),
                   help="Fyers client ID (env FYERS_CLIENT_ID)")
    p.add_argument("--token", default=os.environ.get("FYERS_ACCESS_TOKEN"),
                   help="Fyers access token (env FYERS_ACCESS_TOKEN)")
    return p.parse_args()


def debug_print(enabled: bool, message: str) -> None:
    if enabled:
        timestamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        with open(DEBUG_LOG_FILE, "a", encoding="utf-8") as log_file:
            log_file.write(f"{timestamp} DEBUG: {message}\n")


def iso_date_from_value(val: Any) -> Optional[datetime.date]:
    """Try to extract a date from common value types returned by APIs."""
    if val is None:
        return None
    # If it's an epoch timestamp (seconds or milliseconds)
    if isinstance(val, (int, float)):
        # Heuristic: if >1e12 treat as milliseconds
        ts = float(val) / 1000.0 if val > 1e12 else float(val)
        try:
            return datetime.datetime.fromtimestamp(ts).date()
        except Exception:
            return None
    # If it's a string, try common ISO formats
    if isinstance(val, str):
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%d-%m-%Y", "%d-%b-%Y %H:%M:%S"):
            try:
                return datetime.datetime.strptime(val.split("+")[0], fmt).date()
            except Exception:
                continue
        # Try to parse just the date substring
        try:
            return datetime.date.fromisoformat(val[:10])
        except Exception:
            return None
    return None


def extract_items(data: Any) -> List[Dict[str, Any]]:
    """Normalize response to a list of items to inspect for date fields."""
    def normalize(items: List[Any]) -> List[Dict[str, Any]]:
        normalized = []
        for item in items:
            if not isinstance(item, dict):
                continue
            item = dict(item)
            item.setdefault("trade_price", item.get("tradePrice", ""))
            item.setdefault("traded_qty", item.get("tradedQty", ""))
            normalized.append(item)
        return normalized

    if isinstance(data, list):
        return normalize(data)
    if isinstance(data, dict):
        # Common wrappers
        for key in ("data", "items", "orders", "trades", "tradeBook", "tradeHistory", "result"):
            if key in data and isinstance(data[key], list):
                return normalize(data[key])
        # If dict values are list-like, try to pick the first list
        for v in data.values():
            if isinstance(v, list):
                return normalize(v)
    return []


def format_option_contract(symbol: Any) -> str:
    """Convert a Fyers option or future symbol to a readable contract description."""
    if not isinstance(symbol, str):
        return ""
    symbol_name = symbol.rsplit(":", 1)[-1].upper()

    match = MONTHLY_OPTION_SYMBOL_RE.fullmatch(symbol_name)
    if match:
        option_type = "CALL" if match.group("right") == "CE" else "PUT"
        return (
            f"{match.group('underlying')} {match.group('year')} "
            f"{match.group('month')} {match.group('strike')} {option_type}"
        )

    match = FUTURE_SYMBOL_RE.fullmatch(symbol_name)
    if match:
        return (
            f"{match.group('underlying')} {match.group('year')} "
            f"{match.group('month')} FUT"
        )

    match = OPTION_SYMBOL_RE.fullmatch(symbol_name)
    if not match:
        return ""

    month_value = match.group("month")
    month = {"O": 10, "N": 11, "D": 12}.get(month_value)
    if month is None:
        month = int(month_value)
    day = int(match.group("day"))
    try:
        datetime.date(2000, month, day)
    except ValueError:
        return ""

    month_name = calendar.month_abbr[month].upper()
    option_type = "CALL" if match.group("right") == "CE" else "PUT"
    return (
        f"{match.group('underlying')} {day} {month_name} "
        f"{match.group('strike')} {option_type}"
    )


def format_trade_side(side: Any) -> str:
    """Convert Fyers' numeric trade side to a readable label."""
    if side is None:
        return ""
    if isinstance(side, bool):
        return str(side)
    if side == 1:
        return "BUY"
    if side == -1:
        return "SELL"
    if isinstance(side, str):
        normalized = side.strip().casefold()
        if normalized in ("buy", "b"):
            return "BUY"
        if normalized in ("sell", "s"):
            return "SELL"
        if normalized == "1":
            return "BUY"
        if normalized == "-1":
            return "SELL"
    return str(side)


def select_trade_columns(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        column: (
            format_option_contract(item.get("symbol", ""))
            if column == "option_contract"
            else format_trade_side(item.get("side"))
            if column == "side"
            else item.get(column, "")
        )
        for column in COLUMNS
    }


def get_trades(
    client_id: str, token: str, target_date: datetime.date, debug: bool = False
) -> Any:
    fyers = fyersModel.FyersModel(
        token=token,
        is_async=False,
        client_id=client_id,
        log_path="",
    )
    response = fyers.tradebook()
    pretty_response = json.dumps(response, indent=2, ensure_ascii=False, default=str)
    debug_print(debug, f"Fyers tradebook response:\n{pretty_response}")
    if isinstance(response, dict) and response.get("s") == "error":
        code = response.get("code", "unknown")
        message = response.get("message", "Fyers API request failed")
        raise RuntimeError(f"Fyers API error ({code}): {message}")
    return response


def get_mcx_symbol_master(debug: bool = False) -> Dict[str, Any]:
    try:
        response = requests.get(MCX_SYMBOL_MASTER_URL, timeout=30)
        response.raise_for_status()
        symbol_master = response.json()
    except requests.RequestException as error:
        raise RuntimeError(f"Unable to download MCX Symbol Master: {error}") from error
    except ValueError as error:
        raise RuntimeError("MCX Symbol Master response is not valid JSON") from error

    if not isinstance(symbol_master, dict):
        raise RuntimeError("Unexpected MCX Symbol Master format: expected an object")

    debug_print(
        debug,
        f"Loaded {len(symbol_master)} instrument(s) from the MCX Symbol Master",
    )
    return {str(symbol).upper(): item for symbol, item in symbol_master.items()}


def apply_mcx_qty_multipliers(
    trades: List[Dict[str, Any]], symbol_master: Dict[str, Any]
) -> List[Dict[str, Any]]:
    adjusted_trades: List[Dict[str, Any]] = []
    for trade in trades:
        symbol = trade.get("symbol")
        if not isinstance(symbol, str) or symbol.split(":", 1)[0].upper() != "MCX":
            adjusted_trades.append(dict(trade))
            continue

        instrument = symbol_master.get(symbol.upper())
        if not isinstance(instrument, dict):
            raise RuntimeError(f"MCX Symbol Master has no entry for {symbol}")

        quantity = trade.get("traded_qty")
        multiplier = instrument.get("qtyMultiplier")
        try:
            quantity_value = Decimal(str(quantity))
            multiplier_value = Decimal(str(multiplier))
        except (InvalidOperation, ValueError):
            raise RuntimeError(
                f"Invalid traded quantity or qtyMultiplier for {symbol}"
            ) from None
        if (
            not quantity_value.is_finite()
            or not multiplier_value.is_finite()
            or multiplier_value <= 0
        ):
            raise RuntimeError(f"Invalid traded quantity or qtyMultiplier for {symbol}")

        corrected_trade = dict(trade)
        corrected_quantity = quantity_value * multiplier_value
        corrected_trade["traded_qty"] = (
            int(corrected_quantity)
            if corrected_quantity == corrected_quantity.to_integral_value()
            else float(corrected_quantity)
        )
        adjusted_trades.append(corrected_trade)

    return adjusted_trades


def get_history_trades(
    client_id: str, token: str, target_date: datetime.date, debug: bool = False
) -> List[Dict[str, Any]]:
    fyers = fyersModel.FyersModel(
        token=token,
        is_async=False,
        client_id=client_id,
        log_path="",
    )
    trades: List[Dict[str, Any]] = []
    page_no = 1

    while True:
        request = {
            "from_date": target_date.isoformat(),
            "to_date": target_date.isoformat(),
            "page_no": page_no,
            "page_size": HISTORY_PAGE_SIZE,
        }
        pretty_request = json.dumps(request, indent=2, ensure_ascii=False)
        debug_print(
            debug,
            f"Requesting trade history page {page_no}:\n{pretty_request}",
        )
        response = fyers.tradehistory(data=request)
        if not isinstance(response, dict):
            raise RuntimeError("Unexpected response from Fyers Trade History API")

        debug_print(
            debug,
            "Trade History response: "
            f"status={response.get('s')!r}, code={response.get('code')!r}, "
            f"message={response.get('message')!r}",
        )
        if response.get("s") == "error":
            code = response.get("code", "unknown")
            message = response.get("message", "Fyers API request failed")
            raise RuntimeError(f"Fyers API error ({code}): {message}")

        page_data = response.get("data")
        if not isinstance(page_data, list):
            raise RuntimeError(
                "Unexpected Fyers Trade History response: expected a 'data' list"
            )

        page_trades = extract_items(response)
        trades.extend(page_trades)
        debug_print(debug, f"Page {page_no} returned {len(page_trades)} trade(s)")

        if len(page_data) < HISTORY_PAGE_SIZE:
            break
        page_no += 1

    debug_print(debug, f"Fetched {len(trades)} trade history record(s)")
    return trades


def filter_by_date(items: List[Dict[str, Any]], target: datetime.date) -> List[Dict[str, Any]]:
    keys_to_check = ("trade_date", "date", "created_at", "timestamp", "time", "orderDateTime")
    out = []
    for it in items:
        found = None
        if not isinstance(it, dict):
            continue
        for k in keys_to_check:
            if k in it:
                d = iso_date_from_value(it[k])
                if d:
                    found = d
                    break
        # fallback: search all string/int fields
        if found is None:
            for v in it.values():
                d = iso_date_from_value(v)
                if d:
                    found = d
                    break
        if found == target:
            out.append(it)
    return out


def order_time(item: Dict[str, Any]) -> datetime.datetime:
    value = item.get("orderDateTime")
    if isinstance(value, (int, float)):
        timestamp = value / 1000 if value > 1e12 else value
        try:
            return datetime.datetime.fromtimestamp(timestamp)
        except (OverflowError, OSError, ValueError):
            return datetime.datetime.max
    if isinstance(value, str):
        for date_format in (
            "%d-%b-%Y %H:%M:%S",
            "%d-%m-%Y %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
        ):
            try:
                return datetime.datetime.strptime(value, date_format)
            except ValueError:
                continue
    return datetime.datetime.max


def sort_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sort trades chronologically by order time."""
    return sorted(items, key=order_time)


def write_csv(items: List[Dict[str, Any]]) -> None:
    writer = csv.DictWriter(sys.stdout, fieldnames=COLUMNS, extrasaction="ignore",
                            lineterminator="\n")
    writer.writeheader()
    writer.writerows(select_trade_columns(item) for item in sort_items(items))


def main() -> int:
    args = parse_args()
    if args.debug:
        print(f"Debug log file: {DEBUG_LOG_FILE}")
    if not args.client_id:
        print("Missing Fyers client ID. Set FYERS_CLIENT_ID or pass --client-id", file=sys.stderr)
        return 2
    if not args.token:
        print("Missing Fyers access token. Set FYERS_ACCESS_TOKEN or pass --token", file=sys.stderr)
        return 2
    try:
        target_date = datetime.datetime.strptime(args.date, "%Y-%m-%d").date()
    except Exception:
        print("Date must be in YYYY-MM-DD format", file=sys.stderr)
        return 2

    try:
        debug_print(args.debug, f"Fetching trades for {target_date.isoformat()}")
        resp = get_trades(args.client_id, args.token, target_date, debug=args.debug)
        tradebook_items = extract_items(resp)
        filtered = filter_by_date(tradebook_items, target_date)
        debug_print(args.debug, f"{len(filtered)} trade(s) matched {target_date.isoformat()}")
        if filtered:
            if any(
                isinstance(trade.get("symbol"), str)
                and trade["symbol"].split(":", 1)[0].upper() == "MCX"
                for trade in filtered
            ):
                symbol_master = get_mcx_symbol_master(debug=args.debug)
                filtered = apply_mcx_qty_multipliers(filtered, symbol_master)
    except Exception as e:
        print(f"Error fetching trades: {e}", file=sys.stderr)
        return 3

    write_csv(filtered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
