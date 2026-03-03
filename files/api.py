"""
CV Shortlisting API — FastAPI Backend with ATS Match Scoring
=============================================================
Endpoints:
  POST /login              — Authenticate with email + password, returns session token
  POST /shortlist          — Upload JD text + CV PDFs, returns scored + ATS results
  POST /generate-questions — Generate a 15-question, 30-mark interview paper from a JD
  POST /submit-exam        — Grade a completed MCQ exam submission
  GET  /health             — Health check

Run with:
    uvicorn api:app --reload --port 8000
"""

import os
import re
import json
import time
import tempfile
import textwrap
from pathlib import Path
from typing import Annotated, List, Optional

import pymupdf4llm
from groq import Groq
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────
# App Setup
# ─────────────────────────────────────────────
app = FastAPI(
    title="CV Shortlisting API",
    description="AI-powered CV screening with ATS match scoring",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────
MODEL        = "llama-3.1-8b-instant"
MAX_CV_CHARS = 12000
BATCH_DELAY  = 0.3


# ─────────────────────────────────────────────
# Response Models
# ─────────────────────────────────────────────
class ATSScore(BaseModel):
    ats_score:             int           # 0-100 keyword-based match
    matched_keywords:      List[str]     # Keywords found in CV
    missing_keywords:      List[str]     # Keywords missing from CV
    keyword_match_pct:     int           # % of JD keywords found
    required_keywords:     List[str]     # All keywords extracted from JD
    keyword_density_score: int           # How often matched keywords appear
    format_score:          int           # CV formatting quality score
    format_notes:          List[str]     # Formatting observations


class CandidateResult(BaseModel):
    filename:             str
    candidate_name:       str
    overall_score:        int            # AI holistic score
    ats_match_score:      int            # Combined ATS score
    shortlisted:          bool
    skills_match:         int
    experience_match:     int
    education_match:      int
    years_of_experience:  Optional[int]
    key_strengths:        List[str]
    gaps:                 List[str]
    summary:              str
    ats:                  ATSScore
    error:                bool = False


class ShortlistResponse(BaseModel):
    total:        int
    shortlisted:  int
    rejected:     int
    threshold:    int
    results:      List[CandidateResult]


# ── Question Generation Models ────────────────────────────────────────────────

class MCQOption(BaseModel):
    label: str   # "A" | "B" | "C" | "D"
    text:  str


class MCQQuestion(BaseModel):
    id:             int
    difficulty:     str        # "easy" | "medium" | "hard"
    type:           str = "mcq"
    question:       str
    options:        List[MCQOption]
    points:         int
    correct_answer: Optional[str] = None   # filled only in evaluation_key


class ScoringBreakdown(BaseModel):
    easy:   dict   # {"count": 5, "points_each": 1, "total": 5}
    medium: dict   # {"count": 5, "points_each": 2, "total": 10}
    hard:   dict   # {"count": 5, "points_each": 3, "total": 15, "mcq": 5}


class QuestionResponse(BaseModel):
    questions:       List[dict]   # candidate view — correct_answer/model_answer omitted
    evaluation_key:  List[dict]   # full data including all answers
    total_questions: int
    total_marks:     int
    scoring:         ScoringBreakdown


class ExamAnswerItem(BaseModel):
    question_id:       int
    answer:            str        # MCQ answer: single letter e.g. "A"


class ExamSubmission(BaseModel):
    candidate_name:    str
    evaluation_key:    List[dict]           # full questions incl. correct_answer / model_answer
    answers:           List[ExamAnswerItem]


class ExamQuestionResult(BaseModel):
    question_id:       int
    difficulty:        str
    type:              str             # "mcq"
    question:          str
    options:           Optional[List[dict]] = None   # MCQ options (for display)
    points:            int
    earned:            float
    correct_answer:    Optional[str] = None
    given_answer:      str
    is_correct:        Optional[bool] = None
    feedback:          str
    key_points_hit:    List[str] = []
    key_points_missed: List[str] = []


class SectionSummary(BaseModel):
    difficulty:  str
    earned:      float
    max:         int
    count:       int


class ExamSubmitResponse(BaseModel):
    candidate_name: str
    total_earned:   float
    total_max:      int
    percentage:     float
    grade:          str
    sections:       List[SectionSummary]
    results:        List[ExamQuestionResult]


# ─────────────────────────────────────────────
# PDF Extraction
# ─────────────────────────────────────────────
def extract_text_from_pdf_bytes(pdf_bytes: bytes, filename: str) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name
    try:
        return pymupdf4llm.to_markdown(tmp_path)
    except Exception as e:
        print(f"  ⚠  Extraction error for {filename}: {e}")
        return ""
    finally:
        Path(tmp_path).unlink(missing_ok=True)


# ─────────────────────────────────────────────
# Groq AI Scoring Prompt
# ─────────────────────────────────────────────
SYSTEM_PROMPT = textwrap.dedent("""
    You are an expert HR recruiter, ATS specialist, and talent acquisition expert.
    Evaluate a candidate's CV against a Job Description.
    The CV is in Markdown format — use headings and sections to extract structured info.
    Respond with ONLY valid JSON — no markdown fences, no preamble, no extra text.
""")


def build_prompt(jd_text: str, cv_text: str) -> str:
    return textwrap.dedent(f"""
        ## Job Description
        {jd_text}

        ## Candidate CV (Markdown)
        {cv_text[:MAX_CV_CHARS]}

        Analyze this candidate and return a JSON object with EXACTLY these fields:

        {{
          "candidate_name": "<full name from CV or 'Unknown'>",
          "overall_score": <integer 0-100, holistic AI assessment>,
          "skills_match": <integer 0-100>,
          "experience_match": <integer 0-100>,
          "education_match": <integer 0-100>,
          "years_of_experience": <integer or null>,
          "key_strengths": ["<strength 1>", "<strength 2>", "<strength 3>"],
          "gaps": ["<gap 1>", "<gap 2>"],
          "summary": "<2-3 sentence recruiter summary>",

          "ats": {{
            "required_keywords": ["<all important keywords, skills, tools, titles from JD>"],
            "matched_keywords": ["<keywords from required_keywords that appear in the CV>"],
            "missing_keywords": ["<keywords from required_keywords NOT found in CV>"],
            "keyword_match_pct": <integer 0-100, percent of required_keywords found in CV>,
            "keyword_density_score": <integer 0-100, how prominently/frequently matched keywords appear>,
            "format_score": <integer 0-100, CV formatting quality for ATS parsing>,
            "format_notes": ["<note about CV format, e.g. 'Good section headers', 'Missing contact info', 'Uses tables which ATS may struggle with'>"]
          }}
        }}

        ATS Scoring Guidelines:
        - required_keywords: Extract 10-20 important terms from JD (skills, tools, job titles, certifications, methodologies)
        - matched_keywords: Only include keywords genuinely present in the CV
        - missing_keywords: Keywords from JD completely absent from CV
        - keyword_match_pct: (len(matched_keywords) / len(required_keywords)) * 100
        - keyword_density_score: High (80-100) if matched keywords appear multiple times in context; Low if mentioned only once
        - format_score: High (80-100) for clean sections, bullet points, standard headers; Low for tables, images, complex layouts
        - ats_score is calculated server-side from keyword_match_pct and keyword_density_score
    """)


# ─────────────────────────────────────────────
# ATS Score Calculator
# ─────────────────────────────────────────────
def calculate_ats_score(ats_data: dict) -> int:
    """
    Weighted ATS score combining:
    - 60% keyword match percentage
    - 25% keyword density (frequency/prominence)
    - 15% CV format quality
    """
    kw_match   = int(ats_data.get("keyword_match_pct", 0))
    kw_density = int(ats_data.get("keyword_density_score", 0))
    fmt_score  = int(ats_data.get("format_score", 0))

    ats_score = int(
        (kw_match   * 0.60) +
        (kw_density * 0.25) +
        (fmt_score  * 0.15)
    )
    return max(0, min(100, ats_score))


def calculate_combined_score(overall_score: int, ats_score: int) -> int:
    """
    Final shortlist score: 50% AI holistic + 50% ATS keyword match
    """
    return int((overall_score * 0.50) + (ats_score * 0.50))


# ─────────────────────────────────────────────
# Score One CV
# ─────────────────────────────────────────────
def score_one_cv(
    client: Groq,
    jd_text: str,
    cv_text: str,
    filename: str,
    threshold: int,
) -> CandidateResult:
    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=1500,
            temperature=0.0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": build_prompt(jd_text, cv_text)},
            ],
        )
        raw = response.choices[0].message.content.strip()
        raw = re.sub(r"^```(?:json)?\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
        data = json.loads(raw)

        ats_data  = data.get("ats", {})
        ats_score = calculate_ats_score(ats_data)
        ai_score  = int(data.get("overall_score", 0))
        combined  = calculate_combined_score(ai_score, ats_score)

        ats = ATSScore(
            ats_score=ats_score,
            matched_keywords=ats_data.get("matched_keywords", []),
            missing_keywords=ats_data.get("missing_keywords", []),
            keyword_match_pct=int(ats_data.get("keyword_match_pct", 0)),
            required_keywords=ats_data.get("required_keywords", []),
            keyword_density_score=int(ats_data.get("keyword_density_score", 0)),
            format_score=int(ats_data.get("format_score", 0)),
            format_notes=ats_data.get("format_notes", []),
        )

        return CandidateResult(
            filename=filename,
            candidate_name=data.get("candidate_name", "Unknown"),
            overall_score=ai_score,
            ats_match_score=combined,
            shortlisted=combined >= threshold,
            skills_match=int(data.get("skills_match", 0)),
            experience_match=int(data.get("experience_match", 0)),
            education_match=int(data.get("education_match", 0)),
            years_of_experience=data.get("years_of_experience"),
            key_strengths=data.get("key_strengths", []),
            gaps=data.get("gaps", []),
            summary=data.get("summary", ""),
            ats=ats,
            error=False,
        )

    except Exception as e:
        print(f"  ⚠  Error scoring {filename}: {e}")
        return _error_record(filename, str(e))


def _error_record(filename: str, reason: str) -> CandidateResult:
    return CandidateResult(
        filename=filename,
        candidate_name="Error",
        overall_score=0,
        ats_match_score=0,
        shortlisted=False,
        skills_match=0,
        experience_match=0,
        education_match=0,
        years_of_experience=None,
        key_strengths=[],
        gaps=[reason],
        summary=f"Processing failed: {reason}",
        ats=ATSScore(
            ats_score=0,
            matched_keywords=[],
            missing_keywords=[],
            keyword_match_pct=0,
            required_keywords=[],
            keyword_density_score=0,
            format_score=0,
            format_notes=[reason],
        ),
        error=True,
    )


# ─────────────────────────────────────────────
# Auth Models
# ─────────────────────────────────────────────
class LoginRequest(BaseModel):
    email:    str
    password: str


# ─────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────
@app.post("/login")
def login(req: LoginRequest):
    if req.email == "aiteam2025@sysnova.com" and req.password == "#@Aiteam2025@#":
        return {"token": "ats-auth-2025", "message": "Login successful"}
    raise HTTPException(status_code=401, detail="Invalid email or password")


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL, "version": "2.0.0"}


