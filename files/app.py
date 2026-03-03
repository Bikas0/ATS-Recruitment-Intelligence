"""
CV Shortlisting — Streamlit Frontend with ATS Match Score
==========================================================
Run with:
    streamlit run app.py
"""

import requests
import pandas as pd
import streamlit as st

# ─────────────────────────────────────────────
# Page Config
# ─────────────────────────────────────────────
st.set_page_config(
    page_title="CV Shortlister + ATS",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=Inter:wght@300;400;500;600&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }
h1,h2,h3 { font-family: 'Syne', sans-serif !important; font-weight: 800 !important; }

/* ── Hero ── */
.hero {
    background: linear-gradient(135deg, #0a0a0f 0%, #0d1b2a 50%, #0a1628 100%);
    border-radius: 18px;
    padding: 44px 52px;
    margin-bottom: 32px;
    border: 1px solid #ffffff10;
    position: relative;
    overflow: hidden;
}
.hero::before {
    content: '';
    position: absolute;
    top: -60px; right: -60px;
    width: 260px; height: 260px;
    background: radial-gradient(circle, #00d4ff18 0%, transparent 70%);
    border-radius: 50%;
}
.hero::after {
    content: '';
    position: absolute;
    bottom: -40px; left: 40%;
    width: 180px; height: 180px;
    background: radial-gradient(circle, #6c63ff14 0%, transparent 70%);
    border-radius: 50%;
}
.hero-badge {
    display: inline-block;
    background: linear-gradient(90deg, #00d4ff22, #6c63ff22);
    border: 1px solid #00d4ff44;
    color: #00d4ff;
    font-size: 0.7rem;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    padding: 5px 14px;
    border-radius: 100px;
    margin-bottom: 18px;
}
.hero-title {
    font-family: 'Syne', sans-serif;
    font-size: 2.8rem;
    font-weight: 800;
    color: #ffffff;
    margin: 0 0 10px 0;
    line-height: 1.1;
}
.hero-subtitle { color: #ffffff88; font-size: 1rem; font-weight: 300; margin: 0; }

/* ── Metric cards ── */
.metric-row { display: flex; gap: 14px; margin-bottom: 28px; }
.metric-card {
    flex: 1;
    background: #0d0d0d;
    border: 1px solid #ffffff0d;
    border-radius: 14px;
    padding: 22px 24px;
    text-align: center;
}
.metric-value {
    font-family: 'Syne', sans-serif;
    font-size: 2.6rem;
    font-weight: 800;
    margin: 0;
    line-height: 1;
}
.metric-label { font-size: 0.72rem; color: #666; text-transform: uppercase; letter-spacing: 0.09em; margin-top: 6px; }
.metric-card.total       .metric-value { color: #fff; }
.metric-card.shortlisted .metric-value { color: #4ade80; }
.metric-card.rejected    .metric-value { color: #f87171; }
.metric-card.ats         .metric-value { color: #00d4ff; }

/* ── Candidate card ── */
.card {
    background: #0d0d0d;
    border: 1px solid #ffffff0d;
    border-radius: 16px;
    padding: 24px 28px;
    margin-bottom: 16px;
    position: relative;
}
.card.shortlisted { border-left: 4px solid #4ade80; }
.card.rejected    { border-left: 4px solid #f87171; }

.card-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 18px; }
.card-name { font-family: 'Syne', sans-serif; font-size: 1.15rem; font-weight: 700; color: #fff; }
.card-file { font-size: 0.7rem; color: #444; margin-top: 3px; }

/* ── Score pills ── */
.score-pills { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.pill {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 8px 16px;
    border-radius: 10px;
    min-width: 72px;
}
.pill-value { font-family: 'Syne', sans-serif; font-size: 1.5rem; font-weight: 800; line-height: 1; }
.pill-label { font-size: 0.6rem; text-transform: uppercase; letter-spacing: 0.08em; margin-top: 3px; opacity: 0.7; }
.pill.ai  { background: #6c63ff18; color: #a89fff; border: 1px solid #6c63ff30; }
.pill.ats.high { background: #4ade8018; color: #4ade80; border: 1px solid #4ade8030; }
.pill.ats.mid  { background: #facc1518; color: #facc15; border: 1px solid #facc1530; }
.pill.ats.low  { background: #f8717118; color: #f87171; border: 1px solid #f8717130; }
.pill.combined.high { background: #00d4ff18; color: #00d4ff; border: 1px solid #00d4ff30; }
.pill.combined.mid  { background: #facc1518; color: #facc15; border: 1px solid #facc1530; }
.pill.combined.low  { background: #f8717118; color: #f87171; border: 1px solid #f8717130; }

/* ── Score bars ── */
.bar-row { display: flex; align-items: center; gap: 10px; margin-bottom: 7px; }
.bar-label { font-size: 0.7rem; color: #666; width: 110px; flex-shrink: 0; }
.bar-track { flex: 1; height: 5px; background: #ffffff0f; border-radius: 10px; overflow: hidden; }
.bar-fill-ai      { height: 100%; border-radius: 10px; background: linear-gradient(90deg, #6c63ff, #a89fff); }
.bar-fill-ats     { height: 100%; border-radius: 10px; background: linear-gradient(90deg, #00d4ff, #4ade80); }
.bar-fill-format  { height: 100%; border-radius: 10px; background: linear-gradient(90deg, #f59e0b, #facc15); }
.bar-pct { font-size: 0.7rem; color: #555; width: 32px; text-align: right; }

/* ── Keyword chips ── */
.kw-section { margin-top: 16px; }
.kw-title { font-size: 0.68rem; color: #555; text-transform: uppercase; letter-spacing: 0.09em; margin-bottom: 8px; }
.kw-list { display: flex; flex-wrap: wrap; gap: 6px; }
.kw {
    font-size: 0.7rem;
    padding: 3px 10px;
    border-radius: 100px;
    font-weight: 500;
}
.kw.matched { background: #4ade8012; color: #4ade80; border: 1px solid #4ade8028; }
.kw.missing { background: #f8717112; color: #f87171; border: 1px solid #f8717128; }
.kw.note    { background: #00d4ff10; color: #00d4ffaa; border: 1px solid #00d4ff22; }

/* ── Tags ── */
.tag-list { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
.tag { font-size: 0.7rem; padding: 3px 10px; border-radius: 100px; font-weight: 500; }
.tag.strength { background: #4ade8012; color: #4ade80; border: 1px solid #4ade8028; }
.tag.gap      { background: #f8717112; color: #f87171; border: 1px solid #f8717128; }

/* ── Summary ── */
.summary-text {
    font-size: 0.8rem;
    color: #999;
    line-height: 1.65;
    margin-top: 14px;
    padding-top: 14px;
    border-top: 1px solid #ffffff08;
}

/* ── Section divider ── */
.section-divider {
    border: none;
    border-top: 1px solid #ffffff08;
    margin: 14px 0;
}

/* ── Sidebar ── */
section[data-testid="stSidebar"] {
    background: #080808 !important;
    border-right: 1px solid #ffffff08;
}
.sidebar-info {
    background: #111;
    border: 1px solid #ffffff0a;
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 12px;
    font-size: 0.78rem;
    color: #777;
    line-height: 1.7;
}

/* ── Button ── */
.stButton > button {
    background: linear-gradient(135deg, #00d4ff, #6c63ff) !important;
    color: #000 !important;
    border: none !important;
    font-family: 'Syne', sans-serif !important;
    font-weight: 800 !important;
    font-size: 1rem !important;
    padding: 14px 28px !important;
    border-radius: 10px !important;
    width: 100% !important;
    letter-spacing: 0.03em !important;
}
.stButton > button:hover { opacity: 0.88 !important; }

#MainMenu, footer, header { visibility: hidden; }
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────
API_BASE = "http://localhost:8000"


def check_api_health() -> bool:
    try:
        r = requests.get(f"{API_BASE}/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def score_class(score: int) -> str:
    if score >= 70: return "high"
    if score >= 45: return "mid"
    return "low"


# ─────────────────────────────────────────────
# Card Renderer
# ─────────────────────────────────────────────
def render_bar(label: str, value: int, fill_class: str = "bar-fill-ai"):
    st.markdown(f"""
    <div class="bar-row">
        <div class="bar-label">{label}</div>
        <div class="bar-track"><div class="{fill_class}" style="width:{value}%"></div></div>
        <div class="bar-pct">{value}%</div>
    </div>""", unsafe_allow_html=True)


def render_candidate_card(r: dict, rank: int):
    status_cls  = "shortlisted" if r["shortlisted"] else "rejected"
    status_icon = "✅" if r["shortlisted"] else "❌"
    ats         = r.get("ats", {})

    ai_score       = r.get("overall_score", 0)
    ats_score      = ats.get("ats_score", 0)
    combined_score = r.get("ats_match_score", 0)

    ats_cls      = score_class(ats_score)
    combined_cls = score_class(combined_score)

    strengths_html = "".join(f'<span class="tag strength">{s}</span>' for s in r.get("key_strengths", []))
    gaps_html      = "".join(f'<span class="tag gap">{g}</span>'      for g in r.get("gaps", []))

    matched_html = "".join(f'<span class="kw matched">✓ {k}</span>' for k in ats.get("matched_keywords", []))
    missing_html = "".join(f'<span class="kw missing">✗ {k}</span>' for k in ats.get("missing_keywords", []))
    notes_html   = "".join(f'<span class="kw note">⚡ {n}</span>'   for n in ats.get("format_notes", []))

    yoe = r.get("years_of_experience")
    yoe_text = f"{yoe} yr{'s' if yoe != 1 else ''} exp." if yoe is not None else ""

    st.markdown(f"""
    <div class="card {status_cls}">

      <!-- Header -->
      <div class="card-header">
        <div>
          <div class="card-name">#{rank} &nbsp;{status_icon}&nbsp; {r['candidate_name']}</div>
          <div class="card-file">{r['filename']} {'&nbsp;·&nbsp; ' + yoe_text if yoe_text else ''}</div>
        </div>
        <div class="score-pills">
          <div class="pill ai">
            <div class="pill-value">{ai_score}</div>
            <div class="pill-label">AI Score</div>
          </div>
          <div class="pill ats {ats_cls}">
            <div class="pill-value">{ats_score}</div>
            <div class="pill-label">ATS Score</div>
          </div>
          <div class="pill combined {combined_cls}">
            <div class="pill-value">{combined_score}</div>
            <div class="pill-label">Combined</div>
          </div>
        </div>
      </div>

      <!-- AI Score Bars -->
      <div style="margin-bottom:6px;font-size:0.65rem;color:#444;text-transform:uppercase;letter-spacing:.09em;">AI Assessment</div>
    """, unsafe_allow_html=True)

    render_bar("Skills Match",     r.get("skills_match", 0),     "bar-fill-ai")
    render_bar("Experience Match", r.get("experience_match", 0), "bar-fill-ai")
    render_bar("Education Match",  r.get("education_match", 0),  "bar-fill-ai")

    st.markdown('<hr class="section-divider">', unsafe_allow_html=True)
    st.markdown('<div style="margin-bottom:6px;font-size:0.65rem;color:#444;text-transform:uppercase;letter-spacing:.09em;">ATS Keyword Analysis</div>', unsafe_allow_html=True)

    render_bar(f"Keyword Match ({ats.get('keyword_match_pct',0)}%)", ats.get("keyword_match_pct", 0), "bar-fill-ats")
    render_bar("Keyword Density",  ats.get("keyword_density_score", 0), "bar-fill-ats")
    render_bar("CV Format Score",  ats.get("format_score", 0),          "bar-fill-format")

    # Keywords
    if matched_html or missing_html:
        st.markdown(f"""
        <div class="kw-section">
          {'<div class="kw-title">Matched Keywords</div><div class="kw-list">' + matched_html + '</div>' if matched_html else ''}
          {'<div class="kw-title" style="margin-top:10px;">Missing Keywords</div><div class="kw-list">' + missing_html + '</div>' if missing_html else ''}
        </div>
        """, unsafe_allow_html=True)

    if notes_html:
        st.markdown(f"""
        <div class="kw-section">
          <div class="kw-title" style="margin-top:10px;">Format Notes</div>
          <div class="kw-list">{notes_html}</div>
        </div>
        """, unsafe_allow_html=True)

    # Strengths & Gaps
    if strengths_html or gaps_html:
        st.markdown(f"""
        <hr class="section-divider">
        <div class="tag-list">{strengths_html}{gaps_html}</div>
        """, unsafe_allow_html=True)

    # Summary
    if r.get("summary"):
        st.markdown(f'<div class="summary-text">{r["summary"]}</div>', unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)


# ─────────────────────────────────────────────
# CSV Export
# ─────────────────────────────────────────────
def results_to_csv(results: list) -> bytes:
    rows = []
    for i, r in enumerate(results, 1):
        ats = r.get("ats", {})
        rows.append({
            "Rank":                  i,
            "Filename":              r["filename"],
            "Candidate Name":        r["candidate_name"],
            "Combined ATS Score":    r.get("ats_match_score", 0),
            "AI Score":              r.get("overall_score", 0),
            "ATS Keyword Score":     ats.get("ats_score", 0),
            "Shortlisted":           "Yes" if r["shortlisted"] else "No",
            "Skills Match":          r.get("skills_match", 0),
            "Experience Match":      r.get("experience_match", 0),
            "Education Match":       r.get("education_match", 0),
            "Years of Experience":   r.get("years_of_experience", ""),
            "Keyword Match %":       ats.get("keyword_match_pct", 0),
            "Keyword Density Score": ats.get("keyword_density_score", 0),
            "CV Format Score":       ats.get("format_score", 0),
            "Matched Keywords":      " | ".join(ats.get("matched_keywords", [])),
            "Missing Keywords":      " | ".join(ats.get("missing_keywords", [])),
            "Format Notes":          " | ".join(ats.get("format_notes", [])),
            "Key Strengths":         " | ".join(r.get("key_strengths", [])),
            "Gaps":                  " | ".join(r.get("gaps", [])),
            "Summary":               r.get("summary", ""),
        })
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")


# ─────────────────────────────────────────────
# Sidebar
# ─────────────────────────────────────────────
with st.sidebar:
    st.markdown("### ⚙️ Settings")

    threshold = st.slider(
        "Shortlist Threshold (Combined Score)",
        min_value=0, max_value=100, value=70, step=5,
        help="Combined Score = 50% AI Score + 50% ATS Score. Candidates at or above this are shortlisted."
    )

    api_url = st.text_input("API URL", value=API_BASE)

    healthy = check_api_health()
    if healthy:
        st.success("🟢 API connected")
    else:
        st.error("🔴 API offline\n```\nuvicorn api:app --reload\n```")

    st.markdown("""
    <div class="sidebar-info">
        <b style="color:#ccc">How Scoring Works</b><br><br>
        <b style="color:#a89fff">AI Score (50%)</b><br>
        Holistic assessment of skills, experience, and education fit.<br><br>
        <b style="color:#00d4ff">ATS Score (50%)</b><br>
        Keyword match % (60%) + keyword density (25%) + CV format quality (15%).<br><br>
        <b style="color:#4ade80">Combined Score</b><br>
        Final shortlist score used for ranking.
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="sidebar-info">
        <b style="color:#ccc">Stack</b><br>
        🤖 llama-3.3-70b via Groq<br>
        📄 pymupdf4llm PDF extraction<br>
        ⚡ FastAPI backend<br>
        🎨 Streamlit frontend
    </div>
    """, unsafe_allow_html=True)


# ─────────────────────────────────────────────
# Hero
# ─────────────────────────────────────────────
st.markdown("""
<div class="hero">
    <div class="hero-badge">⚡ AI + ATS Powered Recruitment</div>
    <p class="hero-title">CV Shortlister 🎯</p>
    <p class="hero-subtitle">
        AI holistic scoring &nbsp;+&nbsp; ATS keyword match analysis &nbsp;—&nbsp; ranked shortlists in seconds.
    </p>
</div>
""", unsafe_allow_html=True)


# ─────────────────────────────────────────────
# Input
# ─────────────────────────────────────────────
col_jd, col_cv = st.columns([1, 1], gap="large")

with col_jd:
    st.markdown("#### 📋 Job Description")
    jd_text = st.text_area(
        "JD",
        placeholder="Paste the full job description here...\n\nInclude role title, required skills, tools, certifications, experience level, and responsibilities.\n\nMore detail = better ATS keyword extraction.",
        height=300,
        label_visibility="collapsed",
    )

with col_cv:
    st.markdown("#### 📄 Candidate CVs")
    uploaded_files = st.file_uploader(
        "CVs",
        type=["pdf"],
        accept_multiple_files=True,
        label_visibility="collapsed",
        help="Upload one or more PDF CVs.",
    )
    if uploaded_files:
        st.caption(f"**{len(uploaded_files)}** file(s) ready: " + ", ".join(f.name for f in uploaded_files[:5]))

st.markdown("<br>", unsafe_allow_html=True)
run_btn = st.button("🚀  Run ATS Shortlisting", disabled=not healthy)


# ─────────────────────────────────────────────
# Run & Results
# ─────────────────────────────────────────────
if run_btn:
    if not jd_text.strip():
        st.warning("Please paste a job description.")
        st.stop()
    if not uploaded_files:
        st.warning("Please upload at least one CV PDF.")
        st.stop()

    with st.spinner(f"Running ATS analysis on {len(uploaded_files)} CV(s)..."):
        try:
            files    = [("cvs", (f.name, f.read(), "application/pdf")) for f in uploaded_files]
            payload  = {"jd_text": jd_text, "threshold": threshold}
            response = requests.post(f"{api_url}/shortlist", data=payload, files=files, timeout=240)

            if response.status_code != 200:
                st.error(f"API error {response.status_code}: {response.text}")
                st.stop()

            data = response.json()

        except requests.exceptions.ConnectionError:
            st.error("Cannot reach the API. Start backend:\n```\nuvicorn api:app --reload\n```")
            st.stop()
        except Exception as e:
            st.error(f"Error: {e}")
            st.stop()

    results = data["results"]

    # ── Avg ATS score ──
    avg_ats = int(sum(r.get("ats_match_score", 0) for r in results) / len(results)) if results else 0

    # ── Metrics ──
    st.markdown(f"""
    <div class="metric-row">
        <div class="metric-card total">
            <div class="metric-value">{data['total']}</div>
            <div class="metric-label">Total CVs</div>
        </div>
        <div class="metric-card shortlisted">
            <div class="metric-value">{data['shortlisted']}</div>
            <div class="metric-label">Shortlisted</div>
        </div>
        <div class="metric-card rejected">
            <div class="metric-value">{data['rejected']}</div>
            <div class="metric-label">Rejected</div>
        </div>
        <div class="metric-card ats">
            <div class="metric-value">{avg_ats}</div>
            <div class="metric-label">Avg ATS Score</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Download ──
    st.download_button(
        label="⬇️  Download Full Results CSV",
        data=results_to_csv(results),
        file_name="ats_shortlist_results.csv",
        mime="text/csv",
    )

    st.markdown("---")

    # ── Tabs ──
    tab_all, tab_short, tab_reject = st.tabs([
        f"All ({data['total']})",
        f"✅ Shortlisted ({data['shortlisted']})",
        f"❌ Rejected ({data['rejected']})",
    ])

    def render_list(items):
        if not items:
            st.info("No candidates in this category.")
            return
        for i, r in enumerate(items, 1):
            render_candidate_card(r, i)

    with tab_all:
        render_list(results)
    with tab_short:
        render_list([r for r in results if r["shortlisted"]])
    with tab_reject:
        render_list([r for r in results if not r["shortlisted"]])
