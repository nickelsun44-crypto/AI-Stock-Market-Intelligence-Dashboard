const state = {
  user: null,
  token: localStorage.getItem("aistock_token") || "",
  profileLoading: false,
  authMode: "login",
  authMethod: "otp",
  otpSession: null,
  otpCountdownTimer: null,
  socialProvider: "google",
  offlineMode: localStorage.getItem("aistock_offline") === "1",
  settings: (() => {
    try {
      const saved = JSON.parse(localStorage.getItem("aistock_settings") || "{}");
      return {
        realtime_alerts: saved.realtime_alerts !== undefined ? Boolean(saved.realtime_alerts) : true,
        notifications: saved.notifications !== undefined ? Boolean(saved.notifications) : true,
        default_currency: saved.default_currency === "USD" ? "USD" : "INR",
        chart_animations: saved.chart_animations !== undefined ? Boolean(saved.chart_animations) : true
      };
    } catch {
      return { realtime_alerts: true, notifications: true, default_currency: "INR", chart_animations: true };
    }
  })(),
  overview: null,
  activeGroup: "All",
  tickerFilter: "",
  activeTicker: "RELIANCE.NS",
  days: 180,
  zoomCount: 65,
  zoomOffset: 0,
  chartType: "line",
  showBB: false,
  showMACD: false,
  stockDetail: null,
  stockCache: {},
  sentLabel: "ALL",
  sentScopeFocusOnly: false,
  sentQuery: "",
  finGroup: "All",
  finSector: "All",
  finSort: "market_cap_b",
  deferredPrompt: null,
  scrubIndex: null,
  zoomModalOpen: false,
  currencySymbol: "₹",
  watchlistSet: new Set(),
  autoSpeak: false,
  recognition: null,
  listening: false,
  micLang: "en-IN",
  orbOpen: false,
  orbAutoLoop: true,
  orbMuted: false,
  chatHistory: [],
  currentTab: "markets",
  navHistory: [{ tab: "markets", ticker: "RELIANCE.NS" }],
  clockOffsetMs: 0
};

function curSym(currency) {
  return (currency || "INR").toUpperCase() === "INR" ? "₹" : "$";
}

function showToast(message, durationMs = 2600) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), durationMs);
}

function showFakeSmsBanner(code) {
  const notif = document.getElementById("fakeSmsNotification");
  const txt = document.getElementById("fakeSmsText");
  if (!notif || !txt) return;
  if (!code) {
    notif.classList.add("hidden");
    return;
  }
  txt.textContent = "";
  txt.appendChild(document.createTextNode("BOOM! Your StockAI OTP is "));
  const strong = document.createElement("strong");
  strong.textContent = code;
  strong.style.color = "#34D399";
  strong.style.fontSize = "1.05em";
  strong.style.letterSpacing = "0.08em";
  txt.appendChild(strong);
  txt.appendChild(document.createTextNode(" (Tap to auto-fill)"));

  notif.classList.remove("hidden");
  notif.style.animation = "none";
  void notif.offsetWidth;
  notif.style.animation = "";

  notif.onclick = () => {
    const linkOtp = document.getElementById("linkOtpCodeInput");
    const linkVerify = document.getElementById("linkVerifyRow");
    if (linkOtp && linkVerify && !linkVerify.classList.contains("hidden")) {
      linkOtp.value = code;
      linkOtp.focus();
      showToast(`Auto-filled OTP ${code}`);
    } else {
      const boxes = document.querySelectorAll("#otpBoxes .otp-box");
      if (boxes.length === 6) {
        String(code).split("").slice(0, 6).forEach((ch, idx) => {
          boxes[idx].value = ch;
        });
      }
      try { navigator.clipboard.writeText(code); } catch {}
      showToast(`OTP ${code} ready!`);
    }
    notif.classList.add("hidden");
  };
  clearTimeout(window.__fakeSmsTimer);
  window.__fakeSmsTimer = setTimeout(() => notif.classList.add("hidden"), 12000);
}

function renderDevOtpAlert(data) {
  const banner = document.getElementById("devOtpBanner");
  const code = data && data.dev_otp ? String(data.dev_otp).trim() : "";
  if (!code) {
    if (banner) {
      banner.textContent = "";
      banner.classList.add("hidden");
    }
    showFakeSmsBanner("");
    return;
  }
  if (banner) {
    banner.textContent = "";
    const prefix = document.createTextNode("Messages • Now: Your verification OTP is ");
    const codeEl = document.createElement("strong");
    codeEl.textContent = code;
    banner.appendChild(prefix);
    banner.appendChild(codeEl);
    banner.classList.remove("hidden");
  }
  showFakeSmsBanner(code);
  showToast(`Messages • Now: OTP ${code}`, 6500);
}

function fmtSigned(val, suffix = "%") {
  const n = Number(val || 0);
  const sign = n >= 0 ? "+" : "";
  return `${sign}${n.toFixed(2)}${suffix}`;
}

function fmtMoney(val, sym = "₹") {
  return `${sym}${Number(val || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function fmtPortfolioPreferred(inrAmount) {
  const pref = (state.settings && state.settings.default_currency) || "INR";
  const val = Number(inrAmount || 0);
  if (pref === "USD") {
    const usdVal = val / 84.5;
    return `$${usdVal.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  return fmtMoney(val, "₹");
}

function getUserInitials(fullName, email) {
  const cleanName = String(fullName || "").trim();
  if (cleanName) {
    const parts = cleanName.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    }
    if (parts.length === 1) {
      return parts[0].slice(0, 2).toUpperCase();
    }
  }
  const cleanEmail = String(email || "").trim();
  if (cleanEmail) {
    const prefix = cleanEmail.split("@")[0].replace(/[^a-zA-Z0-9]/g, "");
    if (prefix) return prefix.slice(0, 2).toUpperCase();
  }
  return "--";
}

function getInitials(name, email) {
  return getUserInitials(name, email);
}

function isValidAvatarPhotoUrl(url) {
  const s = String(url || "").trim();
  return Boolean(s && (s.startsWith("https://") || s.startsWith("http://") || s.startsWith("data:image/")));
}

function renderHybridAvatar(el, opts = {}) {
  if (!el) return;
  const fullName = String(opts.fullName || "").trim();
  const email = String(opts.email || "").trim();
  const photoURL = isValidAvatarPhotoUrl(opts.photoURL) ? String(opts.photoURL).trim() : "";
  const initials = opts.fallbackText || getUserInitials(fullName, email);

  if (opts.baseClass) {
    const ring = opts.ringStyle ? ` ring-${opts.ringStyle}` : "";
    el.className = `${opts.baseClass}${ring}`;
  }

  el.textContent = "";
  const span = document.createElement("span");
  span.className = "avatar-initials";
  span.textContent = initials;
  el.appendChild(span);

  if (photoURL) {
    const img = document.createElement("img");
    img.className = "avatar-photo";
    img.alt = fullName || email || "User avatar";
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.onerror = () => {
      img.remove();
    };
    img.src = photoURL;
    el.appendChild(img);
  }
}

function applyUserSettings(incomingSettings) {
  if (incomingSettings && typeof incomingSettings === "object") {
    state.settings = {
      realtime_alerts: incomingSettings.realtime_alerts !== undefined ? Boolean(incomingSettings.realtime_alerts) : state.settings.realtime_alerts,
      notifications: incomingSettings.notifications !== undefined ? Boolean(incomingSettings.notifications) : state.settings.notifications,
      default_currency: incomingSettings.default_currency === "USD" ? "USD" : (incomingSettings.default_currency === "INR" ? "INR" : state.settings.default_currency),
      chart_animations: incomingSettings.chart_animations !== undefined ? Boolean(incomingSettings.chart_animations) : state.settings.chart_animations
    };
  }
  try {
    localStorage.setItem("aistock_settings", JSON.stringify(state.settings));
  } catch {}
  document.body.classList.toggle("no-chart-anim", !state.settings.chart_animations);

  const rtEl = document.getElementById("setRealtimeAlerts");
  const ntEl = document.getElementById("setNotifications");
  const anEl = document.getElementById("setChartAnimations");
  if (rtEl) rtEl.checked = Boolean(state.settings.realtime_alerts);
  if (ntEl) ntEl.checked = Boolean(state.settings.notifications);
  if (anEl) anEl.checked = Boolean(state.settings.chart_animations);
  document.querySelectorAll("#setCurrencyGroup .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.currency === state.settings.default_currency);
  });
}

function setProfileLoadingState(isLoading) {
  state.profileLoading = Boolean(isLoading);
  const hdrAvatar = document.getElementById("headerAvatarBadge");
  const hdrName = document.getElementById("headerUserName");
  const hdrHandle = document.getElementById("headerUsername");
  const hName = document.getElementById("acctHeaderName");
  const hHandle = document.getElementById("acctHeaderHandle");
  const hPhone = document.getElementById("acctHeaderPhone");
  const saveBtn = document.getElementById("acctSaveProfileBtn");

  if (isLoading) {
    if (hdrAvatar) hdrAvatar.textContent = "⏳";
    if (hdrName) hdrName.textContent = "Loading...";
    if (hdrHandle) hdrHandle.textContent = "fetching DB";
    if (hName) hName.textContent = "Loading profile...";
    if (hHandle) hHandle.textContent = "syncing record";
    if (hPhone) hPhone.textContent = "📱 --";
    if (saveBtn) saveBtn.disabled = true;
  } else if (saveBtn) {
    saveBtn.disabled = false;
  }
}

function rememberUserPhone(user) {
  if (!user) return;
  const phone = String(user.phone || "").trim();
  const key = String(user.email || user.login_id || "").trim().toLowerCase();
  if (!phone || !key) return;
  try {
    const map = JSON.parse(localStorage.getItem("aistock_phone_by_id") || "{}");
    map[key] = phone;
    localStorage.setItem("aistock_phone_by_id", JSON.stringify(map));
  } catch {}
}

function restoreUserPhoneIfMissing(user, token = "") {
  if (!user) return user;
  const key = String(user.email || user.login_id || "").trim().toLowerCase();
  if (user.phone) {
    rememberUserPhone(user);
    return user;
  }
  if (!key) return user;
  try {
    const map = JSON.parse(localStorage.getItem("aistock_phone_by_id") || "{}");
    const savedPhone = String(map[key] || "").trim();
    if (!savedPhone) return user;
    user.phone = savedPhone;
    const activeToken = token || state.token || localStorage.getItem("aistock_token") || "";
    if (activeToken) {
      fetch("/api/user/phone/restore", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${activeToken}`
        },
        body: JSON.stringify({ phone: savedPhone, country_code: "+91" })
      }).catch(() => {});
    }
  } catch {}
  return user;
}

function syncUserProfileUI() {
  const u = state.user ? restoreUserPhoneIfMissing(state.user) : null;
  const hdrAvatar = document.getElementById("headerAvatarBadge");
  const hdrName = document.getElementById("headerUserName");
  const hdrHandle = document.getElementById("headerUsername");
  const lgAvatar = document.getElementById("acctHeroAvatar");
  const hName = document.getElementById("acctHeaderName");
  const hHandle = document.getElementById("acctHeaderHandle");
  const hPhone = document.getElementById("acctHeaderPhone");
  const inpName = document.getElementById("acctFullName");
  const inpUser = document.getElementById("acctUsername");
  const dispPhone = document.getElementById("acctPhoneDisplay");

  if (!u) {
    renderHybridAvatar(hdrAvatar, { fallbackText: "--", baseClass: "hdr-avatar", ringStyle: "celestial-gold" });
    if (hdrName) hdrName.textContent = "Sign In";
    if (hdrHandle) hdrHandle.textContent = "";
    renderHybridAvatar(lgAvatar, { fallbackText: "--", baseClass: "acct-avatar-lg", ringStyle: "celestial-gold" });
    renderHybridAvatar(document.getElementById("acctEditAvatarPreview"), { fallbackText: "--", baseClass: "acct-edit-avatar-preview", ringStyle: "celestial-gold" });
    if (hName) hName.textContent = "Not Signed In";
    if (hHandle) hHandle.textContent = "";
    if (hPhone) hPhone.textContent = "📱 --";
    if (inpName) inpName.value = "";
    if (inpUser) inpUser.value = "";
    if (dispPhone) dispPhone.textContent = "Not linked";
    return;
  }

  const fullName = String(u.full_name || "").trim();
  const email = String(u.email || u.login_id || "").trim();
  const photoURL = String(u.photo_url || u.photoURL || "").trim();
  const rawUname = String(u.username || "").replace(/^@/, "").trim();
  const handle = rawUname ? `@${rawUname}` : "";
  const avatarStyle = u.avatar_style || "celestial-gold";
  const phoneLabel = u.phone ? `📱 ${u.phone}` : "📱 Phone not linked";

  renderHybridAvatar(hdrAvatar, {
    fullName,
    email,
    photoURL,
    baseClass: "hdr-avatar",
    ringStyle: avatarStyle
  });
  if (hdrName) hdrName.textContent = fullName || u.phone || email || "Profile";
  if (hdrHandle) hdrHandle.textContent = handle;

  renderHybridAvatar(lgAvatar, {
    fullName,
    email,
    photoURL,
    baseClass: "acct-avatar-lg",
    ringStyle: avatarStyle
  });
  renderHybridAvatar(document.getElementById("acctEditAvatarPreview"), {
    fullName,
    email,
    photoURL,
    baseClass: "acct-edit-avatar-preview",
    ringStyle: avatarStyle
  });
  if (hName) hName.textContent = fullName || u.phone || email || "Profile";
  if (hHandle) hHandle.textContent = handle;
  if (hPhone) hPhone.textContent = phoneLabel;

  if (inpName) inpName.value = fullName;
  if (inpUser) inpUser.value = rawUname;
  if (dispPhone) dispPhone.textContent = u.phone ? `${u.phone} ✓ Verified` : "Not linked yet";

  document.querySelectorAll("#avatarPickerRow .avatar-style-chip").forEach((c) => {
    c.classList.toggle("active", c.dataset.avatarStyle === avatarStyle);
  });
  if (u.settings) applyUserSettings(u.settings);

  const pwTitle = document.getElementById("acctPasswordTitle");
  const pwDesc = document.getElementById("acctPasswordDesc");
  const curPwWrap = document.getElementById("acctCurrentPassWrap");
  if (pwTitle && pwDesc && curPwWrap) {
    const hasPw = Boolean(u.has_password);
    pwTitle.textContent = hasPw ? "Change Password" : "Create Password for Google Email";
    pwDesc.textContent = hasPw
      ? "Update your current account password"
      : `Set a password for ${u.email || u.login_id} so you can also sign in with Email & Password`;
    curPwWrap.classList.toggle("hidden", !hasPw);
  }
  const toggleLinkBtn = document.getElementById("toggleLinkPhoneBtn");
  if (toggleLinkBtn) toggleLinkBtn.textContent = u.phone ? "Update Phone" : "Link Phone";
  const lcPh = document.getElementById("lcValPhone");
  if (lcPh) lcPh.textContent = u.phone || "Add phone";
  const lcEm = document.getElementById("lcValEmail");
  if (lcEm) lcEm.textContent = u.email || u.login_id || "Add email";
  const lcNm = document.getElementById("lcUserName");
  if (lcNm) lcNm.textContent = fullName || email || "Trader";
}

async function fetchRealUserProfile({ phone = "", countryCode = "+91", token = "" } = {}) {
  const activeToken = token || state.token || localStorage.getItem("aistock_token") || "";
  if (activeToken) {
    state.token = activeToken;
    localStorage.setItem("aistock_token", activeToken);
  }
  setProfileLoadingState(true);
  try {
    const params = new URLSearchParams();
    if (phone) params.set("phone", phone);
    if (countryCode) params.set("country_code", countryCode);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const headers = {};
    if (activeToken) headers.Authorization = `Bearer ${activeToken}`;
    const res = await fetch(`/api/user/profile${qs}`, { headers });
    const data = await res.json();
    if (res.status === 404 || data.code === "USER_NOT_FOUND") {
      const nf = new Error(data.error || "User not found");
      nf.code = "USER_NOT_FOUND";
      nf.phone = phone;
      throw nf;
    }
    if (!res.ok || !data.user) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    state.user = restoreUserPhoneIfMissing(data.user, activeToken);
    localStorage.setItem("aistock_user", JSON.stringify(state.user));
    localStorage.setItem("aistock_user_id", String(state.user.id || ""));
    syncUserProfileUI();
    return state.user;
  } finally {
    setProfileLoadingState(false);
  }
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
    .replace(/^\*\s+/gm, "• ")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br/>");
}

function speakText(text, langHint, onDone) {
  if (!("speechSynthesis" in window)) {
    if (onDone) onDone();
    return;
  }
  window.speechSynthesis.cancel();
  const clean = String(text)
    .replace(/[#*`•]/g, " ")
    .replace(/[₹]/g, "Rupees ")
    .replace(/\$/g, "Dollars ")
    .replace(/%/g, " percent ")
    .replace(/\s+/g, " ")
    .trim();
  const utter = new SpeechSynthesisUtterance(clean.slice(0, 750));
  const hasTamil = /[\u0B80-\u0BFF]/.test(clean);
  const hasHindi = /[\u0900-\u097F]/.test(clean);
  const hasTelugu = /[\u0C00-\u0C7F]/.test(clean);
  const hasMalayalam = /[\u0D00-\u0D7F]/.test(clean);
  const hasKannada = /[\u0C80-\u0CFF]/.test(clean);
  const hasArabic = /[\u0600-\u06FF]/.test(clean);
  const langMap = {
    tamil: "ta-IN",
    hindi: "hi-IN",
    telugu: "te-IN",
    malayalam: "ml-IN",
    kannada: "kn-IN",
    arabic: "ar-SA",
    spanish: "es-ES",
    french: "fr-FR",
    german: "de-DE",
  };
  let targetLang = langMap[String(langHint || "").toLowerCase()] || "en-IN";
  if (hasTamil) targetLang = "ta-IN";
  else if (hasHindi) targetLang = "hi-IN";
  else if (hasTelugu) targetLang = "te-IN";
  else if (hasMalayalam) targetLang = "ml-IN";
  else if (hasKannada) targetLang = "kn-IN";
  else if (hasArabic) targetLang = "ar-SA";
  utter.lang = targetLang;
  const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
  if (voices.length) {
    const langPrefix = targetLang.split("-")[0].toLowerCase();
    const matched = voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase())
      || voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix));
    if (matched) utter.voice = matched;
  }
  utter.rate = 1.02;
  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    clearTimeout(watchdog);
    if (onDone) onDone();
  };
  const watchdog = setTimeout(finish, Math.max(8000, clean.length * 95));
  utter.onend = finish;
  utter.onerror = finish;
  window.speechSynthesis.speak(utter);
}

const __apiMemCache = new Map();
const __stockDetailCache = new Map();
const API_CACHE_TTL_MS = 120000;
let __prefetchInFlight = 0;

function setTopProgress(loading) {
  const bar = document.getElementById("topProgressBar");
  if (!bar) return;
  if (loading) {
    bar.classList.remove("done");
    bar.classList.add("active");
  } else {
    bar.classList.remove("active");
    bar.classList.add("done");
    setTimeout(() => bar.classList.remove("done"), 260);
  }
}

function clearApiCache() {
  __apiMemCache.clear();
  __stockDetailCache.clear();
  try {
    Object.keys(sessionStorage).forEach((k) => {
      if (k.startsWith("aistock_api_")) sessionStorage.removeItem(k);
    });
  } catch {}
}

async function apiGet(url) {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const res = await fetch(url, { headers });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function apiGetCached(url, ttlMs = API_CACHE_TTL_MS) {
  const now = Date.now();
  const mem = __apiMemCache.get(url);
  if (mem && (now - mem.ts) < ttlMs) return mem.data;
  const sKey = `aistock_api_${url}`;
  try {
    const raw = sessionStorage.getItem(sKey);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && (now - parsed.ts) < ttlMs) {
        __apiMemCache.set(url, parsed);
        return parsed.data;
      }
    }
  } catch {}
  const data = await apiGet(url);
  const entry = { ts: now, data };
  __apiMemCache.set(url, entry);
  try { sessionStorage.setItem(sKey, JSON.stringify(entry)); } catch {}
  return data;
}

/* ---------------- ANIMATED LIVE STOCK MARKET CHART BACKGROUND ---------------- */

function startCelestialBackground() {
  const canvas = document.getElementById("celestialLoginCanvas");
  const overlay = document.getElementById("authOverlay");
  if (!canvas || !overlay || overlay.classList.contains("hidden")) return;

  cancelAnimationFrame(window.__celestialRaf);
  const ctx = canvas.getContext("2d");

  const resizeCanvas = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = window.innerWidth || 1280;
    const h = window.innerHeight || 800;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    canvas.__cssW = w;
    canvas.__cssH = h;
  };
  resizeCanvas();

  // Seed continuous market wave history with realistic uptrend & pullback swings
  const MAX_POINTS = 150;
  const series = [];
  let t = 0;
  let priceVal = 100;
  const nextSample = (phase) => {
    const trendWave = Math.sin(phase * 0.042) * 1.45 + Math.cos(phase * 0.019) * 0.85;
    const microTick = Math.sin(phase * 0.27) * 0.68 + Math.cos(phase * 0.14) * 0.52;
    const impulse = Math.sin(phase * 0.085) * 0.72;
    priceVal = Math.max(55, Math.min(165, priceVal + trendWave * 0.26 + microTick * 0.42 + impulse * 0.28));
    // Mean-reverting elastic anchor so curve stays comfortably centered on screen
    priceVal += (102 - priceVal) * 0.015;
    const o = series.length ? series[series.length - 1].c : priceVal;
    const c = priceVal;
    const spread = 1.2 + Math.abs(Math.sin(phase * 0.31)) * 2.4;
    const h = Math.max(o, c) + spread * 0.65;
    const l = Math.min(o, c) - spread * 0.65;
    return { o, h, l, c };
  };

  for (let i = 0; i < MAX_POINTS; i += 1) {
    t += 1;
    series.push(nextSample(t));
  }

  let tickAccum = 0;
  let lastTs = performance.now();

  const renderFrame = (now) => {
    if (overlay.classList.contains("hidden")) {
      cancelAnimationFrame(window.__celestialRaf);
      return;
    }
    const dt = Math.min((now - lastTs) / 1000, 0.1);
    lastTs = now;
    tickAccum += dt;

    // Advance live stock feed smoothly (~14 ticks/sec for continuous fluid growth & dips)
    while (tickAccum >= 0.072) {
      tickAccum -= 0.072;
      t += 1;
      series.push(nextSample(t));
      if (series.length > MAX_POINTS) series.shift();
    }

    const w = canvas.__cssW || window.innerWidth || 1280;
    const h = canvas.__cssH || window.innerHeight || 800;
    ctx.clearRect(0, 0, w, h);

    // 1. Subtle financial terminal gridlines
    ctx.save();
    ctx.strokeStyle = "rgba(148, 163, 184, 0.09)";
    ctx.lineWidth = 1;
    const rows = 7;
    const cols = w < 600 ? 6 : 11;
    for (let r = 1; r < rows; r += 1) {
      const gy = (h / rows) * r;
      ctx.beginPath();
      ctx.moveTo(0, gy);
      ctx.lineTo(w, gy);
      ctx.stroke();
    }
    for (let c = 1; c < cols; c += 1) {
      const gx = (w / cols) * c;
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.lineTo(gx, h);
      ctx.stroke();
    }
    ctx.restore();

    // Compute visible price range mapped comfortably across middle 68% of viewport
    let minP = Infinity;
    let maxP = -Infinity;
    for (const pt of series) {
      if (pt.l < minP) minP = pt.l;
      if (pt.h > maxP) maxP = pt.h;
    }
    const padRange = Math.max(8, (maxP - minP) * 0.25);
    minP -= padRange;
    maxP += padRange;
    const span = Math.max(1, maxP - minP);

    const chartTop = h * 0.14;
    const chartBottom = h * 0.86;
    const mapY = (val) => chartBottom - ((val - minP) / span) * (chartBottom - chartTop);
    const liveEndX = w * 0.94;
    const stepX = liveEndX / Math.max(1, series.length - 1);

    // 2. Subtle translucent OHLC candlesticks along the path
    const candleW = Math.max(2, stepX * 0.42);
    for (let i = 0; i < series.length; i += 2) {
      const pt = series[i];
      const cx = i * stepX;
      const up = pt.c >= pt.o;
      const color = up ? "rgba(16, 185, 129, 0.26)" : "rgba(244, 63, 94, 0.24)";
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(cx, mapY(pt.h));
      ctx.lineTo(cx, mapY(pt.l));
      ctx.stroke();
      const topY = mapY(Math.max(pt.o, pt.c));
      const botY = mapY(Math.min(pt.o, pt.c));
      ctx.fillRect(cx - candleW / 2, topY, candleW, Math.max(2, botY - topY));
    }

    // Determine overall recent momentum (uptrend green vs pullback coral/red)
    const lookbackIdx = Math.max(0, series.length - 12);
    const latest = series[series.length - 1];
    const recentRef = series[lookbackIdx];
    const isUp = latest.c >= recentRef.c;

    // 3. Soft area fill under the main continuous curve
    ctx.save();
    ctx.beginPath();
    for (let i = 0; i < series.length; i += 1) {
      const x = i * stepX;
      const y = mapY(series[i].c);
      if (i === 0) ctx.moveTo(x, y);
      else {
        const px = (i - 1) * stepX;
        const py = mapY(series[i - 1].c);
        const mx = (px + x) * 0.5;
        ctx.quadraticCurveTo(px, py, mx, (py + y) * 0.5);
      }
    }
    const lastX = (series.length - 1) * stepX;
    const lastY = mapY(latest.c);
    ctx.lineTo(lastX, lastY);
    ctx.lineTo(lastX, h);
    ctx.lineTo(0, h);
    ctx.closePath();
    const areaGrad = ctx.createLinearGradient(0, chartTop, 0, h);
    if (isUp) {
      areaGrad.addColorStop(0, "rgba(16, 185, 129, 0.24)");
      areaGrad.addColorStop(0.55, "rgba(16, 185, 129, 0.08)");
      areaGrad.addColorStop(1, "rgba(6, 11, 22, 0)");
    } else {
      areaGrad.addColorStop(0, "rgba(244, 63, 94, 0.22)");
      areaGrad.addColorStop(0.55, "rgba(244, 63, 94, 0.07)");
      areaGrad.addColorStop(1, "rgba(6, 11, 22, 0)");
    }
    ctx.fillStyle = areaGrad;
    ctx.fill();
    ctx.restore();

    // 4. Segment-colored glowing trend line (emerald for rising segments, coral/red for dips)
    ctx.save();
    ctx.lineWidth = 2.6;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (let i = 1; i < series.length; i += 1) {
      const segUp = series[i].c >= series[i - 1].c;
      const x1 = (i - 1) * stepX;
      const y1 = mapY(series[i - 1].c);
      const x2 = i * stepX;
      const y2 = mapY(series[i].c);
      ctx.strokeStyle = segUp ? "rgba(52, 211, 153, 0.92)" : "rgba(251, 113, 133, 0.90)";
      ctx.shadowColor = segUp ? "rgba(16, 185, 129, 0.65)" : "rgba(244, 63, 94, 0.62)";
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
    ctx.restore();

    // 5. Horizontal dashed live price level line + subtle price/delta badge
    ctx.save();
    ctx.setLineDash([4, 6]);
    ctx.strokeStyle = isUp ? "rgba(52, 211, 153, 0.35)" : "rgba(251, 113, 133, 0.35)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, lastY);
    ctx.lineTo(w, lastY);
    ctx.stroke();
    ctx.restore();

    // 6. Glowing live price marker + pulsing halo ring at leading edge
    const pulse = 0.5 + 0.5 * Math.sin(now * 0.006);
    ctx.save();
    ctx.beginPath();
    ctx.arc(lastX, lastY, 8 + pulse * 9, 0, Math.PI * 2);
    ctx.fillStyle = isUp ? `rgba(52, 211, 153, ${0.28 - pulse * 0.16})` : `rgba(251, 113, 133, ${0.28 - pulse * 0.16})`;
    ctx.fill();

    ctx.beginPath();
    ctx.arc(lastX, lastY, 4.8, 0, Math.PI * 2);
    ctx.fillStyle = isUp ? "#34D399" : "#FB7185";
    ctx.shadowColor = isUp ? "#10B981" : "#F43F5E";
    ctx.shadowBlur = 16;
    ctx.fill();

    ctx.beginPath();
    ctx.arc(lastX, lastY, 2.1, 0, Math.PI * 2);
    ctx.fillStyle = "#FFFFFF";
    ctx.fill();
    ctx.restore();

    // Subtle corner live tick readout so stock motion feels alive without crowding form
    const pctDelta = ((latest.c - series[0].c) / Math.max(1, series[0].c)) * 100;
    const tickTxt = `${(2400 + latest.c * 4.2).toFixed(2)}  ${pctDelta >= 0 ? "+" : ""}${pctDelta.toFixed(2)}%`;
    ctx.save();
    ctx.font = "600 11px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
    ctx.fillStyle = isUp ? "rgba(110, 231, 183, 0.72)" : "rgba(253, 164, 175, 0.72)";
    ctx.textAlign = "right";
    ctx.fillText(tickTxt, Math.max(110, lastX - 10), Math.max(20, lastY - 12));
    ctx.restore();

    window.__celestialRaf = requestAnimationFrame(renderFrame);
  };
  window.__celestialRaf = requestAnimationFrame(renderFrame);

  if (!window.__celestialResizeBound) {
    window.__celestialResizeBound = true;
    window.addEventListener("resize", () => {
      if (!overlay.classList.contains("hidden")) resizeCanvas();
    });
  }
}

function updateBotTypingState(_mode, caption) {
  const cap = document.getElementById("botCaption");
  if (cap) cap.textContent = caption;
}

function playBotLaunchAnimation(_userName, onReadyToBoot) {
  const existing = document.getElementById("videoTransitionOverlay");
  if (existing) existing.remove();
  const authOverlay = document.getElementById("authOverlay");
  const appShell = document.getElementById("appShell");
  if (authOverlay) authOverlay.classList.add("hidden");
  cancelAnimationFrame(window.__celestialRaf);
  if (appShell) appShell.classList.remove("hidden");
  if (typeof onReadyToBoot === "function") onReadyToBoot();
  return Promise.resolve();
}

async function safeReadJson(res) {
  const ct = (res.headers && res.headers.get ? res.headers.get("content-type") || "" : "").toLowerCase();
  if (!ct.includes("application/json")) {
    await res.text().catch(() => "");
    throw new Error("Server is waking up, please try again in a few seconds");
  }
  return res.json();
}

function loadExternalScript(src) {
  return new Promise((resolve, reject) => {
    if (document.querySelector(`script[src="${src}"]`)) {
      resolve();
      return;
    }
    const s = document.createElement("script");
    s.src = src;
    s.async = true;
    s.onload = resolve;
    s.onerror = () => reject(new Error(`Failed to load ${src}`));
    document.head.appendChild(s);
  });
}

