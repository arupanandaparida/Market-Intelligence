"""
Zerodha Kite Connect service.
Fetches live quotes, OHLC, historical data.
"""
import logging
from typing import Optional
import pandas as pd

try:
    from kiteconnect import KiteConnect
    KITE_AVAILABLE = True
except ImportError:
    KITE_AVAILABLE = False

from backend.config import settings

logger = logging.getLogger(__name__)


class KiteService:
    def __init__(self):
        self.kite: Optional[object] = None
        self._init_kite()

    def _init_kite(self):
        if not KITE_AVAILABLE:
            logger.warning("kiteconnect not installed. Install with: pip install kiteconnect")
            return
        if not settings.kite_api_key:
            logger.warning("KITE_API_KEY not set in .env")
            return
        try:
            self.kite = KiteConnect(api_key=settings.kite_api_key)
            if settings.kite_access_token:
                self.kite.set_access_token(settings.kite_access_token)
                logger.info("Kite connected successfully.")
        except Exception as e:
            logger.error(f"Kite init failed: {e}")

    # ─────────────────────────────────────────────
    # PUBLIC METHODS
    # ─────────────────────────────────────────────

    def get_quote(self, symbol: str) -> dict:
        """
        Returns live quote for NSE symbol.
        symbol example: 'MARUTI' → internally becomes 'NSE:MARUTI'
        """
        if not self.kite:
            return self._fallback_quote(symbol)
        try:
            instrument = f"NSE:{symbol}"
            data = self.kite.quote([instrument])
            q = data[instrument]
            return {
                "symbol": symbol,
                "ltp": q["last_price"],
                "open": q["ohlc"]["open"],
                "high": q["ohlc"]["high"],
                "low": q["ohlc"]["low"],
                "close": q["ohlc"]["close"],
                "volume": q["volume"],
                "change_pct": round(
                    (q["last_price"] - q["ohlc"]["close"]) / q["ohlc"]["close"] * 100, 2
                ),
            }
        except Exception as e:
            logger.error(f"get_quote failed for {symbol}: {e}")
            return self._fallback_quote(symbol)

    def get_historical(self, symbol: str, days: int = 60) -> pd.DataFrame:
        """
        Returns OHLCV DataFrame for last N days (for technical analysis).
        """
        if not self.kite:
            return self._fallback_historical(symbol, days)
        try:
            from datetime import date, timedelta
            instrument_token = self._get_instrument_token(symbol)
            if not instrument_token:
                return self._fallback_historical(symbol, days)

            to_date = date.today()
            from_date = to_date - timedelta(days=days)

            records = self.kite.historical_data(
                instrument_token,
                from_date=from_date,
                to_date=to_date,
                interval="day"
            )
            df = pd.DataFrame(records)
            df.rename(columns={"date": "Date"}, inplace=True)
            return df
        except Exception as e:
            logger.error(f"get_historical failed for {symbol}: {e}")
            return self._fallback_historical(symbol, days)

    def _get_instrument_token(self, symbol: str) -> Optional[int]:
        """Find NSE instrument token by trading symbol."""
        try:
            instruments = self.kite.instruments("NSE")
            for inst in instruments:
                if inst["tradingsymbol"] == symbol:
                    return inst["instrument_token"]
        except Exception as e:
            logger.error(f"instrument lookup failed: {e}")
        return None

    # ─────────────────────────────────────────────
    # FALLBACK using yfinance (when Kite not available)
    # ─────────────────────────────────────────────

    # def _fallback_quote(self, symbol: str) -> dict:
    #     """Use yfinance as fallback (delayed data)."""
    #     try:
    #         import yfinance as yf
    #         ticker = yf.Ticker(f"{symbol}.NS")
    #         info = ticker.fast_info
    #         hist = ticker.history(period="2d")
    #         if hist.empty:
    #             return self._empty_quote(symbol)
    #         close_prev = hist["Close"].iloc[-2] if len(hist) > 1 else hist["Close"].iloc[-1]
    #         close_now = hist["Close"].iloc[-1]
    #         return {
    #             "symbol": symbol,
    #             "ltp": round(close_now, 2),
    #             "open": round(hist["Open"].iloc[-1], 2),
    #             "high": round(hist["High"].iloc[-1], 2),
    #             "low": round(hist["Low"].iloc[-1], 2),
    #             "close": round(close_prev, 2),
    #             "volume": int(hist["Volume"].iloc[-1]),
    #             "change_pct": round((close_now - close_prev) / close_prev * 100, 2),
    #         }
    #     except Exception as e:
    #         logger.error(f"yfinance fallback failed for {symbol}: {e}")
    #         return self._empty_quote(symbol)

    def _fallback_quote(self, symbol: str) -> dict:
        """Use yfinance as fallback (delayed data)."""
        try:
            import yfinance as yf

            # Map index names to Yahoo Finance tickers
            INDEX_MAP = {
                "NIFTY50":    "^NSEI",
                "NIFTY 50":   "^NSEI",
                "NIFTYBANK":  "^NSEBANK",
                "NIFTY BANK": "^NSEBANK",
                "BANKNIFTY":  "^NSEBANK",
                "SENSEX":     "^BSESN",
            }

            yf_symbol = INDEX_MAP.get(symbol.upper(), f"{symbol}.NS")
            ticker = yf.Ticker(yf_symbol)
            hist = ticker.history(period="2d")

            if hist.empty:
                return self._empty_quote(symbol)

            close_prev = hist["Close"].iloc[-2] if len(hist) > 1 else hist["Close"].iloc[-1]
            close_now = hist["Close"].iloc[-1]
            return {
                "symbol": symbol,
                "ltp": round(close_now, 2),
                "open": round(hist["Open"].iloc[-1], 2),
                "high": round(hist["High"].iloc[-1], 2),
                "low": round(hist["Low"].iloc[-1], 2),
                "close": round(close_prev, 2),
                "volume": int(hist["Volume"].iloc[-1]),
                "change_pct": round((close_now - close_prev) / close_prev * 100, 2),
            }
        except Exception as e:
            logger.error(f"yfinance fallback failed for {symbol}: {e}")
            return self._empty_quote(symbol)


    def _fallback_historical(self, symbol: str, days: int) -> pd.DataFrame:
        try:
            import yfinance as yf
            ticker = yf.Ticker(f"{symbol}.NS")
            df = ticker.history(period=f"{days}d")
            df.reset_index(inplace=True)
            return df
        except Exception as e:
            logger.error(f"yfinance historical fallback failed: {e}")
            return pd.DataFrame()

    def _empty_quote(self, symbol: str) -> dict:
        return {
            "symbol": symbol,
            "ltp": 0, "open": 0, "high": 0,
            "low": 0, "close": 0, "volume": 0, "change_pct": 0,
        }


kite_service = KiteService()