@app.post("/shortlist", response_model=ShortlistResponse)
async def shortlist_cvs(
    jd_text:   Annotated[str,        Form(description="Job description text")],
    cv:        Annotated[UploadFile, File(description="Upload a single CV PDF file")],
    threshold: Annotated[int,        Form(description="Min combined ATS score to shortlist (0-100)")] = 70,
):
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="GROQ_API_KEY not set in environment.")
    if not jd_text.strip():
        raise HTTPException(status_code=422, detail="Job description cannot be empty.")
    if not (0 <= threshold <= 100):
        raise HTTPException(status_code=422, detail="Threshold must be between 0 and 100.")

    fname = cv.filename or "unknown.pdf"
    if not fname.lower().endswith(".pdf"):
        raise HTTPException(status_code=422, detail="Only PDF files are supported.")

    client    = Groq(api_key=api_key)
    pdf_bytes = await cv.read()
    cv_text   = extract_text_from_pdf_bytes(pdf_bytes, fname)

    if not cv_text.strip():
        raise HTTPException(status_code=422, detail="Could not extract text — PDF may be scanned or corrupted.")

    result = score_one_cv(client, jd_text, cv_text, fname, threshold)
    shortlisted_count = 1 if result.shortlisted else 0

    return ShortlistResponse(
        total=1,
        shortlisted=shortlisted_count,
        rejected=1 - shortlisted_count,
        threshold=threshold,
        results=[result],
    )


