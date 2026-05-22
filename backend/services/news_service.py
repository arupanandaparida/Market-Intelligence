"""
News fetching service.
Sources: Economic Times, Moneycontrol, Google News RSS.
"""
import logging
import feedparser
import httpx
from datetime import datetime, timedelta
from typing import List, Dict

logger = logging.getLogger(__name__)

# RSS feeds focused on Indian stock market
RSS_FEEDS = [
    "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "https://www.moneycontrol.com/rss/marketsnews.xml",
    "https://www.business-standard.com/rss/markets-106.rss",
]

# Sector → keywords → stocks mapping
STOCK_KEYWORDS = {
    "MARUTI":      ["maruti", "suzuki", "auto sales", "passenger vehicle", "car sales"],
    "BAJAJ-AUTO":  ["bajaj auto", "two wheeler", "motorcycle", "ev two wheeler"],
    "DRREDDY":     ["dr reddy", "drl", "pharma", "drug", "fda approval"],
    "CIPLA":       ["cipla", "pharma", "generic drug", "inhaler"],
    "GLENMARK":    ["glenmark", "pharma", "specialty drug"],
    "COCHINSHIP":  ["cochin shipyard", "ship", "defense vessel", "naval", "shipbuilding"],
    "MAZDOCK":     ["mazagon dock", "mazagon", "submarine", "defense ship", "naval"],
    "NTPC":        ["ntpc", "power generation", "thermal power", "electricity"],
    "ADANIPOWER":  ["adani power", "adani", "power plant"],
    "CGPOWER":     ["cg power", "consumer electronics", "transformer"],
    "OFSS":        ["oracle financial", "ofss", "banking software", "fintech software"],
    "HCLTECH":     ["hcl tech", "hcltech", "it services", "software export"],
    "PERSISTENT":  ["persistent systems", "persistent", "software services"],
    "SIEMENS":     ["siemens", "industrial automation", "engineering"],
    "ABB":         ["abb india", "power grid", "robot", "automation"],
    "SOLARINDS":   ["solar industries", "explosives", "defense ammunition", "solar ind"],
    "BRITANNIA":   ["britannia", "biscuit", "fmcg", "consumer goods"],
    "DIXON":       ["dixon tech", "dixon", "electronics manufacturing", "ems"],
}

# General market keywords that affect all stocks
MACRO_KEYWORDS = [
    "rbi rate", "fed rate", "inflation", "gdp", "budget",
    "fii buying", "fii selling", "dii", "sensex", "nifty",
    "geopolitical", "oil price", "dollar", "rupee"
]


async def fetch_news_for_stock(symbol: str) -> List[Dict]:
    """
    Fetch relevant news articles for a given stock symbol.
    Returns list of dicts: {title, summary, source, url, published_at}
    """
    keywords = STOCK_KEYWORDS.get(symbol.upper(), [symbol.lower()])
    articles = []

    for feed_url in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:30]:  # check last 30 articles per feed
                title = entry.get("title", "").lower()
                summary = entry.get("summary", entry.get("description", "")).lower()
                text = title + " " + summary

                # Check if article mentions this stock
                if any(kw in text for kw in keywords):
                    pub_date = _parse_date(entry.get("published", ""))
                    if pub_date and (datetime.utcnow() - pub_date).days > 7:
                        continue  # skip old news

                    articles.append({
                        "title": entry.get("title", ""),
                        "summary": entry.get("summary", entry.get("description", ""))[:500],
                        "source": feed.feed.get("title", feed_url),
                        "url": entry.get("link", ""),
                        "published_at": pub_date or datetime.utcnow(),
                    })
        except Exception as e:
            logger.warning(f"Feed fetch failed ({feed_url}): {e}")

    # Deduplicate by title
    seen = set()
    unique = []
    for a in articles:
        if a["title"] not in seen:
            seen.add(a["title"])
            unique.append(a)

    return unique[:10]  # return max 10 articles per stock


async def fetch_macro_news() -> List[Dict]:
    """Fetch general market/macro news."""
    articles = []
    for feed_url in RSS_FEEDS[:2]:
        try:
            feed = feedparser.parse(feed_url)
            for entry in feed.entries[:10]:
                articles.append({
                    "title": entry.get("title", ""),
                    "summary": entry.get("summary", "")[:300],
                    "source": feed.feed.get("title", ""),
                    "url": entry.get("link", ""),
                    "published_at": _parse_date(entry.get("published", "")) or datetime.utcnow(),
                })
        except Exception as e:
            logger.warning(f"Macro news fetch failed: {e}")
    return articles[:5]


def _parse_date(date_str: str) -> datetime | None:
    formats = [
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S GMT",
        "%Y-%m-%dT%H:%M:%SZ",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str.strip(), fmt).replace(tzinfo=None)
        except Exception:
            continue
    return None
