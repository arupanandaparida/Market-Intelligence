"""
Pre-Market Scanner.
Runs at 8:00, 8:30, 9:00 AM.
Fetches global cues + ranks stocks for the day.
"""
import logging
from datetime import datetime
from typing import Dict, List

logger = logging.getLogger(__name__)


async def run_premarket_scan(db_stocks: list) -> Dict:
    """
    Full pre-market scan:
    1. Global cues (US, SGX, Crude, Dollar, VIX)
    2. Gap up/down detection
    3. Top stocks to watch
    4. Market mood
    """
    from backend.services.market_mood_service import get_market_mood
    from backend.services.kite_service import kite_service

    logger.info("🌅 Running pre-market scan...")

    # 1. Market mood + global cues
    mood = await get_market_mood()

    # 2. Gap analysis for each stock
    gap_stocks = []
    for stock in db_stocks:
        try:
            quote = kite_service.get_quote(stock.symbol)
            ltp   = quote.get("ltp", 0)
            prev_close = quote.get("close", 0)

            if ltp > 0 and prev_close > 0:
                gap_pct = ((ltp - prev_close) / prev_close) * 100
                gap_stocks.append({
                    "symbol":    stock.symbol,
                    "ltp":       ltp,
                    "prev_close": prev_close,
                    "gap_pct":   round(gap_pct, 2),
                    "gap_type":  "GAP UP" if gap_pct > 0.5 else "GAP DOWN" if gap_pct < -0.5 else "FLAT",
                })
        except Exception as e:
            logger.warning(f"Gap scan failed for {stock.symbol}: {e}")

    # 3. Sort — gap ups first, then gap downs
    gap_up   = sorted([s for s in gap_stocks if s["gap_pct"] > 0.5],
                      key=lambda x: x["gap_pct"], reverse=True)
    gap_down = sorted([s for s in gap_stocks if s["gap_pct"] < -0.5],
                      key=lambda x: x["gap_pct"])

    # 4. Top stocks from DB signals
    top_stocks = await _get_top_signals(db_stocks)

    # 5. Market summary text
    nifty_chg = mood.get("nifty", {}).get("change_pct", 0)
    vix_val   = mood.get("vix",   {}).get("value",      0)
    summary   = _build_summary(mood, gap_up, gap_down)

    result = {
        "scan_time":    datetime.now().strftime("%H:%M"),
        "market_mood":  mood.get("market_mood", "NEUTRAL"),
        "mood_score":   mood.get("mood_score", 50),
        "mood_reasons": mood.get("mood_reasons", []),
        "no_trade_zone":mood.get("no_trade_zone", False),
        "nifty":        mood.get("nifty", {}),
        "sgx_nifty":    mood.get("sgx_nifty", {}),
        "vix":          mood.get("vix", {}),
        "crude":        mood.get("crude", {}),
        "us_markets":   mood.get("us_markets", {}),
        "gap_up":       gap_up[:5],
        "gap_down":     gap_down[:5],
        "top_stocks":   top_stocks[:5],
        "summary":      summary,
    }

    logger.info(f"✅ Pre-market scan done. Mood: {result['market_mood']}")
    return result


async def _get_top_signals(db_stocks: list) -> List[Dict]:
    """Get latest signals for all stocks, sorted by confidence."""
    from backend.database import AsyncSessionLocal
    from backend.models import Signal
    from sqlalchemy import select, desc

    top = []
    async with AsyncSessionLocal() as db:
        for stock in db_stocks:
            try:
                result = await db.execute(
                    select(Signal)
                    .where(Signal.stock_id == stock.id)
                    .order_by(desc(Signal.generated_at))
                    .limit(1)
                )
                sig = result.scalar_one_or_none()
                if sig and sig.action in ("BUY", "WATCHLIST"):
                    top.append({
                        "symbol":     stock.symbol,
                        "action":     sig.action,
                        "confidence": sig.confidence,
                    })
            except Exception:
                pass

    return sorted(top, key=lambda x: x["confidence"], reverse=True)


def _build_summary(mood: Dict, gap_up: list, gap_down: list) -> str:
    market_mood = mood.get("market_mood", "NEUTRAL")
    nifty_chg   = mood.get("nifty", {}).get("change_pct", 0)
    vix_val     = mood.get("vix",   {}).get("value", 0)

    lines = []

    if market_mood == "BULLISH":
        lines.append("✅ Market looks positive today.")
    elif market_mood == "BEARISH":
        lines.append("⚠️ Market looks weak today. Be cautious.")
    else:
        lines.append("🟡 Market is mixed. Trade selectively.")

    if gap_up:
        syms = ", ".join(s["symbol"] for s in gap_up[:3])
        lines.append(f"Gap up stocks: {syms}")
    if gap_down:
        syms = ", ".join(s["symbol"] for s in gap_down[:3])
        lines.append(f"Gap down stocks: {syms}")
    if vix_val > 20:
        lines.append(f"⚠️ VIX is high ({vix_val:.1f}) — expect volatility.")

    return " | ".join(lines)