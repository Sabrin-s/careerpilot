"""Resume reading, AI tailoring per job, DOCX export, HR email drafts,
hiring-post extraction and deep JD-vs-resume analysis."""
import io
import json
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

from . import llm, matcher

HONESTY = ("STRICT RULE: Use ONLY facts present in the candidate's resume. Never invent "
           "skills, companies, projects, degrees, numbers or experience. You may reorder, "
           "rephrase and emphasise existing facts to match the job.")


# ---------------- reading ----------------
def read_file(name: str, data: bytes) -> str:
    n = name.lower()
    if n.endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages).strip()
    if n.endswith(".docx"):
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for t in doc.tables:
            for row in t.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts).strip()
    return data.decode("utf-8", errors="ignore").strip()


def parse_profile(text: str) -> dict:
    """Structured profile. AI if available, else a simple offline parse."""
    skills = sorted(matcher.extract_skills(text))
    emails = matcher.find_emails(text)
    phones = matcher.find_phones(text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    base = {"name": lines[0][:80] if lines else "", "email": emails[0] if emails else "",
            "phone": phones[0] if phones else "", "skills": skills, "years_experience": None,
            "titles": [], "summary": ""}
    if not llm.available():
        return base
    try:
        ai = llm.ask_json(
            "Extract this resume into JSON with keys: name, email, phone, location, "
            "linkedin, github, years_experience (number, 0 for fresher), titles (list of "
            "suitable job titles), skills (list, lower-case), summary (2 lines), education "
            "(list of strings), experience (list of {role, company, duration, bullets[]}), "
            "projects (list of {name, tech, bullets[]}), certifications (list).\n\n"
            f"RESUME:\n{text[:12000]}")
        if isinstance(ai, dict):
            ai["skills"] = sorted(set(s.lower().strip() for s in ai.get("skills", []) if s)
                                  | set(skills))
            return {**base, **{k: v for k, v in ai.items() if v not in (None, "", [])}}
    except llm.LLMError:
        pass
    return base


# ---------------- AI features ----------------
def deep_match(resume_text: str, job: dict) -> dict:
    return llm.ask_json(
        f"{HONESTY}\nCompare the resume with the job. Return JSON keys: score (0-100), "
        "verdict (one line), strong_points (list), missing_skills (list), "
        "resume_keywords_to_add (only ones the candidate truly has, list), "
        "interview_topics (list of 5).\n\n"
        f"JOB TITLE: {job.get('title')}\nCOMPANY: {job.get('company')}\n"
        f"JOB DESCRIPTION:\n{(job.get('description') or '')[:7000]}\n\n"
        f"RESUME:\n{resume_text[:9000]}")


def tailor(resume_text: str, profile: dict, job: dict) -> dict:
    return llm.ask_json(
        f"{HONESTY}\nRewrite this resume so it is ATS-friendly and tailored to the job "
        "below. Put the most relevant skills and experience first, reuse the job's exact "
        "keywords where the candidate genuinely has that skill, write strong action-verb "
        "bullets. Return JSON with keys: name, contact (one line: email | phone | location "
        "| linkedin | github), headline (target job title), summary (3 lines), "
        "skills (object: category -> list), experience (list of {role, company, duration, "
        "bullets[]}), projects (list of {name, tech, bullets[]}), education (list of "
        "strings), certifications (list).\n\n"
        f"JOB TITLE: {job.get('title')}\nCOMPANY: {job.get('company')}\n"
        f"JOB DESCRIPTION:\n{(job.get('description') or '')[:6000]}\n\n"
        f"CANDIDATE PROFILE: {json.dumps(profile)[:3000]}\n\nRESUME:\n{resume_text[:9000]}")


def hr_email(profile: dict, job: dict, resume_text: str = "") -> dict:
    if not llm.available():
        return fallback_email(profile, job)
    try:
        return llm.ask_json(
            f"{HONESTY}\nWrite a short, professional job application email to the HR / "
            "recruiter for this job, from the candidate. 120-170 words, Indian corporate "
            "tone, polite, specific (mention 2-3 matching skills), mention resume is "
            "attached, include notice period placeholder [Notice period] only if unknown. "
            "Return JSON keys: subject, body.\n\n"
            f"JOB: {job.get('title')} at {job.get('company')} ({job.get('location', '')})\n"
            f"JOB DESCRIPTION:\n{(job.get('description') or '')[:4000]}\n\n"
            f"CANDIDATE PROFILE: {json.dumps(profile)[:3000]}\n"
            f"RESUME:\n{resume_text[:5000]}")
    except llm.LLMError:
        return fallback_email(profile, job)


def fallback_email(profile: dict, job: dict) -> dict:
    name = profile.get("name") or "[Your Name]"
    skills = ", ".join((profile.get("skills") or [])[:5]) or "[your key skills]"
    title, company = job.get("title") or "the open role", job.get("company") or "your company"
    return {
        "subject": f"Application for {title} - {name}",
        "body": (f"Dear Hiring Team,\n\nI am writing to apply for the {title} position at "
                 f"{company}. I have hands-on experience with {skills}, and I believe my "
                 "background is a strong fit for this role.\n\nPlease find my resume "
                 "attached for your review. I would welcome the opportunity to discuss how "
                 "I can contribute to your team.\n\nThank you for your time and "
                 f"consideration.\n\nRegards,\n{name}\n{profile.get('phone', '')}\n"
                 f"{profile.get('email', '')}"),
    }


def extract_post(text: str) -> dict:
    """Pull company, role, recruiter email etc. from a pasted LinkedIn hiring post or JD."""
    base = {"post_text": text, "recruiter_email": ", ".join(matcher.find_emails(text)[:2]),
            "recruiter_phone": ", ".join(matcher.find_phones(text)[:2]),
            "skills": ", ".join(sorted(matcher.extract_skills(text)))}
    if not llm.available():
        m = re.search(r"hiring\s*(?:for|:)?\s*(?:an?\s+)?([A-Za-z /+.#-]{3,60})", text, re.I)
        role = m.group(1) if m else ""
        base["role"] = re.split(r"\s+(?:in|at|for|with)\s+|\s+-\s+|[!|,]", role)[0].strip()
        for alias, city in matcher.CITY_ALIASES.items():
            if alias in text.lower():
                base["location"] = city
                break
        return base
    try:
        ai = llm.ask_json(
            "From this LinkedIn hiring post or job description, extract JSON keys: "
            "company, role, location, recruiter_name, recruiter_email, recruiter_phone, "
            "experience, skills (comma string), work_mode (onsite/hybrid/remote/unknown). "
            f"Use empty string if not present.\n\nTEXT:\n{text[:6000]}")
        if isinstance(ai, dict):
            for k, v in ai.items():
                if v and k in ("company", "role", "location", "recruiter_name",
                               "recruiter_email", "recruiter_phone", "experience", "skills"):
                    base[k] = str(v)[:300]
    except llm.LLMError:
        pass
    return base


# ---------------- DOCX export ----------------
def _heading(doc, text):
    p = doc.add_paragraph()
    r = p.add_run(text.upper())
    r.bold = True
    r.font.size = Pt(11)
    r.font.color.rgb = RGBColor(0x1F, 0x4E, 0x8C)
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)


