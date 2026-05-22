"""
Technical Analysis Engine.
Calculates RSI, MACD, EMA, VWAP, volume spike from OHLCV data.
"""
import logging
import pandas as pd
import numpy as np
from typing import Dict, Any

logger = logging.getLogger(__name__)


def calculate_indicators(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Input: OHLCV DataFrame with columns [Open, High, Low, Close, Volume]
    Output: dict of all technical indicators
    """
    if df is None or df.empty or len(df) < 14:
        return _empty_indicators()

    try:
        df = df.copy()
        df.columns = [c.lower() for c in df.columns]

        result = {}

        # ── RSI (14) ──────────────────────────────────
        result["rsi"] = _rsi(df["close"], period=14)

        # ── MACD ──────────────────────────────────────
        macd_line, signal_line, histogram = _macd(df["close"])
        result["macd"] = round(macd_line, 4)
        result["macd_signal"] = round(signal_line, 4)
        result["macd_histogram"] = round(histogram, 4)
        result["macd_bullish"] = histogram > 0  # above zero = bullish

        # ── EMA ───────────────────────────────────────
        result["ema_20"] = round(_ema(df["close"], 20), 2)
        result["ema_50"] = round(_ema(df["close"], 50), 2) if len(df) >= 50 else result["ema_20"]
        result["above_ema20"] = df["close"].iloc[-1] > result["ema_20"]
        result["above_ema50"] = df["close"].iloc[-1] > result["ema_50"]

        # ── VWAP (last day) ───────────────────────────
        result["vwap"] = _vwap(df)
        result["above_vwap"] = df["close"].iloc[-1] > result["vwap"]

        # ── Volume Spike ──────────────────────────────
        avg_vol = df["volume"].rolling(20).mean().iloc[-1]
        curr_vol = df["volume"].iloc[-1]
        result["volume"] = int(curr_vol)
        result["avg_volume"] = int(avg_vol)
        result["volume_ratio"] = round(curr_vol / avg_vol, 2) if avg_vol > 0 else 1.0
        result["volume_spike"] = result["volume_ratio"] > 1.5  # 1.5x average = spike

        # ── Breakout ──────────────────────────────────
        high_20 = df["high"].rolling(20).max().iloc[-2]  # yesterday's 20-day high
        result["breakout"] = df["close"].iloc[-1] > high_20

        # ── Trend ─────────────────────────────────────
        result["trend"] = _determine_trend(result)

        # Convert numpy bools to Python bools for JSON serialization

        import math
        for key, val in result.items():
            if hasattr(val, 'item'):
                result[key] = val.item()
            if isinstance(result[key], float) and (math.isnan(result[key]) or math.isinf(result[key])):
                result[key] = 0.0

        return result


    except Exception as e:
        logger.error(f"Technical calculation error: {e}")
        return _empty_indicators()


def _rsi(series: pd.Series, period: int = 14) -> float:
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    return round(float(rsi.iloc[-1]), 2)


def _macd(series: pd.Series, fast=12, slow=26, signal=9):
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return float(macd_line.iloc[-1]), float(signal_line.iloc[-1]), float(histogram.iloc[-1])


def _ema(series: pd.Series, period: int) -> float:
    ema = series.ewm(span=period, adjust=False).mean()
    return float(ema.iloc[-1])


def _vwap(df: pd.DataFrame) -> float:
    """Simple VWAP calculation using last 20 candles."""
    df_sub = df.tail(20).copy()
    typical = (df_sub["high"] + df_sub["low"] + df_sub["close"]) / 3
    vwap = (typical * df_sub["volume"]).sum() / df_sub["volume"].sum()
    return round(float(vwap), 2)


def _determine_trend(indicators: dict) -> str:
    """
    Bull / Bear / Neutral based on combination of signals.
    """
    bull_signals = 0
    bear_signals = 0

    rsi = indicators.get("rsi", 50)
    if 50 < rsi < 70:
        bull_signals += 1
    elif rsi < 40:
        bear_signals += 1
    elif rsi > 75:
        bear_signals += 1  # overbought

    if indicators.get("macd_bullish"):
        bull_signals += 1
    else:
        bear_signals += 1

    if indicators.get("above_ema20"):
        bull_signals += 1
    else:
        bear_signals += 1

    if indicators.get("above_vwap"):
        bull_signals += 1
    else:
        bear_signals += 1

    if indicators.get("breakout"):
        bull_signals += 1

    if bull_signals >= 3:
        return "BULLISH"
    elif bear_signals >= 3:
        return "BEARISH"
    else:
        return "NEUTRAL"


def _empty_indicators() -> Dict[str, Any]:
    return {
        "rsi": 50.0,
        "macd": 0.0,
        "macd_signal": 0.0,
        "macd_histogram": 0.0,
        "macd_bullish": False,
        "ema_20": 0.0,
        "ema_50": 0.0,
        "above_ema20": False,
        "above_ema50": False,
        "vwap": 0.0,
        "above_vwap": False,
        "volume": 0,
        "avg_volume": 0,
        "volume_ratio": 1.0,
        "volume_spike": False,
        "breakout": False,
        "trend": "NEUTRAL",
    }
