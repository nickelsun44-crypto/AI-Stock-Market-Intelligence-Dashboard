"""
Portfolio Tracker, Watchlist, Smart Alerts & Strategy Backtester
================================================================
SQLite-backed persistence (stockai_user_data.db) plus quantitative
technical alert scanner and historical strategy backtest engine.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from werkzeug.security import check_password_hash, generate_password_hash

DB_PATH = Path(os.getenv("STOCKAI_DB_PATH", str(Path(__file__).resolve().parent / "stockai_user_data.db")))


class _PersistentCloudAdapter:
    """Persistent external database adapter (PostgreSQL via DATABASE_URL or Cloud Firestore)."""

    def __init__(self) -> None:
        self.mode = "ephemeral-sqlite"
        self._pg_params: Optional[Dict[str, Any]] = None
        self._fs_client: Any = None
        self._init_backend()

    def _init_backend(self) -> None:
        db_url = (os.getenv("DATABASE_URL") or os.getenv("SUPABASE_DB_URL") or "").strip()
        if db_url:
            try:
                from urllib.parse import urlparse, unquote
                import pg8000.dbapi  # type: ignore

                u = urlparse(db_url)
                host = u.hostname or "localhost"
                needs_ssl = (
                    "render.com" in host
                    or "supabase.co" in host
                    or "supabase.com" in host
                    or "sslmode=require" in db_url
                )
                self._pg_params = {
                    "host": host,
                    "port": u.port or 5432,
                    "database": (u.path or "/postgres").lstrip("/"),
                    "user": unquote(u.username or "postgres"),
                    "password": unquote(u.password or ""),
                    "ssl_context": True if needs_ssl else None,
                }
                conn = self._pg_connect()
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS stockai_users (
                        login_id TEXT PRIMARY KEY,
                        email TEXT NOT NULL,
                        full_name TEXT NOT NULL,
                        provider TEXT DEFAULT 'local',
                        password_hash TEXT DEFAULT '',
                        phone TEXT DEFAULT '',
                        username TEXT DEFAULT '',
                        avatar_style TEXT DEFAULT 'celestial-gold',
                        photo_url TEXT DEFAULT '',
                        settings_json TEXT DEFAULT '{}',
                        created_at TEXT NOT NULL
                    )
                    """
                )
                cur.execute("ALTER TABLE stockai_users ADD COLUMN IF NOT EXISTS photo_url TEXT DEFAULT ''")
                conn.commit()
                conn.close()
                self.mode = "postgres"
                print("[AUTH STORAGE] Persistent PostgreSQL DB connected (DATABASE_URL).", flush=True)
                return
            except Exception as exc:
                print(f"[AUTH STORAGE] WARNING: DATABASE_URL init failed ({exc}). Checking Firestore...", flush=True)

        sa_json = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
        sa_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        if sa_json or (sa_path and os.path.exists(sa_path)):
            try:
                import firebase_admin  # type: ignore
                from firebase_admin import credentials, firestore  # type: ignore

                if not firebase_admin._apps:
                    if sa_json:
                        cred = credentials.Certificate(json.loads(sa_json))
                    else:
                        cred = credentials.Certificate(sa_path)
                    firebase_admin.initialize_app(cred)
                self._fs_client = firestore.client()
                self.mode = "firestore"
                print("[AUTH STORAGE] Persistent Cloud Firestore DB connected.", flush=True)
                return
            except Exception as exc:
                print(f"[AUTH STORAGE] WARNING: Firestore init failed ({exc}).", flush=True)

        if os.getenv("FIREBASE_API_KEY", "").strip():
            self.mode = "firebase-auth-rest"
            print(
                "[AUTH STORAGE] Firebase Auth REST backup active (FIREBASE_API_KEY). "
                "Set DATABASE_URL or FIREBASE_SERVICE_ACCOUNT_JSON for full profile/password-hash persistence.",
                flush=True,
            )
            return

        print(
            "[AUTH STORAGE] WARNING: No persistent external DB configured "
            "(DATABASE_URL / FIREBASE_SERVICE_ACCOUNT_JSON / FIREBASE_API_KEY missing). "
            "Running on ephemeral local SQLite — Render restarts will wipe local accounts!",
            flush=True,
        )

    def _pg_connect(self):
        import pg8000.dbapi  # type: ignore

        params = dict(self._pg_params or {})
        if params.get("ssl_context"):
            import ssl
            params["ssl_context"] = ssl.create_default_context()
        else:
            params.pop("ssl_context", None)
        return pg8000.dbapi.connect(**params)

    def upsert_user(self, row: sqlite3.Row) -> None:
        if self.mode not in ("postgres", "firestore"):
            return
        keys = set(row.keys())
        rec = {
            "login_id": (row["login_id"] or "").strip().lower(),
            "email": (row["email"] or "").strip().lower(),
            "full_name": row["full_name"] or "",
            "provider": row["provider"] or "local",
            "password_hash": row["password_hash"] or "",
            "phone": (row["phone"] if "phone" in keys else "") or "",
            "username": (row["username"] if "username" in keys else "") or "",
            "avatar_style": (row["avatar_style"] if "avatar_style" in keys else "celestial-gold") or "celestial-gold",
            "photo_url": (row["photo_url"] if "photo_url" in keys else "") or "",
            "settings_json": (row["settings_json"] if "settings_json" in keys else "{}") or "{}",
            "created_at": row["created_at"] or dt.datetime.now().isoformat(timespec="seconds"),
        }
        if self.mode == "postgres":
            conn = self._pg_connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO stockai_users (login_id, email, full_name, provider, password_hash, phone, username, avatar_style, photo_url, settings_json, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (login_id) DO UPDATE SET
                        email = EXCLUDED.email,
                        full_name = EXCLUDED.full_name,
                        provider = EXCLUDED.provider,
                        password_hash = EXCLUDED.password_hash,
                        phone = EXCLUDED.phone,
                        username = EXCLUDED.username,
                        avatar_style = EXCLUDED.avatar_style,
                        photo_url = EXCLUDED.photo_url,
                        settings_json = EXCLUDED.settings_json
                    """,
                    (
                        rec["login_id"], rec["email"], rec["full_name"], rec["provider"],
                        rec["password_hash"], rec["phone"], rec["username"], rec["avatar_style"],
                        rec["photo_url"], rec["settings_json"], rec["created_at"],
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        elif self.mode == "firestore" and self._fs_client is not None:
            doc_id = hashlib.sha256(rec["login_id"].encode("utf-8")).hexdigest()[:32]
            self._fs_client.collection("stockai_users").document(doc_id).set(rec, merge=True)

    def fetch_user(self, identifier: str) -> Optional[Dict[str, Any]]:
        clean = str(identifier or "").strip().lower()
        if not clean or self.mode not in ("postgres", "firestore"):
            return None
        if self.mode == "postgres":
            conn = self._pg_connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT login_id, email, full_name, provider, password_hash, phone, username, avatar_style, photo_url, settings_json, created_at
                    FROM stockai_users
                    WHERE LOWER(login_id) = %s OR LOWER(email) = %s OR LOWER(username) = %s OR phone = %s
                    LIMIT 1
                    """,
                    (clean, clean, clean, identifier.strip()),
                )
                r = cur.fetchone()
                if not r:
                    return None
                return {
                    "login_id": r[0], "email": r[1], "full_name": r[2], "provider": r[3],
                    "password_hash": r[4], "phone": r[5], "username": r[6],
                    "avatar_style": r[7], "photo_url": r[8] or "", "settings_json": r[9], "created_at": r[10],
                }
            finally:
                conn.close()
        elif self.mode == "firestore" and self._fs_client is not None:
            doc_id = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:32]
            snap = self._fs_client.collection("stockai_users").document(doc_id).get()
            if snap.exists:
                return snap.to_dict()
            for field, val in (("email", clean), ("phone", identifier.strip())):
                if not val:
                    continue
                q_snaps = list(self._fs_client.collection("stockai_users").where(field, "==", val).limit(1).stream())
                if q_snaps:
                    return q_snaps[0].to_dict()
        return None


