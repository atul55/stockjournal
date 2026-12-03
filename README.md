# stockjournal

Journaling of Stock Trades

## Project overview

This repository contains helpers for authenticating with the Fyers API, calling Fyers APIs, and fetching trades for a given date.

Key files

- [fyers_auth.py](fyers_auth.py): generate the Fyers access and refresh tokens through the OAuth flow and update `.env`.
- [fyers_apis.py](fyers_apis.py): examples of Fyers user, transaction, order, position, and data API calls.
- [fyers_refresh.py](fyers_refresh.py): request a new access token with an existing refresh token.
- [fetch_trades.py](fetch_trades.py): fetch current-day trades and filter them by date.
- [fetch_trade_history.py](fetch_trade_history.py): fetch historical trades for a date using the Trade History API.
- [fetch_ohlc.py](fetch_ohlc.py): download historical OHLC candles for one Fyers symbol to CSV.
- [requirements.txt](requirements.txt): Python dependencies.

## Setup

Install the dependencies:

```bash
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create a `.env` file in the project directory with the values registered in the Fyers Developer Console:

```dotenv
FYERS_CLIENT_ID=your_client_id
FYERS_CLIENT_SECRET=your_client_secret
FYERS_REDIRECT_URI=http://localhost/callback
FYERS_ACCESS_TOKEN=
FYERS_REFRESH_TOKEN=
```

`FYERS_REDIRECT_URI` must exactly match the registered redirect URI, including the scheme, host, port, and path. The token entries should be present because `fyers_auth.py` updates their existing lines.

## Generate tokens

Use `fyers_auth.py` whenever a new authorization code and token pair is required:

```bash
python fyers_auth.py
```

The script opens the Fyers authorization page, listens for the `/callback` request, exchanges the authorization code, and writes `FYERS_ACCESS_TOKEN` and `FYERS_REFRESH_TOKEN` to `.env`. Use `--debug` for verbose token-exchange diagnostics.

## Fetch current-day trades

Fetch trades using the current-day Tradebook API and filter the response locally:

```bash
python fetch_trades.py --date 2026-08-14
```

Add `--debug` to append the pretty-printed Fyers tradebook response and date-filter details to `trade_fetch_debug.log`. The script prints the log filename to stdout as well as the CSV output:

```bash
python fetch_trades.py --date 2026-11-17 --debug
```

The debug log may contain personal trade details.

The script reads `FYERS_ACCESS_TOKEN` from `.env` or the environment. You can also provide a token explicitly:

```bash
python fetch_trades.py --date 2026-08-14 --token your_access_token
```

The script uses the Fyers SDK `tradebook` API for its current-day trade rows and applies the MCX Symbol Master's `qtyMultiplier` to commodity quantities. Tradebook returns current-day trades only; it cannot retrieve a prior date. Override the client ID with `--client-id` when needed.

## Download historical OHLC candles

FYERS provides a Historical Data API through `FyersModel.history()`. It accepts a Fyers symbol (including its exchange prefix), date range, and candle resolution. Use the symbol format shown in the FYERS symbol master, for example:

```powershell
python fetch_ohlc.py --symbol NSE:SBIN-EQ --resolution 5 --from-date 2026-11-01 --to-date 2026-11-07
python fetch_ohlc.py --symbol BSE:500325 --resolution D --from-date 2026-11-01 --to-date 2026-11-07 --output bse_daily.csv
python fetch_ohlc.py --symbol MCX:CRUDEOIL26DECFUT --resolution 15 --from-date 2026-11-01 --to-date 2026-11-07
```

The script reads `FYERS_CLIENT_ID` and `FYERS_ACCESS_TOKEN` from `.env` or the environment. It writes `timestamp`, `datetime_ist`, `open`, `high`, `low`, `close`, and `volume` to the chosen CSV file. When `--output` is omitted, the filename is generated from the symbol, resolution, and date range. Supported resolutions are 5/10/15/30/45 seconds, 1/2/3/5/10/15/20/30/60/120/240 minutes, daily (`D` or `1D`), weekly (`1W`), and monthly (`1M`).

The app must have FYERS Market Data permission. FYERS limits each request to 100 days for minute resolutions, 366 days for daily/weekly/monthly resolutions, and exposes seconds data for 30 trading days. The script splits larger requested ranges into separate API requests. Actual history depth depends on the FYERS plan and instrument; the current documentation lists a shorter history window for Standard than Prime plans. See the [FYERS Historical Data API docs](https://fyers.in/api-docs/v3/api/market-data/historical-data/) for current limits and availability.

## Fetch historical trades

Use the Trade History API to fetch trades for a past date:

```bash
python fetch_trade_history.py --date 2026-11-13
```

The script requests the selected date as both `from_date` and `to_date`, and retrieves all result pages. Add `--debug` to append request and response metadata to `trade_fetch_debug.log`; the log filename is printed to stdout along with the CSV output:

```bash
python fetch_trade_history.py --date 2026-11-13 --debug
```

Like `fetch_trades.py`, it reads `FYERS_CLIENT_ID` and `FYERS_ACCESS_TOKEN` from `.env` or the environment. These can also be provided with `--client-id` and `--token`.

The output is CSV text with these columns:

```text
option_contract,side,trade_price,,orderDateTime,,,,traded_qty,symbol
```

The four blank header positions are intentionally empty CSV columns. `option_contract` contains a readable description for recognized option and futures symbols (for example, `NIFTY 26 NOV 25450 CALL` or `CRUDEOILM 26 DEC FUT`) and is blank for symbols that are not recognized. Rows are sorted chronologically by `orderDateTime`.
`side` identifies each trade as `BUY` or `SELL`.

CSV output is written directly to the screen. The script does not create an output file.

## Use from Excel

Run the local API from the project directory:

```powershell
pip install -r requirements.txt
python api.py
```

The API endpoint is:

```text
http://127.0.0.1:8000/trades?date=2026-08-20
```

In Excel, select **Data > Get Data > From Other Sources > From Web**, enter the endpoint URL, and load the returned table. The API returns `symbol`, `option_contract`, `orderDateTime`, `trade_price`, and `traded_qty`, sorted by `traded_qty`, `symbol`, and `orderDateTime`.

You can also use this Power Query expression, replacing the date as needed:

```powerquery
let
    Source = Json.Document(Web.Contents("http://127.0.0.1:8000/trades?date=2026-08-20")),
    Table = Table.FromRecords(Source)
