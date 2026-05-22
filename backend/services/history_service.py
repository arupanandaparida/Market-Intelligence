"""
Signal History & Accuracy Tracker.
Compares past signals with actual price movement to compute accuracy.
"""
import logging
from datetime import datetime, timedelta
from typing import List, Dict

logger = logging.getLogger(__name__)


async def get_signal_history(stock_id: int, days: int = 30) -> List[Dict]:
    """Get signal history for a stock with outcome tracking."""
    from backend.database import AsyncSessionLocal
    from backend.models import Signal, StockPrice
    from sqlalchemy import select, desc

    history = []
    async with AsyncSessionLocal() as db:
        # Get signals from last N days
        since = datetime.utcnow() - timedelta(days=days)
        result = await db.execute(
            select(Signal)
            .where(Signal.stock_id == stock_id)
            .where(Signal.generated_at >= since)
            .order_by(desc(Signal.generated_at))
            .limit(20)
        )
        signals = result.scalars().all()

        for sig in signals:
            # Find price at signal time
            price_at_signal = await db.execute(
                select(StockPrice)
                .where(StockPrice.stock_id == stock_id)
                .where(StockPrice.recorded_at <= sig.generated_at)
                .order_by(desc(StockPrice.recorded_at))
                .limit(1)
            )
            p_then = price_at_signal.scalar_one_or_none()

            # Find price 1 day after signal
            price_next = await db.execute(
                select(StockPrice)
                .where(StockPrice.stock_id == stock_id)
                .where(StockPrice.recorded_at >= sig.generated_at + timedelta(hours=6))
                .order_by(StockPrice.recorded_at)
                .limit(1)
            )
            p_next = price_next.scalar_one_or_none()

            entry_price  = p_then.ltp  if p_then  else None
            exit_price   = p_next.ltp  if p_next  else None

            outcome = None
            pnl_pct = None

            if entry_price and exit_price and entry_price > 0:
                pnl_pct = round((exit_price - entry_price) / entry_price * 100, 2)
                if sig.action == "BUY":
                    outcome = "WIN" if pnl_pct > 0.3 else "LOSS" if pnl_pct < -0.3 else "NEUTRAL"
                elif sig.action == "SELL":
                    outcome = "WIN" if pnl_pct < -0.3 else "LOSS" if pnl_pct > 0.3 else "NEUTRAL"
                else:
                    outcome = "NEUTRAL"

            import json
            history.append({
                "date":         sig.generated_at.strftime("%d %b %H:%M"),
                "action":       sig.action,
                "confidence":   sig.confidence,
                "entry_price":  round(entry_price, 2) if entry_price else None,
                "exit_price":   round(exit_price,  2) if exit_price  else None,
                "pnl_pct":      pnl_pct,
                "outcome":      outcome,
                "reasons":      json.loads(sig.reasons) if sig.reasons else [],
            })

    return history


async def get_overall_accuracy(stock_id: int) -> Dict:
    """Compute win rate for a stock's signals."""
    history = await get_signal_history(stock_id, days=30)

    completed = [h for h in history if h["outcome"] in ("WIN", "LOSS")]
    if not completed:
        return {"accuracy": None, "total": len(history), "wins": 0, "losses": 0}

    wins   = sum(1 for h in completed if h["outcome"] == "WIN")
    losses = sum(1 for h in completed if h["outcome"] == "LOSS")
    accuracy = round(wins / len(completed) * 100, 1)

    avg_pnl = sum(h["pnl_pct"] for h in completed if h["pnl_pct"]) / len(completed)

    return {
        "accuracy": accuracy,
        "total":    len(history),
        "wins":     wins,
        "losses":   losses,
        "avg_pnl":  round(avg_pnl, 2),
    }


async def get_all_accuracy() -> Dict:
    """Get accuracy stats across all stocks."""
    from backend.database import AsyncSessionLocal
    from backend.models import Stock
    from sqlalchemy import select

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Stock).where(Stock.is_active == True))
        stocks = result.scalars().all()

    all_stats = []
    for stock in stocks:
        acc = await get_overall_accuracy(stock.id)
        if acc["accuracy"] is not None:
            all_stats.append({
                "symbol":   stock.symbol,
                **acc,
            })

    overall_wins   = sum(s["wins"]   for s in all_stats)
    overall_total  = sum(s["total"]  for s in all_stats)
    overall_acc    = round(overall_wins / overall_total * 100, 1) if overall_total > 0 else None

    return {
        "overall_accuracy": overall_acc,
        "stocks": all_stats,
    }