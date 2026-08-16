from __future__ import annotations

import io
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent / "static"
SCREENER_HOST = "www.screener.in"
USER_AGENT = "Northstar Equity Academic Project/1.0"

app = FastAPI(title="Northstar Equity Live Screener API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("ALLOWED_ORIGINS", "*").split(","),
    allow_methods=["GET"],
    allow_headers=["*"],
)


def clean_number(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).replace(",", "").replace("%", "").strip()
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group()) if match else None


def latest_row(table: pd.DataFrame, label: str) -> tuple[float | None, list[float]]:
    if table.empty:
        return None, []
    first_column = table.columns[0]
    rows = table[table[first_column].astype(str).str.strip().str.lower() == label.lower()]
    if rows.empty:
        rows = table[table[first_column].astype(str).str.contains(label, case=False, na=False)]
    if rows.empty:
        return None, []
    values = [clean_number(item) for item in rows.iloc[0, 1:].tolist()]
    values = [item for item in values if item is not None]
    return (values[-1] if values else None), values


def find_table(tables: list[pd.DataFrame], names: tuple[str, ...]) -> pd.DataFrame:
    for table in tables:
        if table.empty:
            continue
        first_column = table.columns[0]
        labels = " ".join(table[first_column].astype(str).head(12).tolist()).lower()
        if any(name.lower() in labels for name in names):
            return table
    return pd.DataFrame()


def find_annual_table(tables: list[pd.DataFrame], label: str) -> pd.DataFrame:
    candidates = []
    for table in tables:
        if table.empty:
            continue
        first_column = table.columns[0]
        labels = table[first_column].astype(str).str.lower()
        if not labels.str.contains(label.lower(), regex=False).any():
            continue
        annual_columns = sum(str(column).startswith("Mar ") for column in table.columns[1:])
        candidates.append((annual_columns, len(table.columns), table))
    if not candidates:
        return pd.DataFrame()
    return max(candidates, key=lambda item: (item[0], item[1]))[2]


def historical_series(table: pd.DataFrame, label: str, limit: int = 6) -> tuple[list[str], list[float]]:
    if table.empty:
        return [], []
    first_column = table.columns[0]
    rows = table[table[first_column].astype(str).str.contains(label, case=False, na=False)]
    if rows.empty:
        return [], []
    row = rows.iloc[0]
    values = []
    periods = []
    for column, value in zip(table.columns[1:], row.iloc[1:]):
        number = clean_number(value)
        if number is not None:
            periods.append(str(column))
            values.append(number)
    return periods[-limit:], values[-limit:]


