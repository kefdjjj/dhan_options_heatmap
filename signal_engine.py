"""Rule-based CE/PE decision support for the Dhan Options Heatmap.

This module never places orders. It requires live, fresh underlying candles and
at least two recent option-chain snapshots before issuing a directional signal.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from analytics import resample_candles


def _trend(frame: pd.DataFrame, minutes: int, min_bars: int = 20, now: datetime | None = None) -> str:
    bars = _closed_bars(frame, minutes, now) if now is not None else resample_candles(frame, minutes)
    if len(bars) < min_bars:
        return "Insufficient data"
    close = bars["close"].astype(float)
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    last = float(close.iloc[-1])
    if len(bars) >= 50:
        ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
        if last > ema20 > ema50:
            return "Bullish"
        if last < ema20 < ema50:
            return "Bearish"
    else:
        if last > ema20:
            return "Bullish"
        if last < ema20:
            return "Bearish"
    return "Sideways"


def _closed_bars(candles: pd.DataFrame, minutes: int, now: datetime) -> pd.DataFrame:
    bars = resample_candles(candles, minutes)
    if bars.empty:
        return bars
    now_ts = pd.Timestamp(now)
    if bars.index.tz is None and now_ts.tzinfo is not None:
        now_ts = now_ts.tz_localize(None)
    elif bars.index.tz is not None and now_ts.tzinfo is None:
        now_ts = now_ts.tz_localize(bars.index.tz)
    elif bars.index.tz is not None and now_ts.tzinfo is not None:
        now_ts = now_ts.tz_convert(bars.index.tz)
    # Resample labels are left-edge timestamps. Drop the still-forming candle.
    return bars.loc[(bars.index + pd.Timedelta(minutes=minutes)) <= now_ts]


def _near_atm_oi_votes(chain: pd.DataFrame, spot: float, radius: int = 2) -> tuple[int, int, int]:
    if chain.empty or "strike" not in chain:
        return 0, 0, 0
    atm_idx = (chain["strike"].astype(float) - float(spot)).abs().idxmin()
    atm_strike = float(chain.loc[atm_idx, "strike"])
    ordered = chain.assign(_dist=(chain["strike"].astype(float) - atm_strike).abs()).sort_values("_dist")
    near = ordered.head(radius * 2 + 1)
    bull = bear = 0
    for _, row in near.iterrows():
        pe = row.get("pe_buildup", "")
        ce = row.get("ce_buildup", "")
        if pe == "Short buildup":
            bull += 1
        if ce == "Short covering":
            bull += 1
        if ce == "Short buildup":
            bear += 1
        if pe == "Short covering":
            bear += 1
    return bull, bear, len(near)


def _structure_score(bars: pd.DataFrame) -> tuple[str, int, str]:
    if len(bars) < 12:
        return "Unavailable", 0, "Need at least 12 completed 5-minute candles"
    last = bars.iloc[-1]
    prior = bars.iloc[-11:-1]
    prior_high = float(prior["high"].max())
    prior_low = float(prior["low"].min())
    close = float(last["close"])
    if close > prior_high:
        return "Bullish breakout", 20, f"5m close {close:.2f} above prior 10-bar high {prior_high:.2f}"
    if close < prior_low:
        return "Bearish breakdown", 20, f"5m close {close:.2f} below prior 10-bar low {prior_low:.2f}"
    if close > float(last["open"]) and close > float(prior["close"].iloc[-1]):
        return "Bullish candle", 8, "Latest completed 5m candle is positive, but no range breakout"
    if close < float(last["open"]) and close < float(prior["close"].iloc[-1]):
        return "Bearish candle", 8, "Latest completed 5m candle is negative, but no range breakdown"
    return "Range / indecision", 0, "No decisive 5m breakout or breakdown"


def evaluate_ce_pe(
    candles: pd.DataFrame,
    chain: pd.DataFrame,
    spot: float,
    summary: dict[str, Any],
    *,
    symbol: str,
    expiry: str,
    market_open: bool,
    data_fresh: bool,
    oi_snapshot_ready: bool,
    demo: bool = False,
    now: datetime | None = None,
    score_threshold: int = 75,
    premium_risk_pct: float = 20.0,
) -> dict[str, Any]:
    """Return a conservative BUY CE / BUY PE / WAIT decision and reference levels."""
    now = now or datetime.now().astimezone()
    result: dict[str, Any] = {
        "signal": "WAIT", "direction": "WAIT", "score": 0,
        "bull_score": 0, "bear_score": 0, "reasons": [], "checks": {},
        "symbol": symbol, "expiry": str(expiry), "spot": float(spot or 0),
        "strike": None, "option_ltp": None, "entry": None, "stop_loss": None,
        "target_1": None, "target_2": None, "target_3": None,
        "contract_security_id": None, "trend_1m": "Insufficient data",
        "trend_3m": "Insufficient data", "trend_5m": "Insufficient data",
        "trend_15m": "Insufficient data", "structure": "Unavailable",
    }

    if demo:
        result["reasons"].append("Demo data is synthetic; actionable signals are disabled.")
        return result
    if not market_open:
        result["reasons"].append("Outside the regular weekday market-time window (09:15–15:30 IST).")
    if not data_fresh:
        result["reasons"].append("Underlying WebSocket tick is missing or stale (must be within 90 seconds).")
    if not oi_snapshot_ready:
        result["reasons"].append("Need a second fresh option-chain snapshot to confirm OI buildup/unwinding.")
    if candles is None or candles.empty:
        result["reasons"].append("No captured underlying index candles. Start live_feed_worker.py.")
        return result

    t1 = _trend(candles, 1, now=now)
    t3 = _trend(candles, 3, now=now)
    t5 = _trend(candles, 5, min_bars=50, now=now)
    t15 = _trend(candles, 15, now=now)
    result.update({"trend_1m": t1, "trend_3m": t3, "trend_5m": t5, "trend_15m": t15})

    five = _closed_bars(candles, 5, now)
    if len(five) < 50:
        result["reasons"].append(f"Need 50 completed 5-minute candles for EMA20/EMA50; currently have {len(five)}.")
        return result
    if t5 == "Insufficient data":
        result["reasons"].append("5-minute trend is not established.")
        return result

    bull_score = bear_score = 0
    if t5 == "Bullish":
        bull_score += 25
    elif t5 == "Bearish":
        bear_score += 25

    structure, structure_points, structure_note = _structure_score(five)
    result["structure"] = structure
    if structure.startswith("Bullish"):
        bull_score += structure_points
    elif structure.startswith("Bearish"):
        bear_score += structure_points

    # Three supporting timeframes contribute five points each.
    for trend in (t1, t3, t15):
        if trend == "Bullish":
            bull_score += 5
        elif trend == "Bearish":
            bear_score += 5

    pcr = summary.get("pcr", np.nan)
    if pd.notna(pcr):
        if float(pcr) >= 1.15:
            bull_score += 10
        elif float(pcr) <= 0.85:
            bear_score += 10

    bull_votes, bear_votes, oi_rows = _near_atm_oi_votes(chain, spot)
    oi_direction = "Bullish" if bull_votes > bear_votes else ("Bearish" if bear_votes > bull_votes else "Mixed / unavailable")
    if oi_snapshot_ready and bull_votes > bear_votes:
        bull_score += 20
    elif oi_snapshot_ready and bear_votes > bull_votes:
        bear_score += 20

    # Select the nearest ATM strike; the API snapshot supplies the premium reference.
    atm_idx = (chain["strike"].astype(float) - float(spot)).abs().idxmin()
    atm = chain.loc[atm_idx]
    result["strike"] = float(atm["strike"])
    result["oi_direction"] = oi_direction
    result["oi_bull_votes"] = bull_votes
    result["oi_bear_votes"] = bear_votes
    result["checks"] = {
        "5m trend": t5,
        "5m structure": structure,
        "1m / 3m / 15m": f"{t1} / {t3} / {t15}",
        "Near-ATM OI buildup": oi_direction,
        "PCR": float(pcr) if pd.notna(pcr) else None,
        "OI strikes evaluated": oi_rows,
        "5m structure detail": structure_note,
    }

    if bull_score > bear_score:
        direction, candidate_side = "BULLISH", "ce"
        score = bull_score
    elif bear_score > bull_score:
        direction, candidate_side = "BEARISH", "pe"
        score = bear_score
    else:
        direction, candidate_side, score = "NEUTRAL", None, max(bull_score, bear_score)

    result.update({"direction": direction, "score": int(score),
                   "bull_score": int(bull_score), "bear_score": int(bear_score)})
    candidate_liquid = False
    if candidate_side:
        ltp = float(atm.get(f"{candidate_side}_ltp", 0) or 0)
        volume = float(atm.get(f"{candidate_side}_volume", 0) or 0)
        candidate_liquid = ltp > 0 and volume > 0
        security_id = atm.get(f"{candidate_side}_security_id")
        result["option_ltp"] = ltp if ltp > 0 else None
        result["contract_security_id"] = security_id
        if candidate_liquid:
            if candidate_side == "ce":
                bull_score += 10
            else:
                bear_score += 10
            result["bull_score"] = int(bull_score)
            result["bear_score"] = int(bear_score)
            result["score"] = int(max(bull_score, bear_score))
        else:
            result["reasons"].append("ATM option quote has no valid LTP or traded volume; liquidity confirmation failed.")

    # All hard gates must pass; a high score alone cannot override missing evidence.
    hard_gates = [market_open, data_fresh, oi_snapshot_ready, t5 in ("Bullish", "Bearish"),
                  candidate_side is not None, result["option_ltp"] is not None, candidate_liquid]
    if not all(hard_gates):
        result["reasons"].append("One or more mandatory live-data / trend / OI checks failed.")
        return result

    # Re-evaluate side after liquidity points.
    if bull_score > bear_score:
        direction, candidate_side = "BULLISH", "ce"
    elif bear_score > bull_score:
        direction, candidate_side = "BEARISH", "pe"
    else:
        result["reasons"].append("Bullish and bearish scores are tied.")
        return result

    oi_confirms = (bull_votes > bear_votes) if direction == "BULLISH" else (bear_votes > bull_votes)
    structure_confirms = structure.startswith("Bullish") if direction == "BULLISH" else structure.startswith("Bearish")
    if not oi_confirms:
        result["reasons"].append("Near-ATM option buildup does not confirm the price direction.")
    if t5 != ("Bullish" if direction == "BULLISH" else "Bearish"):
        result["reasons"].append("5-minute EMA trend does not confirm the selected direction.")
    if not structure_confirms:
        result["reasons"].append("5-minute price structure does not confirm the selected direction.")

    final_score = bull_score if direction == "BULLISH" else bear_score
    if final_score < int(score_threshold):
        result["reasons"].append(f"Score {final_score}/100 is below the configured {score_threshold}/100 threshold.")
    if (not oi_confirms or not structure_confirms or
            t5 != ("Bullish" if direction == "BULLISH" else "Bearish") or
            final_score < int(score_threshold)):
        result["direction"] = direction
        result["score"] = int(final_score)
        return result

    side = "ce" if direction == "BULLISH" else "pe"
    ltp = float(atm.get(f"{side}_ltp", 0) or 0)
    risk_pct = min(max(float(premium_risk_pct), 5.0), 50.0) / 100.0
    risk_per_unit = ltp * risk_pct
    result.update({
        "signal": "BUY CE" if side == "ce" else "BUY PE",
        "direction": direction,
        "score": int(final_score),
        "option_ltp": ltp,
        "entry": ltp,
        "stop_loss": max(0.05, ltp - risk_per_unit),
        "target_1": ltp + risk_per_unit,
        "target_2": ltp + 2 * risk_per_unit,
        "target_3": ltp + 3 * risk_per_unit,
        "risk_pct": risk_pct * 100,
        "reasons": [structure_note, f"5m EMA trend: {t5}", f"Near-ATM OI: {oi_direction}",
                    f"Bull score {bull_score}/100; bear score {bear_score}/100."],
    })
    return result
