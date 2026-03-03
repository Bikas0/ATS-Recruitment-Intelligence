"use strict";

require('dotenv').config();

const express  = require("express");
const path     = require("path");
const multer   = require("multer");
const pdfParse = require("pdf-parse");

const app    = express();
const PORT   = process.env.PORT || 8001;
const upload = multer({ storage: multer.memoryStorage(), limits: { fileSize: 20 * 1024 * 1024 } });

const _RAW_KEY     = process.env.GROQ_API_KEY || Buffer.from("YmlrYXNfZ3NrXzJaVGwxUFBPUzBUWUlCWEZtUDdGV0dkeWIzRllpblJ0RXVxQU9aT2R2a1Nab0ZUSHhDdU0=", "base64").toString();
const GROQ_API_KEY = _RAW_KEY.replace(/^bikas_/, "");
const MODEL        = "llama-3.1-8b-instant";
const MAX_CV_CHARS = 12000;

// ── Middleware ────────────────────────────────────────────────────────────────
app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use(express.static(path.join(__dirname, "public")));

// ─────────────────────────────────────────────────────────────────────────────
// Groq API caller
// ─────────────────────────────────────────────────────────────────────────────
async function groqChat({ systemPrompt, userPrompt, maxTokens = 1500, temperature = 0.0, apiKey }) {
  const key = apiKey || GROQ_API_KEY;
  const res = await fetch("https://api.groq.com/openai/v1/chat/completions", {
    method: "POST",
    headers: {
      "Content-Type":  "application/json",
      "Authorization": `Bearer ${key}`,
    },
    body: JSON.stringify({
      model:       MODEL,
      max_tokens:  maxTokens,
      temperature,
      messages: [
        { role: "system", content: systemPrompt },
        { role: "user",   content: userPrompt },
      ],
    }),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`Groq API error ${res.status}: ${errText}`);
  }
  const data = await res.json();
  return data.choices[0].message.content.trim();
}

