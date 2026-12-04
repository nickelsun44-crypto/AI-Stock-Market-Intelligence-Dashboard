# Power BI Desktop Setup Guide (Power Query M + Star Schema + Python Integration)

This guide connects the outputs of `stock_ai_pipeline.py` (`stock_market_data.csv` and `stock_ai_sentiment.csv`) into **Power BI Desktop** using a clean **Star Schema**, **Power Query (`M`)** transformations, and the measures in `stock_dax_measures.dax`.

---

## 1. Data Model Architecture (Star Schema)

Build four tables in Power BI so slicers filter both market prices and AI sentiment cleanly:

- **`Dim_Date`** *(1)* ──► **`Fact_Market_Prices`** *(\*)* on `[date]`
- **`Dim_Date`** *(1)* ──► **`Fact_AI_Sentiment`** *(\*)* on `[date]`
- **`Dim_Company`** *(1)* ──► **`Fact_Market_Prices`** *(\*)* on `[ticker]`
- **`Dim_Company`** *(1)* ──► **`Fact_AI_Sentiment`** *(\*)* on `[ticker]`

---

## 2. Power Query (`M`) Transformations

In Power BI Desktop, go to **Home → Transform Data → New Source → Blank Query → Advanced Editor**, update the folder path `pProjectFolder` to `C:\project y\`, and create the following queries.

### A. Parameter: `pProjectFolder`
```powerquery
"C:\project y\" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]
```

### B. `Fact_Market_Prices`
```powerquery
let
    Source = Csv.Document(
        File.Contents(pProjectFolder & "stock_market_data.csv"),
        [Delimiter=",", Columns=30, Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    TypedColumns = Table.TransformColumnTypes(PromotedHeaders, {
        {"date", type date},
        {"ticker", type text},
        {"company_name", type text},
        {"sector", type text},
        {"industry", type text},
        {"open", type number},
        {"high", type number},
        {"low", type number},
        {"close", type number},
        {"adj_close", type number},
        {"volume", Int64.Type},
        {"typical_price", type number},
        {"daily_return_pct", type number},
        {"sma_20", type number},
        {"sma_50", type number},
        {"rsi_14", type number},
        {"volume_ma_20", Int64.Type},
        {"volume_spike_ratio", type number},
        {"volatility_20d_pct", type number},
        {"trend_signal", type text},
        {"high_52w", type number},
        {"low_52w", type number},
        {"market_cap_b", type number},
        {"pe_ratio", type number},
        {"eps", type number},
        {"revenue_growth_yoy_pct", type number},
        {"profit_margin_pct", type number},
        {"debt_to_equity", type number},
        {"beta", type number},
        {"dividend_yield_pct", type number}
    }),
    RemovedDimCols = Table.RemoveColumns(TypedColumns, {
        "company_name", "sector", "industry", "market_cap_b", "pe_ratio",
        "eps", "revenue_growth_yoy_pct", "profit_margin_pct",
        "debt_to_equity", "beta", "dividend_yield_pct"
    })
in
    RemovedDimCols
```

### C. `Dim_Company`
```powerquery
let
    Source = Csv.Document(
        File.Contents(pProjectFolder & "stock_market_data.csv"),
        [Delimiter=",", Columns=30, Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    SelectedCompanyCols = Table.SelectColumns(PromotedHeaders, {
        "ticker", "company_name", "sector", "industry",
        "market_cap_b", "pe_ratio", "eps",
        "revenue_growth_yoy_pct", "profit_margin_pct",
        "debt_to_equity", "beta", "dividend_yield_pct"
    }),
    DistinctTickers = Table.Distinct(SelectedCompanyCols, {"ticker"}),
    TypedCompany = Table.TransformColumnTypes(DistinctTickers, {
        {"ticker", type text},
        {"company_name", type text},
        {"sector", type text},
        {"industry", type text},
        {"market_cap_b", type number},
        {"pe_ratio", type number},
        {"eps", type number},
        {"revenue_growth_yoy_pct", type number},
        {"profit_margin_pct", type number},
        {"debt_to_equity", type number},
        {"beta", type number},
        {"dividend_yield_pct", type number}
    })
in
    TypedCompany
```

### D. `Fact_AI_Sentiment`
```powerquery
let
    Source = Csv.Document(
        File.Contents(pProjectFolder & "stock_ai_sentiment.csv"),
        [Delimiter=",", Columns=16, Encoding=65001, QuoteStyle=QuoteStyle.Csv]
    ),
    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    TypedSentiment = Table.TransformColumnTypes(PromotedHeaders, {
        {"news_id", type text},
        {"date", type date},
        {"ticker", type text},
        {"company_name", type text},
        {"sector", type text},
        {"news_source", type text},
        {"headline", type text},
        {"catalyst_category", type text},
        {"sentiment_score", type number},
        {"sentiment_label", type text},
        {"confidence_score", type number},
        {"same_day_return_pct", type number},
        {"volume_spike_ratio", type number},
        {"ai_insight", type text},
        {"executive_summary", type text},
        {"analysis_engine", type text}
    }),
    RemovedRedundant = Table.RemoveColumns(TypedSentiment, {"company_name", "sector"})
in
    RemovedRedundant
```

### E. `Dim_Date`
```powerquery
let
    StartDate = List.Min(Fact_Market_Prices[date]),
    EndDate = List.Max(Fact_Market_Prices[date]),
    DayCount = Duration.Days(EndDate - StartDate) + 1,
    DateList = List.Dates(StartDate, DayCount, #duration(1, 0, 0, 0)),
    DateTable = Table.FromList(DateList, Splitter.SplitByNothing(), {"date"}),
    TypedDate = Table.TransformColumnTypes(DateTable, {{"date", type date}}),
    AddYear = Table.AddColumn(TypedDate, "Year", each Date.Year([date]), Int64.Type),
    AddQuarter = Table.AddColumn(AddYear, "Quarter", each "Q" & Text.From(Date.QuarterOfYear([date])), type text),
    AddMonthNum = Table.AddColumn(AddQuarter, "MonthNum", each Date.Month([date]), Int64.Type),
    AddMonthName = Table.AddColumn(AddMonthNum, "Month", each Date.ToText([date], "MMM yyyy"), type text),
    AddWeekOfYear = Table.AddColumn(AddMonthName, "Week", each Date.WeekOfYear([date]), Int64.Type)
in
    AddWeekOfYear
```

---

## 3. Running Python Directly Inside Power BI (Optional Live Refresh)

Instead of loading static CSVs, you can execute the pipeline inside Power BI:
1. Enable Python scripting in **File → Options and settings → Options → Python scripting** and point to your Python 3.10+ environment.
2. Choose **Get Data → Other → Python script** and paste:
   ```python
   import sys
   sys.path.append(r"C:\project y")
   import pandas as pd
   from stock_ai_pipeline import run_pipeline

   run_pipeline(mode="auto")
   fact_market = pd.read_csv(r"C:\project y\stock_market_data.csv")
   fact_sentiment = pd.read_csv(r"C:\project y\stock_ai_sentiment.csv")
   ```
3. Load both tables and apply the same column types and relationships above.

---

## 4. Recommended Power BI Report Pages

1. **Page 1 — Executive Market Overview**: KPI cards (`Latest Close Price`, `Period Return %`, `Total Trading Volume`, `Avg AI Sentiment Score`), Line/Area price trend with `SMA 20` & `SMA 50`, Volume spike bar chart, and the `Dynamic AI Executive Summary` card.
2. **Page 2 — AI News & Sentiment Intelligence**: Sentiment distribution donut (`Bullish` / `Neutral` / `Bearish`), Catalyst impact bar chart, and detailed news intelligence table showing `headline`, `sentiment_score`, and `ai_insight`.
3. **Page 3 — Financials & Valuation Matrix**: Scatter plot (`Avg P/E Ratio` vs `Avg Revenue Growth YoY %`, bubble size `Total Market Cap ($B)`, color by `Sentiment Regime`) + Sector comparison matrix.
