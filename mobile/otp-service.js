/**
 * Celestial Terminal Phone OTP Service
 * Supports real SMS gateways (Twilio, MSG91, Fast2SMS, Firebase Phone Auth)
 * with a clean dev/testing fallback when SMS keys are not yet set in .env.
 */
(function (global) {
  "use strict";

  let cachedConfig = null;
  let firebaseConfirmation = null;
  let recaptchaInstance = null;

  function loadScript(src) {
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

  async function getConfig(force = false) {
    if (cachedConfig && !force) return cachedConfig;
    try {
      const res = await fetch("/api/auth/otp/config");
      if (res.ok) {
        cachedConfig = await res.json();
        return cachedConfig;
      }
    } catch {
      // ignore network check error
    }
    return {
      provider: "unconfigured",
      live_sms_configured: false,
      server_sms_configured: false,
      firebase_configured: false,
      firebase_config: null,
    };
  }

  async function ensureFirebaseAuth(fbConfig) {
    await loadScript("https://www.gstatic.com/firebasejs/10.12.5/firebase-app-compat.js");
    await loadScript("https://www.gstatic.com/firebasejs/10.12.5/firebase-auth-compat.js");
    if (!global.firebase.apps.length) {
      global.firebase.initializeApp(fbConfig);
    }
    if (!recaptchaInstance) {
      recaptchaInstance = new global.firebase.auth.RecaptchaVerifier("recaptchaContainer", {
        size: "invisible",
      });
    }
    return global.firebase.auth();
  }

  async function sendOtp({ phone, countryCode = "+91", purpose = "login" }) {
    const cfg = await getConfig();

    // For account phone linking and forgot-password reset when dev OTP fallback is enabled (no paid SMS gateway),
    // use /api/auth/otp/send so the simulated SMS boom notification displays the verification OTP.
    const preferDevForLink = (purpose === "link_phone" || purpose === "reset") && !cfg.server_sms_configured && cfg.dev_otp_enabled;

    // Prefer Firebase Phone Auth when configured without server SMS gateway
    if (!preferDevForLink && !cfg.server_sms_configured && cfg.firebase_configured && cfg.firebase_config) {
      const pre = await fetch("/api/auth/firebase/precheck", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          phone: String(phone || "").trim(),
          country_code: countryCode,
          purpose,
        }),
      });
      const preData = await pre.json();
      if (!pre.ok || preData.error) {
        const err = new Error(preData.error || "Phone check failed.");
        if (preData.code) err.code = preData.code;
        if (preData.phone) err.phone = preData.phone;
        throw err;
      }
      try {
        const auth = await ensureFirebaseAuth(cfg.firebase_config);
        firebaseConfirmation = await auth.signInWithPhoneNumber(preData.phone, recaptchaInstance);
        return {
          ok: true,
          phone: preData.phone,
          purpose,
          delivery_mode: "firebase-phone-auth",
          expires_in: 300,
        };
      } catch (fbErr) {
        if (!cfg.dev_otp_enabled) throw fbErr;
      }
    }

    firebaseConfirmation = null;
    const res = await fetch("/api/auth/otp/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        phone: String(phone || "").trim(),
        country_code: countryCode,
        purpose,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      const err = new Error(data.error || "Failed to send SMS OTP.");
      if (data.code) err.code = data.code;
      if (data.phone) err.phone = data.phone;
      throw err;
    }
    return data;
  }

  async function verifyOtp({ phone, countryCode = "+91", code, purpose = "login", fullName = "" }) {
    const token = localStorage.getItem("aistock_token") || "";
    const headers = { "Content-Type": "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;

    if (firebaseConfirmation) {
      const cred = await firebaseConfirmation.confirm(String(code || "").trim());
      const idToken = await cred.user.getIdToken();
      const res = await fetch("/api/auth/firebase/verify", {
        method: "POST",
        headers,
        body: JSON.stringify({
          id_token: idToken,
          purpose,
          full_name: fullName,
        }),
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        const err = new Error(data.error || "Firebase verification failed.");
        if (data.code) err.code = data.code;
        if (data.phone) err.phone = data.phone;
        throw err;
      }
      firebaseConfirmation = null;
      return data;
    }

    const res = await fetch("/api/auth/otp/verify", {
      method: "POST",
      headers,
      body: JSON.stringify({
        phone: String(phone || "").trim(),
        country_code: countryCode,
        code: String(code || "").trim(),
        purpose,
        full_name: fullName,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      const err = new Error(data.error || "OTP verification failed.");
      if (data.code) err.code = data.code;
      if (data.phone) err.phone = data.phone;
      throw err;
    }
    return data;
  }

  async function resetPassword({ phone, countryCode = "+91", resetToken, newPassword }) {
    const res = await fetch("/api/auth/password/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        phone: String(phone || "").trim(),
        country_code: countryCode,
        reset_token: resetToken,
        new_password: newPassword,
      }),
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.error || "Failed to reset password.");
    }
    return data;
  }

  global.CelestialOtpService = {
    getConfig,
    sendOtp,
    verifyOtp,
    resetPassword,
  };
})(window);
