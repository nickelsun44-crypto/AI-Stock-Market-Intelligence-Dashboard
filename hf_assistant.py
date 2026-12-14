"""
Hugging Face Large LLM AI Assistant (General + Multi-Market Intelligence)
=========================================================================
Supports general Q&A, complex reasoning, coding, Power BI/SQL help, AND
grounded analysis across 162 assets (India Top 50, US Top 100, Gold/Silver/Copper)
in English, Tamil (தமிழ்), and Tanglish.

Execution Tiers:
  1. Local Large LLM (llama-cpp-python + Qwen/Qwen2.5-3B-Instruct-GGUF Q4_K_M)
  2. Local Transformers Fallback (Qwen/Qwen2.5-0.5B-Instruct)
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
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from llama_cpp import Llama  # type: ignore
except ImportError:
    Llama = None

try:
    from huggingface_hub import InferenceClient, hf_hub_download, list_repo_files  # type: ignore
except ImportError:
    InferenceClient = None
    hf_hub_download = None
    list_repo_files = None

try:
    import torch  # type: ignore
    from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore
except ImportError:
    torch = None
    AutoModelForCausalLM = None
    AutoTokenizer = None


DEFAULT_GGUF_REPO = os.getenv("HF_GGUF_REPO", "Qwen/Qwen2.5-3B-Instruct-GGUF")
DEFAULT_GGUF_FILE = os.getenv("HF_GGUF_FILE", "qwen2.5-3b-instruct-q4_k_m.gguf")
DEFAULT_CHAT_MODEL = os.getenv("HF_CHAT_MODEL", "Qwen/Qwen2.5-0.5B-Instruct")
DEFAULT_CLOUD_MODEL = os.getenv("HF_CLOUD_MODEL", "Qwen/Qwen2.5-72B-Instruct")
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
    "epdi", "eppadi", "iruku", "irukku", "iruka", "enna", "nalla", "sollu", "sollunga",
    "sollanum", "pannu", "panni", "panlam", "pannalam", "vaangalama", "vangalama",
    "venum", "mudiyuma", "mudiyala", "evlo", "evalo", "inga", "atha", "intha",
    "pathu", "pathi", "aprom", "appadi", "theriyuma", "nan", "naan", "enaku",
    "enakku", "oda", "la", "ku", "mattum", "ella", "kuda", "romba", "konjam",
    "paru", "parunga", "kelu", "kelunga", "thambi", "anna", "machan", "bro",
}

MARKET_KEYWORDS = {
    "stock", "stocks", "share", "shares", "nifty", "sensex", "nse", "bse", "nasdaq",
    "s&p", "us", "usa", "india", "market", "rsi", "sma", "macd", "bollinger", "pe",
    "p/e", "eps", "margin", "revenue", "dividend", "volume", "spike", "bullish",
    "bearish", "sentiment", "news", "buy", "sell", "hold", "target", "support",
    "resistance", "portfolio", "watchlist", "gold", "silver", "copper", "oil",
    "crude", "gas", "bitcoin", "btc", "eth", "crypto", "metal", "etf", "invest",
    "trading", "price", "chart", "valuation", "cap", "sector", "bank", "pharma",
}


GENERIC_COMPANY_WORDS = {
    "corp", "corporation", "limited", "company", "group", "india", "indian",
    "global", "holdings", "services", "technologies", "industries", "systems",
    "products", "enterprises", "international", "american", "southern", "general",
    "digital", "capital", "financial", "futures", "comex", "nymex", "nippon",
    "bharat", "tata", "bajaj", "adani", "hdfc", "icici", "sbi", "axis", "kotak",
}


class HuggingFaceStockAssistant:
    """Thread-safe general & financial AI assistant powered by Hugging Face LLMs."""

    def __init__(self) -> None:
        self.gguf_repo = DEFAULT_GGUF_REPO
        self.gguf_file = DEFAULT_GGUF_FILE
        self.chat_model = DEFAULT_CHAT_MODEL
        self.cloud_model = DEFAULT_CLOUD_MODEL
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
        self._response_cache: Dict[str, Dict[str, Any]] = {}

    def warmup(self) -> None:
        """Pre-loads the local GGUF server in background so first query has zero cold-start."""
        self._ensure_llama_server()

    def status(self) -> Dict[str, Any]:
        hf_token_present = bool(os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN"))
        gguf_cached = self._find_cached_gguf() is not None
        server_exe = self._find_llama_server_exe() is not None
        return {
            "app_name": "Stock AI Analysis",
            "primary_llm": f"{self.gguf_repo} ({self.gguf_file})",
            "fallback_llm": self.chat_model,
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
        if self._llama_server_attempted or os.getenv("HF_DISABLE_LOCAL", "0") == "1":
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

            # Check if an instance is already listening on the port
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
                        "-c", "1536",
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
                for _ in range(50):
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

    def _find_cached_gguf(self) -> Optional[str]:
        if hf_hub_download is None:
            return None
        # Check exact file locally first without network
        try:
            return hf_hub_download(
                repo_id=self.gguf_repo,
                filename=self.gguf_file,
                local_files_only=True,
            )
        except Exception:
            pass
        # Check Hugging Face cache directory for any matching q4_k_m gguf in repo
        cache_dir = Path.home() / ".cache" / "huggingface" / "hub"
        repo_dir = cache_dir / f"models--{self.gguf_repo.replace('/', '--')}"
        if repo_dir.exists():
            for p in repo_dir.rglob("*.gguf"):
                if "q4" in p.name.lower() or p.name == self.gguf_file:
                    return str(p)
        return None

    def _ensure_llama_model(self) -> bool:
        if self._llama is not None:
            return True
        if self._llama_attempted:
            return False
        if Llama is None or os.getenv("HF_DISABLE_LOCAL", "0") == "1":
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
                if not model_path and hf_hub_download is not None and os.getenv("HF_LOCAL_FILES_ONLY", "0") != "1":
                    fname = self.gguf_file
                    if list_repo_files is not None:
                        files = list_repo_files(self.gguf_repo)
                        fname = next((f for f in files if "q4_k_m" in f.lower()), self.gguf_file)
                    model_path = hf_hub_download(repo_id=self.gguf_repo, filename=fname)

                if not model_path:
                    self._load_error = "GGUF model not found locally"
                    return False

                threads = max(4, (os.cpu_count() or 8) - 2)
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

    def _ensure_transformers_model(self) -> bool:
        if self._model is not None and self._tokenizer is not None:
            return True
        if self._tf_attempted:
            return False
        if AutoModelForCausalLM is None or AutoTokenizer is None or torch is None:
            self._tf_attempted = True
            return False
        if os.getenv("HF_DISABLE_LOCAL", "0") == "1":
            self._tf_attempted = True
            return False

        with self._lock:
            if self._model is not None and self._tokenizer is not None:
                return True
            if self._tf_attempted:
                return False
            self._tf_attempted = True
            try:
                try:
                    self._tokenizer = AutoTokenizer.from_pretrained(self.chat_model, local_files_only=True)
                    self._model = AutoModelForCausalLM.from_pretrained(
                        self.chat_model,
                        dtype=torch.float32,
                        low_cpu_mem_usage=True,
                        local_files_only=True,
                    )
                except Exception:
                    if os.getenv("HF_LOCAL_FILES_ONLY", "0") == "1":
                        raise
                    self._tokenizer = AutoTokenizer.from_pretrained(self.chat_model)
                    self._model = AutoModelForCausalLM.from_pretrained(
                        self.chat_model,
                        dtype=torch.float32,
                        low_cpu_mem_usage=True,
                    )
                self._model.eval()
                return True
            except Exception as exc:
                self._load_error = str(exc)
                self._tokenizer = None
                self._model = None
                return False

    @staticmethod
    def _currency_symbol(currency: str) -> str:
        return "₹" if currency.upper() == "INR" else "$"

    @staticmethod
    def detect_language(question: str) -> str:
        if re.search(r"[\u0B80-\u0BFF]", question):
            return "tamil"
        tokens = set(re.findall(r"[a-zA-Z]+", question.lower()))
        if len(tokens & TANGLISH_MARKERS) >= 1:
            return "tanglish"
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
        if tokens & MARKET_KEYWORDS:
            return True
        for s in overview_stocks:
            if cls._matches_asset(question, q_lower, raw_tokens, tokens, s):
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
            if any(k in q_lower for k in ("gold", "silver", "copper", "commodity", "commodities", "metal", "oil", "crude")):
                matched = [s for s in overview_stocks if s.get("market_group") == "Commodities & Metals"]
                if "gold" in tokens:
                    matched = [s for s in matched if "gold" in s["company_name"].lower()] or matched
                elif "silver" in tokens:
                    matched = [s for s in matched if "silver" in s["company_name"].lower()] or matched
                elif "copper" in tokens:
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
            elif focus_ticker:
                matched = [s for s in overview_stocks if s["ticker"].upper() == focus_ticker.upper()]

        if not matched:
            matched = overview_stocks[:5]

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
    ) -> List[Dict[str, str]]:
        if lang == "tamil":
            lang_rule = (
                "Do NOT repeat the question or loop phrases. Reply concisely in clear, natural Tamil (தமிழ்) with bullet points, "
                "keeping ticker symbols and numbers exact (e.g., 'தங்கம் (GC=F): $2,918.69, 6M +15.1%, RSI 62.3')."
            )
        elif lang == "tanglish":
            lang_rule = (
                "Do NOT repeat the question. Reply naturally in conversational Tanglish (Tamil words in English letters + simple English terms), "
                "for example: 'RELIANCE.NS ippo ₹1,398.00 la trade aaguthu. Short-term trend bearish ah iruku (SMA20 < SMA50), "
                "aana P/E 25.8x and 6M return +11% steady ah iruku.'"
            )
        else:
            lang_rule = "Respond in clear, structured English (or match the user's requested language)."

        if is_market and context_text:
            system_prompt = (
                "You are Stock AI Analysis Assistant, an intelligent, versatile AI powered by Hugging Face. "
                "You can answer both financial/market analysis questions and general knowledge, coding, or reasoning questions. "
                "For this market question, ground your analysis in the exact numbers from the provided Market Data Context "
                "(prices in ₹ for .NS stocks and $ for US/commodities, SMA, RSI, MACD, Support/Resistance, P/E, and sentiment). "
                + lang_rule
            )
            user_content = f"Market Data Context:\n{context_text}\n\nUser Question: {question}"
        else:
            system_prompt = (
                "You are Stock AI Analysis Assistant, a smart, helpful general-purpose & financial AI powered by Hugging Face. "
                "You answer ANY question accurately — general knowledge, technology, coding, math, Power BI/SQL, business, or finance — "
                "without forcing stock data when the user asks a non-stock question. Think carefully for complex tasks. "
                + lang_rule
            )
            user_content = question

        messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            for h in history[-4:]:
                role = h.get("role")
                content = str(h.get("content", "")).strip()
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content[:600]})
        messages.append({"role": "user", "content": user_content})
        return messages

    def _generate_llama_cpp(self, messages: List[Dict[str, str]]) -> Optional[str]:
        if self._ensure_llama_server():
            try:
                payload = json.dumps(
                    {
                        "messages": messages,
                        "max_tokens": 240,
                        "temperature": 0.4,
                        "top_p": 0.9,
                        "repeat_penalty": 1.18,
                    }
                ).encode("utf-8")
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
                        return text
            except Exception as exc:
                self._load_error = str(exc)

        if not self._ensure_llama_model():
            return None
        assert self._llama is not None
        try:
            with self._lock:
                resp = self._llama.create_chat_completion(
                    messages=messages,
                    max_tokens=480,
                    temperature=0.3,
                    top_p=0.9,
                )
            text = resp["choices"][0]["message"]["content"].strip()
            return text if text else None
        except Exception as exc:
            self._load_error = str(exc)
            return None

    def _generate_transformers(self, messages: List[Dict[str, str]]) -> Optional[str]:
        if not self._ensure_transformers_model():
            return None
        assert self._tokenizer is not None and self._model is not None and torch is not None
        try:
            prompt_text = self._tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = self._tokenizer(prompt_text, return_tensors="pt")
            with torch.no_grad():
                output_ids = self._model.generate(
                    **inputs,
                    max_new_tokens=360,
                    do_sample=False,
                    pad_token_id=self._tokenizer.eos_token_id,
                )
            gen_ids = output_ids[0][inputs["input_ids"].shape[1]:]
            answer = self._tokenizer.decode(gen_ids, skip_special_tokens=True).strip()
            return answer if answer else None
        except Exception as exc:
            self._load_error = str(exc)
            return None

    def _generate_hf_cloud(self, messages: List[Dict[str, str]]) -> Optional[str]:
        token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN")
        if not token or InferenceClient is None:
            return None
        try:
            client = InferenceClient(model=self.cloud_model, token=token)
            resp = client.chat_completion(messages=messages, max_tokens=480, temperature=0.3)
            return resp.choices[0].message.content.strip()
        except Exception:
            return None

    def _generate_fallback(
        self,
        question: str,
        lang: str,
        is_market: bool,
        selected: List[Dict[str, Any]],
        overview_stocks: List[Dict[str, Any]],
    ) -> str:
        if not is_market:
            if lang == "tanglish":
                return (
                    f"Neenga ketta kelvi: \"{question}\" — Ippo cloud/light mode run aaguthu (local 3B LLM load aagala). "
                    "Full general & complex tasks (coding, Tamil/Tanglish chat, reasoning) run panna local server la Qwen2.5-3B model load aagum, "
                    "illana Render la HF_TOKEN add pannunga!"
                )
            if lang == "tamil":
                return (
                    f"உங்கள் கேள்வி: \"{question}\" — தற்போது லைட் மோட் இயங்குகிறது. "
                    "முழுமையான பொது மற்றும் சிக்கலான கேள்விகளுக்கு Hugging Face Qwen2.5-3B அல்லது HF_TOKEN தேவை."
                )
            return (
                f"Cloud lightweight mode is active (no local GGUF or HF_TOKEN configured). "
                "I can still analyze all 162 India Top 50, US Top 100, and Gold/Silver/Copper assets — "
                "for full general-purpose reasoning, run locally with Qwen2.5-3B-Instruct or set HF_TOKEN on Render."
            )

        bull_cnt = sum(1 for s in overview_stocks if s["trend_signal"] == "Bullish")
        header = (
            f"**Global Market Pulse:** {bull_cnt}/{len(overview_stocks)} assets bullish trend la iruku."
            if lang == "tanglish"
            else f"**Global Market Pulse:** {bull_cnt}/{len(overview_stocks)} tracked assets are in a Bullish trend."
        )
        lines = [header]
        for s in selected[:3]:
            cur = self._currency_symbol(s.get("currency", "INR"))
            if lang == "tanglish":
                lines.append(
                    f"• **{s['ticker']} ({s['company_name']})** — Ippo price **{cur}{s['close']:,.2f}** "
                    f"(1D {s['daily_return_pct']:+.2f}%, 6M {s['period_return_pct']:+.1f}%). "
                    f"Trend **{s['trend_signal']}**, RSI **{s['rsi_14']:.1f}**, MACD **{s.get('macd', 0.0):+.2f}**, "
                    f"AI News Sentiment **{s['avg_sentiment']:+.2f}**."
                )
            else:
                lines.append(
                    f"• **{s['ticker']} ({s['company_name']})** — Price **{cur}{s['close']:,.2f}** "
                    f"({s['daily_return_pct']:+.2f}% 1D, {s['period_return_pct']:+.1f}% 6M). "
                    f"Trend **{s['trend_signal']}**, RSI {s['rsi_14']:.1f}, MACD {s.get('macd', 0.0):+.2f}, "
                    f"P/E {s['pe_ratio']:.1f}x, AI Sentiment **{s['avg_sentiment']:+.2f}**."
                )
        return "\n".join(lines)

    def ask(
        self,
        question: str,
        overview_stocks: List[Dict[str, Any]],
        sentiment_rows: List[Dict[str, Any]],
        focus_ticker: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
    ) -> Dict[str, Any]:
        cache_key = None
        if not history:
            cache_key = f"{question.strip().lower()}::{focus_ticker or ''}"
            cached = self._response_cache.get(cache_key)
            if cached is not None:
                return dict(cached)

        lang = self.detect_language(question)
        is_market = self.is_market_question(question, overview_stocks)

        selected: List[Dict[str, Any]] = []
        context_text: Optional[str] = None
        if is_market:
            selected, context_text = self._select_relevant_stocks(
                question=question,
                focus_ticker=focus_ticker,
                overview_stocks=overview_stocks,
                sentiment_rows=sentiment_rows,
            )

        messages = self._build_messages(
            question=question,
            lang=lang,
            is_market=is_market,
            context_text=context_text,
            history=history,
        )

        engine = f"huggingface-3b ({self.gguf_repo})"
        answer = self._generate_llama_cpp(messages)

        if not answer:
            tf_ans = self._generate_transformers(messages)
            if tf_ans:
                answer = tf_ans
                engine = f"huggingface-local ({self.chat_model})"

        if not answer:
            cloud_ans = self._generate_hf_cloud(messages)
            if cloud_ans:
                answer = cloud_ans
                engine = f"huggingface-cloud ({self.cloud_model})"

        if not answer:
            answer = self._generate_fallback(question, lang, is_market, selected, overview_stocks)
            engine = "quantitative-rag-fallback"

        result = {
            "question": question,
            "language_detected": lang,
            "mode": "market-grounded" if is_market else "general-assistant",
            "answer": answer,
            "engine": engine,
            "referenced_tickers": [s["ticker"] for s in selected],
            "disclaimer": DISCLAIMER if is_market else "",
        }
        if cache_key and not engine.startswith("quantitative"):
            if len(self._response_cache) >= 64:
                self._response_cache.pop(next(iter(self._response_cache)))
            self._response_cache[cache_key] = dict(result)
        return result


def download_models() -> None:
    """Downloads Qwen2.5-3B-Instruct-GGUF + ProsusAI/finbert locally."""
    from transformers import AutoModelForSequenceClassification  # type: ignore

    if list_repo_files is not None and hf_hub_download is not None:
        files = list_repo_files(DEFAULT_GGUF_REPO)
        target = next((f for f in files if "q4_k_m" in f.lower()), DEFAULT_GGUF_FILE)
        print(f"[hf_assistant] Caching GGUF LLM: {DEFAULT_GGUF_REPO}/{target}")
        hf_hub_download(repo_id=DEFAULT_GGUF_REPO, filename=target)

    print(f"[hf_assistant] Caching FinBERT: {DEFAULT_FINBERT_MODEL}")
    AutoTokenizer.from_pretrained(DEFAULT_FINBERT_MODEL)
    AutoModelForSequenceClassification.from_pretrained(DEFAULT_FINBERT_MODEL)
    print("[hf_assistant] Hugging Face models ready!")


if __name__ == "__main__":
    download_models()
