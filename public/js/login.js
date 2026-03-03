"use strict";

/* ── If already logged in, skip login page ─────────────────────────────── */
if (sessionStorage.getItem("ats_token")) {
  window.location.replace("/");
}

/* ── DOM refs ────────────────────────────────────────────────────────────── */
const loginForm    = document.getElementById("loginForm");
const emailInput   = document.getElementById("emailInput");
const passwordInput= document.getElementById("passwordInput");
const groqKeyInput = document.getElementById("groqKeyInput");
const loginBtn     = document.getElementById("loginBtn");
const errorMsg     = document.getElementById("errorMsg");
const errorText    = document.getElementById("errorText");
const pwToggle     = document.getElementById("pwToggle");
const groqKeyToggle= document.getElementById("groqKeyToggle");

/* ── Show / hide password ────────────────────────────────────────────────── */
pwToggle.addEventListener("click", () => {
  const isHidden = passwordInput.type === "password";
  passwordInput.type = isHidden ? "text" : "password";
  pwToggle.textContent = isHidden ? "🙈" : "👁";
});

/* ── Show / hide Groq API key ────────────────────────────────────────────── */
groqKeyToggle.addEventListener("click", () => {
  const isHidden = groqKeyInput.type === "password";
  groqKeyInput.type = isHidden ? "text" : "password";
  groqKeyToggle.textContent = isHidden ? "🙈" : "👁";
});

/* ── Helper: show error ──────────────────────────────────────────────────── */
function showError(msg) {
  errorText.textContent = msg;
  errorMsg.classList.add("visible");
}
function hideError() {
  errorMsg.classList.remove("visible");
}

/* ── Form submit ─────────────────────────────────────────────────────────── */
loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const email    = emailInput.value.trim();
  const password = passwordInput.value;
  const groqKey  = groqKeyInput.value.trim();

  if (!email || !password) {
    showError("Please enter both email and password.");
    return;
  }
  if (!groqKey) {
    showError("Please enter your Groq API key.");
    return;
  }

  /* Loading state */
  loginBtn.classList.add("loading");
  loginBtn.disabled = true;

  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    const data = await res.json();

    if (res.ok && data.token) {
      sessionStorage.setItem("ats_token", data.token);
      sessionStorage.setItem("groq_api_key", groqKey);
      window.location.replace("/");
    } else {
      showError(data.detail || "Invalid email or password.");
    }
  } catch {
    showError("Could not reach the server. Please try again.");
  } finally {
    loginBtn.classList.remove("loading");
    loginBtn.disabled = false;
  }
});

/* ── Clear error on typing ───────────────────────────────────────────────── */
emailInput.addEventListener("input", hideError);
passwordInput.addEventListener("input", hideError);
groqKeyInput.addEventListener("input", hideError);