async function handleFirebaseRedirectResult() {
  if (sessionStorage.getItem("aistock_fb_redirect_pending") !== "1") return false;
  sessionStorage.removeItem("aistock_fb_redirect_pending");
  try {
    const cfgRes = await fetch("/api/auth/google/config");
    const cfg = await cfgRes.json();
    if (!cfg || !cfg.firebase_configured || !cfg.firebase_config) return false;
    await loadExternalScript("https://www.gstatic.com/firebasejs/10.12.5/firebase-app-compat.js");
    await loadExternalScript("https://www.gstatic.com/firebasejs/10.12.5/firebase-auth-compat.js");
    if (!window.firebase.apps.length) {
      window.firebase.initializeApp(cfg.firebase_config);
    }
    const cred = await window.firebase.auth().getRedirectResult();
    if (cred && cred.user) {
      const idToken = await cred.user.getIdToken(true);
      const res = await fetch("/api/auth/firebase/google", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id_token: idToken })
      });
      const data = await safeReadJson(res);
      if (res.ok && data.user) {
        state.user = data.user;
        state.token = data.token || "";
        try {
          localStorage.setItem("aistock_user", JSON.stringify(data.user));
          if (state.token) localStorage.setItem("aistock_token", state.token);
        } catch {}
        syncUserProfileUI();
        document.getElementById("authOverlay").classList.add("hidden");
        document.getElementById("appShell").classList.remove("hidden");
        bootstrap(false);
        fetchRealUserProfile({ phone: data.user.phone || "", token: state.token }).catch(() => {});
        return true;
      }
    }
  } catch (err) {
    const gErr = document.getElementById("googleInlineError");
    if (gErr) {
      gErr.textContent = (err && err.message) || "Google redirect sign-in failed.";
      gErr.classList.remove("hidden");
    }
  }
  return false;
}

async function checkAuthAndBoot() {
  applyUserSettings();
  syncUserProfileUI();
  if (await handleFirebaseRedirectResult()) return;
  if (window.CelestialOtpService) {
    window.CelestialOtpService.getConfig().then((cfg) => {
      const hint = document.getElementById("smsModeHint");
      if (!hint) return;
      hint.textContent = cfg.server_sms_configured
        ? `Real SMS OTP active (${cfg.provider})`
        : cfg.dev_otp_enabled
          ? "Instant Message OTP active"
          : (cfg.live_sms_configured
              ? `Real SMS OTP active (${cfg.provider})`
              : "SMS gateway required (.env: Firebase / Twilio / MSG91 / Fast2SMS)");
    }).catch(() => {});
  }
  try {
    setProfileLoadingState(true);
    const me = await apiGet("/api/auth/me");
    if (me.authenticated && me.user) {
      await fetchRealUserProfile({
        phone: me.user.phone || "",
        token: state.token
      });
      document.getElementById("authOverlay").classList.add("hidden");
      document.getElementById("appShell").classList.remove("hidden");
      await bootstrap(true);
      return;
    }
    state.user = null;
    state.token = "";
    localStorage.removeItem("aistock_user");
    localStorage.removeItem("aistock_user_id");
    localStorage.removeItem("aistock_token");
    syncUserProfileUI();
  } catch {
    const savedUser = localStorage.getItem("aistock_user");
    const savedToken = localStorage.getItem("aistock_token");
    if (savedUser && savedToken && state.offlineMode && navigator.onLine === false) {
      state.user = JSON.parse(savedUser);
      syncUserProfileUI();
      document.getElementById("authOverlay").classList.add("hidden");
      document.getElementById("appShell").classList.remove("hidden");
      await bootstrap(true);
      return;
    }
  } finally {
    setProfileLoadingState(false);
  }
  document.getElementById("authOverlay").classList.remove("hidden");
  document.getElementById("appShell").classList.add("hidden");
  startCelestialBackground();
}

function showAuthStep(stepId) {
  ["authMainStep", "otpVerifyStep", "forgotPhoneStep", "phoneLoginStep", "resetPassStep"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.classList.toggle("hidden", id !== stepId);
  });
  if (stepId !== "otpVerifyStep") {
    clearInterval(state.otpCountdownTimer);
  }
}

function getOtpInputs() {
  return Array.from(document.querySelectorAll("#otpBoxes .otp-box"));
}

function clearOtpBoxes(hasError = false) {
  getOtpInputs().forEach((box) => {
    if (!hasError) box.value = "";
    box.classList.toggle("otp-error-ring", hasError);
  });
}

function fillOtpBoxes(code) {
  const digits = String(code || "").replace(/\D/g, "").slice(0, 6);
  const boxes = getOtpInputs();
  boxes.forEach((box, idx) => {
    box.value = digits[idx] || "";
    box.classList.remove("otp-error-ring");
  });
  if (digits.length === 6 && boxes[5]) boxes[5].focus();
}

function startOtpCountdown(seconds = 30) {
  clearInterval(state.otpCountdownTimer);
  let remaining = seconds;
  const countEl = document.getElementById("otpCountdownText");
  const resendBtn = document.getElementById("otpResendBtn");
  if (!countEl || !resendBtn) return;

  countEl.classList.remove("hidden");
  resendBtn.classList.add("hidden");
  countEl.textContent = `Resend OTP in ${remaining}s`;

  state.otpCountdownTimer = setInterval(() => {
    remaining -= 1;
    if (remaining <= 0) {
      clearInterval(state.otpCountdownTimer);
      countEl.classList.add("hidden");
      resendBtn.classList.remove("hidden");
    } else {
      countEl.textContent = `Resend OTP in ${remaining}s`;
    }
  }, 1000);
}

async function performLogout() {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  try { await fetch("/api/auth/logout", { method: "POST", headers }); } catch {}
  state.user = null;
  state.token = "";
  localStorage.removeItem("aistock_user");
  localStorage.removeItem("aistock_user_id");
  localStorage.removeItem("aistock_token");
  syncUserProfileUI();
  const acctModal = document.getElementById("accountModal");
  if (acctModal) acctModal.classList.add("hidden");
  document.getElementById("appShell").classList.add("hidden");
  document.getElementById("authOverlay").classList.remove("hidden");
  showAuthStep("authMainStep");
  const lv = document.getElementById("loginView");
  const rv = document.getElementById("registerView");
  if (lv && rv) {
    lv.classList.remove("hidden");
    rv.classList.add("hidden");
  }
  const lp = document.getElementById("loginPassInput");
  if (lp) lp.value = "";
  startCelestialBackground();
}

function wireEyeToggle(btnId, inputId) {
  const btn = document.getElementById(btnId);
  const inp = document.getElementById(inputId);
  if (!btn || !inp) return;
  btn.addEventListener("click", () => {
    const show = inp.type === "password";
    inp.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", show ? "true" : "false");
    const openIcon = btn.querySelector(".eye-icon-open");
    const closedIcon = btn.querySelector(".eye-icon-closed");
    if (openIcon) openIcon.classList.toggle("hidden", show);
    if (closedIcon) closedIcon.classList.toggle("hidden", !show);
  });
}

function bindAuthEvents() {
  const loginView = document.getElementById("loginView");
  const registerView = document.getElementById("registerView");
  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  const loginEmailInp = document.getElementById("loginEmailInput");
  const loginPassInp = document.getElementById("loginPassInput");
  const rememberCheck = document.getElementById("rememberMeCheck");
  const loginErr = document.getElementById("loginError");
  const loginBtn = document.getElementById("loginSubmitBtn");

  const regNameInp = document.getElementById("regNameInput");
  const regEmailInp = document.getElementById("regEmailInput");
  const regPassInp = document.getElementById("regPassInput");
  const regConfirmInp = document.getElementById("regConfirmPassInput");
  const regConfirmWrap = document.getElementById("regConfirmWrap");
  const regConfirmWarn = document.getElementById("regConfirmWarn");
  const regErr = document.getElementById("registerError");
  const regBtn = document.getElementById("regSubmitBtn");

  wireEyeToggle("loginEyeBtn", "loginPassInput");
  wireEyeToggle("regEyeBtn", "regPassInput");
  wireEyeToggle("regConfirmEyeBtn", "regConfirmPassInput");

  // Restore Remember Me email cleanly
  const rememberedEmail = localStorage.getItem("aistock_remember_email") || "";
  if (rememberedEmail && loginEmailInp) {
    loginEmailInp.value = rememberedEmail;
    if (rememberCheck) rememberCheck.checked = true;
  }

  const switchAuthPane = (target) => {
    const toRegister = target === "register";
    state.authMode = toRegister ? "register" : "login";
    if (loginErr) loginErr.classList.add("hidden");
    if (regErr) regErr.classList.add("hidden");
    if (loginView && registerView) {
      loginView.classList.toggle("hidden", toRegister);
      registerView.classList.toggle("hidden", !toRegister);
      if (toRegister) {
        registerView.classList.remove("auth-pane-active");
        void registerView.offsetWidth;
        registerView.classList.add("auth-pane-active");
        if (regNameInp) regNameInp.focus();
      } else {
        loginView.classList.remove("auth-pane-active");
        void loginView.offsetWidth;
        loginView.classList.add("auth-pane-active");
        if (loginEmailInp) loginEmailInp.focus();
      }
    }
  };

  const switchToRegBtn = document.getElementById("switchToRegisterBtn");
  const switchToLoginBtn = document.getElementById("switchToLoginBtn");
  if (switchToRegBtn) switchToRegBtn.addEventListener("click", () => switchAuthPane("register"));
  if (switchToLoginBtn) switchToLoginBtn.addEventListener("click", () => switchAuthPane("login"));

  // Real-time Confirm Password match feedback (exclamation badge like reference video 2)
  const syncConfirmMismatch = () => {
    if (!regPassInp || !regConfirmInp || !regConfirmWrap || !regConfirmWarn) return;
    const mismatch = Boolean(regConfirmInp.value) && regPassInp.value !== regConfirmInp.value;
    regConfirmWrap.classList.toggle("input-invalid", mismatch);
    regConfirmWarn.classList.toggle("hidden", !mismatch);
  };
  if (regPassInp) regPassInp.addEventListener("input", syncConfirmMismatch);
  if (regConfirmInp) regConfirmInp.addEventListener("input", syncConfirmMismatch);

  // OTP Box typing, Backspace, and Paste UX (used by Forgot Password recovery)
  const otpBoxes = getOtpInputs();
  otpBoxes.forEach((box, idx) => {
    box.addEventListener("input", () => {
      box.classList.remove("otp-error-ring");
      const digit = box.value.replace(/\D/g, "").slice(-1);
      box.value = digit;
      if (digit && idx < otpBoxes.length - 1) otpBoxes[idx + 1].focus();
    });
    box.addEventListener("keydown", (e) => {
      if (e.key === "Backspace" && !box.value && idx > 0) {
        otpBoxes[idx - 1].focus();
      }
    });
    box.addEventListener("paste", (e) => {
      const txt = (e.clipboardData || window.clipboardData).getData("text");
      const clean = String(txt || "").replace(/\D/g, "");
      if (clean.length >= 4) {
        e.preventDefault();
        fillOtpBoxes(clean);
      }
    });
  });

  const evaluatePasswordStrength = (val) => {
    const s = String(val || "");
    if (!s) return { level: "", text: "" };
    const hasLower = /[a-z]/.test(s);
    const hasUpper = /[A-Z]/.test(s);
    const hasNum = /\d/.test(s);
    const hasSym = /[^A-Za-z0-9]/.test(s);
    const variety = [hasLower, hasUpper, hasNum, hasSym].filter(Boolean).length;
    if (s.length >= 8 && variety >= 3) return { level: "strong", text: "Strong password" };
    if (s.length >= 6 && variety >= 2) return { level: "medium", text: "Medium — add numbers or symbols" };
    if (s.length >= 6) return { level: "medium", text: "Fair — mix uppercase or digits" };
    return { level: "weak", text: "Weak — use 6+ characters" };
  };

  const bindPasswordWave = (inpEl, pathEl, hintEl) => {
    if (!inpEl || !pathEl) return;
    const update = () => {
      const val = inpEl.value || "";
      const { level, text } = evaluatePasswordStrength(val);
      pathEl.classList.remove("weak", "medium", "strong");
      if (level) pathEl.classList.add(level);
      const amp = level === "weak" ? 3.5 : (level === "medium" ? 2.2 : (level === "strong" ? 1.0 : 0));
      const lenShift = (val.length % 2 === 0) ? amp : -amp;
      pathEl.setAttribute("d", `M0 6 Q 80 ${6 + lenShift} 160 6 T 320 6`);
      if (hintEl) {
        hintEl.classList.remove("weak", "medium", "strong");
        if (level) hintEl.classList.add(level);
        hintEl.textContent = text;
      }
    };
    inpEl.addEventListener("input", update);
  };

  const triggerPasswordDotScatter = (wrapEl, charCount = 8) => {
    if (!wrapEl) return;
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;
    const stage = wrapEl.querySelector(".pw-dots-stage");
    if (!stage) return;
    stage.innerHTML = "";
    const count = Math.min(12, Math.max(5, charCount || 6));
    for (let i = 0; i < count; i++) {
      const dot = document.createElement("span");
      dot.className = "pw-drop-dot";
      dot.style.left = `${40 + i * 11}px`;
      dot.style.setProperty("--dx", `${((i % 2 === 0 ? 1 : -1) * (6 + (i * 3) % 18)).toFixed(0)}px`);
      dot.style.setProperty("--delay", `${(i * 22)}ms`);
      stage.appendChild(dot);
    }
    setTimeout(() => { stage.innerHTML = ""; }, 650);
  };

  const setButtonRingSpinner = (btnEl, active) => {
    if (!btnEl) return;
    const old = btnEl.querySelector(".pw-ring-spinner");
    if (old) old.remove();
    if (!active) return;
    const ring = document.createElement("span");
    ring.className = "pw-ring-spinner";
    ring.setAttribute("aria-hidden", "true");
    for (let i = 0; i < 8; i++) {
      const dot = document.createElement("i");
      const angle = (i / 8) * Math.PI * 2;
      const r = 7;
      dot.style.transform = `translate(${(Math.cos(angle) * r).toFixed(1)}px, ${(Math.sin(angle) * r).toFixed(1)}px)`;
      dot.style.opacity = (0.35 + (i / 8) * 0.65).toFixed(2);
      ring.appendChild(dot);
    }
    btnEl.prepend(ring);
  };

  bindPasswordWave(loginPassInp, document.getElementById("loginWavePath"), document.getElementById("loginStrengthHint"));
  bindPasswordWave(regPassInp, document.getElementById("regWavePath"), document.getElementById("regStrengthHint"));

  // VIEW 1: LOGIN SUBMIT
  const loginSpinner = document.getElementById("loginSpinner");
  const googleSignBtnRef = document.getElementById("googleSignBtn");
  const googleInlineErr = document.getElementById("googleInlineError");

  const setLoginLoading = (loading) => {
    if (loginBtn) {
      loginBtn.disabled = loading;
      loginBtn.setAttribute("aria-busy", loading ? "true" : "false");
      setButtonRingSpinner(loginBtn, loading);
      const lbl = loginBtn.querySelector(".liquid-btn-label");
      if (lbl) lbl.textContent = loading ? "Signing in..." : "Login";
    }
    if (loginSpinner) loginSpinner.classList.add("hidden");
    if (googleSignBtnRef) googleSignBtnRef.disabled = loading;
  };

  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (loginErr) loginErr.classList.add("hidden");
      if (googleInlineErr) googleInlineErr.classList.add("hidden");
      const email = (loginEmailInp ? loginEmailInp.value : "").trim();
      const pass = loginPassInp ? loginPassInp.value : "";
      if (!email || !email.includes("@")) {
        if (loginErr) {
          loginErr.textContent = "Please enter a valid Email Address.";
          loginErr.classList.remove("hidden");
        }
        if (loginEmailInp) loginEmailInp.focus();
        return;
      }
      if (pass.length < 4) {
        triggerPasswordDotScatter(document.getElementById("loginPassWrap"), pass.length);
        if (loginErr) {
          loginErr.textContent = "Password must be at least 4 characters.";
          loginErr.classList.remove("hidden");
        }
        if (loginPassInp) loginPassInp.focus();
        return;
      }
      setLoginLoading(true);
      try {
        const res = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            login_id: email,
            password: pass,
            country_code: "+91"
          })
        });
        const data = await safeReadJson(res);
        if (!res.ok || data.error) {
          triggerPasswordDotScatter(document.getElementById("loginPassWrap"), pass.length);
          if (loginErr) {
            loginErr.textContent = data.error || "Invalid Email Address or Password.";
            loginErr.classList.remove("hidden");
          }
          return;
        }
        if (rememberCheck && rememberCheck.checked) {
          localStorage.setItem("aistock_remember_email", email);
        } else {
          localStorage.removeItem("aistock_remember_email");
        }
        if (data.user) {
          state.user = data.user;
          state.token = data.token || "";
          try {
            localStorage.setItem("aistock_user", JSON.stringify(data.user));
            if (state.token) localStorage.setItem("aistock_token", state.token);
          } catch {}
          syncUserProfileUI();
        }
        document.getElementById("authOverlay").classList.add("hidden");
        document.getElementById("appShell").classList.remove("hidden");
        bootstrap(false);
        fetchRealUserProfile({
          phone: (data.user && data.user.phone) || "",
          countryCode: "+91",
          token: data.token || ""
        }).catch(() => {});
        if (bootPromise) await bootPromise;
      } catch {
        if (loginErr) {
          loginErr.textContent = "Network error while signing in. Please try again.";
          loginErr.classList.remove("hidden");
        }
      } finally {
        setLoginLoading(false);
      }
    });
  }

  // VIEW 2: CREATE ACCOUNT SUBMIT
  if (registerForm) {
    registerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (regErr) regErr.classList.add("hidden");
      const fullName = (regNameInp ? regNameInp.value : "").trim();
      const email = (regEmailInp ? regEmailInp.value : "").trim();
      const pass = regPassInp ? regPassInp.value : "";
      const confirmPass = regConfirmInp ? regConfirmInp.value : "";

      if (fullName.length < 2) {
        if (regErr) {
          regErr.textContent = "Please enter your Full Name (min 2 characters).";
          regErr.classList.remove("hidden");
        }
        if (regNameInp) regNameInp.focus();
        return;
      }
      if (!email || !email.includes("@")) {
        if (regErr) {
          regErr.textContent = "Please enter a valid Email Address.";
          regErr.classList.remove("hidden");
        }
        if (regEmailInp) regEmailInp.focus();
        return;
      }
      if (pass.length < 6) {
        triggerPasswordDotScatter(document.getElementById("regPassWrap"), pass.length);
        if (regErr) {
          regErr.textContent = "Password must be at least 6 characters.";
          regErr.classList.remove("hidden");
        }
        if (regPassInp) regPassInp.focus();
        return;
      }
      if (pass !== confirmPass) {
        triggerPasswordDotScatter(document.getElementById("regPassWrap"), pass.length);
        syncConfirmMismatch();
        if (regErr) {
          regErr.textContent = "Passwords do not match. Please confirm your password.";
          regErr.classList.remove("hidden");
        }
        if (regConfirmInp) regConfirmInp.focus();
        return;
      }

      if (regBtn) {
        regBtn.disabled = true;
        setButtonRingSpinner(regBtn, true);
        const lbl = regBtn.querySelector(".liquid-btn-label");
        if (lbl) lbl.textContent = "Creating Account...";
      }
      try {
        const res = await fetch("/api/auth/register", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            login_id: email,
            password: pass,
            full_name: fullName
          })
        });
        const data = await safeReadJson(res);
        if (!res.ok || data.error) {
          triggerPasswordDotScatter(document.getElementById("regPassWrap"), pass.length);
          if (regErr) {
            regErr.textContent = data.error || "Could not create account.";
            regErr.classList.remove("hidden");
          }
          return;
        }
        localStorage.setItem("aistock_remember_email", email);
        if (loginEmailInp) loginEmailInp.value = email;
        const realUser = await fetchRealUserProfile({
          phone: (data.user && data.user.phone) || "",
          countryCode: "+91",
          token: data.token || ""
        });
        let bootPromise = null;
        await playBotLaunchAnimation(realUser.full_name || realUser.email || "User", () => {
          bootPromise = bootstrap();
        });
        if (bootPromise) await bootPromise;
      } catch {
        if (regErr) {
          regErr.textContent = "Network error while creating account.";
          regErr.classList.remove("hidden");
        }
      } finally {
        if (regBtn) {
          regBtn.disabled = false;
          setButtonRingSpinner(regBtn, false);
          const lbl = regBtn.querySelector(".liquid-btn-label");
          if (lbl) lbl.textContent = "Create Account";
        }
      }
    });
  }

  // Verify 6-Digit OTP Form Submit (Login, Register, or Password Reset)
  document.getElementById("otpVerifyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const otpErr = document.getElementById("otpError");
    const verifyBtn = document.getElementById("otpVerifyBtn");
    otpErr.classList.add("hidden");
    const code = getOtpInputs().map((b) => b.value.trim()).join("");
    if (code.length !== 6) {
      clearOtpBoxes(true);
      otpErr.textContent = "Please enter all 6 digits of your verification OTP.";
      otpErr.classList.remove("hidden");
      return;
    }
    if (!state.otpSession) {
      showAuthStep("authMainStep");
      return;
    }

    verifyBtn.disabled = true;
    const vLbl = verifyBtn.querySelector(".liquid-btn-label");
    if (vLbl) vLbl.textContent = "Verifying...";
    try {
      let data;
      if (state.otpSession.purpose === "reset_email") {
        const res = await fetch("/api/auth/forgot-password/verify", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ login_id: state.otpSession.email, code })
        });
        data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "Invalid verification code.");
      } else {
        data = await window.CelestialOtpService.verifyOtp({
          phone: state.otpSession.rawPhone || state.otpSession.phone,
          countryCode: state.otpSession.countryCode,
          code,
          purpose: state.otpSession.purpose,
          fullName: state.otpSession.fullName || ""
        });
      }
      renderDevOtpAlert(null);

      if (state.otpSession.purpose === "reset" || state.otpSession.purpose === "reset_email") {
        state.otpSession.resetToken = data.reset_token;
        document.getElementById("resetTargetPhone").textContent = data.email || data.phone || state.otpSession.email;
        document.getElementById("resetNewPass").value = "";
        document.getElementById("resetConfirmPass").value = "";
        document.getElementById("resetError").classList.add("hidden");
        showAuthStep("resetPassStep");
        return;
      }

      // Sign In / Register verified -> explicitly query DB by phone number & bind UI
      const realUser = await fetchRealUserProfile({
        phone: state.otpSession.rawPhone || state.otpSession.phone,
        countryCode: state.otpSession.countryCode,
        token: data.token || ""
      });
      showAuthStep("authMainStep");
      let bootPromise = null;
      await playBotLaunchAnimation(realUser.full_name || realUser.phone || "User", () => {
        bootPromise = bootstrap();
      });
      if (bootPromise) await bootPromise;
    } catch (err) {
      if (err && err.code === "USER_NOT_FOUND") {
        showAuthStep("authMainStep");
        switchAuthPane("register");
        if (regErr) {
          regErr.textContent = "User not found. Complete Create Account below.";
          regErr.classList.remove("hidden");
        }
        showToast("User not found — redirecting to Create Account");
        return;
      }
      clearOtpBoxes(true);
      otpErr.textContent = err.message || "Invalid OTP code.";
      otpErr.classList.remove("hidden");
    } finally {
      verifyBtn.disabled = false;
      const vLbl = verifyBtn.querySelector(".liquid-btn-label");
      if (vLbl) vLbl.textContent = "Verify & Continue";
    }
  });

  document.getElementById("otpResendBtn").addEventListener("click", async () => {
    if (!state.otpSession) return;
    const otpErr = document.getElementById("otpError");
    otpErr.classList.add("hidden");
    try {
      let data;
      if (state.otpSession.purpose === "reset_email") {
        const res = await fetch("/api/auth/forgot-password", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ login_id: state.otpSession.email })
        });
        data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "Could not resend code.");
      } else {
        data = await window.CelestialOtpService.sendOtp({
          phone: state.otpSession.rawPhone || state.otpSession.phone,
          countryCode: state.otpSession.countryCode,
          purpose: state.otpSession.purpose
        });
      }
      clearOtpBoxes(false);
      startOtpCountdown(30);
      if (data && data.dev_otp) {
        renderDevOtpAlert(data);
      } else {
        renderDevOtpAlert(null);
        showToast(`New code sent to ${data.email || data.phone}`);
      }
    } catch (err) {
      otpErr.textContent = err.message || "Could not resend OTP.";
      otpErr.classList.remove("hidden");
    }
  });

  document.getElementById("otpBackBtn").addEventListener("click", () => {
    renderDevOtpAlert(null);
    const purpose = state.otpSession && state.otpSession.purpose;
    const dest = (purpose === "reset" || purpose === "reset_email") ? "forgotPhoneStep" : (purpose === "login" ? "phoneLoginStep" : "authMainStep");
    showAuthStep(dest);
  });

  // Direct Phone OTP Login via Firebase / SMS
  const phoneSignBtn = document.getElementById("phoneSignBtn");
  const phoneLoginForm = document.getElementById("phoneLoginForm");
  const phoneLoginCc = document.getElementById("phoneLoginCountryCode");
  const phoneLoginInp = document.getElementById("phoneLoginInput");
  const phoneLoginErr = document.getElementById("phoneLoginError");
  const phoneLoginSendBtn = document.getElementById("phoneLoginSendOtpBtn");
  const phoneLoginBackBtn = document.getElementById("phoneLoginBackBtn");

  if (phoneLoginInp) {
    phoneLoginInp.addEventListener("input", () => {
      phoneLoginInp.value = phoneLoginInp.value.replace(/\D/g, "").slice(0, 10);
    });
  }

  if (phoneSignBtn) {
    phoneSignBtn.addEventListener("click", () => {
      if (phoneLoginErr) phoneLoginErr.classList.add("hidden");
      showAuthStep("phoneLoginStep");
      if (phoneLoginInp) phoneLoginInp.focus();
    });
  }

  if (phoneLoginBackBtn) {
    phoneLoginBackBtn.addEventListener("click", () => {
      if (phoneLoginErr) phoneLoginErr.classList.add("hidden");
      showAuthStep("authMainStep");
    });
  }

  if (phoneLoginForm) {
    phoneLoginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      phoneLoginErr.classList.add("hidden");
      const raw = (phoneLoginInp.value || "").replace(/\D/g, "");
      if (raw.length < 10) {
        phoneLoginErr.textContent = "Enter a valid 10-digit mobile number.";
        phoneLoginErr.classList.remove("hidden");
        return;
      }
      const cc = phoneLoginCc ? phoneLoginCc.value : "+91";
      phoneLoginSendBtn.disabled = true;
      const lbl = phoneLoginSendBtn.querySelector(".liquid-btn-label");
      if (lbl) lbl.textContent = "Sending OTP...";
      try {
        const data = await window.CelestialOtpService.sendOtp({
          phone: raw,
          countryCode: cc,
          purpose: "login"
        });
        state.otpSession = {
          phone: data.phone || `${cc}${raw}`,
          rawPhone: raw,
          countryCode: cc,
          purpose: "login"
        };
        document.getElementById("otpPurposeBadge").textContent = "Phone OTP Login";
        document.getElementById("otpTargetLabel").textContent = state.otpSession.phone;
        clearOtpBoxes(false);
        startOtpCountdown(30);
        if (data && data.dev_otp) {
          renderDevOtpAlert(data);
        } else {
          renderDevOtpAlert(null);
          showToast(`OTP sent to ${state.otpSession.phone}`);
        }
        showAuthStep("otpVerifyStep");
      } catch (err) {
        if (err && err.code === "USER_NOT_FOUND") {
          showAuthStep("authMainStep");
          switchAuthPane("register");
          if (regErr) {
            regErr.textContent = "Phone not registered yet. Create an account below.";
            regErr.classList.remove("hidden");
          }
          showToast("Phone not registered — create an account first");
        } else {
          phoneLoginErr.textContent = err.message || "Failed to send OTP.";
          phoneLoginErr.classList.remove("hidden");
        }
      } finally {
        phoneLoginSendBtn.disabled = false;
        if (lbl) lbl.textContent = "Send Login OTP";
      }
    });
  }

  // Forgot Password via Registered Email / Login ID
  const forgotEmailInp = document.getElementById("forgotEmailInput");

  document.getElementById("forgotPassLink").addEventListener("click", () => {
    const rawEmail = loginEmailInp ? loginEmailInp.value.trim() : "";
    if (forgotEmailInp && rawEmail) forgotEmailInp.value = rawEmail;
    document.getElementById("forgotError").classList.add("hidden");
    showAuthStep("forgotPhoneStep");
    if (forgotEmailInp) forgotEmailInp.focus();
  });

  document.getElementById("forgotBackBtn").addEventListener("click", () => showAuthStep("authMainStep"));
  document.getElementById("resetBackBtn").addEventListener("click", () => showAuthStep("authMainStep"));

  document.getElementById("forgotPhoneForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errF = document.getElementById("forgotError");
    const btn = document.getElementById("forgotSendOtpBtn");
    errF.classList.add("hidden");
    const email = (forgotEmailInp ? forgotEmailInp.value : "").trim().toLowerCase();
    if (!email || !email.includes("@")) {
      errF.textContent = "Enter your registered Email Address.";
      errF.classList.remove("hidden");
      return;
    }
    btn.disabled = true;
    const fLbl = btn.querySelector(".liquid-btn-label");
    if (fLbl) fLbl.textContent = "Sending Code...";
    try {
      const res = await fetch("/api/auth/forgot-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ login_id: email })
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        throw new Error(data.error || "Registered email not found.");
      }
      state.otpSession = {
        email: data.email || email,
        purpose: "reset_email"
      };
      document.getElementById("otpPurposeBadge").textContent = "Password Reset Code";
      document.getElementById("otpTargetLabel").textContent = state.otpSession.email;
      document.getElementById("otpError").classList.add("hidden");
      renderDevOtpAlert(data);
      clearOtpBoxes(false);
      showAuthStep("otpVerifyStep");
      startOtpCountdown(30);
    } catch (err) {
      errF.textContent = err.message || "Registered email not found.";
      errF.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      const fLbl = btn.querySelector(".liquid-btn-label");
      if (fLbl) fLbl.textContent = "Send Reset Code";
    }
  });

  document.getElementById("resetPassForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errR = document.getElementById("resetError");
    const btn = document.getElementById("resetSaveBtn");
    const np = document.getElementById("resetNewPass").value;
    const cp = document.getElementById("resetConfirmPass").value;
    errR.classList.add("hidden");

    if (np.length < 6) {
      errR.textContent = "New Password must be at least 6 characters.";
      errR.classList.remove("hidden");
      return;
    }
    if (np !== cp) {
      errR.textContent = "Passwords do not match. Please re-enter cleanly.";
      errR.classList.remove("hidden");
      return;
    }
    btn.disabled = true;
    btn.textContent = "Saving...";
    try {
      if (state.otpSession.purpose === "reset_email") {
        const res = await fetch("/api/auth/password/reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            login_id: state.otpSession.email,
            reset_token: state.otpSession.resetToken,
            new_password: np
          })
        });
        const data = await res.json();
        if (!res.ok || data.error) throw new Error(data.error || "Could not update password.");
        if (loginEmailInp) loginEmailInp.value = state.otpSession.email || "";
      } else {
        await window.CelestialOtpService.resetPassword({
          phone: state.otpSession.rawPhone || state.otpSession.phone,
          countryCode: state.otpSession.countryCode,
          resetToken: state.otpSession.resetToken,
          newPassword: np
        });
        if (loginEmailInp) loginEmailInp.value = state.otpSession.rawPhone || "";
      }
      if (loginPassInp) loginPassInp.value = "";
      switchAuthPane("login");
      showAuthStep("authMainStep");
      showToast("Password updated! Sign in with your new password.");
    } catch (err) {
      errR.textContent = err.message || "Could not update password.";
      errR.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      const lbl = btn.querySelector(".liquid-btn-label");
      if (lbl) lbl.textContent = "Update Password";
    }
  });

  const setGoogleLoading = (loading) => {
    const gTrigger = document.getElementById("googleSignBtn");
    const gSpin = document.getElementById("googleSpinner");
    const gLbl = document.getElementById("googleBtnLabel");
    const sBtn = document.getElementById("socialSubmitBtn");
    const sSpin = document.getElementById("socialSpinner");
    const sLbl = document.getElementById("socialBtnLabel");
    if (gTrigger) {
      gTrigger.disabled = loading;
      gTrigger.setAttribute("aria-busy", loading ? "true" : "false");
    }
    if (gSpin) gSpin.classList.toggle("hidden", !loading);
    if (gLbl) gLbl.textContent = loading ? "Signing in with Google..." : "Continue with Google";
    if (sBtn) {
      sBtn.disabled = loading;
      sBtn.setAttribute("aria-busy", loading ? "true" : "false");
    }
    if (sSpin) sSpin.classList.toggle("hidden", !loading);
    if (sLbl) sLbl.textContent = loading ? "Signing in..." : "Continue with Google";
  };

  const loadExternalScript = (src) =>
    new Promise((resolve, reject) => {
      if (document.querySelector(`script[src="${src}"]`)) {
        resolve();
        return;
      }
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.onload = resolve;
      s.onerror = () => reject(new Error(`Failed to load ${src}`));
      document.head.appendChild(s);
    });

  const showGoogleError = (msg) => {
    if (googleInlineErr) {
      googleInlineErr.textContent = msg;
      googleInlineErr.classList.remove("hidden");
    }
  };

  const completeGoogleBackendLogin = async (endpoint, payload) => {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await safeReadJson(res);
    if (!res.ok || !data.user) {
      showGoogleError(data.error || "Google account verification failed.");
      return;
    }
    state.user = data.user;
    state.token = data.token || "";
    try {
      localStorage.setItem("aistock_user", JSON.stringify(data.user));
      if (state.token) localStorage.setItem("aistock_token", state.token);
    } catch {}
    syncUserProfileUI();
    document.getElementById("authOverlay").classList.add("hidden");
    document.getElementById("appShell").classList.remove("hidden");
    bootstrap(false);
    fetchRealUserProfile({
      phone: data.user.phone || "",
      token: state.token
    }).catch(() => {});
  };

  const startRealGoogleOAuth = async () => {
    if (googleInlineErr) googleInlineErr.classList.add("hidden");
    if (loginErr) loginErr.classList.add("hidden");
    setGoogleLoading(true);
    try {
      const cfgRes = await fetch("/api/auth/google/config");
      const cfg = await cfgRes.json();

      // Option 1: Official Google Identity Services OAuth 2.0 real account chooser popup
      if (cfg && cfg.google_configured && cfg.client_id) {
        await loadExternalScript("https://accounts.google.com/gsi/client");
        if (!window.google || !window.google.accounts || !window.google.accounts.oauth2) {
          throw new Error("Google Sign-In library failed to initialize.");
        }
        const tokenClient = window.google.accounts.oauth2.initTokenClient({
          client_id: cfg.client_id,
          scope: "openid email profile",
          prompt: "select_account",
          callback: async (tokenResp) => {
            if (!tokenResp || tokenResp.error || !tokenResp.access_token) {
              if (tokenResp && tokenResp.error !== "popup_closed_by_user") {
                showGoogleError(`Google sign-in failed: ${tokenResp.error_description || tokenResp.error}`);
              }
              setGoogleLoading(false);
              return;
            }
            try {
              await completeGoogleBackendLogin("/api/auth/google/verify", {
                access_token: tokenResp.access_token
              });
            } catch {
              showGoogleError("Network error while verifying your Google account.");
            } finally {
              setGoogleLoading(false);
            }
          },
          error_callback: () => {
            showGoogleError("Google sign-in popup was closed or blocked.");
            setGoogleLoading(false);
          }
        });
        tokenClient.requestAccessToken();
        return;
      }

      // Option 2: Real Firebase Google Sign-In popup with automatic redirect fallback
      if (cfg && cfg.firebase_configured && cfg.firebase_config) {
        await loadExternalScript("https://www.gstatic.com/firebasejs/10.12.5/firebase-app-compat.js");
        await loadExternalScript("https://www.gstatic.com/firebasejs/10.12.5/firebase-auth-compat.js");
        if (!window.firebase.apps.length) {
          window.firebase.initializeApp(cfg.firebase_config);
        }
        const auth = window.firebase.auth();
        const provider = new window.firebase.auth.GoogleAuthProvider();
        provider.setCustomParameters({ prompt: "select_account" });

        const isStandalonePwa = Boolean(
          (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
          window.navigator.standalone === true
        );
        if (isStandalonePwa) {
          sessionStorage.setItem("aistock_fb_redirect_pending", "1");
          await auth.signInWithRedirect(provider);
          return;
        }

        try {
          const cred = await auth.signInWithPopup(provider);
          const idToken = await cred.user.getIdToken(true);
          await completeGoogleBackendLogin("/api/auth/firebase/google", { id_token: idToken });
          setGoogleLoading(false);
          return;
        } catch (popErr) {
          const code = popErr && popErr.code ? String(popErr.code) : "";
          if (
            code === "auth/popup-blocked" ||
            code === "auth/popup-closed-by-user" ||
            code === "auth/operation-not-supported-in-this-environment"
          ) {
            sessionStorage.setItem("aistock_fb_redirect_pending", "1");
            await auth.signInWithRedirect(provider);
            return;
          }
          throw popErr;
        }
      }

      // Never fall back to fake manual Name+Email popup — inform user honestly
      showGoogleError(
        "Real Google Sign-In is not configured on this server yet. Add GOOGLE_CLIENT_ID (or FIREBASE_* keys) to .env and Render Environment."
      );
      setGoogleLoading(false);
    } catch (err) {
      showGoogleError((err && err.message) || "Unable to open Google Sign-In right now.");
      setGoogleLoading(false);
    }
  };

  const openSocialModal = (provider) => {
    if (provider === "google") {
      startRealGoogleOAuth();
      return;
    }
    state.socialProvider = provider;
    const modal = document.getElementById("socialModal");
    const sErr = document.getElementById("socialError");
    if (sErr) sErr.classList.add("hidden");
    if (!modal) return;
    document.getElementById("socialModalTitle").textContent = "Continue with Facebook";
    document.getElementById("socialEmailInput").placeholder = "facebook.email@example.com";
    modal.classList.remove("hidden");
  };

  const gBtn = document.getElementById("googleSignBtn");
  const fBtn = document.getElementById("fbSignBtn");
  if (gBtn) gBtn.addEventListener("click", () => startRealGoogleOAuth());
  if (fBtn) fBtn.addEventListener("click", () => openSocialModal("facebook"));
  document.getElementById("socialCloseBtn").addEventListener("click", () => {
    document.getElementById("socialModal").classList.add("hidden");
    setGoogleLoading(false);
  });

  document.getElementById("socialForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const sErr = document.getElementById("socialError");
    if (sErr) sErr.classList.add("hidden");
    if (googleInlineErr) googleInlineErr.classList.add("hidden");
    const name = document.getElementById("socialNameInput").value.trim();
    const email = document.getElementById("socialEmailInput").value.trim();
    if (name.length < 2) {
      if (sErr) {
        sErr.textContent = "Please enter your full name (min 2 characters).";
        sErr.classList.remove("hidden");
      }
      document.getElementById("socialNameInput").focus();
      return;
    }
    if (!email || !email.includes("@")) {
      if (sErr) {
        sErr.textContent = "Please enter a valid Google email address.";
        sErr.classList.remove("hidden");
      }
      document.getElementById("socialEmailInput").focus();
      return;
    }

    setGoogleLoading(true);
    try {
      const res = await fetch("/api/auth/social", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider: state.socialProvider, email, full_name: name })
      });
      const data = await res.json();
      if (!res.ok || !data.user) {
        const msg = data.error || "Google sign-in failed. Please try again.";
        if (sErr) {
          sErr.textContent = msg;
          sErr.classList.remove("hidden");
        }
        if (googleInlineErr) {
          googleInlineErr.textContent = msg;
          googleInlineErr.classList.remove("hidden");
        }
        return;
      }
      document.getElementById("socialModal").classList.add("hidden");
      const realUser = await fetchRealUserProfile({
        phone: data.user.phone || "",
        token: data.token || ""
      });
      let bootPromise = null;
      await playBotLaunchAnimation(realUser.full_name || realUser.email || "User", () => {
        bootPromise = bootstrap();
      });
      if (bootPromise) await bootPromise;
    } catch {
      const msg = "Network error during Google sign-in. Please try again.";
      if (sErr) {
        sErr.textContent = msg;
        sErr.classList.remove("hidden");
      }
      if (googleInlineErr) {
        googleInlineErr.textContent = msg;
        googleInlineErr.classList.remove("hidden");
      }
    } finally {
      setGoogleLoading(false);
    }
  });

  document.getElementById("logoutBtn").addEventListener("click", performLogout);
}

