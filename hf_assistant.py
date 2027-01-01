"""
AI Stock Analysis — Gemini & Hugging Face Gemma-3 Voice Assistant
=================================================================
Supports ALL questions (general knowledge, coding, math, reasoning, career,
and grounded multi-market analysis across India 50, US 100, Gold/Silver/Copper)
with automatic same-language responses in Tamil, Tanglish, English, and more.

Execution Tiers:
  1. Official Google Gemini API (gemini-2.5-flash) when GEMINI_API_KEY is set
  2. Local Google Gemma 3 4B (unsloth/gemma-3-4b-it-GGUF Q4_K_M via llama-server)
  3. Hugging Face Cloud Inference API (Qwen/Qwen2.5-72B-Instruct via HF_TOKEN)
  4. Quantitative & General Fallback (low-RAM cloud safety)
"""

from __future__ import annotations

import atexit
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

google_genai = None
_GOOGLE_GENAI_TRIED = False
Llama = None
_LLAMA_TRIED = False
InferenceClient = None
hf_hub_download = None
list_repo_files = None
_HF_HUB_TRIED = False


def _get_google_genai():
    global google_genai, _GOOGLE_GENAI_TRIED
    if not _GOOGLE_GENAI_TRIED:
        _GOOGLE_GENAI_TRIED = True
        try:
            from google import genai as _genai  # type: ignore

            google_genai = _genai
        except ImportError:
            google_genai = None
    return google_genai


def _get_hf_hub():
    global InferenceClient, hf_hub_download, list_repo_files, _HF_HUB_TRIED
    if not _HF_HUB_TRIED:
        _HF_HUB_TRIED = True
        try:
            from huggingface_hub import InferenceClient as _IC, hf_hub_download as _dl, list_repo_files as _ls  # type: ignore

            InferenceClient = _IC
            hf_hub_download = _dl
            list_repo_files = _ls
        except ImportError:
            InferenceClient = None
            hf_hub_download = None
            list_repo_files = None
    return InferenceClient, hf_hub_download, list_repo_files


def _get_llama_cls():
    global Llama, _LLAMA_TRIED
    if not _LLAMA_TRIED:
        _LLAMA_TRIED = True
        try:
            from llama_cpp import Llama as _Llama  # type: ignore

            Llama = _Llama
        except ImportError:
            Llama = None
    return Llama


def _load_local_env_files() -> None:
    """Load .env.local and .env so GEMINI_API_KEY / VITE_GEMINI_API_KEY work across every entrypoint."""
    base_dir = Path(__file__).resolve().parent
    for fname in (".env.local", ".env"):
        env_path = base_dir / fname
        if not env_path.is_file():
            continue
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                clean = line.strip()
                if not clean or clean.startswith("#") or "=" not in clean:
                    continue
                k, v = clean.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and v and not os.getenv(k):
                    os.environ[k] = v
        except Exception:
            pass


_load_local_env_files()

