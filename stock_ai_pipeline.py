"""
AI-Powered Stock Market Intelligence Pipeline
=============================================
Fetches (via yfinance/RSS when available) or generates realistic 2026 market
OHLCV data, technical indicators, company financials, and Generative AI (LLM)
news sentiment & executive insights.

Outputs clean, Power BI & SQL-ready CSV files:
  - stock_market_data.csv
  - stock_ai_sentiment.csv

Usage:
  python stock_ai_pipeline.py                  # Auto mode (uses live data if available, else realistic synthetic)
  python stock_ai_pipeline.py --mode synthetic # Deterministic offline dataset
  python stock_ai_pipeline.py --mode live      # Attempt live Yahoo Finance + LLM enrichment
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import random
import statistics
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Optional third-party imports (pipeline works cleanly even without them)
try:
    import yfinance as yf  # type: ignore
except ImportError:
    yf = None

try:
    import requests  # type: ignore
except ImportError:
    requests = None


BASE_DIR = Path(__file__).resolve().parent
MARKET_CSV_PATH = BASE_DIR / "stock_market_data.csv"
SENTIMENT_CSV_PATH = BASE_DIR / "stock_ai_sentiment.csv"

# Curated universe of 10 liquid bellwether equities across key sectors
COMPANY_UNIVERSE: List[Dict[str, Any]] = [
    {
        "ticker": "NVDA",
        "company_name": "NVIDIA Corporation",
        "sector": "Technology",
        "industry": "Semiconductors",
        "base_price": 138.50,
        "annual_drift": 0.34,
        "annual_vol": 0.42,
        "avg_volume": 48_500_000,
        "market_cap_b": 3420.0,
        "pe_ratio": 46.8,
        "eps": 2.96,
        "revenue_growth_yoy_pct": 68.4,
        "profit_margin_pct": 54.2,
        "debt_to_equity": 0.14,
        "beta": 1.68,
        "dividend_yield_pct": 0.03,
    },
    {
        "ticker": "AAPL",
        "company_name": "Apple Inc.",
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "base_price": 228.00,
        "annual_drift": 0.16,
        "annual_vol": 0.23,
        "avg_volume": 41_200_000,
        "market_cap_b": 3490.0,
        "pe_ratio": 33.4,
        "eps": 6.83,
        "revenue_growth_yoy_pct": 9.8,
        "profit_margin_pct": 26.4,
        "debt_to_equity": 1.45,
        "beta": 1.21,
        "dividend_yield_pct": 0.44,
    },
    {
        "ticker": "MSFT",
        "company_name": "Microsoft Corporation",
        "sector": "Technology",
        "industry": "Cloud & Enterprise Software",
        "base_price": 438.00,
        "annual_drift": 0.19,
        "annual_vol": 0.22,
        "avg_volume": 21_400_000,
        "market_cap_b": 3260.0,
        "pe_ratio": 35.1,
        "eps": 12.48,
        "revenue_growth_yoy_pct": 16.2,
        "profit_margin_pct": 35.8,
        "debt_to_equity": 0.29,
        "beta": 0.91,
        "dividend_yield_pct": 0.72,
    },
    {
        "ticker": "GOOGL",
        "company_name": "Alphabet Inc.",
        "sector": "Communication Services",
        "industry": "Internet & AI Platforms",
        "base_price": 184.00,
        "annual_drift": 0.21,
        "annual_vol": 0.26,
        "avg_volume": 24_800_000,
        "market_cap_b": 2280.0,
        "pe_ratio": 24.6,
        "eps": 7.48,
        "revenue_growth_yoy_pct": 14.9,
        "profit_margin_pct": 27.9,
        "debt_to_equity": 0.09,
        "beta": 1.05,
        "dividend_yield_pct": 0.43,
    },
    {
        "ticker": "AMZN",
        "company_name": "Amazon.com, Inc.",
        "sector": "Consumer Discretionary",
        "industry": "E-Commerce & Cloud",
        "base_price": 210.00,
        "annual_drift": 0.22,
        "annual_vol": 0.28,
        "avg_volume": 36_500_000,
        "market_cap_b": 2210.0,
        "pe_ratio": 39.2,
        "eps": 5.36,
        "revenue_growth_yoy_pct": 12.6,
        "profit_margin_pct": 9.4,
        "debt_to_equity": 0.58,
        "beta": 1.15,
        "dividend_yield_pct": 0.00,
    },
    {
        "ticker": "META",
        "company_name": "Meta Platforms, Inc.",
        "sector": "Communication Services",
        "industry": "Social Media & AI",
        "base_price": 585.00,
        "annual_drift": 0.25,
        "annual_vol": 0.31,
        "avg_volume": 13_900_000,
        "market_cap_b": 1480.0,
        "pe_ratio": 27.5,
        "eps": 21.27,
        "revenue_growth_yoy_pct": 21.3,
        "profit_margin_pct": 34.6,
        "debt_to_equity": 0.23,
        "beta": 1.24,
        "dividend_yield_pct": 0.34,
    },
    {
        "ticker": "AMD",
        "company_name": "Advanced Micro Devices, Inc.",
        "sector": "Technology",
        "industry": "Semiconductors",
        "base_price": 152.00,
        "annual_drift": 0.24,
        "annual_vol": 0.44,
        "avg_volume": 44_100_000,
        "market_cap_b": 246.0,
        "pe_ratio": 42.1,
        "eps": 3.61,
        "revenue_growth_yoy_pct": 24.7,
        "profit_margin_pct": 16.5,
        "debt_to_equity": 0.04,
        "beta": 1.72,
        "dividend_yield_pct": 0.00,
    },
    {
        "ticker": "TSLA",
        "company_name": "Tesla, Inc.",
        "sector": "Consumer Discretionary",
        "industry": "EV & Autonomous Systems",
        "base_price": 295.00,
        "annual_drift": 0.18,
        "annual_vol": 0.52,
        "avg_volume": 78_200_000,
        "market_cap_b": 940.0,
        "pe_ratio": 78.4,
        "eps": 3.76,
        "revenue_growth_yoy_pct": 11.2,
        "profit_margin_pct": 8.7,
        "debt_to_equity": 0.17,
        "beta": 2.08,
        "dividend_yield_pct": 0.00,
    },
    {
        "ticker": "JPM",
        "company_name": "JPMorgan Chase & Co.",
        "sector": "Financials",
        "industry": "Diversified Banking",
        "base_price": 236.00,
        "annual_drift": 0.14,
        "annual_vol": 0.20,
        "avg_volume": 8_600_000,
        "market_cap_b": 665.0,
        "pe_ratio": 13.4,
        "eps": 17.61,
        "revenue_growth_yoy_pct": 8.9,
        "profit_margin_pct": 31.5,
        "debt_to_equity": 1.18,
        "beta": 1.07,
        "dividend_yield_pct": 2.15,
    },
    {
        "ticker": "LLY",
        "company_name": "Eli Lilly and Company",
        "sector": "Healthcare",
        "industry": "Biopharmaceuticals",
        "base_price": 845.00,
        "annual_drift": 0.20,
        "annual_vol": 0.27,
        "avg_volume": 3_400_000,
        "market_cap_b": 802.0,
        "pe_ratio": 58.3,
        "eps": 14.49,
        "revenue_growth_yoy_pct": 32.1,
        "profit_margin_pct": 24.8,
        "debt_to_equity": 1.92,
        "beta": 0.56,
        "dividend_yield_pct": 0.65,
    },
]

NEWS_TEMPLATES: Dict[str, List[Tuple[str, str, float, str]]] = {
    "NVDA": [
        ("NVIDIA expands next-gen Blackwell Ultra AI cluster deployments with Tier-1 hyperscalers", "AI Infrastructure", 0.86, "Hyperscaler capex commitments reinforce multi-quarter data center backlog."),
        ("Data center GPU demand drives quarterly revenue above Wall Street consensus estimates", "Earnings Beat", 0.89, "Strong compute margins and networking attach rates support upward guidance."),
        ("Export licensing review creates near-term uncertainty for regional AI accelerator shipments", "Regulatory & Policy", -0.44, "Compliance adjustments may shift regional mix, though global backlog remains tight."),
        ("NVIDIA unveils enterprise NIM microservices updates for real-time agentic inference", "Product Launch", 0.72, "Software ecosystem expansion deepens recurring enterprise monetization."),
        ("Analysts debate hyperscaler custom ASIC competition ahead of fiscal guidance call", "Competitive Landscape", -0.18, "Custom silicon adds long-term competition, though CUDA software moat persists."),
    ],
    "AAPL": [
        ("Apple Intelligence adoption boosts iPhone upgrade cycle across North America and Europe", "Product Launch", 0.74, "On-device AI capabilities lift premium Pro model mix and ASPs."),
        ("Services segment reaches record gross margin on App Store and cloud subscriptions", "Earnings Beat", 0.78, "Recurring high-margin services cushion hardware seasonality."),
        ("Supply chain checks indicate steady component lead times entering holiday quarter", "Supply Chain", 0.24, "Balanced inventory levels reduce margin risk during peak shipment window."),
        ("Antitrust compliance updates in EU prompt revisions to third-party marketplace fees", "Regulatory & Policy", -0.36, "Fee structure tweaks may modestly pressure European Services take rates."),
        ("Apple expands custom silicon roadmap with next-generation energy-efficient M-series chips", "Product Launch", 0.65, "Vertical integration continues to drive Mac performance-per-watt leadership."),
    ],
    "MSFT": [
        ("Azure AI cloud revenue accelerates as enterprise Copilot seat deployments scale", "AI Infrastructure", 0.84, "Commercial bookings and remaining performance obligations hit new highs."),
        ("Microsoft increases capital expenditure to expand global AI data center footprint", "Guidance & Capex", 0.42, "Near-term depreciation weighs slightly on margins while locking in cloud capacity."),
        ("Enterprise cybersecurity suite wins multi-year Fortune 500 consolidation contracts", "Enterprise Contracts", 0.69, "Platform bundling strengthens net dollar retention across E5 customers."),
        ("Cloud infrastructure outage briefly disrupts regional API endpoints before full recovery", "Operational Risk", -0.28, "Isolated incident resolved rapidly with minimal expected financial impact."),
        ("Microsoft reports double-digit operating income growth driven by Intelligent Cloud", "Earnings Beat", 0.81, "Disciplined operating expense control offsets elevated AI infrastructure spend."),
    ],
    "GOOGL": [
        ("Google Cloud posts margin expansion on Gemini enterprise API and Vertex AI adoption", "AI Infrastructure", 0.82, "Cloud profitability inflection strengthens Alphabet's diversified earnings base."),
        ("Search advertising monetization remains resilient with AI Overviews lifting engagement", "Earnings Beat", 0.71, "Higher query volume and retail ad conversion soothe search disruption fears."),
        ("Waymo autonomous ride-hailing fleet crosses new weekly paid-trip milestone", "Product Launch", 0.63, "Commercial scaling in major metros highlights long-term optionality."),
        ("DOJ remedies hearing introduces overhang around default search distribution agreements", "Regulatory & Policy", -0.52, "Legal timelines likely span multiple quarters, keeping valuation multiple discounted."),
        ("YouTube connected-TV ad share expands ahead of major sports streaming slate", "Market Share", 0.56, "Living-room watch time growth attracts brand advertising budgets."),
    ],
    "AMZN": [
        ("AWS re-accelerates as enterprises migrate legacy workloads for generative AI readiness", "AI Infrastructure", 0.79, "Custom Trainium silicon improves cost-performance for cloud AI training."),
        ("North America retail fulfillment regionalization lifts operating margins to multi-year high", "Earnings Beat", 0.76, "Faster delivery speeds improve Prime conversion while lowering cost-to-serve."),
        ("Amazon Advertising grows 20%+ YoY on Prime Video ad-tier and sponsored listings", "Market Share", 0.68, "High-margin ad revenue provides meaningful operating leverage."),
        ("Rising ocean freight rates create modest Q4 logistics cost headwind", "Macro & Costs", -0.29, "Fuel and shipping surcharges partially offset by warehouse automation."),
        ("Amazon expands same-day pharmacy and grocery delivery footprint in key metros", "Product Launch", 0.48, "Higher basket frequency strengthens Prime ecosystem lock-in."),
    ],
    "META": [
        ("AI-driven Advantage+ ad targeting drives higher ROAS and impression pricing growth", "Earnings Beat", 0.85, "AI recommendation models directly translate into ad monetization gains."),
        ("Open-weight Llama ecosystem gains widespread developer adoption across enterprise clouds", "AI Infrastructure", 0.67, "Ecosystem standardization lowers inference costs and attracts AI talent."),
        ("Reality Labs operating losses widen as next-gen AR glasses R&D ramps up", "Guidance & Capex", -0.34, "Heavy hardware investment persists, though core Family of Apps funds capex easily."),
        ("Meta raises full-year infrastructure capex outlook to build gigawatt AI training clusters", "Guidance & Capex", 0.26, "Aggressive compute buildout signals confidence in AI monetization runway."),
        ("WhatsApp Business messaging monetization accelerates across emerging markets", "Market Share", 0.62, "Click-to-message ads emerge as an incremental multi-billion revenue pillar."),
    ],
    "AMD": [
        ("AMD Instinct MI-series AI accelerators secure expanded cloud provider deployments", "AI Infrastructure", 0.81, "Data center GPU revenue ramp provides second-source momentum in AI compute."),
        ("EPYC server CPU market share reaches new high against legacy enterprise incumbents", "Market Share", 0.74, "High core-count efficiency wins cloud and enterprise refresh cycles."),
        ("Embedded and gaming segment softness tempers near-term consolidated gross margin", "Guidance & Capex", -0.38, "Cyclical inventory digestion offsets part of data center strength."),
        ("ROCm software stack update narrows inference latency gap on large language models", "Product Launch", 0.59, "Software tooling improvements reduce switching friction for AI developers."),
        ("Semiconductor sector pullback pressures high-beta chipmakers after strong rally", "Macro & Costs", -0.41, "Profit-taking and yield moves drive elevated short-term volatility."),
    ],
    "TSLA": [
        ("Tesla energy storage deployments hit record gigawatt-hour quarter with strong margins", "Earnings Beat", 0.73, "Megapack scale adds a higher-margin buffer alongside automotive sales."),
        ("FSD v13 neural network update demonstrates smoother urban autonomous interventions", "Product Launch", 0.64, "Software take-rate and robotaxi expectations drive valuation premium."),
        ("EV price incentives in Europe and China weigh on quarterly automotive gross margin", "Macro & Costs", -0.49, "Competitive pricing pressure offsets manufacturing cost reductions."),
        ("Delivery figures miss aggressive whisper estimates amid factory retooling downtime", "Guidance & Capex", -0.57, "Temporary line upgrades slowed output, though management guides recovery."),
        ("Cybertruck production ramp turns gross-margin positive for the first time", "Operational Milestone", 0.58, "Manufacturing yield improvements ease early ramp losses."),
    ],
    "JPM": [
        ("JPMorgan beats net interest income estimates on resilient loan demand and deposits", "Earnings Beat", 0.72, "Fortress balance sheet and deposit scale outperform regional peers."),
        ("Investment banking advisory and M&A pipeline rebounds sharply year-over-year", "Market Share", 0.69, "Capital markets revival boosts fee-based non-interest revenue."),
        ("Credit card delinquency normalization prompts slight uptick in loan loss reserves", "Macro & Costs", -0.31, "Consumer credit remains manageable but bears monitoring if unemployment rises."),
        ("Management warns of potential net interest income compression under rate-cut cycle", "Guidance & Capex", -0.26, "Lower policy rates may trim asset yields, partially offset by deal activity."),
        ("JPMorgan deploys generative AI research assistant across wealth management advisors", "AI Infrastructure", 0.54, "Internal AI automation improves advisor productivity and client coverage."),
    ],
    "LLY": [
        ("Eli Lilly incretin GLP-1 portfolio posts surging prescription growth across regions", "Earnings Beat", 0.87, "Demand continues to outpace supply as manufacturing expansion comes online."),
        ("Phase 3 oral metabolic candidate meets primary efficacy and safety endpoints", "Product Launch", 0.83, "Oral formulation could significantly expand addressable patient population."),
        ("Additional manufacturing facility expansion requires higher near-term capital outlays", "Guidance & Capex", 0.31, "Supply debottlenecking supports multi-year volume growth."),
        ("Payor formulary negotiations spark debate over long-term net pricing discounts", "Regulatory & Policy", -0.39, "Volume expansion expected to outweigh modest net price concessions."),
        ("Alzheimer's therapy commercial rollout tracks steadily with diagnostic center readiness", "Market Share", 0.51, "Specialty pipeline diversifies revenue beyond metabolic franchise."),
    ],
}

POSITIVE_LEXICON = {
    "beats", "beat", "surge", "surging", "record", "growth", "expands", "accelerates",
    "boosts", "strong", "wins", "milestone", "outperform", "rebounds", "positive",
    "higher", "gain", "gains", "adoption", "upside", "resilient", "efficiency",
}
NEGATIVE_LEXICON = {
    "miss", "misses", "uncertainty", "outage", "losses", "widen", "softness",
    "pullback", "pressure", "weigh", "downtime", "disrupts", "antitrust", "overhang",
    "warning", "warns", "headwind", "compression", "delinquency", "risk", "debate",
}


def compute_sma(values: List[float], window: int, idx: int) -> float:
    start = max(0, idx - window + 1)
    subset = values[start : idx + 1]
    return round(sum(subset) / len(subset), 2)


def compute_rsi(closes: List[float], idx: int, period: int = 14) -> float:
    if idx == 0:
        return 50.0
    start = max(1, idx - period + 1)
    gains: List[float] = []
    losses: List[float] = []
    for i in range(start, idx + 1):
        delta = closes[i] - closes[i - 1]
        if delta >= 0:
            gains.append(delta)
            losses.append(0.0)
        else:
            gains.append(0.0)
            losses.append(abs(delta))
    avg_gain = sum(gains) / len(gains)
    avg_loss = sum(losses) / len(losses)
    if avg_loss == 0:
        return 82.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 2)


def generate_trading_dates(end_date: dt.date, num_days: int = 180) -> List[dt.date]:
    dates: List[dt.date] = []
    cursor = end_date
    while len(dates) < num_days:
        if cursor.weekday() < 5:  # Mon-Fri trading calendar approximation
            dates.append(cursor)
        cursor -= dt.timedelta(days=1)
    dates.reverse()
    return dates


def fetch_live_ohlcv(ticker: str, days: int = 210) -> Optional[List[Dict[str, Any]]]:
    if yf is None:
        return None
    try:
        hist = yf.Ticker(ticker).history(period="9mo", interval="1d", auto_adjust=False)
        if hist is None or hist.empty:
            return None
        rows: List[Dict[str, Any]] = []
        for ts, row in hist.tail(days).iterrows():
            rows.append(
                {
                    "date": ts.date(),
                    "open": float(row["Open"]),
                    "high": float(row["High"]),
                    "low": float(row["Low"]),
                    "close": float(row["Close"]),
                    "volume": int(row["Volume"]),
                }
            )
        return rows if len(rows) >= 30 else None
    except Exception:
        return None


def generate_synthetic_ohlcv(company: Dict[str, Any], dates: List[dt.date], seed: int) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    price = company["base_price"] * rng.uniform(0.86, 0.96)
    daily_drift = company["annual_drift"] / 252.0
    daily_vol = company["annual_vol"] / math.sqrt(252.0)
    avg_vol = company["avg_volume"]

    rows: List[Dict[str, Any]] = []
    regime_bias = 0.0

    for i, trade_date in enumerate(dates):
        if i % 25 == 0:
            regime_bias = rng.uniform(-0.0015, 0.0022)
        shock = rng.gauss(daily_drift + regime_bias, daily_vol)
        open_price = price * (1.0 + rng.gauss(0.0, daily_vol * 0.25))
        close_price = max(5.0, price * math.exp(shock))
        intraday_range = abs(rng.gauss(daily_vol * 0.85, daily_vol * 0.35))
        high_price = max(open_price, close_price) * (1.0 + intraday_range * 0.65)
        low_price = min(open_price, close_price) * (1.0 - intraday_range * 0.65)

        # Spike volume on large absolute price moves
        move_intensity = abs(close_price - open_price) / max(open_price, 1.0)
        vol_multiplier = rng.lognormvariate(0.0, 0.24) * (1.0 + move_intensity * 12.0)
        volume = int(max(100_000, avg_vol * vol_multiplier))

        rows.append(
            {
                "date": trade_date,
                "open": round(open_price, 2),
                "high": round(high_price, 2),
                "low": round(low_price, 2),
                "close": round(close_price, 2),
                "volume": volume,
            }
        )
        price = close_price

    return rows


def enrich_market_rows(company: Dict[str, Any], raw_bars: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    closes = [b["close"] for b in raw_bars]
    volumes = [b["volume"] for b in raw_bars]
    high_52w = max(b["high"] for b in raw_bars)
    low_52w = min(b["low"] for b in raw_bars)

    enriched: List[Dict[str, Any]] = []
    daily_returns: List[float] = []

    for i, bar in enumerate(raw_bars):
        prev_close = closes[i - 1] if i > 0 else bar["open"]
        daily_return_pct = ((bar["close"] - prev_close) / prev_close) * 100.0 if prev_close else 0.0
        daily_returns.append(daily_return_pct)

        sma_20 = compute_sma(closes, 20, i)
        sma_50 = compute_sma(closes, 50, i)
        rsi_14 = compute_rsi(closes, i, 14)

        vol_slice = volumes[max(0, i - 19) : i + 1]
        vol_ma_20 = sum(vol_slice) / len(vol_slice)
        volume_spike_ratio = round(bar["volume"] / vol_ma_20, 2) if vol_ma_20 > 0 else 1.0

        ret_slice = daily_returns[max(0, i - 19) : i + 1]
        vol_20d_ann = round(statistics.pstdev(ret_slice) * math.sqrt(252), 2) if len(ret_slice) > 1 else 0.0

        typical_price = round((bar["high"] + bar["low"] + bar["close"]) / 3.0, 2)
        trend_signal = "Bullish" if sma_20 >= sma_50 else "Bearish"

        enriched.append(
            {
                "date": bar["date"].isoformat(),
                "ticker": company["ticker"],
                "company_name": company["company_name"],
                "sector": company["sector"],
                "industry": company["industry"],
                "open": round(bar["open"], 2),
                "high": round(bar["high"], 2),
                "low": round(bar["low"], 2),
                "close": round(bar["close"], 2),
                "adj_close": round(bar["close"], 2),
                "volume": bar["volume"],
                "typical_price": typical_price,
                "daily_return_pct": round(daily_return_pct, 2),
                "sma_20": sma_20,
                "sma_50": sma_50,
                "rsi_14": rsi_14,
                "volume_ma_20": int(round(vol_ma_20)),
                "volume_spike_ratio": volume_spike_ratio,
                "volatility_20d_pct": vol_20d_ann,
                "trend_signal": trend_signal,
                "high_52w": round(high_52w, 2),
                "low_52w": round(low_52w, 2),
                "market_cap_b": company["market_cap_b"],
                "pe_ratio": company["pe_ratio"],
                "eps": company["eps"],
                "revenue_growth_yoy_pct": company["revenue_growth_yoy_pct"],
                "profit_margin_pct": company["profit_margin_pct"],
                "debt_to_equity": company["debt_to_equity"],
                "beta": company["beta"],
                "dividend_yield_pct": company["dividend_yield_pct"],
            }
        )
    return enriched


def score_headline_lexicon(headline: str, prior_score: Optional[float] = None) -> float:
    tokens = {tok.strip(".,:;!?()'\"").lower() for tok in headline.split()}
    pos_hits = len(tokens & POSITIVE_LEXICON)
    neg_hits = len(tokens & NEGATIVE_LEXICON)
    lex_score = (pos_hits - neg_hits) * 0.25
    if prior_score is not None:
        blended = 0.75 * prior_score + 0.25 * max(-1.0, min(1.0, lex_score))
        return round(max(-0.98, min(0.98, blended)), 2)
    return round(max(-0.95, min(0.95, lex_score)), 2)


def classify_sentiment(score: float) -> str:
    if score >= 0.20:
        return "Bullish"
    if score <= -0.20:
        return "Bearish"
    return "Neutral"


def call_llm_for_sentiment(
    ticker: str,
    headline: str,
    provider: str,
) -> Optional[Dict[str, Any]]:
    """
    Calls OpenAI or Gemini REST API when API keys are provided in environment variables.
    Returns None cleanly if keys are missing or network is unavailable.
    """
    prompt = (
        f"You are a senior equity research analyst. Analyze this news headline for {ticker}:\n"
        f"Headline: \"{headline}\"\n\n"
        "Respond strictly as compact JSON with keys:\n"
        '{"sentiment_score": <float -1.0 to 1.0>, '
        '"sentiment_label": "<Bullish|Neutral|Bearish>", '
        '"catalyst_category": "<short 2-3 word tag>", '
        '"ai_insight": "<1 concise sentence under 24 words>"}'
    )

    if provider == "openai" and os.getenv("OPENAI_API_KEY"):
        url = "https://api.openai.com/v1/chat/completions"
        payload = {
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}",
            "Content-Type": "application/json",
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                content = data["choices"][0]["message"]["content"]
                return json.loads(content)
        except (urllib.error.URLError, KeyError, json.JSONDecodeError, TimeoutError):
            return None

    if provider == "gemini" and os.getenv("GEMINI_API_KEY"):
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={os.environ['GEMINI_API_KEY']}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)
        except (urllib.error.URLError, KeyError, json.JSONDecodeError, TimeoutError):
            return None

    return None


def build_sentiment_dataset(
    market_rows_by_ticker: Dict[str, List[Dict[str, Any]]],
    use_llm: bool = False,
) -> List[Dict[str, Any]]:
    provider = os.getenv("LLM_PROVIDER", "openai").lower()
    if os.getenv("GEMINI_API_KEY") and not os.getenv("OPENAI_API_KEY"):
        provider = "gemini"

    sentiment_rows: List[Dict[str, Any]] = []
    sources = ["Reuters", "Bloomberg", "Financial Times", "WSJ", "CNBC", "MarketWatch"]
    rng = random.Random(2026)

    for company in COMPANY_UNIVERSE:
        ticker = company["ticker"]
        bars = market_rows_by_ticker[ticker]
        recent_bars = bars[-45:]
        latest = bars[-1]
        first_30d = bars[-30] if len(bars) >= 30 else bars[0]
        return_30d = round(((latest["close"] - first_30d["close"]) / first_30d["close"]) * 100.0, 2)

        templates = NEWS_TEMPLATES[ticker]
        # Sample 8 news events over the last 45 trading days per ticker (80 records total)
        sample_indices = sorted(rng.sample(range(len(recent_bars)), k=min(8, len(recent_bars))))

        for idx_pos, bar_idx in enumerate(sample_indices):
            headline, catalyst, base_score, base_insight = templates[idx_pos % len(templates)]
            bar = recent_bars[bar_idx]
            source = sources[(idx_pos + len(ticker)) % len(sources)]

            llm_result = call_llm_for_sentiment(ticker, headline, provider) if use_llm else None

            if llm_result:
                score = round(float(llm_result.get("sentiment_score", base_score)), 2)
                label = str(llm_result.get("sentiment_label", classify_sentiment(score)))
                catalyst_tag = str(llm_result.get("catalyst_category", catalyst))
                insight = str(llm_result.get("ai_insight", base_insight))
                engine = f"llm-{provider}"
            else:
                jitter = rng.uniform(-0.06, 0.06)
                score = score_headline_lexicon(headline, base_score + jitter)
                label = classify_sentiment(score)
                catalyst_tag = catalyst
                insight = base_insight
                engine = "local-nlp-lexicon"

            confidence = round(min(0.97, 0.72 + abs(score) * 0.24), 2)
            executive_summary = (
                f"{company['company_name']} ({ticker}) shows {latest['trend_signal'].lower()} momentum "
                f"with a {return_30d:+.1f}% 30D move, RSI at {latest['rsi_14']:.1f}, and {label.lower()} "
                f"catalyst focus on {catalyst_tag}."
            )

            sentiment_rows.append(
                {
                    "news_id": f"{ticker}-{bar['date'].replace('-', '')}-{idx_pos + 1}",
                    "date": bar["date"],
                    "ticker": ticker,
                    "company_name": company["company_name"],
                    "sector": company["sector"],
                    "news_source": source,
                    "headline": headline,
                    "catalyst_category": catalyst_tag,
                    "sentiment_score": score,
                    "sentiment_label": label,
                    "confidence_score": confidence,
                    "same_day_return_pct": bar["daily_return_pct"],
                    "volume_spike_ratio": bar["volume_spike_ratio"],
                    "ai_insight": insight,
                    "executive_summary": executive_summary,
                    "analysis_engine": engine,
                }
            )

    sentiment_rows.sort(key=lambda r: (r["date"], r["ticker"]), reverse=True)
    return sentiment_rows


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def run_pipeline(mode: str = "auto", days: int = 180, end_date_str: str = "2026-12-04") -> Tuple[int, int]:
    end_date = dt.date.fromisoformat(end_date_str)
    trading_dates = generate_trading_dates(end_date=end_date, num_days=days)

    all_market_rows: List[Dict[str, Any]] = []
    market_by_ticker: Dict[str, List[Dict[str, Any]]] = {}

    live_hits = 0
    for idx, company in enumerate(COMPANY_UNIVERSE):
        ticker = company["ticker"]
        raw_bars = None
        if mode in ("auto", "live"):
            raw_bars = fetch_live_ohlcv(ticker, days=days)
            if raw_bars is not None:
                live_hits += 1

        if raw_bars is None:
            raw_bars = generate_synthetic_ohlcv(company, trading_dates, seed=202600 + idx * 17)

        enriched = enrich_market_rows(company, raw_bars)
        market_by_ticker[ticker] = enriched
        all_market_rows.extend(enriched)

    all_market_rows.sort(key=lambda r: (r["date"], r["ticker"]))
    use_llm = bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")) and mode != "synthetic"
    sentiment_rows = build_sentiment_dataset(market_by_ticker, use_llm=use_llm)

    write_csv(MARKET_CSV_PATH, all_market_rows)
    write_csv(SENTIMENT_CSV_PATH, sentiment_rows)

    print(
        f"[stock_ai_pipeline] Generated {len(all_market_rows)} market rows -> {MARKET_CSV_PATH.name} "
        f"(live tickers: {live_hits}/{len(COMPANY_UNIVERSE)})"
    )
    print(
        f"[stock_ai_pipeline] Generated {len(sentiment_rows)} AI sentiment rows -> {SENTIMENT_CSV_PATH.name} "
        f"(LLM API active: {use_llm})"
    )
    return len(all_market_rows), len(sentiment_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Powered Stock Market Intelligence Pipeline")
    parser.add_argument(
        "--mode",
        choices=["auto", "synthetic", "live"],
        default=os.getenv("STOCK_PIPELINE_MODE", "auto"),
        help="Data acquisition mode (default: auto)",
    )
    parser.add_argument("--days", type=int, default=180, help="Number of trading days to process")
    parser.add_argument("--end-date", default="2026-12-04", help="End date in YYYY-MM-DD format")
    args = parser.parse_args()
    run_pipeline(mode=args.mode, days=args.days, end_date_str=args.end_date)


if __name__ == "__main__":
    main()