# ─────────────────────────────────────────────
# Question Generation Prompt
# ─────────────────────────────────────────────
QUESTION_SYSTEM_PROMPT = textwrap.dedent("""
    You are a world-class AI educator, senior technical interviewer, and assessment architect
    with 20+ years of industry experience.
    Your questions are used by top-tier companies (FAANG, Fortune 500) to rigorously evaluate
    candidates. Every question must test genuine depth of understanding — not surface recall.
    Base all questions strictly on the given Job Description.
    Respond with ONLY valid JSON — no markdown fences, no preamble, no extra text.
""")


def build_question_prompt(jd_text: str) -> str:
    return textwrap.dedent(f"""
        ## Job Description
        {jd_text}

        You are crafting a rigorous 15-question assessment paper for a professional hiring process.
        Generate exactly 15 MCQ questions that deeply test the skills, knowledge, and judgment
        required by this Job Description.

        ── Scoring Structure ──────────────────────────────────────────────────────────────────
        Difficulty  Count  Points  Options  Style
        ──────────  ─────  ──────  ───────  ──────────────────────────────────────────────────
        Easy        5      1 pt    A–D (4)  Core concept recall & foundational understanding
        Medium      5      2 pts   A–E (5)  Applied knowledge, trade-offs, best practices
        Hard        5      3 pts   A–E (5)  Complex scenarios, debugging, architectural decisions
        ───────────────────────────────────────────────────────────────────────────────────────
        Total = 30 pts

        ── Question Quality Standards ─────────────────────────────────────────────────────────
        EASY questions must:
        - Test precise understanding of specific terms, tools, or concepts mentioned in the JD
        - Have one unambiguously correct answer
        - Use plausible but clearly distinguishable distractors
        - Avoid trivially obvious answers — a junior professional should think carefully

        MEDIUM questions must:
        - Present applied or comparative scenarios (e.g. "Given situation X, which approach is best?")
        - Test trade-off awareness, configuration choices, or workflow understanding
        - Have four highly plausible distractors that a partially-knowledgeable candidate might choose
        - Require genuine understanding to distinguish the correct answer from distractors

        HARD questions must:
        - Use realistic, complex professional scenarios (debugging, optimisation, system design,
          data pipeline failures, security incidents, architectural decisions, etc.)
        - Test senior-level reasoning, edge-case awareness, and multi-step problem solving
        - Have five very plausible distractors — each incorrect for a specific subtle reason
        - Be indistinguishable from questions used in actual technical interviews at top companies
        - Reflect the specific domain, tools, and seniority level described in the JD

        ── Additional Rules ───────────────────────────────────────────────────────────────────
        - Every question must be directly grounded in the skills/tools/responsibilities in the JD
        - Never ask trivial general-knowledge questions unrelated to the role
        - Avoid yes/no framing; use "Which of the following...", "What is the most...",
          "A engineer at [role level] encounters... what is the correct action?"
        - Do NOT repeat the same concept across questions — cover the breadth of the JD
        - correct_answer is ALWAYS a single uppercase letter (e.g. "A", "B", "C", "D", "E").
          It MUST be present on EVERY question — this is mandatory, never omit it.
        - Never use comma-separated answers.
        - IDs must be sequential 1–15
        ───────────────────────────────────────────────────────────────────────────────────────

        Return a JSON object with EXACTLY this structure:

        {{
          "easy": [
            {{
              "id": 1,
              "difficulty": "easy",
              "type": "mcq",
              "question": "<precise, professional question text>",
              "options": [
                {{"label": "A", "text": "<option>"}},
                {{"label": "B", "text": "<option>"}},
                {{"label": "C", "text": "<option>"}},
                {{"label": "D", "text": "<option>"}}
              ],
              "points": 1,
              "correct_answer": "B"
            }}
          ],
          "medium": [
            {{
              "id": 6,
              "difficulty": "medium",
              "type": "mcq",
              "question": "<applied scenario-based question text>",
              "options": [
                {{"label": "A", "text": "<option>"}},
                {{"label": "B", "text": "<option>"}},
                {{"label": "C", "text": "<option>"}},
                {{"label": "D", "text": "<option>"}},
                {{"label": "E", "text": "<option>"}}
              ],
              "points": 2,
              "correct_answer": "C"
            }}
          ],
          "hard": [
            {{
              "id": 11,
              "difficulty": "hard",
              "type": "mcq",
              "question": "<complex real-world scenario question text>",
              "options": [
                {{"label": "A", "text": "<highly plausible distractor>"}},
                {{"label": "B", "text": "<highly plausible distractor>"}},
                {{"label": "C", "text": "<highly plausible distractor>"}},
                {{"label": "D", "text": "<correct answer>"}},
                {{"label": "E", "text": "<highly plausible distractor>"}}
              ],
              "points": 3,
              "correct_answer": "D"
            }}
          ]
        }}

        Produce all 5 easy (ids 1–5), all 5 medium (ids 6–10), and all 5 hard (ids 11–15) questions.
        Every question object MUST contain the "correct_answer" field with a single uppercase letter.
        The server strips correct_answer before showing questions to the candidate — but you MUST include it.
    """)


