"""
AI-Powered Stock Market Intelligence Pipeline (India NIFTY 50 + Global)
=======================================================================
Fetches (via yfinance when available) or generates realistic 2026 market OHLCV
data, technical indicators, company financials, and AI news sentiment across the
Indian Market Top 50 (NIFTY 50) and optional US equities.

Sentiment Engines Supported:
  1. Local Hugging Face FinBERT (ProsusAI/finbert) when transformers + cache exist
  2. OpenAI / Gemini REST APIs when OPENAI_API_KEY or GEMINI_API_KEY is set
  3. Fast local financial NLP lexicon fallback

Outputs clean, Power BI, SQL & Mobile-App ready CSV files:
  - stock_market_data.csv
  - stock_ai_sentiment.csv
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import gc
import json
import math
import os
import random
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from market_universes import COMMODITIES_UNIVERSE, US_TOP100_UNIVERSE

_YF_MOD = None
_YF_TRIED = False


def _get_yf():
    """Lazy-import yfinance so app startup binds the HTTP port immediately."""
    global _YF_MOD, _YF_TRIED
    if not _YF_TRIED:
        _YF_TRIED = True
        try:
            import yfinance as _yf  # type: ignore

            _YF_MOD = _yf
        except ImportError:
            _YF_MOD = None
    return _YF_MOD


BASE_DIR = Path(__file__).resolve().parent
MARKET_CSV_PATH = BASE_DIR / "stock_market_data.csv"
SENTIMENT_CSV_PATH = BASE_DIR / "stock_ai_sentiment.csv"

# Indian Market Top 50 (NIFTY 50 NSE bellwethers, INR prices & INR Billion market caps)
INDIA_TOP50_UNIVERSE: List[Dict[str, Any]] = [
    {"ticker": "RELIANCE.NS", "company_name": "Reliance Industries Ltd.", "sector": "Energy & Oil-to-Chemicals", "industry": "Integrated Oil, Telecom & Retail", "currency": "INR", "base_price": 1315.0, "annual_drift": 0.16, "annual_vol": 0.24, "avg_volume": 12_800_000, "market_cap_b": 17800.0, "pe_ratio": 25.8, "eps": 51.0, "revenue_growth_yoy_pct": 11.4, "profit_margin_pct": 8.9, "debt_to_equity": 0.41, "beta": 1.05, "dividend_yield_pct": 0.38},
    {"ticker": "TCS.NS", "company_name": "Tata Consultancy Services Ltd.", "sector": "Information Technology", "industry": "IT Services & Consulting", "currency": "INR", "base_price": 4180.0, "annual_drift": 0.14, "annual_vol": 0.21, "avg_volume": 2_450_000, "market_cap_b": 15120.0, "pe_ratio": 30.2, "eps": 138.4, "revenue_growth_yoy_pct": 7.6, "profit_margin_pct": 19.4, "debt_to_equity": 0.08, "beta": 0.78, "dividend_yield_pct": 1.45},
    {"ticker": "HDFCBANK.NS", "company_name": "HDFC Bank Ltd.", "sector": "Financial Services", "industry": "Private Sector Banking", "currency": "INR", "base_price": 1790.0, "annual_drift": 0.15, "annual_vol": 0.20, "avg_volume": 16_200_000, "market_cap_b": 13650.0, "pe_ratio": 19.6, "eps": 91.3, "revenue_growth_yoy_pct": 14.2, "profit_margin_pct": 21.5, "debt_to_equity": 1.15, "beta": 0.94, "dividend_yield_pct": 1.09},
    {"ticker": "BHARTIARTL.NS", "company_name": "Bharti Airtel Ltd.", "sector": "Telecommunications", "industry": "Telecom & Digital Services", "currency": "INR", "base_price": 1640.0, "annual_drift": 0.24, "annual_vol": 0.25, "avg_volume": 6_900_000, "market_cap_b": 9350.0, "pe_ratio": 52.4, "eps": 31.3, "revenue_growth_yoy_pct": 18.8, "profit_margin_pct": 11.6, "debt_to_equity": 1.82, "beta": 0.89, "dividend_yield_pct": 0.49},
    {"ticker": "ICICIBANK.NS", "company_name": "ICICI Bank Ltd.", "sector": "Financial Services", "industry": "Private Sector Banking", "currency": "INR", "base_price": 1310.0, "annual_drift": 0.18, "annual_vol": 0.21, "avg_volume": 13_400_000, "market_cap_b": 9220.0, "pe_ratio": 18.9, "eps": 69.3, "revenue_growth_yoy_pct": 16.5, "profit_margin_pct": 24.8, "debt_to_equity": 1.08, "beta": 0.98, "dividend_yield_pct": 0.76},
    {"ticker": "INFY.NS", "company_name": "Infosys Ltd.", "sector": "Information Technology", "industry": "IT Services & Consulting", "currency": "INR", "base_price": 1895.0, "annual_drift": 0.16, "annual_vol": 0.24, "avg_volume": 6_400_000, "market_cap_b": 7860.0, "pe_ratio": 28.4, "eps": 66.7, "revenue_growth_yoy_pct": 6.8, "profit_margin_pct": 16.9, "debt_to_equity": 0.09, "beta": 0.86, "dividend_yield_pct": 2.05},
    {"ticker": "SBIN.NS", "company_name": "State Bank of India", "sector": "Financial Services", "industry": "Public Sector Banking", "currency": "INR", "base_price": 845.0, "annual_drift": 0.17, "annual_vol": 0.27, "avg_volume": 15_900_000, "market_cap_b": 7540.0, "pe_ratio": 10.6, "eps": 79.7, "revenue_growth_yoy_pct": 13.8, "profit_margin_pct": 16.2, "debt_to_equity": 1.42, "beta": 1.18, "dividend_yield_pct": 1.62},
    {"ticker": "HINDUNILVR.NS", "company_name": "Hindustan Unilever Ltd.", "sector": "FMCG", "industry": "Personal & Household Care", "currency": "INR", "base_price": 2480.0, "annual_drift": 0.10, "annual_vol": 0.18, "avg_volume": 1_850_000, "market_cap_b": 5825.0, "pe_ratio": 55.1, "eps": 45.0, "revenue_growth_yoy_pct": 4.9, "profit_margin_pct": 16.7, "debt_to_equity": 0.03, "beta": 0.54, "dividend_yield_pct": 1.69},
    {"ticker": "ITC.NS", "company_name": "ITC Ltd.", "sector": "FMCG", "industry": "Diversified FMCG & Hotels", "currency": "INR", "base_price": 478.0, "annual_drift": 0.13, "annual_vol": 0.19, "avg_volume": 14_200_000, "market_cap_b": 5980.0, "pe_ratio": 28.6, "eps": 16.7, "revenue_growth_yoy_pct": 8.2, "profit_margin_pct": 28.4, "debt_to_equity": 0.01, "beta": 0.62, "dividend_yield_pct": 2.88},
    {"ticker": "LT.NS", "company_name": "Larsen & Toubro Ltd.", "sector": "Capital Goods & Infra", "industry": "Engineering & Construction", "currency": "INR", "base_price": 3680.0, "annual_drift": 0.19, "annual_vol": 0.24, "avg_volume": 2_350_000, "market_cap_b": 5060.0, "pe_ratio": 35.4, "eps": 103.9, "revenue_growth_yoy_pct": 17.5, "profit_margin_pct": 6.4, "debt_to_equity": 1.24, "beta": 1.12, "dividend_yield_pct": 0.76},
    {"ticker": "HCLTECH.NS", "company_name": "HCL Technologies Ltd.", "sector": "Information Technology", "industry": "IT Services & Engineering", "currency": "INR", "base_price": 1845.0, "annual_drift": 0.18, "annual_vol": 0.24, "avg_volume": 2_900_000, "market_cap_b": 5010.0, "pe_ratio": 29.1, "eps": 63.4, "revenue_growth_yoy_pct": 8.4, "profit_margin_pct": 14.8, "debt_to_equity": 0.08, "beta": 0.84, "dividend_yield_pct": 2.82},
    {"ticker": "BAJFINANCE.NS", "company_name": "Bajaj Finance Ltd.", "sector": "Financial Services", "industry": "Consumer NBFC", "currency": "INR", "base_price": 7120.0, "annual_drift": 0.17, "annual_vol": 0.28, "avg_volume": 1_250_000, "market_cap_b": 4410.0, "pe_ratio": 28.8, "eps": 247.2, "revenue_growth_yoy_pct": 24.6, "profit_margin_pct": 25.1, "debt_to_equity": 3.45, "beta": 1.26, "dividend_yield_pct": 0.51},
    {"ticker": "SUNPHARMA.NS", "company_name": "Sun Pharmaceutical Industries Ltd.", "sector": "Healthcare & Pharma", "industry": "Specialty & Generic Pharma", "currency": "INR", "base_price": 1825.0, "annual_drift": 0.21, "annual_vol": 0.22, "avg_volume": 2_400_000, "market_cap_b": 4380.0, "pe_ratio": 38.6, "eps": 47.3, "revenue_growth_yoy_pct": 12.9, "profit_margin_pct": 20.8, "debt_to_equity": 0.05, "beta": 0.65, "dividend_yield_pct": 0.74},
    {"ticker": "MARUTI.NS", "company_name": "Maruti Suzuki India Ltd.", "sector": "Automobile", "industry": "Passenger Vehicles", "currency": "INR", "base_price": 11950.0, "annual_drift": 0.14, "annual_vol": 0.23, "avg_volume": 580_000, "market_cap_b": 3760.0, "pe_ratio": 26.2, "eps": 456.1, "revenue_growth_yoy_pct": 10.6, "profit_margin_pct": 9.8, "debt_to_equity": 0.02, "beta": 0.88, "dividend_yield_pct": 1.05},
    {"ticker": "M&M.NS", "company_name": "Mahindra & Mahindra Ltd.", "sector": "Automobile", "industry": "SUVs & Farm Equipment", "currency": "INR", "base_price": 3020.0, "annual_drift": 0.24, "annual_vol": 0.28, "avg_volume": 3_100_000, "market_cap_b": 3755.0, "pe_ratio": 31.4, "eps": 96.2, "revenue_growth_yoy_pct": 16.4, "profit_margin_pct": 8.9, "debt_to_equity": 0.68, "beta": 1.14, "dividend_yield_pct": 0.70},
    {"ticker": "KOTAKBANK.NS", "company_name": "Kotak Mahindra Bank Ltd.", "sector": "Financial Services", "industry": "Private Sector Banking", "currency": "INR", "base_price": 1810.0, "annual_drift": 0.13, "annual_vol": 0.22, "avg_volume": 4_600_000, "market_cap_b": 3595.0, "pe_ratio": 19.2, "eps": 94.3, "revenue_growth_yoy_pct": 12.8, "profit_margin_pct": 22.6, "debt_to_equity": 0.74, "beta": 0.92, "dividend_yield_pct": 0.11},
    {"ticker": "AXISBANK.NS", "company_name": "Axis Bank Ltd.", "sector": "Financial Services", "industry": "Private Sector Banking", "currency": "INR", "base_price": 1185.0, "annual_drift": 0.15, "annual_vol": 0.24, "avg_volume": 9_400_000, "market_cap_b": 3665.0, "pe_ratio": 13.8, "eps": 85.9, "revenue_growth_yoy_pct": 13.5, "profit_margin_pct": 20.1, "debt_to_equity": 1.28, "beta": 1.09, "dividend_yield_pct": 0.08},
    {"ticker": "TITAN.NS", "company_name": "Titan Company Ltd.", "sector": "Consumer Durables", "industry": "Jewellery & Watches", "currency": "INR", "base_price": 3420.0, "annual_drift": 0.15, "annual_vol": 0.25, "avg_volume": 1_350_000, "market_cap_b": 3035.0, "pe_ratio": 79.4, "eps": 43.1, "revenue_growth_yoy_pct": 19.2, "profit_margin_pct": 6.8, "debt_to_equity": 1.32, "beta": 0.91, "dividend_yield_pct": 0.32},
    {"ticker": "ONGC.NS", "company_name": "Oil & Natural Gas Corporation Ltd.", "sector": "Energy & Oil-to-Chemicals", "industry": "Upstream Oil & Gas", "currency": "INR", "base_price": 268.0, "annual_drift": 0.14, "annual_vol": 0.31, "avg_volume": 21_500_000, "market_cap_b": 3370.0, "pe_ratio": 7.6, "eps": 35.3, "revenue_growth_yoy_pct": 5.4, "profit_margin_pct": 7.9, "debt_to_equity": 0.48, "beta": 1.24, "dividend_yield_pct": 4.58},
    {"ticker": "NTPC.NS", "company_name": "NTPC Ltd.", "sector": "Power & Utilities", "industry": "Thermal & Renewable Power", "currency": "INR", "base_price": 388.0, "annual_drift": 0.18, "annual_vol": 0.25, "avg_volume": 14_800_000, "market_cap_b": 3760.0, "pe_ratio": 17.8, "eps": 21.8, "revenue_growth_yoy_pct": 9.1, "profit_margin_pct": 11.4, "debt_to_equity": 1.38, "beta": 1.02, "dividend_yield_pct": 2.06},
    {"ticker": "ULTRACEMCO.NS", "company_name": "UltraTech Cement Ltd.", "sector": "Construction Materials", "industry": "Cement & Building Materials", "currency": "INR", "base_price": 11420.0, "annual_drift": 0.16, "annual_vol": 0.23, "avg_volume": 420_000, "market_cap_b": 3300.0, "pe_ratio": 44.8, "eps": 254.9, "revenue_growth_yoy_pct": 8.8, "profit_margin_pct": 9.7, "debt_to_equity": 0.22, "beta": 0.87, "dividend_yield_pct": 0.61},
    {"ticker": "TATAMOTORS.NS", "company_name": "Tata Motors Ltd.", "sector": "Automobile", "industry": "Commercial, EV & JLR", "currency": "INR", "base_price": 842.0, "annual_drift": 0.15, "annual_vol": 0.34, "avg_volume": 14_600_000, "market_cap_b": 3100.0, "pe_ratio": 10.4, "eps": 81.0, "revenue_growth_yoy_pct": 11.7, "profit_margin_pct": 7.2, "debt_to_equity": 0.94, "beta": 1.36, "dividend_yield_pct": 0.71},
    {"ticker": "ASIANPAINT.NS", "company_name": "Asian Paints Ltd.", "sector": "Consumer Durables", "industry": "Decorative Coatings", "currency": "INR", "base_price": 2540.0, "annual_drift": 0.08, "annual_vol": 0.22, "avg_volume": 1_900_000, "market_cap_b": 2435.0, "pe_ratio": 51.2, "eps": 49.6, "revenue_growth_yoy_pct": 2.4, "profit_margin_pct": 13.8, "debt_to_equity": 0.14, "beta": 0.71, "dividend_yield_pct": 1.31},
    {"ticker": "WIPRO.NS", "company_name": "Wipro Ltd.", "sector": "Information Technology", "industry": "IT Services & Consulting", "currency": "INR", "base_price": 575.0, "annual_drift": 0.14, "annual_vol": 0.25, "avg_volume": 8_200_000, "market_cap_b": 3010.0, "pe_ratio": 25.4, "eps": 22.6, "revenue_growth_yoy_pct": 3.8, "profit_margin_pct": 13.5, "debt_to_equity": 0.21, "beta": 0.95, "dividend_yield_pct": 0.87},
    {"ticker": "COALINDIA.NS", "company_name": "Coal India Ltd.", "sector": "Metals & Mining", "industry": "Coal & Mineral Mining", "currency": "INR", "base_price": 438.0, "annual_drift": 0.15, "annual_vol": 0.28, "avg_volume": 11_200_000, "market_cap_b": 2700.0, "pe_ratio": 7.9, "eps": 55.4, "revenue_growth_yoy_pct": 6.2, "profit_margin_pct": 24.5, "debt_to_equity": 0.07, "beta": 1.08, "dividend_yield_pct": 5.82},
    {"ticker": "ADANIENT.NS", "company_name": "Adani Enterprises Ltd.", "sector": "Metals & Conglomerate", "industry": "Infrastructure & New Energy", "currency": "INR", "base_price": 2610.0, "annual_drift": 0.17, "annual_vol": 0.43, "avg_volume": 2_850_000, "market_cap_b": 3015.0, "pe_ratio": 64.2, "eps": 40.7, "revenue_growth_yoy_pct": 15.8, "profit_margin_pct": 4.9, "debt_to_equity": 1.48, "beta": 1.78, "dividend_yield_pct": 0.05},
    {"ticker": "ADANIPORTS.NS", "company_name": "Adani Ports and SEZ Ltd.", "sector": "Services & Logistics", "industry": "Ports & Maritime Logistics", "currency": "INR", "base_price": 1295.0, "annual_drift": 0.20, "annual_vol": 0.34, "avg_volume": 4_100_000, "market_cap_b": 2795.0, "pe_ratio": 27.6, "eps": 46.9, "revenue_growth_yoy_pct": 19.4, "profit_margin_pct": 33.2, "debt_to_equity": 0.86, "beta": 1.45, "dividend_yield_pct": 0.46},
    {"ticker": "POWERGRID.NS", "company_name": "Power Grid Corporation of India Ltd.", "sector": "Power & Utilities", "industry": "Power Transmission", "currency": "INR", "base_price": 326.0, "annual_drift": 0.15, "annual_vol": 0.22, "avg_volume": 13_100_000, "market_cap_b": 3030.0, "pe_ratio": 19.1, "eps": 17.1, "revenue_growth_yoy_pct": 6.4, "profit_margin_pct": 33.8, "debt_to_equity": 1.39, "beta": 0.85, "dividend_yield_pct": 3.45},
    {"ticker": "BAJAJFINSV.NS", "company_name": "Bajaj Finserv Ltd.", "sector": "Financial Services", "industry": "Financial Holdings & Insurance", "currency": "INR", "base_price": 1685.0, "annual_drift": 0.16, "annual_vol": 0.26, "avg_volume": 2_100_000, "market_cap_b": 2690.0, "pe_ratio": 31.5, "eps": 53.5, "revenue_growth_yoy_pct": 21.1, "profit_margin_pct": 7.6, "debt_to_equity": 2.95, "beta": 1.22, "dividend_yield_pct": 0.06},
    {"ticker": "NESTLEIND.NS", "company_name": "Nestle India Ltd.", "sector": "FMCG", "industry": "Packaged Foods & Beverages", "currency": "INR", "base_price": 2310.0, "annual_drift": 0.11, "annual_vol": 0.18, "avg_volume": 950_000, "market_cap_b": 2225.0, "pe_ratio": 68.9, "eps": 33.5, "revenue_growth_yoy_pct": 7.1, "profit_margin_pct": 16.4, "debt_to_equity": 0.09, "beta": 0.51, "dividend_yield_pct": 1.18},
    {"ticker": "JSWSTEEL.NS", "company_name": "JSW Steel Ltd.", "sector": "Metals & Mining", "industry": "Integrated Steel", "currency": "INR", "base_price": 985.0, "annual_drift": 0.16, "annual_vol": 0.30, "avg_volume": 3_400_000, "market_cap_b": 2410.0, "pe_ratio": 28.4, "eps": 34.7, "revenue_growth_yoy_pct": 7.9, "profit_margin_pct": 5.2, "debt_to_equity": 1.04, "beta": 1.31, "dividend_yield_pct": 0.74},
    {"ticker": "TATASTEEL.NS", "company_name": "Tata Steel Ltd.", "sector": "Metals & Mining", "industry": "Integrated Steel", "currency": "INR", "base_price": 152.0, "annual_drift": 0.15, "annual_vol": 0.33, "avg_volume": 38_500_000, "market_cap_b": 1895.0, "pe_ratio": 34.6, "eps": 4.4, "revenue_growth_yoy_pct": 4.8, "profit_margin_pct": 3.1, "debt_to_equity": 0.96, "beta": 1.41, "dividend_yield_pct": 2.36},
    {"ticker": "HINDALCO.NS", "company_name": "Hindalco Industries Ltd.", "sector": "Metals & Mining", "industry": "Aluminium & Copper", "currency": "INR", "base_price": 668.0, "annual_drift": 0.18, "annual_vol": 0.31, "avg_volume": 5_600_000, "market_cap_b": 1500.0, "pe_ratio": 13.6, "eps": 49.1, "revenue_growth_yoy_pct": 9.5, "profit_margin_pct": 5.8, "debt_to_equity": 0.54, "beta": 1.34, "dividend_yield_pct": 0.52},
    {"ticker": "GRASIM.NS", "company_name": "Grasim Industries Ltd.", "sector": "Construction Materials", "industry": "Chemicals, Cement & Paints", "currency": "INR", "base_price": 2645.0, "annual_drift": 0.16, "annual_vol": 0.24, "avg_volume": 920_000, "market_cap_b": 1795.0, "pe_ratio": 31.8, "eps": 83.2, "revenue_growth_yoy_pct": 12.1, "profit_margin_pct": 4.6, "debt_to_equity": 0.88, "beta": 0.99, "dividend_yield_pct": 0.38},
    {"ticker": "TECHM.NS", "company_name": "Tech Mahindra Ltd.", "sector": "Information Technology", "industry": "IT & Telecom Software", "currency": "INR", "base_price": 1690.0, "annual_drift": 0.17, "annual_vol": 0.26, "avg_volume": 2_450_000, "market_cap_b": 1650.0, "pe_ratio": 41.2, "eps": 41.0, "revenue_growth_yoy_pct": 4.5, "profit_margin_pct": 7.8, "debt_to_equity": 0.08, "beta": 0.94, "dividend_yield_pct": 2.36},
    {"ticker": "INDUSINDBK.NS", "company_name": "IndusInd Bank Ltd.", "sector": "Financial Services", "industry": "Private Sector Banking", "currency": "INR", "base_price": 1065.0, "annual_drift": 0.11, "annual_vol": 0.33, "avg_volume": 5_200_000, "market_cap_b": 830.0, "pe_ratio": 10.9, "eps": 97.7, "revenue_growth_yoy_pct": 9.8, "profit_margin_pct": 15.6, "debt_to_equity": 1.12, "beta": 1.38, "dividend_yield_pct": 1.54},
    {"ticker": "CIPLA.NS", "company_name": "Cipla Ltd.", "sector": "Healthcare & Pharma", "industry": "Pharmaceuticals", "currency": "INR", "base_price": 1525.0, "annual_drift": 0.17, "annual_vol": 0.22, "avg_volume": 1_950_000, "market_cap_b": 1230.0, "pe_ratio": 27.9, "eps": 54.7, "revenue_growth_yoy_pct": 10.4, "profit_margin_pct": 16.9, "debt_to_equity": 0.02, "beta": 0.58, "dividend_yield_pct": 0.85},
    {"ticker": "DRREDDY.NS", "company_name": "Dr. Reddy's Laboratories Ltd.", "sector": "Healthcare & Pharma", "industry": "Specialty & Generic Pharma", "currency": "INR", "base_price": 1265.0, "annual_drift": 0.15, "annual_vol": 0.21, "avg_volume": 1_850_000, "market_cap_b": 1055.0, "pe_ratio": 19.8, "eps": 63.9, "revenue_growth_yoy_pct": 11.8, "profit_margin_pct": 18.6, "debt_to_equity": 0.07, "beta": 0.56, "dividend_yield_pct": 0.63},
    {"ticker": "APOLLOHOSP.NS", "company_name": "Apollo Hospitals Enterprise Ltd.", "sector": "Healthcare & Pharma", "industry": "Hospitals & Diagnostics", "currency": "INR", "base_price": 7180.0, "annual_drift": 0.21, "annual_vol": 0.25, "avg_volume": 480_000, "market_cap_b": 1030.0, "pe_ratio": 78.5, "eps": 91.5, "revenue_growth_yoy_pct": 16.2, "profit_margin_pct": 6.4, "debt_to_equity": 0.62, "beta": 0.84, "dividend_yield_pct": 0.22},
    {"ticker": "EICHERMOT.NS", "company_name": "Eicher Motors Ltd.", "sector": "Automobile", "industry": "Two-Wheelers & Commercial", "currency": "INR", "base_price": 4960.0, "annual_drift": 0.18, "annual_vol": 0.24, "avg_volume": 650_000, "market_cap_b": 1360.0, "pe_ratio": 31.2, "eps": 159.0, "revenue_growth_yoy_pct": 13.1, "profit_margin_pct": 24.4, "debt_to_equity": 0.02, "beta": 0.89, "dividend_yield_pct": 1.03},
    {"ticker": "HEROMOTOCO.NS", "company_name": "Hero MotoCorp Ltd.", "sector": "Automobile", "industry": "Two-Wheelers", "currency": "INR", "base_price": 4720.0, "annual_drift": 0.14, "annual_vol": 0.25, "avg_volume": 740_000, "market_cap_b": 945.0, "pe_ratio": 22.1, "eps": 213.6, "revenue_growth_yoy_pct": 11.3, "profit_margin_pct": 10.9, "debt_to_equity": 0.03, "beta": 0.86, "dividend_yield_pct": 2.96},
    {"ticker": "BAJAJ-AUTO.NS", "company_name": "Bajaj Auto Ltd.", "sector": "Automobile", "industry": "Two-Wheelers & EVs", "currency": "INR", "base_price": 9180.0, "annual_drift": 0.19, "annual_vol": 0.27, "avg_volume": 620_000, "market_cap_b": 2565.0, "pe_ratio": 32.6, "eps": 281.6, "revenue_growth_yoy_pct": 17.8, "profit_margin_pct": 16.8, "debt_to_equity": 0.04, "beta": 0.91, "dividend_yield_pct": 0.87},
    {"ticker": "BPCL.NS", "company_name": "Bharat Petroleum Corporation Ltd.", "sector": "Energy & Oil-to-Chemicals", "industry": "Refining & Marketing", "currency": "INR", "base_price": 308.0, "annual_drift": 0.14, "annual_vol": 0.32, "avg_volume": 12_400_000, "market_cap_b": 1335.0, "pe_ratio": 8.4, "eps": 36.7, "revenue_growth_yoy_pct": 4.9, "profit_margin_pct": 3.4, "debt_to_equity": 0.64, "beta": 1.21, "dividend_yield_pct": 6.80},
    {"ticker": "BRITANNIA.NS", "company_name": "Britannia Industries Ltd.", "sector": "FMCG", "industry": "Packaged Foods", "currency": "INR", "base_price": 5120.0, "annual_drift": 0.11, "annual_vol": 0.19, "avg_volume": 440_000, "market_cap_b": 1235.0, "pe_ratio": 55.8, "eps": 91.8, "revenue_growth_yoy_pct": 6.4, "profit_margin_pct": 12.6, "debt_to_equity": 0.52, "beta": 0.55, "dividend_yield_pct": 1.43},
    {"ticker": "TATACONSUM.NS", "company_name": "Tata Consumer Products Ltd.", "sector": "FMCG", "industry": "Beverages & Staples", "currency": "INR", "base_price": 995.0, "annual_drift": 0.15, "annual_vol": 0.22, "avg_volume": 2_100_000, "market_cap_b": 985.0, "pe_ratio": 68.4, "eps": 14.5, "revenue_growth_yoy_pct": 13.7, "profit_margin_pct": 8.4, "debt_to_equity": 0.16, "beta": 0.74, "dividend_yield_pct": 0.78},
    {"ticker": "SBILIFE.NS", "company_name": "SBI Life Insurance Company Ltd.", "sector": "Financial Services", "industry": "Life Insurance", "currency": "INR", "base_price": 1560.0, "annual_drift": 0.16, "annual_vol": 0.22, "avg_volume": 1_550_000, "market_cap_b": 1565.0, "pe_ratio": 69.2, "eps": 22.5, "revenue_growth_yoy_pct": 18.4, "profit_margin_pct": 2.9, "debt_to_equity": 0.00, "beta": 0.79, "dividend_yield_pct": 0.17},
    {"ticker": "HDFCLIFE.NS", "company_name": "HDFC Life Insurance Company Ltd.", "sector": "Financial Services", "industry": "Life Insurance", "currency": "INR", "base_price": 668.0, "annual_drift": 0.14, "annual_vol": 0.23, "avg_volume": 3_400_000, "market_cap_b": 1435.0, "pe_ratio": 82.4, "eps": 8.1, "revenue_growth_yoy_pct": 16.9, "profit_margin_pct": 2.4, "debt_to_equity": 0.06, "beta": 0.81, "dividend_yield_pct": 0.30},
    {"ticker": "TRENT.NS", "company_name": "Trent Ltd.", "sector": "Retail & Consumer Services", "industry": "Apparel & Value Retail", "currency": "INR", "base_price": 6740.0, "annual_drift": 0.29, "annual_vol": 0.35, "avg_volume": 1_150_000, "market_cap_b": 2395.0, "pe_ratio": 124.5, "eps": 54.1, "revenue_growth_yoy_pct": 41.2, "profit_margin_pct": 10.1, "debt_to_equity": 0.38, "beta": 1.19, "dividend_yield_pct": 0.05},
    {"ticker": "BEL.NS", "company_name": "Bharat Electronics Ltd.", "sector": "Capital Goods & Infra", "industry": "Aerospace & Defence Electronics", "currency": "INR", "base_price": 312.0, "annual_drift": 0.26, "annual_vol": 0.32, "avg_volume": 24_500_000, "market_cap_b": 2280.0, "pe_ratio": 47.6, "eps": 6.6, "revenue_growth_yoy_pct": 22.8, "profit_margin_pct": 20.4, "debt_to_equity": 0.01, "beta": 1.25, "dividend_yield_pct": 0.71},
    {"ticker": "SHRIRAMFIN.NS", "company_name": "Shriram Finance Ltd.", "sector": "Financial Services", "industry": "Vehicle & MSME NBFC", "currency": "INR", "base_price": 3090.0, "annual_drift": 0.21, "annual_vol": 0.29, "avg_volume": 1_650_000, "market_cap_b": 1160.0, "pe_ratio": 14.8, "eps": 208.8, "revenue_growth_yoy_pct": 20.5, "profit_margin_pct": 21.3, "debt_to_equity": 3.85, "beta": 1.18, "dividend_yield_pct": 1.46},
]

US_TOP10_UNIVERSE: List[Dict[str, Any]] = [
    {"ticker": "NVDA", "company_name": "NVIDIA Corporation", "sector": "Technology", "industry": "Semiconductors", "currency": "USD", "base_price": 138.50, "annual_drift": 0.34, "annual_vol": 0.42, "avg_volume": 48_500_000, "market_cap_b": 3420.0, "pe_ratio": 46.8, "eps": 2.96, "revenue_growth_yoy_pct": 68.4, "profit_margin_pct": 54.2, "debt_to_equity": 0.14, "beta": 1.68, "dividend_yield_pct": 0.03},
    {"ticker": "AAPL", "company_name": "Apple Inc.", "sector": "Technology", "industry": "Consumer Electronics", "currency": "USD", "base_price": 228.00, "annual_drift": 0.16, "annual_vol": 0.23, "avg_volume": 41_200_000, "market_cap_b": 3490.0, "pe_ratio": 33.4, "eps": 6.83, "revenue_growth_yoy_pct": 9.8, "profit_margin_pct": 26.4, "debt_to_equity": 1.45, "beta": 1.21, "dividend_yield_pct": 0.44},
    {"ticker": "MSFT", "company_name": "Microsoft Corporation", "sector": "Technology", "industry": "Cloud & Enterprise Software", "currency": "USD", "base_price": 438.00, "annual_drift": 0.19, "annual_vol": 0.22, "avg_volume": 21_400_000, "market_cap_b": 3260.0, "pe_ratio": 35.1, "eps": 12.48, "revenue_growth_yoy_pct": 16.2, "profit_margin_pct": 35.8, "debt_to_equity": 0.29, "beta": 0.91, "dividend_yield_pct": 0.72},
    {"ticker": "GOOGL", "company_name": "Alphabet Inc.", "sector": "Communication Services", "industry": "Internet & AI Platforms", "currency": "USD", "base_price": 184.00, "annual_drift": 0.21, "annual_vol": 0.26, "avg_volume": 24_800_000, "market_cap_b": 2280.0, "pe_ratio": 24.6, "eps": 7.48, "revenue_growth_yoy_pct": 14.9, "profit_margin_pct": 27.9, "debt_to_equity": 0.09, "beta": 1.05, "dividend_yield_pct": 0.43},
    {"ticker": "AMZN", "company_name": "Amazon.com, Inc.", "sector": "Consumer Discretionary", "industry": "E-Commerce & Cloud", "currency": "USD", "base_price": 210.00, "annual_drift": 0.22, "annual_vol": 0.28, "avg_volume": 36_500_000, "market_cap_b": 2210.0, "pe_ratio": 39.2, "eps": 5.36, "revenue_growth_yoy_pct": 12.6, "profit_margin_pct": 9.4, "debt_to_equity": 0.58, "beta": 1.15, "dividend_yield_pct": 0.00},
]

SECTOR_NEWS_TEMPLATES: Dict[str, List[Tuple[str, str, float, str]]] = {
    "Financial Services": [
        ("{company} posts strong quarterly credit growth with resilient net interest margins", "Earnings Beat", 0.78, "Healthy CASA deposit traction and benign asset quality support RoA expansion."),
        ("RBI liquidity stance keeps funding costs steady across leading {sector} lenders", "RBI & Macro", 0.46, "Stable policy corridor aids treasury gains and retail disbursement momentum."),
        ("Unsecured retail credit normalization prompts conservative provisioning review", "Asset Quality", -0.34, "Higher credit-cost buffers guard balance sheet stability though near-term PAT moderates."),
        ("Digital banking and UPI merchant ecosystem drives fee income acceleration at {company}", "Digital Growth", 0.67, "Cross-sell velocity improves cost-to-income ratio across urban and semi-urban branches."),
    ],
    "Information Technology": [
        ("{company} wins multi-year GenAI cloud transformation deal across North America and BFSI", "Deal Wins", 0.82, "Large TCV orderbook strengthens FY27 revenue visibility and utilization rates."),
        ("Enterprise AI copilot and platform modernization pipeline expands sequentially at {company}", "AI Infrastructure", 0.74, "Higher offshore mix and automation preserve operating EBIT margins."),
        ("Discretionary IT spending caution in European telecom tempers near-term constant-currency guidance", "Guidance & Capex", -0.31, "Deal ramp delays weigh modestly on short-term billing despite healthy pipeline."),
        ("Attrition moderates to multi-quarter lows as {company} scales AI-ready engineering talent", "Margin Lever", 0.54, "Lower subcontracting expenses cushion wage revision cycles."),
    ],
    "Energy & Oil-to-Chemicals": [
        ("{company} green energy capex and retail expansion drive diversified cash flow growth", "Capex & Expansion", 0.72, "New-energy giga-complex milestones complement steady O2C and consumer cash flows."),
        ("Refining cracks and domestic fuel marketing margins strengthen sequentially", "Margin Beat", 0.64, "Improved Singapore GRM spreads lift upstream and downstream realizations."),
        ("Global crude price volatility creates short-term inventory valuation headwinds", "Macro & Costs", -0.29, "Upstream realizations face sensitivity to Brent swings and windfall tax reviews."),
        ("Domestic gas production and telecom ARPU expansion bolster {company} EBITDA", "Earnings Beat", 0.79, "Multi-engine earnings mix cushions cyclical commodity movements."),
    ],
    "FMCG": [
        ("Rural volume recovery accelerates for {company} on improving monsoon and festive demand", "Volume Growth", 0.71, "Distribution expansion in tier-3 towns supports steady mid-single-digit volume uptick."),
        ("Premiumization in packaged foods and personal care expands gross margins at {company}", "Margin Beat", 0.66, "Favorable product mix offsets selective brand marketing investments."),
        ("Palm oil and agri-commodity inflation pressures near-term operating margins", "Macro & Costs", -0.36, "Gradual price hikes may lag raw material spikes over the next one to two quarters."),
        ("{company} launches quick-commerce focused packs to capture urban impulse demand", "Market Share", 0.52, "D2C and q-commerce channel share crosses double digits."),
    ],
    "Automobile": [
        ("{company} reports record monthly SUV and EV wholesale dispatches ahead of festive season", "Sales Momentum", 0.81, "Strong SUV order backlog and EV adoption improve average selling prices."),
        ("Operating leverage and softer steel costs lift EBITDA margins at {company}", "Earnings Beat", 0.75, "Higher capacity utilization supports free cash flow generation."),
        ("Higher dealer inventory and discount incentives weigh on entry-level segment margins", "Macro & Costs", -0.38, "Promotional rebates could temper margin upside in mass-market models."),
        ("Export shipments rebound across Latin America and ASEAN markets for {company}", "Export Growth", 0.62, "Diversified export mix reduces domestic cyclicality."),
    ],
    "Healthcare & Pharma": [
        ("{company} receives USFDA approval for complex specialty formulation with limited competition", "Regulatory Win", 0.84, "High-margin US specialty ramp boosts consolidated EBITDA trajectory."),
        ("Domestic chronic therapy portfolio outperforms Indian pharma market growth", "Market Share", 0.69, "Strong brand equity in cardiac and metabolic segments anchors steady cash flows."),
        ("USFDA plant inspection observations trigger remediation focus at manufacturing unit", "Regulatory & Policy", -0.45, "Timely CAPA closure remains key to protecting upcoming product launches."),
        ("R&D pipeline milestones in biosimilars and GLP-1 therapies bolster long-term outlook", "Product Launch", 0.72, "Specialty pipeline sustains valuation premium over generic peers."),
    ],
    "Capital Goods & Infra": [
        ("{company} secures landmark domestic infrastructure and defence electronics order inflow", "Orderbook Win", 0.85, "Record book-to-bill ratio provides multi-year execution visibility."),
        ("Government capex acceleration in power grid and railways boosts {company} execution", "Policy Tailwind", 0.76, "Working capital discipline strengthens return on equity."),
        ("Commodity and site-execution delays create minor quarterly margin variance", "Operational Risk", -0.25, "Fixed-price contract mix requires tight supply chain control."),
        ("Indigenization mandate opens high-margin defence and aerospace export avenues", "Market Share", 0.78, "Make-in-India defence pipeline drives structural earnings upgrade."),
    ],
    "Power & Utilities": [
        ("{company} commissions new solar and transmission capacity under regulated ROE framework", "Capacity Growth", 0.74, "Regulated asset base expansion ensures predictable double-digit earnings growth."),
        ("Peak national power demand lifts plant load factors and merchant realizations", "Demand Surge", 0.68, "Grid modernization capex accelerates renewable evacuation."),
        ("Higher equipment lead times slightly push back renewable commissioning schedule", "Guidance & Capex", -0.22, "Minor timing shift without impacting long-term PPA returns."),
        ("Battery storage and green hydrogen pilots position {company} for energy transition", "AI & CleanTech", 0.59, "Strategic clean-energy pivot supports ESG institutional flows."),
    ],
    "Metals & Mining": [
        ("Domestic infrastructure steel demand and safeguard duties support realizations at {company}", "Policy Tailwind", 0.67, "Strong India construction cycle offsets global steel export softness."),
        ("Value-added aluminium and copper downstream mix expands EBITDA per tonne", "Margin Beat", 0.71, "Captive bauxite and power integration protects industry-leading cost curve."),
        ("Chinese steel export surge and softer coking coal spreads pressure quarterly margins", "Macro & Costs", -0.44, "Global pricing headwinds keep near-term earnings cyclical."),
        ("Brownfield capacity expansion stays on track to lift FY27 volume run-rate", "Capex & Expansion", 0.55, "Scale efficiencies improve leverage metrics over medium term."),
    ],
    "Precious Metals": [
        ("{company} gains on central bank bullion accumulation and safe-haven inflows", "Safe-Haven Demand", 0.79, "Rate-cut expectations and reserve diversification support precious metal momentum."),
        ("Festive jewellery and ETF inflows lift physical demand for {company}", "ETF Inflows", 0.72, "Institutional and retail allocation strengthens medium-term price floor."),
        ("Stronger US Dollar index and rising Treasury yields trigger short-term pullback in {company}", "Macro & Rates", -0.34, "Currency strength caps near-term upside despite structural central bank buying."),
        ("Industrial photovoltaic and electronics demand bolsters {company} supply deficit thesis", "Industrial Demand", 0.68, "Solar capacity buildout tightens physical silver and bullion inventories."),
    ],
    "Industrial Metals": [
        ("{company} rallies on EV grid electrification and AI data center power infrastructure demand", "Electrification Demand", 0.81, "Global copper wiring and grid upgrades create multi-year supply tightness."),
        ("Smelting tightness and mine supply disruptions tighten global {company} inventories", "Supply Deficit", 0.74, "Low exchange warehouse stocks keep forward curves well supported."),
        ("Softer manufacturing PMI readings weigh briefly on industrial metal sentiment", "Macro & PMI", -0.32, "Cyclical industrial slowdown induces short-term consolidation."),
        ("{company} benefits from domestic infrastructure capex and renewable grid expansion", "Policy Tailwind", 0.69, "Long-term decarbonization demand underpins structural pricing."),
    ],
    "Energy Commodities": [
        ("{company} advances on disciplined OPEC+ supply management and seasonal inventory draws", "Supply Tightness", 0.64, "Drawdowns in commercial stockpiles support near-term energy spreads."),
        ("LNG export demand and winter heating forecasts boost {company} momentum", "Demand Surge", 0.71, "Power generation and industrial gas burn tighten regional balances."),
        ("Higher non-OPEC production and demand caution weigh on {company} futures", "Macro & Supply", -0.38, "Spare capacity buffers limit sustained upside breakouts."),
        ("Refinery throughput recovery strengthens short-term crack spreads", "Refining Demand", 0.54, "Steady transport fuel consumption stabilizes energy pricing."),
    ],
    "Digital Assets": [
        ("{company} surges on institutional spot ETF inflows and corporate treasury adoption", "Institutional Flow", 0.84, "Sustained ETF accumulation tightens liquid exchange supply."),
        ("Network upgrade milestones and Layer-2 activity reach record highs for {company}", "Network Growth", 0.76, "Rising on-chain fee velocity underscores ecosystem utility."),
        ("Macro risk-off volatility and leveraged liquidations spark sharp pullback in {company}", "Volatility & Macro", -0.46, "High beta to global liquidity drives wide intraday swings."),
        ("Regulatory clarity across major financial hubs supports {company} custody expansion", "Regulatory Tailwind", 0.66, "Traditional wealth platforms expand digital asset allocations."),
    ],
    "Technology": [
        ("{company} beats Wall Street estimates as enterprise AI infrastructure demand accelerates", "AI Infrastructure", 0.85, "Strong hyperscaler and enterprise software bookings lift forward guidance."),
        ("{company} expands next-generation cloud and silicon roadmap with major partner wins", "Product Launch", 0.76, "High gross margins and software attach deepen competitive moat."),
        ("Export controls and elevated AI capex depreciation prompt near-term margin caution", "Regulatory & Capex", -0.31, "Valuation sensitivity rises ahead of next quarterly guidance update."),
        ("Recurring subscription ARR and operating cash flow hit new highs at {company}", "Earnings Beat", 0.78, "Disciplined opex offsets accelerated R&D investment."),
    ],
    "Financials": [
        ("{company} tops earnings estimates on resilient net interest income and fee rebound", "Earnings Beat", 0.75, "Capital markets revival and payment volume growth lift ROE."),
        ("Record card spend and wealth net new assets strengthen {company} growth outlook", "Market Share", 0.68, "Fee-based diversification cushions interest rate cycle shifts."),
        ("Consumer credit reserve build and rate-cut trajectory weigh on NII outlook", "Macro & Rates", -0.28, "Normalized delinquency trends remain manageable across prime tiers."),
        ("{company} deploys generative AI underwriting and fraud-detection automation", "AI Infrastructure", 0.59, "Operating efficiency gains support long-term margin expansion."),
    ],
    "Healthcare": [
        ("{company} reports surging specialty therapy sales and raises full-year EPS guidance", "Earnings Beat", 0.82, "Strong prescription volume growth offsets patent cliff concerns."),
        ("FDA approval and positive Phase 3 clinical readout boost {company} pipeline value", "Product Launch", 0.80, "Label expansion unlocks multi-billion addressable market."),
        ("Pricing reform negotiations and payer rebates create near-term margin overhang", "Regulatory & Policy", -0.35, "Volume growth expected to offset modest net price compression."),
        ("MedTech surgical robotics and diagnostics demand accelerates sequentially", "Market Share", 0.66, "Procedure normalization drives recurring consumable revenue."),
    ],
    "Communication Services": [
        ("{company} AI ad-targeting improvements drive higher monetization and operating margins", "Earnings Beat", 0.81, "Higher engagement and ad conversion lift free cash flow."),
        ("Cloud AI platform adoption and streaming subscriber gains beat consensus for {company}", "Market Share", 0.73, "Operating leverage pushes segment profitability higher."),
        ("Antitrust proceedings and elevated content/AI capex weigh on near-term multiple", "Regulatory & Capex", -0.36, "Long-term platform dominance remains intact despite legal headlines."),
        ("{company} expands connected-TV and enterprise AI developer ecosystem", "Product Launch", 0.62, "Diversified revenue streams strengthen earnings durability."),
    ],
    "Consumer Discretionary": [
        ("{company} posts strong comparable sales growth and margin expansion across key regions", "Earnings Beat", 0.74, "Fulfillment efficiencies and brand strength lift operating income."),
        ("Omnichannel and autonomous/EV product milestones boost {company} sentiment", "Product Launch", 0.68, "Higher service attach supports long-term gross margins."),
        ("Promotional discounting and softer discretionary spending temper near-term outlook", "Macro & Costs", -0.38, "Value-seeking consumer behavior pressures average selling prices."),
        ("International expansion and loyalty membership growth lift recurring revenue", "Market Share", 0.59, "Strong repeat purchase frequency supports cash flow visibility."),
    ],
    "Consumer Staples": [
        ("{company} delivers steady volume growth and gross margin recovery on softer input costs", "Margin Beat", 0.68, "Brand pricing power sustains reliable dividend and cash generation."),
        ("Membership and private-label momentum drive market share gains at {company}", "Market Share", 0.71, "High renewal rates anchor defensive earnings profile."),
        ("Foreign exchange headwinds and volume elasticity weigh on quarterly revenue", "Macro & Costs", -0.27, "Management balances promotional investment with margin protection."),
        ("Supply chain automation lifts operating margin across North America and global units", "Operational Milestone", 0.55, "Working capital efficiency supports steady buybacks."),
    ],
    "Industrials": [
        ("{company} raises backlog outlook on aerospace, defence, and grid electrification demand", "Orderbook Win", 0.79, "Multi-year aftermarket service contracts drive high-margin visibility."),
        ("Infrastructure and data center power equipment orders accelerate at {company}", "AI Infrastructure", 0.75, "Grid modernization and industrial reshoring fuel strong book-to-bill."),
        ("Supply chain component bottlenecks and certification delays pressure deliveries", "Operational Risk", -0.37, "Execution cadence remains key to free cash flow conversion."),
        ("Automation and precision industrial upgrades expand segment operating margins", "Margin Beat", 0.63, "Pricing discipline offsets modest labor inflation."),
    ],
    "Energy": [
        ("{company} delivers strong upstream production growth and disciplined capital returns", "Earnings Beat", 0.69, "Low-breakeven basin assets support resilient dividends and buybacks."),
        ("Permian output expansion and LNG project milestones boost {company} cash flow", "Capex & Expansion", 0.64, "Integrated downstream refining cushions crude price swings."),
        ("Lower benchmark crude realizations and refining margin compression weigh on EPS", "Macro & Costs", -0.34, "Balance sheet strength protects shareholder distributions."),
        ("{company} scales carbon capture and low-carbon fuels investments", "AI & CleanTech", 0.51, "Disciplined transition capex aligns with core cash flow targets."),
    ],
    "Utilities": [
        ("{company} secures new renewable PPA contracts fueled by hyperscale data center power demand", "AI Infrastructure", 0.77, "Long-term regulated and contracted growth lifts visible EPS trajectory."),
        ("Grid resilience investments expand regulated rate base for {company}", "Capex & Expansion", 0.66, "Predictable cash flows support consistent dividend growth."),
        ("Higher borrowing costs and storm restoration expenses weigh on quarterly earnings", "Macro & Rates", -0.26, "Constructive regulatory recovery mitigates long-term impact."),
        ("Clean energy storage pipeline reaches record gigawatt backlog", "Capacity Growth", 0.62, "Decarbonization policy incentives accelerate project IRRs."),
    ],
    "Materials": [
        ("{company} expands industrial gas and electronics backlog with higher on-site pricing", "Margin Beat", 0.72, "Long-term take-or-pay contracts ensure stable cash flow resilience."),
        ("Semiconductor and clean-hydrogen supply agreements boost {company} project pipeline", "Orderbook Win", 0.68, "Disciplined capital allocation drives steady ROCE expansion."),
        ("Soft European industrial activity tempers merchant volume growth", "Macro & Costs", -0.24, "Productivity programs offset cyclical demand pockets."),
        ("Pricing execution and network density sustain industry-leading EBITDA margins", "Earnings Beat", 0.64, "Defensive industrial business model outperforms peers."),
    ],
    "Default": [
        ("{company} delivers ahead-of-consensus quarterly revenue and margin expansion", "Earnings Beat", 0.76, "Strong domestic execution and cost discipline drive upward earnings revisions."),
        ("Store network and supply chain expansion boosts market share for {company}", "Market Share", 0.69, "Operating leverage supports healthy return on capital employed."),
        ("Input cost fluctuations and competitive intensity prompt cautious near-term outlook", "Macro & Costs", -0.33, "Management prioritizes volume resilience while guarding operating margins."),
        ("{company} accelerates AI-driven demand forecasting and omnichannel analytics", "AI Infrastructure", 0.58, "Inventory turns improve across core urban clusters."),
    ],
}

POSITIVE_LEXICON = {
    "beats", "beat", "surge", "record", "growth", "expands", "accelerates", "strong",
    "wins", "approval", "outperforms", "rebound", "landmark", "strengthen", "resilient",
    "lift", "lifts", "bolster", "boosts", "milestone", "moderates", "recovery",
}
NEGATIVE_LEXICON = {
    "caution", "delays", "volatility", "headwinds", "pressures", "pressure", "weigh",
    "observations", "trigger", "softness", "cyclical", "inflation", "risk", "variance",
}

_FINBERT_PIPE = None
_FINBERT_TRIED = False
_HEADLINE_SCORE_CACHE: Dict[str, Tuple[float, str, float]] = {}


def get_finbert_pipeline():
    global _FINBERT_PIPE, _FINBERT_TRIED
    if _FINBERT_TRIED:
        return _FINBERT_PIPE
    _FINBERT_TRIED = True
    if os.getenv("DISABLE_FINBERT", "0") == "1" or (os.getenv("RENDER") and os.getenv("ENABLE_FINBERT", "0") != "1"):
        return None
    try:
        from transformers import (  # type: ignore
            AutoModelForSequenceClassification,
            AutoTokenizer,
            pipeline as hf_pipeline,
        )

        try:
            tok = AutoTokenizer.from_pretrained("ProsusAI/finbert", local_files_only=True)
            mdl = AutoModelForSequenceClassification.from_pretrained("ProsusAI/finbert", local_files_only=True)
        except Exception:
            tok = AutoTokenizer.from_pretrained("ProsusAI/finbert")
            mdl = AutoModelForSequenceClassification.from_pretrained("ProsusAI/finbert")
        _FINBERT_PIPE = hf_pipeline(
            "sentiment-analysis",
            model=mdl,
            tokenizer=tok,
            device=-1,
        )
    except Exception:
        _FINBERT_PIPE = None
    return _FINBERT_PIPE


def score_batch_with_finbert(headlines: List[str]) -> Optional[List[Tuple[float, str, float]]]:
    if not headlines:
        return None
    uncached = [h[:512] for h in headlines if h[:512] not in _HEADLINE_SCORE_CACHE]
    if uncached:
        pipe = get_finbert_pipeline()
        if pipe is None:
            return None
        try:
            outputs = pipe(uncached, batch_size=32, truncation=True)
            for key, out in zip(uncached, outputs):
                raw_label = str(out.get("label", "neutral")).lower()
                conf = float(out.get("score", 0.75))
                if "pos" in raw_label:
                    val = (round(min(0.96, 0.35 + 0.60 * conf), 2), "Bullish", round(conf, 2))
                elif "neg" in raw_label:
                    val = (round(-min(0.96, 0.35 + 0.60 * conf), 2), "Bearish", round(conf, 2))
                else:
                    val = (round((conf - 0.5) * 0.15, 2), "Neutral", round(conf, 2))
                _HEADLINE_SCORE_CACHE[key] = val
        except Exception:
            return None
    return [_HEADLINE_SCORE_CACHE[h[:512]] for h in headlines]


def score_with_finbert(headline: str) -> Optional[Tuple[float, str, float]]:
    pipe = get_finbert_pipeline()
    if pipe is None:
        return None
    try:
        out = pipe(headline[:512])[0]
        raw_label = str(out.get("label", "neutral")).lower()
        conf = float(out.get("score", 0.75))
        if "pos" in raw_label:
            return round(min(0.96, 0.35 + 0.60 * conf), 2), "Bullish", round(conf, 2)
        if "neg" in raw_label:
            return round(-min(0.96, 0.35 + 0.60 * conf), 2), "Bearish", round(conf, 2)
        return round((conf - 0.5) * 0.15, 2), "Neutral", round(conf, 2)
    except Exception:
        return None


def compute_sma(values: List[float], window: int, idx: int) -> float:
    start = max(0, idx - window + 1)
    subset = values[start : idx + 1]
    return round(sum(subset) / len(subset), 2)


def compute_ema_series(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    emas: List[float] = [values[0]]
    for val in values[1:]:
        emas.append(val * k + emas[-1] * (1.0 - k))
    return emas


def compute_rsi(closes: List[float], idx: int, period: int = 14) -> float:
    if idx == 0:
        return 50.0
    start = max(1, idx - period + 1)
    gains: List[float] = []
    losses: List[float] = []
    for i in range(start, idx + 1):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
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
        if cursor.weekday() < 5:
            dates.append(cursor)
        cursor -= dt.timedelta(days=1)
    dates.reverse()
    return dates


def fetch_batch_live_ohlcv(tickers: List[str], days: int = 180) -> Dict[str, List[Dict[str, Any]]]:
    """Batch-downloads OHLCV for all tickers concurrently using yfinance."""
    yf_mod = _get_yf()
    if yf_mod is None or not tickers:
        return {}
    results: Dict[str, List[Dict[str, Any]]] = {}
    try:
        df = yf_mod.download(
            tickers=tickers,
            period="9mo",
            interval="1d",
            group_by="ticker",
            threads=True,
            progress=False,
            auto_adjust=False,
        )
        if df is None or df.empty:
            return {}
        multi = hasattr(df.columns, "levels")
        for t in tickers:
            try:
                sub = df[t] if multi else df
                sub = sub.dropna(subset=["Close"]).tail(days)
                if len(sub) < 30:
                    continue
                bars: List[Dict[str, Any]] = []
                for ts, row in sub.iterrows():
                    bars.append(
                        {
                            "date": ts.date(),
                            "open": float(row["Open"]),
                            "high": float(row["High"]),
                            "low": float(row["Low"]),
                            "close": float(row["Close"]),
                            "volume": int(row["Volume"]) if not math.isnan(float(row["Volume"])) else 0,
                        }
                    )
                if len(bars) >= 30:
                    results[t] = bars
            except Exception:
                continue
    except Exception:
        return {}
    return results


def fetch_live_ohlcv(ticker: str, days: int = 180) -> Optional[List[Dict[str, Any]]]:
    yf_mod = _get_yf()
    if yf_mod is None:
        return None
    try:
        hist = yf_mod.Ticker(ticker).history(period="9mo", interval="1d", auto_adjust=False)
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


LIVE_QUOTE_TTL_SEC = max(30, int(os.getenv("LIVE_QUOTE_TTL_SEC", "180") or "180"))
_LIVE_QUOTE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_LIVE_QUOTE_LOCK = threading.RLock()
_BG_REFRESH_LOCK = threading.Lock()
_BG_REFRESH_RUNNING = False
_EARNINGS_CACHE: Dict[str, Tuple[float, Optional[str]]] = {}
_EARNINGS_LOCK = threading.RLock()
_BG_EARNINGS_RUNNING = False
_EARNINGS_TTL_SEC = 21600
_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def _currency_for_ticker(ticker: str) -> str:
    t = str(ticker or "").strip().upper()
    return "INR" if t.endswith((".NS", ".BO")) else "USD"


def _build_quote_record(
    ticker: str,
    bars: List[Dict[str, Any]],
    data_source: str,
    latest_override: Optional[float] = None,
    prev_override: Optional[float] = None,
    as_of_iso: Optional[str] = None,
    company_name: Optional[str] = None,
    exchange: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if not bars:
        return None
    clean_bars = [b for b in bars if b.get("close") is not None and float(b["close"]) > 0]
    if not clean_bars:
        return None
    last_bar = clean_bars[-1]
    latest_price = float(latest_override) if (latest_override and latest_override > 0) else float(last_bar["close"])
    if len(clean_bars) >= 2:
        prev_close = float(clean_bars[-2]["close"])
    elif prev_override and prev_override > 0:
        prev_close = float(prev_override)
    else:
        prev_close = float(last_bar.get("open") or latest_price)

    day_change = round(latest_price - prev_close, 4) if prev_close > 0 else 0.0
    day_change_pct = round(((latest_price - prev_close) / prev_close) * 100.0, 2) if prev_close > 0 else 0.0
    return {
        "ticker": ticker.upper(),
        "company_name": (company_name or ticker.upper()).strip(),
        "exchange": (exchange or "").strip(),
        "close": round(latest_price, 2),
        "open": round(float(last_bar.get("open") or latest_price), 2),
        "high": round(float(last_bar.get("high") or latest_price), 2),
        "low": round(float(last_bar.get("low") or latest_price), 2),
        "prev_close": round(prev_close, 2),
        "day_change": round(day_change, 2),
        "day_change_pct": day_change_pct,
        "daily_return_pct": day_change_pct,
        "volume": int(last_bar.get("volume") or 0),
        "currency": _currency_for_ticker(ticker),
        "date": str(last_bar["date"]),
        "as_of": as_of_iso or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "data_source": data_source,
        "is_stale": False,
        "recent_bars": [
            {
                "date": str(b["date"]),
                "open": round(float(b["open"]), 2),
                "high": round(float(b["high"]), 2),
                "low": round(float(b["low"]), 2),
                "close": round(float(b["close"]), 2),
                "volume": int(b.get("volume") or 0),
            }
            for b in clean_bars[-30:]
        ],
    }


def _fetch_yahoo_v8_quote(ticker: str) -> Optional[Dict[str, Any]]:
    """Secondary per-symbol fallback using Yahoo Finance v8 chart JSON API."""
    t = str(ticker or "").strip().upper()
    if not t:
        return None
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(t)}?range=1mo&interval=1d"
    req = urllib.request.Request(url, headers=_BROWSER_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        res = (payload.get("chart") or {}).get("result") or []
        if not res:
            return None
        entry = res[0]
        meta = entry.get("meta") or {}
        timestamps = entry.get("timestamp") or []
        quotes = ((entry.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quotes.get("open") or []
        highs = quotes.get("high") or []
        lows = quotes.get("low") or []
        closes = quotes.get("close") or []
        volumes = quotes.get("volume") or []

        bars: List[Dict[str, Any]] = []
        for idx, ts in enumerate(timestamps):
            c = closes[idx] if idx < len(closes) else None
            if c is None or (isinstance(c, float) and math.isnan(c)) or float(c) <= 0:
                continue
            c_val = float(c)
            o_val = float(opens[idx]) if idx < len(opens) and opens[idx] is not None else c_val
            h_val = float(highs[idx]) if idx < len(highs) and highs[idx] is not None else c_val
            l_val = float(lows[idx]) if idx < len(lows) and lows[idx] is not None else c_val
            v_val = int(volumes[idx]) if idx < len(volumes) and volumes[idx] is not None else 0
            d_str = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).date().isoformat()
            bars.append({"date": d_str, "open": o_val, "high": h_val, "low": l_val, "close": c_val, "volume": v_val})

        reg_price = meta.get("regularMarketPrice")
        prev_meta = meta.get("previousClose") or meta.get("chartPreviousClose")
        mkt_ts = meta.get("regularMarketTime")
        as_of_iso = (
            dt.datetime.fromtimestamp(int(mkt_ts), tz=dt.timezone.utc).isoformat(timespec="seconds")
            if mkt_ts
            else dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        )
        return _build_quote_record(
            t,
            bars,
            data_source="yahoo_v8",
            latest_override=float(reg_price) if reg_price else None,
            prev_override=float(prev_meta) if prev_meta else None,
            as_of_iso=as_of_iso,
            company_name=str(meta.get("shortName") or meta.get("longName") or t).strip(),
            exchange=str(meta.get("fullExchangeName") or meta.get("exchangeName") or "").strip(),
        )
    except Exception:
        return None


def search_yahoo_symbols(query: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Lightweight Yahoo Finance autocomplete search with strict 3.0s timeout."""
    clean_q = str(query or "").strip()
    if len(clean_q) < 1:
        return []
    url = (
        f"https://query2.finance.yahoo.com/v1/finance/search?"
        f"q={urllib.parse.quote(clean_q)}&quotesCount={max(1, min(12, int(limit)))}&newsCount=0"
    )
    req = urllib.request.Request(url, headers=_BROWSER_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        out: List[Dict[str, Any]] = []
        for item in payload.get("quotes") or []:
            sym = str(item.get("symbol") or "").strip().upper()
            if not sym:
                continue
            qtype = str(item.get("quoteType") or "EQUITY").upper()
            if qtype not in ("EQUITY", "ETF", "INDEX", "FUTURE", "CRYPTOCURRENCY", "CURRENCY", "MUTUALFUND"):
                continue
            name = str(item.get("shortname") or item.get("longname") or sym).strip()
            exch = str(item.get("exchDisp") or item.get("exchange") or "").strip()
            out.append(
                {
                    "symbol": sym,
                    "name": name,
                    "exchange": exch,
                    "type": qtype,
                    "in_universe": False,
                }
            )
            if len(out) >= limit:
                break
        return out
    except Exception:
        return []


def _extract_yf_bars_from_df(sub: Any) -> List[Dict[str, Any]]:
    bars: List[Dict[str, Any]] = []
    if sub is None or getattr(sub, "empty", True):
        return bars
    clean = sub.dropna(subset=["Close"])
    for ts, row in clean.iterrows():
        c_val = float(row["Close"])
        if math.isnan(c_val) or c_val <= 0:
            continue
        o_val = float(row["Open"]) if not math.isnan(float(row["Open"])) else c_val
        h_val = float(row["High"]) if not math.isnan(float(row["High"])) else c_val
        l_val = float(row["Low"]) if not math.isnan(float(row["Low"])) else c_val
        v_raw = float(row["Volume"]) if "Volume" in row else 0.0
        v_val = int(v_raw) if not math.isnan(v_raw) else 0
        bars.append(
            {
                "date": ts.date().isoformat(),
                "open": o_val,
                "high": h_val,
                "low": l_val,
                "close": c_val,
                "volume": v_val,
            }
        )
    return bars


def fetch_live_quotes_batch(
    tickers: List[str],
    force_refresh: bool = False,
    max_seconds: float = 9.0,
) -> Dict[str, Dict[str, Any]]:
    """
    Unified batch-safe live quote fetcher with short TTL cache (LIVE_QUOTE_TTL_SEC)
    and a strict per-call time budget (max_seconds) so Render HTTP requests never time out.
    Primary: yfinance batch download; Secondary per-symbol fallback: Yahoo Finance v8 JSON API.
    """
    clean_tickers = []
    seen = set()
    for raw in tickers or []:
        t = str(raw or "").strip().upper()
        if t and t not in seen:
            seen.add(t)
            clean_tickers.append(t)
    if not clean_tickers:
        return {}

    now = time.time()
    deadline = time.monotonic() + max(1.5, float(max_seconds or 9.0))
    out: Dict[str, Dict[str, Any]] = {}
    missing: List[str] = []

    with _LIVE_QUOTE_LOCK:
        for t in clean_tickers:
            cached = _LIVE_QUOTE_CACHE.get(t)
            if cached:
                rec = dict(cached[1])
                rec["data_source"] = "cached"
                out[t] = rec
                if force_refresh or (now - cached[0]) >= LIVE_QUOTE_TTL_SEC:
                    missing.append(t)
            else:
                missing.append(t)

    if not missing:
        return out

    yf_mod = _get_yf()
    newly_fetched: Dict[str, Dict[str, Any]] = {}

    if yf_mod is not None:
        chunk_size = 10
        for idx in range(0, len(missing), chunk_size):
            if time.monotonic() >= deadline:
                break
            chunk = missing[idx : idx + chunk_size]
            df = None
            try:
                def _dl(ch=chunk):
                    return yf_mod.download(
                        tickers=ch if len(ch) > 1 else ch[0],
                        period="1mo",
                        interval="1d",
                        group_by="ticker",
                        threads=False,
                        progress=False,
                        auto_adjust=False,
                    )

                rem = max(1.0, deadline - time.monotonic())
                dl_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
                try:
                    fut = dl_pool.submit(_dl)
                    df = fut.result(timeout=min(4.5, rem))
                finally:
                    dl_pool.shutdown(wait=False, cancel_futures=True)
                if df is not None and not df.empty:
                    multi = hasattr(df.columns, "levels")
                    for t in chunk:
                        try:
                            sub = df[t] if multi else df
                            bars = _extract_yf_bars_from_df(sub)
                            rec = _build_quote_record(t, bars, data_source="live")
                            if rec is not None:
                                newly_fetched[t] = rec
                        except Exception:
                            continue
            except Exception:
                continue
            finally:
                del df
                gc.collect()

    still_missing = [t for t in missing if t not in newly_fetched]
    if still_missing and time.monotonic() < deadline:
        rem = max(0.5, deadline - time.monotonic())
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        futs = {pool.submit(_fetch_yahoo_v8_quote, t): t for t in still_missing}
        try:
            for fut in concurrent.futures.as_completed(futs, timeout=rem):
                t = futs[fut]
                try:
                    rec = fut.result(timeout=0.1)
                    if rec is not None:
                        newly_fetched[t] = rec
                except Exception:
                    continue
        except concurrent.futures.TimeoutError:
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    if newly_fetched:
        ts_now = time.time()
        with _LIVE_QUOTE_LOCK:
            for t, rec in newly_fetched.items():
                _LIVE_QUOTE_CACHE[t] = (ts_now, rec)
                out[t] = dict(rec)

    return out


def get_cached_quotes_snapshot(tickers: List[str]) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """Non-blocking cache read for stale-while-revalidate (<1ms)."""
    now = time.time()
    out: Dict[str, Dict[str, Any]] = {}
    stale_or_missing: List[str] = []
    with _LIVE_QUOTE_LOCK:
        for raw in tickers or []:
            t = str(raw or "").strip().upper()
            if not t:
                continue
            cached = _LIVE_QUOTE_CACHE.get(t)
            if cached:
                rec = dict(cached[1])
                rec["data_source"] = "cached"
                out[t] = rec
                if (now - cached[0]) >= LIVE_QUOTE_TTL_SEC:
                    stale_or_missing.append(t)
            else:
                stale_or_missing.append(t)
    return out, stale_or_missing


def trigger_background_quote_refresh(tickers: List[str], max_seconds: float = 10.0) -> None:
    """Single-flight background quote refresh so HTTP /api/overview never blocks."""
    global _BG_REFRESH_RUNNING
    if not tickers:
        return
    with _BG_REFRESH_LOCK:
        if _BG_REFRESH_RUNNING:
            return
        _BG_REFRESH_RUNNING = True

    def _worker() -> None:
        global _BG_REFRESH_RUNNING
        try:
            fetch_live_quotes_batch(tickers, force_refresh=True, max_seconds=max_seconds)
        except Exception:
            pass
        finally:
            with _BG_REFRESH_LOCK:
                _BG_REFRESH_RUNNING = False

    threading.Thread(target=_worker, daemon=True).start()


def fetch_live_quote(
    ticker: str,
    force_refresh: bool = False,
    max_seconds: float = 2.5,
) -> Optional[Dict[str, Any]]:
    """Single-ticker live quote with strict timeout, yfinance + Yahoo v8 fallback."""
    t = str(ticker or "").strip().upper()
    if not t:
        return None
    batch = fetch_live_quotes_batch([t], force_refresh=force_refresh, max_seconds=max_seconds)
    if t in batch:
        return batch[t]

    yf_mod = _get_yf()
    if yf_mod is not None:
        try:
            def _single():
                tk = yf_mod.Ticker(t)
                hist = tk.history(period="1mo", interval="1d", auto_adjust=False)
                bars = _extract_yf_bars_from_df(hist)
                latest_ov = None
                prev_ov = None
                try:
                    fi = tk.fast_info
                    lp = getattr(fi, "last_price", None)
                    pc = getattr(fi, "previous_close", None)
                    if lp and float(lp) > 0:
                        latest_ov = float(lp)
                    if pc and float(pc) > 0:
                        prev_ov = float(pc)
                except Exception:
                    pass
                return _build_quote_record(t, bars, data_source="live", latest_override=latest_ov, prev_override=prev_ov)

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                rec = pool.submit(_single).result(timeout=max(0.8, float(max_seconds)))
            if rec is not None:
                with _LIVE_QUOTE_LOCK:
                    _LIVE_QUOTE_CACHE[t] = (time.time(), rec)
                return dict(rec)
        except Exception:
            pass

    rec = _fetch_yahoo_v8_quote(t)
    if rec is not None:
        with _LIVE_QUOTE_LOCK:
            _LIVE_QUOTE_CACHE[t] = (time.time(), rec)
        return dict(rec)
    return None


def _fetch_single_earnings_date(ticker: str) -> Optional[str]:
    t = str(ticker or "").strip().upper()
    if not t or t.endswith("=F") or t.endswith("-USD"):
        return None
    yf_mod = _get_yf()
    if yf_mod is None:
        return None
    try:
        cal = yf_mod.Ticker(t).calendar
        if not isinstance(cal, dict):
            return None
        ed = cal.get("Earnings Date")
        if isinstance(ed, list) and ed:
            ed = ed[0]
        if isinstance(ed, dt.datetime):
            ed = ed.date()
        if isinstance(ed, dt.date):
            return ed.isoformat()
        if isinstance(ed, str) and len(ed) >= 10:
            return ed[:10]
    except Exception:
        return None
    return None


def get_cached_earnings_snapshot(tickers: List[str]) -> Tuple[Dict[str, str], List[str]]:
    now = time.time()
    out: Dict[str, str] = {}
    missing: List[str] = []
    with _EARNINGS_LOCK:
        for raw in tickers or []:
            t = str(raw or "").strip().upper()
            if not t or t.endswith("=F") or t.endswith("-USD"):
                continue
            cached = _EARNINGS_CACHE.get(t)
            if cached and (now - cached[0]) < _EARNINGS_TTL_SEC:
                if cached[1]:
                    out[t] = cached[1]
            else:
                missing.append(t)
    return out, missing


def fetch_upcoming_earnings(tickers: List[str], max_seconds: float = 2.2) -> Dict[str, str]:
    out, missing = get_cached_earnings_snapshot(tickers)
    if not missing:
        return out
    targets = missing[:8]
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    futs = {pool.submit(_fetch_single_earnings_date, t): t for t in targets}
    ts_now = time.time()
    try:
        for fut in concurrent.futures.as_completed(futs, timeout=max(0.5, float(max_seconds))):
            t = futs[fut]
            try:
                d_str = fut.result(timeout=0.1)
            except Exception:
                d_str = None
            with _EARNINGS_LOCK:
                _EARNINGS_CACHE[t] = (ts_now, d_str)
            if d_str:
                out[t] = d_str
    except concurrent.futures.TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return out


def trigger_background_earnings_fetch(tickers: List[str]) -> None:
    global _BG_EARNINGS_RUNNING
    _, missing = get_cached_earnings_snapshot(tickers)
    if not missing:
        return
    with _EARNINGS_LOCK:
        if _BG_EARNINGS_RUNNING:
            return
        _BG_EARNINGS_RUNNING = True

    def _worker() -> None:
        global _BG_EARNINGS_RUNNING
        try:
            fetch_upcoming_earnings(missing, max_seconds=6.0)
        except Exception:
            pass
        finally:
            with _EARNINGS_LOCK:
                _BG_EARNINGS_RUNNING = False

    threading.Thread(target=_worker, daemon=True).start()


def generate_synthetic_ohlcv(company: Dict[str, Any], dates: List[dt.date], seed: int) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    price = company["base_price"] * rng.uniform(0.85, 0.96)
    daily_drift = company["annual_drift"] / 252.0
    daily_vol = company["annual_vol"] / math.sqrt(252.0)
    avg_vol = company["avg_volume"]

    rows: List[Dict[str, Any]] = []
    regime_bias = 0.0
    for i, trade_date in enumerate(dates):
        if i % 24 == 0:
            regime_bias = rng.uniform(-0.0014, 0.0020)
        shock = rng.gauss(daily_drift + regime_bias, daily_vol)
        open_price = price * (1.0 + rng.gauss(0.0, daily_vol * 0.25))
        close_price = max(0.5, price * math.exp(shock))
        intraday_range = abs(rng.gauss(daily_vol * 0.85, daily_vol * 0.32))
        high_price = max(open_price, close_price) * (1.0 + intraday_range * 0.65)
        low_price = min(open_price, close_price) * (1.0 - intraday_range * 0.65)

        move_intensity = abs(close_price - open_price) / max(open_price, 1.0)
        vol_multiplier = rng.lognormvariate(0.0, 0.25) * (1.0 + move_intensity * 10.0)
        volume = int(max(50_000, avg_vol * vol_multiplier))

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
    highs = [b["high"] for b in raw_bars]
    lows = [b["low"] for b in raw_bars]
    volumes = [b["volume"] for b in raw_bars]
    high_52w = max(highs)
    low_52w = min(lows)

    ema_12 = compute_ema_series(closes, 12)
    ema_26 = compute_ema_series(closes, 26)
    macd_line_series = [e12 - e26 for e12, e26 in zip(ema_12, ema_26)]
    macd_signal_series = compute_ema_series(macd_line_series, 9)

    enriched: List[Dict[str, Any]] = []
    daily_returns: List[float] = []
    prev_sma20: Optional[float] = None
    prev_sma50: Optional[float] = None

    for i, bar in enumerate(raw_bars):
        prev_close = closes[i - 1] if i > 0 else bar["open"]
        daily_return_pct = ((bar["close"] - prev_close) / prev_close) * 100.0 if prev_close else 0.0
        daily_returns.append(daily_return_pct)

        sma_20 = compute_sma(closes, 20, i)
        sma_50 = compute_sma(closes, 50, i)
        rsi_14 = compute_rsi(closes, i, 14)

        close_slice_20 = closes[max(0, i - 19) : i + 1]
        std_20 = statistics.pstdev(close_slice_20) if len(close_slice_20) > 1 else 0.0
        bb_middle = sma_20
        bb_upper = round(bb_middle + 2.0 * std_20, 2)
        bb_lower = round(max(0.0, bb_middle - 2.0 * std_20), 2)

        macd_val = round(macd_line_series[i], 2)
        macd_sig = round(macd_signal_series[i], 2)
        macd_hist = round(macd_val - macd_sig, 2)

        support_20d = round(min(lows[max(0, i - 19) : i + 1]), 2)
        resistance_20d = round(max(highs[max(0, i - 19) : i + 1]), 2)

        crossover_signal = "None"
        if prev_sma20 is not None and prev_sma50 is not None:
            if prev_sma20 <= prev_sma50 and sma_20 > sma_50:
                crossover_signal = "Golden Cross"
            elif prev_sma20 >= prev_sma50 and sma_20 < sma_50:
                crossover_signal = "Death Cross"
        prev_sma20, prev_sma50 = sma_20, sma_50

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
                "market_group": company.get("market_group", "India Top 50"),
                "currency": company.get("currency", "INR"),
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
                "ema_12": round(ema_12[i], 2),
                "ema_26": round(ema_26[i], 2),
                "macd": macd_val,
                "macd_signal": macd_sig,
                "macd_hist": macd_hist,
                "bb_upper": bb_upper,
                "bb_middle": bb_middle,
                "bb_lower": bb_lower,
                "support_20d": support_20d,
                "resistance_20d": resistance_20d,
                "crossover_signal": crossover_signal,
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
    lex_score = (pos_hits - neg_hits) * 0.22
    if prior_score is not None:
        blended = 0.78 * prior_score + 0.22 * max(-1.0, min(1.0, lex_score))
        return round(max(-0.98, min(0.98, blended)), 2)
    return round(max(-0.95, min(0.95, lex_score)), 2)


def classify_sentiment(score: float) -> str:
    if score >= 0.20:
        return "Bullish"
    if score <= -0.20:
        return "Bearish"
    return "Neutral"


RSS_FEEDS = [
    ("Economic Times Markets", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms"),
    ("LiveMint Markets", "https://www.livemint.com/rss/markets"),
    ("Google News NSE India", "https://news.google.com/rss/search?q=NIFTY+50+NSE+India+stocks&hl=en-IN&gl=IN&ceid=IN:en"),
]


def fetch_live_indian_rss_news(universe: List[Dict[str, Any]], max_items: int = 30) -> List[Dict[str, str]]:
    """Fetches recent Indian stock headlines from RSS feeds and maps them to NIFTY 50 tickers."""
    keyword_map: List[Tuple[str, Dict[str, Any]]] = []
    for comp in universe:
        base = comp["ticker"].split(".")[0].lower()
        name_short = comp["company_name"].replace(" Ltd.", "").replace(" Corporation", "").lower()
        first_word = name_short.split()[0]
        if len(base) >= 3:
            keyword_map.append((base, comp))
        if len(first_word) >= 4:
            keyword_map.append((first_word, comp))

    def _read_feed(feed_tuple: Tuple[str, str]) -> List[Dict[str, str]]:
        source_name, url = feed_tuple
        out: List[Dict[str, str]] = []
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "StockAI-Intelligence/2.0"})
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                if not title:
                    continue
                lower_t = title.lower()
                for kw, comp in keyword_map:
                    if kw in lower_t:
                        out.append({"ticker": comp["ticker"], "source": source_name, "headline": title})
                        break
        except Exception:
            pass
        return out

    collected: List[Dict[str, str]] = []
    seen_titles = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(RSS_FEEDS)) as pool:
        for feed_items in pool.map(_read_feed, RSS_FEEDS):
            for entry in feed_items:
                if entry["headline"] not in seen_titles:
                    seen_titles.add(entry["headline"])
                    collected.append(entry)
                    if len(collected) >= max_items:
                        return collected
    return collected


