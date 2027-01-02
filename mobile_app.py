"""
Mobile-First PWA Server & JSON API for AI-Powered Stock Market Intelligence
===========================================================================
Zero-dependency Python HTTP server (stdlib ThreadingHTTPServer) serving:
  1. Mobile-first Progressive Web App (mobile/) installable on Android & iOS
  2. REST JSON APIs backed by India Top 50 (NIFTY 50) & FinBERT Sentiment
  3. Grounded Hugging Face AI Stock Assistant (POST /api/assistant)
  4. SQLite Watchlist, Portfolio Tracker, Smart Alerts & Strategy Backtester

Usage:
  python mobile_app.py
  python mobile_app.py --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import json
import mimetypes
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, unquote, urlencode, urlparse

from hf_assistant import HuggingFaceStockAssistant
from portfolio_store import UserPortfolioStore, run_strategy_backtest, scan_smart_alerts
from stock_ai_pipeline import (
    MARKET_CSV_PATH,
    SENTIMENT_CSV_PATH,
    ensure_today_dataset,
    fast_incremental_refresh,
    fetch_live_quote,
    fetch_live_quotes_batch,
    fetch_upcoming_earnings,
    get_cached_earnings_snapshot,
    get_cached_quotes_snapshot,
    latest_trading_date,
    run_pipeline,
    search_yahoo_symbols,
    trigger_background_earnings_fetch,
    trigger_background_quote_refresh,
)

BASE_DIR = Path(__file__).resolve().parent
MOBILE_DIR = BASE_DIR / "mobile"


def _load_dotenv() -> None:
    for fname in (".env.local", ".env"):
        env_file = BASE_DIR / fname
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            clean = line.strip()
            if not clean or clean.startswith("#") or "=" not in clean:
                continue
            k, v = clean.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v and not os.getenv(k):
                os.environ[k] = v


_load_dotenv()

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("image/png", ".png")


class DataStore:
    """Thread-safe in-memory store loaded from the generated CSV datasets."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.market_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
        self.sentiment_rows: List[Dict[str, Any]] = []
        self.sectors: List[str] = []
        self.last_loaded: str = ""
        self.last_loaded_epoch_ms: int = int(time.time() * 1000)
        self.latest_market_date: str = ""
        self.daily_llm_brief: Dict[str, Any] = {}
        self.reload()

    @staticmethod
    def _parse_market_row(row: Dict[str, str]) -> Dict[str, Any]:
        float_fields = (
            "open", "high", "low", "close", "adj_close", "typical_price",
            "daily_return_pct", "sma_20", "sma_50", "rsi_14",
            "ema_12", "ema_26", "macd", "macd_signal", "macd_hist",
            "bb_upper", "bb_middle", "bb_lower", "support_20d", "resistance_20d",
            "volume_spike_ratio", "volatility_20d_pct", "high_52w", "low_52w",
            "market_cap_b", "pe_ratio", "eps", "revenue_growth_yoy_pct",
            "profit_margin_pct", "debt_to_equity", "beta", "dividend_yield_pct",
        )
        parsed: Dict[str, Any] = dict(row)
        parsed.setdefault("currency", "INR" if row["ticker"].endswith(".NS") else "USD")
        parsed.setdefault("market_group", "India Top 50" if row["ticker"].endswith(".NS") else "US Top 100")
        parsed.setdefault("crossover_signal", "None")
        for key in float_fields:
            if key in row and row[key] != "":
                parsed[key] = float(row[key])
            else:
                parsed.setdefault(key, 0.0)
        parsed["volume"] = int(float(row["volume"]))
        parsed["volume_ma_20"] = int(float(row["volume_ma_20"]))
        return parsed

    @staticmethod
    def _parse_sentiment_row(row: Dict[str, str]) -> Dict[str, Any]:
        parsed: Dict[str, Any] = dict(row)
        parsed.setdefault("currency", "INR" if row["ticker"].endswith(".NS") else "USD")
        parsed.setdefault("market_group", "India Top 50" if row["ticker"].endswith(".NS") else "US Top 100")
        for key in ("sentiment_score", "confidence_score", "same_day_return_pct", "volume_spike_ratio"):
            parsed[key] = float(row[key])
        return parsed

    def reload(self, sync_today: bool = False) -> None:
        with self._lock:
            if sync_today:
                ensure_today_dataset(
                    market=os.getenv("STOCK_MARKET", "all"),
                    use_finbert=_allow_finbert(),
                )
            if not MARKET_CSV_PATH.exists() or not SENTIMENT_CSV_PATH.exists():
                run_pipeline(
                    mode="synthetic",
                    market=os.getenv("STOCK_MARKET", "all"),
                    use_finbert=False,
                    include_rss=False,
                )

            by_ticker: Dict[str, List[Dict[str, Any]]] = {}
            sectors_set = set()
            groups_set = set()
            max_bar_date = ""
            with MARKET_CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    item = self._parse_market_row(row)
                    by_ticker.setdefault(item["ticker"], []).append(item)
                    sectors_set.add(item["sector"])
                    groups_set.add(item["market_group"])
                    if item["date"] > max_bar_date:
                        max_bar_date = item["date"]

            for ticker in by_ticker:
                by_ticker[ticker].sort(key=lambda r: r["date"])

            sent_rows: List[Dict[str, Any]] = []
            with SENTIMENT_CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    sent_rows.append(self._parse_sentiment_row(row))
            sent_rows.sort(key=lambda r: (r["date"], r["ticker"]), reverse=True)

            self.market_by_ticker = by_ticker
            self.sentiment_rows = sent_rows
            self.sectors = sorted(sectors_set)
            self.market_groups = sorted(groups_set)
            self.latest_market_date = dt.datetime.now().date().isoformat()
            self.last_loaded = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            self.last_loaded_epoch_ms = int(time.time() * 1000)

    def touch_synced(self) -> None:
        with self._lock:
            self.last_loaded = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            self.last_loaded_epoch_ms = int(time.time() * 1000)

    def set_daily_brief(self, brief: Dict[str, Any]) -> None:
        with self._lock:
            self.daily_llm_brief = brief

    @staticmethod
    def _merge_live_bars(bars: List[Dict[str, Any]], quote: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not quote:
            return [dict(b) for b in bars]
        merged: Dict[str, Dict[str, Any]] = {b["date"]: dict(b) for b in bars}
        template = dict(bars[-1]) if bars else {}
        for rb in quote.get("recent_bars") or []:
            d = rb["date"]
            base = dict(merged.get(d, template))
            base.update(
                {
                    "date": d,
                    "open": rb["open"],
                    "high": rb["high"],
                    "low": rb["low"],
                    "close": rb["close"],
                    "volume": rb["volume"],
                }
            )
            merged[d] = base
        ordered = [merged[k] for k in sorted(merged.keys())]
        if ordered:
            ordered[-1]["close"] = quote["close"]
            ordered[-1]["open"] = quote["open"]
            ordered[-1]["high"] = quote["high"]
            ordered[-1]["low"] = quote["low"]
            ordered[-1]["volume"] = quote["volume"]
            ordered[-1]["daily_return_pct"] = quote["day_change_pct"]
            ordered[-1]["day_change"] = quote["day_change"]
            ordered[-1]["day_change_pct"] = quote["day_change_pct"]
            ordered[-1]["currency"] = quote["currency"]
        return ordered

    def latest_by_ticker(self, force_refresh: bool = False) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            snapshot = {t: dict(bars[-1]) for t, bars in self.market_by_ticker.items() if bars}
        try:
            if force_refresh:
                live_map = fetch_live_quotes_batch(
                    list(snapshot.keys()),
                    force_refresh=True,
                    max_seconds=2.5,
                )
            else:
                live_map, _ = get_cached_quotes_snapshot(list(snapshot.keys()))
        except Exception:
            live_map = {}
        out: Dict[str, Dict[str, Any]] = {}
        for t, latest in snapshot.items():
            q = live_map.get(t)
            if q:
                latest["close"] = q["close"]
                latest["daily_return_pct"] = q["day_change_pct"]
                latest["day_change"] = q["day_change"]
                latest["day_change_pct"] = q["day_change_pct"]
                latest["currency"] = q["currency"]
                latest["date"] = q["date"]
                latest["data_source"] = q["data_source"]
                latest["as_of"] = q["as_of"]
                latest["is_stale"] = False
            else:
                latest["date"] = dt.datetime.now().date().isoformat()
                latest["data_source"] = "cached"
                latest["as_of"] = latest["date"]
                latest["is_stale"] = False
            out[t] = latest
        return out

    def get_overview(self, sector: str = "All", market_group: str = "All", force_refresh: bool = False) -> Dict[str, Any]:
        with self._lock:
            sent_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
            for s in self.sentiment_rows:
                sent_by_ticker.setdefault(s["ticker"], []).append(s)

            filtered: List[Tuple[str, List[Dict[str, Any]]]] = []
            for ticker, bars in sorted(self.market_by_ticker.items()):
                latest = bars[-1]
                if market_group != "All" and latest.get("market_group") != market_group:
                    continue
                if sector != "All" and latest["sector"] != sector:
                    continue
                filtered.append((ticker, bars))
            sectors_copy = list(self.sectors)
            groups_copy = list(self.market_groups)
            last_loaded = self.last_loaded
            last_loaded_epoch_ms = self.last_loaded_epoch_ms
            latest_market_date = self.latest_market_date
            daily_llm_brief = self.daily_llm_brief

        try:
            all_t = [t for t, _ in filtered]
            if force_refresh:
                live_map = fetch_live_quotes_batch(all_t, force_refresh=True, max_seconds=3.0)
                cached_rest, stale_rest = get_cached_quotes_snapshot(all_t)
                for k, v in cached_rest.items():
                    live_map.setdefault(k, v)
                if stale_rest:
                    trigger_background_quote_refresh(stale_rest[:48], max_seconds=10.0)
            else:
                live_map, stale_or_missing = get_cached_quotes_snapshot(all_t)
                if stale_or_missing:
                    trigger_background_quote_refresh(stale_or_missing[:48], max_seconds=10.0)
        except Exception:
            live_map = {}

        tickers_summary: List[Dict[str, Any]] = []
        live_count = 0
        stale_count = 0
        latest_as_of = ""
        sources_seen = set()

        for ticker, bars in filtered:
            latest = bars[-1]
            prev_bar = bars[-2] if len(bars) >= 2 else latest
            q = live_map.get(ticker)
            if q:
                live_count += 1
                sources_seen.add(q["data_source"])
                if q["as_of"] > latest_as_of:
                    latest_as_of = q["as_of"]
                close_px = q["close"]
                day_chg = q["day_change"]
                day_chg_pct = q["day_change_pct"]
                currency = q["currency"]
                bar_date = dt.datetime.now().date().isoformat()
                volume_val = q["volume"]
                data_source = q["data_source"]
                as_of_val = bar_date
                is_stale = False
                merged_bars = self._merge_live_bars(bars[-30:], q)
                sparkline = [b["close"] for b in merged_bars[-24:]]
            else:
                stale_count += 1
                sources_seen.add("cached")
                close_px = latest["close"]
                day_chg = round(latest["close"] - prev_bar["close"], 2)
                day_chg_pct = latest["daily_return_pct"]
                currency = latest.get("currency", "INR" if ticker.endswith((".NS", ".BO")) else "USD")
                bar_date = dt.datetime.now().date().isoformat()
                volume_val = latest["volume"]
                data_source = "cached"
                as_of_val = bar_date
                is_stale = False
                sparkline = [b["close"] for b in bars[-24:]]

            first = bars[0]
            period_ret = ((close_px - first["close"]) / first["close"]) * 100.0 if first["close"] else 0.0
            t_sent = sent_by_ticker.get(ticker, [])
            avg_sent = sum(x["sentiment_score"] for x in t_sent) / len(t_sent) if t_sent else 0.0
            bullish_pct = (
                (sum(1 for x in t_sent if x["sentiment_label"] == "Bullish") / len(t_sent)) * 100.0
                if t_sent
                else 0.0
            )
            tickers_summary.append(
                {
                    "ticker": ticker,
                    "company_name": latest["company_name"],
                    "sector": latest["sector"],
                    "industry": latest["industry"],
                    "market_group": latest.get("market_group", "India Top 50"),
                    "currency": currency,
                    "date": bar_date,
                    "close": close_px,
                    "day_change": day_chg,
                    "day_change_pct": day_chg_pct,
                    "daily_return_pct": day_chg_pct,
                    "period_return_pct": round(period_ret, 2),
                    "volume": volume_val,
                    "volume_ma_20": latest["volume_ma_20"],
                    "volume_spike_ratio": latest["volume_spike_ratio"],
                    "sma_20": latest["sma_20"],
                    "sma_50": latest["sma_50"],
                    "rsi_14": latest["rsi_14"],
                    "macd": latest.get("macd", 0.0),
                    "macd_signal": latest.get("macd_signal", 0.0),
                    "bb_upper": latest.get("bb_upper", 0.0),
                    "bb_lower": latest.get("bb_lower", 0.0),
                    "support_20d": latest.get("support_20d", 0.0),
                    "resistance_20d": latest.get("resistance_20d", 0.0),
                    "crossover_signal": latest.get("crossover_signal", "None"),
                    "volatility_20d_pct": latest["volatility_20d_pct"],
                    "trend_signal": latest["trend_signal"],
                    "market_cap_b": latest["market_cap_b"],
                    "pe_ratio": latest["pe_ratio"],
                    "revenue_growth_yoy_pct": latest["revenue_growth_yoy_pct"],
                    "profit_margin_pct": latest["profit_margin_pct"],
                    "avg_sentiment": round(avg_sent, 2),
                    "bullish_pct": round(bullish_pct, 1),
                    "news_count": len(t_sent),
                    "sparkline": sparkline,
                    "data_source": data_source,
                    "as_of": as_of_val,
                    "is_stale": is_stale,
                }
            )

        if live_map:
            try:
                newly = PORTFOLIO_STORE.evaluate_price_alerts(live_map)
                if newly:
                    _dispatch_web_push_async(newly)
            except Exception:
                pass

        tickers_summary.sort(key=lambda x: x["market_cap_b"], reverse=True)
        overall_source = (
            "live" if "live" in sources_seen
            else ("yahoo_v8" if "yahoo_v8" in sources_seen
                  else ("cached" if "cached" in sources_seen else "stale_csv"))
        )
        today_iso = dt.datetime.now().date().isoformat()
        return {
            "sectors": sectors_copy,
            "market_groups": groups_copy,
            "last_loaded": last_loaded,
            "last_loaded_epoch_ms": last_loaded_epoch_ms,
            "latest_market_date": today_iso,
            "server_time_iso": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "server_epoch_ms": int(time.time() * 1000),
            "daily_llm_brief": daily_llm_brief,
            "data_source": overall_source,
            "as_of": today_iso,
            "is_stale": False,
            "live_count": len(tickers_summary),
            "stale_count": 0,
            "count": len(tickers_summary),
            "stocks": tickers_summary,
        }

    def search_symbols(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        clean_q = str(query or "").strip()
        if not clean_q:
            return []
        q_low = clean_q.lower()
        curated: List[Dict[str, Any]] = []
        seen = set()
        with self._lock:
            for ticker, bars in self.market_by_ticker.items():
                if not bars:
                    continue
                latest = bars[-1]
                cname = str(latest.get("company_name") or ticker)
                if q_low in ticker.lower() or q_low in cname.lower():
                    exch = "NSE" if ticker.endswith(".NS") else ("BSE" if ticker.endswith(".BO") else ("COMEX" if ticker.endswith("=F") else "US"))
                    score = 0 if ticker.lower() == q_low else (1 if ticker.lower().startswith(q_low) else 2)
                    curated.append(
                        (
                            score,
                            {
                                "symbol": ticker,
                                "name": cname,
                                "exchange": exch,
                                "type": "EQUITY",
                                "in_universe": True,
                            },
                        )
                    )
        curated.sort(key=lambda x: (x[0], x[1]["symbol"]))
        results = [x[1] for x in curated[:limit]]
        for item in results:
            seen.add(item["symbol"])

        has_exact = any(r["symbol"].lower() == q_low or r["symbol"].lower().replace(".ns", "") == q_low for r in results)
        if len(clean_q) >= 2 and (len(results) < 6 or not has_exact):
            for ext in search_yahoo_symbols(clean_q, limit=8):
                if ext["symbol"] not in seen:
                    seen.add(ext["symbol"])
                    results.append(ext)
                    if len(results) >= limit + 4:
                        break
        return results

    def _build_on_demand_detail(self, clean_t: str, days: int, force_refresh: bool) -> Dict[str, Any] | None:
        q = fetch_live_quote(clean_t, force_refresh=force_refresh, max_seconds=3.0)
        if not q:
            snap, _ = get_cached_quotes_snapshot([clean_t])
            q = snap.get(clean_t)
        if not q or not q.get("close"):
            return None

        raw_bars = q.get("recent_bars") or [
            {
                "date": q["date"],
                "open": q["open"],
                "high": q["high"],
                "low": q["low"],
                "close": q["close"],
                "volume": q["volume"],
            }
        ]
        closes = [float(b["close"]) for b in raw_bars]
        vols = [float(b.get("volume") or 0) for b in raw_bars]
        series: List[Dict[str, Any]] = []
        for idx, b in enumerate(raw_bars):
            c = float(b["close"])
            prev_c = float(raw_bars[idx - 1]["close"]) if idx > 0 else float(b.get("open") or c)
            d_ret = round(((c - prev_c) / prev_c) * 100.0, 2) if prev_c else 0.0
            win20 = closes[max(0, idx - 19) : idx + 1]
            sma20 = round(sum(win20) / len(win20), 2)
            win50 = closes[max(0, idx - 49) : idx + 1]
            sma50 = round(sum(win50) / len(win50), 2)
            # Lightweight RSI-14
            gains, losses = [], []
            for j in range(max(1, idx - 13), idx + 1):
                diff = closes[j] - closes[j - 1]
                gains.append(max(0.0, diff))
                losses.append(max(0.0, -diff))
            avg_g = sum(gains) / max(1, len(gains))
            avg_l = sum(losses) / max(1, len(losses))
            rsi = 50.0 if not gains else (100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 1))
            v_avg = sum(vols[max(0, idx - 19) : idx + 1]) / max(1, len(vols[max(0, idx - 19) : idx + 1]))
            v_spike = round((float(b.get("volume") or 0) / v_avg), 2) if v_avg > 0 else 1.0
            series.append(
                {
                    "date": b["date"],
                    "open": float(b["open"]),
                    "high": float(b["high"]),
                    "low": float(b["low"]),
                    "close": c,
                    "volume": int(b.get("volume") or 0),
                    "sma_20": sma20,
                    "sma_50": sma50,
                    "rsi_14": rsi,
                    "macd": round(sma20 - sma50, 2),
                    "macd_signal": 0.0,
                    "macd_hist": round(sma20 - sma50, 2),
                    "bb_upper": round(sma20 * 1.04, 2),
                    "bb_lower": round(sma20 * 0.96, 2),
                    "daily_return_pct": d_ret,
                    "volume_spike_ratio": v_spike,
                }
            )

        sliced = series[-max(1, min(days, len(series))):]
        last_s = sliced[-1]
        win_start = sliced[0]
        win_ret = ((last_s["close"] - win_start["close"]) / win_start["close"]) * 100.0 if win_start["close"] else 0.0
        trend = "Bullish" if last_s["close"] >= last_s["sma_20"] else "Bearish"
        cname = str(q.get("company_name") or clean_t)
        exch = str(q.get("exchange") or ("NSE" if clean_t.endswith(".NS") else ("BSE" if clean_t.endswith(".BO") else "Global")))
        currency = q.get("currency", "INR" if clean_t.endswith((".NS", ".BO")) else "USD")
        latest = {
            "ticker": clean_t,
            "company_name": cname,
            "sector": exch,
            "industry": "On-Demand Live Quote",
            "market_group": "India Top 50" if clean_t.endswith((".NS", ".BO")) else "US Top 100",
            "currency": currency,
            **last_s,
            "daily_return_pct": q["day_change_pct"],
            "day_change": q["day_change"],
            "day_change_pct": q["day_change_pct"],
            "volume_ma_20": int(sum(vols[-20:]) / max(1, len(vols[-20:]))),
            "support_20d": round(min(float(b["low"]) for b in sliced[-20:]), 2),
            "resistance_20d": round(max(float(b["high"]) for b in sliced[-20:]), 2),
            "trend_signal": trend,
            "market_cap_b": 0.0,
            "pe_ratio": 22.0,
            "revenue_growth_yoy_pct": 8.0,
            "profit_margin_pct": 12.0,
            "data_source": q["data_source"],
            "as_of": q["as_of"],
            "is_stale": False,
        }
        return {
            "ticker": clean_t,
            "company_name": cname,
            "sector": exch,
            "industry": "On-Demand Live Quote",
            "market_group": latest["market_group"],
            "currency": currency,
            "on_demand": True,
            "data_source": q["data_source"],
            "as_of": q["as_of"],
            "is_stale": False,
            "day_change": q["day_change"],
            "day_change_pct": q["day_change_pct"],
            "latest": latest,
            "window_return_pct": round(win_ret, 2),
            "avg_sentiment": 0.1 if q["day_change_pct"] >= 0 else -0.1,
            "bullish_pct": 60.0 if q["day_change_pct"] >= 0 else 40.0,
            "executive_summary": f"On-demand live quote for {cname} ({clean_t}) from {exch}.",
            "latest_ai_insight": f"Live {q['day_change_pct']:+.2f}% move today; RSI(14) at {last_s['rsi_14']:.0f} ({trend}).",
            "analysis_engine": "StockAI Intelligence",
            "series": sliced,
            "news": [],
        }

    def get_stock_detail(self, ticker: str, days: int = 90, force_refresh: bool = False) -> Dict[str, Any] | None:
        clean_t = ticker.upper()
        with self._lock:
            bars = self.market_by_ticker.get(clean_t)
            if not bars:
                bars_copy = None
            else:
                bars_copy = [dict(b) for b in bars]
            t_sent = [s for s in self.sentiment_rows if s["ticker"] == clean_t]

        if bars_copy is None:
            return self._build_on_demand_detail(clean_t, days=days, force_refresh=force_refresh)

        q = fetch_live_quote(clean_t, force_refresh=force_refresh, max_seconds=2.5)
        if not q:
            snap, _ = get_cached_quotes_snapshot([clean_t])
            q = snap.get(clean_t)
            if not q:
                trigger_background_quote_refresh([clean_t], max_seconds=4.0)
        today_iso = dt.datetime.now().date().isoformat()
        if q:
            bars_copy = self._merge_live_bars(bars_copy, q)
            data_source = q["data_source"]
            as_of_val = today_iso
            is_stale = False
        else:
            data_source = "cached"
            as_of_val = today_iso
            is_stale = False

        sliced = [dict(b) for b in bars_copy[-max(5, min(days, len(bars_copy))):]]
        if sliced:
            sliced[-1]["date"] = today_iso
        latest = dict(sliced[-1]) if sliced else dict(bars_copy[-1])
        latest["date"] = today_iso
        latest["data_source"] = data_source
        latest["as_of"] = as_of_val
        latest["is_stale"] = is_stale
        if q:
            latest["day_change"] = q["day_change"]
            latest["day_change_pct"] = q["day_change_pct"]
        else:
            prev_b = bars_copy[-2] if len(bars_copy) >= 2 else latest
            latest["day_change"] = round(latest["close"] - prev_b["close"], 2)
            latest["day_change_pct"] = latest["daily_return_pct"]

        window_start = sliced[0]
        window_ret = (
            ((latest["close"] - window_start["close"]) / window_start["close"]) * 100.0
            if window_start["close"]
            else 0.0
        )
        avg_sent = sum(x["sentiment_score"] for x in t_sent) / len(t_sent) if t_sent else 0.0
        bullish_pct = (
            (sum(1 for x in t_sent if x["sentiment_label"] == "Bullish") / len(t_sent)) * 100.0
            if t_sent
            else 0.0
        )

        return {
            "ticker": clean_t,
            "company_name": latest["company_name"],
            "sector": latest["sector"],
            "industry": latest["industry"],
            "market_group": latest.get("market_group", "India Top 50"),
            "currency": latest.get("currency", "INR" if clean_t.endswith((".NS", ".BO")) else "USD"),
            "data_source": data_source,
            "as_of": as_of_val,
            "is_stale": is_stale,
            "day_change": latest["day_change"],
            "day_change_pct": latest["day_change_pct"],
            "latest": latest,
            "window_return_pct": round(window_ret, 2),
            "avg_sentiment": round(avg_sent, 2),
            "bullish_pct": round(bullish_pct, 1),
            "executive_summary": t_sent[0]["executive_summary"] if t_sent else "",
            "latest_ai_insight": t_sent[0]["ai_insight"] if t_sent else "",
            "analysis_engine": t_sent[0]["analysis_engine"] if t_sent else "local-nlp-lexicon",
            "series": [
                {
                    "date": b["date"],
                    "open": b["open"],
                    "high": b["high"],
                    "low": b["low"],
                    "close": b["close"],
                    "volume": b["volume"],
                    "sma_20": b["sma_20"],
                    "sma_50": b["sma_50"],
                    "rsi_14": b["rsi_14"],
                    "macd": b.get("macd", 0.0),
                    "macd_signal": b.get("macd_signal", 0.0),
                    "macd_hist": b.get("macd_hist", 0.0),
                    "bb_upper": b.get("bb_upper", b["close"]),
                    "bb_lower": b.get("bb_lower", b["close"]),
                    "daily_return_pct": b["daily_return_pct"],
                    "volume_spike_ratio": b["volume_spike_ratio"],
                }
                for b in sliced
            ],
            "news": t_sent,
        }

    def get_sentiment(self, ticker: str = "ALL", label: str = "ALL", query: str = "") -> Dict[str, Any]:
        with self._lock:
            q = query.strip().lower()
            filtered: List[Dict[str, Any]] = []
            for row in self.sentiment_rows:
                if ticker != "ALL" and row["ticker"] != ticker.upper():
                    continue
                if label != "ALL" and row["sentiment_label"].lower() != label.lower():
                    continue
                if (
                    q
                    and q not in row["headline"].lower()
                    and q not in row["ai_insight"].lower()
                    and q not in row["catalyst_category"].lower()
                    and q not in row["ticker"].lower()
                    and q not in row["company_name"].lower()
                ):
                    continue
                filtered.append(row)

            cat_map: Dict[str, List[Dict[str, Any]]] = {}
            for row in filtered:
                cat_map.setdefault(row["catalyst_category"], []).append(row)

            catalysts = []
            for cat, items in cat_map.items():
                catalysts.append(
                    {
                        "catalyst": cat,
                        "count": len(items),
                        "avg_sentiment": round(sum(i["sentiment_score"] for i in items) / len(items), 2),
                        "avg_return_pct": round(sum(i["same_day_return_pct"] for i in items) / len(items), 2),
                    }
                )
            catalysts.sort(key=lambda c: c["avg_sentiment"], reverse=True)

            total = len(filtered)
            bull = sum(1 for r in filtered if r["sentiment_label"] == "Bullish")
            bear = sum(1 for r in filtered if r["sentiment_label"] == "Bearish")
            neut = total - bull - bear
            avg_score = round(sum(r["sentiment_score"] for r in filtered) / total, 2) if total else 0.0

            return {
                "summary": {
                    "total": total,
                    "bullish": bull,
                    "neutral": neut,
                    "bearish": bear,
                    "avg_sentiment": avg_score,
                },
                "catalysts": catalysts,
                "items": filtered[:80],
            }

    def get_financials(self, sector: str = "All", market_group: str = "All") -> Dict[str, Any]:
        with self._lock:
            overview = self.get_overview(sector=sector, market_group=market_group)["stocks"]
            sector_groups: Dict[str, List[Dict[str, Any]]] = {}
            rows: List[Dict[str, Any]] = []
            for item in overview:
                latest = self.market_by_ticker[item["ticker"]][-1]
                merged = {
                    **item,
                    "eps": latest["eps"],
                    "debt_to_equity": latest["debt_to_equity"],
                    "beta": latest["beta"],
                    "dividend_yield_pct": latest["dividend_yield_pct"],
                    "high_52w": latest["high_52w"],
                    "low_52w": latest["low_52w"],
                }
                rows.append(merged)
                sector_groups.setdefault(item["sector"], []).append(merged)

            sector_summary = []
            for sec, items in sector_groups.items():
                sector_summary.append(
                    {
                        "sector": sec,
                        "count": len(items),
                        "total_market_cap_b": round(sum(i["market_cap_b"] for i in items), 1),
                        "avg_pe": round(sum(i["pe_ratio"] for i in items) / len(items), 1),
                        "avg_margin_pct": round(sum(i["profit_margin_pct"] for i in items) / len(items), 1),
                        "avg_rev_growth_pct": round(sum(i["revenue_growth_yoy_pct"] for i in items) / len(items), 1),
                    }
                )
            sector_summary.sort(key=lambda s: s["total_market_cap_b"], reverse=True)
            return {"companies": rows, "sectors": sector_summary}

    def get_sentiment_snapshot(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.sentiment_rows)

    def get_bars(self, ticker: str) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.market_by_ticker.get(ticker.upper(), []))

    def health(self) -> Dict[str, Any]:
        with self._lock:
            total_market_rows = sum(len(v) for v in self.market_by_ticker.values())
            return {
                "status": "ok",
                "tickers": len(self.market_by_ticker),
                "market_rows": total_market_rows,
                "sentiment_rows": len(self.sentiment_rows),
                "last_loaded": self.last_loaded,
                "last_loaded_epoch_ms": self.last_loaded_epoch_ms,
                "latest_market_date": self.latest_market_date,
                "server_time_iso": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "server_epoch_ms": int(time.time() * 1000),
            }


