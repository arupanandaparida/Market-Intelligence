"""
Sentiment analysis using FinBERT (financial domain BERT).
Falls back to rule-based if model not loaded.
"""
import logging
import re
from typing import Tuple

logger = logging.getLogger(__name__)

# Lazy-load model to avoid startup delay
_pipeline = None


def _load_pipeline():
    global _pipeline
    if _pipeline is not None:
        return _pipeline
    try:
        from transformers import pipeline
        logger.info("Loading FinBERT model... (first run takes ~30s)")
        _pipeline = pipeline(
            "text-classification",
            model="ProsusAI/finbert",
            tokenizer="ProsusAI/finbert",
            max_length=512,
            truncation=True,
        )
        logger.info("FinBERT loaded successfully.")
    except Exception as e:
        logger.warning(f"FinBERT load failed ({e}). Using rule-based fallback.")
        _pipeline = None
    return _pipeline


def analyze_sentiment(text: str) -> Tuple[str, float]:
    """
    Returns (sentiment_label, score).
    sentiment_label: 'positive' | 'negative' | 'neutral'
    score: -1.0 to +1.0
    """
    if not text or len(text.strip()) < 5:
        return "neutral", 0.0

    pipe = _load_pipeline()

    if pipe:
        return _finbert_sentiment(pipe, text)
    else:
        return _rule_based_sentiment(text)


def analyze_batch(texts: list[str]) -> list[Tuple[str, float]]:
    """Analyze multiple texts at once."""
    return [analyze_sentiment(t) for t in texts]


def aggregate_sentiment(results: list[Tuple[str, float]]) -> Tuple[str, float]:
    """
    Combine multiple article sentiments into one score.
    Returns overall (label, score).
    """
    if not results:
        return "neutral", 0.0

    total = sum(score for _, score in results)
    avg = total / len(results)

    if avg > 0.15:
        label = "positive"
    elif avg < -0.15:
        label = "negative"
    else:
        label = "neutral"

    return label, round(avg, 3)


# ─────────────────────────────────────────────
# INTERNAL HELPERS
# ─────────────────────────────────────────────

def _finbert_sentiment(pipe, text: str) -> Tuple[str, float]:
    try:
        result = pipe(text[:512])[0]
        label = result["label"].lower()      # positive/negative/neutral
        conf = result["score"]               # 0-1

        if label == "positive":
            score = conf
        elif label == "negative":
            score = -conf
        else:
            score = 0.0

        return label, round(score, 3)
    except Exception as e:
        logger.error(f"FinBERT inference error: {e}")
        return _rule_based_sentiment(text)


# Simple rule-based fallback (works without GPU/model)
POSITIVE_WORDS = [
    "buy", "bullish", "surge", "rally", "growth", "profit", "order win",
    "contract", "upgrade", "beat", "record", "strong", "breakout", "approved",
    "fii buying", "expansion", "investment", "boost", "positive", "gain",
    "increased", "higher", "rise", "outperform", "recommend", "target raised",
]

NEGATIVE_WORDS = [
    "sell", "bearish", "crash", "fall", "loss", "penalty", "downgrade",
    "miss", "weak", "breakdown", "rejected", "fii selling", "cut", "negative",
    "decline", "lower", "drop", "underperform", "concern", "risk", "target cut",
    "layoff", "slowdown", "debt", "default",
]

def _rule_based_sentiment(text: str) -> Tuple[str, float]:
    text_lower = text.lower()
    pos_count = sum(1 for w in POSITIVE_WORDS if w in text_lower)
    neg_count = sum(1 for w in NEGATIVE_WORDS if w in text_lower)

    if pos_count == 0 and neg_count == 0:
        return "neutral", 0.0

    total = pos_count + neg_count
    score = (pos_count - neg_count) / total

    if score > 0.1:
        return "positive", round(score, 3)
    elif score < -0.1:
        return "negative", round(score, 3)
    else:
        return "neutral", round(score, 3)
