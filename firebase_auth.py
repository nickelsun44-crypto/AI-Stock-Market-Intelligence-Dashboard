"""
Firebase Phone Number (OTP) Authentication for Streamlit
======================================================
Provides phone-number sign-in using Firebase Web SDK (RecaptchaVerifier +
signInWithPhoneNumber) inside a Streamlit HTML component, paired with
server-side ID token verification via firebase-admin.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import firebase_admin
from firebase_admin import auth as firebase_auth_admin, credentials
import streamlit as st
import streamlit.components.v1 as components

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "firebase_config.json"
SERVICE_ACCOUNT_FILE = BASE_DIR / "serviceAccountKey.json"

REQUIRED_KEYS = ("apiKey", "authDomain", "projectId", "appId")


def get_firebase_config() -> dict[str, str]:
    """Loads Firebase Web config from st.secrets, env vars, or firebase_config.json."""
    # 1. Streamlit secrets
    try:
        if "firebase" in st.secrets:
            sec = dict(st.secrets["firebase"])
            if sec.get("apiKey") and not str(sec.get("apiKey")).startswith("YOUR_"):
                return {k: str(v) for k, v in sec.items()}
    except Exception:
        pass

    # 2. Environment variables
    env_cfg = {
        "apiKey": os.getenv("FIREBASE_API_KEY", ""),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", ""),
        "projectId": os.getenv("FIREBASE_PROJECT_ID", ""),
        "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET", ""),
        "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID", ""),
        "appId": os.getenv("FIREBASE_APP_ID", ""),
    }
    if env_cfg["apiKey"] and env_cfg["projectId"]:
        return env_cfg

    # 3. Local firebase_config.json
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if data.get("apiKey") and not str(data.get("apiKey")).startswith("YOUR_"):
                return {k: str(v) for k, v in data.items()}
        except Exception:
            pass

    return {}


def is_firebase_configured(config: dict[str, str]) -> bool:
    return all(bool(config.get(k)) for k in REQUIRED_KEYS)


def _ensure_admin_initialized(project_id: str) -> None:
    if firebase_admin._apps:
        return
    sa_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", str(SERVICE_ACCOUNT_FILE))
    if sa_path and os.path.exists(sa_path):
        cred = credentials.Certificate(sa_path)
        firebase_admin.initialize_app(cred)
    elif project_id:
        firebase_admin.initialize_app(options={"projectId": project_id})


def verify_firebase_token(id_token: str, config: dict[str, str]) -> dict[str, Any]:
    """Verifies a Firebase ID token and returns the decoded user claims."""
    project_id = config.get("projectId", "")
    _ensure_admin_initialized(project_id)
    return firebase_auth_admin.verify_id_token(id_token.strip())


def _build_phone_auth_html(config: dict[str, str]) -> str:
    config_json = json.dumps(config)
    return f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <style>
    * {{ box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    body {{ margin: 0; background: transparent; color: #F8FAFC; }}
    .card {{
      background: linear-gradient(145deg, #111827, #0F172A);
      border: 1px solid #1E293B;
      border-radius: 14px;
      padding: 22px;
      max-width: 460px;
      margin: 0 auto;
    }}
    label {{ display: block; font-size: 13px; color: #CBD5E1; margin-bottom: 6px; }}
    input {{
      width: 100%; padding: 10px 12px; border-radius: 8px;
      border: 1px solid #334155; background: #0B1120; color: #F8FAFC;
      font-size: 15px; outline: none; margin-bottom: 10px;
    }}
    input:focus {{ border-color: #38BDF8; }}
    .hint {{ font-size: 12px; color: #94A3B8; margin: -4px 0 12px; }}
    .btn {{
      width: 100%; padding: 10px 14px; border: none; border-radius: 8px;
      background: #2563EB; color: #fff; font-weight: 600; font-size: 14px;
      cursor: pointer; margin-top: 6px;
    }}
    .btn:hover {{ background: #1D4ED8; }}
    .btn.secondary {{ background: #1E293B; color: #E2E8F0; border: 1px solid #334155; }}
    .btn:disabled {{ opacity: 0.6; cursor: not-allowed; }}
    .hidden {{ display: none; }}
    .status {{ margin-top: 12px; font-size: 13px; color: #7DD3FC; min-height: 18px; word-break: break-word; }}
    .status.error {{ color: #FCA5A5; }}
    .token-box {{
      width: 100%; height: 74px; margin-top: 8px; padding: 8px;
      border-radius: 8px; border: 1px solid #334155; background: #020617;
      color: #34D399; font-family: monospace; font-size: 11px; resize: none;
    }}
    #recaptcha-container {{ margin: 8px 0 10px; }}
  </style>
</head>
<body>
  <div class="card">
    <div id="phone-step">
      <label for="phone">Phone Number (with country code)</label>
      <input id="phone" type="tel" placeholder="+919876543210" />
      <div class="hint">Example: +919876543210 (India) or +16505551234 (US)</div>
      <div id="recaptcha-container"></div>
      <button id="send-btn" class="btn" type="button">Send OTP</button>
    </div>

    <div id="otp-step" class="hidden">
      <label for="otp">Enter 6-digit OTP</label>
      <input id="otp" type="text" inputmode="numeric" maxlength="6" placeholder="123456" />
      <button id="verify-btn" class="btn" type="button">Verify OTP</button>
      <button id="back-btn" class="btn secondary" type="button">Change Phone Number</button>
    </div>

    <div id="token-step" class="hidden">
      <label>Phone Verified! Copy this token &amp; paste below to unlock:</label>
      <textarea id="token-output" class="token-box" readonly></textarea>
      <button id="copy-btn" class="btn" type="button">Copy Token</button>
    </div>

    <div id="status" class="status"></div>
  </div>

  <script type="module">
    import {{ initializeApp }} from "https://www.gstatic.com/firebasejs/11.4.0/firebase-app.js";
    import {{
      getAuth,
      RecaptchaVerifier,
      signInWithPhoneNumber,
    }} from "https://www.gstatic.com/firebasejs/11.4.0/firebase-auth.js";

    const firebaseConfig = {config_json};
    const app = initializeApp(firebaseConfig);
    const auth = getAuth(app);
    auth.useDeviceLanguage();

    const phoneStep = document.getElementById("phone-step");
    const otpStep = document.getElementById("otp-step");
    const tokenStep = document.getElementById("token-step");
    const phoneInput = document.getElementById("phone");
    const otpInput = document.getElementById("otp");
    const sendBtn = document.getElementById("send-btn");
    const verifyBtn = document.getElementById("verify-btn");
    const backBtn = document.getElementById("back-btn");
    const tokenOutput = document.getElementById("token-output");
    const copyBtn = document.getElementById("copy-btn");
    const statusEl = document.getElementById("status");

    let verifier = null;
    let confirmation = null;

    function setStatus(msg, isErr = false) {{
      statusEl.textContent = msg;
      statusEl.classList.toggle("error", isErr);
    }}

    function getVerifier() {{
      if (!verifier) {{
        verifier = new RecaptchaVerifier(auth, "recaptcha-container", {{
          size: "normal",
          callback: () => setStatus("reCAPTCHA verified. Sending OTP..."),
          "expired-callback": () => setStatus("reCAPTCHA expired. Please solve again.", true),
        }});
      }}
      return verifier;
    }}

    sendBtn.addEventListener("click", async () => {{
      const phone = phoneInput.value.trim();
      if (!phone.startsWith("+") || phone.length < 8) {{
        setStatus("Enter a valid phone number with country code (e.g. +919876543210).", true);
        return;
      }}
      sendBtn.disabled = true;
      setStatus("Completing reCAPTCHA and sending OTP...");
      try {{
        confirmation = await signInWithPhoneNumber(auth, phone, getVerifier());
        phoneStep.classList.add("hidden");
        otpStep.classList.remove("hidden");
        setStatus("OTP sent to " + phone);
        otpInput.focus();
      }} catch (err) {{
        setStatus("Error: " + err.message, true);
        if (verifier) {{
          verifier.clear();
          verifier = null;
        }}
      }} finally {{
        sendBtn.disabled = false;
      }}
    }});

    verifyBtn.addEventListener("click", async () => {{
      const code = otpInput.value.trim();
      if (code.length < 6 || !confirmation) {{
        setStatus("Enter the 6-digit OTP.", true);
        return;
      }}
      verifyBtn.disabled = true;
      setStatus("Verifying OTP...");
      try {{
        const cred = await confirmation.confirm(code);
        const idToken = await cred.user.getIdToken();
        otpStep.classList.add("hidden");
        tokenStep.classList.remove("hidden");
        tokenOutput.value = idToken;
        setStatus("Verified! Copy the token above and paste it into 'Verification Token' below.");
        try {{
          await navigator.clipboard.writeText(idToken);
          setStatus("Verified & token copied to clipboard! Paste it below and click Unlock Dashboard.");
        }} catch (_) {{}}
      }} catch (err) {{
        setStatus("Invalid OTP: " + err.message, true);
      }} finally {{
        verifyBtn.disabled = false;
      }}
    }});

    backBtn.addEventListener("click", () => {{
      otpStep.classList.add("hidden");
      phoneStep.classList.remove("hidden");
      otpInput.value = "";
      setStatus("");
    }});

    copyBtn.addEventListener("click", async () => {{
      tokenOutput.select();
      try {{
        await navigator.clipboard.writeText(tokenOutput.value);
        setStatus("Token copied! Paste it below and click Unlock Dashboard.");
      }} catch (_) {{
        document.execCommand("copy");
        setStatus("Token selected/copied! Paste it below.");
      }}
    }});
  </script>
</body>
</html>
"""