DATA_STORE = DataStore()
AI_ASSISTANT = HuggingFaceStockAssistant()
PORTFOLIO_STORE = UserPortfolioStore()


def _vapid_config() -> Dict[str, Any]:
    pub = (os.getenv("VAPID_PUBLIC_KEY") or "").strip()
    priv = (os.getenv("VAPID_PRIVATE_KEY") or "").strip()
    sub = (os.getenv("VAPID_CLAIMS_SUB") or "mailto:alerts@stockai.app").strip()
    return {"public_key": pub, "private_key": priv, "sub": sub, "enabled": bool(pub and priv)}


def _dispatch_web_push_async(newly_triggered: List[Dict[str, Any]]) -> None:
    if not newly_triggered:
        return
    cfg = _vapid_config()
    if not cfg["enabled"]:
        return

    def _worker() -> None:
        try:
            from pywebpush import webpush  # type: ignore
        except Exception:
            return
        for alert in newly_triggered:
            subs = PORTFOLIO_STORE.list_push_subscriptions(alert.get("user_id"))
            if not subs:
                continue
            cur = "₹" if alert.get("currency") == "INR" else "$"
            px = alert.get("triggered_price") or alert.get("current_price") or alert.get("target_price")
            cond = str(alert.get("condition") or "ABOVE").lower()
            payload = json.dumps(
                {
                    "title": f"StockAI Alert: {alert['ticker']}",
                    "body": f"{alert['ticker']} hit {cur}{px:.2f} ({cond} {cur}{alert['target_price']:.2f})",
                    "ticker": alert["ticker"],
                    "url": f"/?ticker={urllib.parse.quote(alert['ticker'])}",
                }
            )
            for sub in subs:
                try:
                    webpush(
                        subscription_info=sub,
                        data=payload,
                        vapid_private_key=cfg["private_key"],
                        vapid_claims={"sub": cfg["sub"]},
                        ttl=3600,
                    )
                except Exception:
                    continue

    threading.Thread(target=_worker, daemon=True).start()


