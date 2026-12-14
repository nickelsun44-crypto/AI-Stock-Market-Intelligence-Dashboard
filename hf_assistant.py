"""
Hugging Face AI Stock Assistant (India Top 50 NIFTY Grounded Intelligence)
==========================================================================
Provides conversational stock analysis grounded directly in the Top 50 Indian
Market (NIFTY 50) dataset (`stock_market_data.csv` & `stock_ai_sentiment.csv`).

Execution Tiers:
  1. Local Hugging Face LLM (`transformers` + `Qwen/Qwen2.5-0.5B-Instruct`)
  2. Hugging Face Inference API (`huggingface_hub.InferenceClient` via `HF_TOKEN`)
  3. Deterministic Data-Grounded Quantitative Fallback (always available, low RAM)
"""

from __future__ import annotations

import os
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

try:
    import torch  # type: ignore
    from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore
except ImportError:
    torch = None
    AutoModelForCausalLM = None
    AutoTokenizer = None

try:
    from huggingface_hub import InferenceClient  # type: ignore
except ImportError:
    InferenceClient = None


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
    "oil": "Energy & Oil-to-Chemicals",
    "gas": "Energy & Oil-to-Chemicals",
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
    "oil": "Energy Commodities",
    "crude": "Energy Commodities",
    "gas": "Energy Commodities",
    "crypto": "Digital Assets",
    "bitcoin": "Digital Assets",
    "btc": "Digital Assets",
    "eth": "Digital Assets",
    "semiconductor": "Technology",
    "chips": "Technology",
    "ai": "Technology",
}