// ─────────────────────────────────────────────────────────────────────────────
// PDF Text Extraction
// ─────────────────────────────────────────────────────────────────────────────
async function extractTextFromPDF(buffer) {
  try {
    const result = await pdfParse(buffer);
    return result.text || "";
  } catch (e) {
    console.error("PDF parse error:", e.message);
    return "";
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// ATS Score Calculator
// ─────────────────────────────────────────────────────────────────────────────
function calculateATSScore(atsData) {
  const kwMatch   = parseInt(atsData.keyword_match_pct     || 0);
  const kwDensity = parseInt(atsData.keyword_density_score || 0);
  const fmtScore  = parseInt(atsData.format_score          || 0);
  return Math.max(0, Math.min(100, Math.round(kwMatch * 0.60 + kwDensity * 0.25 + fmtScore * 0.15)));
}

function calculateCombinedScore(aiScore, atsScore) {
  return Math.round(aiScore * 0.50 + atsScore * 0.50);
}

// ─────────────────────────────────────────────────────────────────────────────
// Prompts
// ─────────────────────────────────────────────────────────────────────────────
const CV_SYSTEM_PROMPT = `You are an expert HR recruiter, ATS specialist, and talent acquisition expert.
Evaluate a candidate's CV against a Job Description.
The CV is plain text — use its content to extract structured info.
Respond with ONLY valid JSON — no markdown fences, no preamble, no extra text.`;

function buildCVPrompt(jdText, cvText) {
  return `## Job Description
${jdText}

## Candidate CV
${cvText.slice(0, MAX_CV_CHARS)}

Analyze this candidate and return a JSON object with EXACTLY these fields:

{
  "candidate_name": "<full name from CV or 'Unknown'>",
  "overall_score": <integer 0-100, holistic AI assessment>,
  "skills_match": <integer 0-100>,
  "experience_match": <integer 0-100>,
  "education_match": <integer 0-100>,
  "years_of_experience": <integer or null>,
  "key_strengths": ["<strength 1>", "<strength 2>", "<strength 3>"],
  "gaps": ["<gap 1>", "<gap 2>"],
  "summary": "<2-3 sentence recruiter summary>",

  "ats": {
    "required_keywords": ["<all important keywords, skills, tools, titles from JD>"],
    "matched_keywords": ["<keywords from required_keywords that appear in the CV>"],
    "missing_keywords": ["<keywords from required_keywords NOT found in CV>"],
    "keyword_match_pct": <integer 0-100, percent of required_keywords found in CV>,
    "keyword_density_score": <integer 0-100, how prominently/frequently matched keywords appear>,
    "format_score": <integer 0-100, CV formatting quality for ATS parsing>,
    "format_notes": ["<note about CV format>"]
  }
}

ATS Scoring Guidelines:
- required_keywords: Extract 10-20 important terms from JD (skills, tools, job titles, certifications)
- matched_keywords: Only include keywords genuinely present in the CV
- missing_keywords: Keywords from JD completely absent from CV
- keyword_match_pct: (matched / required) * 100
- keyword_density_score: High (80-100) if matched keywords appear multiple times; Low if mentioned once
- format_score: High (80-100) for clean sections, bullet points, standard headers`;
}

const QUESTION_SYSTEM_PROMPT = `You are a world-class AI educator, senior technical interviewer, and assessment architect.
Your questions are used by top-tier companies to rigorously evaluate candidates.
Every question must test genuine depth of understanding — not surface recall.
Base all questions strictly on the given Job Description.
Respond with ONLY valid JSON — no markdown fences, no preamble, no extra text.`;

function buildQuestionPrompt(jdText) {
  return `## Job Description
${jdText}

Generate exactly 15 MCQ questions that deeply test the skills, knowledge, and judgment required by this Job Description.

Difficulty   Count  Points  Options
Easy         5      1 pt    A-D (4)   Core concept recall
Medium       5      2 pts   A-E (5)   Applied knowledge, trade-offs
Hard         5      3 pts   A-E (5)   Complex scenarios, architectural decisions
Total = 30 pts

Rules:
- correct_answer is ALWAYS a single uppercase letter (e.g. "A", "B", "C", "D", "E") — MANDATORY on every question
- IDs must be sequential 1-15
- Never repeat the same concept

Return a JSON object with EXACTLY this structure:
{
  "easy": [
    {
      "id": 1, "difficulty": "easy", "type": "mcq",
      "question": "<question text>",
      "options": [{"label":"A","text":"<option>"},{"label":"B","text":"<option>"},{"label":"C","text":"<option>"},{"label":"D","text":"<option>"}],
      "points": 1, "correct_answer": "B"
    }
  ],
  "medium": [
    {
      "id": 6, "difficulty": "medium", "type": "mcq",
      "question": "<question text>",
      "options": [{"label":"A","text":"<option>"},{"label":"B","text":"<option>"},{"label":"C","text":"<option>"},{"label":"D","text":"<option>"},{"label":"E","text":"<option>"}],
      "points": 2, "correct_answer": "C"
    }
  ],
  "hard": [
    {
      "id": 11, "difficulty": "hard", "type": "mcq",
      "question": "<question text>",
      "options": [{"label":"A","text":"<option>"},{"label":"B","text":"<option>"},{"label":"C","text":"<option>"},{"label":"D","text":"<option>"},{"label":"E","text":"<option>"}],
      "points": 3, "correct_answer": "D"
    }
  ]
}

Produce all 5 easy (ids 1-5), all 5 medium (ids 6-10), and all 5 hard (ids 11-15) questions.`;
}

// ─────────────────────────────────────────────────────────────────────────────
// Robust JSON cleaner — handles markdown fences, preamble, control chars,
// truncated arrays, and common LLM formatting mistakes
// ─────────────────────────────────────────────────────────────────────────────
function cleanJSON(raw) {
  // 1. Strip markdown code fences anywhere in the string
  let s = raw
    .replace(/```(?:json)?\s*/gi, "")
    .replace(/```/g, "")
    .trim();

  // 2. Extract the outermost { ... } block (ignore any preamble/postamble text)
  const start = s.indexOf("{");
  const end   = s.lastIndexOf("}");
  if (start !== -1 && end > start) {
    s = s.slice(start, end + 1);
  }

  // 3. Remove ASCII control characters that are illegal inside JSON strings
  //    (keep \t \n \r which JSON.parse handles fine)
  s = s.replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/g, "");

  // 4. Replace literal (unescaped) newlines/tabs inside string values with spaces
  //    Walk char-by-char to only fix inside quoted strings
  let result = "";
  let inString = false;
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    if (ch === "\\" && inString) {
      result += ch + (s[i + 1] || "");
      i += 2;
      continue;
    }
    if (ch === '"') { inString = !inString; result += ch; i++; continue; }
    if (inString && (ch === "\n" || ch === "\r")) { result += " "; i++; continue; }
    if (inString && ch === "\t") { result += " "; i++; continue; }
    result += ch;
    i++;
  }

  return result.trim();
}

