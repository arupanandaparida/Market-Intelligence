"""
AI Stock Intelligence Platform — FastAPI Main App (v2)
"""
import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from backend.database import init_db, AsyncSessionLocal
from backend.models import Stock
from backend.routers.stocks import router as stocks_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler(timezone="Asia/Kolkata")


async def auto_refresh_all():
    """Refresh all active stocks — runs every 30 mins."""
    from backend.services.kite_service import kite_service
    from backend.services.news_service import fetch_news_for_stock
    from backend.services.sentiment_service import analyze_sentiment, aggregate_sentiment
    from backend.services.technical_service import calculate_indicators
    from backend.services.signal_engine import generate_signal
    from backend.services.risk_reward_service import calculate_risk_reward
    from backend.services.market_mood_service import get_market_mood
    from backend.services.telegram_service import send_signal_alert, send_no_trade_alert
    from backend.models import StockPrice, NewsItem, Signal
    import json, math

    def safe(v, default=0):
        if v is None: return default
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)): return default
        return v

    logger.info("⏰ Auto-refresh started...")

    # Get market mood once for all stocks
    mood = await get_market_mood()
    confidence_adj = mood.get("confidence_adjustment", 0)

    if mood.get("no_trade_zone"):
        await send_no_trade_alert(mood.get("no_trade_reason", "Market conditions poor"))

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Stock).where(Stock.is_active == True))
        stocks = result.scalars().all()

        for stock in stocks:
            try:
                quote      = kite_service.get_quote(stock.symbol)
                hist_df    = kite_service.get_historical(stock.symbol, days=60)
                technicals = calculate_indicators(hist_df)
                news_items = await fetch_news_for_stock(stock.symbol)
                sentiments = [analyze_sentiment(f"{n['title']} {n['summary']}") for n in news_items]
                label, score = aggregate_sentiment(sentiments)
                sig = generate_signal(quote, technicals, label, score,
                                      len(news_items), confidence_adj)
                rr  = calculate_risk_reward(hist_df, quote.get("ltp", 0), sig.action)

                db.add(StockPrice(
                    stock_id=stock.id,
                    open=safe(quote["open"]),   high=safe(quote["high"]),
                    low=safe(quote["low"]),     close=safe(quote["close"]),
                    volume=safe(quote["volume"]), ltp=safe(quote["ltp"]),
                    change_pct=safe(quote["change_pct"]),
                    rsi=safe(technicals["rsi"]), macd=safe(technicals["macd"]),
                    vwap=safe(technicals["vwap"]),
                    volume_spike=bool(technicals["volume_spike"]),
                ))
                db.add(Signal(
                    stock_id=stock.id, action=sig.action,
                    confidence=safe(sig.confidence),
                    reasons=json.dumps(sig.reasons),
                    rsi=safe(sig.rsi), sentiment_score=safe(sig.sentiment_score),
                    volume_spike=bool(sig.volume_spike),
                ))
                await db.commit()
                logger.info(f"  ✓ {stock.symbol}: {sig.action} ({sig.confidence:.0f}%)")

                # Telegram alert for strong BUY
                if sig.action == "BUY" and sig.confidence >= 65:
                    await send_signal_alert(stock.symbol, sig.action,
                                            sig.confidence, sig.reasons, rr)

            except Exception as e:
                logger.error(f"  ✗ {stock.symbol}: {e}")

    logger.info("✅ Auto-refresh complete.")


async def premarket_scan_job():
    """Pre-market scan at 8:00, 8:30, 9:00 AM."""
    from backend.services.premarket_service import run_premarket_scan
    from backend.services.telegram_service import send_premarket_report

    logger.info("🌅 Pre-market scan running...")
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Stock).where(Stock.is_active == True))
        stocks = result.scalars().all()

    data = await run_premarket_scan(stocks)
    await send_premarket_report(data)
    logger.info(f"✅ Pre-market scan done. Mood: {data.get('market_mood')}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    logger.info("✅ Database initialized.")

    # Every 30 mins refresh
    scheduler.add_job(auto_refresh_all, "interval", minutes=30, id="auto_refresh")

    # Pre-market at 8:00, 8:30, 9:00 AM IST
    scheduler.add_job(premarket_scan_job, CronTrigger(hour=8,  minute=0,  timezone="Asia/Kolkata"), id="premarket_800")
    scheduler.add_job(premarket_scan_job, CronTrigger(hour=8,  minute=30, timezone="Asia/Kolkata"), id="premarket_830")
    scheduler.add_job(premarket_scan_job, CronTrigger(hour=9,  minute=0,  timezone="Asia/Kolkata"), id="premarket_900")

    scheduler.start()
    logger.info("✅ Scheduler started.")

    # Startup refresh — runs immediately in background
    asyncio.create_task(auto_refresh_all())
    logger.info("🔄 Startup refresh triggered.")

    yield
    scheduler.shutdown()


app = FastAPI(
    title="AI Stock Intelligence Platform v2",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(stocks_router)


@app.get("/")
async def root():
    return {"app": "AI Stock Intelligence Platform", "version": "2.0.0", "docs": "/docs"}

@app.get("/health")
async def health():
    return {"status": "ok"}