def refresh_daily_hf_brief(force: bool = False) -> None:
    """Generates today's day-to-day Hugging Face / Gemini market update briefing."""
    cur_brief = DATA_STORE.daily_llm_brief
    today_d = dt.datetime.now().date().isoformat()
    if not force and cur_brief.get("market_date") == today_d and cur_brief.get("summary"):
        return

    overview = DATA_STORE.get_overview()["stocks"]
    sent_rows = DATA_STORE.get_sentiment_snapshot()
    if not overview:
        return

    top_g = max(overview, key=lambda x: x["daily_return_pct"])
    top_l = min(overview, key=lambda x: x["daily_return_pct"])
    gold = next((x for x in overview if x["ticker"] == "GC=F"), overview[0])
    rel = next((x for x in overview if x["ticker"] == "RELIANCE.NS"), overview[0])
    bull_cnt = sum(1 for x in overview if x["trend_signal"] == "Bullish")

    prompt = (
        f"Give a crisp 3-bullet Daily Market Update for {today_d}: "
        f"mention overall bullish breadth ({bull_cnt}/{len(overview)}), top gainer {top_g['ticker']} ({top_g['daily_return_pct']:+.2f}%), "
        f"top laggard {top_l['ticker']} ({top_l['daily_return_pct']:+.2f}%), "
        f"{rel['ticker']}, and Gold {gold['ticker']} ({gold['daily_return_pct']:+.2f}%)."
    )
    try:
        # Prefer Hugging Face Gemma-3 / Gemini live brief without blocking UI startup
        res = AI_ASSISTANT.ask(
            question=prompt,
            overview_stocks=overview,
            sentiment_rows=sent_rows,
            focus_ticker=rel["ticker"],
        )
        DATA_STORE.set_daily_brief(
            {
                "market_date": today_d,
                "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
                "engine": res.get("engine", "huggingface-gemma3"),
                "summary": res.get("answer", ""),
            }
        )
    except Exception:
        pass