def format_value(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "N/A"
    return f"{value:.1f}{suffix}"


def top_ratio(soup: BeautifulSoup, label: str) -> str:
    for item in soup.select("#top-ratios li"):
        name = item.select_one(".name")
        value = item.select_one(".value")
        if name and value and name.get_text(" ", strip=True).lower() == label.lower():
            return value.get_text(" ", strip=True)
    return "N/A"


def extract_core_metrics(tables: list[pd.DataFrame]) -> dict[str, float | None]:
    profit_loss = find_table(tables, ("Sales", "Revenue", "Expenses", "Operating Profit", "Financing Profit"))
    balance_sheet = find_table(tables, ("Equity Capital", "Borrowings", "Reserves"))
    cash_flow = find_table(tables, ("Cash from Operating Activity", "Cash from Investing Activity"))
    ratios = find_table(tables, ("ROE", "Debtor Days", "Inventory Days", "Cash Conversion Cycle"))

    _, sales_history = latest_row(profit_loss, "Sales")
    if not sales_history:
        _, sales_history = latest_row(profit_loss, "Revenue")
    opm, _ = latest_row(profit_loss, "OPM %")
    if opm is None:
        opm, _ = latest_row(profit_loss, "Financing Margin %")
    roe, _ = latest_row(ratios, "ROE")
    debt, _ = latest_row(balance_sheet, "Borrowings")
    operating_cash, _ = latest_row(cash_flow, "Cash from Operating Activity")
    equity, _ = latest_row(balance_sheet, "Reserves")

    revenue_growth = None
    if len(sales_history) >= 2 and sales_history[-2]:
        revenue_growth = ((sales_history[-1] / sales_history[-2]) - 1) * 100
    debt_equity = debt / equity if debt is not None and equity else None

    return {
        "revenueGrowth": revenue_growth,
        "opm": opm,
        "roe": roe,
        "debtEquity": debt_equity,
        "operatingCash": operating_cash,
    }


# Representative large/mid-cap peers per sector, used to compute a live sector
# benchmark by averaging each peer's own latest reported Screener.in fundamentals.
PEER_GROUPS: dict[str, tuple[str, ...]] = {
    "Automotive": ("TATAMOTORS", "M&M", "MARUTI", "BAJAJ-AUTO", "EICHERMOT"),
    "IT Services": ("TCS", "INFY", "WIPRO", "HCLTECH", "TECHM"),
    "Banking": ("HDFCBANK", "ICICIBANK", "KOTAKBANK", "AXISBANK", "SBIN"),
    "Energy": ("RELIANCE", "ONGC", "BPCL", "IOC", "GAIL"),
    "Telecom": ("BHARTIARTL", "IDEA", "TATACOMM"),
    "FMCG": ("HINDUNILVR", "ITC", "NESTLEIND", "BRITANNIA", "DABUR"),
    "Pharmaceuticals": ("SUNPHARMA", "DRREDDY", "CIPLA", "DIVISLAB", "LUPIN"),
    "Metals": ("TATASTEEL", "JSWSTEEL", "HINDALCO", "SAIL", "VEDL"),
    "Cement": ("ULTRACEMCO", "SHREECEM", "AMBUJACEM", "ACC"),
    "Real Estate": ("DLF", "GODREJPROP", "OBEROIRLTY", "PHOENIXLTD"),
    "Chemicals": ("PIDILITIND", "SRF", "UPL", "AARTIIND"),
    "Infrastructure": ("LT", "SIEMENS", "RVNL", "NBCC", "KEC"),
}

SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Automotive": ("auto", "vehicle", "motor", "tyre", "tire"),
    "IT Services": ("it services", "software", "information technology", "computers"),
    "Banking": ("bank", "financial", "nbfc", "finance", "insurance"),
    "Energy": ("oil", "gas", "energy", "power", "petro"),
    "Telecom": ("telecom", "communication"),
    "FMCG": ("fmcg", "consumer goods", "personal care", "food products", "beverages"),
    "Pharmaceuticals": ("pharma", "healthcare", "hospital", "drug"),
    "Metals": ("steel", "metal", "mining", "aluminium", "iron"),
    "Cement": ("cement", "construction material"),
    "Real Estate": ("realty", "real estate", "housing"),
    "Chemicals": ("chemical", "fertiliser", "fertilizer", "paint"),
    "Infrastructure": ("infrastructure", "engineering", "capital goods", "construction"),
}

# Cache of computed sector benchmarks, keyed by sector name, refreshed periodically
# so we do not re-fetch every peer company on every single analysis request.
_SECTOR_BENCHMARK_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
SECTOR_BENCHMARK_CACHE_SECONDS = 6 * 60 * 60


def match_sector_benchmark(sector_text: str) -> str:
    lowered = sector_text.lower()
    for benchmark_name, keywords in SECTOR_KEYWORDS.items():
        if any(keyword in lowered for keyword in keywords):
            return benchmark_name
    return "Diversified"


def fetch_peer_metrics(symbol: str) -> dict[str, float | None] | None:
    url = f"https://www.screener.in/company/{symbol}/consolidated/"
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
        if response.status_code == 404:
            url = f"https://www.screener.in/company/{symbol}/"
            response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=15)
        response.raise_for_status()
        tables = pd.read_html(io.StringIO(response.text))
        metrics = extract_core_metrics(tables)
        metrics["roe"] = clean_number(top_ratio(BeautifulSoup(response.text, "html.parser"), "ROE")) or metrics["roe"]
        return metrics
    except (requests.RequestException, ValueError):
        return None