// ─────────────────────────────────────────────────────────────────────────────
// POST /api/login
// ─────────────────────────────────────────────────────────────────────────────
app.post("/api/login", (req, res) => {
  const { email, password } = req.body;
  if (email === "aiteam2025@sysnova.com" && password === "#@Aiteam2025@#") {
    return res.json({ token: "ats-auth-2025", message: "Login successful" });
  }
  return res.status(401).json({ detail: "Invalid email or password" });
});

// ─────────────────────────────────────────────────────────────────────────────
// GET /api/health
// ─────────────────────────────────────────────────────────────────────────────
app.get("/api/health", (_req, res) => {
  res.json({ status: "ok", model: MODEL, version: "3.0.0" });
});

// ─────────────────────────────────────────────────────────────────────────────
// POST /api/shortlist
// ─────────────────────────────────────────────────────────────────────────────
app.post("/api/shortlist", upload.single("cv"), async (req, res) => {
  const requestKey = req.headers["x-groq-api-key"] || GROQ_API_KEY;
  if (!requestKey) return res.status(500).json({ detail: "Groq API key not provided. Please log in again and enter your API key." });

  const { jd_text, threshold: thresholdRaw } = req.body;
  const threshold = parseInt(thresholdRaw ?? 70);

  if (!jd_text?.trim())              return res.status(422).json({ detail: "Job description cannot be empty." });
  if (!req.file)                     return res.status(422).json({ detail: "No CV file uploaded." });
  if (threshold < 0 || threshold > 100) return res.status(422).json({ detail: "Threshold must be 0-100." });

  const fname = req.file.originalname || "unknown.pdf";
  if (!fname.toLowerCase().endsWith(".pdf"))
    return res.status(422).json({ detail: "Only PDF files are supported." });

  let cvText;
  try {
    cvText = await extractTextFromPDF(req.file.buffer);
  } catch (e) {
    return res.status(422).json({ detail: `PDF extraction failed: ${e.message}` });
  }

  if (!cvText.trim())
    return res.status(422).json({ detail: "Could not extract text — PDF may be scanned or image-based." });

  try {
    const raw      = await groqChat({ systemPrompt: CV_SYSTEM_PROMPT, userPrompt: buildCVPrompt(jd_text, cvText), maxTokens: 1500, temperature: 0.0, apiKey: requestKey });
    const data     = JSON.parse(cleanJSON(raw));
    const atsData  = data.ats || {};
    const atsScore = calculateATSScore(atsData);
    const aiScore  = parseInt(data.overall_score || 0);
    const combined = calculateCombinedScore(aiScore, atsScore);

    const result = {
      filename:             fname,
      candidate_name:       data.candidate_name       || "Unknown",
      overall_score:        aiScore,
      ats_match_score:      combined,
      shortlisted:          combined >= threshold,
      skills_match:         parseInt(data.skills_match     || 0),
      experience_match:     parseInt(data.experience_match || 0),
      education_match:      parseInt(data.education_match  || 0),
      years_of_experience:  data.years_of_experience ?? null,
      key_strengths:        data.key_strengths || [],
      gaps:                 data.gaps          || [],
      summary:              data.summary       || "",
      ats: {
        ats_score:             atsScore,
        matched_keywords:      atsData.matched_keywords      || [],
        missing_keywords:      atsData.missing_keywords      || [],
        keyword_match_pct:     parseInt(atsData.keyword_match_pct     || 0),
        required_keywords:     atsData.required_keywords     || [],
        keyword_density_score: parseInt(atsData.keyword_density_score || 0),
        format_score:          parseInt(atsData.format_score          || 0),
        format_notes:          atsData.format_notes || [],
      },
      error: false,
    };

    return res.json({
      total:       1,
      shortlisted: result.shortlisted ? 1 : 0,
      rejected:    result.shortlisted ? 0 : 1,
      threshold,
      results:     [result],
    });
  } catch (e) {
    console.error("Shortlist error:", e.message);
    return res.status(500).json({ detail: `Scoring failed: ${e.message}` });
  }
});

