"""
Stock router — updated with Risk/Reward, Market Mood, Signal History, Pre-market.
"""
import json
import math
import logging
from typing import List
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database import get_db
from backend.models import Stock, StockPrice, NewsItem, Signal
from backend.services.kite_service import kite_service
from backend.services.news_service import fetch_news_for_stock
from backend.services.sentiment_service import analyze_sentiment, aggregate_sentiment
from backend.services.technical_service import calculate_indicators
from backend.services.signal_engine import generate_signal
from backend.services.risk_reward_service import calculate_risk_reward
from backend.services.market_mood_service import get_market_mood
from backend.services.history_service import get_signal_history, get_overall_accuracy, get_all_accuracy
from backend.services.telegram_service import send_signal_alert, send_no_trade_alert

router = APIRouter(prefix="/api/stocks", tags=["stocks"])
logger = logging.getLogger(__name__)


# ─── Schemas ────────────────────────────────────────────────────
class AddStockRequest(BaseModel):
    symbol: str
    name: str = ""
    sector: str = ""

class StockOut(BaseModel):
    id: int
    symbol: str
    name: str
    sector: str
    is_active: bool


def safe(v, default=0):
    if v is None: return default
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)): return default
    return v


# ─── Endpoints ──────────────────────────────────────────────────

@router.get("/", response_model=List[StockOut])
async def list_stocks(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Stock).where(Stock.is_active == True))
    return result.scalars().all()


@router.post("/", response_model=StockOut)
async def add_stock(req: AddStockRequest, db: AsyncSession = Depends(get_db)):
    symbol = req.symbol.upper().strip()
    existing = await db.execute(select(Stock).where(Stock.symbol == symbol))
    stock = existing.scalar_one_or_none()
    if stock:
        if stock.is_active:
            raise HTTPException(400, f"{symbol} already tracked.")
        stock.is_active = True
        await db.commit()
        await db.refresh(stock)
        return stock
    stock = Stock(symbol=symbol, name=req.name, sector=req.sector)
    db.add(stock)
    await db.commit()
    await db.refresh(stock)
    return stock


@router.delete("/{symbol}")
async def remove_stock(symbol: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Stock).where(Stock.symbol == symbol.upper()))
    stock = result.scalar_one_or_none()
    if not stock:
        raise HTTPException(404, "Stock not found.")
    stock.is_active = False
    await db.commit()
    return {"message": f"{symbol} removed."}


@router.post("/{symbol}/refresh")
async def refresh_stock(symbol: str, db: AsyncSession = Depends(get_db)):
    symbol = symbol.upper()
    result = await db.execute(select(Stock).where(Stock.symbol == symbol))
    stock = result.scalar_one_or_none()
    if not stock:
        raise HTTPException(404, "Stock not tracked.")

    # 1. Market mood
    mood = await get_market_mood()
    confidence_adj = mood.get("confidence_adjustment", 0)

    # 2. Quote + historical
    quote    = kite_service.get_quote(symbol)
    hist_df  = kite_service.get_historical(symbol, days=60)
    technicals = calculate_indicators(hist_df)

    # 3. News + sentiment
    news_items = await fetch_news_for_stock(symbol)
    sentiments = [analyze_sentiment(f"{n['title']} {n['summary']}") for n in news_items]
    overall_label, overall_score = aggregate_sentiment(sentiments)

    # 4. Calculate R:R first (needed for chasing detection)
    preliminary_rr = calculate_risk_reward(hist_df, quote.get("ltp", 0), "BUY")

    # 5. Signal — passes rr for chasing detection
    sig = generate_signal(
        quote=quote,
        technicals=technicals,
        sentiment_label=overall_label,
        sentiment_score=overall_score,
        news_count=len(news_items),
        confidence_adjustment=confidence_adj,
        rr=preliminary_rr,
    )

    # 6. Final R:R using actual action
    rr = calculate_risk_reward(hist_df, quote.get("ltp", 0), sig.action)

    # 6. Save to DB
    price_record = StockPrice(
        stock_id=stock.id,
        open=safe(quote["open"]), high=safe(quote["high"]),
        low=safe(quote["low"]),   close=safe(quote["close"]),
        volume=safe(quote["volume"]), ltp=safe(quote["ltp"]),
        change_pct=safe(quote["change_pct"]),
        rsi=safe(technicals["rsi"]), macd=safe(technicals["macd"]),
        vwap=safe(technicals["vwap"]),
        volume_spike=bool(technicals["volume_spike"]),
    )
    db.add(price_record)

    for n in news_items:
        sent, score = analyze_sentiment(f"{n['title']} {n['summary']}")
        db.add(NewsItem(
            stock_id=stock.id, title=n["title"], summary=n["summary"],
            source=n["source"], url=n["url"], sentiment=sent,
            sentiment_score=score, published_at=n["published_at"],
        ))

    signal_record = Signal(
        stock_id=stock.id, action=sig.action,
        confidence=safe(sig.confidence),
        reasons=json.dumps(sig.reasons),
        rsi=safe(sig.rsi), sentiment_score=safe(sig.sentiment_score),
        volume_spike=bool(sig.volume_spike),
    )
    db.add(signal_record)
    await db.commit()

    # 7. Telegram alert for BUY/WATCHLIST signals
    if sig.action in ("BUY", "WATCHLIST") and sig.confidence >= 60:
        await send_signal_alert(
            symbol, sig.action, sig.confidence, sig.reasons, rr,
            entry_quality=sig.entry_quality,
            chasing_warning=sig.chasing_warning,
        )
    if mood.get("no_trade_zone") and mood.get("no_trade_reason"):
        await send_no_trade_alert(mood["no_trade_reason"])

    return {
        "symbol": symbol,
        "quote": quote,
        "technicals": technicals,
        "sentiment": {"label": overall_label, "score": overall_score},
        "news_count": len(news_items),
        "market_mood": mood.get("market_mood"),
        "signal": {
            "action":     sig.action,
            "confidence": sig.confidence,
            "reasons":    sig.reasons,
        },
        "risk_reward": rr,
    }