def score_metrics(metrics: dict[str, float | None]) -> int:
    parts = [
        min(max((metrics.get("revenueGrowth") or 0) * 2.5 + 50, 0), 100),
        min(max((metrics.get("opm") or 0) * 3.5, 0), 100),
        min(max((metrics.get("roe") or 0) * 2.4, 0), 100),
        min(max(92 - (metrics.get("debtEquity") or 0) * 35, 0), 100),
        78 if metrics.get("operatingCash") is not None and metrics["operatingCash"] > 0 else 35,
    ]
    return round(sum(parts) / len(parts))


def score_breakdown(
    revenue_growth: float | None,
    opm: float | None,
    roe: float | None,
    debt_equity: float | None,
    operating_cash: float | None,
) -> list[dict[str, Any]]:
    components = [
        ("Revenue growth", min(max((revenue_growth or 0) * 2.5 + 50, 0), 100), "25% weight"),
        ("Operating margin", min(max((opm or 0) * 3.5, 0), 100), "20% weight"),
        ("ROE", min(max((roe or 0) * 2.4, 0), 100), "20% weight"),
        ("Balance-sheet leverage", min(max(92 - (debt_equity or 0) * 35, 0), 100), "20% weight"),
        ("Operating cash flow", 78 if operating_cash is not None and operating_cash > 0 else 35, "15% weight"),
    ]
    return [{"metric": metric, "score": round(score), "weight": weight} for metric, score, weight in components]


def compute_live_sector_benchmark(benchmark_name: str) -> dict[str, Any]:
    cached = _SECTOR_BENCHMARK_CACHE.get(benchmark_name)
    if cached and (time.time() - cached[0]) < SECTOR_BENCHMARK_CACHE_SECONDS:
        return cached[1]

    peer_symbols = PEER_GROUPS.get(benchmark_name, PEER_GROUPS["Infrastructure"])
    collected: dict[str, list[float]] = {"revenueGrowth": [], "opm": [], "roe": [], "debtEquity": []}
    used_peers: list[str] = []
    peer_scores: list[dict[str, Any]] = []
    for symbol in peer_symbols:
        metrics = fetch_peer_metrics(symbol)
        if not metrics:
            continue
        used_peers.append(symbol)
        peer_scores.append({"symbol": symbol, "score": score_metrics(metrics)})
        for key in collected:
            value = metrics.get(key)
            if value is not None:
                collected[key].append(value)

    averages = {key: (sum(values) / len(values) if values else None) for key, values in collected.items()}
    result = {
        "averages": averages,
        "peersUsed": used_peers,
        "peerScores": peer_scores,
        "source": "Live average computed from Screener.in company pages for sector peers",
        "computedAt": datetime.now(timezone.utc).isoformat(),
    }
    _SECTOR_BENCHMARK_CACHE[benchmark_name] = (time.time(), result)
    return result


def compare_to_benchmark(value: float | None, benchmark: float | None, higher_is_better: bool = True) -> str:
    if value is None or benchmark is None:
        return "No data"
    tolerance = max(abs(benchmark) * 0.08, 0.5)
    delta = value - benchmark
    if abs(delta) <= tolerance:
        return "In line with sector"
    is_above = delta > 0
    if higher_is_better:
        return "Above sector average" if is_above else "Below sector average"
    return "Below sector average" if is_above else "Above sector average"


