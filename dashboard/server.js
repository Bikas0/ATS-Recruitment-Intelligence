"use strict";

const express = require("express");
const path    = require("path");
const http    = require("http");

const app  = express();
const PORT = process.env.PORT || 8001;
const API  = process.env.API_URL || "http://localhost:8000";

// ── Body parsing ─────────────────────────────────────────────────────────────
app.use(express.json());

// ── Static files ─────────────────────────────────────────────────────────────
app.use(express.static(path.join(__dirname, "public")));

// ── Lightweight proxy: /api/* → FastAPI ──────────────────────────────────────
// Health check proxied via GET; login proxied via POST.
// Heavy multipart POST calls go directly from browser to FastAPI (CORS open).
app.post("/api/login", (req, res) => {
  const body = JSON.stringify(req.body);
  const parsed = new URL("/login", API);
  const options = {
    hostname: parsed.hostname,
    port:     parsed.port || 8000,
    path:     parsed.pathname,
    method:   "POST",
    headers: {
      "Content-Type":   "application/json",
      "Content-Length": Buffer.byteLength(body),
    },
  };
  const apiReq = http.request(options, (apiRes) => {
    let data = "";
    apiRes.on("data", (chunk) => (data += chunk));
    apiRes.on("end", () => {
      res.status(apiRes.statusCode).set("Content-Type", "application/json").send(data);
    });
  });
  apiReq.on("error", () => res.status(503).json({ detail: "API unreachable" }));
  apiReq.write(body);
  apiReq.end();
});

app.get("/api/health", (req, res) => {
  const url = new URL("/health", API);
  http.get(url.toString(), (apiRes) => {
    let body = "";
    apiRes.on("data", (chunk) => (body += chunk));
    apiRes.on("end", () => {
      res.status(apiRes.statusCode).set("Content-Type", "application/json").send(body);
    });
  }).on("error", () => {
    res.status(503).json({ status: "unreachable" });
  });
});

// ── Inject API base URL into the frontend ────────────────────────────────────
app.get("/config.js", (_req, res) => {
  res.set("Content-Type", "application/javascript");
  res.send(`window.API_BASE = "${API}";`);
});

// ── Login page ───────────────────────────────────────────────────────────────
app.get("/login", (_req, res) => {
  res.sendFile(path.join(__dirname, "public", "login.html"));
});

// ── SPA fallback ─────────────────────────────────────────────────────────────
app.get("*", (_req, res) => {
  res.sendFile(path.join(__dirname, "public", "index.html"));
});

app.listen(PORT, () => {
  console.log(`\n  ┌──────────────────────────────────────────────────┐`);
  console.log(`  │   CV Shortlister Dashboard                        │`);
  console.log(`  │   Dashboard  →  http://localhost:${PORT}              │`);
  console.log(`  │   FastAPI    →  ${API}          │`);
  console.log(`  └──────────────────────────────────────────────────┘\n`);
});