class HuggingFaceStockAssistant:
    """Thread-safe grounded AI assistant powered by Hugging Face models."""

    def __init__(self, model_id: str = DEFAULT_CHAT_MODEL) -> None:
        self.model_id = model_id
        self._lock = threading.Lock()
        self._tokenizer = None
        self._model = None
        self._load_attempted = False
        self._load_error: Optional[str] = None

    def status(self) -> Dict[str, Any]:
        hf_token_present = bool(os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN"))
        transformers_installed = AutoModelForCausalLM is not None and torch is not None
        loaded = self._model is not None and self._tokenizer is not None
        return {
            "chat_model": self.model_id,
            "sentiment_model": DEFAULT_FINBERT_MODEL,
            "transformers_installed": transformers_installed,
            "local_model_loaded": loaded,
            "hf_token_configured": hf_token_present,
            "load_error": self._load_error,
        }

    def _ensure_local_model(self) -> bool:
        if self._model is not None and self._tokenizer is not None:
            return True
        if self._load_attempted:
            return False
        if AutoModelForCausalLM is None or AutoTokenizer is None or torch is None:
            self._load_error = "transformers/torch not installed"
            self._load_attempted = True
            return False
        if os.getenv("HF_DISABLE_LOCAL", "0") == "1":
            self._load_error = "local model disabled via HF_DISABLE_LOCAL=1"
            self._load_attempted = True
            return False

        with self._lock:
            if self._model is not None and self._tokenizer is not None:
                return True
            if self._load_attempted:
                return False
            self._load_attempted = True
            try:
                try:
                    self._tokenizer = AutoTokenizer.from_pretrained(self.model_id, local_files_only=True)
                    self._model = AutoModelForCausalLM.from_pretrained(
                        self.model_id,
                        dtype=torch.float32,
                        low_cpu_mem_usage=True,
                        local_files_only=True,
                    )
                except Exception:
                    if os.getenv("HF_LOCAL_FILES_ONLY", "0") == "1":
                        raise
                    self._tokenizer = AutoTokenizer.from_pretrained(self.model_id)
                    self._model = AutoModelForCausalLM.from_pretrained(
                        self.model_id,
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

    def _select_relevant_stocks(
        self,
        question: str,
        focus_ticker: Optional[str],
        overview_stocks: List[Dict[str, Any]],
        sentiment_rows: List[Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], str]:
        q_lower = question.lower()
        tokens = set(re.findall(r"[a-z0-9&\-\.]+", q_lower))

        matched: List[Dict[str, Any]] = []
        for s in overview_stocks:
            sym_base = s["ticker"].split(".")[0].lower()
            comp_words = [w for w in re.findall(r"[a-z0-9&]+", s["company_name"].lower()) if len(w) > 2]
            if (
                s["ticker"].lower() in q_lower
                or sym_base in tokens
                or any(w in tokens for w in comp_words[:2])
            ):
                matched.append(s)

        # Match commodity/US keywords if not matched yet
        if not matched:
            if any(k in q_lower for k in ("gold", "silver", "copper", "commodity", "commodities", "metal", "oil", "crude")):
                matched = [s for s in overview_stocks if s.get("market_group") == "Commodities & Metals"]
                if "gold" in tokens:
                    matched = [s for s in matched if "gold" in s["company_name"].lower() or "gold" in s["ticker"].lower()] or matched
                elif "silver" in tokens:
                    matched = [s for s in matched if "silver" in s["company_name"].lower()] or matched
                elif "copper" in tokens:
                    matched = [s for s in matched if "copper" in s["company_name"].lower()] or matched
            elif any(k in q_lower for k in ("us", "usa", "america", "nasdaq", "s&p", "wall street")):
                matched = [s for s in overview_stocks if s.get("market_group") == "US Top 100"]

        # Match sector if no explicit stocks matched
        matched_sector = None
        for kw, sec in SECTOR_ALIASES.items():
            if kw in tokens:
                matched_sector = sec
                break

        if not matched and matched_sector:
            matched = [s for s in overview_stocks if s["sector"] == matched_sector]

        # If asking for top/best/bullish/oversold/growth/value/volume across Top 50
        if not matched:
            if any(k in q_lower for k in ("oversold", "rsi", "dip", "low", "kammi")):
                matched = sorted(overview_stocks, key=lambda x: x["rsi_14"])[:5]
            elif any(k in q_lower for k in ("volume", "spike", "breakout", "macd")):
                matched = sorted(overview_stocks, key=lambda x: x.get("volume_spike_ratio", 1.0), reverse=True)[:5]
            elif any(k in q_lower for k in ("value", "cheap", "pe", "undervalued")):
                matched = sorted(overview_stocks, key=lambda x: x["pe_ratio"])[:5]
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

        # Cap context size for fast CPU inference
        selected = matched[:5]

        # Market breadth summary across all 50 companies
        bull_trend = sum(1 for s in overview_stocks if s["trend_signal"] == "Bullish")
        avg_ret = sum(s["period_return_pct"] for s in overview_stocks) / max(1, len(overview_stocks))
        top_gainer = max(overview_stocks, key=lambda x: x["period_return_pct"])
        top_sent = max(overview_stocks, key=lambda x: x["avg_sentiment"])

        lines = [
            f"NIFTY/Market Breadth ({len(overview_stocks)} stocks): "
            f"{bull_trend} Bullish vs {len(overview_stocks) - bull_trend} Bearish trend, "
            f"Avg 6M Return {avg_ret:+.1f}%, Top Gainer {top_gainer['ticker']} ({top_gainer['period_return_pct']:+.1f}%), "
            f"Top AI Sentiment {top_sent['ticker']} ({top_sent['avg_sentiment']:+.2f}).",
            "Selected Company Data:",
        ]

        sent_by_ticker: Dict[str, List[Dict[str, Any]]] = {}
        for row in sentiment_rows:
            sent_by_ticker.setdefault(row["ticker"], []).append(row)

        for s in selected:
            cur = self._currency_symbol(s.get("currency", "INR"))
            t_news = sent_by_ticker.get(s["ticker"], [])
            latest_headline = t_news[0]["headline"] if t_news else "No recent headline"
            lines.append(
                f"- {s['ticker']} ({s['company_name']}, {s['sector']}): "
                f"Price {cur}{s['close']:.2f} (1D {s['daily_return_pct']:+.2f}%, 6M {s['period_return_pct']:+.1f}%), "
                f"Trend {s['trend_signal']} (SMA20 {cur}{s['sma_20']:.1f} vs SMA50 {cur}{s['sma_50']:.1f}), "
                f"RSI14 {s['rsi_14']:.1f}, MACD {s.get('macd', 0.0):+.2f} (Sig {s.get('macd_signal', 0.0):+.2f}), "
                f"Support {cur}{s.get('support_20d', s['low_52w'] if 'low_52w' in s else s['close']*0.94):.1f}, "
                f"Resistance {cur}{s.get('resistance_20d', s['high_52w'] if 'high_52w' in s else s['close']*1.06):.1f}, "
                f"VolSpike {s['volume_spike_ratio']:.2f}x, "
                f"MCap {cur}{s['market_cap_b']:.0f}B, P/E {s['pe_ratio']:.1f}x, "
                f"RevGrowth {s['revenue_growth_yoy_pct']:.1f}%, Margin {s['profit_margin_pct']:.1f}%, "
                f"AI Sentiment {s['avg_sentiment']:+.2f} ({s['bullish_pct']:.0f}% bullish). "
                f"Headline: {latest_headline}"
            )

        return selected, "\n".join(lines)

    def _generate_local_hf(self, question: str, context_text: str) -> Optional[str]:
        if not self._ensure_local_model():
            return None
        assert self._tokenizer is not None and self._model is not None and torch is not None

        messages = [
            {
                "role": "system",
                "content": (
                    "You are StockAI, a multi-market financial intelligence assistant covering India Top 50 (NIFTY 50 in ₹), "
                    "US Top 100 (in $), and Commodities & Metals (Gold, Silver, Copper, Crude Oil, Crypto). "
                    "Answer concisely using ONLY the numbers and news provided in the context. "
                    "Cover technical trend (SMA, RSI, MACD, Support/Resistance), fundamentals (when applicable), and AI news sentiment. "
                    "If the user asks in Tamil/Tanglish, you may acknowledge warmly in simple English/Tanglish while keeping numbers clear. "
                    "Use ₹ for .NS stocks and $ for US/futures assets. End with a one-line analytical takeaway."
                ),
            },
            {
                "role": "user",
                "content": f"Market Data Context:\n{context_text}\n\nUser Question: {question}",
            },
        ]

        try:
            prompt_text = self._tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = self._tokenizer(prompt_text, return_tensors="pt")
            with torch.no_grad():
                output_ids = self._model.generate(
                    **inputs,
                    max_new_tokens=320,
                    do_sample=False,
                    pad_token_id=self._tokenizer.eos_token_id,
                )
            gen_ids = output_ids[0][inputs["input_ids"].shape[1]:]
            answer = self._tokenizer.decode(gen_ids, skip_special_tokens=True).strip()
            return answer if answer else None
        except Exception as exc:
            self._load_error = str(exc)
            return None

    def _generate_hf_inference_api(self, question: str, context_text: str) -> Optional[str]:
        token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN")
        if not token or InferenceClient is None:
            return None
        try:
            client = InferenceClient(model=self.model_id, token=token)
            resp = client.chat_completion(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are StockAI, an Indian NIFTY 50 market analyst. "
                            "Base your answer strictly on the provided market context using ₹ prices, technicals, financials, and sentiment."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Market Context:\n{context_text}\n\nQuestion: {question}",
                    },
                ],
                max_tokens=260,
                temperature=0.2,
            )
            return resp.choices[0].message.content.strip()
        except Exception:
            return None

    def _generate_grounded_fallback(
        self,
        question: str,
        selected: List[Dict[str, Any]],
        overview_stocks: List[Dict[str, Any]],
    ) -> str:
        bull_cnt = sum(1 for s in overview_stocks if s["trend_signal"] == "Bullish")
        lines = [
            f"**India Top 50 Market Pulse:** {bull_cnt}/{len(overview_stocks)} NIFTY 50 stocks are in a Bullish SMA20/SMA50 trend."
        ]
        for s in selected[:3]:
            cur = self._currency_symbol(s.get("currency", "INR"))
            rsi_note = (
                "Overbought" if s["rsi_14"] >= 70 else ("Oversold" if s["rsi_14"] <= 30 else "Balanced momentum")
            )
            lines.append(
                f"• **{s['ticker']} ({s['company_name']})** — Trades at **{cur}{s['close']:,.2f}** "
                f"({s['daily_return_pct']:+.2f}% 1D, {s['period_return_pct']:+.1f}% 6M). "
                f"Technicals show **{s['trend_signal']}** trend with RSI {s['rsi_14']:.1f} ({rsi_note}) "
                f"and {s['volume_spike_ratio']:.2f}x volume activity. "
                f"Fundamentals: P/E **{s['pe_ratio']:.1f}x**, Rev Growth **{s['revenue_growth_yoy_pct']:.1f}%**, "
                f"Margin **{s['profit_margin_pct']:.1f}%**. "
                f"AI News Sentiment: **{s['avg_sentiment']:+.2f}** ({s['bullish_pct']:.0f}% bullish)."
            )
        return "\n".join(lines)

    def ask(
        self,
        question: str,
        overview_stocks: List[Dict[str, Any]],
        sentiment_rows: List[Dict[str, Any]],
        focus_ticker: Optional[str] = None,
    ) -> Dict[str, Any]:
        selected, context_text = self._select_relevant_stocks(
            question=question,
            focus_ticker=focus_ticker,
            overview_stocks=overview_stocks,
            sentiment_rows=sentiment_rows,
        )

        engine = f"huggingface-local ({self.model_id})"
        answer = self._generate_local_hf(question, context_text)

        if not answer:
            api_ans = self._generate_hf_inference_api(question, context_text)
            if api_ans:
                answer = api_ans
                engine = f"huggingface-api ({self.model_id})"

        if not answer:
            answer = self._generate_grounded_fallback(question, selected, overview_stocks)
            engine = "quantitative-rag-fallback"

        return {
            "question": question,
            "answer": answer,
            "engine": engine,
            "referenced_tickers": [s["ticker"] for s in selected],
            "disclaimer": DISCLAIMER,
        }


def download_models() -> None:
    """Utility to pre-download Hugging Face chat + FinBERT sentiment models to local cache."""
    from transformers import AutoModelForSequenceClassification  # type: ignore

    print(f"[hf_assistant] Downloading chat model: {DEFAULT_CHAT_MODEL}")
    AutoTokenizer.from_pretrained(DEFAULT_CHAT_MODEL)
    AutoModelForCausalLM.from_pretrained(DEFAULT_CHAT_MODEL, low_cpu_mem_usage=True)

    print(f"[hf_assistant] Downloading financial sentiment model: {DEFAULT_FINBERT_MODEL}")
    AutoTokenizer.from_pretrained(DEFAULT_FINBERT_MODEL)
    AutoModelForSequenceClassification.from_pretrained(DEFAULT_FINBERT_MODEL)
    print("[hf_assistant] Both Hugging Face models cached locally!")


if __name__ == "__main__":
    download_models()