def build_sentiment_dataset(
    universe: List[Dict[str, Any]],
    market_rows_by_ticker: Dict[str, List[Dict[str, Any]]],
    use_finbert: bool = True,
    fetch_rss: bool = False,
) -> Tuple[List[Dict[str, Any]], str]:
    sentiment_rows: List[Dict[str, Any]] = []
    sources = [
        "Economic Times", "Moneycontrol", "Mint", "Business Standard",
        "Reuters India", "CNBC-TV18",
    ]
    rng = random.Random(2026)
    finbert_used = False

    if use_finbert:
        get_finbert_pipeline()

    live_rss_by_ticker: Dict[str, List[Dict[str, str]]] = {}
    if fetch_rss:
        for rss_item in fetch_live_indian_rss_news(universe):
            live_rss_by_ticker.setdefault(rss_item["ticker"], []).append(rss_item)

    pending_rows: List[Dict[str, Any]] = []
    per_asset_news = 4 if len(universe) > 60 else 6

    for company in universe:
        ticker = company["ticker"]
        bars = market_rows_by_ticker[ticker]
        recent_bars = bars[-45:]
        latest = bars[-1]
        first_30d = bars[-30] if len(bars) >= 30 else bars[0]
        return_30d = round(((latest["close"] - first_30d["close"]) / first_30d["close"]) * 100.0, 2)

        templates = SECTOR_NEWS_TEMPLATES.get(company["sector"], SECTOR_NEWS_TEMPLATES["Default"])
        sample_indices = sorted(rng.sample(range(len(recent_bars)), k=min(per_asset_news, len(recent_bars))))
        rss_queue = live_rss_by_ticker.get(ticker, [])

        for idx_pos, bar_idx in enumerate(sample_indices):
            tmpl_headline, catalyst, base_score, tmpl_insight = templates[idx_pos % len(templates)]
            short_name = company["company_name"].replace(" Ltd.", "").replace(" Corporation", "")
            bar = recent_bars[bar_idx]

            if idx_pos == 0 and rss_queue:
                rss_entry = rss_queue.pop(0)
                headline = rss_entry["headline"]
                source = f"{rss_entry['source']} (Live RSS)"
                catalyst = "Live Market News"
                insight = f"Live RSS headline for {short_name} analyzed automatically for market sentiment."
            else:
                headline = tmpl_headline.format(company=short_name, sector=company["sector"])
                insight = tmpl_insight.format(company=short_name, sector=company["sector"])
                source = sources[(idx_pos + len(ticker)) % len(sources)]

            pending_rows.append(
                {
                    "company": company,
                    "ticker": ticker,
                    "bar": bar,
                    "latest": latest,
                    "return_30d": return_30d,
                    "idx_pos": idx_pos,
                    "source": source,
                    "headline": headline,
                    "catalyst": catalyst,
                    "base_score": base_score,
                    "insight": insight,
                }
            )

    finbert_scores = (
        score_batch_with_finbert([p["headline"] for p in pending_rows])
        if use_finbert
        else None
    )
    finbert_used = finbert_scores is not None

    for idx_row, p in enumerate(pending_rows):
        company = p["company"]
        ticker = p["ticker"]
        bar = p["bar"]
        latest = p["latest"]
        headline = p["headline"]
        catalyst = p["catalyst"]

        if finbert_scores is not None:
            score, label, confidence = finbert_scores[idx_row]
            engine = "huggingface-finbert"
        else:
            jitter = rng.uniform(-0.06, 0.06)
            score = score_headline_lexicon(headline, p["base_score"] + jitter)
            label = classify_sentiment(score)
            confidence = round(min(0.97, 0.72 + abs(score) * 0.24), 2)
            engine = "local-nlp-lexicon"

        executive_summary = (
            f"{company['company_name']} ({ticker}) trades in a {latest['trend_signal'].lower()} setup "
            f"with a {p['return_30d']:+.1f}% 30D move, RSI at {latest['rsi_14']:.1f}, MACD {latest['macd']:+.2f}, "
            f"P/E {company['pe_ratio']:.1f}x, and {label.lower()} sentiment around {catalyst}."
        )

        sentiment_rows.append(
            {
                "news_id": f"{ticker.replace('.', '_').replace('=', '_')}-{bar['date'].replace('-', '')}-{p['idx_pos'] + 1}",
                "date": bar["date"],
                "ticker": ticker,
                "company_name": company["company_name"],
                "sector": company["sector"],
                "market_group": company.get("market_group", "India Top 50"),
                "currency": company.get("currency", "INR"),
                "news_source": p["source"],
                "headline": headline,
                "catalyst_category": catalyst,
                "sentiment_score": score,
                "sentiment_label": label,
                "confidence_score": confidence,
                "same_day_return_pct": bar["daily_return_pct"],
                "volume_spike_ratio": bar["volume_spike_ratio"],
                "ai_insight": p["insight"],
                "executive_summary": executive_summary,
                "analysis_engine": engine,
            }
        )

    sentiment_rows.sort(key=lambda r: (r["date"], r["ticker"]), reverse=True)
    return sentiment_rows, ("huggingface-finbert" if finbert_used else "local-nlp-lexicon")


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def select_universe(market: str) -> List[Dict[str, Any]]:
    market = market.lower()
    if market == "india":
        return INDIA_TOP50_UNIVERSE
    if market == "us":
        return US_TOP100_UNIVERSE
    if market == "commodities":
        return COMMODITIES_UNIVERSE
    return INDIA_TOP50_UNIVERSE + COMMODITIES_UNIVERSE + US_TOP100_UNIVERSE


