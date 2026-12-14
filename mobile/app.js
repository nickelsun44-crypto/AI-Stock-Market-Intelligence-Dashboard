const state = {
  overview: null,
  activeTicker: "RELIANCE.NS",
  days: 65,
  chartType: "line",
  stockDetail: null,
  sentLabel: "ALL",
  sentScopeFocusOnly: false,
  sentQuery: "",
  finSector: "All",
  finSort: "market_cap_b",
  deferredPrompt: null,
  scrubIndex: null,
  currencySymbol: "₹"
};

function curSym(currency) {
  return (currency || "INR").toUpperCase() === "INR" ? "₹" : "$";
}

function showToast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

function fmtSigned(val, suffix = "%") {
  const n = Number(val || 0);
  const sign = n >= 0 ? "+" : "";
  return `${sign}${n.toFixed(2)}${suffix}`;
}

function fmtVol(v) {
  if (v >= 1e7) return `${(v / 1e7).toFixed(2)}Cr`;
  if (v >= 1e5) return `${(v / 1e5).toFixed(2)}L`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
  return String(v);
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function formatChatMarkdown(text) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br/>");
}

async function apiGet(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  document.getElementById(`tab-${tabName}`).classList.add("active");
  document.querySelector(`.nav-btn[data-tab="${tabName}"]`).classList.add("active");

  if (tabName === "markets") {
    requestAnimationFrame(drawChart);
  } else if (tabName === "sentiment") {
    loadSentiment();
  } else if (tabName === "financials") {
    loadFinancials();
  } else if (tabName === "bi") {
    renderLeaderboard();
  }
}

function renderTickerStrip() {
  const strip = document.getElementById("tickerStrip");
  if (!state.overview) return;
  strip.innerHTML = "";
  for (const stock of state.overview.stocks) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `ticker-pill ${stock.ticker === state.activeTicker ? "active" : ""}`;
    const cls = stock.daily_return_pct >= 0 ? "pos" : "neg";
    const sym = curSym(stock.currency);
    const shortTick = stock.ticker.replace(".NS", "");
    btn.innerHTML = `
      <div class="tp-sym">${shortTick}</div>
      <div class="tp-price">${sym}${stock.close.toFixed(2)}</div>
      <div class="tp-chg ${cls}">${fmtSigned(stock.daily_return_pct)}</div>
    `;
    btn.addEventListener("click", () => {
      state.activeTicker = stock.ticker;
      renderTickerStrip();
      loadStockDetail(stock.ticker);
    });
    strip.appendChild(btn);
  }
}

async function loadStockDetail(ticker) {
  const data = await apiGet(`/api/stocks/${encodeURIComponent(ticker)}?days=${state.days}`);
  state.stockDetail = data;
  state.scrubIndex = null;
  const sym = curSym(data.currency);
  state.currencySymbol = sym;

  const latest = data.latest;
  document.getElementById("heroTicker").textContent = data.ticker;
  document.getElementById("heroSector").textContent = data.sector;
  document.getElementById("heroCompany").textContent = data.company_name;
  document.getElementById("heroPrice").textContent = `${sym}${latest.close.toFixed(2)}`;

  const chgEl = document.getElementById("heroChange");
  const isUp = latest.daily_return_pct >= 0;
  chgEl.className = `hero-change ${isUp ? "pos" : "neg"}`;
  chgEl.textContent = `${fmtSigned(latest.daily_return_pct)} today · ${fmtSigned(data.window_return_pct)} (${state.days}D)`;

  document.getElementById("legendRsi").textContent = latest.rsi_14.toFixed(1);
  document.getElementById("kpiVolume").textContent = fmtVol(latest.volume);
  document.getElementById("kpiVolumeSub").textContent = `${latest.volume_spike_ratio.toFixed(2)}x vs 20D avg`;

  const trendEl = document.getElementById("kpiTrend");
  trendEl.textContent = latest.trend_signal;
  trendEl.className = `kpi-val ${latest.trend_signal === "Bullish" ? "pos" : "neg"}`;
  document.getElementById("kpiTrendSub").textContent = `RSI ${latest.rsi_14.toFixed(1)} · Vol ${latest.volatility_20d_pct.toFixed(1)}%`;

  const sentEl = document.getElementById("kpiSent");
  sentEl.textContent = `${data.avg_sentiment >= 0 ? "+" : ""}${data.avg_sentiment.toFixed(2)}`;
  sentEl.className = `kpi-val ${data.avg_sentiment >= 0.15 ? "pos" : data.avg_sentiment <= -0.15 ? "neg" : ""}`;
  document.getElementById("kpiSentSub").textContent = `${data.bullish_pct.toFixed(0)}% Bullish (${data.news.length} news)`;

  document.getElementById("kpiVal").textContent = `${latest.pe_ratio.toFixed(1)}x P/E`;
  document.getElementById("kpiValSub").textContent = `${sym}${latest.market_cap_b.toFixed(0)}B · Rev ${fmtSigned(latest.revenue_growth_yoy_pct)}`;

  document.getElementById("aiEngineBadge").textContent = data.analysis_engine;
  document.getElementById("aiExecSummary").textContent = data.executive_summary || "No executive summary available.";
  document.getElementById("aiLatestInsight").textContent = data.latest_ai_insight || "No catalyst insight available.";
  document.getElementById("scrubReadout").textContent = "Touch or drag chart to inspect daily OHLC, SMA & RSI";

  drawChart();
}

