-- =============================================================================
-- AI-Powered Stock Market Intelligence Dashboard
-- SQL Analytics & Data Warehouse Queries (PostgreSQL / DuckDB / ANSI SQL)
-- =============================================================================
-- Tables correspond directly to:
--   1. stock_market_data.csv  -> stock_market_data
--   2. stock_ai_sentiment.csv -> stock_ai_sentiment
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 0. SCHEMA DEFINITION (DDL)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stock_market_data (
    date                   DATE NOT NULL,
    ticker                 VARCHAR(12) NOT NULL,
    company_name           VARCHAR(120) NOT NULL,
    sector                 VARCHAR(60) NOT NULL,
    industry               VARCHAR(80) NOT NULL,
    open                   NUMERIC(12, 2) NOT NULL,
    high                   NUMERIC(12, 2) NOT NULL,
    low                    NUMERIC(12, 2) NOT NULL,
    close                  NUMERIC(12, 2) NOT NULL,
    adj_close              NUMERIC(12, 2) NOT NULL,
    volume                 BIGINT NOT NULL,
    typical_price          NUMERIC(12, 2),
    daily_return_pct       NUMERIC(8, 2),
    sma_20                 NUMERIC(12, 2),
    sma_50                 NUMERIC(12, 2),
    rsi_14                 NUMERIC(6, 2),
    volume_ma_20           BIGINT,
    volume_spike_ratio     NUMERIC(8, 2),
    volatility_20d_pct     NUMERIC(8, 2),
    trend_signal           VARCHAR(16),
    high_52w               NUMERIC(12, 2),
    low_52w                NUMERIC(12, 2),
    market_cap_b           NUMERIC(12, 2),
    pe_ratio               NUMERIC(8, 2),
    eps                    NUMERIC(8, 2),
    revenue_growth_yoy_pct NUMERIC(8, 2),
    profit_margin_pct      NUMERIC(8, 2),
    debt_to_equity         NUMERIC(8, 2),
    beta                   NUMERIC(6, 2),
    dividend_yield_pct     NUMERIC(6, 2),
    PRIMARY KEY (date, ticker)
);

CREATE TABLE IF NOT EXISTS stock_ai_sentiment (
    news_id              VARCHAR(40) PRIMARY KEY,
    date                 DATE NOT NULL,
    ticker               VARCHAR(12) NOT NULL,
    company_name         VARCHAR(120) NOT NULL,
    sector               VARCHAR(60) NOT NULL,
    news_source          VARCHAR(60) NOT NULL,
    headline             TEXT NOT NULL,
    catalyst_category    VARCHAR(60) NOT NULL,
    sentiment_score      NUMERIC(5, 2) NOT NULL,
    sentiment_label      VARCHAR(16) NOT NULL,
    confidence_score     NUMERIC(5, 2) NOT NULL,
    same_day_return_pct  NUMERIC(8, 2),
    volume_spike_ratio   NUMERIC(8, 2),
    ai_insight           TEXT,
    executive_summary    TEXT,
    analysis_engine      VARCHAR(40)
);

-- -----------------------------------------------------------------------------
-- 1. EXECUTIVE EQUITY SCORECARD (LATEST SNAPSHOT + PERIOD PERFORMANCE)
-- -----------------------------------------------------------------------------
WITH period_bounds AS (
    SELECT
        ticker,
        MIN(date) AS start_date,
        MAX(date) AS latest_date
    FROM stock_market_data
    GROUP BY ticker
),
start_prices AS (
    SELECT m.ticker, m.close AS start_close
    FROM stock_market_data m
    JOIN period_bounds b
      ON m.ticker = b.ticker AND m.date = b.start_date
),
latest_snapshot AS (
    SELECT m.*
    FROM stock_market_data m
    JOIN period_bounds b
      ON m.ticker = b.ticker AND m.date = b.latest_date
)
SELECT
    l.ticker,
    l.company_name,
    l.sector,
    l.date AS latest_date,
    l.close AS latest_close,
    ROUND(((l.close - s.start_close) / NULLIF(s.start_close, 0)) * 100.0, 2) AS period_return_pct,
    ROUND(((l.close - l.high_52w) / NULLIF(l.high_52w, 0)) * 100.0, 2) AS pct_from_52w_high,
    l.sma_20,
    l.sma_50,
    l.rsi_14,
    l.trend_signal,
    l.volatility_20d_pct,
    l.market_cap_b,
    l.pe_ratio,
    l.revenue_growth_yoy_pct,
    l.profit_margin_pct
FROM latest_snapshot l
JOIN start_prices s ON l.ticker = s.ticker
ORDER BY period_return_pct DESC;

-- -----------------------------------------------------------------------------
-- 2. SECTOR AGGREGATION: VALUATION, GROWTH & LIQUIDITY BENCHMARKING
-- -----------------------------------------------------------------------------
WITH latest_per_ticker AS (
    SELECT DISTINCT ON (ticker)
        ticker,
        sector,
        close,
        volume,
        volatility_20d_pct,
        market_cap_b,
        pe_ratio,
        revenue_growth_yoy_pct,
        profit_margin_pct
    FROM stock_market_data
    ORDER BY ticker, date DESC
)
SELECT
    sector,
    COUNT(*) AS ticker_count,
    ROUND(SUM(market_cap_b), 2) AS total_market_cap_b,
    ROUND(AVG(pe_ratio), 2) AS avg_pe_ratio,
    ROUND(AVG(revenue_growth_yoy_pct), 2) AS avg_revenue_growth_pct,
    ROUND(AVG(profit_margin_pct), 2) AS avg_profit_margin_pct,
    ROUND(AVG(volatility_20d_pct), 2) AS avg_volatility_pct