def _strip_answers(question: dict) -> dict:
    """Return a copy of the question dict without the answer fields."""
    q = dict(question)
    q.pop("correct_answer", None)
    q.pop("model_answer", None)
    return q


# ─────────────────────────────────────────────
# POST /generate-questions
# ─────────────────────────────────────────────
@app.post("/generate-questions", response_model=QuestionResponse)
async def generate_questions(
    jd_text: Annotated[str, Form(description="Job description text")],
):
    """
    Generate a 15-question, 30-mark interview paper from a Job Description.

    Scoring:
      • 5 Easy   MCQ  × 1 pt  = 5 pts   (4 options A–D, 1 correct answer)
      • 5 Medium MCQ  × 2 pts = 10 pts  (5 options A–E, 1 correct answer)
      • 5 Hard MCQ    × 3 pts = 15 pts  (5 MCQ: 5 options A–E, 1 correct answer each)
      ─────────────────────────────────────────────────────────────────────
      Total = 30 pts

    Returns:
      • questions      — candidate view (no answers)
      • evaluation_key — full data including correct_answer / model_answer
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="GROQ_API_KEY not set in environment.")
    if not jd_text.strip():
        raise HTTPException(status_code=422, detail="Job description cannot be empty.")

    client = Groq(api_key=api_key)

    try:
        response = client.chat.completions.create(
            model=MODEL,
            max_tokens=4096,
            temperature=0.6,
            messages=[
                {"role": "system", "content": QUESTION_SYSTEM_PROMPT},
                {"role": "user",   "content": build_question_prompt(jd_text)},
            ],
        )
        raw = response.choices[0].message.content.strip()
        raw = re.sub(r"^```(?:json)?\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail=f"AI returned invalid JSON: {e}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Question generation failed: {e}")

    easy_raw   = data.get("easy",   [])
    medium_raw = data.get("medium", [])
    hard_raw   = data.get("hard",   [])

    # Enforce expected counts
    easy_raw   = easy_raw[:5]
    medium_raw = medium_raw[:5]
    hard_raw   = hard_raw[:5]

    # All hard questions are MCQ
    hard_mcq = hard_raw[:5]

    # Validate every question has a non-empty correct_answer
    all_raw = easy_raw + medium_raw + hard_mcq
    missing = [q.get("id", "?") for q in all_raw if not q.get("correct_answer")]
    if missing:
        raise HTTPException(
            status_code=500,
            detail=f"AI response is missing correct_answer for question id(s): {missing}. Please retry."
        )

    # Full evaluation key (with answers)
    all_questions_with_answers: List[dict] = easy_raw + medium_raw + hard_mcq

    # Candidate view (answers stripped)
    all_questions_no_answers: List[dict] = [_strip_answers(q) for q in all_questions_with_answers]

    scoring = ScoringBreakdown(
        easy={
            "count": len(easy_raw),
            "points_each": 1,
            "total": len(easy_raw) * 1,
        },
        medium={
            "count": len(medium_raw),
            "points_each": 2,
            "total": len(medium_raw) * 2,
        },
        hard={
            "count": len(hard_mcq),
            "points_each": 3,
            "total": len(hard_mcq) * 3,
            "mcq": len(hard_mcq),
        },
    )

    total_marks = (
        scoring.easy["total"] +
        scoring.medium["total"] +
        scoring.hard["total"]
    )

    return QuestionResponse(
        questions=all_questions_no_answers,
        evaluation_key=all_questions_with_answers,
        total_questions=len(all_questions_with_answers),
        total_marks=total_marks,
        scoring=scoring,
    )


# ─────────────────────────────────────────────
# POST /submit-exam
# ─────────────────────────────────────────────
@app.post("/submit-exam", response_model=ExamSubmitResponse)
async def submit_exam(submission: ExamSubmission):
    """
    Grade a complete 15-question MCQ exam submission server-side.

    • Accepts the evaluation_key (with correct answers) and the candidate's answers.
    • Grades each MCQ by exact match against the correct_answer field.
    • Returns per-question breakdown, section sub-totals, and overall score/grade.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="GROQ_API_KEY not set in environment.")

    client = Groq(api_key=api_key)

    # Build a lookup: question_id → answer string
    answer_map: dict[str, str] = {
        str(a.question_id): a.answer for a in submission.answers
    }

    diff_pts = {"easy": 1, "medium": 2, "hard": 3}
    total_earned = 0
    total_max    = 0
    question_results: List[ExamQuestionResult] = []

    for q in submission.evaluation_key:
        qid     = str(q.get("id", ""))
        qtype   = (q.get("type") or "mcq").lower()
        diff    = (q.get("difficulty") or "easy").lower()
        max_pts = int(q.get("points") or diff_pts.get(diff, 1))
        total_max += max_pts

        given = answer_map.get(qid, "").strip()

        if qtype == "mcq":
            correct_answer = q.get("correct_answer") or ""

            if not given:
                # No answer provided — award 0 regardless of correct answer
                earned     = 0
                is_correct = False
                feedback   = f"Not answered. Correct answer: {correct_answer}"
            else:
                # Normalise both sides: split on any whitespace/comma combination
                given_norm    = ", ".join(sorted(re.split(r"[\s,]+", given.upper())))
                expected_norm = ", ".join(sorted(re.split(r"[\s,]+", correct_answer.upper())))
                is_correct = given_norm == expected_norm
                earned     = max_pts if is_correct else 0
                feedback   = "Correct!" if is_correct else f"Incorrect. Correct answer: {correct_answer}"

            qr = ExamQuestionResult(
                question_id=int(qid) if qid.isdigit() else 0,
                difficulty=diff,
                type="mcq",
                question=q.get("question", ""),
                options=q.get("options"),
                points=max_pts,
                earned=earned,
                correct_answer=correct_answer,
                given_answer=given,
                is_correct=is_correct,
                feedback=feedback,
                key_points_hit=[],
                key_points_missed=[],
            )
        total_earned += earned
        question_results.append(qr)

    # Section sub-totals
    section_stats: List[SectionSummary] = []
    for diff_name in ("easy", "medium", "hard"):
        sec = [r for r in question_results if r.difficulty == diff_name]
        if sec:
            section_stats.append(SectionSummary(
                difficulty=diff_name,
                earned=sum(r.earned for r in sec),
                max=sum(r.points for r in sec),
                count=len(sec),
            ))

    pct   = round((total_earned / total_max) * 100, 1) if total_max else 0
    grade = (
        "Excellent 🏆" if pct >= 80 else
        "Good 👍"       if pct >= 60 else
        "Average 📝"    if pct >= 40 else
        "Needs Improvement ❌"
    )

    return ExamSubmitResponse(
        candidate_name=submission.candidate_name,
        total_earned=total_earned,
        total_max=total_max,
        percentage=pct,
        grade=grade,
        sections=section_stats,
        results=question_results,
    )



