"""
Signal Engine v2 — With Chasing Detection + Entry Quality Engine.

Key insight: A stock can be BULLISH but still be a BAD ENTRY.
The system now checks:
  - Has the move already happened? (chasing detection)
  - Is R:R still valid after the move?
  - Is the stock overextended from VWAP/EMA?
  - Is RSI in exhaustion zone?
"""
import logging
from dataclasses import dataclass, field
from typing import List

logger = logging.getLogger(__name__)


@dataclass
class SignalResult:
    action: str
    confidence: float
    reasons: List[str]
    rsi: float
    sentiment_score: float
    volume_spike: bool
    entry_quality: str = "NORMAL"   # FRESH / NORMAL / EXTENDED / OVEREXTENDED
    chasing_warning: str = ""       # Human readable warning if chasing detected


def generate_signal(
    quote: dict,
    technicals: dict,
    sentiment_label: str,
    sentiment_score: float,
    news_count: int,
    confidence_adjustment: float = 0,
    rr: dict = None,               # Risk/Reward dict from risk_reward_service
) -> SignalResult:

    score = 0
    reasons = []
    chasing_warning = ""

    rsi          = technicals.get("rsi", 50)
    change_pct   = quote.get("change_pct", 0)
    volume_spike = technicals.get("volume_spike", False)
    ltp          = quote.get("ltp", 0)
    vwap         = technicals.get("vwap", 0)
    ema20        = technicals.get("ema_20", 0)
    atr          = rr.get("atr", 0) if rr else 0

    # ── STEP 1: CHASING DETECTION (runs FIRST, can override everything) ──────
    entry_quality, chasing_penalty, chasing_warning = _detect_chasing(
        change_pct=change_pct,
        rsi=rsi,
        ltp=ltp,
        vwap=vwap,
        ema20=ema20,
        atr=atr,
        rr=rr,
    )

    # If overextended — apply heavy penalty immediately
    if chasing_penalty > 0:
        score -= chasing_penalty
        if chasing_warning:
            reasons.append(f"⚠️ {chasing_warning}")

    # ── STEP 2: TECHNICAL (50 pts) ───────────────────────────────────────────

    # RSI (15 pts)
    if 40 <= rsi <= 60:
        score += 7
        reasons.append(f"RSI neutral at {rsi:.1f}")
    elif 60 < rsi <= 70:
        score += 15
        reasons.append(f"RSI bullish at {rsi:.1f} (momentum zone)")
    elif rsi < 40:
        score -= 10
        reasons.append(f"RSI weak at {rsi:.1f} (oversold/bearish)")
    elif 70 < rsi <= 78:
        score += 3
        reasons.append(f"RSI elevated at {rsi:.1f} — momentum but stretched")
    elif rsi > 78:
        score -= 8
        reasons.append(f"RSI overbought {rsi:.1f} — avoid fresh entry, profit booking risk")


        if technicals.get("macd_bullish"):
            score += 10
            reasons.append("MACD histogram bullish (green)")
        else:
            # Reduce penalty if price is above both EMAs (price action overrides lagging MACD)
            if technicals.get("above_ema20") and technicals.get("above_ema50"):
                score -= 2
                reasons.append("MACD histogram bearish (red) — but price trend bullish")
            else:
                score -= 5
                reasons.append("MACD histogram bearish (red)")

    # EMA (10 pts)
    if technicals.get("above_ema20") and technicals.get("above_ema50"):
        score += 10
        reasons.append("Price above EMA20 & EMA50 (strong uptrend)")
    elif technicals.get("above_ema20"):
        score += 5
        reasons.append("Price above EMA20 (short term bullish)")
    else:
        score -= 5
        reasons.append("Price below EMA20 (downtrend)")

    # Volume (10 pts)
    vol_ratio = technicals.get("volume_ratio", 1.0)
    if volume_spike:
        score += 10
        reasons.append(f"Volume spike {vol_ratio:.1f}x average — institutional interest")
    else:
        reasons.append(f"Volume normal ({vol_ratio:.1f}x average)")

    # Breakout (5 pts)
    if technicals.get("breakout"):
        score += 5
        reasons.append("20-day high breakout detected")

    # ── STEP 3: SENTIMENT (30 pts) ───────────────────────────────────────────

    if sentiment_score > 0.5:
        score += 20
        reasons.append(f"Very positive news sentiment ({sentiment_score:+.2f})")
    elif sentiment_score > 0.2:
        score += 12
        reasons.append(f"Positive news sentiment ({sentiment_score:+.2f})")
    elif sentiment_score > 0.0:
        score += 5
        reasons.append(f"Slightly positive sentiment ({sentiment_score:+.2f})")
    elif sentiment_score < -0.5:
        score -= 20
        reasons.append(f"Very negative news sentiment ({sentiment_score:+.2f})")
    elif sentiment_score < -0.2:
        score -= 12
        reasons.append(f"Negative news sentiment ({sentiment_score:+.2f})")
    elif sentiment_score < 0.0:
        score -= 5
        reasons.append(f"Slightly negative sentiment ({sentiment_score:+.2f})")
    else:
        reasons.append("Neutral news sentiment")

    if news_count >= 5:
        score += 10
        reasons.append(f"{news_count} recent news articles — high visibility")
    elif news_count >= 2:
        score += 5
        reasons.append(f"{news_count} recent news articles")
    else:
        reasons.append("Low news coverage")

    # ── STEP 4: PRICE ACTION (20 pts) ────────────────────────────────────────

    # Change % — but only reward moderate moves, not huge ones (already chasing)
    if 0.5 < change_pct <= 3.0:
        score += 8
        reasons.append(f"Healthy positive move today (+{change_pct:.1f}%)")
    elif change_pct > 3.0:
        # Already big move — don't reward it
        reasons.append(f"Large move already happened today (+{change_pct:.1f}%) — late entry risk")
    elif change_pct < -2.0:
        score -= 10
        reasons.append(f"Strong negative move today ({change_pct:.1f}%)")
    elif change_pct < -0.5:
        score -= 5
        reasons.append(f"Negative move today ({change_pct:.1f}%)")

    if technicals.get("above_vwap"):
        score += 10
        reasons.append("Price above VWAP (intraday bullish)")
    else:
        score -= 5
        reasons.append("Price below VWAP (intraday bearish)")

    # ── STEP 5: R:R VALIDATION ───────────────────────────────────────────────
    # ── STEP 5: R:R INFO ONLY (displayed but not scored) ─────────────────────
        if rr and rr.get("valid"):
            rr_ratio = rr.get("rr_ratio", 0)
            reasons.append(f"R:R ratio 1:{rr_ratio} — Entry ₹{rr.get('entry',0):,.0f} → Target ₹{rr.get('target',0):,.0f}")

        # ── STEP 6: MARKET MOOD ADJUSTMENT ───────────────────────────────────────
        if confidence_adjustment != 0:
            score += confidence_adjustment
            if confidence_adjustment > 0:
                reasons.append(f"Market bullish — confidence boosted (+{confidence_adjustment:.0f})")
            else:
                reasons.append(f"Market bearish — confidence reduced ({confidence_adjustment:.0f})")

    # ── NORMALIZE 0–100 ──────────────────────────────────────────────────────
    normalized = max(0, min(100, (score + 65) * 100 / 165))
    confidence = round(normalized, 1)

    # ── DETERMINE ACTION ─────────────────────────────────────────────────────
    # Special overextended override — even if technically bullish
    # ── DETERMINE ACTION ─────────────────────────────────────────────────────
    if entry_quality == "OVEREXTENDED":
        confidence = min(confidence, 65)
        action = "WATCHLIST" if confidence >= 55 else "AVOID"
    elif entry_quality == "EXTENDED":
        confidence = min(confidence, 69)
        action = "WATCHLIST" if confidence >= 60 else "AVOID"
    elif confidence >= 75:
        action = "BUY"
    elif confidence >= 60:
        action = "WATCHLIST"
    elif confidence >= 45:
        action = "AVOID"
    else:
        action = "SELL"

    return SignalResult(
        action=action,
        confidence=confidence,
        reasons=reasons,
        rsi=rsi,
        sentiment_score=sentiment_score,
        volume_spike=volume_spike,
        entry_quality=entry_quality,
        chasing_warning=chasing_warning,
    )


