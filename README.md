# Northstar Equity — Live Screener Company Analyzer

Standalone academic prototype. It fetches public company pages from Screener.in
through a FastAPI backend, computes a first-level screening score, and benchmarks
the company against live peer averages for its sector.

This project is completely separate from any other repository in this account.

## Run locally

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Type any company name, NSE/BSE symbol, or paste a
Screener.in company URL — an autocomplete dropdown will suggest live matches.

## Live features

- Autocomplete company search backed by Screener.in's own search API.
- Live financial metrics: revenue growth, operating margin, ROE, debt/equity,
  operating cash flow, market cap, and current price.
- A first-level investment score, verdict, reasons to consider, and warnings.
- A sector benchmark panel that averages real peer companies' latest reported
  fundamentals live from Screener.in and cites the peers used and the source.

## Deploy

This repo includes a `render.yaml` and a `Procfile` for deployment on
[Render](https://render.com) or any Procfile-based host (Railway, Heroku-style
platforms). Steps for Render:

1. Push this repo to GitHub.
2. On Render, choose "New Web Service" → connect this GitHub repo.
3. Render will detect `render.yaml` automatically (or set the build command to
   `pip install -r requirements.txt` and the start command to
   `uvicorn app:app --host 0.0.0.0 --port $PORT`).
4. Deploy. No environment variables are required for basic operation.

## Disclaimer

This is an academic project. The output must not be used to make real
investment decisions.