def build_sector_benchmark(
    sector: str,
    revenue_growth: float | None,
    opm: float | None,
    roe: float | None,
    debt_equity: float | None,
    self_symbol: str,
) -> dict[str, Any]:
    benchmark_name = match_sector_benchmark(sector)
    live = compute_live_sector_benchmark(benchmark_name)
    averages = live["averages"]
    peers_used = [peer for peer in live["peersUsed"] if peer != self_symbol] or live["peersUsed"]
    peer_ideas = sorted(
        [peer for peer in live.get("peerScores", []) if peer["symbol"] != self_symbol],
        key=lambda peer: peer["score"],
        reverse=True,
    )[:3]

    rows = [
        {
            "metric": "Revenue growth",
            "company": format_value(revenue_growth, "%"),
            "sectorAverage": format_value(averages["revenueGrowth"], "%"),
            "standing": compare_to_benchmark(revenue_growth, averages["revenueGrowth"], True),
        },
        {
            "metric": "Operating margin",
            "company": format_value(opm, "%"),
            "sectorAverage": format_value(averages["opm"], "%"),
            "standing": compare_to_benchmark(opm, averages["opm"], True),
        },
        {
            "metric": "ROE",
            "company": format_value(roe, "%"),
            "sectorAverage": format_value(averages["roe"], "%"),
            "standing": compare_to_benchmark(roe, averages["roe"], True),
        },
        {
            "metric": "Debt / equity",
            "company": format_value(debt_equity),
            "sectorAverage": format_value(averages["debtEquity"]),
            "standing": compare_to_benchmark(debt_equity, averages["debtEquity"], False),
        },
    ]
    above_count = sum(1 for row in rows if row["standing"] == "Above sector average")
    below_count = sum(1 for row in rows if row["standing"] == "Below sector average")
    if not peers_used:
        overall = "No live peer data available"
    elif above_count > below_count:
        overall = "Ahead of sector peers"
    elif below_count > above_count:
        overall = "Trailing sector peers"
    else:
        overall = "Broadly in line with sector peers"

    return {
        "benchmarkSector": benchmark_name,
        "overallStanding": overall,
        "rows": rows,
        "peerCompanies": peers_used,
        "peerIdeas": peer_ideas,
        "source": live["source"],
        "computedAt": live["computedAt"],
    }