def _bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.add_run(str(text)).font.size = Pt(10.5)
    p.paragraph_format.space_after = Pt(0)


def build_docx(t: dict) -> bytes:
    """Simple, single-column, ATS-friendly resume."""
    doc = Document()
    for s in doc.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Pt(50)
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(t.get("name", ""))
    r.bold = True
    r.font.size = Pt(18)
    if t.get("headline"):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(t["headline"]).font.size = Pt(11)
    if t.get("contact"):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(t["contact"]).font.size = Pt(9.5)

    if t.get("summary"):
        _heading(doc, "Professional Summary")
        doc.add_paragraph(t["summary"])

    skills = t.get("skills")
    if skills:
        _heading(doc, "Technical Skills")
        if isinstance(skills, dict):
            for cat, items in skills.items():
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.add_run(f"{cat}: ").bold = True
                p.add_run(", ".join(items) if isinstance(items, list) else str(items))
        else:
            doc.add_paragraph(", ".join(skills) if isinstance(skills, list) else str(skills))

    for key, label in (("experience", "Experience"), ("projects", "Projects")):
        items = t.get(key) or []
        if items:
            _heading(doc, label)
            for it in items:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.space_before = Pt(4)
                if key == "experience":
                    p.add_run(f"{it.get('role', '')} | {it.get('company', '')}").bold = True
                    if it.get("duration"):
                        p.add_run(f"    {it['duration']}").italic = True
                else:
                    p.add_run(it.get("name", "")).bold = True
                    if it.get("tech"):
                        tech = it["tech"] if isinstance(it["tech"], str) else ", ".join(it["tech"])
                        p.add_run(f"  ({tech})").italic = True
                for b in it.get("bullets", []):
                    _bullet(doc, b)

    for key, label in (("education", "Education"), ("certifications", "Certifications")):
        items = t.get(key) or []
        if items:
            _heading(doc, label)
            for it in items:
                _bullet(doc, it if isinstance(it, str) else ", ".join(str(v) for v in it.values()))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def safe_filename(*parts) -> str:
    s = "_".join(re.sub(r"[^A-Za-z0-9 ._-]", "", str(p)).strip() for p in parts if p)
    return re.sub(r"\s+", "_", s)[:90] or "resume"