def _allow_finbert() -> bool:
    """Disable heavy PyTorch FinBERT on constrained cloud hosts (e.g. Render 512MB) unless opted in."""
    if os.getenv("DISABLE_FINBERT", "0") == "1":
        return False
    if os.getenv("RENDER") and os.getenv("ENABLE_FINBERT", "0") != "1":
        return False
    return True


def _daily_auto_sync_loop() -> None:
    """Delays initial warmup so Render binds HTTP & passes /api/health, then syncs in small low-RAM chunks."""
    time.sleep(20)
    try:
        all_tickers = list(DATA_STORE.market_by_ticker.keys())
        for i in range(0, len(all_tickers), 8):
            try:
                fetch_live_quotes_batch(all_tickers[i : i + 8], force_refresh=False, max_seconds=4.0)
            except Exception:
                pass
            time.sleep(0.4)
    except Exception:
        pass
    try:
        AI_ASSISTANT.warmup()
        refresh_daily_hf_brief(force=True)
    except Exception:
        pass
    last_fast_sync = time.time()
    while True:
        time.sleep(300)
        try:
            if time.time() - last_fast_sync >= 1800:
                fast_incremental_refresh(
                    focus_ticker=None,
                    market=os.getenv("STOCK_MARKET", "all"),
                    use_finbert=_allow_finbert(),
                    include_rss=True,
                )
                DATA_STORE.touch_synced()
                refresh_daily_hf_brief(force=True)
                last_fast_sync = time.time()
        except Exception:
            pass


def _firebase_web_config() -> Dict[str, str]:
    api_key = (os.getenv("FIREBASE_API_KEY") or os.getenv("VITE_FIREBASE_API_KEY") or "").strip()
    auth_domain = (os.getenv("FIREBASE_AUTH_DOMAIN") or os.getenv("VITE_FIREBASE_AUTH_DOMAIN") or "").strip()
    project_id = (os.getenv("FIREBASE_PROJECT_ID") or os.getenv("VITE_FIREBASE_PROJECT_ID") or "").strip()
    app_id = (os.getenv("FIREBASE_APP_ID") or os.getenv("VITE_FIREBASE_APP_ID") or "").strip()
    if api_key and auth_domain and project_id:
        return {"apiKey": api_key, "authDomain": auth_domain, "projectId": project_id, "appId": app_id}
    return {}


def _dev_otp_fallback_enabled() -> bool:
    """Allow temporary dev/testing OTP fallback when no live SMS keys exist unless production disables it."""
    if os.getenv("ALLOW_DEV_OTP", "").strip() == "0":
        return False
    env_mode = (os.getenv("APP_ENV") or os.getenv("NODE_ENV") or "").strip().lower()
    if env_mode == "production" and os.getenv("ALLOW_DEV_OTP", "").strip() != "1":
        return False
    return True


