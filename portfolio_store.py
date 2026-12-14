"""
Portfolio Tracker, Watchlist, Smart Alerts & Strategy Backtester
================================================================
SQLite-backed persistence (stockai_user_data.db) plus quantitative
technical alert scanner and historical strategy backtest engine.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).resolve().parent / "stockai_user_data.db"


class UserPortfolioStore:
    """Thread-safe SQLite store for user Watchlist and Portfolio holdings."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watchlist (
                    ticker TEXT PRIMARY KEY,
                    target_price REAL,
                    condition TEXT DEFAULT 'above',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS portfolio (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticker TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    buy_price REAL NOT NULL,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    login_id TEXT UNIQUE NOT NULL,
                    email TEXT NOT NULL,
                    full_name TEXT NOT NULL,
                    provider TEXT DEFAULT 'local',
                    password_hash TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
                """
            )
            count_u = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count_u == 0:
                now = dt.datetime.now().isoformat(timespec="seconds")
                demo_hash = self._hash_password("stock123")
                conn.execute(
                    "INSERT INTO users (login_id, email, full_name, provider, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    ("demo@aistock.in", "demo@aistock.in", "Trader Demo", "local", demo_hash, now),
                )
            count_w = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            if count_w == 0:
                now = dt.datetime.now().isoformat(timespec="seconds")
                conn.executemany(
                    "INSERT OR IGNORE INTO watchlist (ticker, target_price, condition, created_at) VALUES (?, ?, ?, ?)",
                    [
                        ("RELIANCE.NS", 1400.0, "above", now),
                        ("TCS.NS", 4200.0, "above", now),
                        ("HDFCBANK.NS", 1800.0, "above", now),
                    ],
                )
            conn.commit()

    @staticmethod
    def _hash_password(password: str, salt: Optional[str] = None) -> str:
        salt_hex = salt or secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000).hex()
        return f"{salt_hex}${dk}"

    @classmethod
    def _verify_password(cls, password: str, stored_hash: str) -> bool:
        if "$" not in stored_hash:
            return False
        salt_hex, expected_dk = stored_hash.split("$", 1)
        candidate = cls._hash_password(password, salt_hex).split("$", 1)[1]
        return hmac.compare_digest(candidate, expected_dk)

    def _create_session(self, conn: sqlite3.Connection, user_row: sqlite3.Row) -> Dict[str, Any]:
        token = secrets.token_urlsafe(32)
        now = dt.datetime.now()
        expires = (now + dt.timedelta(days=14)).isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_row["id"], now.isoformat(timespec="seconds"), expires),
        )
        conn.commit()
        return {
            "token": token,
            "user": {
                "id": user_row["id"],
                "login_id": user_row["login_id"],
                "email": user_row["email"],
                "full_name": user_row["full_name"],
                "provider": user_row["provider"],
            },
        }

    def register_user(self, login_id: str, password: str, full_name: str = "") -> Dict[str, Any]:
        clean_id = login_id.strip().lower()
        if not clean_id or len(password) < 4:
            return {"error": "Enter a valid Login ID / Email and password (min 4 chars)."}
        display_name = full_name.strip() or clean_id.split("@")[0].title()
        now = dt.datetime.now().isoformat(timespec="seconds")
        pw_hash = self._hash_password(password)
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT id FROM users WHERE login_id = ?", (clean_id,)).fetchone()
            if existing is not None:
                return {"error": "Account already exists. Please Sign In."}
            cur = conn.execute(
                "INSERT INTO users (login_id, email, full_name, provider, password_hash, created_at) VALUES (?, ?, ?, 'local', ?, ?)",
                (clean_id, clean_id, display_name, pw_hash, now),
            )
            user_row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._create_session(conn, user_row)

    def authenticate_user(self, login_id: str, password: str) -> Dict[str, Any]:
        clean_id = login_id.strip().lower()
        with self._lock, self._connect() as conn:
            user_row = conn.execute("SELECT * FROM users WHERE login_id = ?", (clean_id,)).fetchone()
            if user_row is None or not user_row["password_hash"]:
                return {"error": "Invalid Login ID or Password."}
            if not self._verify_password(password, user_row["password_hash"]):
                return {"error": "Invalid Login ID or Password."}
            return self._create_session(conn, user_row)

    def social_login(self, provider: str, email: str, full_name: str = "") -> Dict[str, Any]:
        clean_provider = provider.strip().lower()
        clean_email = email.strip().lower()
        if clean_provider not in ("google", "facebook") or "@" not in clean_email:
            return {"error": "Please enter a valid email for social sign-in."}
        display_name = full_name.strip() or clean_email.split("@")[0].replace(".", " ").title()
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            user_row = conn.execute("SELECT * FROM users WHERE login_id = ?", (clean_email,)).fetchone()
            if user_row is None:
                cur = conn.execute(
                    "INSERT INTO users (login_id, email, full_name, provider, password_hash, created_at) VALUES (?, ?, ?, ?, '', ?)",
                    (clean_email, clean_email, display_name, clean_provider, now),
                )
                user_row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            return self._create_session(conn, user_row)

    def get_session_user(self, token: str) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.login_id, u.email, u.full_name, u.provider, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] < dt.datetime.now().isoformat(timespec="seconds"):
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
            return {
                "id": row["id"],
                "login_id": row["login_id"],
                "email": row["email"],
                "full_name": row["full_name"],
                "provider": row["provider"],
            }

    def logout_session(self, token: str) -> None:
        if not token:
            return
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()

    def list_watchlist(self, latest_by_ticker: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT ticker, target_price, condition, created_at FROM watchlist ORDER BY created_at DESC").fetchall()
        items: List[Dict[str, Any]] = []
        for r in rows:
            t = r["ticker"]
            latest = latest_by_ticker.get(t)
            if not latest:
                continue
            target = r["target_price"]
            cond = r["condition"] or "above"
            close = latest["close"]
            triggered = False
            if target is not None:
                triggered = (close >= target) if cond == "above" else (close <= target)
            items.append(
                {
                    "ticker": t,
                    "company_name": latest["company_name"],
                    "sector": latest["sector"],
                    "currency": latest.get("currency", "INR"),
                    "close": close,
                    "daily_return_pct": latest["daily_return_pct"],
                    "rsi_14": latest["rsi_14"],
                    "trend_signal": latest["trend_signal"],
                    "target_price": target,
                    "condition": cond,
                    "target_triggered": triggered,
                    "created_at": r["created_at"],
                }
            )
        return items

    def upsert_watchlist(self, ticker: str, target_price: Optional[float] = None, condition: str = "above") -> Dict[str, Any]:
        clean_ticker = ticker.strip().upper()
        clean_cond = "below" if str(condition).lower() == "below" else "above"
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO watchlist (ticker, target_price, condition, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    target_price = excluded.target_price,
                    condition = excluded.condition
                """,
                (clean_ticker, target_price, clean_cond, now),
            )
            conn.commit()
        return {"ticker": clean_ticker, "target_price": target_price, "condition": clean_cond}

    def remove_watchlist(self, ticker: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker.strip().upper(),))
            conn.commit()
            return cur.rowcount > 0

    def list_portfolio(self, latest_by_ticker: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, ticker, quantity, buy_price, notes, created_at FROM portfolio ORDER BY id DESC"
            ).fetchall()

        holdings: List[Dict[str, Any]] = []
        total_invested = 0.0
        current_value = 0.0
        day_pnl = 0.0
        sector_alloc: Dict[str, float] = {}

        for r in rows:
            t = r["ticker"]
            latest = latest_by_ticker.get(t)
            if not latest:
                continue
            qty = float(r["quantity"])
            buy = float(r["buy_price"])
            close = float(latest["close"])
            invested = qty * buy
            curr_val = qty * close
            pnl = curr_val - invested
            pnl_pct = (pnl / invested) * 100.0 if invested > 0 else 0.0
            daily_ret = float(latest["daily_return_pct"]) / 100.0
            prev_val = curr_val / (1.0 + daily_ret) if (1.0 + daily_ret) != 0 else curr_val
            d_pnl = curr_val - prev_val

            total_invested += invested
            current_value += curr_val
            day_pnl += d_pnl
            sector_alloc[latest["sector"]] = sector_alloc.get(latest["sector"], 0.0) + curr_val

            holdings.append(
                {
                    "id": r["id"],
                    "ticker": t,
                    "company_name": latest["company_name"],
                    "sector": latest["sector"],
                    "currency": latest.get("currency", "INR"),
                    "quantity": round(qty, 4),
                    "buy_price": round(buy, 2),
                    "current_price": round(close, 2),
                    "invested_value": round(invested, 2),
                    "current_value": round(curr_val, 2),
                    "pnl": round(pnl, 2),
                    "pnl_pct": round(pnl_pct, 2),
                    "day_pnl": round(d_pnl, 2),
                    "daily_return_pct": latest["daily_return_pct"],
                    "trend_signal": latest["trend_signal"],
                    "notes": r["notes"] or "",
                    "created_at": r["created_at"],
                }
            )

        total_pnl = current_value - total_invested
        total_pnl_pct = (total_pnl / total_invested) * 100.0 if total_invested > 0 else 0.0
        alloc_list = [
            {
                "sector": sec,
                "value": round(val, 2),
                "pct": round((val / current_value) * 100.0, 1) if current_value > 0 else 0.0,
            }
            for sec, val in sorted(sector_alloc.items(), key=lambda kv: kv[1], reverse=True)
        ]

        return {
            "summary": {
                "holdings_count": len(holdings),
                "total_invested": round(total_invested, 2),
                "current_value": round(current_value, 2),
                "total_pnl": round(total_pnl, 2),
                "total_pnl_pct": round(total_pnl_pct, 2),
                "day_pnl": round(day_pnl, 2),
            },
            "sector_allocation": alloc_list,
            "holdings": holdings,
        }

    def add_holding(self, ticker: str, quantity: float, buy_price: float, notes: str = "") -> Dict[str, Any]:
        now = dt.datetime.now().isoformat(timespec="seconds")
        clean_ticker = ticker.strip().upper()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO portfolio (ticker, quantity, buy_price, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (clean_ticker, float(quantity), float(buy_price), notes.strip(), now),
            )
            conn.commit()
            return {"id": cur.lastrowid, "ticker": clean_ticker, "quantity": quantity, "buy_price": buy_price}

    def remove_holding(self, holding_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM portfolio WHERE id = ?", (int(holding_id),))
            conn.commit()
            return cur.rowcount > 0


def scan_smart_alerts(
    market_by_ticker: Dict[str, List[Dict[str, Any]]],
    watchlist_items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Detects watchlist target hits + technical/volume anomalies across India Top 50."""
    alerts: List[Dict[str, Any]] = []

    for w in watchlist_items:
        if w["target_triggered"] and w["target_price"] is not None:
            cur = "₹" if w["currency"] == "INR" else "$"
            alerts.append(
                {
                    "severity": "high",
                    "type": "Watchlist Target",
                    "ticker": w["ticker"],
                    "title": f"{w['ticker']} hit {w['condition']} {cur}{w['target_price']:,.2f}",
                    "detail": f"Current close {cur}{w['close']:,.2f} ({w['daily_return_pct']:+.2f}% today)",
                    "date": "",
                }
            )

    for ticker, bars in market_by_ticker.items():
        if len(bars) < 2:
            continue
        latest = bars[-1]
        prev = bars[-2]
        cur = "₹" if latest.get("currency", "INR") == "INR" else "$"

        if latest.get("crossover_signal") in ("Golden Cross", "Death Cross"):
            alerts.append(
                {
                    "severity": "high" if latest["crossover_signal"] == "Golden Cross" else "warn",
                    "type": latest["crossover_signal"],
                    "ticker": ticker,
                    "title": f"{ticker} triggered {latest['crossover_signal']}",
                    "detail": f"SMA20 ({cur}{latest['sma_20']:.1f}) crossed SMA50 ({cur}{latest['sma_50']:.1f})",
                    "date": latest["date"],
                }
            )

        if latest["volume_spike_ratio"] >= 1.50:
            alerts.append(
                {
                    "severity": "medium",
                    "type": "Volume Spike",
                    "ticker": ticker,
                    "title": f"{ticker} unusual volume ({latest['volume_spike_ratio']:.2f}x)",
                    "detail": f"Price {cur}{latest['close']:,.2f} ({latest['daily_return_pct']:+.2f}%)",
                    "date": latest["date"],
                }
            )

        if latest["rsi_14"] <= 35.0:
            alerts.append(
                {
                    "severity": "high",
                    "type": "RSI Oversold",
                    "ticker": ticker,
                    "title": f"{ticker} RSI oversold at {latest['rsi_14']:.1f}",
                    "detail": f"Near 20D support {cur}{latest.get('support_20d', latest['low']):,.2f}",
                    "date": latest["date"],
                }
            )
        elif latest["rsi_14"] >= 72.0:
            alerts.append(
                {
                    "severity": "warn",
                    "type": "RSI Overbought",
                    "ticker": ticker,
                    "title": f"{ticker} RSI overbought at {latest['rsi_14']:.1f}",
                    "detail": f"Near 20D resistance {cur}{latest.get('resistance_20d', latest['high']):,.2f}",
                    "date": latest["date"],
                }
            )

        if prev.get("macd", 0.0) <= prev.get("macd_signal", 0.0) and latest.get("macd", 0.0) > latest.get("macd_signal", 0.0):
            alerts.append(
                {
                    "severity": "high",
                    "type": "MACD Bullish",
                    "ticker": ticker,
                    "title": f"{ticker} MACD bullish crossover",
                    "detail": f"MACD {latest['macd']:+.2f} > Signal {latest['macd_signal']:+.2f}",
                    "date": latest["date"],
                }
            )

    severity_rank = {"high": 0, "medium": 1, "warn": 2}
    alerts.sort(key=lambda a: (severity_rank.get(a["severity"], 3), a["ticker"]))
    return alerts[:35]


def run_strategy_backtest(
    bars: List[Dict[str, Any]],
    strategy: str = "sma_crossover",
    initial_capital: float = 100_000.0,
) -> Dict[str, Any]:
    """Runs a clean long-only rule-based backtest over historical OHLCV bars."""
    if len(bars) < 10:
        return {"error": "Insufficient bars for backtest"}

    cash = float(initial_capital)
    shares = 0.0
    entry_price = 0.0
    peak_equity = float(initial_capital)
    max_drawdown = 0.0
    trades: List[Dict[str, Any]] = []
    wins = 0
    closed_trades = 0

    for i, bar in enumerate(bars):
        price = float(bar["close"])
        sma20 = float(bar.get("sma_20", price))
        sma50 = float(bar.get("sma_50", price))
        rsi14 = float(bar.get("rsi_14", 50.0))
        macd = float(bar.get("macd", 0.0))
        macd_sig = float(bar.get("macd_signal", 0.0))
        bb_low = float(bar.get("bb_lower", price * 0.96))
        bb_up = float(bar.get("bb_upper", price * 1.04))

        buy_sig = False
        sell_sig = False

        if strategy == "rsi_reversion":
            buy_sig = rsi14 <= 38.0
            sell_sig = rsi14 >= 68.0
        elif strategy == "macd_momentum":
            buy_sig = macd > macd_sig
            sell_sig = macd < macd_sig
        elif strategy == "bollinger_bounce":
            buy_sig = price <= bb_low * 1.01
            sell_sig = price >= bb_up * 0.99
        else:  # sma_crossover
            buy_sig = sma20 > sma50 and i >= 20
            sell_sig = sma20 < sma50

        if shares == 0.0 and buy_sig and i < len(bars) - 1:
            shares = cash / price
            entry_price = price
            cash = 0.0
            trades.append({"date": bar["date"], "action": "BUY", "price": round(price, 2)})
        elif shares > 0.0 and sell_sig:
            cash = shares * price
            ret = ((price - entry_price) / entry_price) * 100.0 if entry_price else 0.0
            closed_trades += 1
            if ret > 0:
                wins += 1
            trades.append({"date": bar["date"], "action": "SELL", "price": round(price, 2), "return_pct": round(ret, 2)})
            shares = 0.0
            entry_price = 0.0

        equity = cash + shares * price
        peak_equity = max(peak_equity, equity)
        dd = ((peak_equity - equity) / peak_equity) * 100.0 if peak_equity > 0 else 0.0
        max_drawdown = max(max_drawdown, dd)

    final_price = float(bars[-1]["close"])
    final_value = cash + shares * final_price
    if shares > 0.0 and entry_price > 0:
        closed_trades += 1
        if final_price > entry_price:
            wins += 1

    total_return_pct = ((final_value - initial_capital) / initial_capital) * 100.0
    start_price = float(bars[0]["close"])
    buy_hold_pct = ((final_price - start_price) / start_price) * 100.0 if start_price > 0 else 0.0
    win_rate_pct = (wins / closed_trades) * 100.0 if closed_trades > 0 else 0.0

    return {
        "ticker": bars[-1]["ticker"],
        "currency": bars[-1].get("currency", "INR"),
        "strategy": strategy,
        "initial_capital": round(initial_capital, 2),
        "final_value": round(final_value, 2),
        "total_return_pct": round(total_return_pct, 2),
        "buy_hold_return_pct": round(buy_hold_pct, 2),
        "alpha_vs_hold_pct": round(total_return_pct - buy_hold_pct, 2),
        "trades_count": len(trades),
        "win_rate_pct": round(win_rate_pct, 1),
        "max_drawdown_pct": round(max_drawdown, 2),
        "recent_trades": trades[-8:],
    }
