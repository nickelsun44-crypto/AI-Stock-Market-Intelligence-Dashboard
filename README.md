# AI Stock Analysis

An end-to-end **Business Intelligence + Generative AI** platform covering **162 global assets** (**India Top 50 NIFTY 50**, **US Top 100**, and **Gold / Silver / Copper / Commodities**), combining **Python**, **Google Gemini & Hugging Face Gemma-3 4B (`unsloth/gemma-3-4b-it-GGUF` & `ProsusAI/finbert`)**, **SQL**, **Power BI (Power Query M + DAX)**, an installable **Mobile-First PWA App** (Gemini-style Live Voice Orb in English, தமிழ் & Tanglish + Portfolio + Chart Zoom), and an interactive **Streamlit + Plotly** web preview.

---

## Architecture

```mermaid
flowchart LR
    A["India Top 50 (NIFTY 50) Data<br/>(Yahoo Finance NSE / Synthetic Engine)"] --> C["stock_ai_pipeline.py"]
    B["Financial News Headlines<br/>(Hugging Face FinBERT / Local NLP)"] --> C
    C --> D["stock_market_data.csv<br/>(9,000 OHLCV + Technicals + Financials)"]
    C --> E["stock_ai_sentiment.csv<br/>(FinBERT Sentiment + Catalysts + Insights)"]
    D --> J["Hugging Face AI Assistant<br/>(hf_assistant.py · Qwen2.5-0.5B)"]
    E --> J
    J --> I["Mobile-First PWA App<br/>(mobile_app.py + mobile/)"]
    D --> F["Power BI Desktop<br/>(Power Query M Star Schema + DAX)"]
    E --> F
    D --> G["SQL Warehouse<br/>(stock_analytics_queries.sql)"]
    E --> G
    D --> H["Streamlit Web Dashboard<br/>(app.py + Plotly)"]
    E --> H
    E --> I
```

---

## Project Structure

| File | Description |
| --- | --- |
| `stock_ai_pipeline.py` | Python ETL & AI pipeline for India Top 50 (NIFTY 50) OHLCV, SMA-20/50, RSI-14, financials, and FinBERT sentiment. |
| `hf_assistant.py` | Gemini & Hugging Face Gemma-3 4B Voice/Text AI Assistant (`gemini-2.5-flash` + `unsloth/gemma-3-4b-it-GGUF`) supporting English, Tamil & Tanglish for general & market Q&A. |
| `portfolio_store.py` | SQLite-backed Watchlist, Portfolio P&L Tracker, Smart Technical Alerts, and Strategy Backtester. |
| `stock_market_data.csv` | Clean Power BI, SQL & Mobile-ready dataset (50 Indian NIFTY 50 equities × 180 trading days = 9,000 rows). |
| `stock_ai_sentiment.csv` | News sentiment scores, confidence, catalyst categories, and executive AI insights (300 records). |
| `stock_analytics_queries.sql` | PostgreSQL / DuckDB DDL, Golden Cross detection, volume spike correlation, and BI view (`vw_stock_ai_intelligence`). |
| `stock_dax_measures.dax` | 25+ Power BI DAX measures across Price, Volume, Technicals, Financials, and `Dynamic AI Executive Summary`. |
| `powerbi_setup_guide.md` | Step-by-step Star Schema modeling guide, Power Query (`M`) scripts, and Python-in-Power-BI integration. |
| `app.py` | Interactive dark-mode Streamlit + Plotly dashboard preview mirroring the Power BI report pages. |
| `mobile_app.py` | Zero-dependency Python REST API & Mobile-First Progressive Web App (PWA) server. |
| `mobile/` | Installable mobile web app (`index.html`, `styles.css`, `app.js`, `manifest.json`, `sw.js`, `icons/`). |
| `requirements.txt` | Lightweight Python dependencies for cloud/Render & Streamlit deployment. |
| `requirements-hf.txt` | Hugging Face local LLM dependencies (`transformers`, `accelerate`, `safetensors`). |
| `.streamlit/config.toml` | Custom dark financial theme configuration for Streamlit. |
| `.env.example` | Environment template for optional `OPENAI_API_KEY` or `GEMINI_API_KEY`. |

---

