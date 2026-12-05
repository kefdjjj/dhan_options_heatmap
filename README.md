
# Dhan Options Heatmap PRO

Streamlit options analytics dashboard for **NIFTY, SENSEX and BANKNIFTY** using DhanHQ API v2.

## PRO features
- Dhan expiry discovery and option-chain snapshots
- CE / PE heatmaps for OI, OI change, volume, LTP and IV
- OI change comparison between consecutive locally saved snapshots
- Long buildup, short buildup, short covering and long unwinding labels
- PCR, Max Pain, highest Call OI and Put OI strikes
- Net OI pressure proxy and OI profile
- Local SQLite history for option-chain snapshots
- Optional Dhan WebSocket worker for underlying index prices
- 1m, 3m, 5m and 15m trend table using locally captured index prices
- CSV export and Demo mode

## Important data behavior
1. The option-chain endpoint is a REST snapshot. The app refreshes it on demand or at the selected auto-refresh interval.
2. The optional WebSocket worker streams **underlying index LTP only**. The option chain's OI, IV, Greeks and option LTP continue to come from REST snapshots. To stream individual option contracts, first resolve each option contract's security ID from the current Dhan instrument master and subscribe those IDs.
3. Dhan describes its WebSocket feed as event-based snapshot updates (not tick-by-tick). The dashboard does not claim exchange tick-by-tick data.
4. OI buildup labels compare the current option LTP and OI with the previous locally saved snapshot. The first snapshot cannot calculate this comparison.
5. SQLite history is local to the running machine/container. Streamlit Community Cloud ephemeral storage may reset after app restarts; use a persistent database if you need durable history.

## Run on Windows
```powershell
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
```
Edit `.streamlit/secrets.toml`, then:
```powershell
streamlit run app.py
```
You can also enter the credentials in the app sidebar. Never commit real credentials.

## Start optional WebSocket worker (local)
Open a **second CMD window** in the project folder:
```powershell
copy .env.example .env
```
Edit `.env` with your Dhan Client ID and Access Token, then:
```powershell
.venv\Scripts\activate
python live_feed_worker.py
```
Keep this terminal running. The Streamlit dashboard reads captured index prices from `market_history.db`.
The index security IDs in `live_feed_worker.py` are starting defaults; verify them against the latest Dhan instrument master and your account's segment mappings.

## GitHub upload
1. Create a repository, e.g. `dhan-options-heatmap-pro`.
2. Extract the ZIP and upload all project files, including `.streamlit/secrets.toml.example`.
3. Confirm `.env`, `.streamlit/secrets.toml`, and `market_history.db` are not committed.

## Streamlit Community Cloud deployment
1. Go to https://share.streamlit.io/ and connect GitHub.
2. Select your repository and set main file to `app.py`.
3. Under App Settings -> Secrets, add:
```toml
DHAN_CLIENT_ID = "YOUR_DHAN_CLIENT_ID"
DHAN_ACCESS_TOKEN = "YOUR_DHAN_ACCESS_TOKEN"
```
4. Deploy.

The dashboard's REST snapshot mode works as a Streamlit app. The optional `live_feed_worker.py` is a separate long-running process and should run on your local PC or an always-on server; Streamlit Community Cloud is not a suitable place to assume a persistent background worker will stay alive.

## Dhan API endpoints
- `POST /optionchain/expirylist`
- `POST /optionchain`
- WebSocket market feed through the official `dhanhq` Python SDK.

## Troubleshooting
- **401 / invalid token:** regenerate your Dhan access token and update secrets.
- **No expiry list:** confirm the security ID and `IDX_I` segment against the current Dhan instrument master; verify Data API entitlement.
- **WebSocket does not connect:** check token validity, Data API entitlement, IDs and installed SDK version.
- **No multi-timeframe candles:** run the WebSocket worker and allow enough market data to accumulate. EMA 20/50 requires sufficient bars.
- **No snapshot OI deltas:** fetch a second option-chain snapshot for the same index and expiry.

## Risk note
This is an analytics dashboard, not an execution system. It does not place orders. PCR, OI walls, max pain, pressure and buildup labels are heuristic context, not guaranteed predictions or probability-of-profit estimates.