def build_analysis(page_url: str, html: str, tables: list[pd.DataFrame]) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one("h1")
    company = title.get_text(" ", strip=True) if title else "Unknown company"
    market_path = [a.get_text(strip=True) for a in soup.select('a[href^="/market/"]')]
    sector = market_path[-1] if market_path else "Indian listed company"
    sector_search_text = " ".join(market_path) or sector
    is_financial_company = any(term in sector_search_text.lower() for term in ("bank", "financial", "insurance", "nbfc"))
    market_cap = top_ratio(soup, "Market Cap")
    current_price = top_ratio(soup, "Current Price")

    profit_loss = find_table(tables, ("Sales", "Revenue", "Expenses", "Operating Profit", "Financing Profit"))
    balance_sheet = find_table(tables, ("Equity Capital", "Borrowings", "Reserves"))
    cash_flow = find_table(tables, ("Cash from Operating Activity", "Cash from Investing Activity"))
    ratios = find_table(tables, ("ROE", "Debtor Days", "Inventory Days", "Cash Conversion Cycle"))

    sales, sales_history = latest_row(profit_loss, "Sales")
    if not sales_history:
        sales, sales_history = latest_row(profit_loss, "Revenue")
    opm, opm_history = latest_row(profit_loss, "OPM %")
    if opm is None:
        opm, opm_history = latest_row(profit_loss, "Financing Margin %")
    net_profit, profit_history = latest_row(profit_loss, "Net Profit")
    roe, roe_history = latest_row(ratios, "ROE")
    roe = clean_number(top_ratio(soup, "ROE")) or roe
    debtor_days, _ = latest_row(ratios, "Debtor Days")
    inventory_days, _ = latest_row(ratios, "Inventory Days")
    payable_days, _ = latest_row(ratios, "Days Payable")
    cash_conversion_cycle, _ = latest_row(ratios, "Cash Conversion Cycle")
    debt, debt_history = latest_row(balance_sheet, "Borrowings")
    operating_cash, cash_history = latest_row(cash_flow, "Cash from Operating Activity")
    equity, _ = latest_row(balance_sheet, "Reserves")

    revenue_growth = None
    if len(sales_history) >= 2 and sales_history[-2]:
        revenue_growth = ((sales_history[-1] / sales_history[-2]) - 1) * 100
    debt_equity = debt / equity if debt is not None and equity else None

    score_parts = [
        min(max((revenue_growth or 0) * 2.5 + 50, 0), 100),
        min(max((opm or 0) * 3.5, 0), 100),
        min(max((roe or 0) * 2.4, 0), 100),
        min(max(92 - (debt_equity or 0) * 35, 0), 100),
        78 if operating_cash is not None and operating_cash > 0 else 35,
    ]
    score = round(sum(score_parts) / len(score_parts))
    breakdown = score_breakdown(revenue_growth, opm, roe, debt_equity, operating_cash)

    reasons: list[str] = []
    warnings: list[str] = []
    if revenue_growth is not None and revenue_growth >= 10:
        reasons.append(f"Latest sales grew {revenue_growth:.1f}% versus the prior reported year.")
    elif revenue_growth is not None:
        warnings.append(f"Latest sales growth is modest at {revenue_growth:.1f}%.")
    if opm is not None and opm >= 15:
        reasons.append(f"Operating margin is {opm:.1f}%, indicating healthy operating profitability.")
    elif opm is not None:
        warnings.append(f"Operating margin is relatively thin at {opm:.1f}%.")
    if roe is not None and roe >= 15:
        reasons.append(f"ROE of {roe:.1f}% suggests efficient use of shareholder capital.")
    elif roe is not None:
        warnings.append(f"ROE is {roe:.1f}%, indicating relatively modest shareholder returns.")
    if operating_cash is not None and operating_cash > 0:
        reasons.append("Operating cash flow is positive in the latest reported period.")
    if debt_equity is not None and debt_equity > 1:
        warnings.append(f"Borrowings are high relative to reserves, with debt/equity around {debt_equity:.2f}.")
    elif debt_equity is not None and debt_equity > 0.5:
        warnings.append(f"Debt/equity is around {debt_equity:.2f}; leverage deserves monitoring.")
    if not warnings:
        warnings.append("No major red flag was detected by this first-level screen; review filings before acting.")
    if not reasons:
        reasons.append("The page returned limited comparable history; treat this result as an incomplete screen.")

    verdict = "Strong candidate" if score >= 80 else "Potentially attractive" if score >= 70 else "Watchlist" if score >= 55 else "High caution"
    recommendation = "Consider for deeper research" if score >= 70 else "Do not invest without further research"
    tables_rows = [
        ["Revenue growth", format_value(revenue_growth, "%"), "Strong" if (revenue_growth or 0) >= 10 else "Moderate"],
        ["Operating margin", format_value(opm, "%"), "Healthy" if (opm or 0) >= 15 else "Thin"],
        ["ROE", format_value(roe, "%"), "Efficient" if (roe or 0) >= 15 else "Review"],
        ["Debt / equity", format_value(debt_equity), "Manageable" if (debt_equity or 99) < 0.75 else "Monitor"],
        ["Operating cash flow", format_value(operating_cash), "Positive" if (operating_cash or 0) > 0 else "Review"],
        ["Debtor days", format_value(debtor_days, " days"), "Lower is generally better" if debtor_days is not None else "Not reported / not applicable"],
        ["Inventory days", format_value(inventory_days, " days"), "Lower is generally better" if inventory_days is not None else "Not reported / not applicable"],
        ["Days payable", format_value(payable_days, " days"), "Supplier payment period" if payable_days is not None else "Not reported / not applicable"],
        ["Cash conversion cycle", format_value(cash_conversion_cycle, " days"), "Efficient" if cash_conversion_cycle is not None and cash_conversion_cycle <= 45 else "Monitor" if cash_conversion_cycle is not None else "Not reported / not applicable"],
    ]
    annual_profit_loss = find_annual_table(tables, "Sales")
    if annual_profit_loss.empty:
        annual_profit_loss = find_annual_table(tables, "Revenue")
    annual_cash_flow = find_annual_table(tables, "Cash from Operating Activity")
    periods, revenue_series = historical_series(annual_profit_loss, "Sales")
    if not revenue_series:
        periods, revenue_series = historical_series(annual_profit_loss, "Revenue")
    _, operating_profit_series = historical_series(annual_profit_loss, "Operating Profit")
    if not operating_profit_series:
        _, operating_profit_series = historical_series(annual_profit_loss, "Financing Profit")
    cash_periods, cash_flow_series = historical_series(annual_cash_flow, "Cash from Operating Activity")
    if cash_periods and len(cash_periods) == len(cash_flow_series):
        periods = cash_periods if len(cash_periods) > len(periods) else periods
    return {
        "company": company,
        "score": score,
        "scoreBreakdown": breakdown,
        "signal": "Strong momentum" if score >= 80 else "Positive bias" if score >= 70 else "Needs review",
        "verdict": verdict,
        "recommendation": recommendation,
        "sector": sector,
        "marketCap": market_cap,
        "price": current_price,
        "revenueGrowth": format_value(revenue_growth, "%"),
        "margin": format_value(opm, "%"),
        "growthLabel": "Revenue growth" if is_financial_company else "Sales growth",
        "marginLabel": "Financing margin" if is_financial_company else "Operating margin",
        "roe": format_value(roe, "%"),
        "debt": format_value(debt),
        "debtLabel": "Borrowings" if is_financial_company else "Debt",
        "summary": f"Live Screener data gives {company} a first-level score of {score}/100. This is an educational screen based on reported fundamentals, not investment advice.",
        "assessment": f"{company} scores {score}/100 from the latest available reported fundamentals. ROE is {format_value(roe, '%')}; cash conversion cycle is {format_value(cash_conversion_cycle, ' days')}. The result should be read alongside the underlying Screener page, filings, valuation, and current market conditions.",
        "reasons": reasons[:4],
        "warnings": warnings[:4],
        "pros": reasons[:4],
        "cons": warnings[:4],
        "table": tables_rows,
        "workingCapital": {
            "debtorDays": format_value(debtor_days, " days"),
            "inventoryDays": format_value(inventory_days, " days"),
            "payableDays": format_value(payable_days, " days"),
            "cashConversionCycle": format_value(cash_conversion_cycle, " days"),
            "applicable": any(value is not None for value in (debtor_days, inventory_days, payable_days, cash_conversion_cycle)),
        },
        "history": {
            "periods": periods,
            "revenue": revenue_series,
            "operatingProfit": operating_profit_series,
            "cashFlow": cash_flow_series,
        },
        "sectorBenchmark": build_sector_benchmark(
            sector_search_text, revenue_growth, opm, roe, debt_equity,
            self_symbol=(re.search(r"/company/([^/]+)/", page_url) or [None, ""])[1],
        ),
        "source": page_url,
        "updated": datetime.now(timezone.utc).isoformat(),
    }


