const state = {
  overview: null,
  activeGroup: "All",
  tickerFilter: "",
  activeTicker: "RELIANCE.NS",
  days: 65,
  chartType: "line",
  showBB: false,
  showMACD: false,
  stockDetail: null,
  sentLabel: "ALL",
  sentScopeFocusOnly: false,
  sentQuery: "",
  finGroup: "All",
  finSector: "All",
  finSort: "market_cap_b",
  deferredPrompt: null,
  scrubIndex: null,
  currencySymbol: "₹",
  watchlistSet: new Set(),
  autoSpeak: false,
  recognition: null,
  listening: false,
  micLang: "en-IN",
  chatHistory: []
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

function fmtMoney(val, sym = "₹") {
  return `${sym}${Number(val || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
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

function speakText(text, langHint) {
  if (!("speechSynthesis" in window)) {
    showToast("Speech playback not supported on this browser");
    return;
  }
  window.speechSynthesis.cancel();
  const clean = String(text).replace(/\*\*/g, "").replace(/[₹]/g, "Rupees ");
  const utter = new SpeechSynthesisUtterance(clean);
  const hasTamil = /[\u0B80-\u0BFF]/.test(clean);
  utter.lang = hasTamil || langHint === "tamil" ? "ta-IN" : "en-IN";
  utter.rate = 1.02;
  window.speechSynthesis.speak(utter);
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
  } else if (tabName === "portfolio") {
    loadPortfolioTab();
  } else if (tabName === "sentiment") {
    loadSentiment();
  } else if (tabName === "financials") {
    loadFinancials();
  }
}

function renderTickerStrip() {
  const strip = document.getElementById("tickerStrip");
  if (!state.overview) return;
  strip.innerHTML = "";
  const q = state.tickerFilter.trim().toLowerCase();
  const filtered = state.overview.stocks.filter((stock) => {
    if (state.activeGroup !== "All" && stock.market_group !== state.activeGroup) return false;
    if (q && !stock.ticker.toLowerCase().includes(q) && !stock.company_name.toLowerCase().includes(q) && !stock.sector.toLowerCase().includes(q)) return false;
    return true;
  });

  if (!filtered.length) {
    strip.innerHTML = `<div class="muted" style="font-size:0.8rem;padding:8px;">No matching stocks or commodities.</div>`;
    return;
  }

  for (const stock of filtered) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `ticker-pill ${stock.ticker === state.activeTicker ? "active" : ""}`;
    const cls = stock.daily_return_pct >= 0 ? "pos" : "neg";
    const sym = curSym(stock.currency);
    const shortTick = stock.ticker.replace(".NS", "");
    const star = state.watchlistSet.has(stock.ticker) ? "★ " : "";
    btn.innerHTML = `
      <div class="tp-sym">${star}${shortTick}</div>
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

function updateWatchButton() {
  const btn = document.getElementById("watchToggleBtn");
  const watched = state.watchlistSet.has(state.activeTicker);
  btn.textContent = watched ? "★ Watched" : "☆ Watch";
  btn.classList.toggle("watched", watched);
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
  updateWatchButton();

  const chgEl = document.getElementById("heroChange");
  const isUp = latest.daily_return_pct >= 0;
  chgEl.className = `hero-change ${isUp ? "pos" : "neg"}`;
  chgEl.textContent = `${fmtSigned(latest.daily_return_pct)} today · ${fmtSigned(data.window_return_pct)} (${state.days}D)`;

  const sup = Number(latest.support_20d || latest.low).toFixed(0);
  const res = Number(latest.resistance_20d || latest.high).toFixed(0);
  document.getElementById("legendRsi") && (document.getElementById("legendRsi").textContent = latest.rsi_14.toFixed(1));
  document.getElementById("legendSupRes").textContent = `${sym}${sup} / ${sym}${res}`;

  document.getElementById("kpiVolume").textContent = fmtVol(latest.volume);
  document.getElementById("kpiVolumeSub").textContent = `${latest.volume_spike_ratio.toFixed(2)}x vs 20D avg`;

  const macdVal = Number(latest.macd || 0);
  const macdSig = Number(latest.macd_signal || 0);
  const trendEl = document.getElementById("kpiTrend");
  trendEl.textContent = `${latest.trend_signal} · RSI ${latest.rsi_14.toFixed(0)}`;
  trendEl.className = `kpi-val ${latest.trend_signal === "Bullish" ? "pos" : "neg"}`;
  document.getElementById("kpiTrendSub").textContent = `MACD ${macdVal >= 0 ? "+" : ""}${macdVal.toFixed(2)} (Sig ${macdSig >= 0 ? "+" : ""}${macdSig.toFixed(2)})`;

  const sentEl = document.getElementById("kpiSent");
  sentEl.textContent = `${data.avg_sentiment >= 0 ? "+" : ""}${data.avg_sentiment.toFixed(2)}`;
  sentEl.className = `kpi-val ${data.avg_sentiment >= 0.15 ? "pos" : data.avg_sentiment <= -0.15 ? "neg" : ""}`;
  document.getElementById("kpiSentSub").textContent = `${data.bullish_pct.toFixed(0)}% Bullish (${data.news.length} news)`;

  document.getElementById("kpiVal").textContent = `${latest.pe_ratio.toFixed(1)}x P/E`;
  document.getElementById("kpiValSub").textContent = `${sym}${latest.market_cap_b.toFixed(0)}B · Rev ${fmtSigned(latest.revenue_growth_yoy_pct)}`;

  document.getElementById("aiEngineBadge").textContent = data.analysis_engine;
  document.getElementById("aiExecSummary").textContent = data.executive_summary || "No executive summary available.";
  document.getElementById("aiLatestInsight").textContent = data.latest_ai_insight || "No catalyst insight available.";
  document.getElementById("scrubReadout").textContent = "Touch or drag chart to inspect daily OHLC, SMA, BB & MACD";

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
  const priceH = (h - pad.top - pad.bottom) * 0.72;
  const subTop = pad.top + priceH + 8;
  const subH = (h - pad.top - pad.bottom) * 0.24;

  const series = detail.series;
  const highs = series.map((d) => Math.max(d.high, d.sma_20, d.sma_50, state.showBB ? (d.bb_upper || d.high) : d.high));
  const lows = series.map((d) => Math.min(d.low, d.sma_20, d.sma_50, state.showBB ? (d.bb_lower || d.low) : d.low));
  const maxP = Math.max(...highs) * 1.01;
  const minP = Math.min(...lows) * 0.99;
  const pRange = Math.max(0.01, maxP - minP);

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

  // Bollinger Bands shaded envelope
  if (state.showBB) {
    ctx.save();
    ctx.beginPath();
    series.forEach((d, i) => {
      const x = xAt(i);
      const y = yAt(d.bb_upper || d.high);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    for (let i = series.length - 1; i >= 0; i--) {
      ctx.lineTo(xAt(i), yAt(series[i].bb_lower || series[i].low));
    }
    ctx.closePath();
    ctx.fillStyle = "rgba(167, 139, 250, 0.12)";
    ctx.fill();

    const drawBand = (key) => {
      ctx.beginPath();
      series.forEach((d, i) => {
        const y = yAt(d[key] || d.close);
        if (i === 0) ctx.moveTo(xAt(i), y);
        else ctx.lineTo(xAt(i), y);
      });
      ctx.strokeStyle = "rgba(167, 139, 250, 0.55)";
      ctx.lineWidth = 1;
      ctx.stroke();
    };
    drawBand("bb_upper");
    drawBand("bb_lower");
    ctx.restore();
  }

  // Sub-panel: MACD or Volume
  const barW = Math.max(2, (plotW / series.length) * 0.65);
  if (state.showMACD) {
    const macds = series.map((d) => Number(d.macd || 0));
    const sigs = series.map((d) => Number(d.macd_signal || 0));
    const hists = series.map((d) => Number(d.macd_hist || 0));
    const maxAbsM = Math.max(0.5, ...macds.map(Math.abs), ...sigs.map(Math.abs), ...hists.map(Math.abs));
    const midY = subTop + subH / 2;
    const yM = (v) => midY - (v / maxAbsM) * (subH * 0.45);

    ctx.strokeStyle = "#334155";
    ctx.beginPath();
    ctx.moveTo(pad.left, midY);
    ctx.lineTo(w - pad.right, midY);
    ctx.stroke();

    series.forEach((d, i) => {
      const hv = Number(d.macd_hist || 0);
      const yTop = hv >= 0 ? yM(hv) : midY;
      const bh = Math.abs(yM(hv) - midY);
      ctx.fillStyle = hv >= 0 ? "rgba(52, 211, 153, 0.45)" : "rgba(248, 113, 113, 0.45)";
      ctx.fillRect(xAt(i) - barW / 2, yTop, barW, Math.max(1, bh));
    });

    const drawSubLine = (arr, color) => {
      ctx.beginPath();
      arr.forEach((v, i) => {
        if (i === 0) ctx.moveTo(xAt(i), yM(v));
        else ctx.lineTo(xAt(i), yM(v));
      });
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.3;
      ctx.stroke();
    };
    drawSubLine(macds, "#38BDF8");
    drawSubLine(sigs, "#FBBF24");
  } else {
    const maxV = Math.max(...series.map((d) => d.volume), 1);
    series.forEach((d, i) => {
      const x = xAt(i) - barW / 2;
      const bh = (d.volume / maxV) * subH;
      ctx.fillStyle = d.close >= d.open ? "rgba(52, 211, 153, 0.35)" : "rgba(248, 113, 113, 0.35)";
      ctx.fillRect(x, subTop + subH - bh, barW, bh);
    });
  }

  // Price series
  if (state.chartType === "candle") {
    const cw = Math.max(2.5, (plotW / series.length) * 0.6);
    series.forEach((d, i) => {
      const cx = xAt(i);
      const color = d.close >= d.open ? "#34D399" : "#F87171";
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
      if (i === 0) ctx.moveTo(xAt(i), yAt(d.close));
      else ctx.lineTo(xAt(i), yAt(d.close));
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
      if (i === 0) ctx.moveTo(xAt(i), yAt(d[key]));
      else ctx.lineTo(xAt(i), yAt(d[key]));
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
      `${item.date} · ${sym}${item.close.toFixed(2)} (${fmtSigned(item.daily_return_pct)}) · RSI ${item.rsi_14.toFixed(1)} · MACD ${Number(item.macd || 0).toFixed(2)}`;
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

async function runBacktest() {
  const btn = document.getElementById("runBacktestBtn");
  const strategy = document.getElementById("btStrategySelect").value;
  const capital = Number(document.getElementById("btCapitalInput").value || 100000);
  const out = document.getElementById("backtestResult");
  btn.disabled = true;
  out.textContent = "Simulating historical trades...";
  try {
    const res = await fetch("/api/backtest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: state.activeTicker, strategy, initial_capital: capital })
    });
    const data = await res.json();
    const sym = curSym(data.currency);
    const retCls = data.total_return_pct >= 0 ? "pos" : "neg";
    const alphaCls = data.alpha_vs_hold_pct >= 0 ? "pos" : "neg";
    out.innerHTML = `
      <div><strong>${data.ticker}</strong> (${data.strategy.replace("_", " ")})</div>
      <div class="bt-grid">
        <div><div class="sc-m-lbl">Strategy</div><strong class="${retCls}">${fmtSigned(data.total_return_pct)}</strong></div>
        <div><div class="sc-m-lbl">Buy &amp; Hold</div><strong>${fmtSigned(data.buy_hold_return_pct)}</strong></div>
        <div><div class="sc-m-lbl">Final Value</div><strong>${fmtMoney(data.final_value, sym)}</strong></div>
        <div><div class="sc-m-lbl">Alpha</div><strong class="${alphaCls}">${fmtSigned(data.alpha_vs_hold_pct)}</strong></div>
        <div><div class="sc-m-lbl">Win Rate</div><strong>${data.win_rate_pct}%</strong></div>
        <div><div class="sc-m-lbl">Max DD</div><strong class="neg">-${data.max_drawdown_pct}%</strong></div>
      </div>
    `;
  } catch {
    out.textContent = "Backtest failed.";
  } finally {
    btn.disabled = false;
  }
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
  thinking.innerHTML = `<div class="chat-meta">Stock AI Analysis · Hugging Face LLM</div><div class="chat-bubble muted">Thinking with Hugging Face LLM...</div>`;
  feed.appendChild(thinking);
  thinking.scrollIntoView({ behavior: "smooth", block: "end" });

  const sendBtn = document.getElementById("chatSendBtn");
  sendBtn.disabled = true;

  try {
    const res = await fetch("/api/assistant", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: clean,
        focus_ticker: state.activeTicker,
        history: state.chatHistory.slice(-4)
      })
    });
    const data = await res.json();
    const refs = (data.referenced_tickers || []).join(", ");
    const answerText = data.answer || "No response.";
    state.chatHistory.push({ role: "user", content: clean });
    state.chatHistory.push({ role: "assistant", content: answerText });
    if (state.chatHistory.length > 10) state.chatHistory = state.chatHistory.slice(-10);

    const metaParts = [data.engine || "Hugging Face AI", data.language_detected || "auto"];
    if (refs) metaParts.push(`Assets: ${refs}`);
    const discHtml = data.disclaimer ? `<div class="chat-disclaimer">${escapeHtml(data.disclaimer)}</div>` : "";
    thinking.innerHTML = `
      <div class="chat-meta">${escapeHtml(metaParts.join(" · "))}</div>
      <div class="chat-bubble">${formatChatMarkdown(answerText)}${discHtml}<button type="button" class="speak-btn">🔊 Listen</button></div>
    `;
    thinking.querySelector(".speak-btn").addEventListener("click", () => speakText(answerText, data.language_detected));
    if (state.autoSpeak) speakText(answerText, data.language_detected);
  } catch {
    thinking.innerHTML = `<div class="chat-meta">Stock AI Analysis</div><div class="chat-bubble neg">Could not reach AI assistant endpoint.</div>`;
  } finally {
    sendBtn.disabled = false;
    thinking.scrollIntoView({ behavior: "smooth", block: "end" });
  }
}

function setupVoiceInput() {
  const micBtn = document.getElementById("micBtn");
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    micBtn.addEventListener("click", () => showToast("Voice mic requires Chrome/Edge HTTPS or localhost"));
    return;
  }

  const rec = new SpeechRec();
  rec.lang = "en-IN";
  rec.interimResults = false;
  rec.maxAlternatives = 1;

  rec.onresult = (event) => {
    const transcript = event.results[0][0].transcript;
    document.getElementById("chatInput").value = transcript;
    askAssistant(transcript);
  };
  rec.onerror = () => {
    state.listening = false;
    micBtn.classList.remove("listening");
    showToast("Could not capture voice — try typing or check mic permission");
  };
  rec.onend = () => {
    state.listening = false;
    micBtn.classList.remove("listening");
  };

  micBtn.addEventListener("click", () => {
    if (state.listening) {
      rec.stop();
      return;
    }
    rec.lang = state.micLang;
    state.listening = true;
    micBtn.classList.add("listening");
    rec.start();
  });
}

async function syncWatchlistSet() {
  try {
    const wl = await apiGet("/api/watchlist");
    state.watchlistSet = new Set((wl.items || []).map((i) => i.ticker));
    renderTickerStrip();
    updateWatchButton();
  } catch {
    // ignore
  }
}

async function loadPortfolioTab() {
  const [pf, wl, al] = await Promise.all([
    apiGet("/api/portfolio"),
    apiGet("/api/watchlist"),
    apiGet("/api/alerts"),
  ]);
  state.watchlistSet = new Set((wl.items || []).map((i) => i.ticker));

  // Populate dropdowns once
  if (state.overview) {
    for (const selId of ["pfTickerSelect", "wlTickerSelect"]) {
      const sel = document.getElementById(selId);
      if (!sel.children.length) {
        for (const s of state.overview.stocks) {
          const opt = document.createElement("option");
          opt.value = s.ticker;
          opt.textContent = `${s.ticker} (₹${s.close.toFixed(2)})`;
          sel.appendChild(opt);
        }
      }
    }
  }

  const sum = pf.summary;
  document.getElementById("pfCurrentVal").textContent = fmtMoney(sum.current_value, "₹");
  document.getElementById("pfInvestedSub").textContent = `Invested: ${fmtMoney(sum.total_invested, "₹")} (${sum.holdings_count} stocks)`;

  const pnlEl = document.getElementById("pfTotalPnl");
  pnlEl.textContent = `${sum.total_pnl >= 0 ? "+" : ""}${fmtMoney(sum.total_pnl, "₹")} (${fmtSigned(sum.total_pnl_pct)})`;
  pnlEl.className = `kpi-val ${sum.total_pnl >= 0 ? "pos" : "neg"}`;

  const dayEl = document.getElementById("pfDayPnl");
  dayEl.textContent = `Day P&L: ${sum.day_pnl >= 0 ? "+" : ""}${fmtMoney(sum.day_pnl, "₹")}`;
  dayEl.className = `kpi-sub ${sum.day_pnl >= 0 ? "pos" : "neg"}`;

  const hList = document.getElementById("holdingsList");
  hList.innerHTML = "";
  if (!pf.holdings.length) {
    hList.innerHTML = `<div class="card-block muted">No holdings yet. Add your first NIFTY 50 stock above to track live P&amp;L.</div>`;
  } else {
    for (const h of pf.holdings) {
      const sym = curSym(h.currency);
      const cls = h.pnl >= 0 ? "pos" : "neg";
      const card = document.createElement("article");
      card.className = "screener-card";
      card.innerHTML = `
        <div class="sc-top">
          <div><strong>${h.ticker}</strong> <span class="muted" style="font-size:0.76rem;">Qty ${h.quantity} · Avg ${sym}${h.buy_price.toFixed(2)}</span></div>
          <button type="button" class="del-btn" data-id="${h.id}">Remove</button>
        </div>
        <div class="sc-metrics">
          <div><div class="sc-m-lbl">LTP</div><strong>${sym}${h.current_price.toFixed(2)}</strong></div>
          <div><div class="sc-m-lbl">Value</div><strong>${fmtMoney(h.current_value, sym)}</strong></div>
          <div><div class="sc-m-lbl">P&amp;L</div><strong class="${cls}">${h.pnl >= 0 ? "+" : ""}${sym}${h.pnl.toFixed(0)}</strong></div>
          <div><div class="sc-m-lbl">Return</div><strong class="${cls}">${fmtSigned(h.pnl_pct)}</strong></div>
        </div>
      `;
      card.querySelector(".del-btn").addEventListener("click", async (e) => {
        e.stopPropagation();
        await fetch(`/api/portfolio/${h.id}`, { method: "DELETE" });
        loadPortfolioTab();
      });
      card.addEventListener("click", () => {
        state.activeTicker = h.ticker;
        renderTickerStrip();
        switchTab("markets");
        loadStockDetail(h.ticker);
      });
      hList.appendChild(card);
    }
  }

  const wlList = document.getElementById("watchlistList");
  wlList.innerHTML = "";
  for (const w of wl.items) {
    const sym = curSym(w.currency);
    const cls = w.daily_return_pct >= 0 ? "pos" : "neg";
    const row = document.createElement("div");
    row.className = "alert-row";
    const targetText = w.target_price ? ` · Target ${sym}${w.target_price.toFixed(0)} ${w.target_triggered ? "🔥 HIT" : ""}` : "";
    row.innerHTML = `
      <div class="sc-top" style="margin-bottom:0;">
        <div>
          <strong>${w.ticker}</strong> <span class="${cls}" style="font-size:0.78rem;">${sym}${w.close.toFixed(2)} (${fmtSigned(w.daily_return_pct)})</span>
          <div class="muted" style="font-size:0.72rem;">RSI ${w.rsi_14.toFixed(1)} · ${w.trend_signal}${targetText}</div>
        </div>
        <button type="button" class="del-btn">✕</button>
      </div>
    `;
    row.querySelector(".del-btn").addEventListener("click", async (e) => {
      e.stopPropagation();
      await fetch(`/api/watchlist/${encodeURIComponent(w.ticker)}`, { method: "DELETE" });
      loadPortfolioTab();
      renderTickerStrip();
    });
    row.addEventListener("click", () => {
      state.activeTicker = w.ticker;
      renderTickerStrip();
      switchTab("markets");
      loadStockDetail(w.ticker);
    });
    wlList.appendChild(row);
  }

  document.getElementById("alertBadgeCount").textContent = `${al.count} Alerts`;
  const alList = document.getElementById("smartAlertsList");
  alList.innerHTML = "";
  for (const a of al.alerts.slice(0, 15)) {
    const div = document.createElement("div");
    div.className = `alert-row alert-${a.severity}`;
    div.innerHTML = `
      <div style="font-size:0.82rem;font-weight:700;">${escapeHtml(a.title)}</div>
      <div class="muted" style="font-size:0.74rem;">${escapeHtml(a.detail)}</div>
    `;
    div.addEventListener("click", () => {
      state.activeTicker = a.ticker;
      renderTickerStrip();
      switchTab("markets");
      loadStockDetail(a.ticker);
    });
    alList.appendChild(div);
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
      <div class="news-headline">${escapeHtml(item.headline)}</div>
      <div class="news-insight">💡 ${escapeHtml(item.ai_insight)}</div>
    `;
    feed.appendChild(card);
  }
}

async function loadFinancials() {
  const data = await apiGet(`/api/financials?sector=${encodeURIComponent(state.finSector)}&group=${encodeURIComponent(state.finGroup)}`);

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
      <div class="muted" style="font-size:0.72rem;margin-top:3px;">MCap ${s.total_market_cap_b.toFixed(0)}B · ${s.count} assets</div>
      <div style="font-size:0.76rem;margin-top:5px;">P/E ${s.avg_pe.toFixed(1)}x · Margin <span class="pos">${s.avg_margin_pct.toFixed(1)}%</span></div>
    `;
    secCards.appendChild(div);
  }

  renderLeaderboard(data.companies);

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

function renderLeaderboard(customList) {
  const source = customList || (state.overview ? state.overview.stocks : []);
  if (!source.length) return;
  const list = document.getElementById("leaderboardList");
  list.innerHTML = "";
  const sorted = [...source].sort((a, b) => b.period_return_pct - a.period_return_pct).slice(0, 10);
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
    const [ov, wl] = await Promise.all([
      apiGet("/api/overview"),
      apiGet("/api/watchlist").catch(() => ({ items: [] }))
    ]);
    state.overview = ov;
    state.watchlistSet = new Set((wl.items || []).map((i) => i.ticker));
    if (state.overview.stocks.length && !state.overview.stocks.some((s) => s.ticker === state.activeTicker)) {
      state.activeTicker = state.overview.stocks[0].ticker;
    }
    document.getElementById("lastLoadedText").textContent = `${state.overview.count} Assets (India 50 · US 100 · Metals) · ${state.overview.last_loaded.slice(11, 16)}`;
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

  document.querySelectorAll("#marketGroupChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#marketGroupChips .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.activeGroup = chip.dataset.group;
      renderTickerStrip();
      const firstMatch = state.overview && state.overview.stocks.find((s) => state.activeGroup === "All" || s.market_group === state.activeGroup);
      if (firstMatch) {
        state.activeTicker = firstMatch.ticker;
        renderTickerStrip();
        loadStockDetail(firstMatch.ticker);
      }
    });
  });

  document.getElementById("tickerSearchInput").addEventListener("input", (e) => {
    state.tickerFilter = e.target.value;
    renderTickerStrip();
  });

  document.querySelectorAll("#finGroupChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#finGroupChips .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.finGroup = chip.dataset.group;
      loadFinancials();
    });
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

  document.getElementById("bbToggleBtn").addEventListener("click", (e) => {
    state.showBB = !state.showBB;
    e.target.classList.toggle("active", state.showBB);
    drawChart();
  });

  document.getElementById("macdToggleBtn").addEventListener("click", (e) => {
    state.showMACD = !state.showMACD;
    e.target.classList.toggle("active", state.showMACD);
    drawChart();
  });

  document.getElementById("watchToggleBtn").addEventListener("click", async () => {
    const t = state.activeTicker;
    if (state.watchlistSet.has(t)) {
      await fetch(`/api/watchlist/${encodeURIComponent(t)}`, { method: "DELETE" });
      state.watchlistSet.delete(t);
      showToast(`Removed ${t} from Watchlist`);
    } else {
      await fetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker: t })
      });
      state.watchlistSet.add(t);
      showToast(`Added ${t} to Watchlist`);
    }
    updateWatchButton();
    renderTickerStrip();
  });

  document.getElementById("runBacktestBtn").addEventListener("click", runBacktest);

  document.getElementById("askFocusBtn").addEventListener("click", () => {
    switchTab("assistant");
    askAssistant(`Analyze ${state.activeTicker} with technicals, MACD, fundamentals, and latest AI sentiment.`);
  });

  document.getElementById("micLangToggle").addEventListener("click", (e) => {
    state.micLang = state.micLang === "en-IN" ? "ta-IN" : "en-IN";
    e.target.textContent = state.micLang === "ta-IN" ? "🎙 தமிழ்" : "🎙 EN/Tanglish";
  });

  document.getElementById("autoSpeakToggle").addEventListener("click", (e) => {
    state.autoSpeak = !state.autoSpeak;
    e.target.classList.toggle("active", state.autoSpeak);
    e.target.textContent = state.autoSpeak ? "🔊 On" : "🔊 Off";
    if (!state.autoSpeak && "speechSynthesis" in window) window.speechSynthesis.cancel();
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

  document.getElementById("addHoldingForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const ticker = document.getElementById("pfTickerSelect").value;
    const quantity = Number(document.getElementById("pfQtyInput").value);
    const buy_price = Number(document.getElementById("pfBuyInput").value);
    await fetch("/api/portfolio", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker, quantity, buy_price })
    });
    document.getElementById("pfQtyInput").value = "";
    document.getElementById("pfBuyInput").value = "";
    showToast(`Added ${ticker} to Portfolio`);
    loadPortfolioTab();
  });

  document.getElementById("addWatchForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const ticker = document.getElementById("wlTickerSelect").value;
    const targetRaw = document.getElementById("wlTargetInput").value;
    await fetch("/api/watchlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker, target_price: targetRaw ? Number(targetRaw) : null, condition: "above" })
    });
    document.getElementById("wlTargetInput").value = "";
    showToast(`Saved ${ticker} target`);
    loadPortfolioTab();
    renderTickerStrip();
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
    btn.textContent = "Syncing...";
    btn.disabled = true;
    try {
      await fetch("/api/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "live", include_rss: true })
      });
      await bootstrap();
      showToast("Live NSE + RSS + FinBERT synced!");
    } catch {
      showToast("Sync failed");
    } finally {
      btn.textContent = "↻ Live";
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
  setupVoiceInput();
}

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

bindEvents();
bootstrap();