/* ---------------- ONLINE / OFFLINE MODE ---------------- */

function getTzParts(date, timeZone) {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone,
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false
  });
  const parts = fmt.formatToParts(date);
  const map = {};
  for (const p of parts) {
    if (p.type !== "literal") map[p.type] = p.value;
  }
  const hr = Number(map.hour === "24" ? 0 : map.hour);
  const min = Number(map.minute || 0);
  return { weekday: map.weekday || "Mon", hour: hr, minute: min, totalMin: hr * 60 + min };
}

function getMarketStatus(ticker, nowInput = null) {
  const raw = String(ticker || state.activeTicker || "RELIANCE.NS").trim().toUpperCase();
  const now = nowInput instanceof Date ? nowInput : new Date(Date.now() + (state.clockOffsetMs || 0));

  if (raw.endsWith("-USD")) {
    return { isOpen: true, marketLabel: "24/7", statusText: "Market Live", nextOpenText: "" };
  }

  const isIndia = raw.endsWith(".NS") || raw.endsWith(".BO") || raw.includes("NSE") || raw.includes("BSE");
  if (isIndia) {
    const p = getTzParts(now, "Asia/Kolkata");
    const isMarketDay = p.weekday !== "Sun";
    const isOpen = isMarketDay && p.totalMin >= (9 * 60 + 15) && p.totalMin < (15 * 60 + 30);
    let nextOpenText = "";
    if (!isOpen) {
      if (isMarketDay && p.totalMin < (9 * 60 + 15)) nextOpenText = "Opens 9:15 AM IST";
      else if (["Sat", "Sun"].includes(p.weekday)) nextOpenText = "Opens Mon 9:15 AM IST";
      else nextOpenText = "Opens 9:15 AM IST";
    }
    return {
      isOpen,
      marketLabel: "NSE/BSE",
      statusText: isOpen ? "Market Live" : "Market Closed",
      nextOpenText
    };
  }

  // US stocks (NYSE/Nasdaq): 9:30 AM - 4:00 PM America/New_York (handles EDT/EST DST automatically)
  const ny = getTzParts(now, "America/New_York");
  const isMarketDay = ny.weekday !== "Sun";
  const isOpen = isMarketDay && ny.totalMin >= (9 * 60 + 30) && ny.totalMin < (16 * 60);

  let nextOpenText = "";
  if (!isOpen) {
    // Determine whether NY is currently in EDT (UTC-4 -> 7:00 PM IST) or EST (UTC-5 -> 8:00 PM IST)
    const tzName = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", timeZoneName: "short" })
      .formatToParts(now)
      .find((x) => x.type === "timeZoneName");
    const isDst = tzName && /EDT/i.test(tzName.value);
    const openIstTime = isDst ? "7:00 PM IST" : "8:00 PM IST";
    if (["Sat", "Sun"].includes(ny.weekday) && !(ny.weekday === "Sat" && ny.totalMin < 9 * 60 + 30)) {
      nextOpenText = `Opens Mon ${openIstTime}`;
    } else {
      nextOpenText = `Opens ${openIstTime}`;
    }
  }
  return {
    isOpen,
    marketLabel: "US Market",
    statusText: isOpen ? "Market Live" : "Market Closed",
    nextOpenText
  };
}

function updateHeroMarketStatus(ticker) {
  const el = document.getElementById("heroMarketStatus");
  if (!el) return;
  const st = getMarketStatus(ticker);
  const cls = st.isOpen ? "is-open" : "is-closed";
  el.className = `mkt-status-pill ${cls}`;
  const label = st.isOpen ? "Market Live" : (st.nextOpenText ? `Market Closed · ${st.nextOpenText}` : "Market Closed");
  el.innerHTML = `<span class="mkt-status-dot ${cls}" aria-hidden="true"></span><span>${escapeHtml(label)}</span>`;
}

function renderNetModeUI() {
  const btn = document.getElementById("netModeBtn");
  const refreshBtn = document.getElementById("refreshBtn");
  if (state.offlineMode) {
    btn.className = "mode-pill offline";
    btn.textContent = "🟠 Offline";
    refreshBtn.title = "Offline Cache Mode Active";
  } else {
    btn.className = "mode-pill online";
    btn.textContent = "🟢 Online";
    refreshBtn.title = "Fast Live Refresh";
  }
  if (state.overview) {
    const syncEpoch = Number(state.overview.last_loaded_epoch_ms) || (Date.now() + (state.clockOffsetMs || 0));
    const syncDate = new Date(syncEpoch);
    const hhmmss = syncDate.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true });
    const mktDate = getLiveClockDateIso();
    const st = getMarketStatus(state.activeTicker);
    const statusBadge = st.isOpen ? "Market Live" : `Market Closed${st.nextOpenText ? ` (${st.nextOpenText})` : ""}`;
    const isDesktop = window.innerWidth >= 920;
    if (state.offlineMode) {
      document.getElementById("lastLoadedText").textContent = `${state.overview.count} Assets · Offline Cached`;
    } else if (isDesktop) {
      const userTag = state.user ? `${state.user.full_name} · ` : "";
      document.getElementById("lastLoadedText").textContent = `${userTag}${state.overview.count} Assets · ${statusBadge} · Synced ${hhmmss}`;
    } else {
      document.getElementById("lastLoadedText").textContent = `${st.statusText} · ${mktDate}`;
    }
    updateHeroMarketStatus(state.activeTicker);
  }
}

function updateDeviceModeBadge() {
  const badge = document.getElementById("deviceModeBadge");
  if (!badge) return;
  const isLandscape = window.innerWidth >= 920 || (window.innerWidth > window.innerHeight && window.innerWidth >= 760);
  badge.textContent = isLandscape ? "💻 Landscape" : "📱 Portrait";
}

function syncClockFromServer(ov) {
  if (ov && typeof ov.server_epoch_ms === "number") {
    const diff = ov.server_epoch_ms - Date.now();
    state.clockOffsetMs = Math.abs(diff) < 5000 ? 0 : diff;
  } else if (ov && ov.server_time_iso) {
    const serverMs = Date.parse(ov.server_time_iso);
    if (!Number.isNaN(serverMs)) {
      const diff = serverMs - Date.now();
      state.clockOffsetMs = Math.abs(diff) < 5000 ? 0 : diff;
    }
  }
  const tick = () => {
    const el = document.getElementById("liveClockPill");
    if (!el) return;
    const now = new Date(Date.now() + (state.clockOffsetMs || 0));
    const dayStr = now.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
    const timeStr = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: true });
    el.textContent = `🕒 ${dayStr} · ${timeStr}`;
  };
  tick();
  if (!window.__clockInterval) {
    window.__clockInterval = setInterval(tick, 1000);
  }
}

function updateBackButtonState() {
  const backBtn = document.getElementById("topBackBtn");
  if (!backBtn) return;
  const hasModal = ["accountModal", "weeklyDigestModal", "chartZoomModal", "geminiVoiceModal", "socialModal"]
    .some((id) => {
      const el = document.getElementById(id);
      return el && !el.classList.contains("hidden");
    });
  backBtn.classList.toggle("at-root", !hasModal && state.navHistory.length <= 1);
}

function goBack() {
  // 1. Close topmost open modal first
  const modals = [
    ["accountModal", null],
    ["chartZoomModal", () => { state.zoomModalOpen = false; }],
    ["weeklyDigestModal", null],
    ["geminiVoiceModal", () => {
      state.orbOpen = false;
      if (state.listening && state.recognition) state.recognition.stop();
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    }],
    ["socialModal", null],
  ];
  for (const [id, cleanup] of modals) {
    const el = document.getElementById(id);
    if (el && !el.classList.contains("hidden")) {
      el.classList.add("hidden");
      if (cleanup) cleanup();
      updateBackButtonState();
      return;
    }
  }

  // 2. Pop navigation history
  if (state.navHistory.length > 1) {
    state.navHistory.pop();
    const prev = state.navHistory[state.navHistory.length - 1];
    if (prev.ticker && prev.ticker !== state.activeTicker) {
      state.activeTicker = prev.ticker;
      renderTickerStrip();
      loadStockDetail(prev.ticker);
    }
    switchTab(prev.tab, false);
    updateBackButtonState();
    return;
  }

  // 3. Root fallback: reset search/filters and scroll smoothly to top
  if (state.currentTab !== "markets") {
    switchTab("markets", false);
  } else {
    if (state.tickerFilter) {
      state.tickerFilter = "";
      document.getElementById("tickerSearchInput").value = "";
      renderTickerStrip();
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
    showToast("At Home Menu");
  }
  updateBackButtonState();
}

/* ---------------- NAVIGATION & CHARTS ---------------- */

function switchTab(tabName, pushHist = true) {
  state.currentTab = tabName;
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  document.querySelectorAll(".dnav-btn").forEach((b) => b.classList.remove("active"));
  document.getElementById(`tab-${tabName}`).classList.add("active");
  const mBtn = document.querySelector(`.nav-btn[data-tab="${tabName}"]`);
  if (mBtn) mBtn.classList.add("active");
  const dBtn = document.querySelector(`.dnav-btn[data-tab="${tabName}"]`);
  if (dBtn) dBtn.classList.add("active");
  if (typeof window.__positionGlassDrop === "function") window.__positionGlassDrop(mBtn, true);

  if (pushHist) {
    const last = state.navHistory[state.navHistory.length - 1];
    if (!last || last.tab !== tabName || last.ticker !== state.activeTicker) {
      state.navHistory.push({ tab: tabName, ticker: state.activeTicker });
      if (state.navHistory.length > 25) state.navHistory.shift();
      try { window.history.pushState({ tab: tabName, ticker: state.activeTicker }, ""); } catch {}
    }
  }
  updateBackButtonState();

  if (tabName === "markets") {
    requestAnimationFrame(drawAllCharts);
  } else if (tabName === "portfolio") {
    loadPortfolioTab();
  } else if (tabName === "sentiment") {
    loadSentiment();
  } else if (tabName === "financials") {
    loadFinancials();
  }
}

const STOCK_DOMAIN_MAP = {
  // India Top 50 (NSE)
  RELIANCE: "ril.com", TCS: "tcs.com", INFY: "infosys.com", HDFCBANK: "hdfcbank.com",
  ICICIBANK: "icicibank.com", SBIN: "bank.sbi", TATAMOTORS: "tatamotors.com", ITC: "itcportal.com",
  WIPRO: "wipro.com", BHARTIARTL: "airtel.in", AXISBANK: "axisbank.com", KOTAKBANK: "kotak.com",
  LT: "larsentoubro.com", HINDUNILVR: "hul.co.in", MARUTI: "marutisuzuki.com", BAJFINANCE: "bajajfinserv.in",
  ASIANPAINT: "asianpaints.com", SUNPHARMA: "sunpharma.com", TITAN: "titan.co.in", ADANIENT: "adani.com",
  ADANIPORTS: "adaniports.com", POWERGRID: "powergrid.in", NTPC: "ntpc.co.in", ONGC: "ongcindia.com",
  COALINDIA: "coalindia.in", JSWSTEEL: "jsw.in", TATASTEEL: "tatasteel.com", ULTRACEMCO: "ultratechcement.com",
  TECHM: "techmahindra.com", HCLTECH: "hcltech.com", NESTLEIND: "nestle.in", DRREDDY: "drreddys.com",
  CIPLA: "cipla.com", BAJAJFINSV: "bajajfinserv.in", "M&M": "mahindra.com", EICHERMOT: "eicher.in",
  HEROMOTOCO: "heromotocorp.com", INDUSINDBK: "indusind.com", APOLLOHOSP: "apollohospitals.com",
  DIVISLAB: "divislabs.com", GRASIM: "grasim.com", BRITANNIA: "britannia.co.in", HINDALCO: "hindalco.com",
  TATACONSUM: "tataconsum.com", BPCL: "bharatpetroleum.in", IOC: "iocl.com", ZOMATO: "zomato.com",
  PAYTM: "paytm.com", DMART: "dmartindia.com", HAL: "hal-india.co.in", BEL: "bel-india.in",
  "BAJAJ-AUTO": "bajajauto.com", SBILIFE: "sbilife.co.in", HDFCLIFE: "hdfclife.com",
  TRENT: "trentlimited.com", SHRIRAMFIN: "shriramfinance.in", HINDCOPPER: "hindustancopper.com",
  GOLDBEES: "mf.nipponindiaim.com", SILVERBEES: "mf.nipponindiaim.com",
  // Commodities
  "GC=F": "gold.org", "SI=F": "silverinstitute.org", "HG=F": "copper.org",
  "PL=F": "platinuminvestment.com", "CL=F": "cmegroup.com", "NG=F": "cmegroup.com",
  "ALI=F": "cmegroup.com",
  // US Top 100
  AAPL: "apple.com", MSFT: "microsoft.com", NVDA: "nvidia.com", GOOGL: "google.com", GOOG: "google.com",
  TSLA: "tesla.com", AMZN: "amazon.com", META: "meta.com", NFLX: "netflix.com", AMD: "amd.com",
  INTC: "intel.com", AVGO: "broadcom.com", ORCL: "oracle.com", CRM: "salesforce.com", ADBE: "adobe.com",
  CSCO: "cisco.com", QCOM: "qualcomm.com", UBER: "uber.com", ABNB: "airbnb.com", SHOP: "shopify.com",
  COIN: "coinbase.com", PLTR: "palantir.com", SNOW: "snowflake.com", CRWD: "crowdstrike.com",
  JPM: "jpmorganchase.com", BAC: "bankofamerica.com", GS: "goldmansachs.com", V: "visa.com",
  MA: "mastercard.com", JNJ: "jnj.com", UNH: "unitedhealthgroup.com", LLY: "lilly.com", PFE: "pfizer.com",
  PG: "pg.com", KO: "coca-colacompany.com", PEP: "pepsico.com", WMT: "walmart.com", COST: "costco.com",
  DIS: "thewaltdisneycompany.com", NKE: "nike.com", SBUX: "starbucks.com", XOM: "exxonmobil.com",
  CVX: "chevron.com", BA: "boeing.com", CAT: "caterpillar.com", GE: "ge.com",
  "BRK-B": "berkshirehathaway.com", HD: "homedepot.com", ABBV: "abbvie.com", TMO: "thermofisher.com",
  MRK: "merck.com", ACN: "accenture.com", LIN: "linde.com", MCD: "mcdonalds.com",
  ABT: "abbott.com", TXN: "ti.com", INTU: "intuit.com", DHR: "danaher.com",
  AMAT: "appliedmaterials.com", WFC: "wellsfargo.com", PM: "pmi.com", VZ: "verizon.com",
  IBM: "ibm.com", ISRG: "intuitive.com", NOW: "servicenow.com", AMGN: "amgen.com",
  RTX: "rtx.com", SPGI: "spglobal.com", AXP: "americanexpress.com", BKNG: "bookingholdings.com",
  BLK: "blackrock.com", T: "att.com", LOW: "lowes.com", UNP: "up.com",
  MS: "morganstanley.com", NEE: "nexteraenergy.com", HON: "honeywell.com", SYK: "stryker.com",
  ETN: "eaton.com", PANW: "paloaltonetworks.com", COP: "conocophillips.com", VRTX: "vrtx.com",
  LRCX: "lamresearch.com", SCHW: "schwab.com", BMY: "bms.com", C: "citigroup.com",
  MU: "micron.com", KLAC: "kla.com", DE: "deere.com", ADI: "analog.com",
  GILD: "gilead.com", ADP: "adp.com", MDT: "medtronic.com", MMC: "marshmclennan.com",
  CB: "chubb.com", FI: "fiserv.com", TJX: "tjx.com", SO: "southerncompany.com",
  DUK: "duke-energy.com", SNPS: "synopsys.com", CDNS: "cadence.com", ICE: "ice.com",
  CME: "cmegroup.com", REGN: "regeneron.com", PYPL: "paypal.com",
  // Crypto
  "BTC-USD": "bitcoin.org", "ETH-USD": "ethereum.org",
};
const TICKER_DOMAIN_MAP = STOCK_DOMAIN_MAP;

const __stockLogoCache = new Map();
const __stockLogoFailed = new Set();

function getStockLogoSources(symbol, companyName = "") {
  const raw = String(symbol || "").trim().toUpperCase();
  if (!raw) return [];
  const base = raw.replace(/\.(NS|BO)$/i, "");
  let domain = STOCK_DOMAIN_MAP[raw] || STOCK_DOMAIN_MAP[base] || "";
  if (!domain && !raw.endsWith("=F") && companyName) {
    const cleanWord = String(companyName).toLowerCase().replace(/\b(inc|corp|corporation|ltd|limited|co|group|plc|technologies|industries)\b/g, "").replace(/[^a-z0-9]/g, "");
    if (cleanWord.length >= 3) domain = `${cleanWord}.com`;
  }
  if (!domain) return [];
  return [
    `https://t2.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=https://${encodeURIComponent(domain)}&size=128`,
    `https://icons.duckduckgo.com/ip3/${encodeURIComponent(domain)}.ico`
  ];
}

function getStockLogoUrl(symbol, companyName = "") {
  const raw = String(symbol || "").trim().toUpperCase();
  if (__stockLogoCache.has(raw)) return __stockLogoCache.get(raw);
  const srcs = getStockLogoSources(symbol, companyName);
  const url = srcs[0] || "";
  __stockLogoCache.set(raw, url);
  return url;
}

function getStockMonogram(symbol) {
  const raw = String(symbol || "").trim().toUpperCase();
  if (raw === "GC=F") return "Au";
  if (raw === "SI=F") return "Ag";
  if (raw === "HG=F") return "Cu";
  if (raw === "CL=F") return "OIL";
  const clean = raw.replace(/\.(NS|BO)$/i, "").replace(/-USD$/, "");
  return clean.slice(0, 3) || "--";
}

window.__handleStockLogoError = function (imgEl, mono) {
  if (!imgEl || !imgEl.parentElement) return;
  const src = imgEl.getAttribute("data-logo-src") || imgEl.src || "";
  if (src) __stockLogoFailed.add(src);
  const fallback = imgEl.getAttribute("data-logo-fallback") || "";
  if (fallback && !__stockLogoFailed.has(fallback) && src !== fallback) {
    imgEl.setAttribute("data-logo-src", fallback);
    imgEl.removeAttribute("data-logo-fallback");
    imgEl.src = fallback;
    return;
  }
  const box = imgEl.parentElement;
  box.classList.add("is-monogram");
  box.innerHTML = `<span class="stock-logo-mono">${escapeHtml(mono)}</span>`;
};

function renderStockLogoHtml(symbol, companyName = "", sizeClass = "stock-logo-sm") {
  const mono = getStockMonogram(symbol);
  const srcs = getStockLogoSources(symbol, companyName).filter((u) => !__stockLogoFailed.has(u));
  if (!srcs.length) {
    return `<span class="stock-logo-box is-monogram ${sizeClass}" aria-hidden="true"><span class="stock-logo-mono">${escapeHtml(mono)}</span></span>`;
  }
  const primary = srcs[0];
  const secondary = srcs[1] || "";
  return `<span class="stock-logo-box ${sizeClass}" aria-hidden="true"><img src="${escapeHtml(primary)}" data-logo-src="${escapeHtml(primary)}" data-logo-fallback="${escapeHtml(secondary)}" alt="" loading="lazy" decoding="async" onload="if(this.naturalWidth<16&&this.naturalHeight<16){window.__handleStockLogoError(this,'${escapeHtml(mono)}')}" onerror="window.__handleStockLogoError(this,'${escapeHtml(mono)}')" /></span>`;
}

function getLiveClockDateIso() {
  const now = new Date(Date.now() + (state.clockOffsetMs || 0));
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatAsOfDate(asOf, fallbackDate) {
  return getLiveClockDateIso();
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
    const staleTag = stock.is_stale
      ? `<div class="tp-stale-tag">As of ${escapeHtml(formatAsOfDate(stock.as_of, stock.date))} · Offline/Stale</div>`
      : "";
    btn.innerHTML = `
      <div class="tp-head-row">${renderStockLogoHtml(stock.ticker, stock.company_name, "stock-logo-xs")}<div class="tp-sym">${star}${shortTick}</div></div>
      <div class="tp-price">${sym}${stock.close.toFixed(2)}</div>
      <div class="tp-chg ${cls}">${fmtSigned(stock.daily_return_pct)}</div>
      ${staleTag}
    `;
    btn.addEventListener("click", () => {
      state.activeTicker = stock.ticker;
      const last = state.navHistory[state.navHistory.length - 1];
      if (!last || last.ticker !== stock.ticker) {
        state.navHistory.push({ tab: state.currentTab, ticker: stock.ticker });
        if (state.navHistory.length > 25) state.navHistory.shift();
      }
      updateBackButtonState();
      renderTickerStrip();
      loadStockDetail(stock.ticker);
    });
    strip.appendChild(btn);
  }
}

function updateWatchButton() {
  const btn = document.getElementById("watchToggleBtn");
  if (!btn) return;
  const watched = state.watchlistSet.has(state.activeTicker);
  const lbl = btn.querySelector(".btn-label");
  if (lbl) {
    lbl.textContent = watched ? "Watched" : "Watch";
  } else {
    btn.textContent = watched ? "★ Watched" : "☆ Watch";
  }
  btn.title = watched ? "Remove from Watchlist" : "Add to Watchlist";
  btn.setAttribute("aria-label", btn.title);
  btn.classList.toggle("watched", watched);
}

function formatUserFriendlyEngine(raw) {
  const txt = String(raw || "").trim();
  const lower = txt.toLowerCase();
  if (!txt || lower.includes("fallback") || lower.includes("lexicon") || lower.includes("offline") || lower.includes("local-nlp") || lower.includes("gemini")) {
    return "StockAI Custom RAG";
  }
  return txt;
}

function prefetchAdjacentStocks(activeTicker) {
  if (state.offlineMode || !state.overview || !Array.isArray(state.overview.stocks)) return;
  const list = state.overview.stocks.filter((s) => state.activeGroup === "All" || s.market_group === state.activeGroup);
  const idx = list.findIndex((s) => s.ticker === activeTicker);
  if (idx < 0) return;
  const candidates = [list[idx + 1], list[idx - 1], list[idx + 2]].filter(Boolean).map((s) => s.ticker);
  const now = Date.now();
  for (const t of candidates) {
    const norm = String(t || "").trim().toUpperCase();
    const cached = __stockDetailCache.get(norm);
    if (cached && (now - cached.ts) < API_CACHE_TTL_MS) continue;
    if (__prefetchInFlight >= 2) break;
    __prefetchInFlight += 1;
    apiGet(`/api/stocks/${encodeURIComponent(norm)}?days=180`)
      .then((d) => {
        if (d && d.latest) {
          __stockDetailCache.set(norm, { ts: Date.now(), data: d });
          state.stockCache[norm] = d;
        }
      })
      .catch(() => {})
      .finally(() => {
        __prefetchInFlight = Math.max(0, __prefetchInFlight - 1);
      });
  }
}

async function loadStockDetail(ticker, forceRefresh = false) {
  const norm = String(ticker || "").trim().toUpperCase();
  if (!norm) return;
  const now = Date.now();
  const cachedEntry = !forceRefresh ? __stockDetailCache.get(norm) : null;
  const isFreshHit = Boolean(cachedEntry && (now - cachedEntry.ts) < API_CACHE_TTL_MS);

  const renderDetailFrame = (d, glideSpeedo = false) => {
    requestAnimationFrame(() => {
      if (state.activeTicker && state.activeTicker.toUpperCase() !== norm) return;
      state.stockDetail = d;
      state.scrubIndex = null;
      state.zoomOffset = 0;
      const sym = curSym(d.currency);
      state.currencySymbol = sym;

      const latest = d.latest;
      const heroLogoEl = document.getElementById("heroStockLogo");
      if (heroLogoEl) heroLogoEl.innerHTML = renderStockLogoHtml(d.ticker, d.company_name, "stock-logo-lg");
      document.getElementById("heroTicker").textContent = d.ticker;
      document.getElementById("heroSector").textContent = d.sector;
      document.getElementById("heroCompany").textContent = d.company_name;
      document.getElementById("heroPrice").textContent = `${sym}${latest.close.toFixed(2)}`;
      updateWatchButton();

      const visBars = getVisibleSeries();
      const winStart = visBars[0] || latest;
      const winRet = winStart.close ? ((latest.close - winStart.close) / winStart.close) * 100.0 : 0.0;

      const chgEl = document.getElementById("heroChange");
      const isUp = latest.daily_return_pct >= 0;
      const isStale = Boolean(d.is_stale || latest.is_stale || d.data_source === "stale_csv");
      if (isStale) {
        const asOfLabel = formatAsOfDate(d.as_of || latest.as_of, latest.date);
        chgEl.className = "hero-change stale-muted";
        chgEl.textContent = `${fmtSigned(latest.daily_return_pct)} · As of ${asOfLabel} · Offline/Stale · ${fmtSigned(winRet)} (${visBars.length}D)`;
      } else {
        chgEl.className = `hero-change ${isUp ? "pos" : "neg"}`;
        chgEl.textContent = `${fmtSigned(latest.daily_return_pct)} today · ${fmtSigned(winRet)} (${visBars.length}D)`;
      }

      const sup = Number(latest.support_20d || latest.low).toFixed(0);
      const res = Number(latest.resistance_20d || latest.high).toFixed(0);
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
      sentEl.textContent = `${d.avg_sentiment >= 0 ? "+" : ""}${d.avg_sentiment.toFixed(2)}`;
      sentEl.className = `kpi-val ${d.avg_sentiment >= 0.15 ? "pos" : d.avg_sentiment <= -0.15 ? "neg" : ""}`;
      document.getElementById("kpiSentSub").textContent = `${d.bullish_pct.toFixed(0)}% Bullish (${d.news.length} news)`;

      document.getElementById("kpiVal").textContent = `${latest.pe_ratio.toFixed(1)}x P/E`;
      document.getElementById("kpiValSub").textContent = `${sym}${latest.market_cap_b.toFixed(0)}B · Rev ${fmtSigned(latest.revenue_growth_yoy_pct)}`;

      const aiBadgeEl = document.getElementById("aiEngineBadge");
      if (aiBadgeEl) aiBadgeEl.textContent = formatUserFriendlyEngine(d.analysis_engine);
      document.getElementById("aiExecSummary").textContent = d.executive_summary || "No executive summary available.";
      document.getElementById("aiLatestInsight").textContent = d.latest_ai_insight || "No catalyst insight available.";
      document.getElementById("scrubReadout").textContent = "Pinch/scroll or drag chart to inspect OHLC, SMA, BB & MACD";

      if (state.zoomModalOpen) {
        document.getElementById("zoomTitle").textContent = `${d.ticker} · ${sym}${latest.close.toFixed(2)}`;
        document.getElementById("zoomSubtitle").textContent = d.company_name;
      }

      renderMarketMoodIndex(state.overview ? state.overview.stocks : [], d, glideSpeedo);
      updateHeroMarketStatus(d.ticker);
      renderNetModeUI();
      drawAllCharts();
    });
  };

  if (isFreshHit) {
    renderDetailFrame(cachedEntry.data, false);
    prefetchAdjacentStocks(norm);
    return;
  }

  let preRendered = false;
  if (!forceRefresh) {
    let fallback = state.stockCache[norm] || null;
    if (!fallback) {
      try {
        const saved = localStorage.getItem(`aistock_detail_${norm}`);
        if (saved) fallback = JSON.parse(saved);
      } catch {}
    }
    if (fallback && fallback.latest) {
      renderDetailFrame(fallback, false);
      preRendered = true;
    } else if (state.overview && Array.isArray(state.overview.stocks)) {
      const ovItem = state.overview.stocks.find((s) => s.ticker === norm);
      if (ovItem) {
        const sym = curSym(ovItem.currency);
        const heroLogoEl = document.getElementById("heroStockLogo");
        if (heroLogoEl) heroLogoEl.innerHTML = renderStockLogoHtml(ovItem.ticker, ovItem.company_name, "stock-logo-lg");
        document.getElementById("heroTicker").textContent = ovItem.ticker;
        document.getElementById("heroSector").textContent = ovItem.sector;
        document.getElementById("heroCompany").textContent = ovItem.company_name;
        document.getElementById("heroPrice").textContent = `${sym}${Number(ovItem.close).toFixed(2)}`;
        const chgEl = document.getElementById("heroChange");
        const isUp = Number(ovItem.daily_return_pct) >= 0;
        chgEl.className = `hero-change ${isUp ? "pos" : "neg"}`;
        chgEl.textContent = `${fmtSigned(ovItem.daily_return_pct)} ${ovItem.is_stale ? "· Cached" : "today"}`;
        updateWatchButton();
        updateHeroMarketStatus(ovItem.ticker);
      }
    }
  }

  if (state.offlineMode && preRendered) return;

  setTopProgress(true);
  try {
    const url = forceRefresh
      ? `/api/stocks/${encodeURIComponent(norm)}?days=180&refresh=1&_ts=${Date.now()}`
      : `/api/stocks/${encodeURIComponent(norm)}?days=180`;
    const data = await apiGet(url);
    if (data && data.latest) {
      __stockDetailCache.set(norm, { ts: Date.now(), data });
      state.stockCache[norm] = data;
      try {
        localStorage.setItem(`aistock_detail_${norm}`, JSON.stringify(data));
      } catch {}
      renderDetailFrame(data, preRendered);
      prefetchAdjacentStocks(norm);
    }
  } catch {
    if (!preRendered) {
      showToast(forceRefresh ? "Refresh failed — showing last loaded data" : "Connect Online once to cache this stock");
    }
  } finally {
    setTopProgress(false);
  }
  return;
}

function getVisibleSeries() {
  const detail = state.stockDetail;
  if (!detail || !detail.series.length) return [];
  const total = detail.series.length;
  const count = Math.max(10, Math.min(total, state.zoomCount));
  const maxOffset = Math.max(0, total - count);
  state.zoomOffset = Math.max(0, Math.min(maxOffset, state.zoomOffset));
  const end = total - state.zoomOffset;
  const start = Math.max(0, end - count);
  return detail.series.slice(start, end);
}

function adjustZoom(factor) {
  const detail = state.stockDetail;
  if (!detail) return;
  const total = detail.series.length;
  state.zoomCount = Math.max(10, Math.min(total, Math.round(state.zoomCount * factor)));
  state.scrubIndex = null;
  drawAllCharts();
}

function panChart(deltaBars) {
  const detail = state.stockDetail;
  if (!detail) return;
  const maxOffset = Math.max(0, detail.series.length - state.zoomCount);
  state.zoomOffset = Math.max(0, Math.min(maxOffset, state.zoomOffset + deltaBars));
  state.scrubIndex = null;
  drawAllCharts();
}

function drawAllCharts() {
  drawChartOnCanvas(document.getElementById("priceCanvas"), document.getElementById("scrubReadout"));
  if (state.zoomModalOpen) {
    drawChartOnCanvas(document.getElementById("zoomCanvas"), document.getElementById("zoomScrubReadout"));
  }
}

function drawChartOnCanvas(canvas, readoutEl) {
  const series = getVisibleSeries();
  if (!canvas || !series.length) return;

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
  const pad = { top: 12, right: 10, bottom: 22, left: 54 };
  const plotW = w - pad.left - pad.right;
  const priceH = (h - pad.top - pad.bottom) * 0.72;
  const subTop = pad.top + priceH + 8;
  const subH = (h - pad.top - pad.bottom) * 0.24;

  const highs = series.map((d) => Math.max(d.high, d.sma_20, d.sma_50, state.showBB ? (d.bb_upper || d.high) : d.high));
  const lows = series.map((d) => Math.min(d.low, d.sma_20, d.sma_50, state.showBB ? (d.bb_lower || d.low) : d.low));
  const maxP = Math.max(...highs) * 1.01;
  const minP = Math.min(...lows) * 0.99;
  const pRange = Math.max(0.01, maxP - minP);

  const xAt = (i) => pad.left + (series.length === 1 ? plotW / 2 : (i / (series.length - 1)) * plotW);
  const yAt = (p) => pad.top + ((maxP - p) / pRange) * priceH;

  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = "#E2E8F0";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#64748B";
  ctx.font = "11px system-ui, sans-serif";
  ctx.textAlign = "right";
  for (let g = 0; g <= 4; g++) {
    const val = minP + (g / 4) * pRange;
    const y = yAt(val);
    ctx.beginPath();
    ctx.moveTo(pad.left, y);
    ctx.lineTo(w - pad.right, y);
    ctx.stroke();
    ctx.fillText(`${sym}${val.toFixed(0)}`, pad.left - 6, y + 3);
  }

  if (state.showBB) {
    ctx.save();
    ctx.beginPath();
    series.forEach((d, i) => {
      const y = yAt(d.bb_upper || d.high);
      if (i === 0) ctx.moveTo(xAt(i), y);
      else ctx.lineTo(xAt(i), y);
    });
    for (let i = series.length - 1; i >= 0; i--) {
      ctx.lineTo(xAt(i), yAt(series[i].bb_lower || series[i].low));
    }
    ctx.closePath();
    ctx.fillStyle = "rgba(167, 139, 250, 0.12)";
    ctx.fill();
    ["bb_upper", "bb_lower"].forEach((key) => {
      ctx.beginPath();
      series.forEach((d, i) => {
        const y = yAt(d[key] || d.close);
        if (i === 0) ctx.moveTo(xAt(i), y);
        else ctx.lineTo(xAt(i), y);
      });
      ctx.strokeStyle = "rgba(167, 139, 250, 0.6)";
      ctx.lineWidth = 1;
      ctx.stroke();
    });
    ctx.restore();
  }

  const barW = Math.max(2.5, (plotW / series.length) * 0.65);
  if (state.showMACD) {
    const macds = series.map((d) => Number(d.macd || 0));
    const sigs = series.map((d) => Number(d.macd_signal || 0));
    const hists = series.map((d) => Number(d.macd_hist || 0));
    const maxAbsM = Math.max(0.5, ...macds.map(Math.abs), ...sigs.map(Math.abs), ...hists.map(Math.abs));
    const midY = subTop + subH / 2;
    const yM = (v) => midY - (v / maxAbsM) * (subH * 0.45);
    ctx.strokeStyle = "#CBD5E1";
    ctx.beginPath();
    ctx.moveTo(pad.left, midY);
    ctx.lineTo(w - pad.right, midY);
    ctx.stroke();
    series.forEach((d, i) => {
      const hv = Number(d.macd_hist || 0);
      const yTop = hv >= 0 ? yM(hv) : midY;
      const bh = Math.abs(yM(hv) - midY);
      ctx.fillStyle = hv >= 0 ? "rgba(5, 150, 105, 0.42)" : "rgba(220, 38, 38, 0.42)";
      ctx.fillRect(xAt(i) - barW / 2, yTop, barW, Math.max(1, bh));
    });
    [[macds, "#0284C7"], [sigs, "#D97706"]].forEach(([arr, col]) => {
      ctx.beginPath();
      arr.forEach((v, i) => (i === 0 ? ctx.moveTo(xAt(i), yM(v)) : ctx.lineTo(xAt(i), yM(v))));
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.4;
      ctx.stroke();
    });
  } else {
    const maxV = Math.max(...series.map((d) => d.volume), 1);
    series.forEach((d, i) => {
      const x = xAt(i) - barW / 2;
      const bh = (d.volume / maxV) * subH;
      ctx.fillStyle = d.close >= d.open ? "rgba(5, 150, 105, 0.26)" : "rgba(220, 38, 38, 0.26)";
      ctx.fillRect(x, subTop + subH - bh, barW, bh);
    });
  }

  if (state.chartType === "candle") {
    const cw = Math.max(3, (plotW / series.length) * 0.64);
    series.forEach((d, i) => {
      const cx = xAt(i);
      const color = d.close >= d.open ? "#059669" : "#DC2626";
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(cx, yAt(d.high));
      ctx.lineTo(cx, yAt(d.low));
      ctx.stroke();
      const top = yAt(Math.max(d.open, d.close));
      const bot = yAt(Math.min(d.open, d.close));
      ctx.fillRect(cx - cw / 2, top, cw, Math.max(2, bot - top));
    });
  } else {
    const lastUp = series[series.length - 1].close >= series[0].close;
    const lineColor = lastUp ? "#059669" : "#DC2626";
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + priceH);
    grad.addColorStop(0, lastUp ? "rgba(5, 150, 105, 0.22)" : "rgba(220, 38, 38, 0.22)");
    grad.addColorStop(1, "rgba(255, 255, 255, 0)");

    ctx.beginPath();
    series.forEach((d, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(d.close)) : ctx.lineTo(xAt(i), yAt(d.close))));
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2.2;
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
    series.forEach((d, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(d[key])) : ctx.lineTo(xAt(i), yAt(d[key]))));
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.restore();
  };
  drawOverlay("sma_20", "#0284C7", false);
  drawOverlay("sma_50", "#D97706", true);

  ctx.fillStyle = "#64748B";
  ctx.font = "10px system-ui, sans-serif";
  ctx.textAlign = "left";
  ctx.fillText(`${series[0].date} (${series.length} bars)`, pad.left, h - 4);
  ctx.textAlign = "right";
  ctx.fillText(series[series.length - 1].date, w - pad.right, h - 4);

  if (state.scrubIndex !== null && series[state.scrubIndex]) {
    const idx = state.scrubIndex;
    const item = series[idx];
    const cx = xAt(idx);
    const cy = yAt(item.close);

    ctx.save();
    ctx.strokeStyle = "rgba(56, 189, 248, 0.75)";
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(cx, pad.top);
    ctx.lineTo(cx, pad.top + priceH);
    ctx.stroke();
    ctx.restore();

    ctx.beginPath();
    ctx.arc(cx, cy, 4.5, 0, Math.PI * 2);
    ctx.fillStyle = "#38BDF8";
    ctx.fill();

    if (readoutEl) {
      readoutEl.textContent =
        `${item.date} · O:${sym}${item.open.toFixed(1)} H:${sym}${item.high.toFixed(1)} L:${sym}${item.low.toFixed(1)} C:${sym}${item.close.toFixed(2)} (${fmtSigned(item.daily_return_pct)}) · RSI ${item.rsi_14.toFixed(1)}`;
    }
  }
}