class UserPortfolioStore:
    """Thread-safe SQLite store for user Watchlist and Portfolio holdings."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._cloud = _PersistentCloudAdapter()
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
            existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            if "phone" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN phone TEXT DEFAULT ''")
            if "username" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN username TEXT DEFAULT ''")
            if "avatar_style" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN avatar_style TEXT DEFAULT 'celestial-gold'")
            if "photo_url" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN photo_url TEXT DEFAULT ''")
            if "settings_json" not in existing_cols:
                conn.execute("ALTER TABLE users ADD COLUMN settings_json TEXT DEFAULT '{}'")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS otp_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    verified INTEGER DEFAULT 0,
                    attempts INTEGER DEFAULT 0,
                    max_attempts INTEGER DEFAULT 5,
                    reset_token TEXT DEFAULT '',
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            otp_cols = {r[1] for r in conn.execute("PRAGMA table_info(otp_codes)").fetchall()}
            if "attempts" not in otp_cols:
                conn.execute("ALTER TABLE otp_codes ADD COLUMN attempts INTEGER DEFAULT 0")
            if "max_attempts" not in otp_cols:
                conn.execute("ALTER TABLE otp_codes ADD COLUMN max_attempts INTEGER DEFAULT 5")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bug_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id TEXT NOT NULL DEFAULT '',
                    user_id INTEGER,
                    username TEXT DEFAULT '',
                    category TEXT NOT NULL,
                    description TEXT NOT NULL,
                    attachment_name TEXT DEFAULT '',
                    diagnostics_json TEXT DEFAULT '{}',
                    status TEXT DEFAULT 'Open',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS price_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    ticker TEXT NOT NULL,
                    condition TEXT NOT NULL DEFAULT 'above',
                    target_price REAL NOT NULL,
                    active INTEGER DEFAULT 1,
                    triggered INTEGER DEFAULT 0,
                    triggered_price REAL,
                    triggered_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    endpoint TEXT UNIQUE NOT NULL,
                    subscription_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

            # Backfill usernames only for any legacy accounts missing a handle
            missing_u = conn.execute("SELECT id, login_id, full_name FROM users WHERE username IS NULL OR username = ''").fetchall()
            for row in missing_u:
                seed = row["login_id"].split("@")[0] if "@" in (row["login_id"] or "") else (row["full_name"] or f"user_{row['id']}")
                uname = self._make_unique_username(conn, seed, exclude_user_id=row["id"])
                conn.execute("UPDATE users SET username = ? WHERE id = ?", (uname, row["id"]))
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
        if salt is not None:
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
            return f"{salt}${dk}"
        return generate_password_hash(password, method="pbkdf2:sha256:260000")

    @classmethod
    def _verify_password(cls, password: str, stored_hash: str) -> bool:
        if not stored_hash:
            return False
        if stored_hash.startswith(("pbkdf2:", "scrypt:")):
            return check_password_hash(stored_hash, password)
        if "$" not in stored_hash:
            return False
        salt_hex, expected_dk = stored_hash.split("$", 1)
        candidate = cls._hash_password(password, salt_hex).split("$", 1)[1]
        return hmac.compare_digest(candidate, expected_dk)

    @staticmethod
    def _session_secret() -> bytes:
        sec = (
            os.getenv("SESSION_SECRET", "").strip()
            or os.getenv("FIREBASE_API_KEY", "").strip()
            or os.getenv("GEMINI_API_KEY", "").strip()
        )
        if not sec:
            sec = "stockai-local-dev-session-secret"
        return hashlib.sha256(sec.encode("utf-8")).digest()

    @classmethod
    def _sign_session_token(cls, user_row: sqlite3.Row, expires_iso: str) -> str:
        payload = {
            "email": (user_row["email"] or user_row["login_id"] or "").strip().lower(),
            "name": user_row["full_name"] or "",
            "provider": user_row["provider"] or "local",
            "exp": expires_iso,
            "jti": secrets.token_hex(8),
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(cls._session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"v1.{b64}.{sig}"

    @classmethod
    def _verify_signed_token(cls, token: str) -> Optional[Dict[str, Any]]:
        if not token or not token.startswith("v1."):
            return None
        parts = token.split(".", 2)
        if len(parts) != 3:
            return None
        _, b64, sig = parts
        expected = hmac.new(cls._session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            pad = "=" * (-len(b64) % 4)
            data = json.loads(base64.urlsafe_b64decode((b64 + pad).encode("ascii")).decode("utf-8"))
            if data.get("exp", "") < dt.datetime.now().isoformat(timespec="seconds"):
                return None
            return data
        except Exception:
            return None

    @staticmethod
    def _default_settings() -> Dict[str, Any]:
        return {
            "realtime_alerts": True,
            "notifications": True,
            "default_currency": "INR",
            "chart_animations": True,
        }

    @classmethod
    def _parse_settings(cls, raw: Optional[str]) -> Dict[str, Any]:
        base = cls._default_settings()
        if not raw:
            return base
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                base.update(parsed)
        except Exception:
            pass
        return base

    @staticmethod
    def normalize_identifier(identifier: str) -> str:
        """Single consistent normalization helper for email / login_id across signup, login, and recovery."""
        return str(identifier or "").strip().lower()

    @staticmethod
    def normalize_phone(phone_raw: str, country_code: str = "+91") -> str:
        raw = str(phone_raw or "").strip()
        if not raw or "@" in raw:
            return ""
        digits_only = re.sub(r"\D", "", raw)
        if raw.startswith("+"):
            if 10 <= len(digits_only) <= 15:
                return f"+{digits_only}"
            return ""
        cc_digits = re.sub(r"\D", "", str(country_code or "+91")) or "91"
        if len(digits_only) == 10:
            return f"+{cc_digits}{digits_only}"
        if 11 <= len(digits_only) <= 15 and digits_only.startswith(cc_digits):
            return f"+{digits_only}"
        return ""

    @staticmethod
    def _make_unique_username(conn: sqlite3.Connection, seed: str, exclude_user_id: Optional[int] = None) -> str:
        slug = re.sub(r"[^a-z0-9_]", "_", str(seed or "").strip().lower())
        slug = re.sub(r"_+", "_", slug).strip("_")[:20] or "trader"
        if len(slug) < 3:
            slug = f"{slug}_ai"
        candidate = slug
        idx = 1
        while True:
            if exclude_user_id is not None:
                hit = conn.execute("SELECT id FROM users WHERE LOWER(username) = ? AND id != ?", (candidate, exclude_user_id)).fetchone()
            else:
                hit = conn.execute("SELECT id FROM users WHERE LOWER(username) = ?", (candidate,)).fetchone()
            if hit is None:
                return candidate
            idx += 1
            candidate = f"{slug[:18]}_{idx}"

    def _serialize_user(self, row: sqlite3.Row) -> Dict[str, Any]:
        keys = set(row.keys())
        photo_url = (row["photo_url"] if "photo_url" in keys else "") or ""
        return {
            "id": row["id"],
            "login_id": row["login_id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "provider": row["provider"],
            "phone": (row["phone"] if "phone" in keys else "") or "",
            "username": (row["username"] if "username" in keys else "") or "",
            "avatar_style": (row["avatar_style"] if "avatar_style" in keys else "celestial-gold") or "celestial-gold",
            "photo_url": photo_url,
            "photoURL": photo_url,
            "has_password": bool(row["password_hash"]) if "password_hash" in keys else False,
            "settings": self._parse_settings(row["settings_json"] if "settings_json" in keys else "{}"),
        }

    def _create_session(self, conn: sqlite3.Connection, user_row: sqlite3.Row) -> Dict[str, Any]:
        now = dt.datetime.now()
        expires = (now + dt.timedelta(days=14)).isoformat(timespec="seconds")
        token = self._sign_session_token(user_row, expires)
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, user_row["id"], now.isoformat(timespec="seconds"), expires),
        )
        conn.commit()
        return {
            "token": token,
            "user": self._serialize_user(user_row),
        }

    def register_user(
        self,
        login_id: str,
        password: str,
        full_name: str = "",
        phone: str = "",
        country_code: str = "+91",
    ) -> Dict[str, Any]:
        norm_phone = self.normalize_phone(phone or login_id, country_code)
        clean_id = self.normalize_identifier(login_id) or norm_phone
        if not clean_id or len(password) < 6:
            return {"error": "Enter a valid Email / Login ID and password (min 6 chars)."}
        display_name = full_name.strip() or (clean_id.split("@")[0].title() if "@" in clean_id else "")
        if len(display_name) < 2:
            return {"error": "Please enter your Full Name (min 2 characters)."}
        now = dt.datetime.now().isoformat(timespec="seconds")
        pw_hash = self._hash_password(password)
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT id, provider, password_hash FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ?",
                (clean_id, clean_id),
            ).fetchone()
            if existing is None:
                existing = self._restore_from_cloud(conn, clean_id)
            if existing is not None:
                if (existing["provider"] or "") == "google" and not (existing["password_hash"] or ""):
                    return {
                        "error": "This email is linked to Google Sign-In. Please continue with Google or set a password in Settings.",
                        "code": "GOOGLE_ACCOUNT_NO_PASSWORD",
                    }
                return {"error": "Account already exists. Please Sign In.", "code": "USER_EXISTS"}
            if norm_phone:
                phone_hit = conn.execute("SELECT id FROM users WHERE phone = ?", (norm_phone,)).fetchone()
                if phone_hit is not None:
                    return {"error": "Phone number already registered. Please Sign In."}
            uname = self._make_unique_username(conn, display_name or clean_id)
            cur = conn.execute(
                """
                INSERT INTO users (login_id, email, full_name, provider, password_hash, phone, username, avatar_style, settings_json, created_at)
                VALUES (?, ?, ?, 'local', ?, ?, ?, 'celestial-gold', '{}', ?)
                """,
                (clean_id, clean_id, display_name, pw_hash, norm_phone, uname, now),
            )
            user_row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            conn.commit()
            if user_row is None:
                return {"error": "Account creation could not be verified."}
            self._cloud.upsert_user(user_row)
            return self._create_session(conn, user_row)

    def _restore_from_cloud(self, conn: sqlite3.Connection, identifier: str) -> Optional[sqlite3.Row]:
        rec = self._cloud.fetch_user(identifier)
        if not rec:
            return None
        clean_id = self.normalize_identifier(rec.get("login_id") or rec.get("email") or "")
        if not clean_id:
            return None
        existing = conn.execute(
            "SELECT * FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ?",
            (clean_id, clean_id),
        ).fetchone()
        if existing is not None:
            return existing
        uname = rec.get("username") or self._make_unique_username(conn, clean_id.split("@")[0])
        cur = conn.execute(
            """
            INSERT INTO users (login_id, email, full_name, provider, password_hash, phone, username, avatar_style, photo_url, settings_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_id,
                self.normalize_identifier(rec.get("email") or clean_id),
                rec.get("full_name") or clean_id.split("@")[0].title(),
                rec.get("provider") or "local",
                rec.get("password_hash") or "",
                rec.get("phone") or "",
                uname,
                rec.get("avatar_style") or "celestial-gold",
                rec.get("photo_url") or "",
                rec.get("settings_json") or "{}",
                rec.get("created_at") or dt.datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
        return conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()

    def authenticate_user(self, login_id: str, password: str, country_code: str = "+91") -> Dict[str, Any]:
        clean_id = self.normalize_identifier(login_id)
        norm_phone = self.normalize_phone(login_id, country_code)
        if not clean_id:
            return {"error": "Please enter your Email / Login ID."}
        with self._lock, self._connect() as conn:
            if norm_phone:
                user_row = conn.execute(
                    "SELECT * FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ? OR LOWER(username) = ? OR phone = ?",
                    (clean_id, clean_id, clean_id, norm_phone),
                ).fetchone()
            else:
                user_row = conn.execute(
                    "SELECT * FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ? OR LOWER(username) = ?",
                    (clean_id, clean_id, clean_id),
                ).fetchone()
            if user_row is None:
                user_row = self._restore_from_cloud(conn, norm_phone or clean_id)
            if user_row is None:
                return {"error": "Email not found. Please check your email or Create Account.", "code": "EMAIL_NOT_FOUND"}
            if not (user_row["password_hash"] or ""):
                if (user_row["provider"] or "") == "google":
                    return {
                        "error": "This account was created with Google Sign-In and has no password yet. Please use 'Continue with Google' or reset/set a password.",
                        "code": "GOOGLE_ACCOUNT_NO_PASSWORD",
                    }
                return {"error": "No password set for this account. Please use Forgot Password.", "code": "NO_PASSWORD_SET"}
            if not self._verify_password(password, user_row["password_hash"]):
                return {"error": "Incorrect password. Please try again or use Forgot Password.", "code": "INCORRECT_PASSWORD"}
            return self._create_session(conn, user_row)

    def social_login(self, provider: str, email: str, full_name: str = "", photo_url: str = "") -> Dict[str, Any]:
        clean_provider = provider.strip().lower()
        clean_email = email.strip().lower()
        clean_photo = str(photo_url or "").strip()
        if clean_photo and not (clean_photo.startswith("https://") or clean_photo.startswith("http://")):
            clean_photo = ""
        if clean_provider not in ("google", "facebook") or "@" not in clean_email:
            return {"error": "Please enter a valid email for social sign-in."}
        display_name = full_name.strip() or clean_email.split("@")[0].replace(".", " ").title()
        now = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            user_row = conn.execute(
                "SELECT * FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ?",
                (clean_email, clean_email),
            ).fetchone()
            if user_row is None:
                user_row = self._restore_from_cloud(conn, clean_email)
            if user_row is None:
                uname = self._make_unique_username(conn, clean_email.split("@")[0])
                cur = conn.execute(
                    """
                    INSERT INTO users (login_id, email, full_name, provider, password_hash, phone, username, avatar_style, photo_url, settings_json, created_at)
                    VALUES (?, ?, ?, ?, '', '', ?, 'celestial-nebula', ?, '{}', ?)
                    """,
                    (clean_email, clean_email, display_name, clean_provider, uname, clean_photo, now),
                )
                user_row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
                conn.commit()
            elif clean_photo and not (user_row["photo_url"] if "photo_url" in user_row.keys() else ""):
                conn.execute("UPDATE users SET photo_url = ? WHERE id = ?", (clean_photo, user_row["id"]))
                conn.commit()
                user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_row["id"],)).fetchone()
            if user_row is not None:
                self._cloud.upsert_user(user_row)
            return self._create_session(conn, user_row)

    def get_session_user(self, token: str) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.*, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ?
                """,
                (token,),
            ).fetchone()
            if row is not None:
                if row["expires_at"] < now_iso:
                    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                    conn.commit()
                    return None
                return self._serialize_user(row)

            # Stateless HMAC fallback if Render restarted and wiped local SQLite sessions
            claims = self._verify_signed_token(token)
            if not claims or not claims.get("email"):
                return None
            clean_email = self.normalize_identifier(claims["email"])
            user_row = conn.execute(
                "SELECT * FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ?",
                (clean_email, clean_email),
            ).fetchone()
            if user_row is None:
                user_row = self._restore_from_cloud(conn, clean_email)
            if user_row is None:
                uname = self._make_unique_username(conn, clean_email.split("@")[0])
                cur = conn.execute(
                    """
                    INSERT INTO users (login_id, email, full_name, provider, password_hash, phone, username, avatar_style, settings_json, created_at)
                    VALUES (?, ?, ?, ?, '', '', ?, 'celestial-gold', '{}', ?)
                    """,
                    (clean_email, clean_email, claims.get("name") or clean_email.split("@")[0].title(), claims.get("provider") or "local", uname, now_iso),
                )
                user_row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, user_row["id"], now_iso, claims.get("exp") or now_iso),
            )
            conn.commit()
            return self._serialize_user(user_row)

    def get_user_by_phone(self, phone_raw: str, country_code: str = "+91") -> Optional[Dict[str, Any]]:
        phone = self.normalize_phone(phone_raw, country_code)
        if not phone:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE phone = ? OR login_id = ? LIMIT 1",
                (phone, phone),
            ).fetchone()
            if row is None:
                row = self._restore_from_cloud(conn, phone)
            return self._serialize_user(row) if row is not None else None

    def restore_user_phone(self, user_id: int, phone_raw: str, country_code: str = "+91") -> Dict[str, Any]:
        phone = self.normalize_phone(phone_raw, country_code)
        if not phone:
            return {"error": "Invalid phone number."}
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                return {"error": "User not found.", "code": "USER_NOT_FOUND"}
            conflict = conn.execute(
                "SELECT id FROM users WHERE phone = ? AND id != ?",
                (phone, user_id),
            ).fetchone()
            if conflict is not None:
                return {"error": "Phone number is linked to another account."}
            if not (row["phone"] or "").strip():
                conn.execute("UPDATE users SET phone = ? WHERE id = ?", (phone, user_id))
                conn.commit()
                row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
                if row is not None:
                    self._cloud.upsert_user(row)
            return {"user": self._serialize_user(row)}

    def invalidate_otp(self, otp_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM otp_codes WHERE id = ? AND verified = 0", (otp_id,))
            conn.commit()

    def precheck_phone_purpose(self, phone_raw: str, country_code: str = "+91", purpose: str = "login") -> Dict[str, Any]:
        phone = self.normalize_phone(phone_raw, country_code)
        if not phone:
            return {"error": "Enter a valid 10-digit mobile number."}
        clean_purpose = purpose if purpose in ("login", "register", "reset", "link_phone") else "login"
        with self._lock, self._connect() as conn:
            hit = conn.execute("SELECT id FROM users WHERE phone = ? OR login_id = ?", (phone, phone)).fetchone()
            if clean_purpose in ("login", "reset") and hit is None:
                return {
                    "error": f"User not found for {phone}. Redirecting to profile setup.",
                    "code": "USER_NOT_FOUND",
                    "phone": phone,
                }
            if clean_purpose == "register" and hit is not None:
                return {
                    "error": f"An account already exists for {phone}. Please Sign In instead.",
                    "code": "USER_EXISTS",
                    "phone": phone,
                }
        return {"ok": True, "phone": phone, "purpose": clean_purpose}

    def create_otp(self, phone_raw: str, country_code: str = "+91", purpose: str = "login") -> Dict[str, Any]:
        check = self.precheck_phone_purpose(phone_raw, country_code=country_code, purpose=purpose)
        if "error" in check:
            return check
        phone = check["phone"]
        clean_purpose = check["purpose"]
        now = dt.datetime.now()
        cutoff_15m = (now - dt.timedelta(minutes=15)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            latest = conn.execute(
                "SELECT created_at FROM otp_codes WHERE phone = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
                (phone, clean_purpose),
            ).fetchone()
            if latest is not None:
                try:
                    elapsed = (now - dt.datetime.fromisoformat(latest["created_at"])).total_seconds()
                    if 0 <= elapsed < 30:
                        wait_s = int(30 - elapsed) + 1
                        return {"error": f"Please wait {wait_s}s before requesting another SMS OTP.", "code": "RATE_LIMITED"}
                except Exception:
                    pass

            recent_count = conn.execute(
                "SELECT COUNT(*) FROM otp_codes WHERE phone = ? AND created_at >= ?",
                (phone, cutoff_15m),
            ).fetchone()[0]
            if recent_count >= 5:
                return {"error": "Too many OTP requests for this number. Please wait 15 minutes.", "code": "RATE_LIMITED"}

            # Invalidate any previously unverified OTPs for this phone & purpose
            conn.execute(
                "UPDATE otp_codes SET verified = -1 WHERE phone = ? AND purpose = ? AND verified = 0",
                (phone, clean_purpose),
            )
            code = f"{secrets.randbelow(900000) + 100000}"
            code_hash = self._hash_password(code)
            expires = (now + dt.timedelta(minutes=5)).isoformat(timespec="seconds")
            cur = conn.execute(
                "INSERT INTO otp_codes (phone, code_hash, purpose, verified, attempts, max_attempts, reset_token, expires_at, created_at) VALUES (?, ?, ?, 0, 0, 5, '', ?, ?)",
                (phone, code_hash, clean_purpose, expires, now.isoformat(timespec="seconds")),
            )
            conn.commit()
            otp_id = cur.lastrowid
        return {"ok": True, "otp_id": otp_id, "phone": phone, "purpose": clean_purpose, "code": code, "expires_in": 300}

    def _complete_verified_phone_action(
        self,
        conn: sqlite3.Connection,
        phone: str,
        clean_purpose: str,
        full_name: str = "",
        current_user_id: Optional[int] = None,
        reset_token: str = "",
    ) -> Dict[str, Any]:
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        if clean_purpose == "reset":
            conn.commit()
            return {"verified": True, "purpose": "reset", "phone": phone, "reset_token": reset_token}

        if clean_purpose == "link_phone":
            if not current_user_id:
                return {"error": "Sign in required to link a phone number."}
            conflict = conn.execute("SELECT id FROM users WHERE phone = ? AND id != ?", (phone, current_user_id)).fetchone()
            if conflict is not None:
                return {"error": "This phone number is already linked to another account."}
            conn.execute("UPDATE users SET phone = ? WHERE id = ?", (phone, current_user_id))
            user_row = conn.execute("SELECT * FROM users WHERE id = ?", (current_user_id,)).fetchone()
            conn.commit()
            if user_row is not None:
                self._cloud.upsert_user(user_row)
            return {"verified": True, "purpose": "link_phone", "phone": phone, "user": self._serialize_user(user_row)}

        user_row = conn.execute("SELECT * FROM users WHERE phone = ? OR login_id = ?", (phone, phone)).fetchone()
        if clean_purpose == "login":
            if user_row is None:
                user_row = self._restore_from_cloud(conn, phone)
            if user_row is None:
                conn.commit()
                return {
                    "error": f"User not found for {phone}. Please complete registration.",
                    "code": "USER_NOT_FOUND",
                    "phone": phone,
                }
        else:  # clean_purpose == "register"
            if user_row is not None:
                conn.commit()
                return {
                    "error": f"Account already registered for {phone}. Please Sign In.",
                    "code": "USER_EXISTS",
                    "phone": phone,
                }
            clean_name = full_name.strip()
            if len(clean_name) < 2:
                conn.commit()
                return {"error": "Please enter your Full Name (min 2 characters) to create your profile."}
            uname = self._make_unique_username(conn, clean_name)
            cur = conn.execute(
                """
                INSERT INTO users (login_id, email, full_name, provider, password_hash, phone, username, avatar_style, settings_json, created_at)
                VALUES (?, '', ?, 'phone', '', ?, ?, 'celestial-gold', '{}', ?)
                """,
                (phone, clean_name, phone, uname, now_iso),
            )
            user_row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()

        sess = self._create_session(conn, user_row)
        return {"verified": True, "purpose": clean_purpose, **sess}

    def verify_otp(
        self,
        phone_raw: str,
        code: str,
        country_code: str = "+91",
        purpose: str = "login",
        full_name: str = "",
        current_user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        phone = self.normalize_phone(phone_raw, country_code)
        clean_code = re.sub(r"\D", "", str(code or ""))
        if not phone or len(clean_code) != 6:
            return {"error": "Please enter the complete 6-digit OTP."}
        clean_purpose = purpose if purpose in ("login", "register", "reset", "link_phone") else "login"
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM otp_codes
                WHERE phone = ? AND purpose = ? AND verified = 0
                ORDER BY id DESC LIMIT 1
                """,
                (phone, clean_purpose),
            ).fetchone()
            if row is None:
                return {"error": "No active OTP request found. Please request a fresh SMS OTP."}
            if row["expires_at"] < now_iso:
                conn.execute("UPDATE otp_codes SET verified = -1 WHERE id = ?", (row["id"],))
                conn.commit()
                return {"error": "OTP expired after 5 minutes. Please request a new SMS OTP."}

            attempts = int(row["attempts"] or 0)
            max_attempts = int(row["max_attempts"] or 5)
            if attempts >= max_attempts:
                conn.execute("UPDATE otp_codes SET verified = -1 WHERE id = ?", (row["id"],))
                conn.commit()
                return {"error": "Maximum OTP retry attempts reached. Please request a new SMS OTP.", "code": "OTP_LOCKED"}

            if not self._verify_password(clean_code, row["code_hash"]):
                new_attempts = attempts + 1
                if new_attempts >= max_attempts:
                    conn.execute("UPDATE otp_codes SET attempts = ?, verified = -1 WHERE id = ?", (new_attempts, row["id"]))
                    conn.commit()
                    return {"error": "Too many wrong attempts. This OTP is now invalidated — request a new SMS OTP.", "code": "OTP_LOCKED"}
                conn.execute("UPDATE otp_codes SET attempts = ? WHERE id = ?", (new_attempts, row["id"]))
                conn.commit()
                rem = max_attempts - new_attempts
                return {"error": f"Invalid 6-digit OTP ({rem} attempt{'s' if rem != 1 else ''} remaining)."}

            reset_token = secrets.token_urlsafe(24) if clean_purpose == "reset" else ""
            conn.execute(
                "UPDATE otp_codes SET verified = 1, reset_token = ? WHERE id = ?",
                (reset_token, row["id"]),
            )
            return self._complete_verified_phone_action(
                conn,
                phone=phone,
                clean_purpose=clean_purpose,
                full_name=full_name,
                current_user_id=current_user_id,
                reset_token=reset_token,
            )

    def complete_firebase_phone_auth(
        self,
        verified_phone: str,
        purpose: str = "login",
        full_name: str = "",
        current_user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        phone = self.normalize_phone(verified_phone, "+91")
        if not phone:
            return {"error": "Firebase token did not contain a valid phone number."}
        clean_purpose = purpose if purpose in ("login", "register", "reset", "link_phone") else "login"
        now = dt.datetime.now()
        with self._lock, self._connect() as conn:
            reset_token = ""
            if clean_purpose == "reset":
                reset_token = secrets.token_urlsafe(24)
                expires = (now + dt.timedelta(minutes=5)).isoformat(timespec="seconds")
                conn.execute(
                    "INSERT INTO otp_codes (phone, code_hash, purpose, verified, attempts, max_attempts, reset_token, expires_at, created_at) VALUES (?, '', 'reset', 1, 0, 5, ?, ?, ?)",
                    (phone, reset_token, expires, now.isoformat(timespec="seconds")),
                )
            return self._complete_verified_phone_action(
                conn,
                phone=phone,
                clean_purpose=clean_purpose,
                full_name=full_name,
                current_user_id=current_user_id,
                reset_token=reset_token,
            )

    def reset_password_with_otp(
        self,
        phone_raw: str,
        reset_token: str,
        new_password: str,
        country_code: str = "+91",
    ) -> Dict[str, Any]:
        phone = self.normalize_phone(phone_raw, country_code)
        if not phone or not reset_token:
            return {"error": "OTP verification required before resetting password."}
        if len(new_password or "") < 6:
            return {"error": "New password must be at least 6 characters."}
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            otp_row = conn.execute(
                """
                SELECT id, expires_at FROM otp_codes
                WHERE phone = ? AND purpose = 'reset' AND verified = 1 AND reset_token = ?
                ORDER BY id DESC LIMIT 1
                """,
                (phone, reset_token),
            ).fetchone()
            if otp_row is None or otp_row["expires_at"] < now_iso:
                return {"error": "Reset session expired. Please verify OTP again."}
            user_row = conn.execute("SELECT id FROM users WHERE phone = ? OR login_id = ?", (phone, phone)).fetchone()
            if user_row is None:
                return {"error": "Account not found for this phone number."}
            pw_hash = self._hash_password(new_password)
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pw_hash, user_row["id"]))
            conn.execute("UPDATE otp_codes SET reset_token = '' WHERE id = ?", (otp_row["id"],))
            conn.commit()
            return {"reset": True, "phone": phone}

    def request_email_password_reset(self, login_id: str) -> Dict[str, Any]:
        """Generates a 6-digit verification code for Email / Login ID password recovery."""
        clean_id = self.normalize_identifier(login_id)
        if not clean_id or "@" not in clean_id:
            return {"error": "Please enter a valid registered Email Address."}
        now = dt.datetime.now()
        expires = (now + dt.timedelta(minutes=10)).isoformat(timespec="seconds")
        code = f"{secrets.randbelow(900000) + 100000}"
        code_hash = hashlib.sha256(f"{clean_id}:{code}".encode("utf-8")).hexdigest()
        with self._lock, self._connect() as conn:
            user_row = conn.execute(
                "SELECT id, email, login_id FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ?",
                (clean_id, clean_id),
            ).fetchone()
            if user_row is None:
                return {"error": f"No account found for {clean_id}.", "code": "USER_NOT_FOUND"}
            conn.execute(
                "UPDATE otp_codes SET verified = -1 WHERE phone = ? AND purpose = 'reset_email' AND verified = 0",
                (clean_id,),
            )
            conn.execute(
                """
                INSERT INTO otp_codes (phone, code_hash, purpose, verified, attempts, max_attempts, reset_token, expires_at, created_at)
                VALUES (?, ?, 'reset_email', 0, 0, 5, '', ?, ?)
                """,
                (clean_id, code_hash, expires, now.isoformat(timespec="seconds")),
            )
            conn.commit()
            return {
                "ok": True,
                "email": user_row["email"] or user_row["login_id"],
                "purpose": "reset_email",
                "expires_in": 600,
                "dev_otp": code,
            }

    def verify_email_reset_code(self, login_id: str, code: str) -> Dict[str, Any]:
        """Verifies the 6-digit email recovery code and issues a short-lived reset_token."""
        clean_id = self.normalize_identifier(login_id)
        clean_code = re.sub(r"\D", "", str(code or ""))
        if not clean_id or len(clean_code) != 6:
            return {"error": "Please enter the 6-digit verification code."}
        now = dt.datetime.now()
        now_iso = now.isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM otp_codes
                WHERE phone = ? AND purpose = 'reset_email' AND verified = 0
                ORDER BY id DESC LIMIT 1
                """,
                (clean_id,),
            ).fetchone()
            if row is None:
                return {"error": "No active password reset request found. Please request a new code."}
            if row["expires_at"] < now_iso:
                conn.execute("UPDATE otp_codes SET verified = -1 WHERE id = ?", (row["id"],))
                conn.commit()
                return {"error": "Reset code expired. Please request a new one."}
            expected_hash = hashlib.sha256(f"{clean_id}:{clean_code}".encode("utf-8")).hexdigest()
            if not hmac.compare_digest(expected_hash, row["code_hash"]):
                attempts = int(row["attempts"] or 0) + 1
                conn.execute("UPDATE otp_codes SET attempts = ? WHERE id = ?", (attempts, row["id"]))
                conn.commit()
                return {"error": "Invalid verification code."}
            reset_token = secrets.token_urlsafe(24)
            conn.execute(
                "UPDATE otp_codes SET verified = 1, reset_token = ? WHERE id = ?",
                (reset_token, row["id"]),
            )
            conn.commit()
            return {"verified": True, "email": clean_id, "reset_token": reset_token}

    def reset_password_by_email(self, login_id: str, reset_token: str, new_password: str) -> Dict[str, Any]:
        """Completes password reset for Email / Login ID using a verified reset_token."""
        clean_id = self.normalize_identifier(login_id)
        if not clean_id or not reset_token:
            return {"error": "Verification required before resetting password."}
        if len(new_password or "") < 6:
            return {"error": "New password must be at least 6 characters."}
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            otp_row = conn.execute(
                """
                SELECT id, expires_at FROM otp_codes
                WHERE phone = ? AND purpose = 'reset_email' AND verified = 1 AND reset_token = ?
                ORDER BY id DESC LIMIT 1
                """,
                (clean_id, reset_token),
            ).fetchone()
            if otp_row is None or otp_row["expires_at"] < now_iso:
                return {"error": "Reset session expired. Please verify your email code again."}
            user_row = conn.execute(
                "SELECT id FROM users WHERE LOWER(login_id) = ? OR LOWER(email) = ?",
                (clean_id, clean_id),
            ).fetchone()
            if user_row is None:
                return {"error": f"Account not found for {clean_id}.", "code": "USER_NOT_FOUND"}
            pw_hash = self._hash_password(new_password)
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pw_hash, user_row["id"]))
            conn.execute("UPDATE otp_codes SET reset_token = '' WHERE id = ?", (otp_row["id"],))
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_row["id"],)).fetchone()
            conn.commit()
            if updated is not None:
                self._cloud.upsert_user(updated)
            return {"reset": True, "email": clean_id}

    def change_or_set_password(
        self,
        user_id: int,
        current_password: str,
        new_password: str,
    ) -> Dict[str, Any]:
        if len(new_password or "") < 6:
            return {"error": "New password must be at least 6 characters."}
        with self._lock, self._connect() as conn:
            user_row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if user_row is None:
                return {"error": "User not found.", "code": "USER_NOT_FOUND"}
            existing_hash = user_row["password_hash"] or ""
            if existing_hash:
                if not current_password or not self._verify_password(current_password, existing_hash):
                    return {"error": "Current password is incorrect."}
            pw_hash = self._hash_password(new_password)
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (pw_hash, user_id))
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            conn.commit()
            if updated is not None:
                self._cloud.upsert_user(updated)
            return {"ok": True, "user": self._serialize_user(updated)}

    def update_user_profile(
        self,
        user_id: int,
        full_name: str,
        username: str,
        avatar_style: str = "celestial-gold",
        photo_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_name = str(full_name or "").strip()
        if len(clean_name) < 2:
            return {"error": "Full Name must be at least 2 characters."}
        clean_uname = str(username or "").strip().lstrip("@").lower()
        if not re.match(r"^[a-z0-9_]{3,24}$", clean_uname):
            return {"error": "Username must be 3–24 characters using lowercase letters, numbers, or underscores."}
        with self._lock, self._connect() as conn:
            conflict = conn.execute(
                "SELECT id FROM users WHERE LOWER(username) = ? AND id != ?",
                (clean_uname, user_id),
            ).fetchone()
            if conflict is not None:
                return {"error": f"@{clean_uname} is already taken. Try another username."}
            if photo_url is not None:
                clean_photo = str(photo_url or "").strip()
                if clean_photo and not (
                    clean_photo.startswith("https://")
                    or clean_photo.startswith("http://")
                    or (clean_photo.startswith("data:image/") and len(clean_photo) <= 350000)
                ):
                    return {"error": "Invalid profile photo format or size."}
                conn.execute(
                    "UPDATE users SET full_name = ?, username = ?, avatar_style = ?, photo_url = ? WHERE id = ?",
                    (clean_name, clean_uname, str(avatar_style or "celestial-gold"), clean_photo, user_id),
                )
            else:
                conn.execute(
                    "UPDATE users SET full_name = ?, username = ?, avatar_style = ? WHERE id = ?",
                    (clean_name, clean_uname, str(avatar_style or "celestial-gold"), user_id),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is not None:
                self._cloud.upsert_user(row)
            return {"updated": True, "user": self._serialize_user(row)}

    def update_user_settings(self, user_id: int, settings: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                return {"error": "User not found."}
            merged = self._parse_settings(row["settings_json"])
            for k in ("realtime_alerts", "notifications", "chart_animations"):
                if k in settings:
                    merged[k] = bool(settings[k])
            if "default_currency" in settings and str(settings["default_currency"]).upper() in ("INR", "USD"):
                merged["default_currency"] = str(settings["default_currency"]).upper()
            conn.execute("UPDATE users SET settings_json = ? WHERE id = ?", (json.dumps(merged), user_id))
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is not None:
                self._cloud.upsert_user(row)
            return {"saved": True, "user": self._serialize_user(row)}

    def create_bug_report(
        self,
        category: str,
        description: str,
        user: Optional[Dict[str, Any]] = None,
        attachment_name: str = "",
        diagnostics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        clean_desc = str(description or "").strip()
        if len(clean_desc) < 5:
            return {"error": "Please enter a brief description (at least 5 characters)."}
        clean_cat = str(category or "Other").strip() or "Other"
        now_iso = dt.datetime.now().isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO bug_reports (ticket_id, user_id, username, category, description, attachment_name, diagnostics_json, status, created_at)
                VALUES ('', ?, ?, ?, ?, ?, ?, 'Open', ?)
                """,
                (
                    user["id"] if user else None,
                    user.get("username", "") if user else "",
                    clean_cat,
                    clean_desc,
                    str(attachment_name or "")[:120],
                    json.dumps(diagnostics or {}),
                    now_iso,
                ),
            )
            row_id = cur.lastrowid
            ticket_id = f"#BUG-{1041 + int(row_id)}"
            conn.execute("UPDATE bug_reports SET ticket_id = ? WHERE id = ?", (ticket_id, row_id))
            conn.commit()
            return {
                "submitted": True,
                "ticket": {
                    "ticket_id": ticket_id,
                    "category": clean_cat,
                    "description": clean_desc,
                    "attachment_name": str(attachment_name or "")[:120],
                    "status": "Open",
                    "created_at": now_iso,
                },
            }

    def list_bug_reports(self, user_id: Optional[int] = None, limit: int = 8) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if user_id:
                rows = conn.execute(
                    "SELECT ticket_id, category, description, attachment_name, status, created_at FROM bug_reports WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT ticket_id, category, description, attachment_name, status, created_at FROM bug_reports ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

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
                    "avg_buy_price": round(buy, 2),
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
        prev_total_val = current_value - day_pnl
        day_pnl_pct = (day_pnl / prev_total_val) * 100.0 if prev_total_val > 0 else 0.0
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
                "day_pnl_pct": round(day_pnl_pct, 2),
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

    def create_price_alert(
        self,
        ticker: str,
        condition: str,
        target_price: float,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        clean_t = str(ticker or "").strip().upper()
        if not clean_t:
            return {"error": "Ticker is required."}
        clean_cond = "below" if str(condition or "").strip().lower() == "below" else "above"
        try:
            price_val = float(target_price)
        except (TypeError, ValueError):
            return {"error": "Target price must be a valid number."}
        if price_val <= 0:
            return {"error": "Target price must be greater than 0."}
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO price_alerts (user_id, ticker, condition, target_price, active, triggered, created_at)
                VALUES (?, ?, ?, ?, 1, 0, ?)
                """,
                (user_id, clean_t, clean_cond, price_val, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM price_alerts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._serialize_alert(row)

    @staticmethod
    def _serialize_alert(row: sqlite3.Row, latest: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        t = row["ticker"]
        cur = "INR" if t.endswith((".NS", ".BO")) else "USD"
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "ticker": t,
            "condition": (row["condition"] or "above").upper(),
            "target_price": round(float(row["target_price"]), 2),
            "active": bool(row["active"]),
            "triggered": bool(row["triggered"]),
            "triggered_price": round(float(row["triggered_price"]), 2) if row["triggered_price"] is not None else None,
            "triggered_at": row["triggered_at"] or "",
            "created_at": row["created_at"],
            "current_price": round(float(latest["close"]), 2) if latest else None,
            "currency": (latest.get("currency") if latest else None) or cur,
            "company_name": (latest.get("company_name") if latest else None) or t,
        }

    def evaluate_price_alerts(self, latest_by_ticker: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not latest_by_ticker:
            return []
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        newly_triggered: List[Dict[str, Any]] = []
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM price_alerts WHERE active = 1 AND triggered = 0"
            ).fetchall()
            for r in rows:
                latest = latest_by_ticker.get(r["ticker"])
                if not latest or latest.get("close") is None:
                    continue
                close = float(latest["close"])
                target = float(r["target_price"])
                cond = (r["condition"] or "above").lower()
                hit = (close >= target) if cond == "above" else (close <= target)
                if hit:
                    conn.execute(
                        "UPDATE price_alerts SET triggered = 1, triggered_price = ?, triggered_at = ? WHERE id = ?",
                        (close, now, r["id"]),
                    )
                    updated = conn.execute("SELECT * FROM price_alerts WHERE id = ?", (r["id"],)).fetchone()
                    newly_triggered.append(self._serialize_alert(updated, latest))
            if newly_triggered:
                conn.commit()
        return newly_triggered

    def list_price_alerts(
        self,
        latest_by_ticker: Optional[Dict[str, Dict[str, Any]]] = None,
        user_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        latest_map = latest_by_ticker or {}
        with self._lock, self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    "SELECT * FROM price_alerts WHERE user_id = ? OR user_id IS NULL ORDER BY triggered DESC, id DESC",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM price_alerts ORDER BY triggered DESC, id DESC"
                ).fetchall()
        alerts = [self._serialize_alert(r, latest_map.get(r["ticker"])) for r in rows]
        trig = [a for a in alerts if a["triggered"]]
        return {
            "alerts": alerts,
            "triggered_alerts": trig,
            "triggered_count": len(trig),
        }

    def delete_price_alert(self, alert_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM price_alerts WHERE id = ?", (int(alert_id),))
            conn.commit()
            return cur.rowcount > 0

    def save_push_subscription(self, subscription: Dict[str, Any], user_id: Optional[int] = None) -> Dict[str, Any]:
        if not isinstance(subscription, dict) or not subscription.get("endpoint"):
            return {"error": "Invalid push subscription payload."}
        endpoint = str(subscription["endpoint"]).strip()
        sub_json = json.dumps(subscription)
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO push_subscriptions (user_id, endpoint, subscription_json, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(endpoint) DO UPDATE SET
                    user_id = COALESCE(excluded.user_id, push_subscriptions.user_id),
                    subscription_json = excluded.subscription_json
                """,
                (user_id, endpoint, sub_json, now),
            )
            conn.commit()
        return {"saved": True, "endpoint": endpoint}

    def list_push_subscriptions(self, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    "SELECT subscription_json FROM push_subscriptions WHERE user_id = ? OR user_id IS NULL",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT subscription_json FROM push_subscriptions").fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            try:
                out.append(json.loads(r["subscription_json"]))
            except Exception:
                continue
        return out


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
