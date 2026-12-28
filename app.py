"""
AI-Powered Stock Market Intelligence Dashboard (Interactive Streamlit Preview)
==============================================================================
Mirrors the Power BI Star Schema (Fact_Market_Prices, Fact_AI_Sentiment,
Dim_Company) with interactive technical charting, LLM-driven news sentiment,
company financials benchmarking, and DAX/SQL reference views.

Run locally:
    streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from hf_assistant import HuggingFaceStockAssistant
from firebase_auth import render_firebase_phone_login, render_sidebar_user_badge
from stock_ai_pipeline import MARKET_CSV_PATH, SENTIMENT_CSV_PATH, run_pipeline


@st.cache_resource
def get_hf_assistant() -> HuggingFaceStockAssistant:
    return HuggingFaceStockAssistant()

BASE_DIR = Path(__file__).resolve().parent

st.set_page_config(
    page_title="AI Stock Analysis",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2rem;
    }
    .kpi-card {
        background: linear-gradient(145deg, #111827, #0F172A);
        border: 1px solid #1E293B;
        border-radius: 12px;
        padding: 1rem 1.15rem;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
    }
    .kpi-label {
        font-size: 0.78rem;
        color: #94A3B8;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        margin-bottom: 0.25rem;
    }
    .kpi-value {
        font-size: 1.65rem;
        font-weight: 700;
        color: #F8FAFC;
        line-height: 1.2;
    }
    .kpi-sub {
        font-size: 0.84rem;
        margin-top: 0.25rem;
        font-weight: 600;
    }
    .pos { color: #34D399; }
    .neg { color: #F87171; }
    .neu { color: #94A3B8; }
    .ai-banner {
        background: linear-gradient(90deg, rgba(56,189,248,0.12), rgba(139,92,246,0.12));
        border: 1px solid rgba(56,189,248,0.35);
        border-radius: 12px;
        padding: 1rem 1.25rem;
        margin: 0.75rem 0 1.25rem 0;
    }
    .news-card {
        background-color: #111827;
        border: 1px solid #1E293B;
        border-radius: 10px;
        padding: 0.9rem 1.1rem;
        margin-bottom: 0.75rem;
    }
    .badge {
        display: inline-block;
        padding: 0.15rem 0.55rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 0.4rem;
    }
    .badge-bullish { background: rgba(16,185,129,0.18); color: #34D399; border: 1px solid rgba(16,185,129,0.35); }
    .badge-bearish { background: rgba(239,68,68,0.18); color: #F87171; border: 1px solid rgba(239,68,68,0.35); }
    .badge-neutral { background: rgba(148,163,184,0.18); color: #CBD5E1; border: 1px solid rgba(148,163,184,0.35); }
    .badge-tag { background: rgba(56,189,248,0.15); color: #38BDF8; border: 1px solid rgba(56,189,248,0.3); }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


@st.cache_data(ttl=3600)
def load_datasets() -> tuple[pd.DataFrame, pd.DataFrame]:
    if not MARKET_CSV_PATH.exists() or not SENTIMENT_CSV_PATH.exists():
        run_pipeline(mode="auto")

    market_df = pd.read_csv(MARKET_CSV_PATH, parse_dates=["date"])
    sentiment_df = pd.read_csv(SENTIMENT_CSV_PATH, parse_dates=["date"])
    market_df = market_df.sort_values(["ticker", "date"]).reset_index(drop=True)
    sentiment_df = sentiment_df.sort_values(["date", "ticker"], ascending=[False, True]).reset_index(drop=True)
    return market_df, sentiment_df


def render_kpi_card(label: str, value: str, subtext: str, tone: str = "neu") -> None:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub {tone}">{subtext}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def build_candlestick_figure(df_ticker: pd.DataFrame, ticker: str, show_sma20: bool, show_sma50: bool) -> go.Figure:
    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.58, 0.22, 0.20],
        subplot_titles=(f"{ticker} Price Action & Moving Averages", "Trading Volume", "RSI (14)"),
    )

    fig.add_trace(
        go.Candlestick(
            x=df_ticker["date"],
            open=df_ticker["open"],
            high=df_ticker["high"],
            low=df_ticker["low"],
            close=df_ticker["close"],
            name="OHLC",
            increasing_line_color="#34D399",
            decreasing_line_color="#F87171",
        ),
        row=1,
        col=1,
    )

    if show_sma20:
        fig.add_trace(
            go.Scatter(
                x=df_ticker["date"],
                y=df_ticker["sma_20"],
                mode="lines",
                name="SMA 20",
                line=dict(color="#38BDF8", width=1.8),
            ),
            row=1,
            col=1,
        )

    if show_sma50:
        fig.add_trace(
            go.Scatter(
                x=df_ticker["date"],
                y=df_ticker["sma_50"],
                mode="lines",
                name="SMA 50",
                line=dict(color="#F59E0B", width=1.8, dash="dot"),
            ),
            row=1,
            col=1,
        )

    vol_colors = [
        "#34D399" if c >= o else "#F87171"
        for c, o in zip(df_ticker["close"], df_ticker["open"])
    ]
    fig.add_trace(
        go.Bar(
            x=df_ticker["date"],
            y=df_ticker["volume"],
            name="Volume",
            marker_color=vol_colors,
            opacity=0.8,
        ),
        row=2,
        col=1,
    )

    fig.add_trace(
        go.Scatter(
            x=df_ticker["date"],
            y=df_ticker["rsi_14"],
            mode="lines",
            name="RSI 14",
            line=dict(color="#A78BFA", width=1.8),
        ),
        row=3,
        col=1,
    )
    fig.add_hline(y=70, line_dash="dash", line_color="#F87171", opacity=0.6, row=3, col=1)
    fig.add_hline(y=30, line_dash="dash", line_color="#34D399", opacity=0.6, row=3, col=1)

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0B1120",
        plot_bgcolor="#0F172A",
        height=680,
        margin=dict(l=15, r=15, t=40, b=15),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    fig.update_yaxes(gridcolor="#1E293B")
    fig.update_xaxes(gridcolor="#1E293B")
    return fig


def main() -> None:
    if not render_firebase_phone_login():
        return

    market_df, sentiment_df = load_datasets()

    # Sidebar Controls
    with st.sidebar:
        render_sidebar_user_badge()
        st.title("⚡ Market AI Controls")
        st.caption("Power BI + Python + LLM Intelligence")

        if st.button("🔄 Refresh Pipeline Data", use_container_width=True):
            with st.spinner("Running stock_ai_pipeline.py..."):
                run_pipeline(mode="auto")
                st.cache_data.clear()
                market_df, sentiment_df = load_datasets()
            st.success("Datasets refreshed!")

        if "market_group" in market_df.columns:
            groups = sorted(market_df["market_group"].unique().tolist())
            selected_groups = st.multiselect("Market Universe", groups, default=groups)
            market_scoped = market_df[market_df["market_group"].isin(selected_groups)]
        else:
            market_scoped = market_df

        sectors = sorted(market_scoped["sector"].unique().tolist())
        selected_sectors = st.multiselect("Filter Sectors", sectors, default=sectors)

        filtered_market_sector = market_scoped[market_scoped["sector"].isin(selected_sectors)]
        available_tickers = sorted(filtered_market_sector["ticker"].unique().tolist())
        if not available_tickers:
            st.warning("Select at least one sector to display tickers.")
            return

        default_ticker_idx = (
            available_tickers.index("RELIANCE.NS")
            if "RELIANCE.NS" in available_tickers
            else (available_tickers.index("NVDA") if "NVDA" in available_tickers else 0)
        )
        focus_ticker = st.selectbox("Primary Focus Ticker", available_tickers, index=default_ticker_idx)

        compare_tickers = st.multiselect(
            "Compare Tickers (Normalized Return)",
            available_tickers,
            default=[t for t in ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS"] if t in available_tickers]
            or [t for t in ["NVDA", "MSFT", "AAPL", "GOOGL"] if t in available_tickers]
            or available_tickers[:2],
        )

        min_date = market_df["date"].min().date()
        max_date = market_df["date"].max().date()
        date_range = st.slider(
            "Trading Date Window",
            min_value=min_date,
            max_value=max_date,
            value=(min_date, max_date),
        )

        st.divider()
        show_sma20 = st.checkbox("Overlay SMA 20", value=True)
        show_sma50 = st.checkbox("Overlay SMA 50", value=True)
        sentiment_filter = st.multiselect(
            "AI Sentiment Regime",
            ["Bullish", "Neutral", "Bearish"],
            default=["Bullish", "Neutral", "Bearish"],
        )

    # Apply Date & Sector Filters
    start_dt = pd.Timestamp(date_range[0])
    end_dt = pd.Timestamp(date_range[1])
    scoped_market = filtered_market_sector[
        (filtered_market_sector["date"] >= start_dt) & (filtered_market_sector["date"] <= end_dt)
    ]
    scoped_sentiment = sentiment_df[
        (sentiment_df["sector"].isin(selected_sectors))
        & (sentiment_df["sentiment_label"].isin(sentiment_filter))
    ]

    focus_df = scoped_market[scoped_market["ticker"] == focus_ticker].sort_values("date")
    focus_sent = scoped_sentiment[scoped_sentiment["ticker"] == focus_ticker]

    if focus_df.empty:
        st.warning("No market rows match the current filter selection.")
        return

    latest_row = focus_df.iloc[-1]
    start_row = focus_df.iloc[0]
    period_ret_pct = ((latest_row["close"] - start_row["close"]) / start_row["close"]) * 100.0
    daily_ret_pct = float(latest_row["daily_return_pct"])

    avg_sent_score = float(focus_sent["sentiment_score"].mean()) if not focus_sent.empty else 0.0
    bullish_pct = (
        (focus_sent["sentiment_label"] == "Bullish").mean() * 100.0 if not focus_sent.empty else 0.0
    )

    # Header
    st.markdown(
        f"### 📈 AI Stock Analysis  "
        f"<span style='font-size:0.95rem;color:#94A3B8;'>| {latest_row['company_name']} ({focus_ticker}) · {latest_row['sector']}</span>",
        unsafe_allow_html=True,
    )

    # KPI Row
    cur_sym = "₹" if str(latest_row.get("currency", "INR")).upper() == "INR" else "$"
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        tone = "pos" if daily_ret_pct >= 0 else "neg"
        render_kpi_card(
            f"{focus_ticker} Latest Close",
            f"{cur_sym}{latest_row['close']:,.2f}",
            f"{daily_ret_pct:+.2f}% today · {period_ret_pct:+.1f}% window",
            tone=tone,
        )
    with k2:
        spike = float(latest_row["volume_spike_ratio"])
        vol_tone = "pos" if spike >= 1.2 else "neu"
        render_kpi_card(
            "Trading Volume",
            f"{latest_row['volume'] / 1_000_000:.2f}M",
            f"{spike:.2f}x vs 20D avg ({latest_row['volume_ma_20'] / 1_000_000:.1f}M)",
            tone=vol_tone,
        )
    with k3:
        sent_tone = "pos" if avg_sent_score >= 0.15 else ("neg" if avg_sent_score <= -0.15 else "neu")
        render_kpi_card(
            "AI Sentiment Score",
            f"{avg_sent_score:+.2f}",
            f"{bullish_pct:.0f}% Bullish ({len(focus_sent)} news analyzed)",
            tone=sent_tone,
        )
    with k4:
        trend_tone = "pos" if latest_row["trend_signal"] == "Bullish" else "neg"
        render_kpi_card(
            "Technical Regime",
            str(latest_row["trend_signal"]),
            f"RSI(14): {latest_row['rsi_14']:.1f} · Vol: {latest_row['volatility_20d_pct']:.1f}%",
            tone=trend_tone,
        )
    with k5:
        render_kpi_card(
            "Valuation & Growth",
            f"{latest_row['pe_ratio']:.1f}x P/E",
            f"MCap {cur_sym}{latest_row['market_cap_b']:,.0f}B · Rev {latest_row['revenue_growth_yoy_pct']:+.1f}%",
            tone="pos" if latest_row["revenue_growth_yoy_pct"] >= 15 else "neu",
        )

    # Generative AI Executive Summary Banner
    if not focus_sent.empty:
        latest_exec_summary = focus_sent.iloc[0]["executive_summary"]
        latest_ai_insight = focus_sent.iloc[0]["ai_insight"]
        engine_used = focus_sent.iloc[0]["analysis_engine"]
        st.markdown(
            f"""
            <div class="ai-banner">
                <strong>🤖 Generative AI Executive Briefing</strong>
                <span style="color:#94A3B8;font-size:0.82rem;">(Engine: {engine_used})</span><br/>
                <span style="color:#E2E8F0;">{latest_exec_summary}</span><br/>
                <span style="color:#38BDF8;font-size:0.9rem;">Latest Catalyst Insight: {latest_ai_insight}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )

    tab1, tab_ai, tab2, tab3, tab4 = st.tabs(
        [
            "📊 Market Trends & Technicals",
            "🤖 Hugging Face AI Assistant",
            "🧠 AI News Sentiment & Insights",
            "🏢 Company Financials & Sector Matrix",
            "🔌 Power BI, DAX & SQL Blueprint",
        ]
    )

    # -------------------------------------------------------------------------
    # TAB 1: MARKET TRENDS & TECHNICALS
    # -------------------------------------------------------------------------
    with tab1:
        st.plotly_chart(
            build_candlestick_figure(focus_df, focus_ticker, show_sma20, show_sma50),
            use_container_width=True,
        )

        if compare_tickers:
            comp_df = scoped_market[scoped_market["ticker"].isin(compare_tickers)].copy()
            comp_df["indexed_return_pct"] = comp_df.groupby("ticker")["close"].transform(
                lambda s: ((s - s.iloc[0]) / s.iloc[0]) * 100.0
            )
            fig_comp = px.line(
                comp_df,
                x="date",
                y="indexed_return_pct",
                color="ticker",
                title="Normalized Cumulative Return Comparison (%)",
                labels={"indexed_return_pct": "Return (%)", "date": "Trading Date"},
                template="plotly_dark",
            )
            fig_comp.update_layout(
                paper_bgcolor="#0B1120",
                plot_bgcolor="#0F172A",
                height=380,
                margin=dict(l=15, r=15, t=45, b=15),
            )
            st.plotly_chart(fig_comp, use_container_width=True)

    # -------------------------------------------------------------------------
    # TAB 2: AI NEWS SENTIMENT & LLM INSIGHTS
    # -------------------------------------------------------------------------
    with tab2:
        c_left, c_right = st.columns([1.25, 1.0])
        with c_left:
            fig_sent = px.bar(
                scoped_sentiment.sort_values("date"),
                x="date",
                y="sentiment_score",
                color="sentiment_label",
                hover_data=["ticker", "catalyst_category", "headline"],
                color_discrete_map={"Bullish": "#34D399", "Neutral": "#94A3B8", "Bearish": "#F87171"},
                title="LLM News Sentiment Timeline Across Selected Sectors",
                template="plotly_dark",
            )
            fig_sent.update_layout(paper_bgcolor="#0B1120", plot_bgcolor="#0F172A", height=360)
            st.plotly_chart(fig_sent, use_container_width=True)

        with c_right:
            cat_agg = (
                scoped_sentiment.groupby("catalyst_category", as_index=False)
                .agg(
                    avg_sentiment=("sentiment_score", "mean"),
                    avg_return=("same_day_return_pct", "mean"),
                    count=("news_id", "count"),
                )
                .sort_values("avg_sentiment", ascending=True)
            )
            fig_cat = px.bar(
                cat_agg,
                x="avg_sentiment",
                y="catalyst_category",
                orientation="h",
                color="avg_sentiment",
                color_continuous_scale=["#F87171", "#94A3B8", "#34D399"],
                hover_data=["count", "avg_return"],
                title="Average Sentiment Score by Market Catalyst",
                template="plotly_dark",
            )
            fig_cat.update_layout(paper_bgcolor="#0B1120", plot_bgcolor="#0F172A", height=360)
            st.plotly_chart(fig_cat, use_container_width=True)

        st.subheader("AI-Analyzed News Feed")
        feed_scope = st.radio(
            "Scope",
            [f"{focus_ticker} Only", "All Filtered Sectors"],
            horizontal=True,
        )
        feed_df = focus_sent if feed_scope.startswith(focus_ticker) else scoped_sentiment

        for _, row in feed_df.head(15).iterrows():
            lbl = row["sentiment_label"]
            badge_cls = "badge-bullish" if lbl == "Bullish" else ("badge-bearish" if lbl == "Bearish" else "badge-neutral")
            st.markdown(
                f"""
                <div class="news-card">
                    <span class="badge {badge_cls}">{lbl} ({row['sentiment_score']:+.2f})</span>
                    <span class="badge badge-tag">{row['ticker']} · {row['catalyst_category']}</span>
                    <span style="color:#94A3B8;font-size:0.82rem;">{row['date'].strftime('%Y-%m-%d')} · {row['news_source']} · Conf {row['confidence_score']:.0%}</span>
                    <div style="font-weight:600;font-size:1.0rem;margin-top:0.4rem;color:#F8FAFC;">{row['headline']}</div>
                    <div style="color:#CBD5E1;font-size:0.9rem;margin-top:0.25rem;">💡 <em>AI Insight:</em> {row['ai_insight']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    # -------------------------------------------------------------------------
    # TAB 3: COMPANY FINANCIALS & SECTOR SCREENER
    # -------------------------------------------------------------------------
    with tab3:
        latest_all = (
            scoped_market.sort_values("date")
            .groupby("ticker", as_index=False)
            .last()
        )
        sent_summary = (
            sentiment_df.groupby("ticker", as_index=False)
            .agg(avg_sentiment=("sentiment_score", "mean"), news_count=("news_id", "count"))
        )
        screener_df = latest_all.merge(sent_summary, on="ticker", how="left")

        col_a, col_b = st.columns([1.3, 1.0])
        with col_a:
            fig_val = px.scatter(
                screener_df,
                x="pe_ratio",
                y="revenue_growth_yoy_pct",
                size="market_cap_b",
                color="avg_sentiment",
                text="ticker",
                color_continuous_scale=["#F87171", "#FBBF24", "#34D399"],
                hover_data=["company_name", "sector", "profit_margin_pct", "close"],
                title="Valuation vs. Growth Matrix (Bubble Size = Market Cap $B)",
                labels={"pe_ratio": "P/E Ratio", "revenue_growth_yoy_pct": "Revenue Growth YoY (%)"},
                template="plotly_dark",
            )
            fig_val.update_traces(textposition="top center")
            fig_val.update_layout(paper_bgcolor="#0B1120", plot_bgcolor="#0F172A", height=420)
            st.plotly_chart(fig_val, use_container_width=True)

        with col_b:
            sec_agg = (
                screener_df.groupby("sector", as_index=False)
                .agg(
                    total_mcap_b=("market_cap_b", "sum"),
                    avg_margin=("profit_margin_pct", "mean"),
                    avg_sentiment=("avg_sentiment", "mean"),
                )
                .sort_values("total_mcap_b", ascending=False)
            )
            fig_sec = px.bar(
                sec_agg,
                x="sector",
                y="total_mcap_b",
                color="avg_margin",
                color_continuous_scale="Tealgrn",
                title="Market Cap ($B) & Avg Profit Margin by Sector",
                labels={"total_mcap_b": "Market Cap ($B)", "avg_margin": "Margin %"},
                template="plotly_dark",
            )
            fig_sec.update_layout(paper_bgcolor="#0B1120", plot_bgcolor="#0F172A", height=420)
            st.plotly_chart(fig_sec, use_container_width=True)

        st.subheader("Fundamental & Technical Screener")
        display_cols = [
            "ticker",
            "company_name",
            "sector",
            "close",
            "daily_return_pct",
            "trend_signal",
            "rsi_14",
            "market_cap_b",
            "pe_ratio",
            "revenue_growth_yoy_pct",
            "profit_margin_pct",
            "avg_sentiment",
        ]
        st.dataframe(
            screener_df[display_cols].sort_values("market_cap_b", ascending=False),
            use_container_width=True,
            hide_index=True,
        )

    # -------------------------------------------------------------------------
    # TAB AI: HUGGING FACE AI STOCK ASSISTANT
    # -------------------------------------------------------------------------
    with tab_ai:
        st.subheader("🤖 AI Stock Analysis Assistant (English · தமிழ் · Tanglish)")
        assistant = get_hf_assistant()
        st.caption(
            f"Large LLM: `{assistant.status()['primary_llm']}` | Sentiment: `{assistant.status()['sentiment_model']}` | "
            "Answers both general/coding questions and grounded India 50, US 100 & Gold/Silver/Copper queries."
        )
        user_q = st.text_input(
            "Ask anything in English, தமிழ், or Tanglish",
            placeholder="e.g., RELIANCE.NS epdi iruku?, Gold vs Silver outlook, or Write Python CAGR function",
        )
        if st.button("Ask Hugging Face AI", type="primary") and user_q.strip():
            latest_snap = market_df.sort_values("date").groupby("ticker", as_index=False).last()
            first_snap = market_df.sort_values("date").groupby("ticker", as_index=False).first()
            merged = latest_snap.merge(first_snap[["ticker", "close"]], on="ticker", suffixes=("", "_start"))
            merged["period_return_pct"] = ((merged["close"] - merged["close_start"]) / merged["close_start"]) * 100.0
            sent_agg = sentiment_df.groupby("ticker", as_index=False).agg(
                avg_sentiment=("sentiment_score", "mean"),
                bullish_pct=("sentiment_label", lambda s: (s == "Bullish").mean() * 100.0),
            )
            overview_records = merged.merge(sent_agg, on="ticker", how="left").fillna(0.0).to_dict("records")
            sent_records = sentiment_df.assign(date=sentiment_df["date"].dt.strftime("%Y-%m-%d")).to_dict("records")
            with st.spinner("Generating response..."):
                reply = assistant.ask(
                    question=user_q.strip(),
                    overview_stocks=overview_records,
                    sentiment_rows=sent_records,
                    focus_ticker=focus_ticker,
                )
            refs = ", ".join(reply["referenced_tickers"]) or "General Knowledge"
            st.markdown(f"**Engine:** `{reply['engine']}` | **Lang:** `{reply['language_detected']}` | **Context:** `{refs}`")
            st.info(reply["answer"])
            if reply["disclaimer"]:
                st.caption(reply["disclaimer"])

    # -------------------------------------------------------------------------
    # TAB 4: POWER BI, DAX & SQL BLUEPRINT
    # -------------------------------------------------------------------------
    with tab4:
        st.markdown(
            """
            This Streamlit app previews the same analytical model used in **Power BI Desktop**:
            - `stock_ai_pipeline.py` → Generates `stock_market_data.csv` & `stock_ai_sentiment.csv`
            - `powerbi_setup_guide.md` → Power Query (`M`) Star Schema (`Dim_Company`, `Dim_Date`, `Fact_Market_Prices`, `Fact_AI_Sentiment`)
            - `stock_dax_measures.dax` → 25+ DAX measures including `Dynamic AI Executive Summary`
            - `stock_analytics_queries.sql` → PostgreSQL/DuckDB analytics & Golden Cross screening
            """
        )
        dax_path = BASE_DIR / "stock_dax_measures.dax"
        sql_path = BASE_DIR / "stock_analytics_queries.sql"
        col_dax, col_sql = st.columns(2)
        with col_dax:
            st.subheader("Sample DAX Measures (`stock_dax_measures.dax`)")
            if dax_path.exists():
                st.code(dax_path.read_text(encoding="utf-8")[:2400], language="text")
        with col_sql:
            st.subheader("Sample SQL Queries (`stock_analytics_queries.sql`)")
            if sql_path.exists():
                st.code(sql_path.read_text(encoding="utf-8")[:2400], language="sql")


if __name__ == "__main__":
    main()