function attachChartInteractions(canvas) {
  let pinchStartDist = null;
  const updateFromClientX = (clientX) => {
    const vis = getVisibleSeries();
    if (!vis.length) return;
    const rect = canvas.getBoundingClientRect();
    const padLeft = 54;
    const padRight = 10;
    const plotW = Math.max(1, rect.width - padLeft - padRight);
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left - padLeft) / plotW));
    state.scrubIndex = Math.round(ratio * (vis.length - 1));
    drawAllCharts();
  };

  canvas.addEventListener("pointerdown", (e) => updateFromClientX(e.clientX));
  canvas.addEventListener("pointermove", (e) => {
    if (e.buttons > 0 || e.pointerType === "touch") updateFromClientX(e.clientX);
  });

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    adjustZoom(e.deltaY < 0 ? 0.8 : 1.25);
  }, { passive: false });

  canvas.addEventListener("touchstart", (e) => {
    if (e.touches.length === 2) {
      pinchStartDist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
    }
  }, { passive: true });

  canvas.addEventListener("touchmove", (e) => {
    if (e.touches.length === 2 && pinchStartDist) {
      const dist = Math.hypot(
        e.touches[0].clientX - e.touches[1].clientX,
        e.touches[0].clientY - e.touches[1].clientY
      );
      if (Math.abs(dist - pinchStartDist) > 18) {
        adjustZoom(dist > pinchStartDist ? 0.85 : 1.18);
        pinchStartDist = dist;
      }
    }
  }, { passive: true });
}

/* ---------------- BACKTESTER, AI ASSISTANT, PORTFOLIO, SENTIMENT ---------------- */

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
    out.textContent = "Backtest requires server connection.";
  } finally {
    btn.disabled = false;
  }
}

function applyAssistantAction(action) {
  if (!action || !action.type) return;
  if (action.type === "switch_tab" && action.target) {
    switchTab(action.target);
    showToast(`Navigated to ${action.label || action.target}`);
  } else if (action.type === "open_ticker" && action.target) {
    jumpToAsset(action.target);
    showToast(`Opened ${action.target} live chart`);
  } else if (action.type === "open_account") {
    const profileBtn = document.getElementById("headerProfileBtn");
    if (profileBtn) profileBtn.click();
    const targetBtn = document.querySelector(`#acctTabs .acct-tab-btn[data-acct-tab="${action.target || "settings"}"]`);
    if (targetBtn) targetBtn.click();
  }
}

async function ensureMicPermission() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return { granted: false, reason: "Mic API unavailable — use HTTPS or localhost in Chrome/Edge." };
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop());
    return { granted: true };
  } catch (err) {
    const name = (err && err.name) || "";
    if (name === "NotAllowedError" || name === "PermissionDeniedError") {
      return { granted: false, reason: "Microphone permission denied — allow mic access in browser settings." };
    }
    if (name === "NotFoundError" || name === "DevicesNotFoundError") {
      return { granted: false, reason: "No microphone detected — connect an audio input or type below." };
    }
    return { granted: false, reason: "Could not access microphone cleanly." };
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
  thinking.innerHTML = `<div class="chat-meta">AI Stock Analysis · StockAI Custom RAG</div><div class="chat-bubble muted">Analyzing live market &amp; portfolio data...</div>`;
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

    const metaParts = [formatUserFriendlyEngine(data.engine || "StockAI Custom RAG"), data.language_detected || "auto"];
    if (refs) metaParts.push(`Assets: ${refs}`);
    const discHtml = data.disclaimer ? `<div class="chat-disclaimer">${escapeHtml(data.disclaimer)}</div>` : "";
    thinking.innerHTML = `
      <div class="chat-meta">${escapeHtml(metaParts.join(" · "))}</div>
      <div class="chat-bubble">${formatChatMarkdown(answerText)}${discHtml}<button type="button" class="speak-btn">🔊 Listen</button></div>
    `;
    thinking.querySelector(".speak-btn").addEventListener("click", () => speakText(answerText, data.language_detected));
    if (data.action) applyAssistantAction(data.action);
    if (state.autoSpeak) speakText(answerText, data.language_detected);
  } catch {
    thinking.innerHTML = `<div class="chat-meta">AI Stock Analysis</div><div class="chat-bubble neg">Could not reach AI assistant endpoint.</div>`;
  } finally {
    sendBtn.disabled = false;
    thinking.scrollIntoView({ behavior: "smooth", block: "end" });
  }
}

function setupVoiceInput() {
  const micBtn = document.getElementById("micBtn");
  const orbBtn = document.getElementById("voiceOrbBtn");
  const waveEl = document.getElementById("orbWaveBars");
  const orbFallbackForm = document.getElementById("orbFallbackForm");
  const orbManualInp = document.getElementById("orbManualInput");
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;

  const setOrbState = (cls, label) => {
    orbBtn.classList.remove("listening", "thinking", "speaking");
    if (cls) orbBtn.classList.add(cls);
    if (waveEl) {
      waveEl.classList.toggle("active", cls === "listening" || cls === "speaking");
      waveEl.classList.toggle("speaking", cls === "speaking");
    }
    document.getElementById("orbStateLabel").textContent = label;
  };

  const runVoiceQuery = async (queryText) => {
    const clean = String(queryText || "").trim();
    if (!clean) return;
    document.getElementById("orbTranscript").textContent = `"${clean}"`;
    setOrbState("thinking", "Thinking with StockAI Intelligence...");

    const feed = document.getElementById("chatFeed");
    const uDiv = document.createElement("div");
    uDiv.className = "chat-msg user";
    uDiv.innerHTML = `<div class="chat-meta">You (Voice)</div><div class="chat-bubble">${escapeHtml(clean)}</div>`;
    feed.appendChild(uDiv);

    try {
      const res = await fetch("/api/voice-query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: clean,
          focus_ticker: state.activeTicker,
          history: state.chatHistory.slice(-4),
          voice_mode: true
        })
      });
      const data = await res.json();
      if (!res.ok || data.error_code) {
        const errMsg = data.answer || data.error || `Voice service unavailable (HTTP ${res.status})`;
        const aDiv = document.createElement("div");
        aDiv.className = "chat-msg assistant";
        aDiv.innerHTML = `<div class="chat-meta">StockAI Intelligence · ${escapeHtml(data.error_code || "Notice")}</div><div class="chat-bubble neg">${escapeHtml(errMsg)}</div>`;
        feed.appendChild(aDiv);
        document.getElementById("orbReplyBox").textContent = errMsg;
        speakText(errMsg, data.language_detected || "english", () => setOrbState("", "Tap mic to speak"));
        return;
      }
      const ans = data.answer || "No response.";
      state.chatHistory.push({ role: "user", content: clean });
      state.chatHistory.push({ role: "assistant", content: ans });
      if (state.chatHistory.length > 10) state.chatHistory = state.chatHistory.slice(-10);

      const aDiv = document.createElement("div");
      aDiv.className = "chat-msg assistant";
      aDiv.innerHTML = `<div class="chat-meta">${escapeHtml(formatUserFriendlyEngine(data.engine || "StockAI Custom RAG"))} · ${escapeHtml(data.language_detected || "auto")}</div><div class="chat-bubble">${formatChatMarkdown(ans)}</div>`;
      feed.appendChild(aDiv);

      document.getElementById("orbReplyBox").innerHTML =
        `<div class="muted" style="font-size:0.72rem;margin-bottom:6px;">${escapeHtml(formatUserFriendlyEngine(data.engine || "StockAI Custom RAG"))} · ${escapeHtml(data.language_detected || "auto")}</div>` +
        formatChatMarkdown(ans);

      if (data.action) {
        applyAssistantAction(data.action);
        document.getElementById("geminiVoiceModal").classList.add("hidden");
        state.orbOpen = false;
      }

      if (state.orbMuted) {
        if (state.orbOpen) setOrbState("", "Reply ready (Audio muted) — tap orb to speak");
        return;
      }

      if (state.orbOpen) setOrbState("speaking", "Speaking StockAI RAG response...");
      speakText(ans, data.language_detected, () => {
        if (state.orbOpen) {
          setOrbState("", "Tap orb to speak again");
          if (state.orbAutoLoop && SpeechRec) setTimeout(startListening, 550);
        }
      });
    } catch {
      setOrbState("", "Error reaching StockAI assistant — type below or tap orb to retry");
    }
  };

  if (orbFallbackForm) {
    orbFallbackForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const q = orbManualInp.value.trim();
      if (!q) return;
      orbManualInp.value = "";
      if (state.listening && state.recognition) {
        try { state.recognition.stop(); } catch {}
      }
      await runVoiceQuery(q);
    });
  }

  let rec = null;
  const startListening = async () => {
    if (!SpeechRec || !rec) {
      const msg = "SpeechRecognition unsupported in this browser — type your question below.";
      if (state.orbOpen) setOrbState("", msg);
      else showToast(msg);
      return;
    }
    if (state.listening) return;
    const perm = await ensureMicPermission();
    if (!perm.granted) {
      if (state.orbOpen) setOrbState("", `${perm.reason} Use the text box below.`);
      else showToast(perm.reason);
      return;
    }
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    rec.lang = state.micLang;
    state.listening = true;
    micBtn.classList.add("listening");
    if (state.orbOpen) {
      document.getElementById("orbTranscript").textContent = "Listening...";
      setOrbState("listening", "Listening... Speak now (StockAI RAG Ready)");
    }
    try {
      rec.start();
    } catch {
      state.listening = false;
      micBtn.classList.remove("listening");
    }
  };

  if (!SpeechRec) {
    micBtn.addEventListener("click", () => showToast("Voice recognition unsupported here — use text chat"));
    orbBtn.addEventListener("click", () => setOrbState("", "Mic SpeechRecognition unavailable — type your prompt below"));
    return;
  }

  rec = new SpeechRec();
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  state.recognition = rec;

  rec.onresult = async (event) => {
    let interimText = "";
    let finalText = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const chunk = event.results[i][0].transcript;
      if (event.results[i].isFinal) finalText += chunk;
      else interimText += chunk;
    }

    if (interimText && state.orbOpen) {
      document.getElementById("orbTranscript").textContent = `"${interimText.trim()}"`;
    }
    if (!finalText) return;

    const transcript = finalText.trim();
    state.listening = false;
    micBtn.classList.remove("listening");

    if (state.orbOpen) {
      await runVoiceQuery(transcript);
      return;
    }

    document.getElementById("chatInput").value = transcript;
    askAssistant(transcript);
  };

  rec.onerror = (ev) => {
    state.listening = false;
    micBtn.classList.remove("listening");
    const err = ev && ev.error ? ev.error : "";
    const msg = err === "not-allowed"
      ? "Mic permission denied — allow mic access or type below"
      : err === "no-speech"
        ? "No speech detected — tap orb and speak clearly"
        : "Could not capture voice — type below or tap orb to retry";
    if (state.orbOpen) setOrbState("", msg);
    else showToast(msg);
  };

  rec.onend = () => {
    state.listening = false;
    micBtn.classList.remove("listening");
  };

  micBtn.addEventListener("click", () => {
    if (state.listening) rec.stop();
    else startListening();
  });

  orbBtn.addEventListener("click", () => {
    if (state.listening) {
      rec.stop();
      setOrbState("", "Paused — tap orb to speak");
    } else {
      startListening();
    }
  });
}

function renderPortfolioSectorDonut(allocList, totalValue) {
  const card = document.getElementById("pfSectorDonutCard");
  const svg = document.getElementById("pfSectorDonutSvg");
  const valEl = document.getElementById("pfDonutTotalVal");
  const leg = document.getElementById("pfSectorLegend");
  if (!card || !svg || !leg) return;

  const items = Array.isArray(allocList) ? allocList.filter((x) => Number(x.value) > 0) : [];
  if (!items.length || totalValue <= 0) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");
  if (valEl) valEl.textContent = fmtPortfolioPreferred(totalValue);

  const palette = ["#3979ED", "#20C997", "#6B9CFF", "#38BDF8", "#F59E0B", "#94A3B8"];
  const r = 66;
  const circ = 2 * Math.PI * r;
  let offset = 0;

  const circles = [
    `<circle cx="90" cy="90" r="${r}" fill="none" stroke="rgba(255,255,255,0.08)" stroke-width="20"></circle>`
  ];
  const pills = [];

  items.forEach((item, idx) => {
    const color = palette[idx % palette.length];
    const frac = Math.max(0, Number(item.pct || 0) / 100);
    const segLen = Math.max(2, frac * circ);
    circles.push(
      `<circle cx="90" cy="90" r="${r}" fill="none" stroke="${color}" stroke-width="20" stroke-dasharray="${segLen.toFixed(2)} ${(circ - segLen).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" stroke-linecap="butt"></circle>`
    );
    offset += segLen;
    pills.push(
      `<span class="pf-legend-pill"><i class="pf-legend-dot" style="background:${color};"></i><span>${escapeHtml(item.sector)} · ${Number(item.pct).toFixed(1)}%</span></span>`
    );
  });

  svg.innerHTML = circles.join("");
  leg.innerHTML = pills.join("");
}