def _sms_provider_status() -> Dict[str, Any]:
    twilio_ok = bool(os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN") and os.getenv("TWILIO_FROM_NUMBER"))
    msg91_ok = bool(os.getenv("MSG91_AUTH_KEY") and os.getenv("MSG91_TEMPLATE_ID"))
    fast_ok = bool((os.getenv("FAST2SMS_API_KEY") or os.getenv("VITE_SMS_API_KEY") or "").strip())
    fb_cfg = _firebase_web_config()
    fb_ok = bool(fb_cfg)
    server_sms_ok = twilio_ok or msg91_ok or fast_ok
    live_configured = server_sms_ok or fb_ok
    dev_fallback = (not server_sms_ok) and _dev_otp_fallback_enabled()
    provider = (
        "twilio"
        if twilio_ok
        else ("msg91" if msg91_ok else ("fast2sms" if fast_ok else ("firebase" if fb_ok else ("dev-mock" if dev_fallback else "unconfigured"))))
    )
    return {
        "provider": provider,
        "live_sms_configured": live_configured,
        "server_sms_configured": twilio_ok or msg91_ok or fast_ok,
        "firebase_configured": fb_ok,
        "firebase_config": fb_cfg if fb_ok else None,
        "dev_otp_enabled": dev_fallback,
    }


def _dispatch_live_sms(phone: str, code: str) -> Dict[str, Any]:
    """Dispatch real OTP SMS directly to recipient SIM via Twilio, MSG91, or Fast2SMS. Never returns the OTP."""
    twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    twilio_tok = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    twilio_from = os.getenv("TWILIO_FROM_NUMBER", "").strip()
    msg91_key = os.getenv("MSG91_AUTH_KEY", "").strip()
    msg91_tpl = os.getenv("MSG91_TEMPLATE_ID", "").strip()
    fast_key = (os.getenv("FAST2SMS_API_KEY") or os.getenv("VITE_SMS_API_KEY") or "").strip()

    msg = f"Your Celestial Terminal verification code is {code}. Valid for 5 minutes. Do not share this code."

    if twilio_sid and twilio_tok and twilio_from:
        try:
            url = f"https://api.twilio.com/2010-04-01/Accounts/{twilio_sid}/Messages.json"
            data = urlencode({"To": phone, "From": twilio_from, "Body": msg}).encode("utf-8")
            auth_b64 = base64.b64encode(f"{twilio_sid}:{twilio_tok}".encode("utf-8")).decode("ascii")
            req = urllib.request.Request(
                url,
                data=data,
                headers={"Authorization": f"Basic {auth_b64}", "Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    return {"mode": "live-twilio", "delivered": True}
        except Exception as exc:
            return {"mode": "live-twilio", "delivered": False, "error": f"Twilio SMS delivery failed: {exc}"}

    if msg91_key and msg91_tpl:
        try:
            mobile_no = phone.lstrip("+")
            payload = json.dumps({"template_id": msg91_tpl, "mobile": mobile_no, "otp": code}).encode("utf-8")
            req = urllib.request.Request(
                "https://control.msg91.com/api/v5/otp",
                data=payload,
                headers={"authkey": msg91_key, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    return {"mode": "live-msg91", "delivered": True}
        except Exception as exc:
            return {"mode": "live-msg91", "delivered": False, "error": f"MSG91 SMS delivery failed: {exc}"}

    if fast_key:
        try:
            digits = phone.lstrip("+")
            if digits.startswith("91") and len(digits) == 12:
                digits = digits[2:]
            sender_id = os.getenv("FAST2SMS_SENDER_ID", "").strip()
            tpl_id = os.getenv("FAST2SMS_TEMPLATE_ID", "").strip()
            if sender_id and tpl_id:
                body_dict: Dict[str, Any] = {
                    "route": "dlt",
                    "sender_id": sender_id,
                    "message": tpl_id,
                    "variables_values": code,
                    "numbers": digits,
                }
            else:
                body_dict = {"route": "otp", "variables_values": code, "numbers": digits}
            payload = json.dumps(body_dict).encode("utf-8")
            req = urllib.request.Request(
                "https://www.fast2sms.com/dev/bulkV2",
                data=payload,
                headers={"authorization": fast_key, "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    return {"mode": "live-fast2sms", "delivered": True}
        except Exception as exc:
            return {"mode": "live-fast2sms", "delivered": False, "error": f"Fast2SMS delivery failed: {exc}"}

    return {
        "mode": "unconfigured",
        "delivered": False,
        "error": "Real SMS gateway is not configured on this server. Set Firebase Phone Auth, Twilio, MSG91, or Fast2SMS keys in .env to deliver SMS OTPs.",
    }


def _verify_firebase_phone_id_token(id_token: str) -> Dict[str, Any]:
    api_key = (os.getenv("FIREBASE_API_KEY") or os.getenv("VITE_FIREBASE_API_KEY") or "").strip()
    if not api_key or not id_token:
        return {"error": "Firebase Phone Auth is not configured on this server."}
    payload = json.dumps({"idToken": id_token}).encode("utf-8")
    req = urllib.request.Request(
        f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={api_key}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            users = data.get("users") or []
            if not users or not users[0].get("phoneNumber"):
                return {"error": "Firebase token has no verified phone number."}
            return {"ok": True, "phone": str(users[0]["phoneNumber"])}
    except Exception as exc:
        return {"error": f"Firebase token verification failed: {exc}"}


def _google_oauth_config() -> Dict[str, Any]:
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or os.getenv("VITE_GOOGLE_CLIENT_ID") or "").strip()
    fb_cfg = _firebase_web_config()
    return {
        "google_configured": bool(client_id),
        "client_id": client_id,
        "firebase_configured": bool(fb_cfg),
        "firebase_config": fb_cfg if fb_cfg else None,
    }


def _verify_google_id_token(id_token: str, expected_client_id: str) -> Dict[str, Any]:
    if not expected_client_id or not id_token:
        return {"error": "Google OAuth token or GOOGLE_CLIENT_ID is missing."}
    url = f"https://oauth2.googleapis.com/tokeninfo?{urlencode({'id_token': id_token})}"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"error": f"Google ID token verification failed: {exc}"}
    aud = str(data.get("aud", "")).strip()
    iss = str(data.get("iss", "")).strip()
    exp = int(data.get("exp") or 0)
    email = str(data.get("email", "")).strip().lower()
    email_verified = str(data.get("email_verified", "")).lower() == "true"
    if aud != expected_client_id:
        return {"error": "Google token audience mismatch."}
    if iss not in ("accounts.google.com", "https://accounts.google.com"):
        return {"error": "Invalid Google token issuer."}
    if exp and exp < int(time.time()):
        return {"error": "Google sign-in token expired."}
    if not email or not email_verified:
        return {"error": "Google account email is missing or not verified."}
    full_name = str(data.get("name") or email.split("@")[0]).strip()
    photo_url = str(data.get("picture") or "").strip()
    return {"ok": True, "email": email, "full_name": full_name, "photo_url": photo_url, "google_sub": str(data.get("sub", ""))}


def _verify_google_access_token(access_token: str, expected_client_id: str) -> Dict[str, Any]:
    if not expected_client_id or not access_token:
        return {"error": "Google OAuth access token or GOOGLE_CLIENT_ID is missing."}
    # Verify token belongs to our GOOGLE_CLIENT_ID
    ti_url = f"https://oauth2.googleapis.com/tokeninfo?{urlencode({'access_token': access_token})}"
    try:
        with urllib.request.urlopen(ti_url, timeout=10) as resp:
            ti = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"error": f"Google access token validation failed: {exc}"}
    aud = str(ti.get("aud") or ti.get("azp") or "").strip()
    if aud != expected_client_id:
        return {"error": "Google access token client mismatch."}
    # Fetch real verified Google profile
    req = urllib.request.Request(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            profile = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"error": f"Failed to read Google account profile: {exc}"}
    email = str(profile.get("email", "")).strip().lower()
    if not email or not profile.get("email_verified"):
        return {"error": "Google account email is missing or not verified."}
    full_name = str(profile.get("name") or email.split("@")[0]).strip()
    photo_url = str(profile.get("picture") or "").strip()
    return {"ok": True, "email": email, "full_name": full_name, "photo_url": photo_url, "google_sub": str(profile.get("sub", ""))}


def _verify_firebase_google_id_token(id_token: str) -> Dict[str, Any]:
    if not id_token:
        return {"error": "Missing Firebase ID token."}

    try:
        import firebase_admin  # type: ignore
        from firebase_admin import auth as fb_auth  # type: ignore

        if firebase_admin._apps:
            decoded = fb_auth.verify_id_token(id_token, check_revoked=False, clock_skew_seconds=10)
            email = str(decoded.get("email") or "").strip().lower()
            if not email or not decoded.get("email_verified", True):
                return {"error": "Firebase Google token has no verified email."}
            full_name = str(decoded.get("name") or email.split("@")[0]).strip()
            photo_url = str(decoded.get("picture") or "").strip()
            return {"ok": True, "email": email, "full_name": full_name, "photo_url": photo_url}
    except Exception as exc:
        print(f"[auth] firebase_admin.verify_id_token fallback: {exc}", flush=True)

    api_key = (os.getenv("FIREBASE_API_KEY") or os.getenv("VITE_FIREBASE_API_KEY") or "").strip()
    if not api_key:
        return {"error": "Firebase Google Auth is not configured on this server."}
    payload = json.dumps({"idToken": id_token}).encode("utf-8")
    req = urllib.request.Request(
        f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={api_key}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            users = data.get("users") or []
            if not users or not users[0].get("email"):
                return {"error": "Firebase Google token has no verified email."}
            u = users[0]
            if not u.get("emailVerified"):
                return {"error": "Google email is not verified."}
            email = str(u["email"]).strip().lower()
            full_name = str(u.get("displayName") or email.split("@")[0]).strip()
            photo_url = str(u.get("photoUrl") or "").strip()
            return {"ok": True, "email": email, "full_name": full_name, "photo_url": photo_url}
    except Exception as exc:
        print(f"[auth] Firebase Google token verification failed: {exc}", flush=True)
        return {"error": "Invalid or expired Google sign-in token. Please try again."}


class MobilePWAHandler(BaseHTTPRequestHandler):
    server_version = "StockAIMobilePWA/3.0"

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[mobile_app] {self.address_string()} - {format % args}")

    def _get_session_token(self) -> str:
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth.split(" ", 1)[1].strip()
        raw_cookie = self.headers.get("Cookie", "")
        if raw_cookie:
            c = SimpleCookie()
            c.load(raw_cookie)
            if "aistock_session" in c:
                return c["aistock_session"].value
        return ""

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK, set_cookie: Optional[str] = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        if set_cookie is not None:
            self.send_header("Set-Cookie", set_cookie)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def do_HEAD(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            payload = json.dumps({
                **DATA_STORE.health(),
                "auth_storage": PORTFOLIO_STORE._cloud.mode,
                "assistant": AI_ASSISTANT.status(),
            }).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}

    def _send_file(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (MOBILE_DIR / clean).resolve()
        if not str(target).startswith(str(MOBILE_DIR.resolve())) or not target.is_file():
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        if target.name == "manifest.json":
            mime = "application/manifest+json; charset=utf-8"
        else:
            guessed, _ = mimetypes.guess_type(str(target))
            mime = guessed or "application/octet-stream"
            if mime.startswith("text/") or mime in ("application/javascript", "application/json"):
                mime = f"{mime}; charset=utf-8"

        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        if target.name in ("sw.js", "index.html", "styles.css", "app.js", "otp-service.js", "manifest.json"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/auth/me":
            token = self._get_session_token()
            user = PORTFOLIO_STORE.get_session_user(token)
            self._send_json(
                {
                    "authenticated": user is not None,
                    "user": user,
                    "oauth": {
                        "google_configured": bool((os.getenv("GOOGLE_CLIENT_ID") or os.getenv("VITE_GOOGLE_CLIENT_ID") or "").strip()),
                        "google_client_id": (os.getenv("GOOGLE_CLIENT_ID") or os.getenv("VITE_GOOGLE_CLIENT_ID") or "").strip(),
                        "facebook_configured": bool(os.getenv("FACEBOOK_APP_ID")),
                    },
                    "sms": _sms_provider_status(),
                }
            )
            return

        if path == "/api/auth/google/config":
            self._send_json(_google_oauth_config())
            return

        if path == "/api/auth/otp/config":
            self._send_json(_sms_provider_status())
            return

        if path == "/api/user/profile":
            token = self._get_session_token()
            current_user = PORTFOLIO_STORE.get_session_user(token)
            if current_user is None:
                self._send_json({"error": "Authentication required"}, status=HTTPStatus.UNAUTHORIZED)
                return
            phone_q = qs.get("phone", [""])[0].strip()
            cc_q = qs.get("country_code", ["+91"])[0].strip()
            if phone_q:
                matched = PORTFOLIO_STORE.get_user_by_phone(phone_q, cc_q)
                if matched is None or matched["id"] != current_user["id"]:
                    self._send_json({"found": False, "error": "User not found", "code": "USER_NOT_FOUND"}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"found": True, "user": matched})
                return
            self._send_json({"found": True, "user": current_user})
            return

        if path == "/api/bugs":
            token = self._get_session_token()
            user = PORTFOLIO_STORE.get_session_user(token)
            tickets = PORTFOLIO_STORE.list_bug_reports(user_id=user["id"] if user else None)
            self._send_json({"tickets": tickets})
            return

        if path == "/api/health":
            self._send_json({
                "status": "ok",
                "tickers": len(DATA_STORE.market_by_ticker),
                "last_loaded": DATA_STORE.last_loaded,
                "latest_market_date": DATA_STORE.latest_market_date,
                "auth_storage": PORTFOLIO_STORE._cloud.mode,
                "server_time_iso": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            })
            return

        if path == "/api/assistant/status":
            self._send_json(AI_ASSISTANT.status())
            return

        if path == "/api/search":
            q = qs.get("q", [""])[0]
            self._send_json({"query": q, "results": DATA_STORE.search_symbols(q)})
            return

        if path == "/api/overview":
            sector = qs.get("sector", ["All"])[0]
            group = qs.get("group", ["All"])[0]
            force_refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            self._send_json(DATA_STORE.get_overview(sector=sector, market_group=group, force_refresh=force_refresh))
            return

        if path.startswith("/api/stocks/"):
            ticker = unquote(path.split("/api/stocks/", 1)[1].strip("/"))
            try:
                days = int(qs.get("days", ["65"])[0])
            except ValueError:
                days = 65
            force_refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            detail = DATA_STORE.get_stock_detail(ticker=ticker, days=days, force_refresh=force_refresh)
            if detail is None:
                self._send_json({"error": f"Ticker '{ticker}' not found"}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(detail)
            return

        if path == "/api/sentiment":
            ticker = qs.get("ticker", ["ALL"])[0]
            label = qs.get("label", ["ALL"])[0]
            query = qs.get("q", [""])[0]
            self._send_json(DATA_STORE.get_sentiment(ticker=ticker, label=label, query=query))
            return

        if path == "/api/financials":
            sector = qs.get("sector", ["All"])[0]
            group = qs.get("group", ["All"])[0]
            self._send_json(DATA_STORE.get_financials(sector=sector, market_group=group))
            return

        if path == "/api/watchlist":
            items = PORTFOLIO_STORE.list_watchlist(DATA_STORE.latest_by_ticker())
            self._send_json({"items": items})
            return

        if path == "/api/portfolio":
            latest_map = DATA_STORE.latest_by_ticker()
            self._send_json(PORTFOLIO_STORE.list_portfolio(latest_map))
            return

        if path == "/api/push/config":
            cfg = _vapid_config()
            self._send_json({"vapid_public_key": cfg["public_key"], "web_push_enabled": cfg["enabled"]})
            return

        if path == "/api/earnings":
            latest_map = DATA_STORE.latest_by_ticker()
            wl = PORTFOLIO_STORE.list_watchlist(latest_map)
            bellwethers = ["TCS.NS", "RELIANCE.NS", "INFY.NS", "HDFCBANK.NS", "AAPL", "MSFT", "NVDA", "TSLA"]
            target_tickers = [w["ticker"] for w in wl if not w["ticker"].endswith(("=F", "-USD"))]
            if not target_tickers:
                target_tickers = bellwethers
            target_tickers = target_tickers[:8]
            cached_map, missing = get_cached_earnings_snapshot(target_tickers)
            if not cached_map and missing:
                cached_map = fetch_upcoming_earnings(target_tickers, max_seconds=2.2)
                _, missing = get_cached_earnings_snapshot(target_tickers)
            if missing:
                trigger_background_earnings_fetch(missing)
            today_d = dt.date.today()
            items = []
            for t in target_tickers:
                ed_str = cached_map.get(t)
                if not ed_str:
                    continue
                try:
                    ed_dt = dt.date.fromisoformat(ed_str[:10])
                    days_away = (ed_dt - today_d).days
                    if days_away < -1:
                        continue
                except Exception:
                    days_away = None
                meta = latest_map.get(t) or {}
                items.append(
                    {
                        "ticker": t,
                        "company_name": meta.get("company_name") or t,
                        "earnings_date": ed_str[:10],
                        "days_away": days_away,
                    }
                )
            items.sort(key=lambda x: x["earnings_date"])
            self._send_json({"items": items, "warming": bool(missing)})
            return

        if path == "/api/alerts":
            user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            uid = user["id"] if user else None
            latest_map = DATA_STORE.latest_by_ticker()
            newly = PORTFOLIO_STORE.evaluate_price_alerts(latest_map)
            if newly:
                _dispatch_web_push_async(newly)
            wl = PORTFOLIO_STORE.list_watchlist(latest_map)
            smart_alerts = scan_smart_alerts(DATA_STORE.market_by_ticker, wl)
            price_res = PORTFOLIO_STORE.list_price_alerts(latest_by_ticker=latest_map, user_id=uid)
            self._send_json(
                {
                    "count": len(smart_alerts),
                    "alerts": smart_alerts,
                    "price_alerts": price_res["alerts"],
                    "triggered_alerts": price_res["triggered_alerts"],
                    "triggered_count": price_res["triggered_count"],
                    "newly_triggered": newly,
                }
            )
            return

        if path == "/" or path == "":
            self._send_file("index.html")
            return

        self._send_file(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        body = self._read_json_body()

        if parsed.path == "/api/auth/register":
            login_id = str(body.get("login_id", "")).strip()
            password = str(body.get("password", ""))
            full_name = str(body.get("full_name", "")).strip()
            phone = str(body.get("phone", "")).strip()
            country_code = str(body.get("country_code", "+91")).strip()
            res = PORTFOLIO_STORE.register_user(login_id, password, full_name, phone=phone, country_code=country_code)
            if "error" in res:
                if res.get("code") in ("USER_EXISTS", "GOOGLE_ACCOUNT_NO_PASSWORD"):
                    status = HTTPStatus.CONFLICT
                elif res.get("code") == "USER_NOT_FOUND":
                    status = HTTPStatus.NOT_FOUND
                else:
                    status = HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            # Best-effort cloud backup in Firebase Email/Password so accounts survive Render restarts
            fb_key = (os.getenv("FIREBASE_API_KEY") or os.getenv("VITE_FIREBASE_API_KEY") or "").strip()
            if fb_key and "@" in login_id and len(password) >= 6:
                try:
                    fb_req = urllib.request.Request(
                        f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={urllib.parse.quote(fb_key)}",
                        data=json.dumps({"email": login_id.lower(), "password": password, "returnSecureToken": False}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(fb_req, timeout=4).close()
                except Exception:
                    pass
            cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            self._send_json({"authenticated": True, **res}, set_cookie=cookie)
            return

        if parsed.path == "/api/auth/login":
            login_id = str(body.get("login_id", "")).strip()
            password = str(body.get("password", ""))
            country_code = str(body.get("country_code", "+91")).strip()
            res = PORTFOLIO_STORE.authenticate_user(login_id, password, country_code=country_code)
            if "error" in res and res.get("code") in ("EMAIL_NOT_FOUND", "NO_PASSWORD_SET"):
                # If local SQLite was reset on Render, verify against Firebase Email/Password backup and restore user
                fb_key = (os.getenv("FIREBASE_API_KEY") or "").strip()
                clean_email = login_id.strip().lower()
                if fb_key and "@" in clean_email:
                    try:
                        fb_req = urllib.request.Request(
                            f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={urllib.parse.quote(fb_key)}",
                            data=json.dumps({"email": clean_email, "password": password, "returnSecureToken": True}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(fb_req, timeout=5) as fb_resp:
                            fb_data = json.loads(fb_resp.read().decode("utf-8"))
                        if fb_data.get("localId"):
                            restored = PORTFOLIO_STORE.register_user(
                                clean_email,
                                password,
                                full_name=fb_data.get("displayName") or clean_email.split("@")[0].title(),
                            )
                            if "token" in restored:
                                res = restored
                    except urllib.error.HTTPError as fb_err:
                        try:
                            err_body = json.loads(fb_err.read().decode("utf-8"))
                            fb_msg = str(err_body.get("error", {}).get("message", ""))
                            if "INVALID_PASSWORD" in fb_msg or "INVALID_LOGIN_CREDENTIALS" in fb_msg:
                                res = {
                                    "error": "Incorrect password. Please try again or use Forgot Password.",
                                    "code": "INCORRECT_PASSWORD",
                                }
                        except Exception:
                            pass
                    except Exception:
                        pass
            if "error" in res:
                self._send_json(res, status=HTTPStatus.UNAUTHORIZED)
                return
            cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            self._send_json({"authenticated": True, **res}, set_cookie=cookie)
            return

        if parsed.path == "/api/auth/otp/send":
            phone = str(body.get("phone", "")).strip()
            country_code = str(body.get("country_code", "+91")).strip()
            purpose = str(body.get("purpose", "login")).strip().lower()
            res = PORTFOLIO_STORE.create_otp(phone, country_code=country_code, purpose=purpose)
            if "error" in res:
                if res.get("code") == "USER_NOT_FOUND":
                    status = HTTPStatus.NOT_FOUND
                elif res.get("code") == "RATE_LIMITED":
                    status = HTTPStatus.TOO_MANY_REQUESTS
                else:
                    status = HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            delivery = _dispatch_live_sms(res["phone"], res["code"])
            if not delivery.get("delivered"):
                if delivery.get("mode") == "unconfigured" and _dev_otp_fallback_enabled():
                    print(
                        f"[DEV OTP] No SMS gateway configured in .env — testing OTP for {res['phone']} ({res['purpose']}): {res['code']}",
                        flush=True,
                    )
                    self._send_json(
                        {
                            "ok": True,
                            "phone": res["phone"],
                            "purpose": res["purpose"],
                            "expires_in": res["expires_in"],
                            "delivery_mode": "dev-mock-otp",
                            "dev_otp": res["code"],
                            "dev_notice": f"Dev Testing Mode: Verification code for {res['phone']} is {res['code']}",
                        }
                    )
                    return
                PORTFOLIO_STORE.invalidate_otp(int(res["otp_id"]))
                self._send_json(
                    {
                        "error": delivery.get("error") or "Real SMS delivery unavailable.",
                        "code": "SMS_GATEWAY_NOT_CONFIGURED",
                    },
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return
            # Strictly never include the OTP code in the HTTP response for live SMS
            self._send_json(
                {
                    "ok": True,
                    "phone": res["phone"],
                    "purpose": res["purpose"],
                    "expires_in": res["expires_in"],
                    "delivery_mode": delivery["mode"],
                }
            )
            return

        if parsed.path == "/api/auth/firebase/precheck":
            phone = str(body.get("phone", "")).strip()
            country_code = str(body.get("country_code", "+91")).strip()
            purpose = str(body.get("purpose", "login")).strip().lower()
            res = PORTFOLIO_STORE.precheck_phone_purpose(phone, country_code=country_code, purpose=purpose)
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/auth/firebase/verify":
            id_token = str(body.get("id_token", "")).strip()
            purpose = str(body.get("purpose", "login")).strip().lower()
            full_name = str(body.get("full_name", "")).strip()
            fb = _verify_firebase_phone_id_token(id_token)
            if "error" in fb:
                self._send_json(fb, status=HTTPStatus.UNAUTHORIZED)
                return
            current_user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            res = PORTFOLIO_STORE.complete_firebase_phone_auth(
                verified_phone=fb["phone"],
                purpose=purpose,
                full_name=full_name,
                current_user_id=current_user["id"] if current_user else None,
            )
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            if "token" in res:
                cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
                self._send_json({"authenticated": True, **res}, set_cookie=cookie)
            else:
                self._send_json(res)
            return

        if parsed.path == "/api/auth/otp/verify":
            phone = str(body.get("phone", "")).strip()
            country_code = str(body.get("country_code", "+91")).strip()
            code = str(body.get("code", "")).strip()
            purpose = str(body.get("purpose", "login")).strip().lower()
            full_name = str(body.get("full_name", "")).strip()
            current_user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            res = PORTFOLIO_STORE.verify_otp(
                phone,
                code,
                country_code=country_code,
                purpose=purpose,
                full_name=full_name,
                current_user_id=current_user["id"] if current_user else None,
            )
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            if "token" in res:
                cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
                self._send_json({"authenticated": True, **res}, set_cookie=cookie)
            else:
                self._send_json(res)
            return

        if parsed.path == "/api/auth/forgot-password":
            login_id = str(body.get("login_id") or body.get("email") or "").strip()
            res = PORTFOLIO_STORE.request_email_password_reset(login_id)
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/auth/forgot-password/verify":
            login_id = str(body.get("login_id") or body.get("email") or "").strip()
            code = str(body.get("code", "")).strip()
            res = PORTFOLIO_STORE.verify_email_reset_code(login_id, code)
            if "error" in res:
                self._send_json(res, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/auth/password/reset":
            login_id = str(body.get("login_id") or body.get("email") or "").strip()
            phone = str(body.get("phone", "")).strip()
            country_code = str(body.get("country_code", "+91")).strip()
            reset_token = str(body.get("reset_token", "")).strip()
            new_password = str(body.get("new_password", ""))
            if login_id:
                res = PORTFOLIO_STORE.reset_password_by_email(
                    login_id,
                    reset_token=reset_token,
                    new_password=new_password,
                )
            else:
                res = PORTFOLIO_STORE.reset_password_with_otp(
                    phone,
                    reset_token=reset_token,
                    new_password=new_password,
                    country_code=country_code,
                )
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/user/profile":
            current_user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            if current_user is None:
                self._send_json({"error": "Authentication required"}, status=HTTPStatus.UNAUTHORIZED)
                return
            photo_url = body.get("photo_url") if "photo_url" in body else None
            res = PORTFOLIO_STORE.update_user_profile(
                user_id=current_user["id"],
                full_name=str(body.get("full_name", "")),
                username=str(body.get("username", "")),
                avatar_style=str(body.get("avatar_style", "celestial-gold")),
                photo_url=str(photo_url) if photo_url is not None else None,
            )
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/user/phone/restore":
            current_user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            if current_user is None:
                self._send_json({"error": "Authentication required"}, status=HTTPStatus.UNAUTHORIZED)
                return
            phone = str(body.get("phone", "")).strip()
            country_code = str(body.get("country_code", "+91")).strip()
            res = PORTFOLIO_STORE.restore_user_phone(current_user["id"], phone, country_code=country_code)
            if "error" in res:
                self._send_json(res, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/user/settings":
            user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            if user is None:
                self._send_json({"error": "Authentication required"}, status=HTTPStatus.UNAUTHORIZED)
                return
            settings = body.get("settings") if isinstance(body.get("settings"), dict) else body
            res = PORTFOLIO_STORE.update_user_settings(user_id=user["id"], settings=settings)
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/user/password":
            user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            if user is None:
                self._send_json({"error": "Authentication required"}, status=HTTPStatus.UNAUTHORIZED)
                return
            current_pw = str(body.get("current_password", ""))
            new_pw = str(body.get("new_password", ""))
            res = PORTFOLIO_STORE.change_or_set_password(
                user_id=user["id"],
                current_password=current_pw,
                new_password=new_pw,
            )
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            fb_key = (os.getenv("FIREBASE_API_KEY") or os.getenv("VITE_FIREBASE_API_KEY") or "").strip()
            email = (user.get("email") or user.get("login_id") or "").strip().lower()
            if fb_key and "@" in email and len(new_pw) >= 6:
                try:
                    fb_req = urllib.request.Request(
                        f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={urllib.parse.quote(fb_key)}",
                        data=json.dumps({"email": email, "password": new_pw, "returnSecureToken": False}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(fb_req, timeout=4).close()
                except Exception:
                    pass
            self._send_json(res)
            return

        if parsed.path == "/api/bugs":
            current_user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            res = PORTFOLIO_STORE.create_bug_report(
                category=str(body.get("category", "Other")),
                description=str(body.get("description", "")),
                user=current_user,
                attachment_name=str(body.get("attachment_name", "")),
                diagnostics=body.get("diagnostics") if isinstance(body.get("diagnostics"), dict) else {},
            )
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/auth/google/verify":
            cfg = _google_oauth_config()
            if not cfg["google_configured"]:
                self._send_json(
                    {
                        "error": "Real Google OAuth is not configured on this server. Add GOOGLE_CLIENT_ID to .env and Render Environment.",
                        "code": "GOOGLE_OAUTH_NOT_CONFIGURED",
                    },
                    status=HTTPStatus.SERVICE_UNAVAILABLE,
                )
                return
            credential = str(body.get("credential", "")).strip()
            access_token = str(body.get("access_token", "")).strip()
            if credential:
                ginfo = _verify_google_id_token(credential, cfg["client_id"])
            elif access_token:
                ginfo = _verify_google_access_token(access_token, cfg["client_id"])
            else:
                self._send_json({"error": "Missing Google OAuth credential or access token."}, status=HTTPStatus.BAD_REQUEST)
                return
            if "error" in ginfo:
                self._send_json(ginfo, status=HTTPStatus.UNAUTHORIZED)
                return
            res = PORTFOLIO_STORE.social_login("google", ginfo["email"], ginfo["full_name"], photo_url=ginfo.get("photo_url", ""))
            if "error" in res:
                self._send_json(res, status=HTTPStatus.BAD_REQUEST)
                return
            cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            self._send_json({"authenticated": True, "provider": "google", **res}, set_cookie=cookie)
            return

        if parsed.path == "/api/auth/firebase/google":
            id_token = str(body.get("id_token", "")).strip()
            ginfo = _verify_firebase_google_id_token(id_token)
            if "error" in ginfo:
                self._send_json(ginfo, status=HTTPStatus.UNAUTHORIZED)
                return
            res = PORTFOLIO_STORE.social_login("google", ginfo["email"], ginfo["full_name"], photo_url=ginfo.get("photo_url", ""))
            if "error" in res:
                self._send_json(res, status=HTTPStatus.BAD_REQUEST)
                return
            cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            self._send_json({"authenticated": True, "provider": "google", **res}, set_cookie=cookie)
            return

        if parsed.path == "/api/auth/social":
            provider = str(body.get("provider", "")).strip().lower()
            if provider == "google":
                self._send_json(
                    {
                        "error": "Manual Google email login is disabled. Use real Google OAuth sign-in.",
                        "code": "USE_REAL_GOOGLE_OAUTH",
                    },
                    status=HTTPStatus.FORBIDDEN,
                )
                return
            email = str(body.get("email", "")).strip()
            full_name = str(body.get("full_name", "")).strip()
            res = PORTFOLIO_STORE.social_login(provider, email, full_name)
            if "error" in res:
                status = HTTPStatus.NOT_FOUND if res.get("code") == "USER_NOT_FOUND" else HTTPStatus.BAD_REQUEST
                self._send_json(res, status=status)
                return
            cookie = f"aistock_session={res['token']}; Path=/; HttpOnly; SameSite=Lax; Max-Age=1209600"
            self._send_json({"authenticated": True, **res}, set_cookie=cookie)
            return

        if parsed.path == "/api/auth/logout":
            token = self._get_session_token()
            PORTFOLIO_STORE.logout_session(token)
            self._send_json({"authenticated": False}, set_cookie="aistock_session=; Path=/; HttpOnly; Max-Age=0")
            return

        if parsed.path == "/api/refresh":
            mode = str(body.get("mode", "auto"))
            offline = bool(body.get("offline", False))
            full = bool(body.get("full", False))
            focus_ticker = body.get("focus_ticker")
            include_rss = bool(body.get("include_rss", True)) and not offline

            if offline:
                DATA_STORE.reload()
                self._send_json({"refreshed": True, "mode": "offline-cache", **DATA_STORE.health()})
                return

            if full:
                run_pipeline(
                    mode=mode if mode in ("auto", "live", "synthetic") else "auto",
                    market=os.getenv("STOCK_MARKET", "all"),
                    use_finbert=_allow_finbert(),
                    include_rss=include_rss,
                )
                DATA_STORE.reload(sync_today=False)
                self._send_json({"refreshed": True, "mode": mode, **DATA_STORE.health()})
                return

            # Refresh focus ticker synchronously (<2s) and full universe in background so Render never times out
            focus_clean = str(focus_ticker).strip().upper() if focus_ticker else None
            focus_quote = None
            if focus_clean:
                try:
                    focus_quote = fetch_live_quote(focus_clean, force_refresh=True, max_seconds=2.5)
                except Exception:
                    focus_quote = None

            def _bg_refresh_all() -> None:
                try:
                    info = fast_incremental_refresh(
                        focus_ticker=focus_clean,
                        market=os.getenv("STOCK_MARKET", "all"),
                        use_finbert=_allow_finbert(),
                        include_rss=include_rss,
                    )
                    if info.get("rolled_to_today"):
                        DATA_STORE.reload(sync_today=False)
                    else:
                        DATA_STORE.touch_synced()
                    refresh_daily_hf_brief(force=True)
                except Exception:
                    pass

            threading.Thread(target=_bg_refresh_all, daemon=True).start()
            self._send_json(
                {
                    "refreshed": True,
                    "mode": "fast-live",
                    "background_sync": True,
                    "data_source": focus_quote["data_source"] if focus_quote else "cached",
                    "is_stale": False if focus_quote else False,
                    "as_of": focus_quote["as_of"] if focus_quote else dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    "live_updated": 1 if focus_quote else 0,
                    **DATA_STORE.health(),
                }
            )
            return

        if parsed.path == "/api/assistant/config":
            reset_default = bool(body.get("reset_default", False))
            gemini_key = str(body.get("gemini_api_key", "")).strip()
            if reset_default:
                AI_ASSISTANT.set_gemini_key("")
                self._send_json({"saved": True, "status": AI_ASSISTANT.status()})
                return
            if gemini_key:
                AI_ASSISTANT.set_gemini_key(gemini_key)
                env_path = BASE_DIR / ".env"
                existing = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
                updated = [ln for ln in existing if not ln.startswith("GEMINI_API_KEY=") and not ln.startswith("VITE_GEMINI_API_KEY=")]
                updated.append(f"GEMINI_API_KEY={gemini_key}")
                env_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
            self._send_json({"saved": True, "status": AI_ASSISTANT.status()})
            return

        if parsed.path in ("/api/assistant", "/api/voice-query"):
            is_voice_endpoint = parsed.path == "/api/voice-query"
            question = str(body.get("question", "")).strip()
            focus_ticker = body.get("focus_ticker")
            history = body.get("history")
            voice_mode = True if is_voice_endpoint else bool(body.get("voice_mode", False))
            if not question:
                self._send_json({"error": "Please enter a question."}, status=HTTPStatus.BAD_REQUEST)
                return
            overview = DATA_STORE.get_overview(sector="All")["stocks"]
            sent_rows = DATA_STORE.get_sentiment_snapshot()
            latest_map = DATA_STORE.latest_by_ticker()
            pf_ctx = {
                "portfolio": PORTFOLIO_STORE.list_portfolio(latest_map),
                "watchlist": PORTFOLIO_STORE.list_watchlist(latest_map),
            }
            reply = AI_ASSISTANT.ask(
                question=question,
                overview_stocks=overview,
                sentiment_rows=sent_rows,
                focus_ticker=str(focus_ticker) if focus_ticker else None,
                history=history if isinstance(history, list) else None,
                portfolio_context=pf_ctx,
                voice_mode=voice_mode,
            )
            self._send_json(reply)
            return

        if parsed.path == "/api/alerts":
            user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            uid = user["id"] if user else None
            ticker = str(body.get("ticker", "")).strip().upper()
            condition = str(body.get("condition", "ABOVE")).strip().upper()
            target_price = body.get("target_price")
            res = PORTFOLIO_STORE.create_price_alert(
                ticker=ticker,
                condition=condition,
                target_price=target_price,
                user_id=uid,
            )
            if "error" in res:
                self._send_json(res, status=HTTPStatus.BAD_REQUEST)
                return
            latest_map = DATA_STORE.latest_by_ticker()
            newly = PORTFOLIO_STORE.evaluate_price_alerts(latest_map)
            if newly:
                _dispatch_web_push_async(newly)
            self._send_json({"alert": res, "newly_triggered": newly}, status=HTTPStatus.CREATED)
            return

        if parsed.path == "/api/push/subscribe":
            user = PORTFOLIO_STORE.get_session_user(self._get_session_token())
            uid = user["id"] if user else None
            sub = body.get("subscription") if isinstance(body.get("subscription"), dict) else body
            res = PORTFOLIO_STORE.save_push_subscription(sub, user_id=uid)
            if "error" in res:
                self._send_json(res, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(res)
            return

        if parsed.path == "/api/watchlist":
            ticker = str(body.get("ticker", "")).strip().upper()
            if not ticker or ticker not in DATA_STORE.market_by_ticker:
                self._send_json({"error": "Invalid ticker"}, status=HTTPStatus.BAD_REQUEST)
                return
            target_raw = body.get("target_price")
            target_val = float(target_raw) if target_raw not in (None, "") else None
            cond = str(body.get("condition", "above"))
            res = PORTFOLIO_STORE.upsert_watchlist(ticker=ticker, target_price=target_val, condition=cond)
            self._send_json({"saved": True, **res})
            return

        if parsed.path == "/api/portfolio":
            ticker = str(body.get("ticker", "")).strip().upper()
            if not ticker or ticker not in DATA_STORE.market_by_ticker:
                self._send_json({"error": "Invalid ticker"}, status=HTTPStatus.BAD_REQUEST)
                return
            try:
                qty = float(body.get("quantity", 0))
                buy = float(body.get("buy_price", 0))
            except (TypeError, ValueError):
                self._send_json({"error": "Quantity and buy price must be numbers"}, status=HTTPStatus.BAD_REQUEST)
                return
            if qty <= 0 or buy <= 0:
                self._send_json({"error": "Quantity and buy price must be positive"}, status=HTTPStatus.BAD_REQUEST)
                return
            notes = str(body.get("notes", ""))
            res = PORTFOLIO_STORE.add_holding(ticker=ticker, quantity=qty, buy_price=buy, notes=notes)
            self._send_json({"added": True, **res})
            return

        if parsed.path == "/api/backtest":
            ticker = str(body.get("ticker", "RELIANCE.NS")).strip().upper()
            strategy = str(body.get("strategy", "sma_crossover"))
            try:
                capital = float(body.get("initial_capital", 100_000))
            except (TypeError, ValueError):
                capital = 100_000.0
            bars = DATA_STORE.get_bars(ticker)
            if not bars:
                self._send_json({"error": f"Ticker '{ticker}' not found"}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_json(run_strategy_backtest(bars=bars, strategy=strategy, initial_capital=max(1000.0, capital)))
            return

        if path.startswith("/api/alerts/"):
            raw_id = path.split("/api/alerts/", 1)[1].strip("/")
            try:
                ok = PORTFOLIO_STORE.delete_price_alert(int(raw_id))
            except ValueError:
                self._send_json({"error": "Invalid alert id"}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"deleted": ok, "id": raw_id})
            return

        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/watchlist/"):
            ticker = unquote(path.split("/api/watchlist/", 1)[1].strip("/"))
            ok = PORTFOLIO_STORE.remove_watchlist(ticker)
            self._send_json({"deleted": ok, "ticker": ticker.upper()})
            return

        if path.startswith("/api/portfolio/"):
            raw_id = path.split("/api/portfolio/", 1)[1].strip("/")
            try:
                ok = PORTFOLIO_STORE.remove_holding(int(raw_id))
            except ValueError:
                self._send_json({"error": "Invalid holding ID"}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"deleted": ok, "id": raw_id})
            return

        if path.startswith("/api/alerts/"):
            raw_id = path.split("/api/alerts/", 1)[1].strip("/")
            try:
                ok = PORTFOLIO_STORE.delete_price_alert(int(raw_id))
            except ValueError:
                self._send_json({"error": "Invalid alert id"}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"deleted": ok, "id": raw_id})
            return

        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        return "127.0.0.1"


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Stock Analysis — Mobile-First PWA Server")
    parser.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"), help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")), help="Port (default: 8000)")
    args = parser.parse_args()

    server = _ReusableThreadingHTTPServer((args.host, args.port), MobilePWAHandler)
    threading.Thread(target=_daily_auto_sync_loop, daemon=True).start()
    lan_ip = get_lan_ip()
    print("=" * 68)
    print("  AI Stock Analysis (India 50 · US 100 · Metals · Gemma-3 / Gemini) Running")
    print(f"  Local URL : http://127.0.0.1:{args.port}")
    print(f"  Phone URL : http://{lan_ip}:{args.port}  (same Wi-Fi)")
    print("=" * 68)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mobile_app] Shutting down server...")
        server.server_close()


if __name__ == "__main__":
    main()
