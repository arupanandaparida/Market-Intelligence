"""
Market Trend Filter.
Fetches NIFTY, VIX, US markets, Crude to determine overall market mood.
Adjusts stock confidence scores based on market conditions.
"""
import logging
import httpx
from datetime import datetime
from typing import Dict

logger = logging.getLogger(__name__)


async def get_market_mood() -> Dict:
    """
    Returns overall market mood dict:
    {
        mood: BULLISH / BEARISH / NEUTRAL,
        score: 0-100,
        nifty: {...},
        vix: {...},
        crude: {...},
        us_markets: {...},
        confidence_adjustment: -20 to +10  (applied to all stock signals)
    }
    """
    try:
        import yfinance as yf

        results = {}

        # ── NIFTY 50 ──────────────────────────────────────
        try:
            nifty = yf.Ticker("^NSEI").history(period="2d")
            if not nifty.empty:
                c = float(nifty["Close"].iloc[-1])
                p = float(nifty["Close"].iloc[-2]) if len(nifty) > 1 else c
                chg = (c - p) / p * 100
                results["nifty"] = {"ltp": round(c, 2), "change_pct": round(chg, 2)}
            else:
                results["nifty"] = {"ltp": 0, "change_pct": 0}
        except Exception as e:
            logger.warning(f"NIFTY fetch failed: {e}")
            results["nifty"] = {"ltp": 0, "change_pct": 0}

        # ── INDIA VIX ─────────────────────────────────────
        try:
            vix = yf.Ticker("^INDIAVIX").history(period="2d")
            if not vix.empty:
                v = float(vix["Close"].iloc[-1])
                results["vix"] = {"value": round(v, 2)}
            else:
                results["vix"] = {"value": 15}
        except Exception as e:
            logger.warning(f"VIX fetch failed: {e}")
            results["vix"] = {"value": 15}

        # ── CRUDE OIL ─────────────────────────────────────
        try:
            crude = yf.Ticker("CL=F").history(period="2d")
            if not crude.empty:
                c = float(crude["Close"].iloc[-1])
                p = float(crude["Close"].iloc[-2]) if len(crude) > 1 else c
                chg = (c - p) / p * 100
                results["crude"] = {"ltp": round(c, 2), "change_pct": round(chg, 2)}
            else:
                results["crude"] = {"ltp": 0, "change_pct": 0}
        except Exception as e:
            logger.warning(f"Crude fetch failed: {e}")
            results["crude"] = {"ltp": 0, "change_pct": 0}

        # ── US MARKETS (S&P 500 Futures) ──────────────────
        try:
            sp = yf.Ticker("ES=F").history(period="2d")
            if not sp.empty:
                c = float(sp["Close"].iloc[-1])
                p = float(sp["Close"].iloc[-2]) if len(sp) > 1 else c
                chg = (c - p) / p * 100
                results["us_markets"] = {
                    "sp500": round(c, 2),
                    "change_pct": round(chg, 2)
                }
            else:
                results["us_markets"] = {"sp500": 0, "change_pct": 0}
        except Exception as e:
            logger.warning(f"US markets fetch failed: {e}")
            results["us_markets"] = {"sp500": 0, "change_pct": 0}

        # ── SGX NIFTY (approximate via NIFTY futures) ─────
        try:
            sgx = yf.Ticker("^NSEI").history(period="2d")
            if not sgx.empty:
                c = float(sgx["Close"].iloc[-1])
                p = float(sgx["Close"].iloc[-2]) if len(sgx) > 1 else c
                chg = (c - p) / p * 100
                results["sgx_nifty"] = {"ltp": round(c, 2), "change_pct": round(chg, 2)}
            else:
                results["sgx_nifty"] = {"ltp": 0, "change_pct": 0}
        except Exception:
            results["sgx_nifty"] = {"ltp": 0, "change_pct": 0}

        # ── MOOD CALCULATION ──────────────────────────────
        mood_score = 50  # neutral base
        reasons = []

        nifty_chg = results["nifty"].get("change_pct", 0)
        vix_val = results["vix"].get("value", 15)
        crude_chg = results["crude"].get("change_pct", 0)
        us_chg = results["us_markets"].get("change_pct", 0)

        # NIFTY contribution (±25)
        if nifty_chg > 1.0:
            mood_score += 25
            reasons.append(f"NIFTY strong +{nifty_chg:.1f}%")
        elif nifty_chg > 0.3:
            mood_score += 12
            reasons.append(f"NIFTY positive +{nifty_chg:.1f}%")
        elif nifty_chg < -1.0:
            mood_score -= 25
            reasons.append(f"NIFTY weak {nifty_chg:.1f}%")
        elif nifty_chg < -0.3:
            mood_score -= 12
            reasons.append(f"NIFTY slightly weak {nifty_chg:.1f}%")

        # VIX contribution (±20)
        if vix_val > 20:
            mood_score -= 20
            reasons.append(f"VIX high at {vix_val:.1f} — fear in market")
        elif vix_val > 15:
            mood_score -= 10
            reasons.append(f"VIX elevated at {vix_val:.1f}")
        elif vix_val < 12:
            mood_score += 20
            reasons.append(f"VIX low at {vix_val:.1f} — calm market")
        else:
            mood_score += 10
            reasons.append(f"VIX normal at {vix_val:.1f}")

        # US markets contribution (±15)
        if us_chg > 0.5:
            mood_score += 15
            reasons.append(f"US futures positive +{us_chg:.1f}%")
        elif us_chg < -0.5:
            mood_score -= 15
            reasons.append(f"US futures negative {us_chg:.1f}%")

        # Crude contribution (±10) — high crude = bad for India
        if crude_chg > 2.0:
            mood_score -= 10
            reasons.append(f"Crude oil rising sharply +{crude_chg:.1f}%")
        elif crude_chg < -2.0:
            mood_score += 10
            reasons.append(f"Crude oil falling {crude_chg:.1f}% — positive for India")

        mood_score = max(0, min(100, mood_score))

        if mood_score >= 60:
            mood = "BULLISH"
            adj = +10
        elif mood_score <= 35:
            mood = "BEARISH"
            adj = -20
        else:
            mood = "NEUTRAL"
            adj = 0

        results["market_mood"] = mood
        results["mood_score"] = mood_score
        results["mood_reasons"] = reasons
        results["confidence_adjustment"] = adj
        results["no_trade_zone"] = mood_score <= 25
        results["no_trade_reason"] = "Market extremely bearish — VIX high, NIFTY weak" if mood_score <= 25 else ""
        results["fetched_at"] = datetime.utcnow().isoformat()

        return results

    except Exception as e:
        logger.error(f"Market mood fetch failed: {e}")
        return _neutral_mood()


def _neutral_mood() -> Dict:
    return {
        "market_mood": "NEUTRAL",
        "mood_score": 50,
        "mood_reasons": ["Could not fetch market data"],
        "confidence_adjustment": 0,
        "no_trade_zone": False,
        "no_trade_reason": "",
        "nifty": {"ltp": 0, "change_pct": 0},
        "vix": {"value": 0},
        "crude": {"ltp": 0, "change_pct": 0},
        "us_markets": {"sp500": 0, "change_pct": 0},
        "sgx_nifty": {"ltp": 0, "change_pct": 0},
        "fetched_at": datetime.utcnow().isoformat(),
    }