async function loadPortfolioTab() {
  const hList = document.getElementById("holdingsList");
  if (hList && !hList.children.length) {
    hList.innerHTML = `<div class="card-block skeleton-shimmer" style="min-height:86px;"></div>`;
  }
  try {
    const [pf, wl, al] = await Promise.all([
      apiGet("/api/portfolio"),
      apiGet("/api/watchlist"),
      apiGet("/api/alerts"),
    ]);
    state.watchlistSet = new Set((wl.items || []).map((i) => i.ticker));

    if (state.overview) {
      for (const selId of ["pfTickerSelect", "wlTickerSelect"]) {
        const sel = document.getElementById(selId);
        if (!sel.children.length) {
          for (const s of state.overview.stocks) {
            const opt = document.createElement("option");
            opt.value = s.ticker;
            opt.textContent = `${s.ticker} (${curSym(s.currency)}${s.close.toFixed(2)})`;
            sel.appendChild(opt);
          }
        }
      }
    }

    const sum = pf.summary;
    document.getElementById("pfCurrentVal").textContent = fmtPortfolioPreferred(sum.current_value);
    document.getElementById("pfInvestedSub").textContent = fmtPortfolioPreferred(sum.total_invested);
    const cntEl = document.getElementById("pfHoldingsCount");
    if (cntEl) cntEl.textContent = `${sum.holdings_count} ${sum.holdings_count === 1 ? "Asset" : "Assets"}`;

    const pnlEl = document.getElementById("pfTotalPnl");
    pnlEl.textContent = `${sum.total_pnl >= 0 ? "+" : ""}${fmtPortfolioPreferred(sum.total_pnl)} (${fmtSigned(sum.total_pnl_pct)})`;
    pnlEl.className = `kpi-val ${sum.total_pnl >= 0 ? "pos" : "neg"}`;

    const dayPct = Number(sum.day_pnl_pct || 0);
    const dayEl = document.getElementById("pfDayPnl");
    dayEl.textContent = `${sum.day_pnl >= 0 ? "+" : ""}${fmtPortfolioPreferred(sum.day_pnl)} (${fmtSigned(dayPct)})`;
    dayEl.className = `kpi-sub ${sum.day_pnl >= 0 ? "pos" : "neg"}`;

    renderPortfolioSectorDonut(pf.sector_allocation || [], sum.current_value || 0);

    const hList = document.getElementById("holdingsList");
    hList.innerHTML = "";
    if (!pf.holdings.length) {
      hList.innerHTML = `<div class="card-block muted">No holdings yet. Add your first stock or commodity above to track live P&amp;L.</div>`;
    } else {
      for (const h of pf.holdings) {
        const sym = curSym(h.currency);
        const cls = h.pnl >= 0 ? "pos" : "neg";
        const card = document.createElement("article");
        card.className = "screener-card";
        card.innerHTML = `
          <div class="sc-top">
            <div class="stock-row-identity">
              ${renderStockLogoHtml(h.ticker, h.company_name || "", "stock-logo-sm")}
              <div class="stock-row-text">
                <strong>${h.ticker}</strong>
                <span class="muted stock-row-name" style="font-size:0.76rem;">Qty ${h.quantity} · Avg ${sym}${h.buy_price.toFixed(2)}</span>
              </div>
            </div>
            <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
              <span class="pf-pnl-pill ${cls}">${h.pnl >= 0 ? "+" : ""}${sym}${Math.abs(h.pnl).toFixed(0)} (${fmtSigned(h.pnl_pct)})</span>
              <button type="button" class="del-btn" data-id="${h.id}">Remove</button>
            </div>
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
      const wst = getMarketStatus(w.ticker);
      const wDotCls = wst.isOpen ? "is-open" : "is-closed";
      row.innerHTML = `
        <div class="sc-top" style="margin-bottom:0;">
          <div class="stock-row-identity">
            ${renderStockLogoHtml(w.ticker, w.company_name || "", "stock-logo-sm")}
            <div class="stock-row-text">
              <strong>${w.ticker}</strong> <span class="${cls}" style="font-size:0.78rem;">${sym}${w.close.toFixed(2)} (${fmtSigned(w.daily_return_pct)})</span>
              <div class="muted stock-row-name" style="font-size:0.72rem;display:flex;align-items:center;gap:5px;"><span class="mkt-status-dot ${wDotCls}" aria-hidden="true"></span><span>${wst.statusText}</span> · RSI ${w.rsi_14.toFixed(1)} · ${w.trend_signal}${targetText}</div>
            </div>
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
  } catch {
    showToast("Portfolio requires server connection");
  }
}

async function loadSentiment() {
  const nList = document.getElementById("newsFeedList");
  if (nList && !nList.children.length) {
    nList.innerHTML = `<div class="card-block skeleton-shimmer" style="min-height:92px;"></div><div class="card-block skeleton-shimmer" style="min-height:92px;"></div>`;
  }
  const tickerParam = state.sentScopeFocusOnly ? state.activeTicker : "ALL";
  const url = `/api/sentiment?ticker=${encodeURIComponent(tickerParam)}&label=${encodeURIComponent(state.sentLabel)}&q=${encodeURIComponent(state.sentQuery)}`;
  const data = await apiGetCached(url, API_CACHE_TTL_MS);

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
  const scList = document.getElementById("companyScreenerList");
  if (scList && !scList.children.length) {
    scList.innerHTML = `<div class="card-block skeleton-shimmer" style="min-height:88px;"></div><div class="card-block skeleton-shimmer" style="min-height:88px;"></div>`;
  }
  const data = await apiGetCached(`/api/financials?sector=${encodeURIComponent(state.finSector)}&group=${encodeURIComponent(state.finGroup)}`, API_CACHE_TTL_MS);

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
        <div class="stock-row-identity">
          ${renderStockLogoHtml(c.ticker, c.company_name, "stock-logo-sm")}
          <div class="stock-row-text">
            <strong style="font-size:0.95rem;">${c.ticker}</strong>
            <span class="muted stock-row-name" style="font-size:0.76rem;">${escapeHtml(c.company_name)}</span>
          </div>
        </div>
        <div style="text-align:right;flex-shrink:0;">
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
        <span class="icon-label">${renderStockLogoHtml(s.ticker, s.company_name || "", "stock-logo-xs")} <span>${s.ticker} <span class="muted" style="font-weight:400;">(${s.sector})</span></span></span>
        <span style="color:${color};">${fmtSigned(s.period_return_pct)}</span>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${widthPct}%;background:${color};"></div></div>
    `;
    list.appendChild(row);
  }
}

function jumpToAsset(ticker) {
  state.activeTicker = ticker;
  renderTickerStrip();
  switchTab("markets");
  loadStockDetail(ticker);
  document.getElementById("heroCard").scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderLiveMarquee(stocks) {
  const track = document.getElementById("liveMarqueeTrack");
  if (!track || !stocks.length) return;
  const picks = [
    ...stocks.filter((s) => ["RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "NVDA", "AAPL", "TSLA", "GC=F", "SI=F", "HG=F", "BTC-USD"].includes(s.ticker)),
    ...stocks.slice(0, 8)
  ].slice(0, 14);
  const itemsHtml = picks.map((s) => {
    const sym = curSym(s.currency);
    const up = s.daily_return_pct >= 0;
    const arrow = up ? "▲" : "▼";
    return `<button type="button" class="mq-item" data-jump="${s.ticker}">` +
      renderStockLogoHtml(s.ticker, s.company_name, "stock-logo-xs") +
      `<span>${s.ticker.replace(".NS", "")}</span>` +
      `<span>${sym}${s.close.toFixed(2)}</span>` +
      `<span class="${up ? "mq-up" : "mq-down"}">${arrow} ${Math.abs(s.daily_return_pct).toFixed(2)}%</span>` +
      `</button>`;
  }).join("");
  track.innerHTML = itemsHtml + itemsHtml;
  track.querySelectorAll(".mq-item").forEach((btn) => {
    btn.addEventListener("click", () => jumpToAsset(btn.dataset.jump));
  });
}

function ensureSpeedometerTicks() {
  const g = document.getElementById("speedoTicksGroup");
  if (!g || g.dataset.built === "1") return;
  g.dataset.built = "1";
  const cx = 130;
  const cy = 128;
  const rOuter = 99;
  for (let v = 0; v <= 100; v += 5) {
    const deg = -120 + (v / 100) * 240;
    const rad = (deg - 90) * (Math.PI / 180);
    const isMajor = v % 20 === 0;
    const isMid = v % 10 === 0;
    const rInner = isMajor ? 84 : (isMid ? 88 : 92);
    const x1 = cx + rInner * Math.cos(rad);
    const y1 = cy + rInner * Math.sin(rad);
    const x2 = cx + rOuter * Math.cos(rad);
    const y2 = cy + rOuter * Math.sin(rad);
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("x1", x1.toFixed(1));
    line.setAttribute("y1", y1.toFixed(1));
    line.setAttribute("x2", x2.toFixed(1));
    line.setAttribute("y2", y2.toFixed(1));
    line.setAttribute("stroke", isMajor ? "rgba(255,255,255,0.72)" : "rgba(226,232,240,0.34)");
    line.setAttribute("stroke-width", isMajor ? "2" : "1.1");
    line.setAttribute("stroke-linecap", "round");
    g.appendChild(line);

    if (isMajor) {
      const rTxt = 72;
      const tx = cx + rTxt * Math.cos(rad);
      const ty = cy + rTxt * Math.sin(rad) + 3;
      const txt = document.createElementNS("http://www.w3.org/2000/svg", "text");
      txt.setAttribute("x", tx.toFixed(1));
      txt.setAttribute("y", ty.toFixed(1));
      txt.setAttribute("text-anchor", "middle");
      txt.setAttribute("class", "speedo-tick-label");
      txt.textContent = String(v);
      g.appendChild(txt);
    }
  }
}

function clampScore(v) {
  return Math.max(4, Math.min(98, Math.round(v)));
}

function computeSpeedometerMetrics(stocks, detail) {
  const list = Array.isArray(stocks) ? stocks : [];
  if (detail && detail.latest) {
    const lt = detail.latest;
    const dayPct = Number(lt.daily_return_pct || detail.day_change_pct || 0);
    const winPct = Number(detail.window_return_pct || 0);
    const volSpike = Number(lt.volume_spike_ratio || 1);
    const momentum = clampScore(50 + dayPct * 5.5 + winPct * 0.45 + (volSpike - 1) * 8);

    const rsi = Number(lt.rsi_14 || 50);
    const rsiScore = rsi >= 45 && rsi <= 68 ? 72 : (rsi > 68 ? Math.max(35, 72 - (rsi - 68) * 1.4) : Math.max(20, rsi * 1.1));
    const macdDiff = Number(lt.macd || 0) - Number(lt.macd_signal || 0);
    const trendBoost = lt.trend_signal === "Bullish" ? 14 : -14;
    const smaBoost = Number(lt.close || 0) >= Number(lt.sma_20 || 0) ? 7 : -7;
    const technicals = clampScore(rsiScore + trendBoost + smaBoost + Math.max(-14, Math.min(14, macdDiff * 4)));

    const avgSent = Number(detail.avg_sentiment || 0);
    const bullPct = Number(detail.bullish_pct || 50);
    const sentiment = clampScore(((avgSent + 1) / 2) * 65 + (bullPct / 100) * 35);

    const revG = Number(lt.revenue_growth_yoy_pct || 0);
    const margin = Number(lt.profit_margin_pct || 0);
    const pe = Number(lt.pe_ratio || 22);
    const peAdj = pe > 0 && pe <= 35 ? 10 : (pe > 60 ? -8 : 0);
    const forecast = clampScore(48 + revG * 0.8 + margin * 0.55 + peAdj);

    const score = clampScore(momentum * 0.28 + technicals * 0.30 + sentiment * 0.24 + forecast * 0.18);
    let statusLabel = "Neutral";
    let zoneClass = "mmi-zone-neutral";
    let tipColor = "#F59E0B";
    if (score >= 75) { statusLabel = "Strong Buy"; zoneClass = "mmi-zone-greed"; tipColor = "#20C997"; }
    else if (score >= 58) { statusLabel = "Buy"; zoneClass = "mmi-zone-greed"; tipColor = "#20C997"; }
    else if (score <= 24) { statusLabel = "Strong Sell"; zoneClass = "mmi-zone-fear"; tipColor = "#FF6470"; }
    else if (score <= 42) { statusLabel = "Sell"; zoneClass = "mmi-zone-fear"; tipColor = "#FF6470"; }

    const shortT = String(detail.ticker || "STOCK").replace(".NS", "");
    const verdict = `${shortT} rates ${statusLabel} (${score}/100) — ${lt.trend_signal || "Neutral"} trend, RSI ${rsi.toFixed(0)}, AI sentiment ${avgSent >= 0 ? "+" : ""}${avgSent.toFixed(2)}.`;
    const stMkt = getMarketStatus(detail.ticker);
    return {
      tickerLabel: `${shortT} · ${stMkt.statusText}`,
      score,
      momentum,
      technicals,
      sentiment,
      forecast,
      statusLabel,
      zoneClass,
      tipColor,
      verdict
    };
  }

  const n = Math.max(1, list.length);
  const bullRatio = list.filter((s) => s.trend_signal === "Bullish").length / n;
  const avgDay = list.reduce((a, s) => a + Number(s.daily_return_pct || 0), 0) / n;
  const avgRsi = list.reduce((a, s) => a + Number(s.rsi_14 || 50), 0) / n;
  const avgSent = list.reduce((a, s) => a + Number(s.avg_sentiment || 0), 0) / n;
  const avgRev = list.reduce((a, s) => a + Number(s.revenue_growth_yoy_pct || 0), 0) / n;

  const momentum = clampScore(50 + avgDay * 8);
  const technicals = clampScore(bullRatio * 68 + (avgRsi >= 45 && avgRsi <= 68 ? 22 : 10));
  const sentiment = clampScore(((avgSent + 1) / 2) * 100);
  const forecast = clampScore(50 + avgRev * 0.9);
  const score = clampScore(momentum * 0.25 + technicals * 0.30 + sentiment * 0.25 + forecast * 0.20);

  let statusLabel = "Neutral";
  let zoneClass = "mmi-zone-neutral";
  let tipColor = "#F59E0B";
  if (score >= 75) { statusLabel = "Strong Buy"; zoneClass = "mmi-zone-greed"; tipColor = "#20C997"; }
  else if (score >= 58) { statusLabel = "Buy"; zoneClass = "mmi-zone-greed"; tipColor = "#20C997"; }
  else if (score <= 24) { statusLabel = "Strong Sell"; zoneClass = "mmi-zone-fear"; tipColor = "#FF6470"; }
  else if (score <= 42) { statusLabel = "Sell"; zoneClass = "mmi-zone-fear"; tipColor = "#FF6470"; }

  return {
    tickerLabel: "Market Pulse",
    score,
    momentum,
    technicals,
    sentiment,
    forecast,
    statusLabel,
    zoneClass,
    tipColor,
    verdict: `Broad Market Pulse is ${statusLabel} (${score}/100) across ${list.length} tracked assets.`
  };
}

function setSpeedometerVisual(val, tipColor) {
  const clamped = Math.max(0, Math.min(100, Number(val) || 0));
  window.__speedoCurrentScore = clamped;
  const angle = -120 + (clamped / 100) * 240;
  const needle = document.getElementById("mmiNeedle");
  const shadow = document.getElementById("speedoNeedleShadow");
  const arc = document.getElementById("speedoGlowArc");
  const tip = document.getElementById("speedoNeedleTip");
  const badge = document.getElementById("mmiScoreBadge");

  if (needle) needle.setAttribute("transform", `rotate(${angle.toFixed(1)} 130 128)`);
  if (shadow) shadow.setAttribute("transform", `translate(3, 4) rotate(${angle.toFixed(1)} 130 128)`);
  if (arc) {
    const totalLen = 385.37;
    arc.style.strokeDashoffset = (totalLen * (1 - clamped / 100)).toFixed(2);
  }
  if (tip && tipColor) tip.setAttribute("fill", tipColor);
  if (badge) badge.textContent = String(Math.round(clamped));
}

function animateSpeedometerGlide(targetScore, tipColor) {
  if (window.__speedoRaf) {
    cancelAnimationFrame(window.__speedoRaf);
    window.__speedoRaf = null;
  }
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const startVal = Number.isFinite(window.__speedoCurrentScore) ? window.__speedoCurrentScore : targetScore;
  if (reduceMotion || Math.abs(targetScore - startVal) < 0.5) {
    setSpeedometerVisual(targetScore, tipColor);
    return;
  }
  const t0 = performance.now();
  const dur = 360;
  const step = (now) => {
    const p = Math.min(1, (now - t0) / dur);
    const eased = 1 - Math.pow(1 - p, 3);
    setSpeedometerVisual(startVal + (targetScore - startVal) * eased, tipColor);
    if (p < 1) {
      window.__speedoRaf = requestAnimationFrame(step);
    } else {
      window.__speedoRaf = null;
    }
  };
  window.__speedoRaf = requestAnimationFrame(step);
}

function animateSpeedometerSweep(targetScore, tipColor) {
  if (window.__speedoRaf) {
    cancelAnimationFrame(window.__speedoRaf);
    window.__speedoRaf = null;
  }
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduceMotion) {
    setSpeedometerVisual(targetScore, tipColor);
    return;
  }

  const t0 = performance.now();
  const p1End = 440;
  const p2End = 880;
  const p3End = 1620;
  const easeOutCubic = (x) => 1 - Math.pow(1 - x, 3);
  const easeInOutCubic = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);

  const step = (now) => {
    const elapsed = now - t0;
    let val = targetScore;
    if (elapsed < p1End) {
      val = 100 * easeOutCubic(elapsed / p1End);
    } else if (elapsed < p2End) {
      val = 100 * (1 - easeInOutCubic((elapsed - p1End) / (p2End - p1End)));
    } else if (elapsed < p3End) {
      const p = (elapsed - p2End) / (p3End - p2End);
      const settle = 1 - Math.pow(1 - p, 3) * Math.cos(p * Math.PI * 1.15);
      val = Math.max(0, Math.min(100, targetScore * settle));
    } else {
      setSpeedometerVisual(targetScore, tipColor);
      window.__speedoRaf = null;
      return;
    }
    setSpeedometerVisual(val, tipColor);
    window.__speedoRaf = requestAnimationFrame(step);
  };
  window.__speedoRaf = requestAnimationFrame(step);
}

function renderMarketMoodIndex(stocks, detail = null, glideOnly = false) {
  if ((!stocks || !stocks.length) && !detail) return;
  ensureSpeedometerTicks();
  const m = computeSpeedometerMetrics(stocks, detail || state.stockDetail);

  const pill = document.getElementById("speedoTickerPill");
  const txt = document.getElementById("mmiText");
  const mEl = document.getElementById("speedoSubMomentum");
  const tEl = document.getElementById("speedoSubTechnicals");
  const sEl = document.getElementById("speedoSubSentiment");
  const fEl = document.getElementById("speedoSubForecast");
  const vEl = document.getElementById("speedoAiVerdict");

  if (pill) pill.textContent = m.tickerLabel;
  if (txt) {
    txt.textContent = m.statusLabel;
    txt.className = `speedo-status-label ${m.zoneClass}`;
  }
  if (mEl) mEl.textContent = `${m.momentum}`;
  if (tEl) tEl.textContent = `${m.technicals}`;
  if (sEl) sEl.textContent = `${m.sentiment}`;
  if (fEl) fEl.textContent = `${m.forecast}`;
  if (vEl) vEl.textContent = m.verdict;

  if (glideOnly && window.__speedoSweptOnce) {
    animateSpeedometerGlide(m.score, m.tipColor);
  } else {
    window.__speedoSweptOnce = true;
    animateSpeedometerSweep(m.score, m.tipColor);
  }
}

function setupFeatureCarousel(stocks) {
  if (!stocks.length) return;
  const bearish = [...stocks].sort((a, b) => a.daily_return_pct - b.daily_return_pct).slice(0, 2);
  const healthy = [...stocks].sort((a, b) => b.period_return_pct - a.period_return_pct)[0];
  const flagContainer = document.getElementById("redFlagRows");
  if (flagContainer && bearish.length && healthy) {
    const f1 = healthy;
    const f2 = bearish[0];
    const f3 = bearish[1] || healthy;
    flagContainer.innerHTML = `
      <div class="redflag-row" data-jump="${f1.ticker}"><span>${escapeHtml(f1.company_name.slice(0, 24))}</span><span class="pos">${fmtSigned(f1.period_return_pct)}</span></div>
      <div class="redflag-row flagged" data-jump="${f2.ticker}"><span>${escapeHtml(f2.company_name.slice(0, 24))}</span><span class="flag-badge">▶</span></div>
      <div class="redflag-row" data-jump="${f3.ticker}"><span>${escapeHtml(f3.company_name.slice(0, 24))}</span><span class="muted">RSI ${f3.rsi_14.toFixed(0)}</span></div>
      <svg class="magnifier-lens" viewBox="0 0 64 64" fill="none">
        <circle cx="27" cy="27" r="18" fill="rgba(255,255,255,0.48)" stroke="#334155" stroke-width="4.5" />
        <line x1="40" y1="40" x2="57" y2="57" stroke="#1E293B" stroke-width="6" stroke-linecap="round" />
      </svg>`;
    flagContainer.querySelectorAll(".redflag-row").forEach((r) => {
      r.addEventListener("click", () => jumpToAsset(r.dataset.jump));
    });
  }

  const topG = [...stocks].sort((a, b) => b.daily_return_pct - a.daily_return_pct)[0];
  if (topG) {
    document.getElementById("carouselAlertTitle").textContent = `${topG.ticker.replace(".NS", "")} surges ${fmtSigned(topG.daily_return_pct)}`;
  }
  if (healthy) {
    document.getElementById("carouselForecastTag").textContent = `${healthy.ticker.replace(".NS", "")} ${fmtSigned(healthy.period_return_pct)} ↑`;
  }

  const showSlide = (idx) => {
    state.carouselIdx = idx % 4;
    document.querySelectorAll("#ttCarouselCard .tt-slide").forEach((s) => s.classList.toggle("active", Number(s.dataset.slide) === state.carouselIdx));
    document.querySelectorAll("#ttDots .tt-dot").forEach((d) => d.classList.toggle("active", Number(d.dataset.idx) === state.carouselIdx));
    const btn = document.getElementById("ttCarouselActionBtn");
    const labels = ["Scan Portfolio & Alerts →", "View Live Alerts →", "Open Screener & Diversify →", "Explore AI Forecasts →"];
    if (btn) btn.textContent = labels[state.carouselIdx] || "Track Portfolio →";
  };

  if (!window.__carouselBound) {
    window.__carouselBound = true;
    state.carouselIdx = 0;
    document.querySelectorAll("#ttDots .tt-dot").forEach((dot) => {
      dot.addEventListener("click", () => showSlide(Number(dot.dataset.idx)));
    });
    document.getElementById("ttCarouselActionBtn").addEventListener("click", () => {
      switchTab(state.carouselIdx >= 2 ? "financials" : "portfolio");
    });
    setInterval(() => {
      if (!document.getElementById("appShell").classList.contains("hidden") &&
          document.getElementById("tab-markets").classList.contains("active")) {
        showSlide((state.carouselIdx || 0) + 1);
      }
    }, 4400);
  }
}

function buildSparkPath(isUp, seed = 1) {
  const pts = isUp
    ? [30, 27, 29, 23, 25, 18, 20, 12, 14, 6 + (seed % 4)]
    : [8, 10, 9, 15, 13, 21, 19, 25, 24, 30 - (seed % 4)];
  return pts.map((y, i) => `${i === 0 ? "M" : "L"} ${i * 8} ${y}`).join(" ");
}

function renderMarketSparks(stocks) {
  const strip = document.getElementById("marketSparkStrip");
  if (!strip || !stocks.length) return;
  const targets = [
    { label: "🇮🇳 India Top 50", item: stocks.find((s) => s.ticker === "RELIANCE.NS") || stocks[0] },
    { label: "🇺🇸 US Tech Leader", item: stocks.find((s) => s.ticker === "NVDA") || stocks[0] },
    { label: "🪙 Gold (COMEX)", item: stocks.find((s) => s.ticker === "GC=F") || stocks[0] },
    { label: "🥈 Silver (COMEX)", item: stocks.find((s) => s.ticker === "SI=F") || stocks[0] },
    { label: "🔶 Copper Futures", item: stocks.find((s) => s.ticker === "HG=F") || stocks[0] },
    { label: "₿ Bitcoin USD", item: stocks.find((s) => s.ticker === "BTC-USD") || stocks[0] },
  ];
  strip.innerHTML = "";
  targets.forEach((t, idx) => {
    const s = t.item;
    if (!s) return;
    const up = s.daily_return_pct >= 0;
    const sym = curSym(s.currency);
    const col = up ? "#059669" : "#DC2626";
    const card = document.createElement("div");
    card.className = "spark-card";
    card.innerHTML = `
      <div>
        <div class="spark-title">${t.label}</div>
        <div class="spark-val">${sym}${s.close.toFixed(2)}</div>
        <div class="spark-chg ${up ? "pos" : "neg"}">${up ? "▲" : "▼"} ${Math.abs(s.daily_return_pct).toFixed(2)}%</div>
      </div>
      <svg class="spark-svg" viewBox="0 0 72 34">
        <path class="spark-line-anim" d="${buildSparkPath(up, idx)}" fill="none" stroke="${col}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
      </svg>`;
    card.addEventListener("click", () => jumpToAsset(s.ticker));
    strip.appendChild(card);
  });
}

function renderTodaysMovers(mode = "gainers") {
  const list = document.getElementById("todaysMoversList");
  if (!list || !state.overview) return;
  const stocks = [...state.overview.stocks];
  let picks = [];
  if (mode === "losers") picks = stocks.sort((a, b) => a.daily_return_pct - b.daily_return_pct).slice(0, 5);
  else if (mode === "active") picks = stocks.sort((a, b) => (b.volume_spike_ratio || 1) - (a.volume_spike_ratio || 1)).slice(0, 5);
  else if (mode === "bullish") picks = stocks.sort((a, b) => b.avg_sentiment - a.avg_sentiment).slice(0, 5);
  else picks = stocks.sort((a, b) => b.daily_return_pct - a.daily_return_pct).slice(0, 5);

  list.innerHTML = "";
  picks.forEach((s, i) => {
    const sym = curSym(s.currency);
    const up = s.daily_return_pct >= 0;
    const row = document.createElement("div");
    row.className = "mover-row";
    row.style.animationDelay = `${i * 55}ms`;
    row.innerHTML = `
      <div class="mover-left" style="min-width:0;flex:1;">
        ${renderStockLogoHtml(s.ticker, s.company_name, "stock-logo-md")}
        <div class="stock-row-text">
          <div class="mover-name stock-row-name">${escapeHtml(s.company_name)}</div>
          <div class="mover-sub">${s.ticker} · RSI ${s.rsi_14.toFixed(0)} · AI ${s.avg_sentiment >= 0 ? "+" : ""}${s.avg_sentiment.toFixed(2)}</div>
        </div>
      </div>
      <div class="mover-right">
        <div class="mover-price">${sym}${s.close.toFixed(2)}</div>
        <div class="mover-pct ${up ? "pos" : "neg"}">${up ? "▲" : "▼"} ${Math.abs(s.daily_return_pct).toFixed(2)}%</div>
      </div>`;
    row.addEventListener("click", () => jumpToAsset(s.ticker));
    list.appendChild(row);
  });
}

function setupWeeklyDigestModal(stocks) {
  if (window.__digestBound) return;
  window.__digestBound = true;
  let slideIdx = 0;

  const renderStory = () => {
    const body = document.getElementById("storySlideBody");
    const head = document.getElementById("storyHeaderTitle");
    const segs = document.querySelectorAll("#storyProgressRow .story-prog-seg");
    segs.forEach((seg, i) => {
      seg.classList.remove("done", "active");
      if (i < slideIdx) seg.classList.add("done");
      else if (i === slideIdx) seg.classList.add("active");
    });

    const ov = state.overview ? state.overview.stocks : [];
    const gainers = [...ov].sort((a, b) => b.daily_return_pct - a.daily_return_pct).slice(0, 3);
    const metals = ov.filter((s) => ["GC=F", "SI=F", "HG=F", "NVDA"].includes(s.ticker)).slice(0, 4);

    if (slideIdx === 0) {
      head.textContent = "01 · Market Snapshot";
      body.innerHTML = metals.map((s, idx) => {
        const up = s.daily_return_pct >= 0;
        const sym = curSym(s.currency);
        return `
          <div style="display:flex;align-items:center;justify-content:space-between;padding:12px 0;border-bottom:1px solid var(--border);">
            <div>
              <div style="font-size:0.74rem;font-weight:800;color:var(--muted);">${s.ticker}</div>
              <div style="font-size:1.15rem;font-weight:800;">${sym}${s.close.toFixed(2)} <span class="${up ? "pos" : "neg"}" style="font-size:0.8rem;">${fmtSigned(s.daily_return_pct)}</span></div>
            </div>
            <svg class="spark-svg" viewBox="0 0 72 34">
              <path class="spark-line-anim" d="${buildSparkPath(up, idx)}" fill="none" stroke="${up ? "#059669" : "#DC2626"}" stroke-width="2.4" stroke-linecap="round" />
            </svg>
          </div>`;
      }).join("") + `<div style="margin-top:14px;background:var(--surface-2);border-radius:12px;padding:12px;font-size:0.82rem;color:var(--muted);">Global markets &amp; metals stay active across ${ov.length} tracked assets with live FinBERT &amp; Gemini insights.</div>`;
    } else if (slideIdx === 1) {
      head.textContent = "02 · Top Movers & AI Signals";
      body.innerHTML = `<ul class="guide-list" style="color:var(--text);font-size:0.86rem;line-height:1.65;">` +
        gainers.map((s) => `<li><strong>${s.ticker} (${escapeHtml(s.company_name)})</strong> gained <span class="pos">${fmtSigned(s.daily_return_pct)}</span> today with RSI14 at ${s.rsi_14.toFixed(1)} and AI Sentiment <strong>${s.avg_sentiment >= 0 ? "+" : ""}${s.avg_sentiment.toFixed(2)}</strong>.</li>`).join("") +
        `<li>Gold (GC=F), Silver (SI=F) &amp; Copper (HG=F) futures remain directly queryable in Tamil, Tanglish &amp; English via StockAI Voice AI.</li>` +
        `</ul>`;
    } else {
      head.textContent = "03 · Key Market Events & Catalysts";
      body.innerHTML = `
        <table style="width:100%;border-collapse:collapse;font-size:0.8rem;">
          <thead><tr style="border-bottom:2px solid var(--border);text-align:left;color:var(--muted);"><th style="padding:8px 4px;">Market</th><th style="padding:8px 4px;">AI Catalyst Insight</th></tr></thead>
          <tbody>
            <tr style="border-bottom:1px solid var(--border);"><td style="padding:10px 4px;font-weight:700;">🇮🇳 India 50</td><td style="padding:10px 4px;">Banking, IT &amp; Energy momentum tracked with SMA 20/50 &amp; RSI alerts.</td></tr>
            <tr style="border-bottom:1px solid var(--border);"><td style="padding:10px 4px;font-weight:700;">🇺🇸 US 100</td><td style="padding:10px 4px;">AI chips &amp; mega-cap tech earnings driving volume spikes.</td></tr>
            <tr><td style="padding:10px 4px;font-weight:700;">🪙 Metals</td><td style="padding:10px 4px;">Gold, Silver &amp; Copper reacting to macro yields &amp; industrial demand.</td></tr>
          </tbody>
        </table>`;
    }
    document.getElementById("storyNextBtn").textContent = slideIdx >= 2 ? "Done ✓" : "Next Story →";
  };

  document.getElementById("storyTriggerBtn").addEventListener("click", () => {
    slideIdx = 0;
    document.getElementById("weeklyDigestModal").classList.remove("hidden");
    renderStory();
  });
  document.getElementById("closeStoryBtn").addEventListener("click", () => {
    document.getElementById("weeklyDigestModal").classList.add("hidden");
  });
  document.getElementById("storyPrevBtn").addEventListener("click", () => {
    slideIdx = Math.max(0, slideIdx - 1);
    renderStory();
  });
  document.getElementById("storyNextBtn").addEventListener("click", () => {
    if (slideIdx >= 2) {
      document.getElementById("weeklyDigestModal").classList.add("hidden");
      return;
    }
    slideIdx += 1;
    renderStory();
  });
}

function setupSipCalculator() {
  if (window.__sipBound) return;
  window.__sipBound = true;
  const amtEl = document.getElementById("sipAmountInput");
  const yrsEl = document.getElementById("sipYearsRange");
  const calc = () => {
    const p = Math.max(100, Number(amtEl.value || 5000));
    const y = Math.max(1, Number(yrsEl.value || 5));
    const r = 0.14 / 12;
    const n = y * 12;
    const fv = p * (((Math.pow(1 + r, n) - 1) / r) * (1 + r));
    document.getElementById("sipYearsLabel").textContent = String(y);
    document.getElementById("sipSummaryYrs").textContent = String(y);
    document.getElementById("sipResultVal").textContent = `₹${Math.round(fv).toLocaleString("en-IN")}`;
  };
  amtEl.addEventListener("input", calc);
  yrsEl.addEventListener("input", calc);
  calc();
}

function setupFaqAccordion() {
  if (window.__faqBound) return;
  window.__faqBound = true;
  document.querySelectorAll("#faqList .faq-q").forEach((btn) => {
    btn.addEventListener("click", () => {
      btn.parentElement.classList.toggle("open");
    });
  });
}

function renderMorningBrief(stocks) {
  const list = Array.isArray(stocks) ? stocks : [];
  if (!list.length) return;
  const dateEl = document.getElementById("morningBriefDate");
  const macroEl = document.getElementById("mbMacroText");
  const moverEl = document.getElementById("mbMoverText");
  const moodEl = document.getElementById("mbMoodText");

  const inStocks = list.filter((s) => s.market_group === "India Top 50");
  const usStocks = list.filter((s) => s.market_group === "US Top 100");
  const gold = list.find((s) => s.ticker === "GC=F");
  const avgPct = (arr) => arr.length ? arr.reduce((a, s) => a + Number(s.daily_return_pct || 0), 0) / arr.length : 0;

  if (dateEl) {
    dateEl.textContent = getLiveClockDateIso();
  }
  if (macroEl) {
    const inAvg = avgPct(inStocks);
    const usAvg = avgPct(usStocks);
    const gTxt = gold ? ` · Gold ${fmtSigned(gold.daily_return_pct)}` : "";
    macroEl.innerHTML = `US <span class="${usAvg >= 0 ? "pos" : "neg"}">${fmtSigned(usAvg)}</span> · India <span class="${inAvg >= 0 ? "pos" : "neg"}">${fmtSigned(inAvg)}</span>${gTxt}`;
  }
  if (moverEl) {
    const sorted = [...list].sort((a, b) => Number(b.daily_return_pct || 0) - Number(a.daily_return_pct || 0));
    const topG = sorted[0];
    const topL = sorted[sorted.length - 1];
    moverEl.innerHTML = `${escapeHtml(topG.ticker.replace(".NS", ""))} <span class="pos">${fmtSigned(topG.daily_return_pct)}</span> · ${escapeHtml(topL.ticker.replace(".NS", ""))} <span class="neg">${fmtSigned(topL.daily_return_pct)}</span>`;
  }
  if (moodEl) {
    const m = computeSpeedometerMetrics(list, null);
    moodEl.innerHTML = `<span class="${m.zoneClass}">${m.score}/100 (${m.statusLabel})</span> · ${list.filter((s) => s.trend_signal === "Bullish").length}/${list.length} Bullish`;
  }
}

async function loadEarningsStrip(retryIfWarming = true) {
  const card = document.getElementById("earningsStripCard");
  const box = document.getElementById("earningsStripList");
  if (!card || !box || state.offlineMode) return;
  try {
    const res = await apiGetCached("/api/earnings", 300000);
    const items = (res && Array.isArray(res.items)) ? res.items : [];
    if (!items.length) {
      card.classList.add("hidden");
      if (res && res.warming && retryIfWarming) {
        setTimeout(() => {
          __apiMemCache.delete("/api/earnings");
          loadEarningsStrip(false);
        }, 3500);
      }
      return;
    }
    card.classList.remove("hidden");
    box.innerHTML = items.map((it) => {
      const shortT = escapeHtml(String(it.ticker || "").replace(".NS", ""));
      const dLabel = it.days_away === 0 ? "Today" : (it.days_away === 1 ? "Tomorrow" : it.earnings_date);
      return `
        <button type="button" class="earnings-pill" data-earn-ticker="${escapeHtml(it.ticker)}">
          ${renderStockLogoHtml(it.ticker, it.company_name || "", "stock-logo-xs")}
          <span class="earnings-pill-meta">
            <span class="earnings-pill-sym">${shortT}</span>
            <span class="earnings-pill-date">${escapeHtml(dLabel)}</span>
          </span>
        </button>
      `;
    }).join("");
    box.querySelectorAll(".earnings-pill").forEach((b) => {
      b.addEventListener("click", () => jumpToAsset(b.dataset.earnTicker));
    });
  } catch {
    card.classList.add("hidden");
  }
}

function renderDailyHfUpdate(ov) {
  if (!ov) return;
  const dateEl = document.getElementById("dailyHfDate");
  const engEl = document.getElementById("dailyHfEngine");
  const sumEl = document.getElementById("dailyHfSummary");
  const moversDate = document.getElementById("moversDateTag");
  const mktDate = getLiveClockDateIso();
  if (moversDate && mktDate) moversDate.textContent = `Day ${mktDate}`;

  const hero3dStat = document.getElementById("hero3dLiveStat");
  if (hero3dStat && ov.stocks && ov.stocks.length) {
    const bullCnt = ov.stocks.filter((s) => s.trend_signal === "Bullish").length;
    const stHdr = getMarketStatus(state.activeTicker);
    hero3dStat.textContent = `${bullCnt}/${ov.stocks.length} Assets Bullish · ${stHdr.statusText}`;
  }

  const brief = ov.daily_llm_brief || {};
  if (dateEl) dateEl.textContent = `(${brief.market_date || mktDate || "Today"})`;
  if (engEl) engEl.textContent = formatUserFriendlyEngine(brief.engine || "StockAI Intelligence");
  if (sumEl) {
    sumEl.classList.remove("skeleton-shimmer");
    if (brief.summary) {
      sumEl.innerHTML = formatChatMarkdown(brief.summary);
    } else if (ov.stocks && ov.stocks.length) {
      const bull = ov.stocks.filter((s) => s.trend_signal === "Bullish").length;
      const topG = [...ov.stocks].sort((a, b) => b.daily_return_pct - a.daily_return_pct)[0];
      sumEl.textContent = `Market Date ${mktDate}: ${bull}/${ov.stocks.length} assets in Bullish trend. Top Mover: ${topG.ticker} (${fmtSigned(topG.daily_return_pct)}). Auto-generating full Hugging Face LLM summary...`;
    }
  }
}

async function bootstrap(forceRefresh = false) {
  let refreshErrored = false;

  // Cap "Syncing..." badge to <= 3.5s so UI never looks stuck
  if (!window.__syncBadgeTimer) {
    window.__syncBadgeTimer = setTimeout(() => {
      const lbl = document.getElementById("lastLoadedText");
      if (lbl && lbl.textContent.includes("Syncing")) {
        const cnt = (state.overview && state.overview.count) || 162;
        const stCap = getMarketStatus(state.activeTicker);
        lbl.textContent = `${cnt} Assets · ${stCap.statusText}`;
      }
    }, 3500);
  }

  const paintOverview = (glideSpeedo = false) => {
    if (!state.overview || !Array.isArray(state.overview.stocks) || !state.overview.stocks.length) return;
    const urlTick = new URLSearchParams(window.location.search).get("ticker");
    if (urlTick && !window.__urlTickerApplied) {
      window.__urlTickerApplied = true;
      state.activeTicker = urlTick.trim().toUpperCase();
    } else if (!state.overview.stocks.some((s) => s.ticker === state.activeTicker)) {
      state.activeTicker = state.overview.stocks[0].ticker;
    }
    syncClockFromServer(state.overview);
    updateDeviceModeBadge();
    renderNetModeUI();
    if (state.user) syncUserProfileUI();
    renderDailyHfUpdate(state.overview);
    renderMorningBrief(state.overview.stocks);
    renderLiveMarquee(state.overview.stocks);
    renderTickerStrip();
    renderMarketSparks(state.overview.stocks);
    renderTodaysMovers("gainers");
    updateBackButtonState();
    renderMarketMoodIndex(state.overview.stocks, state.stockDetail, glideSpeedo);
  };

  try {
    // 1. Instant cached UI first (<50ms)
    if (!state.overview) {
      try {
        const cachedOv = localStorage.getItem("aistock_overview");
        if (cachedOv) {
          const parsed = JSON.parse(cachedOv);
          if (parsed && Array.isArray(parsed.stocks) && parsed.stocks.length > 0) {
            state.overview = parsed;
            paintOverview(false);
          }
        }
      } catch {}
    }

    const hadCached = Boolean(state.overview && Array.isArray(state.overview.stocks) && state.overview.stocks.length);

    // 2. Quiet background / live sync
    if (!state.overview || !state.offlineMode || forceRefresh) {
      const ovUrl = forceRefresh
        ? `/api/overview?refresh=1&_ts=${Date.now()}`
        : `/api/overview?_ts=${Date.now()}`;
      try {
        const [ov, wl] = await Promise.all([
          apiGet(ovUrl),
          apiGet(`/api/watchlist?_ts=${Date.now()}`).catch(() => ({ items: [] }))
        ]);
        if (ov && Array.isArray(ov.stocks) && ov.stocks.length > 0) {
          if (forceRefresh) clearApiCache();
          state.overview = ov;
          state.watchlistSet = new Set((wl.items || []).map((i) => i.ticker));
          try {
            localStorage.setItem("aistock_overview", JSON.stringify(ov));
          } catch {}
        } else {
          refreshErrored = true;
        }
      } catch {
        refreshErrored = true;
      }
    }

    if (!state.overview || !Array.isArray(state.overview.stocks) || !state.overview.stocks.length) {
      showToast("Failed to load market data");
      return false;
    }

    if (refreshErrored && forceRefresh) {
      showToast("Refresh failed — showing last loaded data");
    }

    paintOverview(hadCached && !forceRefresh);
    await loadStockDetail(state.activeTicker, forceRefresh);

    const scheduleIdle = window.requestIdleCallback || ((fn) => setTimeout(fn, 60));
    scheduleIdle(() => {
      if (!state.overview) return;
      renderMarketMoodIndex(state.overview.stocks, state.stockDetail, true);
      loadEarningsStrip();
      setupFeatureCarousel(state.overview.stocks);
      renderMarketSparks(state.overview.stocks);
      renderTodaysMovers("gainers");
      setupWeeklyDigestModal(state.overview.stocks);
      setupSipCalculator();
      setupFaqAccordion();
    });
    if (!window.__autoSyncTimer) {
      window.__autoSyncTimer = setInterval(() => {
        if (!state.offlineMode && !document.hidden) bootstrap();
      }, 60000);
    }
    return !refreshErrored;
  } catch {
    showToast(state.overview ? "Refresh failed — showing last loaded data" : "Failed to load market data");
    return false;
  }
}

function bindEvents() {
  document.getElementById("topBackBtn").addEventListener("click", goBack);
  window.addEventListener("popstate", () => goBack());
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Backspace") return;
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target && e.target.isContentEditable)) return;
    e.preventDefault();
    goBack();
  });

  document.querySelectorAll(".nav-btn, .dnav-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      if (typeof window.__spawnWaterRipple === "function") {
        window.__spawnWaterRipple(e, btn);
      }
      if (btn.dataset.tab === "settings") {
        if (typeof window.__positionGlassDrop === "function") window.__positionGlassDrop(btn, true);
        document.querySelectorAll("#bottomNav .nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
        if (typeof window.__openLcProfileModal === "function") {
          window.__openLcProfileModal();
        } else if (typeof window.__openAccountSettingsTab === "function") {
          window.__openAccountSettingsTab("settings");
        }
        return;
      }
      switchTab(btn.dataset.tab);
    });
  });

  document.getElementById("seeAllSectorsBtn").addEventListener("click", () => switchTab("financials"));

  document.querySelectorAll("#moversTabChips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#moversTabChips .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      renderTodaysMovers(chip.dataset.mover);
    });
  });

  document.querySelectorAll("[data-jump]").forEach((el) => {
    el.addEventListener("click", () => jumpToAsset(el.dataset.jump));
  });

  document.getElementById("orbitExploreUsBtn").addEventListener("click", () => {
    state.finGroup = "US Top 100";
    switchTab("financials");
  });

  document.getElementById("netModeBtn").addEventListener("click", () => {
    state.offlineMode = !state.offlineMode;
    localStorage.setItem("aistock_offline", state.offlineMode ? "1" : "0");
    renderNetModeUI();
    showToast(state.offlineMode ? "Switched to Offline Cache Mode" : "Switched to Online Mode");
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

  let tickerSearchTimer = null;
  let globalSearchSeq = 0;
  const searchInp = document.getElementById("tickerSearchInput");
  const searchDrop = document.getElementById("globalSearchDropdown");

  const closeSearchDropdown = () => {
    if (searchDrop) searchDrop.classList.add("hidden");
  };

  const renderSearchDropdown = (q, localItems, remoteItems, isLoadingRemote = false) => {
    if (!searchDrop) return;
    const cleanQ = String(q || "").trim();
    if (!cleanQ) {
      closeSearchDropdown();
      return;
    }

    const parts = [];
    if (localItems.length) {
      parts.push(`<div class="gs-section-hdr">Curated Markets (${localItems.length})</div>`);
      for (const s of localItems.slice(0, 6)) {
        const exch = s.ticker.endsWith(".NS") ? "NSE" : (s.ticker.endsWith(".BO") ? "BSE" : (s.ticker.endsWith("=F") ? "COMEX" : "US"));
        parts.push(`
          <button type="button" class="gs-item" data-gs-sym="${escapeHtml(s.ticker)}">
            <span class="gs-left">
              ${renderStockLogoHtml(s.ticker, s.company_name, "stock-logo-xs")}
              <span class="gs-meta">
                <div class="gs-sym">${escapeHtml(s.ticker)}</div>
                <div class="gs-name">${escapeHtml(s.company_name)}</div>
              </span>
            </span>
            <span class="gs-badges">
              <span class="gs-exch-pill">${exch}</span>
            </span>
          </button>
        `);
      }
    }

    if (cleanQ.length >= 2) {
      parts.push(`<div class="gs-section-hdr">Search global markets for &ldquo;${escapeHtml(cleanQ)}&rdquo;${isLoadingRemote ? "…" : ""}</div>`);
      if (remoteItems.length) {
        for (const r of remoteItems.slice(0, 8)) {
          parts.push(`
            <button type="button" class="gs-item" data-gs-sym="${escapeHtml(r.symbol)}">
              <span class="gs-left">
                ${renderStockLogoHtml(r.symbol, r.name, "stock-logo-xs")}
                <span class="gs-meta">
                  <div class="gs-sym">${escapeHtml(r.symbol)}</div>
                  <div class="gs-name">${escapeHtml(r.name)}</div>
                </span>
              </span>
              <span class="gs-badges">
                ${r.exchange ? `<span class="gs-exch-pill">${escapeHtml(r.exchange)}</span>` : ""}
                ${r.in_universe ? "" : `<span class="gs-ondemand-pill">On-Demand</span>`}
              </span>
            </button>
          `);
        }
      } else if (!isLoadingRemote) {
        parts.push(`<div class="gs-section-hdr" style="padding-bottom:8px;">No additional global matches found.</div>`);
      }
    }

    searchDrop.innerHTML = parts.join("");
    searchDrop.classList.remove("hidden");
    searchDrop.querySelectorAll(".gs-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sym = btn.dataset.gsSym;
        closeSearchDropdown();
        if (sym) jumpToAsset(sym);
      });
    });
  };

  searchInp.addEventListener("input", (e) => {
    const val = e.target.value;
    state.tickerFilter = val;
    clearTimeout(tickerSearchTimer);
    tickerSearchTimer = setTimeout(async () => {
      renderTickerStrip();
      const q = String(val || "").trim();
      if (!q) {
        closeSearchDropdown();
        return;
      }
      const qLow = q.toLowerCase();
      const stocks = (state.overview && Array.isArray(state.overview.stocks)) ? state.overview.stocks : [];
      const localMatches = stocks.filter((s) =>
        s.ticker.toLowerCase().includes(qLow) ||
        String(s.company_name || "").toLowerCase().includes(qLow)
      );
      const localSet = new Set(localMatches.map((s) => s.ticker));
      renderSearchDropdown(q, localMatches, [], q.length >= 2);

      if (q.length >= 2 && !state.offlineMode) {
        const seq = ++globalSearchSeq;
        try {
          const res = await apiGetCached(`/api/search?q=${encodeURIComponent(q)}`, 60000);
          if (seq !== globalSearchSeq) return;
          const remote = (res && Array.isArray(res.results) ? res.results : [])
            .filter((r) => !localSet.has(r.symbol));
          renderSearchDropdown(q, localMatches, remote, false);
        } catch {
          if (seq === globalSearchSeq) renderSearchDropdown(q, localMatches, [], false);
        }
      }
    }, 280);
  });

  searchInp.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeSearchDropdown();
  });

  document.addEventListener("click", (e) => {
    if (searchDrop && !searchDrop.classList.contains("hidden")) {
      if (!e.target.closest(".global-search-wrap")) closeSearchDropdown();
    }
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
      state.zoomCount = Number(btn.dataset.days);
      state.zoomOffset = 0;
      state.scrubIndex = null;
      drawAllCharts();
    });
  });

  document.querySelectorAll("#chartTypeGroup .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#chartTypeGroup .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.chartType = btn.dataset.type;
      document.getElementById("zoomTypeBtn").textContent = state.chartType === "candle" ? "Line" : "Candles";
      drawAllCharts();
    });
  });

  document.getElementById("bbToggleBtn").addEventListener("click", (e) => {
    state.showBB = !state.showBB;
    e.target.classList.toggle("active", state.showBB);
    document.getElementById("zoomBbBtn").classList.toggle("active", state.showBB);
    drawAllCharts();
  });

  document.getElementById("macdToggleBtn").addEventListener("click", (e) => {
    state.showMACD = !state.showMACD;
    e.target.classList.toggle("active", state.showMACD);
    document.getElementById("zoomMacdBtn").classList.toggle("active", state.showMACD);
    drawAllCharts();
  });

  // Inline + Fullscreen Zoom controls
  document.getElementById("inlineZoomInBtn").addEventListener("click", () => adjustZoom(0.7));
  document.getElementById("inlineZoomOutBtn").addEventListener("click", () => adjustZoom(1.4));
  document.getElementById("inlinePanLeftBtn").addEventListener("click", () => panChart(10));
  document.getElementById("inlinePanRightBtn").addEventListener("click", () => panChart(-10));
  document.getElementById("inlineZoomResetBtn").addEventListener("click", () => {
    state.zoomCount = 65;
    state.zoomOffset = 0;
    state.scrubIndex = null;
    drawAllCharts();
  });

  document.getElementById("openZoomModalBtn").addEventListener("click", () => {
    state.zoomModalOpen = true;
    if (state.stockDetail) {
      const sym = curSym(state.stockDetail.currency);
      document.getElementById("zoomTitle").textContent = `${state.stockDetail.ticker} · ${sym}${state.stockDetail.latest.close.toFixed(2)}`;
      document.getElementById("zoomSubtitle").textContent = state.stockDetail.company_name;
    }
    document.getElementById("zoomBbBtn").classList.toggle("active", state.showBB);
    document.getElementById("zoomMacdBtn").classList.toggle("active", state.showMACD);
    document.getElementById("zoomTypeBtn").textContent = state.chartType === "candle" ? "Line" : "Candles";
    document.getElementById("chartZoomModal").classList.remove("hidden");
    requestAnimationFrame(drawAllCharts);
  });

  document.getElementById("closeZoomBtn").addEventListener("click", () => {
    state.zoomModalOpen = false;
    document.getElementById("chartZoomModal").classList.add("hidden");
  });

  document.getElementById("zoomInBtn").addEventListener("click", () => adjustZoom(0.7));
  document.getElementById("zoomOutBtn").addEventListener("click", () => adjustZoom(1.4));
  document.getElementById("zoomPanLeftBtn").addEventListener("click", () => panChart(10));
  document.getElementById("zoomPanRightBtn").addEventListener("click", () => panChart(-10));
  document.getElementById("zoomResetBtn").addEventListener("click", () => {
    state.zoomCount = 65;
    state.zoomOffset = 0;
    drawAllCharts();
  });
  document.getElementById("zoomTypeBtn").addEventListener("click", (e) => {
    state.chartType = state.chartType === "candle" ? "line" : "candle";
    e.target.textContent = state.chartType === "candle" ? "Line" : "Candles";
    document.querySelectorAll("#chartTypeGroup .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.type === state.chartType));
    drawAllCharts();
  });
  document.getElementById("zoomBbBtn").addEventListener("click", (e) => {
    state.showBB = !state.showBB;
    e.target.classList.toggle("active", state.showBB);
    document.getElementById("bbToggleBtn").classList.toggle("active", state.showBB);
    drawAllCharts();
  });
  document.getElementById("zoomMacdBtn").addEventListener("click", (e) => {
    state.showMACD = !state.showMACD;
    e.target.classList.toggle("active", state.showMACD);
    document.getElementById("macdToggleBtn").classList.toggle("active", state.showMACD);
    drawAllCharts();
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
    e.target.textContent = state.micLang === "ta-IN" ? "தமிழ்" : "EN/Tanglish";
  });

  document.getElementById("openVoiceOrbBtn").addEventListener("click", async () => {
    state.orbOpen = true;
    document.getElementById("geminiVoiceModal").classList.remove("hidden");
    const perm = await ensureMicPermission();
    const lbl = document.getElementById("orbStateLabel");
    if (lbl) {
      lbl.textContent = perm.granted
        ? "Mic ready (StockAI Custom RAG Active) — tap orb to speak"
        : `${perm.reason} Use the text input below.`;
    }
  });

  document.getElementById("closeVoiceOrbBtn").addEventListener("click", () => {
    state.orbOpen = false;
    if (state.listening && state.recognition) state.recognition.stop();
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    const w = document.getElementById("orbWaveBars");
    if (w) w.classList.remove("active", "speaking");
    document.getElementById("geminiVoiceModal").classList.add("hidden");
  });

  document.querySelectorAll(".orb-lang-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".orb-lang-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      state.micLang = b.dataset.lang;
    });
  });

  document.getElementById("orbAutoLoopBtn").addEventListener("click", (e) => {
    state.orbAutoLoop = !state.orbAutoLoop;
    e.target.classList.toggle("active", state.orbAutoLoop);
    e.target.textContent = state.orbAutoLoop ? "🔁 Auto-Listen: On" : "🔁 Auto-Listen: Off";
  });

  const muteBtn = document.getElementById("orbMuteBtn");
  if (muteBtn) {
    muteBtn.addEventListener("click", (e) => {
      state.orbMuted = !state.orbMuted;
      e.target.classList.toggle("active", !state.orbMuted);
      e.target.textContent = state.orbMuted ? "🔇 Voice: Muted" : "🔊 Voice: On";
      if (state.orbMuted && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
        const w = document.getElementById("orbWaveBars");
        if (w) w.classList.remove("active", "speaking");
      }
    });
  }

  document.getElementById("orbStopSpeakBtn").addEventListener("click", () => {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    const w = document.getElementById("orbWaveBars");
    if (w) w.classList.remove("active", "speaking");
    document.getElementById("voiceOrbBtn").classList.remove("speaking");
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
    window.__searchTimer = setTimeout(loadSentiment, 260);
  });

  document.getElementById("finSortSelect").addEventListener("change", (e) => {
    state.finSort = e.target.value;
    loadFinancials();
  });

  document.getElementById("refreshBtn").addEventListener("click", async () => {
    const btn = document.getElementById("refreshBtn");
    btn.textContent = "⏳";
    btn.disabled = true;
    try {
      await fetch("/api/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "live",
          quick: true,
          offline: state.offlineMode,
          focus_ticker: state.activeTicker,
          include_rss: !state.offlineMode
        })
      }).catch(() => null);
      const ok = await bootstrap(true);
      if (ok) {
        showToast(state.offlineMode ? "Reloaded from Offline Cache" : "Fast sync complete!");
      }
    } catch {
      showToast("Refresh failed — showing last loaded data");
    } finally {
      btn.textContent = "↻";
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

  window.addEventListener("resize", () => {
    updateDeviceModeBadge();
    renderNetModeUI();
    requestAnimationFrame(drawAllCharts);
  });
  window.addEventListener("orientationchange", () => {
    setTimeout(() => {
      updateDeviceModeBadge();
      drawAllCharts();
    }, 180);
  });
  attachChartInteractions(document.getElementById("priceCanvas"));
  attachChartInteractions(document.getElementById("zoomCanvas"));
  setupVoiceInput();
}

if ("serviceWorker" in navigator) {
  let refreshingSw = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (refreshingSw) return;
    refreshingSw = true;
    window.location.reload();
  });
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js?v=80").then((reg) => {
      reg.update().catch(() => {});
    }).catch(() => {});
  });
}

function bindAccountEvents() {
  const modal = document.getElementById("accountModal");
  const openBtn = document.getElementById("headerProfileBtn");
  const closeBtn = document.getElementById("closeAccountBtn");
  if (!modal || !openBtn) return;

  let selectedAvatarStyle = (state.user && state.user.avatar_style) || "celestial-gold";
  let pendingPhotoUrl = (state.user && (state.user.photo_url || state.user.photoURL)) || "";

  const refreshEditAvatarPreview = () => {
    const preview = document.getElementById("acctEditAvatarPreview");
    const rmBtn = document.getElementById("acctRemovePhotoBtn");
    const nameVal = (document.getElementById("acctFullName") && document.getElementById("acctFullName").value) || (state.user && state.user.full_name) || "";
    const emailVal = (state.user && (state.user.email || state.user.login_id)) || "";
    renderHybridAvatar(preview, {
      fullName: nameVal,
      email: emailVal,
      photoURL: pendingPhotoUrl,
      baseClass: "acct-edit-avatar-preview",
      ringStyle: selectedAvatarStyle
    });
    if (rmBtn) rmBtn.classList.toggle("hidden", !isValidAvatarPhotoUrl(pendingPhotoUrl));
  };

  const switchAcctTab = (tabKey) => {
    document.querySelectorAll("#acctTabs .acct-tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.acctTab === tabKey);
    });
    const map = {
      profile: "acctPanelProfile",
      settings: "acctPanelSettings",
      about: "acctPanelAbout",
      bug: "acctPanelBug"
    };
    Object.entries(map).forEach(([k, id]) => {
      const panel = document.getElementById(id);
      if (panel) panel.classList.toggle("active", k === tabKey);
    });
  };

  const renderBugHistory = (tickets) => {
    const listEl = document.getElementById("bugHistoryList");
    if (!listEl) return;
    const rows = Array.isArray(tickets) ? tickets : [];
    if (!rows.length) {
      listEl.innerHTML = `<div class="acct-hint">No tickets submitted yet.</div>`;
      return;
    }
    listEl.innerHTML = rows.map((t) => `
      <div class="bug-ticket-item">
        <div class="bug-ticket-top">
          <span class="bug-ticket-id">${escapeHtml(t.ticket_id)}</span>
          <span class="bug-ticket-cat">${escapeHtml(t.category)} · ${escapeHtml(t.status || "Open")}</span>
        </div>
        <div>${escapeHtml(t.description)}</div>
        ${t.attachment_name ? `<div class="acct-hint" style="margin-top:4px;">Attachment: ${escapeHtml(t.attachment_name)}</div>` : ""}
      </div>
    `).join("");
  };

  const refreshBugHistory = async () => {
    try {
      const res = await apiGet("/api/bugs");
      const tickets = res.tickets || [];
      localStorage.setItem("aistock_bug_tickets", JSON.stringify(tickets));
      renderBugHistory(tickets);
    } catch {
      try {
        renderBugHistory(JSON.parse(localStorage.getItem("aistock_bug_tickets") || "[]"));
      } catch {}
    }
  };

  const openAcctTab = (tabKey = "profile") => {
    selectedAvatarStyle = (state.user && state.user.avatar_style) || "celestial-gold";
    pendingPhotoUrl = (state.user && (state.user.photo_url || state.user.photoURL)) || "";
    syncUserProfileUI();
    refreshEditAvatarPreview();
    applyUserSettings();
    document.getElementById("acctProfileMsg").classList.add("hidden");
    document.getElementById("linkPhoneMsg").classList.add("hidden");
    document.getElementById("bugConfirmBanner").classList.add("hidden");
    switchAcctTab(tabKey);
    modal.classList.remove("hidden");
    updateBackButtonState();
    refreshBugHistory();
    apiGet("/api/assistant/status").then((st) => {
      const badge = document.getElementById("acctGeminiStatusBadge");
      if (badge) {
        badge.textContent = st.gemini_using_default
          ? `✓ Default Key Active (${st.gemini_model || "gemini-4-neon"})`
          : `✓ Custom Key Active (${st.gemini_model || "gemini-4-neon"})`;
      }
    }).catch(() => {});
  };
  window.__openAccountSettingsTab = openAcctTab;

  openBtn.addEventListener("click", () => {
    if (typeof window.__openLcProfileModal === "function") {
      window.__openLcProfileModal();
    } else {
      openAcctTab("profile");
    }
  });

  closeBtn.addEventListener("click", () => {
    modal.classList.add("hidden");
    updateBackButtonState();
  });

  modal.addEventListener("click", (e) => {
    if (e.target === modal) {
      modal.classList.add("hidden");
      updateBackButtonState();
    }
  });

  document.querySelectorAll("#acctTabs .acct-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchAcctTab(btn.dataset.acctTab));
  });

  // Avatar ring picker
  document.querySelectorAll("#avatarPickerRow .avatar-style-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      selectedAvatarStyle = chip.dataset.avatarStyle;
      document.querySelectorAll("#avatarPickerRow .avatar-style-chip").forEach((c) => {
        c.classList.toggle("active", c === chip);
      });
      const lgAvatar = document.getElementById("acctHeroAvatar");
      if (lgAvatar) {
        lgAvatar.className = `acct-avatar-lg ring-${selectedAvatarStyle}`;
      }
      refreshEditAvatarPreview();
    });
  });

  // Optional Profile Photo Upload & Removal
  const photoInput = document.getElementById("acctPhotoInput");
  const changePhotoBtn = document.getElementById("acctChangePhotoBtn");
  const removePhotoBtn = document.getElementById("acctRemovePhotoBtn");
  const fullNameInput = document.getElementById("acctFullName");

  if (fullNameInput) {
    fullNameInput.addEventListener("input", () => {
      if (!isValidAvatarPhotoUrl(pendingPhotoUrl)) {
        refreshEditAvatarPreview();
      }
    });
  }

  if (changePhotoBtn && photoInput) {
    changePhotoBtn.addEventListener("click", () => photoInput.click());
    photoInput.addEventListener("change", () => {
      const file = photoInput.files && photoInput.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          const size = 192;
          const canvas = document.createElement("canvas");
          canvas.width = size;
          canvas.height = size;
          const ctx = canvas.getContext("2d");
          if (ctx) {
            const minDim = Math.min(img.width, img.height);
            const sx = (img.width - minDim) / 2;
            const sy = (img.height - minDim) / 2;
            ctx.drawImage(img, sx, sy, minDim, minDim, 0, 0, size, size);
            pendingPhotoUrl = canvas.toDataURL("image/jpeg", 0.84);
            refreshEditAvatarPreview();
          }
        };
        img.src = String(reader.result || "");
      };
      reader.readAsDataURL(file);
      photoInput.value = "";
    });
  }

  if (removePhotoBtn) {
    removePhotoBtn.addEventListener("click", () => {
      pendingPhotoUrl = "";
      refreshEditAvatarPreview();
    });
  }

  // Save Edit Profile
  document.getElementById("acctProfileForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById("acctProfileMsg");
    const btn = document.getElementById("acctSaveProfileBtn");
    const fullName = document.getElementById("acctFullName").value.trim();
    const rawUser = document.getElementById("acctUsername").value.trim().replace(/^@/, "").toLowerCase();
    msgEl.className = "acct-inline-msg hidden";

    if (fullName.length < 2) {
      msgEl.textContent = "Full Name must be at least 2 characters.";
      msgEl.className = "acct-inline-msg err";
      return;
    }
    if (!/^[a-z0-9_]{3,24}$/.test(rawUser)) {
      msgEl.textContent = "Username must be 3–24 characters using lowercase letters, numbers, or underscores.";
      msgEl.className = "acct-inline-msg err";
      return;
    }

    btn.disabled = true;
    btn.textContent = "Saving...";
    try {
      const hdrs = { "Content-Type": "application/json" };
      if (state.token) hdrs.Authorization = `Bearer ${state.token}`;
      const res = await fetch("/api/user/profile", {
        method: "POST",
        headers: hdrs,
        body: JSON.stringify({
          full_name: fullName,
          username: rawUser,
          avatar_style: selectedAvatarStyle,
          photo_url: pendingPhotoUrl
        })
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        msgEl.textContent = data.error || "Could not update profile.";
        msgEl.className = "acct-inline-msg err";
        return;
      }
      state.user = data.user;
      localStorage.setItem("aistock_user", JSON.stringify(data.user));
      syncUserProfileUI();
      renderNetModeUI();
      msgEl.textContent = "✓ Profile & @username saved across session!";
      msgEl.className = "acct-inline-msg ok";
      showToast(`Profile updated (@${data.user.username})`);
    } catch {
      msgEl.textContent = "Network error while saving profile.";
      msgEl.className = "acct-inline-msg err";
    } finally {
      btn.disabled = false;
      btn.textContent = "Save Profile Changes";
    }
  });

  // Inline Linked Phone OTP Verification inside Profile
  const linkBox = document.getElementById("linkPhoneOtpBox");
  const linkPhoneInp = document.getElementById("linkPhoneInput");
  const linkOtpInp = document.getElementById("linkOtpCodeInput");
  const linkMsg = document.getElementById("linkPhoneMsg");

  linkPhoneInp.addEventListener("input", () => {
    linkPhoneInp.value = linkPhoneInp.value.replace(/\D/g, "").slice(0, 10);
  });
  linkOtpInp.addEventListener("input", () => {
    linkOtpInp.value = linkOtpInp.value.replace(/\D/g, "").slice(0, 6);
  });

  document.getElementById("toggleLinkPhoneBtn").addEventListener("click", () => {
    linkBox.classList.toggle("hidden");
    linkMsg.className = "acct-inline-msg hidden";
  });

  document.getElementById("linkSendOtpBtn").addEventListener("click", async () => {
    const cc = document.getElementById("linkCountryCode").value;
    const digits = linkPhoneInp.value.replace(/\D/g, "");
    linkMsg.className = "acct-inline-msg hidden";
    if (digits.length !== 10) {
      linkMsg.textContent = "Enter a valid 10-digit mobile number.";
      linkMsg.className = "acct-inline-msg err";
      return;
    }
    try {
      const data = await window.CelestialOtpService.sendOtp({
        phone: digits,
        countryCode: cc,
        purpose: "link_phone"
      });
      document.getElementById("linkVerifyRow").classList.remove("hidden");
      if (data && data.dev_otp) {
        showFakeSmsBanner(data.dev_otp);
        linkMsg.textContent = `Messages • OTP for ${data.phone}: ${data.dev_otp}`;
        showToast(`Messages • Now: OTP ${data.dev_otp}`, 6500);
      } else {
        linkMsg.textContent = `6-digit OTP sent to ${data.phone}. Enter it below to link.`;
      }
      linkMsg.className = "acct-inline-msg ok";
    } catch (err) {
      linkMsg.textContent = err.message || "Failed to send OTP.";
      linkMsg.className = "acct-inline-msg err";
    }
  });

  document.getElementById("linkVerifyOtpBtn").addEventListener("click", async () => {
    const cc = document.getElementById("linkCountryCode").value;
    const digits = linkPhoneInp.value.replace(/\D/g, "");
    const code = linkOtpInp.value.replace(/\D/g, "");
    linkMsg.className = "acct-inline-msg hidden";
    if (code.length !== 6) {
      linkMsg.textContent = "Enter the 6-digit OTP code.";
      linkMsg.className = "acct-inline-msg err";
      return;
    }
    try {
      const data = await window.CelestialOtpService.verifyOtp({
        phone: digits,
        countryCode: cc,
        code,
        purpose: "link_phone"
      });
      if (data.user) {
        state.user = data.user;
        localStorage.setItem("aistock_user", JSON.stringify(data.user));
        syncUserProfileUI();
      }
      document.getElementById("linkVerifyRow").classList.add("hidden");
      linkBox.classList.add("hidden");
      linkOtpInp.value = "";
      linkPhoneInp.value = "";
      showToast("Phone number verified & linked!");
    } catch (err) {
      linkMsg.textContent = err.message || "Invalid OTP code.";
      linkMsg.className = "acct-inline-msg err";
    }
  });

  // App Settings Toggles Persistence
  const persistSettings = async (patch) => {
    applyUserSettings({ ...state.settings, ...patch });
    try {
      const hdrs = { "Content-Type": "application/json" };
      if (state.token) hdrs.Authorization = `Bearer ${state.token}`;
      const res = await fetch("/api/user/settings", {
        method: "POST",
        headers: hdrs,
        body: JSON.stringify({ settings: state.settings })
      });
      const data = await res.json();
      if (res.ok && data.user) {
        state.user = data.user;
        localStorage.setItem("aistock_user", JSON.stringify(data.user));
      }
    } catch {
      // Saved locally even if offline
    }
  };

  document.getElementById("setRealtimeAlerts").addEventListener("change", (e) => {
    persistSettings({ realtime_alerts: e.target.checked });
    showToast(e.target.checked ? "Real-Time Price Alerts enabled" : "Real-Time Price Alerts paused");
  });

  document.getElementById("setNotifications").addEventListener("change", (e) => {
    persistSettings({ notifications: e.target.checked });
    showToast(e.target.checked ? "SMS / Push notifications enabled" : "Notifications muted");
  });

  document.getElementById("setChartAnimations").addEventListener("change", (e) => {
    persistSettings({ chart_animations: e.target.checked });
    showToast(e.target.checked ? "Chart animations enabled" : "Chart animations reduced");
  });

  document.querySelectorAll("#setCurrencyGroup .seg-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cur = btn.dataset.currency;
      await persistSettings({ default_currency: cur });
      showToast(`Default currency set to ${cur === "USD" ? "USD ($)" : "INR (₹)"}`);
      loadPortfolioTab();
    });
  });

  const saveGeminiBtn = document.getElementById("acctSaveGeminiKeyBtn");
  const resetGeminiBtn = document.getElementById("acctResetGeminiKeyBtn");
  if (saveGeminiBtn) {
    saveGeminiBtn.addEventListener("click", async () => {
      const keyInp = document.getElementById("acctGeminiKeyInput");
      const key = (keyInp && keyInp.value.trim()) || "";
      if (!key) {
        showToast("Enter a custom API key or tap Default");
        return;
      }
      const res = await fetch("/api/assistant/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gemini_api_key: key })
      });
      const data = await res.json();
      if (keyInp) keyInp.value = "";
      const badge = document.getElementById("acctGeminiStatusBadge");
      if (badge && data.status) badge.textContent = `✓ Custom Key Active (${data.status.gemini_model})`;
      showToast("Custom Gemini API key saved!");
    });
  }
  if (resetGeminiBtn) {
    resetGeminiBtn.addEventListener("click", async () => {
      const res = await fetch("/api/assistant/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reset_default: true })
      });
      const data = await res.json();
      const badge = document.getElementById("acctGeminiStatusBadge");
      if (badge && data.status) badge.textContent = `✓ Default Key Active (${data.status.gemini_model})`;
      showToast("Restored default Gemini 4 Neon key!");
    });
  }

  const savePwBtn = document.getElementById("acctSavePasswordBtn");
  if (savePwBtn) {
    savePwBtn.addEventListener("click", async () => {
      const curInp = document.getElementById("acctCurrentPassInput");
      const newInp = document.getElementById("acctNewPassInput");
      const confInp = document.getElementById("acctConfirmPassInput");
      const msgEl = document.getElementById("acctPasswordMsg");
      const curPw = curInp ? curInp.value : "";
      const newPw = newInp ? newInp.value : "";
      const confPw = confInp ? confInp.value : "";
      if (msgEl) msgEl.className = "acct-inline-msg hidden";

      if (newPw.length < 6) {
        if (msgEl) {
          msgEl.textContent = "New password must be at least 6 characters.";
          msgEl.className = "acct-inline-msg err";
        }
        return;
      }
      if (newPw !== confPw) {
        if (msgEl) {
          msgEl.textContent = "New password and confirm password do not match.";
          msgEl.className = "acct-inline-msg err";
        }
        return;
      }
      const headers = { "Content-Type": "application/json" };
      if (state.token) headers.Authorization = `Bearer ${state.token}`;
      try {
        const res = await fetch("/api/user/password", {
          method: "POST",
          headers,
          body: JSON.stringify({ current_password: curPw, new_password: newPw })
        });
        const data = await res.json();
        if (!res.ok || data.error) {
          if (msgEl) {
            msgEl.textContent = data.error || "Could not update password.";
            msgEl.className = "acct-inline-msg err";
          }
          return;
        }
        if (data.user) {
          state.user = data.user;
          localStorage.setItem("aistock_user", JSON.stringify(data.user));
          syncUserProfileUI();
        }
        if (curInp) curInp.value = "";
        if (newInp) newInp.value = "";
        if (confInp) confInp.value = "";
        if (msgEl) {
          msgEl.textContent = "Password saved! You can sign in with this email & password anytime.";
          msgEl.className = "acct-inline-msg ok";
        }
        showToast("Password updated!");
      } catch {
        if (msgEl) {
          msgEl.textContent = "Network error while saving password.";
          msgEl.className = "acct-inline-msg err";
        }
      }
    });
  }

  document.getElementById("acctLogoutBtn").addEventListener("click", performLogout);

  // About Us Legal Links
  const legalBox = document.getElementById("legalInfoBox");
  document.getElementById("toggleTermsBtn").addEventListener("click", () => {
    legalBox.classList.remove("hidden");
    legalBox.innerHTML = "<strong>Terms of Service (v2.4.0):</strong> Celestial Market Intelligence Terminal provides educational technical indicators, news sentiment, and AI analytics across India Top 50, US Top 100, and Commodities. It does not constitute SEBI- or SEC-registered financial advice.";
  });
  document.getElementById("togglePrivacyBtn").addEventListener("click", () => {
    legalBox.classList.remove("hidden");
    legalBox.innerHTML = "<strong>Privacy Policy:</strong> Your profile details, linked mobile verification tokens, watchlists, and bug reports are stored securely in your local SQLite &amp; browser storage session. SMS verification codes are hashed and expire in 5 minutes.";
  });

  // Report a Bug Form
  const bugFileInp = document.getElementById("bugAttachment");
  const bugFileLbl = document.getElementById("bugAttachmentLabel");
  bugFileInp.addEventListener("change", () => {
    const f = bugFileInp.files && bugFileInp.files[0];
    bugFileLbl.textContent = f
      ? `Attached: ${f.name} (${Math.max(1, Math.round(f.size / 1024))} KB)`
      : "No file selected · App diagnostics (v2.4.0) attach automatically";
  });

  document.getElementById("bugReportForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const cat = document.getElementById("bugCategory").value;
    const descEl = document.getElementById("bugDescription");
    const desc = descEl.value.trim();
    const banner = document.getElementById("bugConfirmBanner");
    const btn = document.getElementById("bugSubmitBtn");
    banner.className = "bug-confirm-banner hidden";

    if (desc.length < 5) {
      showToast("Please describe the issue (min 5 characters)");
      descEl.focus();
      return;
    }

    const attName = (bugFileInp.files && bugFileInp.files[0]) ? bugFileInp.files[0].name : "";
    btn.disabled = true;
    btn.textContent = "Submitting...";
    try {
      const res = await fetch("/api/bugs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          category: cat,
          description: desc,
          attachment_name: attName,
          diagnostics: {
            version: "v2.4.0",
            tab: state.currentTab,
            viewport: `${window.innerWidth}x${window.innerHeight}`,
            offlineMode: state.offlineMode
          }
        })
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        showToast(data.error || "Failed to submit report");
        return;
      }
      const t = data.ticket;
      banner.innerHTML = `✅ Report submitted! Confirmation Ticket ID: <strong>${escapeHtml(t.ticket_id)}</strong>`;
      banner.classList.remove("hidden");
      descEl.value = "";
      bugFileInp.value = "";
      bugFileLbl.textContent = "No file selected · App diagnostics (v2.4.0) attach automatically";
      showToast(`Ticket ${t.ticket_id} saved`);
      refreshBugHistory();
    } catch {
      showToast("Could not submit bug report right now");
    } finally {
      btn.disabled = false;
      btn.textContent = "Submit Report";
    }
  });
}

function initLiquidGlassBottomBar() {
  const bar = document.getElementById("bottomNav");
  const drop = document.getElementById("ios26GlassDrop");
  const rippleLayer = document.getElementById("ios26RippleLayer");
  if (!bar || !drop) return;

  let flowTimer = null;
  const positionDrop = (targetBtn, animateFlow = false) => {
    const activeBtn = targetBtn || bar.querySelector(".nav-btn.active") || bar.querySelector(".nav-btn");
    if (!activeBtn) return;
    const barRect = bar.getBoundingClientRect();
    const btnRect = activeBtn.getBoundingClientRect();
    if (barRect.width <= 0 || btnRect.width <= 0) return;
    const offsetX = btnRect.left - barRect.left;
    drop.style.width = `${btnRect.width}px`;
    drop.style.transform = `translate3d(${offsetX}px, 0, 0)`;
    if (animateFlow) {
      drop.classList.remove("is-flowing");
      void drop.offsetWidth;
      drop.classList.add("is-flowing");
      activeBtn.classList.remove("water-bounce");
      void activeBtn.offsetWidth;
      activeBtn.classList.add("water-bounce");
      clearTimeout(flowTimer);
      flowTimer = setTimeout(() => drop.classList.remove("is-flowing"), 460);
    }
  };

  const spawnWaterRipple = (event, btn) => {
    if (!rippleLayer) return;
    const barRect = bar.getBoundingClientRect();
    const btnRect = btn ? btn.getBoundingClientRect() : barRect;
    const x = event && typeof event.clientX === "number" && event.clientX > 0
      ? event.clientX - barRect.left
      : (btnRect.left - barRect.left) + btnRect.width / 2;
    const y = event && typeof event.clientY === "number" && event.clientY > 0
      ? event.clientY - barRect.top
      : barRect.height / 2;
    [0, 125].forEach((delayMs) => {
      setTimeout(() => {
        const ring = document.createElement("span");
        ring.className = "ios26-ripple";
        ring.style.left = `${x}px`;
        ring.style.top = `${y}px`;
        rippleLayer.appendChild(ring);
        setTimeout(() => {
          if (ring.parentNode) ring.parentNode.removeChild(ring);
        }, 780);
      }, delayMs);
    });
  };

  // Interactive drag-scrubbing water-drop lens across all 6 bottom bar options
  let pDown = false;
  let pId = null;
  let startX = 0;
  let dragging = false;
  let cachedBarRect = null;
  bar.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    pDown = true;
    pId = e.pointerId;
    startX = e.clientX;
    dragging = false;
    cachedBarRect = bar.getBoundingClientRect();
  });

  bar.addEventListener("pointermove", (e) => {
    const rect = cachedBarRect || bar.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const px = ((e.clientX - rect.left) / rect.width) * 100;
    const py = ((e.clientY - rect.top) / rect.height) * 100;
    bar.style.setProperty("--gx", `${px.toFixed(1)}%`);
    bar.style.setProperty("--gy", `${py.toFixed(1)}%`);

    if (!pDown || e.pointerId !== pId) return;
    if (!dragging && Math.abs(e.clientX - startX) > 7) {
      dragging = true;
      try { bar.setPointerCapture(e.pointerId); } catch {}
      drop.style.transition = "none";
      drop.classList.add("is-flowing");
    }
    if (!dragging) return;
    const btns = Array.from(bar.querySelectorAll(".nav-btn"));
    const slotW = (rect.width - 10) / Math.max(1, btns.length);
    const relX = Math.max(5, Math.min(rect.width - slotW - 5, e.clientX - rect.left - slotW / 2));
    drop.style.width = `${slotW}px`;
    drop.style.transform = `translate3d(${relX.toFixed(1)}px, 0, 0) scale(1.14, 0.90)`;
  });

  const finishBarDrag = (e) => {
    if (!pDown || (pId !== null && e.pointerId !== pId)) return;
    pDown = false;
    try { if (bar.hasPointerCapture(e.pointerId)) bar.releasePointerCapture(e.pointerId); } catch {}
    pId = null;
    if (!dragging) return;
    dragging = false;
    drop.style.transition = "";
    const rect = bar.getBoundingClientRect();
    const btns = Array.from(bar.querySelectorAll(".nav-btn"));
    const idx = Math.max(0, Math.min(btns.length - 1, Math.floor(((e.clientX - rect.left) / Math.max(1, rect.width)) * btns.length)));
    const targetBtn = btns[idx];
    if (targetBtn) targetBtn.click();
  };
  bar.addEventListener("pointerup", finishBarDrag);
  bar.addEventListener("pointercancel", finishBarDrag);

  // Restore active lens to current tab when Account/Settings modal closes
  const closeAcctBtn = document.getElementById("closeAccountBtn");
  const restoreTabDrop = () => {
    setTimeout(() => {
      const curBtn = bar.querySelector(`.nav-btn[data-tab="${state.currentTab || "markets"}"]`) || bar.querySelector(".nav-btn");
      bar.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b === curBtn));
      positionDrop(curBtn, true);
    }, 40);
  };
  if (closeAcctBtn) closeAcctBtn.addEventListener("click", restoreTabDrop);
  const acctModal = document.getElementById("accountModal");
  if (acctModal) {
    acctModal.addEventListener("click", (e) => {
      if (e.target === acctModal) restoreTabDrop();
    });
  }
  const lcClose = document.getElementById("lcCloseBtn");
  if (lcClose) lcClose.addEventListener("click", restoreTabDrop);

  window.__positionGlassDrop = positionDrop;
  window.__spawnWaterRipple = spawnWaterRipple;

  window.addEventListener("resize", () => positionDrop(null, false));
  // Align once appShell becomes visible after login/boot
  const obs = new MutationObserver(() => positionDrop(null, false));
  const shell = document.getElementById("appShell");
  if (shell) obs.observe(shell, { attributes: true, attributeFilter: ["class"] });
  requestAnimationFrame(() => positionDrop(null, false));
}

function initLiquidCrystalProfile() {
  const modal = document.getElementById("lcProfileModal");
  const closeBtn = document.getElementById("lcCloseBtn");
  const themeBtn = document.getElementById("lcThemeToggle");
  const themeIco = document.getElementById("lcThemeIcon");
  const themeLbl = document.getElementById("lcThemeLabel");
  const tabBar = document.getElementById("lcTabBar");
  const lens = document.getElementById("lcTabLens");
  if (!modal) return;

  const tabs = ["favorites", "messages", "bag", "profile"];
  const tabBtns = tabBar ? Array.from(tabBar.querySelectorAll(".lc-tab-btn")) : [];
  let activeIdx = 3; // Profile active by default
  let isDragging = false;
  let stretchTimer = null;

  const applyTheme = (mode) => {
    const clean = mode === "light" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", clean);
    modal.setAttribute("data-lc-theme", clean);
    const acctModalEl = document.getElementById("accountModal");
    if (acctModalEl) acctModalEl.setAttribute("data-lc-theme", clean);
    localStorage.setItem("aistock_lc_theme", clean);
    if (themeIco) themeIco.textContent = clean === "dark" ? "☀️" : "🌙";
    if (themeLbl) themeLbl.textContent = clean === "dark" ? "Light" : "Dark";
  };
  applyTheme(localStorage.getItem("aistock_lc_theme") || "dark");

  const syncData = () => {
    const u = state.user || {};
    const rawName = String(u.full_name || "").trim();
    const email = String(u.email || u.login_id || "").trim();
    const name = rawName || email || "Trader";
    const handle = String(u.username || "").replace(/^@/, "").trim();
    const photoURL = String(u.photo_url || u.photoURL || "").trim();
    const savedAddr = localStorage.getItem("aistock_user_address") || "";

    const av = document.getElementById("lcAvatarBadge");
    const nm = document.getElementById("lcUserName");
    const rl = document.getElementById("lcUserRole");
    const em = document.getElementById("lcValEmail");
    const ph = document.getElementById("lcValPhone");
    const ad = document.getElementById("lcValAddress");

    renderHybridAvatar(av, {
      fullName: rawName,
      email,
      photoURL,
      baseClass: "lc-avatar-circle",
      ringStyle: u.avatar_style || ""
    });
    if (nm) nm.textContent = name;
    if (rl) rl.textContent = handle ? `@${handle} · Investor` : "Investor · AI Stock Analysis";
    if (em) em.textContent = u.email || u.login_id || "Add email";
    if (ph) ph.textContent = u.phone || "Add phone";
    if (ad) ad.textContent = savedAddr || "Add address";

    renderFavorites();
  };

  const renderFavorites = () => {
    const box = document.getElementById("lcFavList");
    if (!box) return;
    const saved = Array.from(state.watchlistSet || []);
    if (!saved.length) {
      box.innerHTML = `<div class="lc-msg-item"><strong>No favorites yet</strong><span>Star any stock or commodity to keep it right here.</span></div>`;
      return;
    }
    const stocks = (state.overview && Array.isArray(state.overview.stocks)) ? state.overview.stocks : [];
    box.innerHTML = saved.slice(0, 6).map((tkr) => {
      const s = stocks.find((x) => x.ticker === tkr);
      const price = s ? `${curSym(s.currency)}${Number(s.close || 0).toFixed(2)}` : "Open";
      return `<button type="button" class="lc-row lc-fav-jump" data-ticker="${escapeHtml(tkr)}"><span class="lc-row-label">${escapeHtml(tkr)}</span><span class="lc-row-right"><span class="lc-row-value">${escapeHtml(price)}</span><svg class="lc-chev" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M9 18l6-6-6-6"></path></svg></span></button>`;
    }).join("");
    box.querySelectorAll(".lc-fav-jump").forEach((b) => {
      b.addEventListener("click", () => {
        const tkr = b.getAttribute("data-ticker");
        modal.classList.add("hidden");
        if (tkr) {
          state.activeTicker = tkr;
          switchTab("markets");
          loadStockDetail(tkr);
        }
      });
    });
  };

  const setLensIndex = (idx, animateStretch = true) => {
    if (!tabBar || !lens) return;
    const clamped = Math.max(0, Math.min(3, idx));
    activeIdx = clamped;
    const key = tabs[clamped];

    tabBtns.forEach((b, i) => b.classList.toggle("active", i === clamped));
    const panels = {
      favorites: "lcPanelFavorites",
      messages: "lcPanelMessages",
      bag: "lcPanelBag",
      profile: "lcPanelProfile"
    };
    Object.entries(panels).forEach(([k, id]) => {
      const p = document.getElementById(id);
      if (p) p.classList.toggle("active", k === key);
    });

    if (animateStretch) {
      lens.classList.add("stretching");
      lens.style.transform = `translate3d(${clamped * 100}%, 0, 0) scale(1.22, 0.90)`;
      clearTimeout(stretchTimer);
      stretchTimer = setTimeout(() => {
        lens.style.transform = `translate3d(${clamped * 100}%, 0, 0) scale(1, 1)`;
        lens.classList.remove("stretching");
      }, 170);
    } else {
      lens.style.transform = `translate3d(${clamped * 100}%, 0, 0) scale(1, 1)`;
    }

    if (key === "favorites") renderFavorites();
  };

  tabBtns.forEach((btn, idx) => {
    btn.addEventListener("click", () => {
      if (!isDragging) setLensIndex(idx, true);
    });
  });

  // Interactive Liquid Crystal Lens Drag-Scrubbing Physics (only capture once dragging starts so taps/clicks fire normally!)
  let pointerDown = false;
  let pointerId = null;
  let dragStartX = 0;
  let lastX = 0;
  let moved = false;

  if (tabBar && lens) {
    tabBar.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    pointerDown = true;
    pointerId = e.pointerId;
    isDragging = false;
    moved = false;
    dragStartX = e.clientX;
    lastX = e.clientX;
  });

  tabBar.addEventListener("pointermove", (e) => {
    if (!pointerDown || e.pointerId !== pointerId) return;
    const dx = Math.abs(e.clientX - dragStartX);
    if (!moved && dx > 6) {
      isDragging = true;
      moved = true;
      try { tabBar.setPointerCapture(e.pointerId); } catch {}
      lens.classList.add("dragging", "stretching");
    }
    if (!isDragging) return;
    const rect = tabBar.getBoundingClientRect();
    const innerW = Math.max(1, rect.width - 12);
    const slotW = innerW / 4;
    const relX = Math.max(0, Math.min(innerW - slotW, (e.clientX - rect.left - 6) - slotW / 2));
    const pct = (relX / slotW) * 100;
    const vel = Math.min(0.28, Math.abs(e.clientX - lastX) * 0.018);
    lastX = e.clientX;
    lens.style.transform = `translate3d(${pct.toFixed(1)}%, 0, 0) scale(${(1.08 + vel).toFixed(2)}, ${(0.94 - vel * 0.25).toFixed(2)})`;
  });

  const endDrag = (e) => {
    if (!pointerDown || (pointerId !== null && e.pointerId !== pointerId)) return;
    pointerDown = false;
    try {
      if (tabBar.hasPointerCapture(e.pointerId)) tabBar.releasePointerCapture(e.pointerId);
    } catch {}
    pointerId = null;
    if (!moved) {
      isDragging = false;
      return;
    }
    const rect = tabBar.getBoundingClientRect();
    const innerW = Math.max(1, rect.width - 12);
    const rel = Math.max(0, Math.min(innerW - 1, e.clientX - rect.left - 6));
    const snapped = Math.floor((rel / innerW) * 4);
    lens.classList.remove("dragging");
    setLensIndex(snapped, true);
    setTimeout(() => { isDragging = false; }, 50);
  };
  tabBar.addEventListener("pointerup", endDrag);
  tabBar.addEventListener("pointercancel", endDrag);
  }

  window.__openLcProfileModal = () => {
    syncData();
    setLensIndex(3, false);
    const addrEd = document.getElementById("lcAddressEditor");
    if (addrEd) addrEd.classList.add("hidden");
    modal.classList.remove("hidden");
  };

  if (closeBtn) closeBtn.addEventListener("click", () => modal.classList.add("hidden"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });

  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = modal.getAttribute("data-lc-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
    });
  }

  const openAcct = (tab) => {
    modal.classList.add("hidden");
    if (typeof window.__openAccountSettingsTab === "function") {
      window.__openAccountSettingsTab(tab);
    }
  };

  const avEdit = document.getElementById("lcAvatarEditBtn");
  const rowEmail = document.getElementById("lcRowEmail");
  const rowPhone = document.getElementById("lcRowPhone");
  const rowPass = document.getElementById("lcRowPassword");
  const rowHelp = document.getElementById("lcRowHelp");
  const rowLogout = document.getElementById("lcRowLogout");
  const rowAddr = document.getElementById("lcRowAddress");
  const addrEd = document.getElementById("lcAddressEditor");
  const addrInp = document.getElementById("lcAddressInput");
  const addrCancel = document.getElementById("lcAddressCancelBtn");
  const addrSave = document.getElementById("lcAddressSaveBtn");
  const openVoice = document.getElementById("lcOpenAiVoiceBtn");
  const openPf = document.getElementById("lcOpenPortfolioBtn");

  if (avEdit) avEdit.addEventListener("click", () => openAcct("profile"));
  if (rowEmail) rowEmail.addEventListener("click", () => openAcct("profile"));
  if (rowPhone) rowPhone.addEventListener("click", () => {
    openAcct("profile");
    setTimeout(() => {
      const lb = document.getElementById("linkPhoneOtpBox");
      const li = document.getElementById("linkPhoneInput");
      if (lb) lb.classList.remove("hidden");
      if (li) li.focus();
    }, 60);
  });
  if (rowPass) rowPass.addEventListener("click", () => {
    openAcct("settings");
    setTimeout(() => {
      const card = document.getElementById("acctPasswordCard");
      const targetInp = (state.user && state.user.has_password)
        ? document.getElementById("acctCurrentPassInput")
        : document.getElementById("acctNewPassInput");
      if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
      if (targetInp) targetInp.focus();
    }, 80);
  });
  if (rowHelp) rowHelp.addEventListener("click", () => openAcct("bug"));
  if (rowLogout) rowLogout.addEventListener("click", () => {
    modal.classList.add("hidden");
    performLogout();
  });

  if (rowAddr && addrEd && addrInp) {
    rowAddr.addEventListener("click", () => {
      addrInp.value = localStorage.getItem("aistock_user_address") || "";
      addrEd.classList.toggle("hidden");
      if (!addrEd.classList.contains("hidden")) addrInp.focus();
    });
  }
  if (addrCancel && addrEd) addrCancel.addEventListener("click", () => addrEd.classList.add("hidden"));
  if (addrSave && addrEd && addrInp) {
    addrSave.addEventListener("click", () => {
      const val = addrInp.value.trim();
      localStorage.setItem("aistock_user_address", val);
      const ad = document.getElementById("lcValAddress");
      if (ad) ad.textContent = val || "Add address";
      addrEd.classList.add("hidden");
      showToast("Address updated");
    });
  }

  if (openVoice) openVoice.addEventListener("click", () => {
    modal.classList.add("hidden");
    switchTab("assistant");
  });
  if (openPf) openPf.addEventListener("click", () => {
    modal.classList.add("hidden");
    switchTab("portfolio");
  });

  setLensIndex(3, false);
}

