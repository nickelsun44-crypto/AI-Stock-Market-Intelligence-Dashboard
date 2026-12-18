/**
 * Celestial Terminal OTP & SMS Delivery Service
 * Supports live SMS providers (Twilio / Fast2SMS / Firebase via backend .env or VITE_SMS_API_KEY)
 * with an automatic realistic mobile SMS notification banner in Demo Mode.
 */
(function (global) {
  "use strict";

  const SMS_ENV_CONFIG = {
    viteSmsApiKey: (global.CELESTIAL_OTP_CONFIG && global.CELESTIAL_OTP_CONFIG.VITE_SMS_API_KEY) || "",
    firebaseApiKey: (global.CELESTIAL_OTP_CONFIG && global.CELESTIAL_OTP_CONFIG.FIREBASE_API_KEY) || "",
  };

  let bannerTimer = null;

  async function getConfig() {
    try {
      const res = await fetch("/api/auth/otp/config");
      if (res.ok) return await res.json();
    } catch {
      // Fallback to client env config
    }
    return {
      provider: SMS_ENV_CONFIG.viteSmsApiKey ? "vite-sms" : (SMS_ENV_CONFIG.firebaseApiKey ? "firebase" : "demo-sms"),
      live_sms_configured: Boolean(SMS_ENV_CONFIG.viteSmsApiKey || SMS_ENV_CONFIG.firebaseApiKey),
      firebase_configured: Boolean(SMS_ENV_CONFIG.firebaseApiKey),
    };
  }

  function dismissSmsBanner() {
    const banner = document.getElementById("smsPushBanner");
    if (!banner) return;
    banner.classList.remove("show");
    clearTimeout(bannerTimer);
    setTimeout(() => {
      if (!banner.classList.contains("show")) banner.classList.add("hidden");
    }, 280);
  }

  function showSmsNotificationBanner(phone, otpCode, onAutoFill) {
    const banner = document.getElementById("smsPushBanner");
    const bodyEl = document.getElementById("smsBannerText");
    const phoneEl = document.getElementById("smsBannerPhone");
    const autoBtn = document.getElementById("smsBannerFillBtn");
    const closeBtn = document.getElementById("smsBannerCloseBtn");
    if (!banner || !bodyEl) return;

    if (phoneEl) phoneEl.textContent = `To ${phone}`;
    bodyEl.innerHTML = `Your Celestial Terminal verification code is <strong>${otpCode}</strong>`;

    if (autoBtn) {
      autoBtn.onclick = () => {
        if (typeof onAutoFill === "function") onAutoFill(otpCode);
        dismissSmsBanner();
      };
    }
    if (closeBtn) {
      closeBtn.onclick = dismissSmsBanner;
    }

    clearTimeout(bannerTimer);
    banner.classList.remove("hidden");
    requestAnimationFrame(() => banner.classList.add("show"));
    bannerTimer = setTimeout(dismissSmsBanner, 12000);
  }

  async function sendOtp({ phone, countryCode = "+91", purpose = "login", onAutoFill = null }) {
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
      const err = new Error(data.error || "Failed to send OTP.");
      if (data.code) err.code = data.code;
      if (data.phone) err.phone = data.phone;
      throw err;
    }
    if (data.demo_otp) {
      showSmsNotificationBanner(data.phone, data.demo_otp, onAutoFill);
    }
    return data;
  }

  async function verifyOtp({ phone, countryCode = "+91", code, purpose = "login", fullName = "" }) {
    const token = localStorage.getItem("aistock_token") || "";
    const headers = { "Content-Type": "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;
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
    dismissSmsBanner();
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
    showSmsNotificationBanner,
    dismissSmsBanner,
  };
})(window);