in
    Table
```

Keep the API terminal running while Excel refreshes the query.

## Other scripts

Run [fyers_apis.py](fyers_apis.py) after a token has been generated to exercise the SDK examples. Review its sample order payloads before enabling order-placement calls. [fyers_refresh.py](fyers_refresh.py) is available for refresh-token based access-token renewal.

## Security notes

- Never commit `.env` to git; it is ignored by this repository.
- Treat `FYERS_CLIENT_SECRET`, `FYERS_ACCESS_TOKEN`, and `FYERS_REFRESH_TOKEN` as sensitive secrets.

## Troubleshooting

- If Fyers returns `Invalid Request, please provide valid method`, verify that `FYERS_REDIRECT_URI` exactly matches the value registered in the Fyers Developer Console.
- If the callback server cannot start, check that the redirect URI port is available and that the script has permission to bind to it.
- Run `python fyers_auth.py --debug` to print token-exchange diagnostics.

PowerShell: decode JWT helper

Paste this into PowerShell to inspect JWT header/payload:

```powershell
function Decode-JWT {
     param([string]$Token)
     $Parts = $Token.Split('.')
     if ($Parts.Length -lt 2) { Write-Error "Invalid JWT format"; return }
     foreach ($Section in @('HEADER', 'PAYLOAD')) {
         $Idx = if ($Section -eq 'HEADER') { 0 } else { 1 }
         $Base64 = $Parts[$Idx].Replace('-','+').Replace('_','/')
         $Base64 = $Base64.PadRight($Base64.Length + (4 - $Base64.Length % 4) % 4, '=')
         Write-Host "--- $Section ---" -ForegroundColor Cyan
         [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($Base64)) | ConvertFrom-Json | Format-List
     }
}

# Usage: Decode-JWT $env:FYERS_ACCESS_TOKEN
```


## To generate Acces Token using Postman. 

1. Start a local python server using the below command.
python callback_server.py

2. Open the below URL in the chrome browser
https://api-t1.fyers.in/api/v3/generate-authcode?client_id=P6HD1T9XGZ-100&redirect_uri=http%3A%2F%2Flocalhost%3A80%2Fcallback&response_type=code&state=sample

Login and provide consent.

3. Call back will come to the Python local server which will display the authorization_code. Copy the authorization_code to the Postman call 
Authentication - OAuth2 - Auth Flow - validate_auth_code

We will get the access_token in the API response. 

4. Update the access_token value in the Authorization header 