def latest_trading_date(ref_date: Optional[dt.date] = None) -> dt.date:
    ist_tz = dt.timezone(dt.timedelta(hours=5, minutes=30))
    d = ref_date or dt.datetime.now(ist_tz).date()
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def get_csv_latest_date() -> Optional[str]:
    if not MARKET_CSV_PATH.exists():
        return None
    max_d = ""
    try:
        with MARKET_CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                d = row.get("date", "")
                if d > max_d:
                    max_d = d
    except Exception:
        return None
    return max_d or None


def ensure_today_dataset(market: str = "all", use_finbert: bool = True) -> bool:
    """Ensures CSV market & sentiment datasets are updated up to today's trading date."""
    target_d = latest_trading_date().isoformat()
    csv_d = get_csv_latest_date()
    if csv_d is not None and csv_d >= target_d and SENTIMENT_CSV_PATH.exists():
        return False
    run_pipeline(
        mode=os.getenv("STOCK_PIPELINE_MODE", "auto"),
        market=market,
        end_date_str=target_d,
        use_finbert=use_finbert,
        include_rss=True,
    )
    return True


def fast_incremental_refresh(
    focus_ticker: Optional[str],
    market: str = "all",
    use_finbert: bool = True,
    include_rss: bool = True,
) -> Dict[str, Any]:
    """
    Fast <2s refresh: ensures dataset advances if day changed, fetches latest 5d live quotes
    for focus ticker + key bellwethers, and scores new RSS headlines via FinBERT.
    """
    rolled = ensure_today_dataset(market=market, use_finbert=use_finbert)
    universe = select_universe(market)
    by_ticker = {c["ticker"]: c for c in universe}
    targets = [c["ticker"] for c in universe]
    if focus_ticker and focus_ticker.upper() in by_ticker:
        ft = focus_ticker.upper()
        targets = [ft] + [t for t in targets if t != ft]

    live_quotes = fetch_live_quotes_batch(targets, force_refresh=True)
    live_updated = len(live_quotes)

    rss_items: List[Dict[str, str]] = []
    if include_rss:
        rss_items = fetch_live_indian_rss_news(universe, max_items=12)
        if rss_items and use_finbert:
            score_batch_with_finbert([r["headline"] for r in rss_items])

    return {
        "fast": True,
        "rolled_to_today": rolled,
        "latest_market_date": get_csv_latest_date() or latest_trading_date().isoformat(),
        "live_updated": live_updated,
        "rss_checked": len(rss_items),
        "rss_items": rss_items,
    }