def screener_url(query: str) -> str:
    value = query.strip()
    if value.startswith("/company/"):
        return f"https://{SCREENER_HOST}{value}"
    if value.startswith("http://") or value.startswith("https://"):
        parsed = urlparse(value)
        if parsed.netloc not in {SCREENER_HOST, "screener.in"}:
            raise HTTPException(status_code=400, detail="Only Screener.in URLs are supported.")
        return value
    symbol = re.sub(r"[^A-Za-z0-9_-]", "", value).upper()
    if not symbol:
        raise HTTPException(status_code=400, detail="Enter a company name, Screener URL, or NSE/BSE symbol.")
    return f"https://www.screener.in/company/{symbol}/consolidated/"


def resolve_company(query: str) -> str:
    value = query.strip()
    if value.startswith("/company/") or value.startswith("http://") or value.startswith("https://"):
        return screener_url(value)

    normalized = re.sub(r"[^a-z0-9]", "", value.lower())
    if normalized == "sbi":
        return screener_url("/company/SBIN/consolidated/")
    if re.sub(r"[^A-Za-z0-9]", "", value).upper() == "SBI":
        return screener_url("/company/SBIN/consolidated/")

    search_url = "https://www.screener.in/api/company/search/"
    try:
        response = requests.get(
            search_url,
            params={"q": value},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=15,
        )
        response.raise_for_status()
        matches = response.json()
    except (requests.RequestException, ValueError) as error:
        raise HTTPException(status_code=502, detail="Screener company search could not be completed.") from error

    if not matches:
        raise HTTPException(status_code=404, detail=f'No company matching "{value}" was found on Screener.')

    def match_score(match: dict[str, Any]) -> tuple[int, int]:
        name = re.sub(r"[^a-z0-9]", "", str(match.get("name", "")).lower())
        url = str(match.get("url", "")).lower()
        symbol = re.search(r"/company/([^/]+)/", url)
        symbol_value = symbol.group(1).lower() if symbol else ""
        return (
            0 if name == normalized or symbol_value == normalized else 1,
            len(name),
        )

    candidates = [match for match in matches if isinstance(match, dict)]
    first_match = sorted(candidates, key=match_score)[0] if candidates else {}
    match_url = first_match.get("url", "") if isinstance(first_match, dict) else ""
    if not match_url:
        raise HTTPException(status_code=502, detail="Screener returned an invalid company search result.")
    return screener_url(match_url)