## Quickstart (Local Setup)

### 1. Generate or Refresh the India Top 50 Datasets
`stock_ai_pipeline.py` defaults to `--market india` (50 NIFTY 50 companies in INR `₹`) and runs with `ProsusAI/finbert` when cached locally (or fast local NLP fallback):

```powershell
python stock_ai_pipeline.py
```

Optional Hugging Face local LLM download (one-time):
```powershell
pip install --index-url https://download.pytorch.org/whl/cpu torch
pip install -r requirements-hf.txt
python hf_assistant.py
```

Optional pipeline modes:
- **Live NSE Market Mode (`yfinance`)**:
  ```powershell
  python stock_ai_pipeline.py --mode live --market india
  ```
- **Offline Deterministic Mode**:
  ```powershell
  python stock_ai_pipeline.py --mode synthetic --market india
  ```

### 2. Launch the Mobile-First PWA App (Android / iOS Ready)
Works out of the box with Python 3.10+ (no extra frameworks needed):

```powershell
python mobile_app.py
```
- Open `http://127.0.0.1:8000` on your PC, or open the **Phone URL** (`http://<your-PC-IP>:8000`) printed in the terminal from your phone on the same Wi-Fi.
- **Install on Phone**:
  - **Android (Chrome)**: Tap **Install** in the app header or **⋮ → Add to Home screen**.
  - **iPhone (Safari)**: Tap **Share → Add to Home Screen** for standalone full-screen mode.

### 3. Launch the Interactive Streamlit Web Dashboard Preview
```powershell
pip install -r requirements.txt
streamlit run app.py
```
Open the local URL printed by Streamlit (typically `http://localhost:8501`).

---

## Power BI Desktop Integration

1. Open **Power BI Desktop**.
2. Follow [`powerbi_setup_guide.md`](powerbi_setup_guide.md) to import `stock_market_data.csv` and `stock_ai_sentiment.csv` using the provided **Power Query (`M`)** scripts to create the Star Schema (`Dim_Company`, `Dim_Date`, `Fact_Market_Prices`, `Fact_AI_Sentiment`).
3. Create the KPIs and dynamic narrative measures from [`stock_dax_measures.dax`](stock_dax_measures.dax).
4. *(Optional)* Connect directly to `stock_ai_pipeline.py` via **Get Data → Python script** for one-click refresh inside Power BI.

---

## Deployment (GitHub, Streamlit Cloud & Render)

### GitHub + Streamlit Community Cloud (Recommended)
1. Push this directory to a GitHub repository.
2. Go to [share.streamlit.io](https://share.streamlit.io), select your repository, and set **Main file path** to `app.py`.
3. *(Optional)* Add `OPENAI_API_KEY` or `GEMINI_API_KEY` in **App Settings → Secrets**.
4. Deploy — `app.py` automatically runs `stock_ai_pipeline.py` if CSVs are missing and serves the interactive dashboard.

### Render Web Service
1. Connect your GitHub repository in Render as a **Web Service** (`Python 3`).
2. **For Mobile PWA App**:
   - **Build Command**: *(none needed, or `pip install -r requirements.txt` for live `yfinance`)*
   - **Start Command**: `python mobile_app.py --host 0.0.0.0 --port $PORT`
3. **For Streamlit Dashboard**:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `streamlit run app.py --server.port $PORT --server.address 0.0.0.0`

---

## Screenshots & Portfolio Preview Guidance

To showcase this project on GitHub or your portfolio:
1. Run `streamlit run app.py` and capture screenshots of:
   - `assets/overview_kpis.png` — Executive KPI cards, AI Briefing banner, and Candlestick + SMA/Volume/RSI chart.
   - `assets/ai_sentiment_feed.png` — LLM Sentiment Timeline, Catalyst Impact chart, and AI News Feed.
   - `assets/financials_matrix.png` — Valuation vs. Growth bubble scatter and Sector Margin comparison.
   - `assets/powerbi_report.png` — Your Power BI Desktop `.pbix` report canvas using `stock_dax_measures.dax`.
2. Save them in an `assets/` folder and embed them here with Markdown:
   ```markdown
   ![Executive Overview](assets/overview_kpis.png)
   ```