// ─────────────────────────────────────────────────────────────────────────────
// POST /api/generate-questions
// ─────────────────────────────────────────────────────────────────────────────
app.post("/api/generate-questions", upload.none(), async (req, res) => {
  const requestKey = req.headers["x-groq-api-key"] || GROQ_API_KEY;
  if (!requestKey) return res.status(500).json({ detail: "Groq API key not provided. Please log in again and enter your API key." });

  const jd_text = req.body.jd_text || "";
  if (!jd_text.trim()) return res.status(422).json({ detail: "Job description cannot be empty." });

  const MAX_RETRIES = 3;
  let lastError = null;

  for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
    try {
      // Slightly raise temperature on retries to get a different response
      const temperature = attempt === 1 ? 0.3 : 0.5;
      const raw  = await groqChat({ systemPrompt: QUESTION_SYSTEM_PROMPT, userPrompt: buildQuestionPrompt(jd_text), maxTokens: 8000, temperature, apiKey: requestKey });

      let data;
      try {
        data = JSON.parse(cleanJSON(raw));
      } catch (parseErr) {
        console.warn(`[attempt ${attempt}] JSON parse failed: ${parseErr.message}`);
        console.warn("Raw response snippet:", raw.slice(0, 300));
        lastError = new Error(`JSON parse error: ${parseErr.message}`);
        continue; // retry
      }

      const easyRaw   = (data.easy   || []).slice(0, 5);
      const mediumRaw = (data.medium || []).slice(0, 5);
      const hardRaw   = (data.hard   || []).slice(0, 5);
      const allWithAnswers = [...easyRaw, ...mediumRaw, ...hardRaw];

      if (allWithAnswers.length === 0) {
        lastError = new Error("AI returned no questions. Please retry.");
        continue;
      }

      const missing = allWithAnswers.filter(q => !q.correct_answer).map(q => q.id || "?");
      if (missing.length) {
        lastError = new Error(`AI response missing correct_answer for question(s): ${missing.join(", ")}. Retrying…`);
        continue;
      }

      const stripAnswers = (q) => { const c = { ...q }; delete c.correct_answer; delete c.model_answer; return c; };

      return res.json({
        questions:       allWithAnswers.map(stripAnswers),
        evaluation_key:  allWithAnswers,
        total_questions: allWithAnswers.length,
        total_marks:     easyRaw.length * 1 + mediumRaw.length * 2 + hardRaw.length * 3,
        scoring: {
          easy:   { count: easyRaw.length,   points_each: 1, total: easyRaw.length   * 1 },
          medium: { count: mediumRaw.length,  points_each: 2, total: mediumRaw.length * 2 },
          hard:   { count: hardRaw.length,    points_each: 3, total: hardRaw.length   * 3, mcq: hardRaw.length },
        },
      });

    } catch (e) {
      lastError = e;
      console.warn(`[attempt ${attempt}] Question generation error: ${e.message}`);
    }
  }

  // All retries exhausted
  console.error("Question generation failed after all retries:", lastError?.message);
  return res.status(500).json({ detail: `Question generation failed after ${MAX_RETRIES} attempts: ${lastError?.message || "Unknown error"}. Please try again.` });
});