DEFAULT_GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
DEFAULT_GGUF_REPO = os.getenv("HF_GGUF_REPO", "unsloth/gemma-3-4b-it-GGUF")
DEFAULT_GGUF_FILE = os.getenv("HF_GGUF_FILE", "gemma-3-4b-it-Q4_K_M.gguf")
DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
DEFAULT_GEMINI_FALLBACK = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-latest")
DEFAULT_CLOUD_MODEL = os.getenv("HF_MODEL") or os.getenv("HF_CLOUD_MODEL", "Qwen/Qwen2.5-72B-Instruct")
DEFAULT_CHAT_MODEL = os.getenv("HF_CHAT_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
DEFAULT_FINBERT_MODEL = os.getenv("HF_SENTIMENT_MODEL", "ProsusAI/finbert")
DISCLAIMER = "Educational & analytical intelligence only — not SEBI-registered investment advice."

SECTOR_ALIASES = {
    "it": "Information Technology",
    "software": "Information Technology",
    "tech": "Information Technology",
    "bank": "Financial Services",
    "banking": "Financial Services",
    "finance": "Financial Services",
    "nbfc": "Financial Services",
    "auto": "Automobile",
    "ev": "Automobile",
    "car": "Automobile",
    "pharma": "Healthcare & Pharma",
    "health": "Healthcare & Pharma",
    "fmcg": "FMCG",
    "consumer": "FMCG",
    "energy": "Energy & Oil-to-Chemicals",
    "oil": "Energy Commodities",
    "crude": "Energy Commodities",
    "gas": "Energy Commodities",
    "power": "Power & Utilities",
    "metal": "Metals & Mining",
    "steel": "Metals & Mining",
    "infra": "Capital Goods & Infra",
    "defence": "Capital Goods & Infra",
    "defense": "Capital Goods & Infra",
    "telecom": "Telecommunications",
    "retail": "Retail & Consumer Services",
    "gold": "Precious Metals",
    "silver": "Precious Metals",
    "platinum": "Precious Metals",
    "bullion": "Precious Metals",
    "copper": "Industrial Metals",
    "aluminum": "Industrial Metals",
    "aluminium": "Industrial Metals",
    "crypto": "Digital Assets",
    "bitcoin": "Digital Assets",
    "btc": "Digital Assets",
    "eth": "Digital Assets",
    "semiconductor": "Technology",
    "chips": "Technology",
}

TANGLISH_MARKERS = {
    "epdi", "eppadi", "iruku", "irukku", "iruka", "irukanum", "enna", "ena", "nalla",
    "sollu", "sollunga", "sollanum", "pannu", "panni", "panlam", "pannalam", "pannunga",
    "vaangalama", "vangalama", "venum", "mudiyuma", "mudiyala", "evlo", "evalo",
    "inga", "atha", "intha", "pathu", "pathi", "aprom", "appadi", "theriyuma", "theriyum",
    "nan", "naan", "enaku", "enakku", "oda", "mattum", "ella", "ellaam", "endral",
    "kuda", "romba", "konjam", "paru", "parunga", "kelu", "kelunga", "thambi",
    "anna", "machan", "bro", "athu", "ithu", "kudukura", "purichitu", "namma",
    "unga", "kitta", "kooda", "illa", "aana", "vaanga", "poga", "varum", "aagum",
}

MARKET_KEYWORDS = {
    "stock", "stocks", "share", "shares", "nifty", "sensex", "nse", "bse", "nasdaq",
    "s&p", "us", "usa", "india", "market", "rsi", "sma", "macd", "bollinger", "pe",
    "p/e", "eps", "margin", "revenue", "dividend", "volume", "spike", "bullish",
    "bearish", "sentiment", "news", "buy", "sell", "hold", "target", "support",
    "resistance", "portfolio", "watchlist", "holdings", "alert", "alerts", "p&l", "pnl", "profit", "loss", "gold", "silver", "copper", "oil",
    "crude", "gas", "bitcoin", "btc", "eth", "crypto", "metal", "etf", "invest",
    "trading", "price", "chart", "valuation", "cap", "sector", "bank", "pharma",
}
TAMIL_MARKET_SUBSTRINGS = ("தங்கம்", "வெள்ளி", "செம்பு", "பங்கு", "சந்தை", "நிஃப்டி", "முதலீடு")

GENERIC_COMPANY_WORDS = {
    "corp", "corporation", "limited", "company", "group", "india", "indian",
    "global", "holdings", "services", "technologies", "industries", "systems",
    "products", "enterprises", "international", "american", "southern", "general",
    "digital", "capital", "financial", "futures", "comex", "nymex", "nippon",
    "bharat", "tata", "bajaj", "adani", "hdfc", "icici", "sbi", "axis", "kotak",
}


class HuggingFaceStockAssistant:
    """Thread-safe Gemini + Google Gemma-3 4B voice & text assistant."""

    def __init__(self) -> None:
        self.gguf_repo = DEFAULT_GGUF_REPO
        self.gguf_file = DEFAULT_GGUF_FILE
        self.gemini_model = DEFAULT_GEMINI_MODEL
        self.cloud_model = DEFAULT_CLOUD_MODEL
        self.chat_model = DEFAULT_CHAT_MODEL
        self._lock = threading.Lock()
        self._llama_proc: Optional[subprocess.Popen] = None
        self._llama_server_port = int(os.getenv("LLAMA_SERVER_PORT", "8089"))
        self._llama_server_attempted = False
        self._llama = None
        self._llama_attempted = False
        self._tokenizer = None
        self._model = None
        self._tf_attempted = False
        self._load_error: Optional[str] = None
        self._last_gemini_error: Optional[str] = None
        self._fx_cache: Tuple[float, float] = (0.0, 85.5)
        self._model_cooldowns: Dict[str, float] = {}
        self._response_cache: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _get_gemini_api_key() -> str:
        return os.environ.get("GEMINI_API_KEY", "").strip() or DEFAULT_GEMINI_API_KEY

    def set_gemini_key(self, api_key: str) -> None:
        clean = api_key.strip()
        if clean:
            os.environ["GEMINI_API_KEY"] = clean
        else:
            os.environ["GEMINI_API_KEY"] = DEFAULT_GEMINI_API_KEY
        self._last_gemini_error = None
        self._model_cooldowns.clear()
        self._response_cache.clear()

    def clear_cache(self) -> None:
        self._response_cache.clear()

    def warmup(self) -> None:
        """No-op warmup when Gemini default key is active; loads Gemma-3 only on explicit fallback."""
        return None

    @staticmethod
    def _use_local_hf() -> bool:
        return (
            os.getenv("USE_LOCAL_HF", "false").strip().lower() == "true"
            and os.getenv("HF_DISABLE_LOCAL", "0").strip() != "1"
        )

    def status(self) -> Dict[str, Any]:
        hf_token_present = bool(os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN"))
        active_key = self._get_gemini_api_key()
        gemini_present = bool(active_key)
        using_custom_key = bool(DEFAULT_GEMINI_API_KEY and active_key and active_key != DEFAULT_GEMINI_API_KEY)
        local_disabled = not self._use_local_hf()
        gguf_cached = False if local_disabled else (self._find_cached_gguf() is not None)
        server_exe = False if local_disabled else (self._find_llama_server_exe() is not None)
        return {
            "app_name": "AI Stock Analysis",
            "primary_llm": f"Google Gemini ({self.gemini_model})",
            "fallback_llm": f"{self.gguf_repo} ({self.gguf_file})",
            "gemini_model": self.gemini_model,
            "gemini_configured": gemini_present,
            "gemini_using_default": not using_custom_key,
            "last_gemini_error": self._last_gemini_error,
            "cloud_llm": self.cloud_model,
            "sentiment_model": DEFAULT_FINBERT_MODEL,
            "llama_server_available": server_exe,
            "llama_cpp_installed": Llama is not None,
            "gguf_cached": gguf_cached,
            "gguf_loaded": (self._llama_proc is not None and self._llama_proc.poll() is None) or (self._llama is not None),
            "transformers_loaded": self._model is not None,
            "hf_token_configured": hf_token_present,
            "load_error": self._load_error,
        }

    def _find_cached_gguf(self) -> Optional[str]:
        _, dl_fn, _ = _get_hf_hub()
        if dl_fn is not None:
            try:
                return dl_fn(
                    repo_id=self.gguf_repo,
                    filename=self.gguf_file,
                    local_files_only=True,
                )
            except Exception:
                pass
        cache_dir = Path.home() / ".cache" / "huggingface" / "hub"
        repo_dir = cache_dir / f"models--{self.gguf_repo.replace('/', '--')}"
        if repo_dir.exists():
            for p in repo_dir.rglob("*.gguf"):
                if "q4" in p.name.lower() or p.name == self.gguf_file:
                    return str(p)
        return None

    @staticmethod
    def _find_llama_server_exe() -> Optional[str]:
        cached_exe = Path.home() / ".cache" / "llama_cpp_bin" / "llama-server.exe"
        if cached_exe.is_file():
            return str(cached_exe)
        which_exe = shutil.which("llama-server")
        return which_exe if which_exe else None

    def _stop_llama_server(self) -> None:
        if self._llama_proc is not None and self._llama_proc.poll() is None:
            try:
                self._llama_proc.terminate()
                self._llama_proc.wait(timeout=5)
            except Exception:
                pass
            self._llama_proc = None

    def _ensure_llama_server(self) -> bool:
        if self._llama_proc is not None and self._llama_proc.poll() is None:
            return True
        if self._llama_server_attempted or not self._use_local_hf():
            return False

        with self._lock:
            if self._llama_proc is not None and self._llama_proc.poll() is None:
                return True
            if self._llama_server_attempted:
                return False
            self._llama_server_attempted = True

            exe = self._find_llama_server_exe()
            gguf = self._find_cached_gguf()
            if not exe or not gguf:
                return False

            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self._llama_server_port}/health", timeout=1) as r:
                    if r.status == 200:
                        return True
            except Exception:
                pass

            gen_threads = str(min(6, max(4, (os.cpu_count() or 8) // 2)))
            batch_threads = str(max(6, (os.cpu_count() or 8) - 2))
            try:
                self._llama_proc = subprocess.Popen(
                    [
                        exe,
                        "-m", gguf,
                        "--host", "127.0.0.1",
                        "--port", str(self._llama_server_port),
                        "-c", "4096",
                        "-b", "512",
                        "-ub", "256",
                        "-fa", "on",
                        "-t", gen_threads,
                        "-tb", batch_threads,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                atexit.register(self._stop_llama_server)
                for _ in range(60):
                    if self._llama_proc.poll() is not None:
                        break
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{self._llama_server_port}/health", timeout=1) as r:
                            if r.status == 200:
                                return True
                    except Exception:
                        time.sleep(0.25)
                self._stop_llama_server()
                return False
            except Exception as exc:
                self._load_error = str(exc)
                self._stop_llama_server()
                return False

    def _ensure_llama_model(self) -> bool:
        if self._llama is not None:
            return True
        if self._llama_attempted:
            return False
        llama_cls = _get_llama_cls()
        if llama_cls is None or not self._use_local_hf():
            self._llama_attempted = True
            return False

        with self._lock:
            if self._llama is not None:
                return True
            if self._llama_attempted:
                return False
            self._llama_attempted = True
            try:
                model_path = self._find_cached_gguf()
                if not model_path:
                    self._load_error = "GGUF model not cached locally"
                    return False
                threads = max(4, (os.cpu_count() or 8) // 2)
                self._llama = Llama(
                    model_path=model_path,
                    n_ctx=2048,
                    n_threads=threads,
                    n_batch=256,
                    verbose=False,
                )
                return True
            except Exception as exc:
                self._load_error = str(exc)
                self._llama = None
                return False

    @staticmethod
    def _currency_symbol(currency: str) -> str:
        return "₹" if currency.upper() == "INR" else "$"

    @staticmethod
    def detect_language(question: str) -> str:
        q_lower = question.lower()
        if re.search(r"[\u0B80-\u0BFF]", question):
            return "tamil"
        if re.search(r"[\u0900-\u097F]", question):
            return "hindi"
        if re.search(r"[\u0C00-\u0C7F]", question):
            return "telugu"
        if re.search(r"[\u0D00-\u0D7F]", question):
            return "malayalam"
        if re.search(r"[\u0C80-\u0CFF]", question):
            return "kannada"
        if re.search(r"[\u0600-\u06FF]", question):
            return "arabic"
        if "in tamil" in q_lower or "tamil la" in q_lower or "tamizhil" in q_lower:
            return "tamil" if "script" in q_lower else "tanglish"
        tokens = set(re.findall(r"[a-zA-Z]+", q_lower))
        if len(tokens & TANGLISH_MARKERS) >= 1 or re.search(r"\b(?:na|nu)\s+(?:enna|ena)\b", q_lower):
            return "tanglish"
        if re.search(r"[¿¡]|\b(?:hola|precio|oro|hoy|gracias|como|cual|noticias)\b", q_lower):
            return "spanish"
        if re.search(r"\b(?:bonjour|quel|prix|aujourd|merci|comment|or)\b", q_lower):
            return "french"
        if re.search(r"\b(?:hallo|wie|heute|preis|danke|goldpreis)\b", q_lower):
            return "german"
        return "english"

    @staticmethod
    def _matches_asset(question: str, q_lower: str, raw_tokens: set, tokens: set, s: Dict[str, Any]) -> bool:
        sym = s["ticker"]
        sym_base = sym.split(".")[0]
        if sym.lower() in tokens:
            return True
        if len(sym_base) >= 3 and sym_base.lower() in tokens:
            return True
        if len(sym_base) <= 2 and sym_base in raw_tokens:
            return True
        comp_words = [
            w for w in re.findall(r"[a-z0-9&]+", s["company_name"].lower())
            if len(w) >= 4 and w not in GENERIC_COMPANY_WORDS
        ]
        if comp_words and comp_words[0] in tokens:
            return True
        return False

    @classmethod
    def is_market_question(cls, question: str, overview_stocks: List[Dict[str, Any]]) -> bool:
        q_lower = question.lower()
        raw_tokens = set(re.findall(r"[A-Za-z0-9&\-\.=]+", question))
        tokens = set(re.findall(r"[a-z0-9&\-\.=]+", q_lower))

        explicit_stock_terms = {
            "stock", "stocks", "share", "shares", "equity", "equities", "etf", "futures",
            "nifty", "sensex", "nse", "bse", "nasdaq", "nyse", "rsi", "sma", "macd",
            "bollinger", "pe", "p/e", "eps", "portfolio", "watchlist", "holdings",
            "gc=f", "si=f", "hg=f", "cl=f", "btc-usd",
        }
        has_explicit_stock_term = bool(tokens & explicit_stock_terms)

        # Spot/retail commodity rate or general news queries (e.g. "What is today's gold rate?")
        # should be answered directly instead of substituting a gold ETF or futures ticker.
        is_spot_commodity_rate = bool(
            re.search(r"\b(?:gold|silver|platinum|petrol|diesel|fuel)\s+(?:rate|rates|price|cost)\b", q_lower)
            or re.search(r"\b(?:today'?s?|current|latest)\s+(?:gold|silver|petrol|diesel)\b", q_lower)
            or any(t in question for t in ("தங்கம் விலை", "தங்க விலை", "வெள்ளி விலை", "सोने का भाव", "चांदी का भाव"))
        )
        if is_spot_commodity_rate and not has_explicit_stock_term:
            return False

        is_conceptual = bool(
            re.search(r"\b((?:na|nan|nu)\s+(?:enna|ena)|endral\s+enna|what\s+is|what\s+are|define|meaning\s+of|explain|how\s+does|how\s+to|basics)\b", q_lower)
            or re.search(r"\b(?:stock|share|market|trading|rsi|macd|bollinger|dividend|pe)\s+(?:na|nan|nu)?\s*(?:enna|ena|meaning|basics)\b", q_lower)
            or any(t in question for t in ("என்றால் என்ன", "என்ன என்பது", "விளக்கவும்"))
        )
        if is_conceptual:
            # Only treat conceptual questions as live market queries if they explicitly name a specific asset ticker
            mentions_ticker = any(cls._matches_asset(question, q_lower, raw_tokens, tokens, s) for s in overview_stocks)
            if not mentions_ticker:
                return False

        # Explicit stock/commodity symbol or company name always triggers grounded data
        for s in overview_stocks:
            if cls._matches_asset(question, q_lower, raw_tokens, tokens, s):
                # Skip matching GC=F/SI=F/CL=F purely on generic words unless explicit stock/futures intent
                if s["ticker"].endswith("=F") and not has_explicit_stock_term and s["ticker"].lower() not in tokens:
                    continue
                return True

        has_live_intent = bool(
            tokens & {"top", "best", "bullish", "bearish",
                      "gainer", "gainers", "loser", "oversold", "volume", "spike", "recommend",
                      "buy", "sell", "vaangalama", "vangalama", "compare", "vs",
                      "nifty", "sector", "portfolio", "watchlist"}
            or has_explicit_stock_term
            or any(p in q_lower for p in ("this stock", "intha stock", "current stock", "epdi iruku", "eppadi iruku"))
        )

        if has_live_intent:
            return True
        return False

    def _select_relevant_stocks(
        self,
        question: str,
        focus_ticker: Optional[str],
        overview_stocks: List[Dict[str, Any]],
        sentiment_rows: List[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], str]:
        q_lower = question.lower()
        raw_tokens = set(re.findall(r"[A-Za-z0-9&\-\.=]+", question))
        tokens = set(re.findall(r"[a-z0-9&\-\.=]+", q_lower))

        matched: List[Dict[str, Any]] = [
            s for s in overview_stocks
            if self._matches_asset(question, q_lower, raw_tokens, tokens, s)
        ]

        if not matched:
            if any(k in q_lower for k in ("gold", "silver", "copper", "commodity", "commodities", "metal", "oil", "crude", "தங்கம்", "வெள்ளி", "செம்பு")):
                matched = [s for s in overview_stocks if s.get("market_group") == "Commodities & Metals"]
                if "gold" in tokens or "தங்கம்" in q_lower:
                    matched = [s for s in matched if "gold" in s["company_name"].lower()] or matched
                elif "silver" in tokens or "வெள்ளி" in q_lower:
                    matched = [s for s in matched if "silver" in s["company_name"].lower()] or matched
                elif "copper" in tokens or "செம்பு" in q_lower:
                    matched = [s for s in matched if "copper" in s["company_name"].lower()] or matched
            elif any(k in q_lower for k in ("us", "usa", "america", "nasdaq", "s&p", "wall street")):
                matched = [s for s in overview_stocks if s.get("market_group") == "US Top 100"]

        matched_sector = None
        for kw, sec in SECTOR_ALIASES.items():
            if kw in tokens:
                matched_sector = sec
                break

        if not matched and matched_sector:
            matched = [s for s in overview_stocks if s["sector"] == matched_sector]

        if not matched:
            if any(k in q_lower for k in ("oversold", "rsi", "dip", "low", "kammi")):
                matched = sorted(overview_stocks, key=lambda x: x["rsi_14"])[:5]
            elif any(k in q_lower for k in ("volume", "spike", "breakout", "macd")):
                matched = sorted(overview_stocks, key=lambda x: x.get("volume_spike_ratio", 1.0), reverse=True)[:5]
            elif any(k in q_lower for k in ("value", "cheap", "pe", "undervalued")):
                matched = sorted([s for s in overview_stocks if s["pe_ratio"] > 0], key=lambda x: x["pe_ratio"])[:5]
            elif any(k in q_lower for k in ("growth", "fast", "revenue")):
                matched = sorted(overview_stocks, key=lambda x: x["revenue_growth_yoy_pct"], reverse=True)[:5]
            elif any(k in q_lower for k in ("sentiment", "news", "bullish", "top", "best", "pick", "buy", "recommend", "nifty", "50", "100", "nalla", "epdi", "vaangalama")):
                matched = sorted(
                    overview_stocks,
                    key=lambda x: (x["avg_sentiment"] * 50 + x["period_return_pct"]),
                    reverse=True,
                )[:5]
            elif focus_ticker and any(
                p in q_lower for p in ("this stock", "intha stock", "current stock", "selected stock", "this chart", "focus")
            ):
                matched = [s for s in overview_stocks if s["ticker"].upper() == focus_ticker.upper()]

        if not matched:
            matched = sorted(overview_stocks, key=lambda x: x["period_return_pct"], reverse=True)[:3]

        selected = matched[:3]
        bull_trend = sum(1 for s in overview_stocks if s["trend_signal"] == "Bullish")
        avg_ret = sum(s["period_return_pct"] for s in overview_stocks) / max(1, len(overview_stocks))
        top_gainer = max(overview_stocks, key=lambda x: x["period_return_pct"])

        lines = [
            f"Multi-Market Snapshot ({len(overview_stocks)} assets across India 50, US 100 & Commodities): "
            f"{bull_trend} Bullish vs {len(overview_stocks) - bull_trend} Bearish trend, "
            f"Avg 6M Return {avg_ret:+.1f}%, Top Gainer {top_gainer['ticker']} ({top_gainer['period_return_pct']:+.1f}%).",
            "Relevant Asset Data:",
        ]

        sent_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
        for row in sentiment_rows:
            sent_by_ticker.setdefault(row["ticker"], []).append(row)

        for s in selected:
            cur = self._currency_symbol(s.get("currency", "INR"))
            t_news = sent_by_ticker.get(s["ticker"], [])
            latest_headline = t_news[0]["headline"] if t_news else "No recent headline"
            lines.append(
                f"- {s['ticker']} ({s['company_name']}, {s.get('market_group', '')}, {s['sector']}): "
                f"Price {cur}{s['close']:.2f} (1D {s['daily_return_pct']:+.2f}%, 6M {s['period_return_pct']:+.1f}%), "
                f"Trend {s['trend_signal']} (SMA20 {cur}{s['sma_20']:.1f} vs SMA50 {cur}{s['sma_50']:.1f}), "
                f"RSI14 {s['rsi_14']:.1f}, MACD {s.get('macd', 0.0):+.2f} (Sig {s.get('macd_signal', 0.0):+.2f}), "
                f"Support {cur}{s.get('support_20d', s['close']*0.94):.1f}, Resistance {cur}{s.get('resistance_20d', s['close']*1.06):.1f}, "
                f"VolSpike {s['volume_spike_ratio']:.2f}x, P/E {s['pe_ratio']:.1f}x, "
                f"RevGrowth {s['revenue_growth_yoy_pct']:.1f}%, Margin {s['profit_margin_pct']:.1f}%, "
                f"AI Sentiment {s['avg_sentiment']:+.2f} ({s['bullish_pct']:.0f}% bullish). Headline: {latest_headline}"
            )
        return selected, "\n".join(lines)

    @staticmethod
    def _build_messages(
        question: str,
        lang: str,
        is_market: bool,
        context_text: Optional[str],
        history: Optional[List[Dict[str, str]]] = None,
        voice_mode: bool = False,
    ) -> List[Dict[str, str]]:
        if lang == "tamil":
            lang_rule = (
                "IMPORTANT: The user wrote in Tamil (தமிழ்). Reply strictly in clear, natural Tamil script (தமிழ்). "
                "Keep exact numeric figures and tickers unchanged."
            )
        elif lang == "tanglish":
            lang_rule = (
                "IMPORTANT: The user wrote in Tanglish (Tamil in English script). "
                "Reply naturally in Tanglish, NOT pure English."
            )
        elif lang in ("hindi", "telugu", "malayalam", "kannada", "arabic", "spanish", "french", "german"):
            lang_rule = (
                f"IMPORTANT: The user's query is in {lang.title()}. Reply strictly in natural {lang.title()} "
                "using its native script."
            )
        else:
            lang_rule = (
                "Automatically detect the exact language and script of the user's message and reply strictly "
                "in that same language and natural script (if English, reply in clear English; if another language, match it)."
            )

        voice_rule = (
            " VOICE SPOKEN RESPONSE MODE: Respond concisely in natural spoken conversational language (2-4 crisp sentences) "
            "suitable for text-to-speech playback. Do NOT use markdown bold asterisks (**), hashtags (#), bullet symbols, or code blocks."
            if voice_mode
            else ""
        )

        if is_market and context_text:
            system_prompt = (
                "You are a versatile, accurate multilingual AI Voice & Market Assistant. "
                "For this stock-market query, base every price, percentage, indicator (SMA, RSI, MACD, Support/Resistance), and sentiment score "
                "STRICTLY on the provided Market Data Context. Be concise and accurate. "
                + lang_rule
                + voice_rule
            )
            user_content = f"Market Data Context:\n{context_text}\n\nUser Question: {question}"
        else:
            system_prompt = (
                "You are a versatile, accurate multilingual AI Voice Assistant capable of answering ANY real-world query "
                "(today's gold/silver rates, commodities, crypto, forex, news, science, coding, daily life) as well as finance questions. "
                "Answer the user's exact question directly—do NOT substitute a gold ETF, gold futures, or stock ticker unless the user explicitly asked for stocks. "
                "If real-time live pricing is unavailable from search/tools, clearly state that in the user's language instead of fabricating a number or redirecting to a stock ticker. "
                + lang_rule
                + voice_rule
            )
            user_content = question

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            # Gemma-3 chat templates require strictly alternating user/assistant turns.
            cleaned_hist: List[Dict[str, str]] = []
            for h in history[-4:]:
                role = h.get("role")
                content = str(h.get("content", "")).strip()
                if role not in ("user", "assistant") or not content:
                    continue
                if not cleaned_hist and role != "user":
                    continue
                if cleaned_hist and cleaned_hist[-1]["role"] == role:
                    cleaned_hist[-1]["content"] += "\n" + content[:300]
                else:
                    cleaned_hist.append({"role": role, "content": content[:500]})
            if cleaned_hist and cleaned_hist[-1]["role"] == "user":
                cleaned_hist.pop()
            messages.extend(cleaned_hist)
        messages.append({"role": "user", "content": user_content})
        return messages

    @staticmethod
    def _detect_voice_action(question: str, overview_stocks: List[Dict[str, Any]]) -> Optional[Dict[str, str]]:
        q_low = question.strip().lower()
        nav_verbs = ("open ", "go to ", "show ", "switch to ", "navigate to ", "take me to ", "view ")
        is_nav = any(v in q_low for v in nav_verbs)
        if not is_nav:
            return None

        if any(w in q_low for w in ("portfolio", "my holdings", "my watchlist", "watchlist")):
            return {"type": "switch_tab", "target": "portfolio", "label": "Portfolio & Watchlist"}
        if any(w in q_low for w in ("ai pulse", "sentiment", "news")):
            return {"type": "switch_tab", "target": "sentiment", "label": "AI Pulse"}
        if any(w in q_low for w in ("markets+", "screener", "leaderboard", "sectors", "us top 100")):
            return {"type": "switch_tab", "target": "financials", "label": "Markets+"}
        if any(w in q_low for w in ("settings", "app settings", "preferences")):
            return {"type": "open_account", "target": "settings", "label": "App Settings"}
        if any(w in q_low for w in ("profile", "my account", "edit profile")):
            return {"type": "open_account", "target": "profile", "label": "Edit Profile"}
        if any(w in q_low for w in ("bug", "report issue")):
            return {"type": "open_account", "target": "bug", "label": "Report a Bug"}
        if any(w in q_low for w in ("markets", "home", "dashboard")):
            return {"type": "switch_tab", "target": "markets", "label": "Markets Dashboard"}

        for s in overview_stocks:
            t_low = s["ticker"].lower()
            short_t = t_low.replace(".ns", "")
            comp_first = s["company_name"].lower().split()[0]
            if re.search(rf"\b{re.escape(short_t)}\b", q_low) or t_low in q_low or (len(comp_first) >= 4 and comp_first in q_low):
                return {"type": "open_ticker", "target": s["ticker"], "label": s["ticker"]}
        return None

    @staticmethod
    def _extract_interaction_text(data: Dict[str, Any]) -> str:
        if isinstance(data.get("output_text"), str) and data["output_text"].strip():
            return data["output_text"].strip()
        for bucket_key in ("steps", "outputs"):
            items = data.get(bucket_key)
            if not isinstance(items, list):
                continue
            texts: List[str] = []
            for item in reversed(items):
                if not isinstance(item, dict):
                    continue
                if bucket_key == "steps" and item.get("type") not in ("model_output", None):
                    continue
                if isinstance(item.get("text"), str) and item["text"].strip():
                    texts.append(item["text"].strip())
                content = item.get("content")
                if isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict) and part.get("type") in ("text", None) and part.get("text"):
                            texts.append(str(part["text"]).strip())
                if texts:
                    return "\n".join(texts).strip()
        return ""

    def _call_gemini_interactions(
        self,
        model_name: str,
        api_key: str,
        system_prompt: str,
        contents: List[Dict[str, Any]],
    ) -> Tuple[Optional[str], Optional[str]]:
        prompt_parts: List[str] = []
        for turn in contents[:-1]:
            role_lbl = "Assistant" if turn.get("role") == "model" else "User"
            txt = " ".join(p.get("text", "") for p in turn.get("parts", []) if isinstance(p, dict)).strip()
            if txt:
                prompt_parts.append(f"{role_lbl}: {txt}")
        latest_txt = " ".join(p.get("text", "") for p in contents[-1].get("parts", []) if isinstance(p, dict)).strip()
        full_input = f"{chr(10).join(prompt_parts)}\nUser: {latest_txt}".strip() if prompt_parts else latest_txt

        # Prefer official @google / google-genai SDK Interactions API if installed
        genai_mod = _get_google_genai()
        if genai_mod is not None:
            try:
                client = genai_mod.Client(api_key=api_key, http_options={"api_version": "v1beta", "headers": {"X-goog-api-key": api_key}})
                kwargs: Dict[str, Any] = {
                    "model": model_name,
                    "input": full_input,
                    "store": False,
                    "generation_config": {"temperature": 0.35, "max_output_tokens": 1024},
                }
                if system_prompt:
                    kwargs["system_instruction"] = system_prompt
                interaction = client.interactions.create(**kwargs)
                text = (getattr(interaction, "output_text", None) or "").strip()
                if text:
                    return text, None
            except Exception as exc:
                return None, f"SDK Interactions ({model_name}): {exc}"

        # REST Interactions API using X-goog-api-key header ONLY (no ?key= query string)
        payload: Dict[str, Any] = {
            "model": model_name,
            "input": full_input,
            "store": False,
            "generation_config": {"temperature": 0.35, "max_output_tokens": 1024},
        }
        if system_prompt:
            payload["system_instruction"] = system_prompt
        body_bytes = json.dumps(payload).encode("utf-8")

        for ep in (
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            "https://generativelanguage.googleapis.com/v1/interactions",
        ):
            req = urllib.request.Request(
                ep,
                data=body_bytes,
                headers={"Content-Type": "application/json", "X-goog-api-key": api_key},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    text = self._extract_interaction_text(data)
                    if text:
                        return text, None
            except urllib.error.HTTPError as exc:
                err_txt = ""
                try:
                    err_txt = exc.read().decode("utf-8", "ignore")[:180]
                except Exception:
                    pass
                last = f"HTTP {exc.code} on {ep} ({model_name}): {err_txt}"
                if exc.code in (400, 404):
                    continue
                return None, last
            except Exception as exc:
                return None, f"{ep} ({model_name}): {exc}"
        return None, f"Interactions unavailable for {model_name}"

    def _call_gemini_generate_content(
        self,
        model_name: str,
        api_key: str,
        system_prompt: str,
        contents: List[Dict[str, Any]],
        use_search_grounding: bool = False,
    ) -> Tuple[Optional[str], Optional[str]]:
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": 0.35, "maxOutputTokens": 1024},
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if use_search_grounding:
            payload["tools"] = [{"google_search": {}}]
        body_bytes = json.dumps(payload).encode("utf-8")

        # Strict X-goog-api-key header authentication (never ?key= URL parameter)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={"Content-Type": "application/json", "X-goog-api-key": api_key},
            method="POST",
        )
        timeout_sec = 5.0
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                parts = data["candidates"][0]["content"].get("parts", [])
                non_thought = [p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought")]
                text = "\n".join(t for t in non_thought if t).strip()
                if not text and parts:
                    text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")).strip()
                if text:
                    return text, None
                return None, f"Empty output from {model_name}"
        except urllib.error.HTTPError as exc:
            if use_search_grounding and exc.code == 400:
                print(f"[hf_assistant] Search grounding unsupported on {model_name}; retrying without tool.", flush=True)
                return self._call_gemini_generate_content(
                    model_name, api_key, system_prompt, contents, use_search_grounding=False
                )
            err_txt = ""
            try:
                err_txt = exc.read().decode("utf-8", "ignore")[:180]
            except Exception:
                pass
            if exc.code in (401, 403):
                print(f"[hf_assistant] Gemini auth error HTTP {exc.code} on {model_name}.", flush=True)
            elif exc.code == 429:
                print(f"[hf_assistant] Gemini quota/rate-limit HTTP 429 on {model_name}.", flush=True)
            else:
                print(f"[hf_assistant] Gemini HTTP {exc.code} on {model_name}: {err_txt}", flush=True)
            return None, f"HTTP {exc.code} on {model_name}: {err_txt}"
        except Exception as exc:
            print(f"[hf_assistant] Gemini request error on {model_name}: {exc}", flush=True)
            return None, f"{model_name}: {exc}"

    def _call_gemini_sdk(
        self,
        model_name: str,
        api_key: str,
        system_prompt: str,
        user_prompt: str,
        use_search_grounding: bool = False,
    ) -> Tuple[Optional[str], Optional[str]]:
        genai_mod = _get_google_genai()
        if genai_mod is None:
            return None, None
        try:
            from google.genai import types  # type: ignore

            client = genai_mod.Client(api_key=api_key)
            cfg_kwargs: Dict[str, Any] = {
                "temperature": 0.35,
                "max_output_tokens": 1024,
            }
            if system_prompt:
                cfg_kwargs["system_instruction"] = system_prompt
            if use_search_grounding:
                cfg_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
            resp = client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            txt = (getattr(resp, "text", None) or "").strip()
            if txt:
                return txt, None
            return None, f"Empty SDK output from {model_name}"
        except Exception as exc:
            msg = str(exc)
            if use_search_grounding and ("tool" in msg.lower() or "400" in msg):
                return self._call_gemini_sdk(model_name, api_key, system_prompt, user_prompt, use_search_grounding=False)
            print(f"[hf_assistant] Gemini SDK error on {model_name}: {msg[:180]}", flush=True)
            return None, f"SDK ({model_name}): {msg[:180]}"

    def _generate_gemini_api(
        self,
        messages: List[Dict[str, str]],
        use_search_grounding: bool = False,
    ) -> Tuple[Optional[str], Optional[str]]:
        api_key = self._get_gemini_api_key()
        if not api_key:
            return None, None
        system_prompt = "\n".join(m["content"] for m in messages if m["role"] == "system").strip()
        contents = []
        last_user_text = ""
        for m in messages:
            if m["role"] == "system":
                continue
            role = "model" if m["role"] == "assistant" else "user"
            if role == "user":
                last_user_text = m["content"]
            contents.append({"role": role, "parts": [{"text": m["content"]}]})

        primary_models = []
        for m_name in (self.gemini_model, DEFAULT_GEMINI_FALLBACK):
            if m_name and m_name not in primary_models:
                primary_models.append(m_name)
        primary_models = primary_models[:2]

        now_ts = time.time()
        last_err: Optional[str] = None
        for model_name in primary_models:
            if now_ts < self._model_cooldowns.get(model_name, 0.0):
                continue

            if len(contents) == 1 and last_user_text:
                sdk_txt, sdk_err = self._call_gemini_sdk(
                    model_name, api_key, system_prompt, last_user_text, use_search_grounding=use_search_grounding
                )
                if sdk_txt:
                    self._last_gemini_error = None
                    return sdk_txt, f"{model_name} · sdk"
                if sdk_err:
                    last_err = sdk_err
                    if any(k in sdk_err.lower() for k in ("429", "quota", "not found", "404", "timed out")):
                        self._model_cooldowns[model_name] = now_ts + 180.0
                        continue

            text, err = self._call_gemini_generate_content(
                model_name, api_key, system_prompt, contents, use_search_grounding=use_search_grounding
            )
            if text:
                self._last_gemini_error = None
                return text, model_name
            last_err = err
            if err and (
                "timed out" in err.lower() or "HTTP 429" in err or "HTTP 404" in err
            ):
                self._model_cooldowns[model_name] = now_ts + 180.0

        self._last_gemini_error = last_err
        return None, None

    def _generate_llama_cpp(self, messages: List[Dict[str, str]]) -> Optional[str]:
        if self._ensure_llama_server():
            payload = json.dumps(
                {
                    "messages": messages,
                    "max_tokens": 450,
                    "temperature": 0.35,
                    "top_p": 0.9,
                    "repeat_penalty": 1.15,
                }
            ).encode("utf-8")
            for attempt in range(10):
                try:
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{self._llama_server_port}/v1/chat/completions",
                        data=payload,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=90) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        text = data["choices"][0]["message"]["content"].strip()
                        if text:
                            self._load_error = None
                            return text
                        break
                except urllib.error.HTTPError as exc:
                    if exc.code == 503 and attempt < 9:
                        time.sleep(0.6)
                        continue
                    self._load_error = f"HTTP {exc.code}: {exc.reason}"
                    break
                except Exception as exc:
                    self._load_error = str(exc)
                    break

        if not self._ensure_llama_model():
            return None
        assert self._llama is not None
        try:
            with self._lock:
                resp = self._llama.create_chat_completion(
                    messages=messages,
                    max_tokens=320,
                    temperature=0.35,
                    top_p=0.9,
                    repeat_penalty=1.15,
                )
            text = resp["choices"][0]["message"]["content"].strip()
            return text if text else None
        except Exception as exc:
            self._load_error = str(exc)
            return None

    def _generate_hf_cloud(self, messages: List[Dict[str, str]]) -> Optional[str]:
        token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN")
        ic_cls, _, _ = _get_hf_hub()
        if not token or ic_cls is None:
            return None
        try:
            client = ic_cls(model=self.cloud_model, token=token)
            resp = client.chat_completion(messages=messages, max_tokens=420, temperature=0.35)
            return resp.choices[0].message.content.strip()
        except Exception as exc:
            print(f"[hf_assistant] Hugging Face Inference API error: {exc}", flush=True)
            return None

    def _get_usd_inr_cached(self) -> float:
        now = time.time()
        ts, val = self._fx_cache
        if (now - ts) < 600 and val > 0:
            return val
        try:
            req = urllib.request.Request(
                "https://query1.finance.yahoo.com/v8/finance/chart/USDINR=X?range=1d&interval=1d",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                fx = json.loads(resp.read().decode("utf-8"))
                meta_p = fx["chart"]["result"][0]["meta"].get("regularMarketPrice")
                if meta_p:
                    val = float(meta_p)
                    self._fx_cache = (now, val)
                    return val
        except Exception:
            pass
        return val

    @staticmethod
    def _signal_rating(s: Dict[str, Any]) -> Tuple[int, str]:
        day_p = float(s.get("daily_return_pct", 0.0))
        per_p = float(s.get("period_return_pct", 0.0))
        rsi = float(s.get("rsi_14", 50.0))
        sent = float(s.get("avg_sentiment", 0.0))
        trend_b = 12 if s.get("trend_signal") == "Bullish" else -12
        score = int(max(5, min(98, round(50 + day_p * 4 + per_p * 0.25 + trend_b + (sent * 22) + (5 if 45 <= rsi <= 68 else -4)))))
        if score >= 75:
            return score, "Strong Buy"
        if score >= 58:
            return score, "Buy"
        if score <= 24:
            return score, "Strong Sell"
        if score <= 42:
            return score, "Sell"
        return score, "Neutral"

    def _generate_custom_rag_answer(
        self,
        question: str,
        lang: str,
        is_market: bool,
        selected: List[Dict[str, Any]],
        overview_stocks: List[Dict[str, Any]],
        portfolio_context: Optional[Dict[str, Any]] = None,
        wants_portfolio: bool = False,
        action: Optional[Dict[str, str]] = None,
        sentiment_rows: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        q_low = question.lower()
        if any(w in q_low for w in ("gold", "thangam", "தங்கம்", "தங்க", "सोने", "सोना")):
            gold = next((s for s in overview_stocks if s.get("ticker") == "GC=F"), None)
            if gold:
                usd_oz = float(gold.get("close", 0.0))
                chg = float(gold.get("daily_return_pct", 0.0))
                usd_inr = self._get_usd_inr_cached()
                inr_24k_10g = (usd_oz / 31.1035) * 10.0 * usd_inr
                inr_22k_10g = inr_24k_10g * (22.0 / 24.0)
                if lang == "tamil":
                    return (
                        f"இன்றைய தங்கம் விலை: சர்வதேச சந்தையில் அவுன்ஸ் ஒன்றுக்கு ${usd_oz:,.2f} ({chg:+.2f}%). "
                        f"இந்திய மதிப்பில் 24K (10 கிராம்) சுமார் ₹{inr_24k_10g:,.0f} மற்றும் 22K (10 கிராம்) சுமார் ₹{inr_22k_10g:,.0f}."
                    )
                if lang == "tanglish":
                    return (
                        f"Innaiku gold rate global market la ${usd_oz:,.2f} per ounce ({chg:+.2f}%). "
                        f"India estimate 24K 10g ₹{inr_24k_10g:,.0f} matrum 22K 10g ₹{inr_22k_10g:,.0f} iruku."
                    )
                if lang == "hindi":
                    return (
                        f"आज सोने का भाव अंतरराष्ट्रीय बाजार में ${usd_oz:,.2f} प्रति औंस ({chg:+.2f}%) है। "
                        f"भारत में 24K (10 ग्राम) लगभग ₹{inr_24k_10g:,.0f} और 22K लगभग ₹{inr_22k_10g:,.0f} है।"
                    )
                return (
                    f"Today's live global gold rate is ${usd_oz:,.2f} per troy ounce ({chg:+.2f}%). "
                    f"In India, that converts to approximately ₹{inr_24k_10g:,.0f} per 10g for 24K and ₹{inr_22k_10g:,.0f} per 10g for 22K."
                )

        if any(w in q_low for w in ("silver", "velli", "வெள்ளி", "चांदी")):
            silver = next((s for s in overview_stocks if s.get("ticker") == "SI=F"), None)
            if silver:
                usd_oz = float(silver.get("close", 0.0))
                chg = float(silver.get("daily_return_pct", 0.0))
                usd_inr = self._get_usd_inr_cached()
                inr_kg = (usd_oz / 31.1035) * 1000.0 * usd_inr
                if lang == "tamil":
                    return f"இன்றைய வெள்ளி விலை: சர்வதேச சந்தையில் ${usd_oz:,.2f}/oz ({chg:+.2f}%), இந்தியாவில் 1 கிலோ சுமார் ₹{inr_kg:,.0f}."
                if lang == "tanglish":
                    return f"Innaiku silver rate ${usd_oz:,.2f} per ounce ({chg:+.2f}%), India la 1kg approx ₹{inr_kg:,.0f} iruku."
                return f"Today's live global silver rate is ${usd_oz:,.2f} per ounce ({chg:+.2f}%), approximately ₹{inr_kg:,.0f} per kg in India."

        if re.search(r"\b(stock\s+na\s+enna|what\s+is\s+(?:a\s+)?stock|stock\s+meaning|pangu\s+na\s+enna)\b", q_low):
            if lang == "tanglish":
                return "Stock na oru company oda chinna ownership share dhaan. Neenga oru company oda stock vaangina, antha company profit la ungalukum oru pangu kidaikum."
            if lang == "tamil":
                return "பங்கு (Stock) என்பது ஒரு நிறுவனத்தின் உரிமையில் ஒரு சிறிய பகுதியாகும். ஒரு நிறுவனத்தின் பங்கை வாங்கும்போது அதன் வளர்ச்சியில் நீங்களும் பங்குதாரர் ஆகிறீர்கள்."
            return "A stock represents a share of ownership in a company. When you buy a stock, you own a small piece of that company and participate in its growth."

        wants_buy_rec = bool(
            re.search(r"\b(vaangalam|vangalam|vaanga|vanga|invest|recommend|suggest|best\s+stock|top\s+stock|which\s+stock|enna\s+stock|ena\s+stock|amount|budget)\b", q_low)
        )
        if wants_buy_rec and overview_stocks:
            # Extract optional budget number (e.g. 5000, 10k, 1lakh)
            budget = None
            m_k = re.search(r"(\d+(?:\.\d+)?)\s*k\b", q_low)
            m_l = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lac)\b", q_low)
            m_n = re.search(r"(?:₹|\$|rs\.?\s*|inr\s*)?(\d[\d,]{2,}(?:\.\d+)?)", q_low)
            if m_l:
                budget = float(m_l.group(1)) * 100000.0
            elif m_k:
                budget = float(m_k.group(1)) * 1000.0
            elif m_n:
                budget = float(m_n.group(1).replace(",", ""))

            pool = list(overview_stocks)
            if any(w in q_low for w in ("india", "nse", "nifty", "inr", "rupee", "rupees")):
                pool = [s for s in pool if s.get("currency") == "INR"] or pool
            elif any(w in q_low for w in ("us", "usa", "nasdaq", "dollar", "usd")):
                pool = [s for s in pool if s.get("currency") == "USD"] or pool
            if budget and budget > 0:
                affordable = [s for s in pool if 0 < float(s.get("close", 0)) <= budget]
                if affordable:
                    pool = affordable

            ranked = sorted(
                pool,
                key=lambda s: (
                    (15 if s.get("trend_signal") == "Bullish" else -10)
                    + float(s.get("avg_sentiment", 0)) * 38
                    + float(s.get("period_return_pct", 0)) * 0.35
                    + (8 if 42 <= float(s.get("rsi_14", 50)) <= 66 else 0)
                ),
                reverse=True,
            )[:3]

            budget_note = f" (Budget ₹{budget:,.0f})" if budget and budget > 0 else ""
            if lang == "tanglish":
                hdr = f"**StockAI RAG Investment Picks{budget_note}:** Ippo trend, RSI & AI sentiment base panni intha strong stocks paarkalam:"
            elif lang == "tamil":
                hdr = f"**StockAI RAG முதலீட்டு பரிந்துரைகள்{budget_note}:** தற்போதைய போக்கு மற்றும் AI மதிப்பீட்டின் அடிப்படையில் சிறந்த பங்குகள்:"
            else:
                hdr = f"**StockAI RAG Top Picks{budget_note}:** Ranked by Bullish trend, RSI momentum & AI sentiment:"

            out_lines = [hdr]
            for s in ranked:
                cur = self._currency_symbol(s.get("currency", "INR"))
                px = float(s.get("close", 0))
                score, rating = self._signal_rating(s)
                qty_note = f" (~{int(budget // px)} shares)" if budget and px > 0 and budget >= px else ""
                if lang == "tanglish":
                    out_lines.append(
                        f"• **{s['ticker']} ({s['company_name']})** — {cur}{px:,.2f}{qty_note} ({s['daily_return_pct']:+.2f}% 1D, {s['period_return_pct']:+.1f}% 6M). "
                        f"Signal **{rating} ({score}/100)**, RSI {s['rsi_14']:.0f}, AI Sentiment {s['avg_sentiment']:+.2f}."
                    )
                elif lang == "tamil":
                    out_lines.append(
                        f"• **{s['ticker']} ({s['company_name']})** — {cur}{px:,.2f}{qty_note} ({s['daily_return_pct']:+.2f}% 1 நாள்). "
                        f"மதிப்பீடு **{rating} ({score}/100)**, RSI {s['rsi_14']:.0f}."
                    )
                else:
                    out_lines.append(
                        f"• **{s['ticker']} ({s['company_name']})** — {cur}{px:,.2f}{qty_note} ({s['daily_return_pct']:+.2f}% 1D, {s['period_return_pct']:+.1f}% 6M). "
                        f"Signal **{rating} ({score}/100)**, RSI {s['rsi_14']:.0f}, AI Sentiment {s['avg_sentiment']:+.2f}."
                    )
            return "\n".join(out_lines)

        if wants_portfolio and portfolio_context:
            pf = portfolio_context.get("portfolio") or {}
            wl = portfolio_context.get("watchlist") or []
            pf_sum = pf.get("summary") or {}
            holdings = pf.get("holdings") or []
            cnt = int(pf_sum.get("holdings_count", 0))
            inv = float(pf_sum.get("total_invested", 0))
            cur_v = float(pf_sum.get("current_value", 0))
            pnl = float(pf_sum.get("total_pnl", 0))
            pnl_p = float(pf_sum.get("total_pnl_pct", 0))
            if lang == "tanglish":
                msg = f"**Un Portfolio Summary:** {cnt} holdings, Invested ₹{inv:,.0f}, Current Value ₹{cur_v:,.0f}, Overall P&L ₹{pnl:+,.0f} ({pnl_p:+.2f}%). Watchlist la {len(wl)} stocks iruku."
            elif lang == "tamil":
                msg = f"**உங்கள் போர்ட்ஃபோலியோ:** {cnt} பங்குகள், முதலீடு ₹{inv:,.0f}, தற்போதைய மதிப்பு ₹{cur_v:,.0f}, மொத்த லாபம்/நஷ்டம் ₹{pnl:+,.0f} ({pnl_p:+.2f}%)."
            else:
                msg = f"**Your Portfolio Summary:** {cnt} holdings, Invested ₹{inv:,.2f}, Current Value ₹{cur_v:,.2f}, Total P&L ₹{pnl:+,.2f} ({pnl_p:+.2f}%), with {len(wl)} watched stocks."
            if holdings:
                top_h = ", ".join(f"{h['ticker']} ({h['pnl_pct']:+.1f}%)" for h in holdings[:4])
                msg += f"\nTop Holdings: {top_h}."
            return msg

        if not is_market:
            if lang == "tamil":
                return "நேரலை இணையத் தகவல் தற்போது கிடைக்கவில்லை. சற்று நேரத்தில் மீண்டும் முயற்சிக்கவும்."
            if lang == "hindi":
                return "लाइव जानकारी अभी उपलब्ध नहीं है। कृपया थोड़ी देर बाद फिर से प्रयास करें।"
            if lang == "tanglish":
                return "Live real-time web data ippo kidaikala. Stock, Portfolio, Gold/Silver pathi kelunga, udane solren!"
            return "Live web data is temporarily unavailable. Ask me about any stock, portfolio P&L, or live market trends for an instant answer."

        sent_by_t: Dict[str, str] = {}
        for row in sentiment_rows or []:
            if row["ticker"] not in sent_by_t and row.get("headline"):
                sent_by_t[row["ticker"]] = row["headline"]

        bull_cnt = sum(1 for s in overview_stocks if s["trend_signal"] == "Bullish")
        prefix = f"Opened {action['label']}. " if action else ""
        if lang == "tanglish":
            header = f"{prefix}**StockAI RAG Pulse:** {bull_cnt}/{len(overview_stocks)} assets bullish trend la iruku."
        elif lang == "tamil":
            header = f"{prefix}**StockAI RAG சந்தை நிலவரம்:** {bull_cnt}/{len(overview_stocks)} பங்குகள் ஏற்றப் போக்கில் (Bullish) உள்ளன."
        else:
            header = f"{prefix}**StockAI RAG Pulse:** {bull_cnt}/{len(overview_stocks)} tracked assets are in a Bullish trend."

        lines = [header]
        for s in selected[:3]:
            cur = self._currency_symbol(s.get("currency", "INR"))
            score, rating = self._signal_rating(s)
            hl = sent_by_t.get(s["ticker"], "")
            if lang == "tanglish":
                line = (
                    f"• **{s['ticker']} ({s['company_name']})** — Price **{cur}{s['close']:,.2f}** "
                    f"(1D {s['daily_return_pct']:+.2f}%, 6M {s['period_return_pct']:+.1f}%). "
                    f"Rating **{rating} ({score}/100)**, Trend **{s['trend_signal']}**, RSI **{s['rsi_14']:.0f}**, "
                    f"AI Sentiment **{s['avg_sentiment']:+.2f}**."
                )
            elif lang == "tamil":
                trend_ta = "ஏற்றம் (Bullish)" if s["trend_signal"] == "Bullish" else "இறக்கம் (Bearish)"
                line = (
                    f"• **{s['ticker']} ({s['company_name']})** — விலை **{cur}{s['close']:,.2f}** "
                    f"(1 நாள் {s['daily_return_pct']:+.2f}%, 6 மாதம் {s['period_return_pct']:+.1f}%). "
                    f"மதிப்பீடு **{rating} ({score}/100)**, போக்கு **{trend_ta}**, RSI **{s['rsi_14']:.0f}**."
                )
            else:
                line = (
                    f"• **{s['ticker']} ({s['company_name']})** — Price **{cur}{s['close']:,.2f}** "
                    f"({s['daily_return_pct']:+.2f}% 1D, {s['period_return_pct']:+.1f}% 6M). "
                    f"Signal **{rating} ({score}/100)**, Trend **{s['trend_signal']}**, RSI {s['rsi_14']:.0f}, "
                    f"MACD {s.get('macd', 0.0):+.2f}, P/E {s['pe_ratio']:.1f}x, AI Sentiment **{s['avg_sentiment']:+.2f}**."
                )
            if hl:
                line += f" News: {hl}"
            lines.append(line)
        return "\n".join(lines)

    def _generate_fallback(
        self,
        question: str,
        lang: str,
        is_market: bool,
        selected: List[Dict[str, Any]],
        overview_stocks: List[Dict[str, Any]],
    ) -> str:
        return self._generate_custom_rag_answer(
            question=question,
            lang=lang,
            is_market=is_market,
            selected=selected,
            overview_stocks=overview_stocks,
        )

    def ask(
        self,
        question: str,
        overview_stocks: List[Dict[str, Any]],
        sentiment_rows: List[Dict[str, Any]],
        focus_ticker: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
        portfolio_context: Optional[Dict[str, Any]] = None,
        voice_mode: bool = False,
    ) -> Dict[str, Any]:
        action = self._detect_voice_action(question, overview_stocks)
        cache_key = None
        if not history and not portfolio_context and not action:
            cache_key = f"{question.strip().lower()}::{focus_ticker or ''}::{voice_mode}::{self._get_gemini_api_key()[:8]}"
            cached = self._response_cache.get(cache_key)
            if cached is not None:
                return dict(cached)

        lang = self.detect_language(question)
        q_low = question.lower()
        wants_portfolio = bool(portfolio_context and any(
            w in q_low for w in ("portfolio", "holding", "holdings", "watchlist", "alert", "p&l", "pnl", "my stocks")
        ))
        is_market = self.is_market_question(question, overview_stocks) or wants_portfolio

        selected: List[Dict[str, Any]] = []
        context_text: Optional[str] = None
        if is_market:
            selected, context_text = self._select_relevant_stocks(
                question=question,
                focus_ticker=focus_ticker,
                overview_stocks=overview_stocks,
                sentiment_rows=sentiment_rows,
            )

        if wants_portfolio and portfolio_context:
            pf = portfolio_context.get("portfolio") or {}
            wl = portfolio_context.get("watchlist") or []
            pf_sum = pf.get("summary") or {}
            holdings = pf.get("holdings") or []
            pf_lines = [
                f"User Portfolio Summary: Invested ₹{pf_sum.get('total_invested', 0):,.2f}, "
                f"Current ₹{pf_sum.get('current_value', 0):,.2f}, Total P&L ₹{pf_sum.get('total_pnl', 0):+,.2f} "
                f"({pf_sum.get('total_pnl_pct', 0):+.2f}%), Holdings {pf_sum.get('holdings_count', 0)}.",
            ]
            if holdings:
                pf_lines.append("Holdings: " + "; ".join(
                    f"{h['ticker']} qty {h['quantity']} avg {h['buy_price']} curr {h['current_price']} pnl {h['pnl']:+.0f} ({h['pnl_pct']:+.1f}%)"
                    for h in holdings[:6]
                ))
            if wl:
                pf_lines.append("Watchlist: " + "; ".join(
                    f"{w['ticker']} @ {w['close']} (target {w.get('target_price') or 'none'})"
                    for w in wl[:6]
                ))
            extra_pf = "\n".join(pf_lines)
            context_text = f"{context_text}\n\n{extra_pf}" if context_text else extra_pf
            is_market = True

        if action:
            nav_note = f"UI Navigation Action Triggered: {action['type']} -> {action['label']}. Confirm concisely that you opened {action['label']}."
            context_text = f"{context_text}\n{nav_note}" if context_text else nav_note
            is_market = True

        messages = self._build_messages(
            question=question,
            lang=lang,
            is_market=is_market,
            context_text=context_text,
            history=history,
            voice_mode=voice_mode,
        )

        is_edu_or_metal = (
            bool(re.search(r"\b(stock\s+na\s+enna|what\s+is\s+(?:a\s+)?stock|stock\s+meaning|pangu\s+na\s+enna)\b", q_low))
            or bool(re.search(r"\b(vaangalam|vangalam|vaanga|vanga|invest|recommend|suggest|best\s+stock|top\s+stock|which\s+stock|enna\s+stock|ena\s+stock|amount|budget)\b", q_low))
            or any(w in q_low for w in ("gold", "thangam", "தங்கம்", "silver", "velli", "வெள்ளி"))
        )

        # Fast Path (<5ms): Project-aware Custom Stock RAG for stocks, portfolio, compare, actions, & metals
        if is_market or wants_portfolio or action or is_edu_or_metal:
            answer = self._generate_custom_rag_answer(
                question=question,
                lang=lang,
                is_market=is_market,
                selected=selected,
                overview_stocks=overview_stocks,
                portfolio_context=portfolio_context,
                wants_portfolio=wants_portfolio,
                action=action,
                sentiment_rows=sentiment_rows,
            )
            engine = "StockAI Custom RAG"
        else:
            needs_live_search = bool(
                re.search(r"\b(?:today|today's|live|current|rate|rates|latest|now|news|weather|price|petrol|diesel|score|ippo)\b", q_low)
                or any(t in question for t in ("இன்று", "விலை", "आज", "भाव"))
            )
            answer, gemini_used = self._generate_gemini_api(messages, use_search_grounding=needs_live_search)
            engine = f"google-gemini ({gemini_used or self.gemini_model})"

            if not answer:
                cloud_ans = self._generate_hf_cloud(messages)
                if cloud_ans:
                    answer = cloud_ans
                    engine = f"huggingface-cloud ({self.cloud_model})"

            if not answer:
                answer = self._generate_custom_rag_answer(
                    question=question,
                    lang=lang,
                    is_market=is_market,
                    selected=selected,
                    overview_stocks=overview_stocks,
                    portfolio_context=portfolio_context,
                    wants_portfolio=wants_portfolio,
                    action=action,
                    sentiment_rows=sentiment_rows,
                )
                engine = "StockAI Custom RAG"

        if voice_mode and answer:
            answer = re.sub(r"[*`#]+", "", answer).replace("• ", "").strip()

        result = {
            "question": question,
            "language_detected": lang,
            "mode": "market-grounded" if is_market else "general-assistant",
            "answer": answer,
            "engine": engine,
            "referenced_tickers": [s["ticker"] for s in selected],
            "action": action,
            "disclaimer": DISCLAIMER if (is_market and not action) else "",
        }
        if cache_key and not engine.startswith("quantitative"):
            if len(self._response_cache) >= 64:
                self._response_cache.pop(next(iter(self._response_cache)))
            self._response_cache[cache_key] = dict(result)
        return result


def download_models() -> None:
    """Downloads Google Gemma-3-4B-it GGUF + ProsusAI/finbert locally."""
    from transformers import AutoModelForSequenceClassification, AutoTokenizer  # type: ignore

    _, dl_fn, _ = _get_hf_hub()
    if dl_fn is not None:
        print(f"[hf_assistant] Caching Google Gemma 3 4B GGUF: {DEFAULT_GGUF_REPO}/{DEFAULT_GGUF_FILE}")
        dl_fn(repo_id=DEFAULT_GGUF_REPO, filename=DEFAULT_GGUF_FILE)

    print(f"[hf_assistant] Caching FinBERT: {DEFAULT_FINBERT_MODEL}")
    AutoTokenizer.from_pretrained(DEFAULT_FINBERT_MODEL)
    AutoModelForSequenceClassification.from_pretrained(DEFAULT_FINBERT_MODEL)
    print("[hf_assistant] Hugging Face Gemma 3 4B & FinBERT ready!")


if __name__ == "__main__":
    download_models()