def run_pipeline(
    mode: str = "auto",
    market: str = "all",
    days: int = 180,
    end_date_str: Optional[str] = None,
    use_finbert: bool = True,
    include_rss: bool = True,
) -> Tuple[int, int]:
    universe = select_universe(market)
    if not end_date_str or end_date_str.lower() == "today":
        end_date = latest_trading_date()
    else:
        end_date = dt.date.fromisoformat(end_date_str)
    trading_dates = generate_trading_dates(end_date=end_date, num_days=days)

    all_market_rows: List[Dict[str, Any]] = []
    market_by_ticker: Dict[str, List[Dict[str, Any]]] = {}

    # Quick network check for live mode so offline runs never hang
    try_live = mode == "live"
    if mode == "auto" and os.getenv("ENABLE_AUTO_LIVE", "0") == "1":
        try_live = True

    live_bars_map = fetch_batch_live_ohlcv([c["ticker"] for c in universe], days=days) if try_live else {}
    live_hits = 0
    for idx, company in enumerate(universe):
        ticker = company["ticker"]
        raw_bars = live_bars_map.get(ticker)
        if raw_bars is not None:
            live_hits += 1

        if raw_bars is None:
            raw_bars = generate_synthetic_ohlcv(company, trading_dates, seed=202600 + idx * 19)

        enriched = enrich_market_rows(company, raw_bars)
        market_by_ticker[ticker] = enriched
        all_market_rows.extend(enriched)

    all_market_rows.sort(key=lambda r: (r["date"], r["ticker"]))
    sentiment_rows, active_engine = build_sentiment_dataset(
        universe,
        market_rows_by_ticker=market_by_ticker,
        use_finbert=use_finbert,
        fetch_rss=(include_rss and mode != "synthetic"),
    )

    write_csv(MARKET_CSV_PATH, all_market_rows)
    write_csv(SENTIMENT_CSV_PATH, sentiment_rows)

    print(
        f"[stock_ai_pipeline] Generated {len(all_market_rows)} market rows across {len(universe)} stocks "
        f"({market.upper()}) -> {MARKET_CSV_PATH.name} (live: {live_hits}/{len(universe)})"
    )
    print(
        f"[stock_ai_pipeline] Generated {len(sentiment_rows)} sentiment rows -> {SENTIMENT_CSV_PATH.name} "
        f"(engine: {active_engine})"
    )
    return len(all_market_rows), len(sentiment_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="AI-Powered Stock Market Intelligence Pipeline (India 50 + US 100 + Commodities)")
    parser.add_argument("--mode", choices=["auto", "synthetic", "live"], default=os.getenv("STOCK_PIPELINE_MODE", "auto"))
    parser.add_argument("--market", choices=["all", "india", "us", "commodities"], default=os.getenv("STOCK_MARKET", "all"))
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD (defaults to latest trading day up to today)")
    parser.add_argument("--no-finbert", action="store_true", help="Skip Hugging Face FinBERT scoring")
    args = parser.parse_args()
    run_pipeline(
        mode=args.mode,
        market=args.market,
        days=args.days,
        end_date_str=args.end_date,
        use_finbert=not args.no_finbert,
    )


if __name__ == "__main__":
    main()