function drawChart() {
  const canvas = document.getElementById("priceCanvas");
  const detail = state.stockDetail;
  if (!canvas || !detail || !detail.series.length) return;

  const rect = canvas.parentElement.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;

  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.floor(rect.width * dpr);
  canvas.height = Math.floor(rect.height * dpr);
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const sym = state.currencySymbol || "₹";
  const w = rect.width;
  const h = rect.height;
  const pad = { top: 10, right: 8, bottom: 20, left: 52 };
  const plotW = w - pad.left - pad.right;
  const priceH = (h - pad.top - pad.bottom) * 0.76;
  const volTop = pad.top + priceH + 8;
  const volH = (h - pad.top - pad.bottom) * 0.20;

  const series = detail.series;
  const highs = series.map((d) => Math.max(d.high, d.sma_20, d.sma_50));
  const lows = series.map((d) => Math.min(d.low, d.sma_20, d.sma_50));
  const maxP = Math.max(...highs) * 1.01;
  const minP = Math.min(...lows) * 0.99;
  const pRange = Math.max(0.01, maxP - minP);
  const maxV = Math.max(...series.map((d) => d.volume), 1);

  const xAt = (i) => pad.left + (series.length === 1 ? plotW / 2 : (i / (series.length - 1)) * plotW);
  const yAt = (p) => pad.top + ((maxP - p) / pRange) * priceH;

  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = "#1E293B";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#94A3B8";
  ctx.font = "10px system-ui, sans-serif";
  ctx.textAlign = "right";
  for (let g = 0; g <= 3; g++) {
    const val = minP + (g / 3) * pRange;
    const y = yAt(val);
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(w - pad.right, y);
    ctx.stroke();
    ctx.fillText(`${sym}${val.toFixed(0)}`, pad.left - 6, y + 3);
  }

  const barW = Math.max(2, (plotW / series.length) * 0.65);
  series.forEach((d, i) => {
    const x = xAt(i) - barW / 2;
    const bh = (d.volume / maxV) * volH;
    ctx.fillStyle = d.close >= d.open ? "rgba(52, 211, 153, 0.35)" : "rgba(248, 113, 113, 0.35)";
    ctx.fillRect(x, volTop + volH - bh, barW, bh);
  });

  if (state.chartType === "candle") {
    const cw = Math.max(2.5, (plotW / series.length) * 0.6);
    series.forEach((d, i) => {
      const cx = xAt(i);
      const isUp = d.close >= d.open;
      const color = isUp ? "#34D399" : "#F87171";
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(cx, yAt(d.high));
      ctx.lineTo(cx, yAt(d.low));
      ctx.stroke();
      const top = yAt(Math.max(d.open, d.close));
      const bot = yAt(Math.min(d.open, d.close));
      ctx.fillRect(cx - cw / 2, top, cw, Math.max(1.5, bot - top));
    });
  } else {
    const lastUp = series[series.length - 1].close >= series[0].close;
    const lineColor = lastUp ? "#34D399" : "#F87171";
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + priceH);
    grad.addColorStop(0, lastUp ? "rgba(52, 211, 153, 0.25)" : "rgba(248, 113, 113, 0.25)");
    grad.addColorStop(1, "rgba(11, 17, 32, 0)");

    ctx.beginPath();
    series.forEach((d, i) => {
      const x = xAt(i);
      const y = yAt(d.close);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.lineTo(xAt(series.length - 1), pad.top + priceH);
    ctx.lineTo(xAt(0), pad.top + priceH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();
  }

  const drawOverlay = (key, color, dashed = false) => {
    ctx.save();
    if (dashed) ctx.setLineDash([4, 3]);
    ctx.beginPath();
    series.forEach((d, i) => {
      const x = xAt(i);
      const y = yAt(d[key]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.restore();
  };
  drawOverlay("sma_20", "#38BDF8", false);
  drawOverlay("sma_50", "#FBBF24", true);

  ctx.fillStyle = "#64748B";
  ctx.font = "10px system-ui, sans-serif";
  ctx.textAlign = "left";
  ctx.fillText(series[0].date, pad.left, h - 4);
  ctx.textAlign = "right";
  ctx.fillText(series[series.length - 1].date, w - pad.right, h - 4);

  if (state.scrubIndex !== null && series[state.scrubIndex]) {
    const idx = state.scrubIndex;
    const item = series[idx];
    const cx = xAt(idx);
    const cy = yAt(item.close);

    ctx.save();
    ctx.strokeStyle = "rgba(56, 189, 248, 0.7)";
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(cx, pad.top);
    ctx.lineTo(cx, pad.top + priceH);
    ctx.stroke();
    ctx.restore();

    ctx.beginPath();
    ctx.arc(cx, cy, 4, 0, Math.PI * 2);
    ctx.fillStyle = "#38BDF8";
    ctx.fill();

    document.getElementById("scrubReadout").textContent =
      `${item.date} · Close ${sym}${item.close.toFixed(2)} (${fmtSigned(item.daily_return_pct)}) · RSI ${item.rsi_14.toFixed(1)} · Vol ${fmtVol(item.volume)}`;
  }
}

function attachChartScrubbing() {
  const canvas = document.getElementById("priceCanvas");
  const updateFromClientX = (clientX) => {
    const detail = state.stockDetail;
    if (!detail || !detail.series.length) return;
    const rect = canvas.getBoundingClientRect();
    const padLeft = 52;
    const padRight = 8;
    const plotW = Math.max(1, rect.width - padLeft - padRight);
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left - padLeft) / plotW));
    state.scrubIndex = Math.round(ratio * (detail.series.length - 1));
    drawChart();
  };

  canvas.addEventListener("pointerdown", (e) => updateFromClientX(e.clientX));
  canvas.addEventListener("pointermove", (e) => {
    if (e.buttons > 0 || e.pointerType === "touch") updateFromClientX(e.clientX);
  });
}

async function askAssistant(question) {
  const clean = question.trim();
  if (!clean) return;

  const feed = document.getElementById("chatFeed");
  const userMsg = document.createElement("div");
  userMsg.className = "chat-msg user";
  userMsg.innerHTML = `<div class="chat-meta">You</div><div class="chat-bubble">${escapeHtml(clean)}</div>`;
  feed.appendChild(userMsg);

  const thinking = document.createElement("div");
  thinking.className = "chat-msg assistant";
  thinking.innerHTML = `<div class="chat-meta">StockAI Hugging Face LLM</div><div class="chat-bubble muted">Analyzing India Top 50 market data...</div>`;
  feed.appendChild(thinking);
  thinking.scrollIntoView({ behavior: "smooth", block: "end" });

  const sendBtn = document.getElementById("chatSendBtn");
  sendBtn.disabled = true;

  try {
    const res = await fetch("/api/assistant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: clean, focus_ticker: state.activeTicker })
    });
    const data = await res.json();
    const refs = (data.referenced_tickers || []).join(", ");
    thinking.innerHTML = `
      <div class="chat-meta">${escapeHtml(data.engine || "Hugging Face AI")} · Grounded: ${escapeHtml(refs)}</div>
      <div class="chat-bubble">${formatChatMarkdown(data.answer || "No response.")}<div class="chat-disclaimer">${escapeHtml(data.disclaimer || "")}</div></div>
    `;
  } catch {
    thinking.innerHTML = `<div class="chat-meta">StockAI</div><div class="chat-bubble neg">Could not reach AI assistant endpoint.</div>`;
  } finally {
    sendBtn.disabled = false;
    thinking.scrollIntoView({ behavior: "smooth", block: "end" });
  }
}

async function loadSentiment() {
  const tickerParam = state.sentScopeFocusOnly ? state.activeTicker : "ALL";
  const url = `/api/sentiment?ticker=${encodeURIComponent(tickerParam)}&label=${encodeURIComponent(state.sentLabel)}&q=${encodeURIComponent(state.sentQuery)}`;
  const data = await apiGet(url);

  const s = data.summary;
  document.getElementById("sentCountLabel").textContent = `${s.total} stories`;
  const avgEl = document.getElementById("sentAvgScore");
  avgEl.textContent = `${s.avg_sentiment >= 0 ? "+" : ""}${s.avg_sentiment.toFixed(2)}`;
  avgEl.className = `kpi-val ${s.avg_sentiment >= 0.15 ? "pos" : s.avg_sentiment <= -0.15 ? "neg" : ""}`;
  document.getElementById("sentBullCount").textContent = String(s.bullish);
  document.getElementById("sentNeutCount").textContent = String(s.neutral);
  document.getElementById("sentBearCount").textContent = String(s.bearish);

  const total = Math.max(1, s.total);
  const bar = document.getElementById("sentDistBar");
  bar.children[0].style.width = `${(s.bullish / total) * 100}%`;
  bar.children[1].style.width = `${(s.neutral / total) * 100}%`;
  bar.children[2].style.width = `${(s.bearish / total) * 100}%`;

  const catList = document.getElementById("catalystList");
  catList.innerHTML = "";
  for (const cat of data.catalysts.slice(0, 6)) {
    const pct = Math.min(100, Math.max(8, ((cat.avg_sentiment + 1) / 2) * 100));
    const color = cat.avg_sentiment >= 0.15 ? "#34D399" : cat.avg_sentiment <= -0.15 ? "#F87171" : "#94A3B8";
    const div = document.createElement("div");
    div.className = "catalyst-row";
    div.innerHTML = `
      <div class="catalyst-top">
        <span>${cat.catalyst} <span class="muted">(${cat.count})</span></span>
        <span style="color:${color};font-weight:700;">${cat.avg_sentiment >= 0 ? "+" : ""}${cat.avg_sentiment.toFixed(2)}</span>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${color};"></div></div>
    `;
    catList.appendChild(div);
  }

  const feed = document.getElementById("newsFeedList");
  feed.innerHTML = "";
  if (!data.items.length) {
    feed.innerHTML = `<div class="card-block muted">No news items match the current filters.</div>`;
    return;
  }

  for (const item of data.items) {
    const cls = item.sentiment_label === "Bullish" ? "badge-bull" : item.sentiment_label === "Bearish" ? "badge-bear" : "badge-neut";
    const card = document.createElement("article");
    card.className = "news-card";
    card.innerHTML = `
      <div class="news-badges">
        <span class="pill ${cls}">${item.sentiment_label} (${item.sentiment_score >= 0 ? "+" : ""}${item.sentiment_score.toFixed(2)})</span>
        <span class="pill">${item.ticker} · ${item.catalyst_category}</span>
        <span class="muted" style="font-size:0.72rem;">${item.date} · ${item.news_source}</span>
      </div>
      <div class="news-headline">${item.headline}</div>
      <div class="news-insight">💡 ${item.ai_insight}</div>
    `;
    feed.appendChild(card);
  }
}

async function loadFinancials() {
  const data = await apiGet(`/api/financials?sector=${encodeURIComponent(state.finSector)}`);

  const sectorChips = document.getElementById("sectorChips");
  if (state.overview && !sectorChips.children.length) {
    const sectors = ["All", ...state.overview.sectors];
    for (const sec of sectors) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `chip ${sec === state.finSector ? "active" : ""}`;
      btn.textContent = sec;
      btn.addEventListener("click", () => {
        state.finSector = sec;
        sectorChips.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.textContent === sec));
        loadFinancials();
      });
      sectorChips.appendChild(btn);
    }
  }

  const secCards = document.getElementById("sectorCards");
  secCards.innerHTML = "";
  for (const s of data.sectors) {
    const div = document.createElement("div");
    div.className = "sector-mini";
    div.innerHTML = `
      <div style="font-weight:700;font-size:0.82rem;">${s.sector}</div>
      <div class="muted" style="font-size:0.72rem;margin-top:3px;">MCap ₹${s.total_market_cap_b.toFixed(0)}B · ${s.count} stocks</div>
      <div style="font-size:0.76rem;margin-top:5px;">P/E ${s.avg_pe.toFixed(1)}x · Margin <span class="pos">${s.avg_margin_pct.toFixed(1)}%</span></div>
    `;
    secCards.appendChild(div);
  }

  const sorted = [...data.companies].sort((a, b) => Number(b[state.finSort]) - Number(a[state.finSort]));
  const list = document.getElementById("companyScreenerList");
  list.innerHTML = "";
  for (const c of sorted) {
    const card = document.createElement("article");
    card.className = "screener-card";
    const retCls = c.period_return_pct >= 0 ? "pos" : "neg";
    const sym = curSym(c.currency);
    card.innerHTML = `
      <div class="sc-top">
        <div>
          <strong style="font-size:0.95rem;">${c.ticker}</strong>
          <span class="muted" style="font-size:0.76rem;margin-left:5px;">${c.company_name}</span>
        </div>
        <div style="text-align:right;">
          <strong>${sym}${c.close.toFixed(2)}</strong>
          <span class="${retCls}" style="font-size:0.76rem;margin-left:5px;">${fmtSigned(c.period_return_pct)}</span>
        </div>
      </div>
      <div class="sc-metrics">
        <div><div class="sc-m-lbl">MCap</div><strong>${sym}${c.market_cap_b.toFixed(0)}B</strong></div>
        <div><div class="sc-m-lbl">P/E</div><strong>${c.pe_ratio.toFixed(1)}x</strong></div>
        <div><div class="sc-m-lbl">Rev YoY</div><strong class="pos">${c.revenue_growth_yoy_pct.toFixed(1)}%</strong></div>
        <div><div class="sc-m-lbl">AI Sent</div><strong>${c.avg_sentiment >= 0 ? "+" : ""}${c.avg_sentiment.toFixed(2)}</strong></div>
      </div>
    `;
    card.addEventListener("click", () => {
      state.activeTicker = c.ticker;
      renderTickerStrip();
      switchTab("markets");
      loadStockDetail(c.ticker);
    });
    list.appendChild(card);
  }
}