function initLiquidGlassSelects() {
  const backdrop = document.getElementById("glassSelectBackdrop");
  const titleEl = document.getElementById("glassSelectTitle");
  const optsEl = document.getElementById("glassSelectOptions");
  const closeBtn = document.getElementById("glassSelectCloseBtn");
  if (!backdrop || !optsEl) return;

  const closeSheet = () => backdrop.classList.add("hidden");
  if (closeBtn) closeBtn.addEventListener("click", closeSheet);
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) closeSheet();
  });

  document.querySelectorAll("select.sort-select, select.country-code-select, select#bugCategory").forEach((sel) => {
    if (sel.dataset.glassInit === "1") return;
    sel.dataset.glassInit = "1";
    sel.style.display = "none";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "glass-select-trigger";
    if (sel.style.width) btn.style.width = sel.style.width;
    if (sel.style.flex) btn.style.flex = sel.style.flex;

    const labelSpan = document.createElement("span");
    const caretSpan = document.createElement("span");
    caretSpan.className = "glass-select-caret";
    caretSpan.textContent = "▾";
    btn.appendChild(labelSpan);
    btn.appendChild(caretSpan);

    const syncLabel = () => {
      const opt = sel.options[sel.selectedIndex];
      labelSpan.textContent = opt ? opt.textContent : "Select";
    };
    syncLabel();

    sel.parentNode.insertBefore(btn, sel.nextSibling);
    sel.addEventListener("change", syncLabel);
    new MutationObserver(syncLabel).observe(sel, { childList: true, subtree: true });

    btn.addEventListener("click", () => {
      if (titleEl) titleEl.textContent = sel.getAttribute("aria-label") || "Select Option";
      optsEl.innerHTML = "";
      Array.from(sel.options).forEach((opt) => {
        const item = document.createElement("button");
        item.type = "button";
        item.className = `glass-select-opt ${opt.value === sel.value ? "active" : ""}`;
        item.innerHTML = `<span>${escapeHtml(opt.textContent)}</span>${opt.value === sel.value ? "<span>✓</span>" : ""}`;
        item.addEventListener("click", () => {
          sel.value = opt.value;
          sel.dispatchEvent(new Event("change", { bubbles: true }));
          syncLabel();
          closeSheet();
        });
        optsEl.appendChild(item);
      });
      backdrop.classList.remove("hidden");
    });
  });
}

