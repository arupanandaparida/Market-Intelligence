# AI Stock Intelligence Platform

## Project Structure
```
stock_intel/
├── backend/
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # Settings & env vars
│   ├── models.py            # Database models
│   ├── database.py          # PostgreSQL connection
│   ├── scheduler.py         # APScheduler jobs
│   ├── routers/
│   │   ├── stocks.py        # Stock CRUD endpoints
│   │   ├── signals.py       # Buy/Sell/Avoid signals
│   │   └── alerts.py        # Alert endpoints
│   └── services/
│       ├── kite_service.py      # Zerodha Kite integration
│       ├── news_service.py      # News fetching (RSS)
│       ├── sentiment_service.py # FinBERT sentiment
│       ├── technical_service.py # RSI, MACD, etc.
│       └── signal_engine.py    # Core BUY/SELL logic
├── frontend/
│   └── index.html           # Single-file dashboard
├── requirements.txt
├── .env.example
└── docker-compose.yml
```

## Setup
1. `cp .env.example .env` and fill in your Kite API keys
2. `pip install -r requirements.txt`
3. `docker-compose up -d` (starts PostgreSQL + Redis)
4. `uvicorn backend.main:app --reload`
5. Open `frontend/index.html` in browser



<!-- psql -U postgres -h localhost -c "CREATE DATABASE stockintel;"   
docker-compose down -v  
docker-compose up -d
python -m uvicorn backend.main:app --reload                 -->
