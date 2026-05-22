"""
Risk/Reward Engine.
Calculates Entry, Stop Loss, Target using ATR.
"""
import pandas as pd
import numpy as np
from typing import Dict


def calculate_risk_reward(df: pd.DataFrame, ltp: float, action: str) -> Dict:
    """
    ATR-based Risk/Reward calculation.

    ATR (Average True Range) measures volatility.
    SL = 1.5x ATR below entry (for BUY)
    Target = 2.5x ATR above entry (for BUY)
    R:R = Target distance / SL distance

    Returns dict with entry, sl, target, rr_ratio, atr
    """
    if df is None or df.empty or len(df) < 14 or ltp <= 0:
        return _empty_rr(ltp)

    try:
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        # ── Calculate ATR (14) ────────────────────────────
        atr = _calculate_atr(df, period=14)

        if atr <= 0:
            return _empty_rr(ltp)

        entry = round(ltp, 2)

        if action == "BUY":
            sl     = round(entry - (1.5 * atr), 2)
            target = round(entry + (2.5 * atr), 2)
        elif action == "SELL":
            sl     = round(entry + (1.5 * atr), 2)
            target = round(entry - (2.5 * atr), 2)
        else:
            # WATCHLIST / AVOID — show potential levels only
            sl     = round(entry - (1.5 * atr), 2)
            target = round(entry + (2.0 * atr), 2)

        sl_distance     = abs(entry - sl)
        target_distance = abs(target - entry)
        rr_ratio = round(target_distance / sl_distance, 2) if sl_distance > 0 else 0

        sl_pct     = round((sl_distance / entry) * 100, 2)
        target_pct = round((target_distance / entry) * 100, 2)

        return {
            "entry":      entry,
            "sl":         sl,
            "target":     target,
            "atr":        round(atr, 2),
            "rr_ratio":   rr_ratio,
            "sl_pct":     sl_pct,
            "target_pct": target_pct,
            "valid":      True,
        }

    except Exception as e:
        return _empty_rr(ltp)


def _calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
    high  = df["high"]
    low   = df["low"]
    close = df["close"]

    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low  - close.shift()).abs()

    tr  = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean().iloc[-1]
    return float(atr)


def _empty_rr(ltp: float) -> Dict:
    return {
        "entry":      ltp,
        "sl":         0,
        "target":     0,
        "atr":        0,
        "rr_ratio":   0,
        "sl_pct":     0,
        "target_pct": 0,
        "valid":      False,
    }