function renderLeaderboard() {
  if (!state.overview) return;
  const list = document.getElementById("leaderboardList");
  list.innerHTML = "";
  const sorted = [...state.overview.stocks].sort((a, b) => b.period_return_pct - a.period_return_pct).slice(0, 15);
  const maxAbs = Math.max(...sorted.map((s) => Math.abs(s.period_return_pct)), 1);

  for (const s of sorted) {
    const isPos = s.period_return_pct >= 0;
    const widthPct = Math.max(6, (Math.abs(s.period_return_pct) / maxAbs) * 100);
    const color = isPos ? "#34D399" : "#F87171";
    const row = document.createElement("div");
    row.className = "lb-row";
    row.innerHTML = `
      <div class="lb-top">
        <span>${s.ticker} <span class="muted" style="font-weight:400;">(${s.sector})</span></span>
        <span style="color:${color};">${fmtSigned(s.period_return_pct)}</span>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${widthPct}%;background:${color};"></div></div>
    `;
    list.appendChild(row);
  }
}

async function bootstrap() {
  try {
    state.overview = await apiGet("/api/overview");
    if (state.overview.stocks.length && !state.overview.stocks.some((s) => s.ticker === state.activeTicker)) {
      state.activeTicker = state.overview.stocks[0].ticker;
    }
    document.getElementById("lastLoadedText").textContent = `${state.overview.count} Top Indian Equities · ${state.overview.last_loaded.slice(11, 16)}`;
    renderTickerStrip();
    await loadStockDetail(state.activeTicker);
  } catch {
    showToast("Failed to load market API");
  }
}

