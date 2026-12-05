
import math
import numpy as np
import pandas as pd

FIELDS = {
    "ltp": "last_price", "oi": "oi", "volume": "volume",
    "iv": "implied_volatility",
}

def _number(obj, key, default=0.0):
    try:
        value = obj.get(key, default) if isinstance(obj, dict) else default
        if value is None or value == "":
            return float(default)
        return float(value)
    except (TypeError, ValueError):
        return float(default)

def normalize_chain(payload):
    data = payload.get("data", payload) if isinstance(payload, dict) else {}
    spot = _number(data, "last_price", 0)
    oc = data.get("oc", {}) if isinstance(data, dict) else {}
    rows = []
    for strike_text, sides in oc.items():
        try:
            strike = float(strike_text)
        except (TypeError, ValueError):
            continue
        sides = sides or {}
        row = {"strike": strike}
        for side in ("ce", "pe"):
            option = sides.get(side) or {}
            for suffix, source in FIELDS.items():
                row[f"{side}_{suffix}"] = _number(option, source, 0)
            # Dhan option-chain payloads commonly expose previous_oi rather than oi_change.
            previous_oi = _number(option, "previous_oi", row[f"{side}_oi"])
            row[f"{side}_oi_change"] = _number(option, "oi_change", row[f"{side}_oi"] - previous_oi)
            row[f"{side}_previous_oi"] = previous_oi
            greeks = option.get("greeks") or {}
            for greek in ("delta", "gamma", "theta", "vega"):
                row[f"{side}_{greek}"] = _number(greeks, greek, 0)
            # Some instrument/option-chain payload versions expose the contract ID.
            contract_id = option.get("security_id", option.get("securityId", option.get("securityID")))
            row[f"{side}_security_id"] = str(contract_id) if contract_id not in (None, "") else None
        rows.append(row)
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values("strike").reset_index(drop=True)
    return df, spot

def add_snapshot_deltas(df, previous):
    out = df.copy()
    for side in ("ce", "pe"):
        ltp_deltas, oi_deltas = [], []
        for _, row in out.iterrows():
            old = previous.get((float(row["strike"]), side))
            ltp_deltas.append(float(row[f"{side}_ltp"]) - old["ltp"] if old else np.nan)
            oi_deltas.append(float(row[f"{side}_oi"]) - old["oi"] if old else np.nan)
        out[f"{side}_ltp_delta"] = ltp_deltas
        out[f"{side}_oi_snapshot_delta"] = oi_deltas
        price_delta = out[f"{side}_ltp_delta"]
        oi_delta = out[f"{side}_oi_snapshot_delta"]
        price_up, price_down = price_delta > 0, price_delta < 0
        oi_up, oi_down = oi_delta > 0, oi_delta < 0
        has_comparison = price_delta.notna() & oi_delta.notna()
        out[f"{side}_buildup"] = np.select(
            [price_up & oi_up, price_down & oi_up, price_up & oi_down, price_down & oi_down],
            ["Long buildup", "Short buildup", "Short covering", "Long unwinding"],
            default=np.where(has_comparison, "No meaningful change", "Awaiting second snapshot")
        )
    # Net pressure proxy: put OI addition supports bullish positioning; call OI addition bearish.
    out["net_oi_pressure"] = out["pe_oi_change"].fillna(0) - out["ce_oi_change"].fillna(0)
    return out

def calculate_summary(df, spot):
    call_total, put_total = float(df["ce_oi"].sum()), float(df["pe_oi"].sum())
    call_idx = df["ce_oi"].idxmax() if len(df) else None
    put_idx = df["pe_oi"].idxmax() if len(df) else None
    strikes = df["strike"].to_numpy(dtype=float)
    call_oi, put_oi = df["ce_oi"].to_numpy(dtype=float), df["pe_oi"].to_numpy(dtype=float)
    pain = [(np.maximum(s - strikes, 0) * call_oi + np.maximum(strikes - s, 0) * put_oi).sum()
            for s in strikes]
    max_pain = float(strikes[int(np.argmin(pain))]) if len(strikes) else float("nan")
    return {
        "pcr": put_total / call_total if call_total else float("nan"),
        "max_pain": max_pain,
        "call_wall": float(df.loc[call_idx, "strike"]) if call_idx is not None else float("nan"),
        "put_wall": float(df.loc[put_idx, "strike"]) if put_idx is not None else float("nan"),
        "max_call_oi": float(df.loc[call_idx, "ce_oi"]) if call_idx is not None else 0,
        "max_put_oi": float(df.loc[put_idx, "pe_oi"]) if put_idx is not None else 0,
        "net_pressure": float(df["net_oi_pressure"].sum()) if "net_oi_pressure" in df else 0,
    }

def market_bias(summary):
    pcr = summary["pcr"]
    pressure = summary["net_pressure"]
    if not np.isfinite(pcr):
        return "INSUFFICIENT DATA", "grey"
    if pcr >= 1.15 and pressure > 0:
        return "BULLISH PRESSURE", "green"
    if pcr <= 0.85 and pressure < 0:
        return "BEARISH PRESSURE", "red"
    return "MIXED / RANGE", "orange"

def make_demo_chain(symbol="NIFTY"):
    spot_map = {"NIFTY": 26100, "SENSEX": 85300, "BANKNIFTY": 59200}
    spot = spot_map.get(symbol, 26100)
    step = 50 if symbol == "NIFTY" else 100
    center = round(spot / step) * step
    oc = {}
    for strike in range(center - 20 * step, center + 21 * step, step):
        distance = abs(strike - center) / step
        ce_oi = int(180000 * math.exp(-((strike - (center + 4*step))/(8*step))**2) + 12000)
        pe_oi = int(190000 * math.exp(-((strike - (center - 3*step))/(8*step))**2) + 10000)
        ce_ltp, pe_ltp = max(1, spot-strike+160), max(1, strike-spot+155)
        oc[str(strike)] = {
            "ce": {"last_price": ce_ltp, "oi": ce_oi, "previous_oi": int(ce_oi*.96),
                   "volume": int(ce_oi*.35), "implied_volatility": 13.2+distance*.25},
            "pe": {"last_price": pe_ltp, "oi": pe_oi, "previous_oi": int(pe_oi*.95),
                   "volume": int(pe_oi*.32), "implied_volatility": 13.6+distance*.23},
        }
    return {"data": {"last_price": spot, "oc": oc}, "status": "success"}

def resample_candles(candles, minutes):
    if candles.empty:
        return candles
    x = candles.copy()
    x.index = pd.to_datetime(x.index)
    return x.resample(f"{minutes}min").agg({
        "open":"first", "high":"max", "low":"min", "close":"last", "volume":"sum"
    }).dropna()

def trend_table(candles):
    rows = []
    for tf in (1, 3, 5, 15):
        x = resample_candles(candles, tf)
        if len(x) < 20:
            rows.append({"Timeframe": f"{tf}m", "Last": x.close.iloc[-1] if len(x) else np.nan,
                         "EMA 20": np.nan, "EMA 50": np.nan, "Trend": "Insufficient candles"})
            continue
        ema20 = x.close.ewm(span=20, adjust=False).mean().iloc[-1]
        ema50 = x.close.ewm(span=50, adjust=False).mean().iloc[-1]
        last = x.close.iloc[-1]
        trend = "Bullish" if last > ema20 > ema50 else ("Bearish" if last < ema20 < ema50 else "Sideways")
        rows.append({"Timeframe": f"{tf}m", "Last": last, "EMA 20": ema20, "EMA 50": ema50, "Trend": trend})
    return pd.DataFrame(rows)