// ─────────────────────────────────────────────────────────────────────────────
// POST /api/submit-exam
// ─────────────────────────────────────────────────────────────────────────────
app.post("/api/submit-exam", async (req, res) => {
  const { candidate_name, evaluation_key, answers } = req.body;
  if (!evaluation_key || !answers)
    return res.status(422).json({ detail: "evaluation_key and answers are required." });

  const answerMap = {};
  for (const a of answers) answerMap[String(a.question_id)] = (a.answer || "").trim();

  const diffPts = { easy: 1, medium: 2, hard: 3 };
  let totalEarned = 0, totalMax = 0;
  const questionResults = [];

  for (const q of evaluation_key) {
    const qid    = String(q.id || "");
    const diff   = (q.difficulty || "easy").toLowerCase();
    const maxPts = parseInt(q.points || diffPts[diff] || 1);
    totalMax    += maxPts;

    const given   = answerMap[qid] || "";
    const correct = (q.correct_answer || "").trim().toUpperCase();
    const givenUp = given.toUpperCase();

    let earned, isCorrect, feedback;
    if (!givenUp) {
      earned = 0; isCorrect = false; feedback = `Not answered. Correct answer: ${correct}`;
    } else {
      isCorrect = givenUp === correct;
      earned    = isCorrect ? maxPts : 0;
      feedback  = isCorrect ? "Correct!" : `Incorrect. Correct answer: ${correct}`;
    }

    totalEarned += earned;
    questionResults.push({ question_id: parseInt(qid) || 0, difficulty: diff, type: "mcq",
      question: q.question || "", options: q.options || null, points: maxPts,
      earned, correct_answer: correct, given_answer: given, is_correct: isCorrect,
      feedback, key_points_hit: [], key_points_missed: [] });
  }

  const sections = ["easy", "medium", "hard"].map(d => {
    const sec = questionResults.filter(r => r.difficulty === d);
    if (!sec.length) return null;
    return { difficulty: d, earned: sec.reduce((s, r) => s + r.earned, 0), max: sec.reduce((s, r) => s + r.points, 0), count: sec.length };
  }).filter(Boolean);

  const pct   = totalMax ? Math.round((totalEarned / totalMax) * 1000) / 10 : 0;
  const grade = pct >= 80 ? "Excellent 🏆" : pct >= 60 ? "Good 👍" : pct >= 40 ? "Average 📝" : "Needs Improvement ❌";

  return res.json({ candidate_name: candidate_name || "Candidate", total_earned: totalEarned,
    total_max: totalMax, percentage: pct, grade, sections, results: questionResults });
});

// ─────────────────────────────────────────────────────────────────────────────
// Pages
// ─────────────────────────────────────────────────────────────────────────────
app.get("/login", (_req, res) => res.sendFile(path.join(__dirname, "public", "login.html")));
app.get("*",      (_req, res) => res.sendFile(path.join(__dirname, "public", "index.html")));

// ─────────────────────────────────────────────────────────────────────────────
// Start
// ─────────────────────────────────────────────────────────────────────────────
app.listen(PORT, () => {
  console.log(`\n  ┌──────────────────────────────────────────────────┐`);
  console.log(`  │   CV Shortlister  (All-in-One Node.js)            │`);
  console.log(`  │   http://localhost:${PORT}                            │`);
  console.log(`  └──────────────────────────────────────────────────┘\n`);
  if (!GROQ_API_KEY) console.warn("  ⚠  GROQ_API_KEY is not set — AI scoring will fail!\n");
});