FROM latest_per_ticker
GROUP BY sector
ORDER BY total_market_cap_b DESC;

-- -----------------------------------------------------------------------------
-- 3. TECHNICAL MOMENTUM & GOLDEN CROSS / DEATH CROSS DETECTION
-- -----------------------------------------------------------------------------
WITH ma_lag AS (
    SELECT
        date,
        ticker,
        close,
        sma_20,
        sma_50,
        rsi_14,
        LAG(sma_20) OVER (PARTITION BY ticker ORDER BY date) AS prev_sma_20,
        LAG(sma_50) OVER (PARTITION BY ticker ORDER BY date) AS prev_sma_50
    FROM stock_market_data
)
SELECT
    date,
    ticker,
    close,
    sma_20,
    sma_50,
    rsi_14,
    CASE
        WHEN prev_sma_20 <= prev_sma_50 AND sma_20 > sma_50 THEN 'Golden Cross (Bullish)'
        WHEN prev_sma_20 >= prev_sma_50 AND sma_20 < sma_50 THEN 'Death Cross (Bearish)'
    END AS crossover_event
FROM ma_lag
WHERE (prev_sma_20 <= prev_sma_50 AND sma_20 > sma_50)
   OR (prev_sma_20 >= prev_sma_50 AND sma_20 < sma_50)
ORDER BY date DESC, ticker;

-- -----------------------------------------------------------------------------
-- 4. UNUSUAL VOLUME SPIKES CORRELATED WITH AI NEWS SENTIMENT
-- -----------------------------------------------------------------------------
SELECT
    m.date,
    m.ticker,
    m.close,
    m.daily_return_pct,
    m.volume,
    m.volume_ma_20,
    m.volume_spike_ratio,
    s.sentiment_label,
    s.sentiment_score,
    s.catalyst_category,
    s.headline,
    s.ai_insight
FROM stock_market_data m
LEFT JOIN stock_ai_sentiment s
  ON m.ticker = s.ticker
 AND m.date = s.date
WHERE m.volume_spike_ratio >= 1.50
ORDER BY m.volume_spike_ratio DESC, m.date DESC
LIMIT 30;

-- -----------------------------------------------------------------------------
-- 5. LLM SENTIMENT IMPACT BY CATALYST CATEGORY & SENTIMENT REGIME
-- -----------------------------------------------------------------------------
SELECT
    catalyst_category,
    sentiment_label,
    COUNT(*) AS news_count,
    ROUND(AVG(sentiment_score), 3) AS avg_sentiment_score,
    ROUND(AVG(confidence_score), 3) AS avg_confidence,
    ROUND(AVG(same_day_return_pct), 2) AS avg_same_day_return_pct,
    ROUND(AVG(volume_spike_ratio), 2) AS avg_volume_spike
FROM stock_ai_sentiment
GROUP BY catalyst_category, sentiment_label
ORDER BY news_count DESC, avg_sentiment_score DESC;

-- -----------------------------------------------------------------------------
-- 6. INTEGRATED AI INTELLIGENCE BRIEFING VIEW (READY FOR POWER BI DIRECTQUERY)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_stock_ai_intelligence AS
WITH sentiment_agg AS (
    SELECT
        ticker,
        COUNT(*) AS total_news_items,
        ROUND(AVG(sentiment_score), 3) AS avg_sentiment_score,
        SUM(CASE WHEN sentiment_label = 'Bullish' THEN 1 ELSE 0 END) AS bullish_count,
        SUM(CASE WHEN sentiment_label = 'Bearish' THEN 1 ELSE 0 END) AS bearish_count,
        MAX(date) AS latest_news_date
    FROM stock_ai_sentiment
    GROUP BY ticker
),
latest_market AS (
    SELECT DISTINCT ON (ticker)
        date AS market_date,
        ticker,
        company_name,
        sector,
        industry,
        close,
        daily_return_pct,
        sma_20,
        sma_50,
        rsi_14,
        volume,
        volume_spike_ratio,
        volatility_20d_pct,
        trend_signal,
        market_cap_b,
        pe_ratio,
        revenue_growth_yoy_pct,
        profit_margin_pct
    FROM stock_market_data
    ORDER BY ticker, date DESC
)
SELECT
    m.*,
    COALESCE(s.total_news_items, 0) AS total_news_items,
    COALESCE(s.avg_sentiment_score, 0.0) AS avg_sentiment_score,
    COALESCE(s.bullish_count, 0) AS bullish_count,
    COALESCE(s.bearish_count, 0) AS bearish_count,
    CASE
        WHEN s.avg_sentiment_score >= 0.25 AND m.trend_signal = 'Bullish' THEN 'High-Conviction Bullish'
        WHEN s.avg_sentiment_score <= -0.20 AND m.trend_signal = 'Bearish' THEN 'Risk-Off / Bearish'
        ELSE 'Mixed / Watchlist'
    END AS composite_ai_signal
FROM latest_market m
LEFT JOIN sentiment_agg s ON m.ticker = s.ticker
ORDER BY m.market_cap_b DESC;