function initThreeJsExperiences() {
  if (typeof window.THREE === "undefined") return;
  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const THREE = window.THREE;

  // 1. Markets Hero: 3D Crystal Globe + Glowing 3D Candlestick Ring
  const marketCanvas = document.getElementById("market3dCanvas");
  const heroStage = document.getElementById("hero3dStage");
  if (marketCanvas && heroStage) {
    try {
      const renderer = new THREE.WebGLRenderer({
        canvas: marketCanvas,
        alpha: true,
        antialias: true,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 50);
      camera.position.set(0, 0.25, 4.4);

      const group = new THREE.Group();
      group.position.x = 0.95;
      scene.add(group);

      // Outer Wireframe Crystal Globe
      const globeGeo = new THREE.IcosahedronGeometry(1.05, 1);
      const globeMat = new THREE.MeshBasicMaterial({
        color: 0x6b9cff,
        wireframe: true,
        transparent: true,
        opacity: 0.46,
      });
      const globe = new THREE.Mesh(globeGeo, globeMat);
      group.add(globe);

      // Inner Translucent Core
      const coreGeo = new THREE.IcosahedronGeometry(0.62, 1);
      const coreMat = new THREE.MeshBasicMaterial({
        color: 0x3979ed,
        transparent: true,
        opacity: 0.14,
      });
      group.add(new THREE.Mesh(coreGeo, coreMat));

      // Glowing 3D Bullish/Bearish Candlestick Ring (bodies + wicks)
      const ringGroup = new THREE.Group();
      ringGroup.rotation.x = 0.42;
      group.add(ringGroup);

      const barCount = 24;
      for (let i = 0; i < barCount; i++) {
        const angle = (i / barCount) * Math.PI * 2;
        const h = 0.16 + ((i * 7) % 5) * 0.068;
        const isBull = i % 3 !== 1;
        const col = isBull ? 0x20c997 : 0xff6470;
        const radius = 1.48;
        const cx = Math.cos(angle) * radius;
        const cz = Math.sin(angle) * radius;
        const cy = isBull ? 0.05 : -0.05;

        const barMesh = new THREE.Mesh(
          new THREE.BoxGeometry(0.062, h, 0.062),
          new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.9 })
        );
        barMesh.position.set(cx, cy, cz);
        barMesh.lookAt(0, cy, 0);
        ringGroup.add(barMesh);

        const wickMesh = new THREE.Mesh(
          new THREE.BoxGeometry(0.014, h + 0.16, 0.014),
          new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0.55 })
        );
        wickMesh.position.set(cx, cy, cz);
        wickMesh.lookAt(0, cy, 0);
        ringGroup.add(wickMesh);
      }

      // AI Pulse Energy Torus Ring
      const pulseTorus = new THREE.Mesh(
        new THREE.TorusGeometry(1.18, 0.025, 12, 64),
        new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.0 })
      );
      pulseTorus.rotation.x = Math.PI / 2.4;
      group.add(pulseTorus);

      // Lightweight Particle Halo
      const ptsCount = 72;
      const ptsArr = new Float32Array(ptsCount * 3);
      for (let i = 0; i < ptsCount; i++) {
        const theta = Math.random() * Math.PI * 2;
        const phi = Math.acos(2 * Math.random() - 1);
        const r = 1.65 + Math.random() * 0.65;
        ptsArr[i * 3] = r * Math.sin(phi) * Math.cos(theta);
        ptsArr[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
        ptsArr[i * 3 + 2] = r * Math.cos(phi);
      }
      const ptsGeo = new THREE.BufferGeometry();
      ptsGeo.setAttribute("position", new THREE.BufferAttribute(ptsArr, 3));
      const ptsMat = new THREE.PointsMaterial({ color: 0x22d3ee, size: 0.034, transparent: true, opacity: 0.68 });
      group.add(new THREE.Points(ptsGeo, ptsMat));

      const resizeMarket3d = () => {
        const w = heroStage.clientWidth || 360;
        const h = heroStage.clientHeight || 196;
        renderer.setSize(w, h, false);
        camera.aspect = w / Math.max(1, h);
        camera.updateProjectionMatrix();
        group.position.x = w < 460 ? 0.68 : 1.05;
      };
      resizeMarket3d();
      window.addEventListener("resize", resizeMarket3d);

      let activeMode = "globe";
      const modePills = document.getElementById("hero3dModePills");
      if (modePills) {
        modePills.querySelectorAll(".seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            modePills.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
            activeMode = btn.dataset["3dMode"] || "globe";
          });
        });
      }

      let targetRx = 0;
      let targetRy = 0;
      let dragging = false;
      let lastX = 0;
      let dragOrbitY = 0;

      heroStage.addEventListener("pointerdown", (e) => {
        dragging = true;
        lastX = e.clientX;
      });
      window.addEventListener("pointerup", () => { dragging = false; });
      heroStage.addEventListener("pointermove", (e) => {
        if (dragging) {
          dragOrbitY += (e.clientX - lastX) * 0.012;
          lastX = e.clientX;
          return;
        }
        const rect = heroStage.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const nx = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        const ny = ((e.clientY - rect.top) / rect.height) * 2 - 1;
        targetRy = nx * 0.45;
        targetRx = ny * 0.28;
      });
      heroStage.addEventListener("pointerleave", () => {
        targetRx = 0;
        targetRy = 0;
      });

      let heroVisible = true;
      let heroRafId = null;
      let pulsePhase = 0;

      const stopHeroLoop = () => {
        if (heroRafId) {
          cancelAnimationFrame(heroRafId);
          heroRafId = null;
        }
      };

      const startHeroLoop = () => {
        if (reducedMotion || heroRafId || document.hidden || !heroVisible || state.currentTab !== "markets") return;
        const tick = () => {
          if (reducedMotion || document.hidden || !heroVisible || state.currentTab !== "markets") {
            heroRafId = null;
            return;
          }
          pulsePhase += 0.04;
          const targetGlobeScale = activeMode === "candles" ? 0.55 : (activeMode === "pulse" ? 0.78 : 1.0);
          const targetRingScale = activeMode === "candles" ? 1.24 : (activeMode === "pulse" ? 0.75 : 1.0);
          const targetTorusOp = activeMode === "pulse" ? (0.45 + Math.sin(pulsePhase) * 0.22) : 0.0;

          globe.scale.setScalar(globe.scale.x + (targetGlobeScale - globe.scale.x) * 0.08);
          ringGroup.scale.setScalar(ringGroup.scale.x + (targetRingScale - ringGroup.scale.x) * 0.08);
          pulseTorus.material.opacity += (targetTorusOp - pulseTorus.material.opacity) * 0.1;
          pulseTorus.scale.setScalar(1 + Math.sin(pulsePhase) * 0.08);
          pulseTorus.rotation.z += 0.01;

          globe.rotation.y += activeMode === "pulse" ? 0.011 : 0.0045;
          globe.rotation.x += (targetRx - globe.rotation.x) * 0.06;
          ringGroup.rotation.y -= activeMode === "candles" ? 0.009 : 0.0055;
          group.rotation.y += (targetRy + dragOrbitY - group.rotation.y) * 0.07;
          dragOrbitY *= 0.96;
          renderer.render(scene, camera);
          heroRafId = requestAnimationFrame(tick);
        };
        heroRafId = requestAnimationFrame(tick);
      };

      if ("IntersectionObserver" in window) {
        new IntersectionObserver((entries) => {
          heroVisible = entries[0] ? entries[0].isIntersecting : true;
          if (heroVisible) startHeroLoop();
          else stopHeroLoop();
        }, { threshold: 0.05 }).observe(heroStage);
      }

      document.addEventListener("visibilitychange", () => {
        if (document.hidden) stopHeroLoop();
        else startHeroLoop();
      });

      renderer.render(scene, camera);
      if (!reducedMotion) startHeroLoop();
    } catch {
      // Graceful fallback when WebGL is unavailable
    }
  }

  // 2. AI Voice Modal: Reactive 3D Wireframe Energy Orb
  const voiceCanvas = document.getElementById("voice3dCanvas");
  const voiceModal = document.getElementById("geminiVoiceModal");
  const voiceOrbBtn = document.getElementById("voiceOrbBtn");
  if (voiceCanvas && voiceModal) {
    try {
      const vRenderer = new THREE.WebGLRenderer({ canvas: voiceCanvas, alpha: true, antialias: true });
      vRenderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.25));
      vRenderer.setSize(198, 198, false);

      const vScene = new THREE.Scene();
      const vCamera = new THREE.PerspectiveCamera(45, 1, 0.1, 20);
      vCamera.position.z = 3.1;

      const vMat = new THREE.MeshBasicMaterial({ color: 0x22d3ee, wireframe: true, transparent: true, opacity: 0.42 });
      const vSphere = new THREE.Mesh(new THREE.IcosahedronGeometry(1.05, 1), vMat);
      vScene.add(vSphere);

      let vPhase = 0;
      const animateVoice = () => {
        requestAnimationFrame(animateVoice);
        if (reducedMotion || document.hidden || voiceModal.classList.contains("hidden")) return;
        const listening = Boolean(voiceOrbBtn && voiceOrbBtn.classList.contains("listening"));
        vPhase += listening ? 0.12 : 0.04;
        const s = listening ? (1.06 + Math.sin(vPhase) * 0.12) : 1.0;
        vSphere.scale.setScalar(s);
        vMat.opacity = listening ? 0.72 : 0.40;
        vSphere.rotation.y += listening ? 0.018 : 0.007;
        vSphere.rotation.x += listening ? 0.008 : 0.003;
        vRenderer.render(vScene, vCamera);
      };
      vRenderer.render(vScene, vCamera);
      if (!reducedMotion) animateVoice();
    } catch {
      // Graceful fallback when WebGL is unavailable
    }
  }
}