def search_companies(query: str) -> list[dict[str, str]]:
    search_url = "https://www.screener.in/api/company/search/"
    try:
        response = requests.get(
            search_url,
            params={"q": query},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=15,
        )
        response.raise_for_status()
        matches = response.json()
    except (requests.RequestException, ValueError) as error:
        raise HTTPException(status_code=502, detail="Screener company search could not be completed.") from error

    if not isinstance(matches, list):
        return []

    results: list[dict[str, str]] = []
    for match in matches[:10]:
        if not isinstance(match, dict):
            continue
        url = match.get("url", "")
        name = match.get("name", "")
        if not url or not name:
            continue
        symbol_match = re.search(r"/company/([^/]+)/", url)
        symbol = symbol_match.group(1) if symbol_match else ""
        results.append(
            {
                "name": name,
                "symbol": symbol,
                "sector": match.get("sector") or match.get("industry") or "",
                "exchange": "NSE / BSE",
                "url": url,
            }
        )
    return results


@app.get("/api/search")
def search(q: str = Query(..., min_length=1)) -> dict[str, Any]:
    return {"results": search_companies(q.strip())}


@app.get("/api/analyze")
def analyze(company: str = Query(..., min_length=1)) -> dict[str, Any]:
    page_url = resolve_company(company)
    try:
        response = requests.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=20)
        response.raise_for_status()
        tables = pd.read_html(io.StringIO(response.text))
        return build_analysis(response.url, response.text, tables)
    except requests.RequestException as error:
        raise HTTPException(status_code=502, detail=f"Screener could not be reached: {error}") from error
    except (ValueError, ImportError) as error:
        raise HTTPException(status_code=502, detail="Screener returned a page that could not be parsed.") from error


@app.get("/")
def index() -> FileResponse:
    return FileResponse(f"{BASE_DIR}/index.html")


@app.get("/styles.css")
def styles() -> FileResponse:
    return FileResponse(f"{BASE_DIR}/styles.css")


@app.get("/script.js")
def script() -> FileResponse:
    return FileResponse(f"{BASE_DIR}/script.js", media_type="application/javascript")


app.mount("/assets", StaticFiles(directory=BASE_DIR), name="assets")
