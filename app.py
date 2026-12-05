
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dhan_client import DhanClient, DhanAPIError
from analytics import (normalize_chain, calculate_summary, make_demo_chain,
                       add_snapshot_deltas, market_bias, trend_table)
from oi_store import save_option_snapshot, previous_option_snapshot, latest_live_ticks, load_live_price_history

st.set_page_config(page_title="Dhan Options Heatmap PRO", page_icon="🟩", layout="wide")
st.markdown("""
<style>
.block-container {padding-top:1rem;padding-bottom:2rem}
[data-testid="stMetric"] {background:rgba(120,120,120,.08);padding:12px;border-radius:10px}
.small-muted {color:#888;font-size:.82rem}
</style>
""", unsafe_allow_html=True)

INDEXES = {
    "NIFTY": {"security_id": 13, "segment": "IDX_I"},
    "SENSEX": {"security_id": 51, "segment": "IDX_I"},
    "BANKNIFTY": {"security_id": 25, "segment": "IDX_I"},
}

def secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default

st.title("🟩 DHAN OPTIONS HEATMAP PRO")
st.caption("NIFTY · SENSEX · BANKNIFTY | Options analytics + local OI history + optional Dhan WebSocket index feed")

with st.sidebar:
    st.header("Market configuration")
    symbol = st.selectbox("Select index", list(INDEXES), index=0)
    defaults = INDEXES[symbol]
    security_id = st.number_input("Underlying security ID", min_value=1, value=defaults["security_id"], step=1)
    segment = st.selectbox("Underlying segment", ["IDX_I"], index=0)
    client_id = st.text_input("Dhan Client ID", value=secret("DHAN_CLIENT_ID"), type="password")
    access_token = st.text_input("Dhan Access Token", value=secret("DHAN_ACCESS_TOKEN"), type="password")
    demo = st.toggle("Demo mode", value=not bool(client_id and access_token))
    st.divider()
    st.header("Heatmap controls")
    metric = st.selectbox("Heatmap metric", ["OI", "OI Change (Dhan)", "OI Change (since last snapshot)", "Volume", "LTP", "IV", "Net OI Pressure"])
    wing = st.slider("Strikes around ATM", 5, 30, 12)
    refresh_seconds = st.select_slider("Refresh interval", options=[15, 30, 45, 60, 90, 120], value=30)
    auto_refresh = st.toggle("Auto-refresh option chain", value=False)
    st.caption("Option-chain REST refreshes are throttled. WebSocket worker is optional and runs separately.")

if not demo and (not client_id or not access_token):
    st.warning("Enter your Dhan credentials or enable Demo mode.")
    st.stop()

@st.cache_data(ttl=3, show_spinner=False)
def get_expiries(cid, token, sid, seg, bucket):
    return DhanClient(cid, token).expiry_list(sid, seg)

@st.cache_data(ttl=3, show_spinner=False)
def get_chain(cid, token, sid, seg, exp, bucket):
    return DhanClient(cid, token).option_chain(sid, seg, exp)

