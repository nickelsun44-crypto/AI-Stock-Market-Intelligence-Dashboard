"""
Mobile-First PWA Server & JSON API for AI-Powered Stock Market Intelligence
===========================================================================
Zero-dependency Python HTTP server (stdlib ThreadingHTTPServer) serving:
  1. Mobile-first Progressive Web App (mobile/) installable on Android & iOS
  2. REST JSON APIs backed by stock_market_data.csv & stock_ai_sentiment.csv

Usage:
  python mobile_app.py
  python mobile_app.py --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import mimetypes
import os
import socket
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

from stock_ai_pipeline import MARKET_CSV_PATH, SENTIMENT_CSV_PATH, run_pipeline

BASE_DIR = Path(__file__).resolve().parent
MOBILE_DIR = BASE_DIR / "mobile"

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
        self.reload()

    @staticmethod
    def _parse_market_row(row: Dict[str, str]) -> Dict[str, Any]:
        float_fields = (
            "open", "high", "low", "close", "adj_close", "typical_price",
            "daily_return_pct", "sma_20", "sma_50", "rsi_14", "volume_spike_ratio",
            "volatility_20d_pct", "high_52w", "low_52w", "market_cap_b", "pe_ratio",
            "eps", "revenue_growth_yoy_pct", "profit_margin_pct", "debt_to_equity",
            "beta", "dividend_yield_pct",
        )
        parsed: Dict[str, Any] = dict(row)
        for key in float_fields:
            parsed[key] = float(row[key])
        parsed["volume"] = int(float(row["volume"]))
        parsed["volume_ma_20"] = int(float(row["volume_ma_20"]))
        return parsed

    @staticmethod
    def _parse_sentiment_row(row: Dict[str, str]) -> Dict[str, Any]:
        parsed: Dict[str, Any] = dict(row)
        for key in ("sentiment_score", "confidence_score", "same_day_return_pct", "volume_spike_ratio"):
            parsed[key] = float(row[key])
        return parsed

    def reload(self) -> None:
        with self._lock:
            if not MARKET_CSV_PATH.exists() or not SENTIMENT_CSV_PATH.exists():
                run_pipeline(mode="auto")

            by_ticker: Dict[str, List[Dict[str, Any]]] = {}
            sectors_set = set()
            with MARKET_CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    item = self._parse_market_row(row)
                    by_ticker.setdefault(item["ticker"], []).append(item)
                    sectors_set.add(item["sector"])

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
            self.last_loaded = dt.datetime.now().isoformat(timespec="seconds")

    def get_overview(self, sector: str = "All") -> Dict[str, Any]:
        with self._lock:
            sent_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
            for s in self.sentiment_rows:
                sent_by_ticker.setdefault(s["ticker"], []).append(s)

            tickers_summary: List[Dict[str, Any]] = []
            for ticker, bars in sorted(self.market_by_ticker.items()):
                latest = bars[-1]
                if sector != "All" and latest["sector"] != sector:
                    continue
                first = bars[0]
                period_ret = ((latest["close"] - first["close"]) / first["close"]) * 100.0 if first["close"] else 0.0
                t_sent = sent_by_ticker.get(ticker, [])
                avg_sent = sum(x["sentiment_score"] for x in t_sent) / len(t_sent) if t_sent else 0.0
                bullish_pct = (
                    (sum(1 for x in t_sent if x["sentiment_label"] == "Bullish") / len(t_sent)) * 100.0
                    if t_sent
                    else 0.0
                )
                sparkline = [b["close"] for b in bars[-24:]]
                tickers_summary.append(
                    {
                        "ticker": ticker,
                        "company_name": latest["company_name"],
                        "sector": latest["sector"],
                        "industry": latest["industry"],
                        "date": latest["date"],
                        "close": latest["close"],
                        "daily_return_pct": latest["daily_return_pct"],
                        "period_return_pct": round(period_ret, 2),
                        "volume": latest["volume"],
                        "volume_ma_20": latest["volume_ma_20"],
                        "volume_spike_ratio": latest["volume_spike_ratio"],
                        "sma_20": latest["sma_20"],
                        "sma_50": latest["sma_50"],
                        "rsi_14": latest["rsi_14"],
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
                    }
                )

            tickers_summary.sort(key=lambda x: x["market_cap_b"], reverse=True)
            return {
                "sectors": self.sectors,
                "last_loaded": self.last_loaded,
                "count": len(tickers_summary),
                "stocks": tickers_summary,
            }

    def get_stock_detail(self, ticker: str, days: int = 90) -> Dict[str, Any] | None:
        with self._lock:
            bars = self.market_by_ticker.get(ticker.upper())
            if not bars:
                return None
            sliced = bars[-max(5, min(days, len(bars))):]
            latest = bars[-1]
            window_start = sliced[0]
            window_ret = (
                ((latest["close"] - window_start["close"]) / window_start["close"]) * 100.0
                if window_start["close"]
                else 0.0
            )
            t_sent = [s for s in self.sentiment_rows if s["ticker"] == ticker.upper()]
            avg_sent = sum(x["sentiment_score"] for x in t_sent) / len(t_sent) if t_sent else 0.0
            bullish_pct = (
                (sum(1 for x in t_sent if x["sentiment_label"] == "Bullish") / len(t_sent)) * 100.0
                if t_sent
                else 0.0
            )

            return {
                "ticker": ticker.upper(),
                "company_name": latest["company_name"],
                "sector": latest["sector"],
                "industry": latest["industry"],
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
                if q and q not in row["headline"].lower() and q not in row["ai_insight"].lower() and q not in row["catalyst_category"].lower() and q not in row["ticker"].lower():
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
                "items": filtered[:60],
            }

    def get_financials(self, sector: str = "All") -> Dict[str, Any]:
        with self._lock:
            overview = self.get_overview(sector=sector)["stocks"]
            sector_groups: Dict[str, List[Dict[str, Any]]] = {}
            rows: List[Dict[str, Any]] = []
            for item in overview:
                latest = self.market_by_ticker[item["ticker"]][-1]
                merged = {**item, "eps": latest["eps"], "debt_to_equity": latest["debt_to_equity"], "beta": latest["beta"], "dividend_yield_pct": latest["dividend_yield_pct"], "high_52w": latest["high_52w"], "low_52w": latest["low_52w"]}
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

    def health(self) -> Dict[str, Any]:
        with self._lock:
            total_market_rows = sum(len(v) for v in self.market_by_ticker.values())
            return {
                "status": "ok",
                "tickers": len(self.market_by_ticker),
                "market_rows": total_market_rows,
                "sentiment_rows": len(self.sentiment_rows),
                "last_loaded": self.last_loaded,
            }


DATA_STORE = DataStore()


class MobilePWAHandler(BaseHTTPRequestHandler):
    server_version = "StockAIMobilePWA/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Concise request log
        print(f"[mobile_app] {self.address_string()} - {format % args}")

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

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
        if target.name in ("sw.js", "index.html"):
            self.send_header("Cache-Control", "no-cache")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json(DATA_STORE.health())
            return

        if path == "/api/overview":
            sector = qs.get("sector", ["All"])[0]
            self._send_json(DATA_STORE.get_overview(sector=sector))
            return

        if path.startswith("/api/stocks/"):
            ticker = path.split("/api/stocks/", 1)[1].strip("/")
            try:
                days = int(qs.get("days", ["90"])[0])
            except ValueError:
                days = 90
            detail = DATA_STORE.get_stock_detail(ticker=ticker, days=days)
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
            self._send_json(DATA_STORE.get_financials(sector=sector))
            return

        if path == "/" or path == "":
            self._send_file("index.html")
            return

        self._send_file(path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/refresh":
            run_pipeline(mode="auto")
            DATA_STORE.reload()
            self._send_json({"refreshed": True, **DATA_STORE.health()})
            return

        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        return "127.0.0.1"


def main() -> None:
    parser = argparse.ArgumentParser(description="Mobile-First PWA Server for StockAI Intelligence")
    parser.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"), help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")), help="Port (default: 8000)")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), MobilePWAHandler)
    lan_ip = get_lan_ip()
    print("=" * 64)
    print("  StockAI Intelligence - Mobile PWA App Server Running")
    print(f"  Local URL : http://127.0.0.1:{args.port}")
    print(f"  Phone URL : http://{lan_ip}:{args.port}  (same Wi-Fi)")
    print("=" * 64)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[mobile_app] Shutting down server...")
        server.server_close()


if __name__ == "__main__":
    main()