def render_firebase_phone_login() -> bool:
    """
    Renders the Firebase Phone OTP login gate if user is not authenticated.
    Returns True if authenticated, False otherwise.
    """
    if st.session_state.get("firebase_user"):
        return True

    config = get_firebase_config()
    if not is_firebase_configured(config):
        st.markdown(
            """
            <div style="max-width:680px;margin:2rem auto;padding:1.5rem;border-radius:12px;
                        background:#111827;border:1px solid #1E293B;">
                <h2>🔐 Firebase Phone Login Setup Required</h2>
                <p style="color:#CBD5E1;">
                    To enable Phone Number (OTP) login, add your Firebase Web App config using one of:
                </p>
                <ol style="color:#94A3B8;line-height:1.7;">
                    <li>Create <code>firebase_config.json</code> from <code>firebase_config.example.json</code>, or</li>
                    <li>Set <code>FIREBASE_API_KEY</code>, <code>FIREBASE_AUTH_DOMAIN</code>, <code>FIREBASE_PROJECT_ID</code>, and <code>FIREBASE_APP_ID</code> in <code>.env</code>, or</li>
                    <li>Add a <code>[firebase]</code> section in Streamlit Cloud <code>Secrets</code>.</li>
                </ol>
                <p style="color:#94A3B8;">
                    Also enable <b>Phone</b> under <b>Firebase Console → Authentication → Sign-in method</b>
                    and add <code>localhost</code> / your deployed domain to <b>Authorized domains</b>.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return False

    st.markdown(
        "<h2 style='text-align:center;'>📈 AI Stock Market Intelligence</h2>"
        "<p style='text-align:center;color:#94A3B8;'>Sign in with your Phone Number (Firebase OTP)</p>",
        unsafe_allow_html=True,
    )

    # Check if a token was passed via query params
    qp_token = st.query_params.get("fb_token")
    if qp_token:
        try:
            decoded = verify_firebase_token(qp_token, config)
            st.session_state["firebase_user"] = {
                "uid": decoded.get("uid"),
                "phone_number": decoded.get("phone_number", "Verified User"),
            }
            st.query_params.clear()
            st.rerun()
        except Exception as exc:
            st.error(f"Token verification failed: {exc}")

    components.html(_build_phone_auth_html(config), height=410, scrolling=False)

    col_left, col_mid, col_right = st.columns([1, 2, 1])
    with col_mid:
        with st.form("firebase_token_unlock"):
            token_input = st.text_input(
                "Verification Token",
                type="password",
                placeholder="Paste the verified Firebase token from above",
            )
            submitted = st.form_submit_button("Unlock Dashboard", type="primary", use_container_width=True)
            if submitted:
                if not token_input.strip():
                    st.warning("Please complete the Phone OTP step above and paste the token.")
                else:
                    try:
                        decoded = verify_firebase_token(token_input, config)
                        st.session_state["firebase_user"] = {
                            "uid": decoded.get("uid"),
                            "phone_number": decoded.get("phone_number", "Verified User"),
                        }
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Invalid or expired token: {exc}")

    return False


def render_sidebar_user_badge() -> None:
    """Renders the authenticated phone number and Sign Out button in the sidebar."""
    user = st.session_state.get("firebase_user")
    if not user:
        return
    phone = user.get("phone_number") or user.get("uid")
    st.markdown(f"📱 **Signed in:** `{phone}`")
    if st.button("Sign Out", use_container_width=True):
        st.session_state.pop("firebase_user", None)
        st.rerun()
    st.divider()