function initScrollParallax() {
  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const heroStage = document.getElementById("hero3dStage");
  if (reducedMotion || !heroStage) return;

  let ticking = false;
  const updateScroll = () => {
    ticking = false;
    const isSmallPhone = window.innerWidth < 480;
    const y = window.scrollY || window.pageYOffset || 0;
    const progress = Math.min(1, Math.max(0, y / 220));
    const scale = 1 - progress * 0.07;
    const opacity = 1 - progress * 0.65;
    const blur = (progress * 5).toFixed(2);
    const rootStyle = document.documentElement.style;
    rootStyle.setProperty("--hero-scroll-scale", scale.toFixed(3));
    rootStyle.setProperty("--hero-scroll-opacity", opacity.toFixed(3));
    rootStyle.setProperty("--hero-scroll-blur", isSmallPhone ? "0px" : `${blur}px`);
    rootStyle.setProperty("--mesh-parallax-y", isSmallPhone ? "0px" : `${(-y * 0.06).toFixed(1)}px`);
  };

  window.addEventListener("scroll", () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(updateScroll);
    }
  }, { passive: true });
}

function initMagneticButtons() {
  if (!window.matchMedia || !window.matchMedia("(pointer: fine)").matches) return;
  const selectors = ["#askFocusBtn", "#watchToggleBtn", "#loginSubmitBtn", "#chatSendBtn", "#openVoiceOrbBtn", "#voiceOrbBtn"];
  selectors.forEach((sel) => {
    const el = document.querySelector(sel);
    if (!el || el.dataset.magneticInit === "1") return;
    el.dataset.magneticInit = "1";
    el.classList.add("magnetic-btn");
    el.addEventListener("mousemove", (e) => {
      const rect = el.getBoundingClientRect();
      const dx = ((e.clientX - (rect.left + rect.width / 2)) / Math.max(1, rect.width / 2)) * 8;
      const dy = ((e.clientY - (rect.top + rect.height / 2)) / Math.max(1, rect.height / 2)) * 6;
      el.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
    });
    el.addEventListener("mouseleave", () => {
      el.style.transform = "";
    });
  });
}

function initCompareMode() {
  const modal = document.getElementById("compareModal");
  if (!modal) return;

  const inpA = document.getElementById("compareInputA");
  const inpB = document.getElementById("compareInputB");
  const dropA = document.getElementById("compareDropA");
  const dropB = document.getElementById("compareDropB");
  const colA = document.getElementById("compareColA");
  const colB = document.getElementById("compareColB");
  const legA = document.getElementById("compareLegA");
  const legB = document.getElementById("compareLegB");
  const canvas = document.getElementById("compareChartCanvas");

  const cmpState = {
    tickerA: "",
    tickerB: "",
    days: 22,
    detailA: null,
    detailB: null
  };

  const getCompareDetail = async (ticker, daysNeeded) => {
    const norm = String(ticker || "").trim().toUpperCase();
    if (!norm) return null;
    const now = Date.now();
    const cached = __stockDetailCache.get(norm);
    if (cached && (now - cached.ts) < API_CACHE_TTL_MS && (!cached.data.series || cached.data.series.length >= Math.min(daysNeeded, 170) || daysNeeded <= 180)) {
      return cached.data;
    }
    const fetchDays = Math.max(180, daysNeeded);
    const data = await apiGet(`/api/stocks/${encodeURIComponent(norm)}?days=${fetchDays}`);
    if (data && data.latest) {
      __stockDetailCache.set(norm, { ts: Date.now(), data });
      state.stockCache[norm] = data;
    }
    return data;
  };

  const renderCompareCard = (el, detail, variant) => {
    if (!el) return;
    if (!detail || !detail.latest) {
      el.innerHTML = `<div class="cmp-name" style="padding:18px 4px;text-align:center;">Select a stock…</div>`;
      return;
    }
    const lt = detail.latest;
    const sym = curSym(detail.currency);
    const chgPct = Number(lt.daily_return_pct || detail.day_change_pct || 0);
    const chgCls = chgPct >= 0 ? "pos" : "neg";
    const metrics = computeSpeedometerMetrics([], detail);
    const mktCap = Number(lt.market_cap_b || 0) > 0 ? `${sym}${Number(lt.market_cap_b).toFixed(0)}B` : "On-Demand";
    const series = Array.isArray(detail.series) ? detail.series : [];
    const hi52 = Number(lt.high_52w || (series.length ? Math.max(...series.map((b) => Number(b.high || b.close))) : lt.high || lt.close));
    const lo52 = Number(lt.low_52w || (series.length ? Math.min(...series.map((b) => Number(b.low || b.close))) : lt.low || lt.close));
    const fillCls = variant === "a" ? "cmp-bar-fill-a" : "cmp-bar-fill-b";

    el.innerHTML = `
      <div class="cmp-card-head">
        ${renderStockLogoHtml(detail.ticker, detail.company_name, "stock-logo-xs")}
        <div class="cmp-card-titles">
          <div class="cmp-sym">${escapeHtml(detail.ticker.replace(".NS", ""))}</div>
          <div class="cmp-name">${escapeHtml(detail.company_name)}</div>
        </div>
      </div>
      <div class="cmp-price">${sym}${Number(lt.close).toFixed(2)}</div>
      <div class="cmp-chg ${chgCls}">${fmtSigned(chgPct)}</div>
      <div class="cmp-score-row">
        <span class="cmp-score-num">${metrics.score}<small style="font-size:0.62rem;opacity:0.7;">/100</small></span>
        <span class="cmp-score-lbl ${metrics.zoneClass}">${escapeHtml(metrics.statusLabel)}</span>
      </div>
      <div class="cmp-stat-row"><span>Mkt Cap</span><span class="cmp-stat-val">${mktCap}</span></div>
      <div class="cmp-stat-row"><span>52W Range</span><span class="cmp-stat-val">${sym}${lo52.toFixed(0)}–${sym}${hi52.toFixed(0)}</span></div>
      <div class="cmp-bar-wrap">
        <div class="cmp-bar-hdr"><span>Momentum</span><span>${metrics.momentum}/100</span></div>
        <div class="cmp-bar-track"><div class="${fillCls}" style="width:${metrics.momentum}%"></div></div>
      </div>
      <div class="cmp-bar-wrap">
        <div class="cmp-bar-hdr"><span>Sentiment</span><span>${metrics.sentiment}/100</span></div>
        <div class="cmp-bar-track"><div class="${fillCls}" style="width:${metrics.sentiment}%"></div></div>
      </div>
    `;
  };

  const drawNormalizedChart = (dA, dB, days) => {
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const rect = canvas.parentElement.getBoundingClientRect();
    const w = Math.max(260, Math.floor(rect.width || 320));
    const h = 180;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const buildNorm = (detail) => {
      if (!detail || !Array.isArray(detail.series) || !detail.series.length) return [];
      const sl = detail.series.slice(-Math.min(days, detail.series.length));
      const base = Number(sl[0].close) || 1;
      return sl.map((b) => ({
        date: b.date,
        pct: ((Number(b.close) - base) / base) * 100
      }));
    };

    const sA = buildNorm(dA);
    const sB = buildNorm(dB);
    if (legA) {
      const endA = sA.length ? sA[sA.length - 1].pct : 0;
      legA.textContent = dA ? `${dA.ticker.replace(".NS", "")} (${fmtSigned(endA)})` : "--";
    }
    if (legB) {
      const endB = sB.length ? sB[sB.length - 1].pct : 0;
      legB.textContent = dB ? `${dB.ticker.replace(".NS", "")} (${fmtSigned(endB)})` : "--";
    }

    const allVals = [...sA.map((p) => p.pct), ...sB.map((p) => p.pct), 0];
    let minV = Math.min(...allVals);
    let maxV = Math.max(...allVals);
    if (maxV - minV < 1) { maxV += 1; minV -= 1; }
    const padL = 40;
    const padR = 10;
    const padT = 12;
    const padB = 22;
    const plotW = w - padL - padR;
    const plotH = h - padT - padB;
    const yOf = (v) => padT + ((maxV - v) / (maxV - minV)) * plotH;

    // Zero baseline
    const y0 = yOf(0);
    ctx.strokeStyle = "rgba(255,255,255,0.22)";
    ctx.setLineDash([4, 4]);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(padL, y0);
    ctx.lineTo(w - padR, y0);
    ctx.stroke();
    ctx.setLineDash([]);

    // Y axis labels
    ctx.fillStyle = "rgba(235,240,255,0.62)";
    ctx.font = "600 10px -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(`${maxV >= 0 ? "+" : ""}${maxV.toFixed(1)}%`, padL - 5, padT + 8);
    ctx.fillText("0%", padL - 5, y0 + 3);
    ctx.fillText(`${minV >= 0 ? "+" : ""}${minV.toFixed(1)}%`, padL - 5, h - padB);

    const drawSeries = (pts, color) => {
      if (pts.length < 2) return;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.2;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.beginPath();
      pts.forEach((p, idx) => {
        const x = padL + (idx / (pts.length - 1)) * plotW;
        const y = yOf(p.pct);
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    };

    drawSeries(sA, "#3979ED");
    drawSeries(sB, "#20C997");

    const ref = sA.length >= sB.length ? sA : sB;
    if (ref.length >= 2) {
      ctx.fillStyle = "rgba(235,240,255,0.52)";
      ctx.font = "600 9.5px -apple-system, BlinkMacSystemFont, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(ref[0].date, padL, h - 6);
      ctx.textAlign = "right";
      ctx.fillText(ref[ref.length - 1].date, w - padR, h - 6);
    }
  };

  const refreshCompare = async () => {
    setTopProgress(true);
    try {
      const [dA, dB] = await Promise.all([
        cmpState.tickerA ? getCompareDetail(cmpState.tickerA, cmpState.days).catch(() => null) : Promise.resolve(null),
        cmpState.tickerB ? getCompareDetail(cmpState.tickerB, cmpState.days).catch(() => null) : Promise.resolve(null)
      ]);
      cmpState.detailA = dA;
      cmpState.detailB = dB;
      renderCompareCard(colA, dA, "a");
      renderCompareCard(colB, dB, "b");
      drawNormalizedChart(dA, dB, cmpState.days);
    } finally {
      setTopProgress(false);
    }
  };

  const bindPicker = (inp, drop, slot) => {
    let timer = null;
    let seq = 0;
    inp.addEventListener("input", () => {
      clearTimeout(timer);
      const q = inp.value.trim();
      if (!q) {
        drop.classList.add("hidden");
        return;
      }
      timer = setTimeout(async () => {
        const qLow = q.toLowerCase();
        const stocks = (state.overview && Array.isArray(state.overview.stocks)) ? state.overview.stocks : [];
        const local = stocks.filter((s) => s.ticker.toLowerCase().includes(qLow) || String(s.company_name || "").toLowerCase().includes(qLow)).slice(0, 5);
        const renderList = (items) => {
          if (!items.length) { drop.classList.add("hidden"); return; }
          drop.innerHTML = items.map((r) => `
            <button type="button" class="gs-item" data-cmp-sym="${escapeHtml(r.symbol || r.ticker)}">
              <span class="gs-left">
                ${renderStockLogoHtml(r.symbol || r.ticker, r.name || r.company_name, "stock-logo-xs")}
                <span class="gs-meta">
                  <div class="gs-sym">${escapeHtml(r.symbol || r.ticker)}</div>
                  <div class="gs-name">${escapeHtml(r.name || r.company_name)}</div>
                </span>
              </span>
              <span class="gs-badges">
                ${r.in_universe === false ? `<span class="gs-ondemand-pill">On-Demand</span>` : ""}
              </span>
            </button>
          `).join("");
          drop.classList.remove("hidden");
          drop.querySelectorAll(".gs-item").forEach((b) => {
            b.addEventListener("click", () => {
              const sym = b.dataset.cmpSym;
              inp.value = sym;
              drop.classList.add("hidden");
              if (slot === "a") cmpState.tickerA = sym;
              else cmpState.tickerB = sym;
              refreshCompare();
            });
          });
        };
        renderList(local);
        if (q.length >= 2 && !state.offlineMode) {
          const mySeq = ++seq;
          try {
            const res = await apiGetCached(`/api/search?q=${encodeURIComponent(q)}`, 60000);
            if (mySeq !== seq) return;
            const seen = new Set(local.map((x) => x.ticker));
            const merged = [...local, ...(res.results || []).filter((r) => !seen.has(r.symbol))].slice(0, 8);
            renderList(merged);
          } catch {}
        }
      }, 250);
    });
  };

  bindPicker(inpA, dropA, "a");
  bindPicker(inpB, dropB, "b");

  const openCompare = () => {
    const cur = String(state.activeTicker || "TSLA").toUpperCase();
    cmpState.tickerA = cur;
    if (!cmpState.tickerB || cmpState.tickerB === cur) {
      if (cur.endsWith(".NS")) {
        cmpState.tickerB = cur === "TCS.NS" ? "INFY.NS" : "TCS.NS";
      } else {
        cmpState.tickerB = cur === "NVDA" ? "TSLA" : "NVDA";
      }
    }
    inpA.value = cmpState.tickerA;
    inpB.value = cmpState.tickerB;
    dropA.classList.add("hidden");
    dropB.classList.add("hidden");
    modal.classList.remove("hidden");
    updateBackButtonState();
    refreshCompare();
  };

  const closeCompare = () => {
    modal.classList.add("hidden");
    updateBackButtonState();
  };

  const hdrBtn = document.getElementById("headerCompareBtn");
  const heroBtn = document.getElementById("heroCompareBtn");
  const closeBtn = document.getElementById("closeCompareBtn");
  const swapBtn = document.getElementById("compareSwapBtn");

  if (hdrBtn) hdrBtn.addEventListener("click", openCompare);
  if (heroBtn) heroBtn.addEventListener("click", openCompare);
  if (closeBtn) closeBtn.addEventListener("click", closeCompare);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeCompare();
  });
  if (swapBtn) {
    swapBtn.addEventListener("click", () => {
      const tmp = cmpState.tickerA;
      cmpState.tickerA = cmpState.tickerB;
      cmpState.tickerB = tmp;
      inpA.value = cmpState.tickerA;
      inpB.value = cmpState.tickerB;
      refreshCompare();
    });
  }

  document.querySelectorAll("#compareTimeframeGroup .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#compareTimeframeGroup .seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      cmpState.days = Number(btn.dataset.days || 22);
      if (cmpState.days > 180) {
        refreshCompare();
      } else {
        drawNormalizedChart(cmpState.detailA, cmpState.detailB, cmpState.days);
      }
    });
  });
}

function urlBase64ToUint8Array(base64String) {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

function initPriceAlertsAndPush() {
  const bellBtn = document.getElementById("headerAlertBellBtn");
  const bellDrop = document.getElementById("alertBellDropdown");
  const bellBadge = document.getElementById("alertBellBadge");
  const bellList = document.getElementById("alertBellList");
  const enableBtns = [
    document.getElementById("enablePushAlertsBtn"),
    document.getElementById("pfEnablePushBtn")
  ].filter(Boolean);

  const updatePushBtnLabels = () => {
    const perm = ("Notification" in window) ? Notification.permission : "unsupported";
    enableBtns.forEach((b) => {
      if (perm === "granted") {
        b.textContent = "✓ Alerts Enabled";
        b.classList.add("active");
      } else if (perm === "denied") {
        b.textContent = "Blocked in Browser";
        b.classList.remove("active");
      } else {
        b.textContent = "Enable Alerts";
        b.classList.remove("active");
      }
    });
  };

  const subscribePush = async () => {
    if (!("Notification" in window)) {
      showToast("Browser notifications unsupported — using in-app alerts");
      return;
    }
    const perm = await Notification.requestPermission();
    updatePushBtnLabels();
    if (perm !== "granted") {
      showToast("Notification permission not granted — using in-app bell");
      return;
    }
    try {
      const cfg = await apiGet("/api/push/config");
      if (cfg && cfg.web_push_enabled && cfg.vapid_public_key && "serviceWorker" in navigator && "PushManager" in window) {
        const reg = await navigator.serviceWorker.ready;
        let sub = await reg.pushManager.getSubscription();
        if (!sub) {
          sub = await reg.pushManager.subscribe({
            userVisibleOnly: true,
            applicationServerKey: urlBase64ToUint8Array(cfg.vapid_public_key)
          });
        }
        const headers = { "Content-Type": "application/json" };
        if (state.token) headers.Authorization = `Bearer ${state.token}`;
        await fetch("/api/push/subscribe", {
          method: "POST",
          headers,
          body: JSON.stringify({ subscription: sub.toJSON ? sub.toJSON() : sub })
        });
        showToast("Background Web Push alerts enabled!");
        return;
      }
    } catch {}
    showToast("Browser price alerts enabled!");
  };

  enableBtns.forEach((b) => b.addEventListener("click", subscribePush));
  updatePushBtnLabels();

  const notifyForeground = (triggeredAlerts) => {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    let notifiedSet = new Set();
    try {
      notifiedSet = new Set(JSON.parse(localStorage.getItem("aistock_notified_alerts") || "[]"));
    } catch {}
    let changed = false;
    for (const a of triggeredAlerts || []) {
      const key = `${a.id}:${a.triggered_at}`;
      if (notifiedSet.has(key)) continue;
      notifiedSet.add(key);
      changed = true;
      const sym = curSym(a.currency);
      const px = a.triggered_price || a.current_price || a.target_price;
      try {
        const n = new Notification(`Price Alert: ${a.ticker}`, {
          body: `${a.ticker} hit ${sym}${Number(px).toFixed(2)} (${a.condition} ${sym}${Number(a.target_price).toFixed(2)})`,
          icon: "/icons/icon-192.png"
        });
        n.onclick = () => {
          window.focus();
          jumpToAsset(a.ticker);
        };
      } catch {}
    }
    if (changed) {
      try {
        localStorage.setItem("aistock_notified_alerts", JSON.stringify(Array.from(notifiedSet).slice(-50)));
      } catch {}
    }
  };

  const renderAlertUI = (data) => {
    const priceAlerts = (data && Array.isArray(data.price_alerts)) ? data.price_alerts : [];
    const triggered = (data && Array.isArray(data.triggered_alerts)) ? data.triggered_alerts : [];
    const trigCount = Number((data && data.triggered_count) || triggered.length || 0);

    if (bellBadge) {
      bellBadge.textContent = String(trigCount);
      bellBadge.classList.toggle("hidden", trigCount <= 0);
    }

    if (bellList) {
      if (!triggered.length) {
        bellList.innerHTML = `<div class="bell-empty">No triggered alerts yet. Set a target price from any stock!</div>`;
      } else {
        bellList.innerHTML = triggered.slice(0, 12).map((a) => {
          const sym = curSym(a.currency);
          const px = a.triggered_price || a.current_price || a.target_price;
          const ts = a.triggered_at ? a.triggered_at.replace("T", " ").slice(0, 16) : "Triggered";
          return `
            <button type="button" class="bell-item" data-bell-ticker="${escapeHtml(a.ticker)}">
              <div class="bell-item-top">
                <span>${escapeHtml(a.ticker)} · ${sym}${Number(px).toFixed(2)}</span>
                <span class="pos">${escapeHtml(a.condition)} ${sym}${Number(a.target_price).toFixed(2)}</span>
              </div>
              <div class="bell-item-sub">Triggered at ${escapeHtml(ts)}</div>
            </button>
          `;
        }).join("");
        bellList.querySelectorAll(".bell-item").forEach((btn) => {
          btn.addEventListener("click", () => {
            if (bellDrop) bellDrop.classList.add("hidden");
            jumpToAsset(btn.dataset.bellTicker);
          });
        });
      }
    }

    const pfAlertsEl = document.getElementById("priceAlertsList");
    if (pfAlertsEl) {
      if (!priceAlerts.length) {
        pfAlertsEl.innerHTML = `<div class="muted" style="font-size:0.78rem;">No custom price alerts yet.</div>`;
      } else {
        pfAlertsEl.innerHTML = priceAlerts.map((a) => {
          const sym = curSym(a.currency);
          const statusCls = a.triggered ? "triggered" : "watching";
          const statusTxt = a.triggered ? `Triggered @ ${sym}${Number(a.triggered_price || a.target_price).toFixed(2)}` : "Watching";
          return `
            <div class="alert-row" data-alert-jump="${escapeHtml(a.ticker)}">
              <div class="sc-top" style="margin-bottom:0;">
                <div>
                  <strong>${escapeHtml(a.ticker)}</strong>
                  <span class="muted" style="font-size:0.74rem;">${escapeHtml(a.condition)} ${sym}${Number(a.target_price).toFixed(2)}</span>
                  <div style="margin-top:3px;"><span class="alert-status-pill ${statusCls}">${statusTxt}</span></div>
                </div>
                <button type="button" class="del-btn" data-del-alert="${a.id}">✕</button>
              </div>
            </div>
          `;
        }).join("");
        pfAlertsEl.querySelectorAll("[data-del-alert]").forEach((btn) => {
          btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            await fetch(`/api/alerts/${btn.dataset.delAlert}`, { method: "DELETE" });
            refreshAlerts();
          });
        });
        pfAlertsEl.querySelectorAll("[data-alert-jump]").forEach((row) => {
          row.addEventListener("click", () => jumpToAsset(row.dataset.alertJump));
        });
      }
    }

    if (triggered.length) notifyForeground(triggered);
  };

  const refreshAlerts = async () => {
    if (state.offlineMode) return;
    try {
      const data = await apiGet(`/api/alerts?_ts=${Date.now()}`);
      renderAlertUI(data);
    } catch {}
  };
  window.__refreshPriceAlerts = refreshAlerts;

  if (bellBtn && bellDrop) {
    bellBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      bellDrop.classList.toggle("hidden");
      if (!bellDrop.classList.contains("hidden")) refreshAlerts();
    });
    document.addEventListener("click", (e) => {
      if (!bellDrop.classList.contains("hidden") && !e.target.closest(".bell-wrap")) {
        bellDrop.classList.add("hidden");
      }
    });
  }

  const manageBtn = document.getElementById("bellManageAlertsBtn");
  if (manageBtn) {
    manageBtn.addEventListener("click", () => {
      if (bellDrop) bellDrop.classList.add("hidden");
      switchTab("portfolio");
    });
  }

  const submitAlert = async (ticker, condition, targetPrice) => {
    const headers = { "Content-Type": "application/json" };
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const res = await fetch("/api/alerts", {
      method: "POST",
      headers,
      body: JSON.stringify({ ticker, condition, target_price: Number(targetPrice) })
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      showToast(data.error || "Could not create alert");
      return false;
    }
    showToast(`Alert set: ${ticker} ${condition} ${targetPrice}`);
    await refreshAlerts();
    return true;
  };

  const createForm = document.getElementById("createAlertForm");
  if (createForm) {
    createForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const t = document.getElementById("alertTickerInput").value.trim().toUpperCase();
      const c = document.getElementById("alertConditionSelect").value;
      const p = document.getElementById("alertTargetInput").value;
      if (await submitAlert(t, c, p)) {
        document.getElementById("alertTargetInput").value = "";
      }
    });
  }

  const quickModal = document.getElementById("priceAlertModal");
  const heroAlertBtn = document.getElementById("heroAlertBtn");
  const closeQuickBtn = document.getElementById("closeQuickAlertBtn");
  const quickForm = document.getElementById("quickAlertForm");

  if (heroAlertBtn && quickModal) {
    heroAlertBtn.addEventListener("click", () => {
      const t = String(state.activeTicker || "TSLA").toUpperCase();
      const px = state.stockDetail && state.stockDetail.latest ? Number(state.stockDetail.latest.close) : 0;
      document.getElementById("quickAlertTicker").value = t;
      document.getElementById("quickAlertTarget").value = px ? (px * 1.02).toFixed(2) : "";
      quickModal.classList.remove("hidden");
      updateBackButtonState();
    });
  }
  if (closeQuickBtn && quickModal) {
    closeQuickBtn.addEventListener("click", () => {
      quickModal.classList.add("hidden");
      updateBackButtonState();
    });
    quickModal.addEventListener("click", (e) => {
      if (e.target === quickModal) {
        quickModal.classList.add("hidden");
        updateBackButtonState();
      }
    });
  }
  if (quickForm && quickModal) {
    quickForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const t = document.getElementById("quickAlertTicker").value.trim().toUpperCase();
      const c = document.getElementById("quickAlertCondition").value;
      const p = document.getElementById("quickAlertTarget").value;
      if (await submitAlert(t, c, p)) {
        quickModal.classList.add("hidden");
        updateBackButtonState();
      }
    });
  }

  setTimeout(refreshAlerts, 1200);
}

bindAuthEvents();
bindAccountEvents();
bindEvents();
initLiquidGlassBottomBar();
initLiquidCrystalProfile();
initLiquidGlassSelects();
initCompareMode();
initPriceAlertsAndPush();
initThreeJsExperiences();
initScrollParallax();
initMagneticButtons();
checkAuthAndBoot();