try:
    expiries = [datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()] if demo else get_expiries(
        client_id, access_token, int(security_id), segment, int(time.time() // 4))
    if not expiries:
        st.error("No expiry returned. Verify index security ID, segment and Dhan data entitlement.")
        st.stop()
except Exception as exc:
    st.error(f"Could not load expiry list: {exc}")
    st.stop()

expiry = st.selectbox("Option expiry", expiries)
c1, c2 = st.columns([1, 4])
with c1:
    refresh_now = st.button("↻ Refresh now", type="primary", use_container_width=True)
    if refresh_now:
        st.cache_data.clear()
        st.rerun()
with c2:
    st.markdown(f"<div class='small-muted'>Local time: {datetime.now(ZoneInfo('Asia/Kolkata')).strftime('%d %b %Y, %H:%M:%S IST')}</div>", unsafe_allow_html=True)

try:
    if demo:
        raw = make_demo_chain(symbol)
        source = "DEMO SAMPLE — NOT LIVE"
    else:
        raw = get_chain(client_id, access_token, int(security_id), segment, expiry, int(time.time() // 4))
        source = "DHAN REST OPTION-CHAIN SNAPSHOT"
    chain, spot = normalize_chain(raw)
except DhanAPIError as exc:
    st.error(f"Dhan API error: {exc}")
    st.info("Check access token, Data API entitlement, expiry and underlying security ID.")
    st.stop()
except Exception as exc:
    st.error(f"Could not read option chain: {exc}")
    st.stop()

if chain.empty:
    st.warning("No option strikes received for this expiry.")
    st.stop()

# Compare the current snapshot against the previously stored one, then persist this snapshot.
previous = previous_option_snapshot(symbol, expiry)
chain = add_snapshot_deltas(chain, previous)
saved_at = save_option_snapshot(symbol, expiry, chain)
summary = calculate_summary(chain, spot)
bias, bias_color = market_bias(summary)

atm_i = (chain["strike"] - spot).abs().idxmin()
atm = float(chain.loc[atm_i, "strike"])
chain["distance"] = (chain["strike"] - atm).abs()
view = chain.nsmallest(wing * 2 + 1, "distance").sort_values("strike").copy()

st.markdown(f"**Feed:** `{source}` &nbsp; · &nbsp; **Snapshot saved:** `{saved_at}`")
if demo:
    st.warning("Demo mode is synthetic sample data. It is only for checking the dashboard layout.")
if previous:
    st.success("OI / option-price changes are compared with the preceding saved snapshot for this index and expiry.")
else:
    st.info("First snapshot saved. Fetch again after the next refresh to calculate local snapshot-to-snapshot buildup.")

k = st.columns(7)
k[0].metric("Spot", f"{spot:,.2f}")
k[1].metric("ATM", f"{atm:,.0f}")
k[2].metric("PCR (OI)", f"{summary['pcr']:.2f}" if np.isfinite(summary["pcr"]) else "—")
k[3].metric("Max Pain", f"{summary['max_pain']:,.0f}")
k[4].metric("Call OI Wall", f"{summary['call_wall']:,.0f}")
k[5].metric("Put OI Wall", f"{summary['put_wall']:,.0f}")
k[6].metric("OI Pressure", f"{summary['net_pressure']/1e5:+.2f}L")

if bias == "BULLISH PRESSURE":
    st.success("🟢 " + bias)
elif bias == "BEARISH PRESSURE":
    st.error("🔴 " + bias)
else:
    st.warning("🟠 " + bias)

metric_cols = {
    "OI": ("ce_oi", "pe_oi"),
    "OI Change (Dhan)": ("ce_oi_change", "pe_oi_change"),
    "OI Change (since last snapshot)": ("ce_oi_snapshot_delta", "pe_oi_snapshot_delta"),
    "Volume": ("ce_volume", "pe_volume"),
    "LTP": ("ce_ltp", "pe_ltp"),
    "IV": ("ce_iv", "pe_iv"),
    "Net OI Pressure": ("ce_oi_change", "pe_oi_change"),
}
ce_col, pe_col = metric_cols[metric]
if metric == "Net OI Pressure":
    heat_left = -view["ce_oi_change"].fillna(0)
    heat_right = view["pe_oi_change"].fillna(0)
else:
    heat_left, heat_right = view[ce_col].fillna(0), view[pe_col].fillna(0)

st.subheader(f"{metric} heatmap")
lcol, rcol = st.columns(2)
def heatmap(target, values, title, scale):
    fig = go.Figure(go.Heatmap(
        z=np.asarray(values, dtype=float).reshape(-1, 1),
        x=[title], y=[f"{x:,.0f}" for x in view["strike"]],
        colorscale=scale, colorbar=dict(title=metric),
        text=[[f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}"] for v in values],
        texttemplate="%{text}", hovertemplate="Strike %{y}<br>Value %{z:,.2f}<extra></extra>"
    ))
    fig.update_layout(height=max(470, len(view)*24), margin=dict(l=5,r=5,t=40,b=5),
                      xaxis=dict(side="top"), yaxis_title="Strike")
    target.plotly_chart(fig, use_container_width=True)
with lcol:
    heatmap(lcol, heat_left, "CALL (CE)", "Reds")
with rcol:
    heatmap(rcol, heat_right, "PUT (PE)", "Greens")

st.subheader("OI buildup / unwinding by strike")
buildup_cols = ["strike", "ce_buildup", "ce_ltp_delta", "ce_oi_snapshot_delta",
                "pe_buildup", "pe_ltp_delta", "pe_oi_snapshot_delta"]
buildup = view[buildup_cols].copy()
buildup.columns = ["Strike", "Call interpretation", "CE ΔLTP", "CE ΔOI",
                   "Put interpretation", "PE ΔLTP", "PE ΔOI"]
st.dataframe(buildup, use_container_width=True, hide_index=True)

st.subheader("Option chain detail")
columns = ["strike","ce_ltp","ce_oi","ce_oi_change","ce_volume","ce_iv",
           "pe_iv","pe_volume","pe_oi_change","pe_oi","pe_ltp"]
detail = view[columns].copy()
detail.columns = ["Strike","CE LTP","CE OI","CE ΔOI","CE Volume","CE IV",
                  "PE IV","PE Volume","PE ΔOI","PE OI","PE LTP"]
st.dataframe(detail, use_container_width=True, hide_index=True)

col_a, col_b = st.columns(2)
with col_a:
    st.subheader("Call vs Put OI profile")
    fig = go.Figure()
    fig.add_bar(y=view["strike"], x=-view["ce_oi"], name="Call OI", orientation="h")
    fig.add_bar(y=view["strike"], x=view["pe_oi"], name="Put OI", orientation="h")
    fig.update_layout(barmode="relative", height=480, xaxis_title="OI (Call shown negative for comparison)",
                      yaxis_title="Strike", legend=dict(orientation="h"))
    st.plotly_chart(fig, use_container_width=True)
with col_b:
    st.subheader("OI pressure by strike")
    pressure = go.Figure(go.Bar(x=view["strike"], y=view["net_oi_pressure"], name="Put ΔOI − Call ΔOI"))
    pressure.add_hline(y=0, line_color="gray")
    pressure.update_layout(height=480, xaxis_title="Strike", yaxis_title="Net OI change")
    st.plotly_chart(pressure, use_container_width=True)

st.subheader("Multi-timeframe index trend (1m / 3m / 5m / 15m)")
tick_rows = load_live_price_history(security_id)
if tick_rows:
    ticks = pd.DataFrame(tick_rows, columns=["timestamp", "ltp"])
    ticks["timestamp"] = pd.to_datetime(ticks["timestamp"])
    ticks = ticks.drop_duplicates("timestamp").set_index("timestamp").sort_index()
    candles = ticks["ltp"].resample("1min").ohlc().dropna()
    candles["volume"] = 0
    trends = trend_table(candles)
    st.dataframe(trends, use_container_width=True, hide_index=True)
    st.caption("Trend uses locally captured WebSocket index prices, resampled into 1m, 3m, 5m and 15m bars. EMA 20/50 need sufficient bars.")
else:
    st.info("No WebSocket history found yet. Start `python live_feed_worker.py` in a second terminal (local deployment) to build the index trend history.")

live = latest_live_ticks()
if live:
    st.subheader("WebSocket connection snapshots")
    live_df = pd.DataFrame(live, columns=["Security ID", "Segment", "LTP", "Last update"])
    st.dataframe(live_df, use_container_width=True, hide_index=True)

st.download_button("⬇ Download option chain CSV", chain.to_csv(index=False).encode("utf-8"),
                   f"{symbol}_{expiry}_heatmap_pro.csv", "text/csv")
st.caption("OI walls, PCR, max pain and pressure are descriptive heuristics, not guaranteed support/resistance or trade signals. This dashboard does not place orders.")
if auto_refresh:
    time.sleep(refresh_seconds)
    st.rerun()