function bindEvents() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("#timeframeGroup .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#timeframeGroup .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.days = Number(btn.dataset.days);
      loadStockDetail(state.activeTicker);
    });
  });

  document.querySelectorAll("#chartTypeGroup .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#chartTypeGroup .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.chartType = btn.dataset.type;
      drawChart();
    });
  });

  document.getElementById("askFocusBtn").addEventListener("click", () => {
    switchTab("assistant");
    askAssistant(`Analyze ${state.activeTicker} with technicals, fundamentals, and latest AI sentiment.`);
  });

  document.getElementById("chatForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("chatInput");
    const q = inp.value;
    inp.value = "";
    askAssistant(q);
  });

  document.querySelectorAll("#quickPrompts .chip").forEach((chip) => {
    chip.addEventListener("click", () => askAssistant(chip.dataset.q));
  });

  document.querySelectorAll("#sentLabelChips .chip[data-label]").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#sentLabelChips .chip[data-label]").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.sentLabel = chip.dataset.label;
      loadSentiment();
    });
  });

  document.getElementById("sentTickerToggle").addEventListener("click", (e) => {
    state.sentScopeFocusOnly = !state.sentScopeFocusOnly;
    e.target.classList.toggle("active", state.sentScopeFocusOnly);
    e.target.textContent = state.sentScopeFocusOnly ? `Focus: ${state.activeTicker.replace(".NS", "")}` : "Focus: All";
    loadSentiment();
  });

  document.getElementById("sentSearchInput").addEventListener("input", (e) => {
    state.sentQuery = e.target.value;
    clearTimeout(window.__searchTimer);
    window.__searchTimer = setTimeout(loadSentiment, 180);
  });

  document.getElementById("finSortSelect").addEventListener("change", (e) => {
    state.finSort = e.target.value;
    loadFinancials();
  });

  document.getElementById("refreshBtn").addEventListener("click", async () => {
    const btn = document.getElementById("refreshBtn");
    btn.textContent = "Refreshing...";
    btn.disabled = true;
    try {
      await fetch("/api/refresh", { method: "POST" });
      await bootstrap();
      showToast("India Top 50 data refreshed");
    } catch {
      showToast("Refresh failed");
    } finally {
      btn.textContent = "↻ Refresh";
      btn.disabled = false;
    }
  });

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    state.deferredPrompt = e;
    document.getElementById("installBtn").classList.remove("hidden");
  });

  document.getElementById("installBtn").addEventListener("click", async () => {
    if (!state.deferredPrompt) return;
    state.deferredPrompt.prompt();
    await state.deferredPrompt.userChoice;
    state.deferredPrompt = null;
    document.getElementById("installBtn").classList.add("hidden");
  });

  window.addEventListener("resize", () => requestAnimationFrame(drawChart));
  attachChartScrubbing();
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

bindEvents();
bootstrap();
