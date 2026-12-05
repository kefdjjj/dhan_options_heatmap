from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from signal_engine import evaluate_ce_pe


def make_candles(direction="up"):
    now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=14, minute=55, second=0, microsecond=0)
    index = pd.date_range(end=now.replace(minute=50, second=0), periods=520, freq="min")
    base = np.linspace(22000, 22500, len(index))
    if direction == "down":
        base = np.linspace(22500, 22000, len(index))
    close = base + np.sin(np.arange(len(index)) / 5) * 0.2
    open_ = close - 0.15 if direction == "up" else close + 0.15
    high = np.maximum(open_, close) + 0.4
    low = np.minimum(open_, close) - 0.4
    if direction == "up":
        close[-1] = max(high[-11:-1]) + 5
        high[-1] = close[-1] + 0.5
    else:
        close[-1] = min(low[-11:-1]) - 5
        low[-1] = close[-1] - 0.5
    return pd.DataFrame({"open": open_, "high": high, "low": low,
                         "close": close, "volume": 0}, index=index), now


def make_chain(direction="up"):
    strikes = np.arange(22400, 22601, 50)
    ce_buildup = "Long buildup" if direction == "up" else "Short buildup"
    pe_buildup = "Short buildup" if direction == "up" else "Long buildup"
    return pd.DataFrame({
        "strike": strikes,
        "ce_ltp": [100.0] * len(strikes), "pe_ltp": [90.0] * len(strikes),
        "ce_volume": [1000] * len(strikes), "pe_volume": [1200] * len(strikes),
        "ce_buildup": [ce_buildup] * len(strikes),
        "pe_buildup": [pe_buildup] * len(strikes),
    })


def test_bullish_signal_and_premium_levels():
    candles, now = make_candles("up")
    result = evaluate_ce_pe(candles, make_chain("up"), 22500, {"pcr": 1.3},
                            symbol="NIFTY", expiry="2026-12-10", market_open=True,
                            data_fresh=True, oi_snapshot_ready=True, now=now)
    assert result["signal"] == "BUY CE"
    assert result["stop_loss"] < result["entry"] < result["target_1"] < result["target_2"] < result["target_3"]


def test_bearish_signal():
    candles, now = make_candles("down")
    result = evaluate_ce_pe(candles, make_chain("down"), 22500, {"pcr": 0.7},
                            symbol="NIFTY", expiry="2026-12-10", market_open=True,
                            data_fresh=True, oi_snapshot_ready=True, now=now)
    assert result["signal"] == "BUY PE"


def test_demo_or_stale_data_never_triggers_trade():
    candles, now = make_candles("up")
    args = dict(symbol="NIFTY", expiry="2026-12-10", market_open=True,
                data_fresh=True, oi_snapshot_ready=True, now=now)
    demo = evaluate_ce_pe(candles, make_chain("up"), 22500, {"pcr": 1.3}, demo=True, **args)
    stale = evaluate_ce_pe(candles, make_chain("up"), 22500, {"pcr": 1.3}, data_fresh=False,
                           symbol="NIFTY", expiry="2026-12-10", market_open=True,
                           oi_snapshot_ready=True, now=now)
    assert demo["signal"] == "WAIT"
    assert stale["signal"] == "WAIT"