@router.get("/{symbol}/dashboard")
async def get_dashboard(symbol: str, db: AsyncSession = Depends(get_db)):
    symbol = symbol.upper()
    result = await db.execute(select(Stock).where(Stock.symbol == symbol))
    stock = result.scalar_one_or_none()
    if not stock:
        raise HTTPException(404, "Stock not tracked.")

    price_result = await db.execute(
        select(StockPrice).where(StockPrice.stock_id == stock.id)
        .order_by(desc(StockPrice.recorded_at)).limit(1)
    )
    price = price_result.scalar_one_or_none()

    sig_result = await db.execute(
        select(Signal).where(Signal.stock_id == stock.id)
        .order_by(desc(Signal.generated_at)).limit(1)
    )
    signal = sig_result.scalar_one_or_none()

    news_result = await db.execute(
        select(NewsItem).where(NewsItem.stock_id == stock.id)
        .order_by(desc(NewsItem.published_at)).limit(5)
    )
    news = news_result.scalars().all()

    # Signal history + accuracy
    history  = await get_signal_history(stock.id, days=30)
    accuracy = await get_overall_accuracy(stock.id)

    # Risk/Reward from latest price
    ltp = safe(price.ltp if price else 0)
    action = signal.action if signal else "AVOID"
    hist_df = kite_service.get_historical(symbol, days=60)
    rr = calculate_risk_reward(hist_df, ltp, action)

    return {
        "stock": {"symbol": stock.symbol, "name": stock.name, "sector": stock.sector},
        "price": {
            "ltp":          safe(price.ltp if price else 0),
            "change_pct":   safe(price.change_pct if price else 0),
            "rsi":          safe(price.rsi if price else 0),
            "vwap":         safe(price.vwap if price else 0),
            "volume_spike": bool(price.volume_spike) if price else False,
            "recorded_at":  price.recorded_at.isoformat() if price else None,
        },
        "signal": {
            "action":       signal.action if signal else "UNKNOWN",
            "confidence":   safe(signal.confidence if signal else 0),
            "reasons":      json.loads(signal.reasons) if signal else [],
            "generated_at": signal.generated_at.isoformat() if signal else None,
        },
        "risk_reward": rr,
        "news": [
            {
                "title":        n.title,
                "source":       n.source,
                "url":          n.url,
                "sentiment":    n.sentiment,
                "score":        safe(n.sentiment_score),
                "published_at": n.published_at.isoformat(),
            }
            for n in news
        ],
        "history":  history[:10],
        "accuracy": accuracy,
    }


@router.get("/all/overview")
async def all_stocks_overview(db: AsyncSession = Depends(get_db)):
    stocks_result = await db.execute(select(Stock).where(Stock.is_active == True))
    stocks = stocks_result.scalars().all()
    overview = []
    for stock in stocks:
        price_result = await db.execute(
            select(StockPrice).where(StockPrice.stock_id == stock.id)
            .order_by(desc(StockPrice.recorded_at)).limit(1)
        )
        price = price_result.scalar_one_or_none()
        sig_result = await db.execute(
            select(Signal).where(Signal.stock_id == stock.id)
            .order_by(desc(Signal.generated_at)).limit(1)
        )
        sig = sig_result.scalar_one_or_none()
        overview.append({
            "symbol":       stock.symbol,
            "name":         stock.name,
            "sector":       stock.sector,
            "ltp":          safe(price.ltp if price else 0),
            "change_pct":   safe(price.change_pct if price else 0),
            "rsi":          safe(price.rsi if price else 0),
            "volume_spike": bool(price.volume_spike) if price else False,
            "action":       sig.action if sig else "—",
            "confidence":   safe(sig.confidence if sig else 0),
            "last_updated": price.recorded_at.isoformat() if price else None,
        })
    return overview


@router.get("/market/mood")
async def market_mood():
    """Get current market mood + global cues."""
    return await get_market_mood()


@router.get("/market/premarket")
async def premarket_scan(db: AsyncSession = Depends(get_db)):
    """Run pre-market scan."""
    from backend.services.premarket_service import run_premarket_scan
    stocks_result = await db.execute(select(Stock).where(Stock.is_active == True))
    stocks = stocks_result.scalars().all()
    return await run_premarket_scan(stocks)


@router.get("/market/accuracy")
async def all_accuracy():
    """Get signal accuracy across all stocks."""
    return await get_all_accuracy()


@router.get("/{symbol}/history")
async def stock_history(symbol: str, db: AsyncSession = Depends(get_db)):
    symbol = symbol.upper()
    result = await db.execute(select(Stock).where(Stock.symbol == symbol))
    stock = result.scalar_one_or_none()
    if not stock:
        raise HTTPException(404, "Stock not tracked.")
    history  = await get_signal_history(stock.id, days=30)
    accuracy = await get_overall_accuracy(stock.id)
    return {"symbol": symbol, "history": history, "accuracy": accuracy}