# ── CHASING DETECTION ENGINE ─────────────────────────────────────────────────

def _detect_chasing(
    change_pct: float,
    rsi: float,
    ltp: float,
    vwap: float,
    ema20: float,
    atr: float,
    rr: dict,
) -> tuple:
    penalty = 0
    warnings = []
    flags = 0

    # ── Flag 1: Intraday move — ATR-aware threshold ───────────
    # High ATR stocks (volatile) can move more without being "chasing"
    base_threshold = 2.0
    if atr and atr > 0 and ltp > 0:
        atr_pct = (atr / ltp) * 100
        if atr_pct > 3.0:
            base_threshold = 4.5   # volatile stock like DIXON, SOLARINDS
        elif atr_pct > 2.0:
            base_threshold = 3.0   # medium volatility

    if change_pct > base_threshold * 2.5:
        penalty += 30
        flags += 3
        warnings.append(f"Stock already up +{change_pct:.1f}% today — very late entry")
    elif change_pct > base_threshold * 1.75:
        penalty += 20
        flags += 2
        warnings.append(f"Stock already up +{change_pct:.1f}% today — high chasing risk")
    elif change_pct > base_threshold:
        penalty += 8
        flags += 1
        warnings.append(f"Stock up +{change_pct:.1f}% today — monitor for pullback")

    # ── Flag 2: Distance from VWAP — relaxed thresholds ──────
    # Daily OHLC-based VWAP is approximate, so use wider bands
    if vwap and vwap > 0 and ltp > 0:
        vwap_dist = ((ltp - vwap) / vwap) * 100
        if vwap_dist > 8.0:
            penalty += 20
            flags += 2
            warnings.append(f"Price {vwap_dist:.1f}% above VWAP — dangerously extended")
        elif vwap_dist > 5.0:
            penalty += 10
            flags += 1
            warnings.append(f"Price {vwap_dist:.1f}% above VWAP — stretched, wait for pullback")

    # ── Flag 3: Distance from EMA20 ──────────────────────────
    if ema20 and ema20 > 0 and ltp > 0:
        ema_dist = ((ltp - ema20) / ema20) * 100
        if ema_dist > 8.0:
            penalty += 15
            flags += 2
            warnings.append(f"Price {ema_dist:.1f}% above EMA20 — momentum overheated")
        elif ema_dist > 5.0:
            penalty += 8
            flags += 1
            warnings.append(f"Price {ema_dist:.1f}% above EMA20 — stretched from mean")

    # ── Flag 4: ATR-based extension ──────────────────────────
    if atr and atr > 0 and change_pct > 0 and ltp > 0:
        intraday_pts = ltp * change_pct / 100
        atr_multiple = intraday_pts / atr
        if atr_multiple > 2.5:
            penalty += 20
            flags += 2
            warnings.append(f"Move is {atr_multiple:.1f}x ATR — extremely overextended")
        elif atr_multiple > 2.0:
            penalty += 10
            flags += 1
            warnings.append(f"Move is {atr_multiple:.1f}x ATR — extended beyond normal range")

    # ── Flag 5: R:R too weak ─────────────────────────────────
    if rr and rr.get("valid") and rr.get("rr_ratio", 0) < 1.2:
        penalty += 15
        flags += 1
        warnings.append(f"R:R only 1:{rr.get('rr_ratio',0):.1f} — reward doesn't justify risk")

    # ── Determine entry quality ───────────────────────────────
    if flags >= 4:
        quality = "OVEREXTENDED"
    elif flags >= 2:
        quality = "EXTENDED"
    elif flags == 1:
        quality = "NORMAL"
    else:
        quality = "FRESH"

    top_warning = warnings[0] if warnings else ""
    return quality, min(penalty, 40), top_warning