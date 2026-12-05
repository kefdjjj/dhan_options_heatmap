# Dhan Options Heatmap PRO — CE/PE Signal Edition

Streamlit options analytics dashboard for **NIFTY, SENSEX and BANKNIFTY** using DhanHQ API v2. This release adds a rule-based, manual-execution CE/PE decision panel.

## Features
- Dhan expiry discovery and option-chain REST snapshots
- CE / PE heatmaps for OI, OI change, volume, LTP and IV
- Full option-chain view with CE/PE Delta, Gamma, Theta and Vega
- On-demand 20-level bid/ask depth snapshot for selected NIFTY/BANKNIFTY ATM option contracts
- OI change comparison between consecutive locally saved snapshots
- Long buildup, short buildup, short covering and long unwinding labels
- PCR, Max Pain, highest Call OI and Put OI strikes
- Net OI pressure proxy and OI profile
- Local SQLite history for option-chain snapshots
- Optional Dhan WebSocket worker for underlying index LTP
- 1m, 3m, 5m and 15m underlying trend table
- **BUY CE / BUY PE / WAIT decision engine**
- **ATM strike candidate and option premium reference entry, stop loss, T1, T2 and T3**
- Configurable minimum score and premium stop-loss percentage
- CSV export and Demo mode

## CE/PE signal logic
The signal panel is designed for intraday use with the **5-minute timeframe as the primary trend**. It combines:
- 5-minute EMA20/EMA50 alignment (requires 50 completed 5-minute candles)
- 5-minute range breakout / breakdown or directional candle structure
- 1-minute, 3-minute and 15-minute trend alignment
- Near-ATM CE/PE buildup classification from consecutive option-chain snapshots
- PCR context
- ATM option LTP and traded-volume liquidity check

Default minimum score is 75/100. A directional signal is blocked unless the regular market-time window is active, the underlying WebSocket tick is fresh (within 90 seconds), the option-chain comparison is fresh, the 5-minute trend agrees with the direction, near-ATM OI buildup confirms the direction, and the candidate ATM option has a positive LTP and volume. Otherwise the panel displays **WAIT** with the missing checks.

Option premium levels are calculated from the latest REST snapshot LTP. The default stop is 20% of the reference premium; T1, T2 and T3 are 1R, 2R and 3R. Adjust the stop percentage in the sidebar. These are reference levels only: verify the live quote, spread, contract identity, lot size and liquidity before any manual order.

**No orders are placed.** The score is a heuristic alignment score, not a probability of profit or guaranteed prediction. This is decision support, not personalized investment advice.

## Data limitations — read before using
1. Dhan option-chain data is fetched as a REST snapshot. OI, option LTP, IV and volume are not streamed by this worker.
2. `live_feed_worker.py` captures the underlying index LTP using Dhan WebSocket ticker packets. The dashboard derives OHLC bars from captured LTP observations; it does not receive exchange candle volume. Therefore this release does **not** claim to calculate VWAP.
3. The worker must run on a local PC or always-on server. Streamlit Community Cloud should not be assumed to keep a separate long-running worker alive.
4. Local SQLite history is stored in `market_history.db`; it may be lost on ephemeral hosting restarts.
5. The weekday/time gate checks 09:15–15:30 IST but does not independently validate the exchange holiday calendar.
6. Some Dhan option-chain responses may not include option contract security IDs. If absent, the dashboard displays the ATM strike/side but not a broker-resolvable instrument ID.
7. The first option-chain snapshot cannot calculate snapshot-to-snapshot buildup. A second fresh snapshot is required. The app discards previous-session or older-than-10-minute snapshots for the signal confirmation gate.
8. Demo mode never issues BUY CE or BUY PE; it always returns WAIT.

## Run on Windows
```powershell
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
```
Edit `.streamlit/secrets.toml`, then run:
```powershell
streamlit run app.py
```
You can also enter credentials in the app sidebar. Never commit real credentials.

## Start the optional WebSocket worker
Open a **second CMD window** in the project folder:
```powershell
copy .env.example .env
```
Edit `.env` with your Dhan Client ID and Access Token, then:
```powershell
.venv\Scripts\activate
python live_feed_worker.py
```
Keep this terminal running. The Streamlit dashboard reads captured index prices from `market_history.db`. Verify index security IDs against Dhan's latest instrument master and your account's segment mappings.

## GitHub upload
1. Create a repository, e.g. `dhan-options-heatmap-pro`.
2. Extract this ZIP and upload all project files, including `.streamlit/secrets.toml.example`.
3. Confirm `.env`, `.streamlit/secrets.toml`, and `market_history.db` are not committed.

## Streamlit Community Cloud
1. Go to https://share.streamlit.io/ and connect GitHub.
2. Select your repository and set the main file to `app.py`.
3. Under App Settings -> Secrets, add:
```toml
DHAN_CLIENT_ID = "YOUR_DHAN_CLIENT_ID"
DHAN_ACCESS_TOKEN = "YOUR_DHAN_ACCESS_TOKEN"
```
4. Deploy. The REST dashboard works in Cloud; for the underlying WebSocket signal history, run the worker on a separate always-on machine/server and configure shared persistent storage if you need the same database available to the app.

## 20-level order-book depth
The dashboard has an on-demand FullDepth snapshot for selected NIFTY/BANKNIFTY ATM CE or PE contracts. It uses the official DhanHQ Python SDK `FullDepth` WebSocket and displays up to 20 bid/ask levels with price, quantity, order count and spread. It does not display an index-spot order book: the selected option contract has the executable order book.

Dhan's documented FullDepth exchange mappings are NSE equity and NSE F&O. SENSEX BSE_FNO depth is therefore not enabled in this NSE-only adapter; SENSEX option-chain OI/Greeks remain available. The snapshot button requires an active Dhan Data API depth entitlement and a valid option contract security ID. The request has a bounded 10-second wait and will report a timeout rather than hang indefinitely.

## Dhan API endpoints
- `POST /optionchain/expirylist`
- `POST /optionchain`
- WebSocket market feed through the official `dhanhq` Python SDK.

## Troubleshooting
- **401 / invalid token:** regenerate your Dhan access token and update secrets.
- **No expiry list:** confirm security ID and `IDX_I` segment against the current Dhan instrument master and verify Data API entitlement.
- **No live index history:** run `python live_feed_worker.py` and allow data to accumulate.
- **Signal stays WAIT:** inspect “Signal evidence and WAIT reasons”. Common reasons are outside market hours, stale/no WebSocket ticks, insufficient completed 5-minute bars, first snapshot only, OI not confirming, missing ATM option LTP/volume, or score below threshold.
- **No OI snapshot deltas:** fetch a second option-chain snapshot for the same index and expiry within 10 minutes.

## Risk note
Options can lose the full premium. This dashboard is an analytics and decision-support tool only. It does not place orders and does not guarantee profitable signals.
