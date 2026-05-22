"""
Telegram Alert Service.
Sends BUY/SELL/NO-TRADE alerts to your Telegram.
"""
import httpx
import logging

logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = "8893393576:AAFO9a6U2XMWokU9aI51_-KcgZtUmgAwhBU"
TELEGRAM_CHAT_ID = "1823504690"
BASE_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"


async def send_message(text: str) -> bool:
    """Send a plain text message to Telegram."""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{BASE_URL}/sendMessage",
                json={
                    "chat_id": TELEGRAM_CHAT_ID,
                    "text": text,
                    "parse_mode": "HTML",
                },
                timeout=10,
            )
            if resp.status_code == 200:
                return True
            logger.error(f"Telegram error: {resp.text}")
    except Exception as e:
        logger.error(f"Telegram send failed: {e}")
    return False


async def send_signal_alert(symbol: str, action: str, confidence: float,
                             reasons: list, rr: dict = None,
                             entry_quality: str = "NORMAL",
                             chasing_warning: str = ""):
    """Send a formatted signal alert with entry quality info."""
    emoji = {"BUY": "🟢", "SELL": "🔴", "AVOID": "🟡", "WATCHLIST": "🔵"}.get(action, "⚪")

    quality_label = {
        "FRESH":        "✅ Fresh Entry",
        "NORMAL":       "🟡 Normal Entry",
        "EXTENDED":     "⚠️ Extended — Wait Pullback",
        "OVEREXTENDED": "🚫 Overextended — Avoid Chasing",
    }.get(entry_quality, "")

    lines = [
        f"{emoji} <b>{action} — {symbol}</b>",
        f"📊 Confidence: <b>{confidence:.1f}%</b>",
        f"📍 Entry: <b>{quality_label}</b>",
    ]

    if chasing_warning:
        lines.append(f"⚠️ {chasing_warning}")

    lines.append("")

    if rr and rr.get("valid"):
        lines += [
            f"💰 Entry:  ₹{rr.get('entry', 0):,.2f}",
            f"🛡️ SL:     ₹{rr.get('sl', 0):,.2f}  (-{rr.get('sl_pct', 0):.1f}%)",
            f"🎯 Target: ₹{rr.get('target', 0):,.2f}  (+{rr.get('target_pct', 0):.1f}%)",
            f"⚖️ R:R     1:{rr.get('rr_ratio', 0):.1f}",
            "",
        ]

    lines.append("📋 <b>Reasons:</b>")
    for r in reasons[:5]:
        lines.append(f"  • {r}")

    await send_message("\n".join(lines))


async def send_no_trade_alert(reason: str):
    """Send NO TRADE ZONE alert."""
    msg = (
        "🚫 <b>NO TRADE ZONE</b>\n\n"
        f"Market conditions unfavorable today.\n"
        f"Reason: {reason}\n\n"
        "⚠️ Avoid new positions. Wait for clearer setup."
    )
    await send_message(msg)


async def send_premarket_report(data: dict):
    """Send pre-market scanner report."""
    nifty = data.get("nifty", {})
    sgx = data.get("sgx_nifty", {})
    us = data.get("us_markets", {})
    vix = data.get("vix", {})
    crude = data.get("crude", {})
    top_stocks = data.get("top_stocks", [])
    market_mood = data.get("market_mood", "NEUTRAL")

    mood_emoji = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"}.get(market_mood, "🟡")

    lines = [
        f"🌅 <b>PRE-MARKET REPORT</b>",
        f"Market Mood: {mood_emoji} <b>{market_mood}</b>",
        "",
        f"📈 NIFTY 50:   {nifty.get('ltp', '—')} ({nifty.get('change_pct', 0):+.2f}%)",
        f"🌐 SGX Nifty:  {sgx.get('ltp', '—')} ({sgx.get('change_pct', 0):+.2f}%)",
        f"🇺🇸 US Futures: {us.get('sp500', '—')}",
        f"💥 VIX:        {vix.get('value', '—')}",
        f"🛢️ Crude Oil:  {crude.get('ltp', '—')} ({crude.get('change_pct', 0):+.2f}%)",
        "",
        "🔥 <b>TOP STOCKS TO WATCH:</b>",
    ]

    for s in top_stocks[:5]:
        e = "🟢" if s.get("action") == "BUY" else "🔴"
        lines.append(f"  {e} {s['symbol']} — {s['action']} ({s['confidence']:.0f}%)")

    await send_message("\n".join(lines))