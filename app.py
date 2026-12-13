"""CareerPilot AI - job search, matching & application tracking for a small team.
Run:  streamlit run app.py
"""
import html
import json
import secrets
import urllib.parse
from datetime import timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from core import db, fetchers, links, llm, mailer, matcher, resume, security
from core.config import (all_cities, city_state, env, load_config, track_cities,
                         track_roles)

ASSETS = Path(__file__).parent / "assets"
st.set_page_config(page_title="CareerPilot AI", page_icon=str(ASSETS / "icon.svg"),
                   layout="wide", initial_sidebar_state="expanded")
cfg = load_config()
STATE_OF = city_state(cfg)
TRACKS = list(cfg.get("tracks", {}))

# ---------------------------------------------------------------- styles
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stButton button, input, textarea, select {
  font-family: 'Inter', 'Segoe UI', sans-serif !important; }
.stApp { background: #F6F8FB; }
.block-container { padding-top: 1.2rem; padding-bottom: 3rem; max-width: 1280px; }
section[data-testid="stSidebar"] { background: #FFFFFF; border-right: 1px solid #E6EAF2; }
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"] { border-radius: 8px; }
#MainMenu, footer, [data-testid="stStatusWidget"] {visibility: hidden;}
h1, h2, h3 { color: #0F172A; letter-spacing: -0.01em; }

/* page header */
.cp-hero { background: linear-gradient(120deg, #EEF4FF 0%, #F3F0FF 60%, #FDF4FF 100%);
  border: 1px solid #E3E8F5; border-radius: 16px; padding: 22px 26px; margin-bottom: 18px; }
.cp-hero h1 { font-size: 1.6rem; font-weight: 700; margin: 0; padding: 0; }
.cp-hero p { color: #475569; margin: 6px 0 0 0; font-size: .95rem; }

/* metric tiles */
div[data-testid="stMetric"] { background: #FFFFFF; border: 1px solid #E6EAF2; border-radius: 14px;
  padding: 14px 18px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }
div[data-testid="stMetricLabel"] p { color: #64748B; font-size: .82rem; font-weight: 500; }
div[data-testid="stMetricValue"] { color: #0F172A; font-weight: 700; }

/* containers with border = cards */
div[data-testid="stVerticalBlockBorderWrapper"] { background: #FFFFFF; border-radius: 14px !important;
  border-color: #E6EAF2 !important; box-shadow: 0 1px 2px rgba(15,23,42,.04); }

/* job card */
.jc { display: flex; gap: 14px; align-items: flex-start; }
.jc-logo { width: 46px; height: 46px; min-width: 46px; border-radius: 12px; display: flex;
  align-items: center; justify-content: center; font-weight: 700; color: #fff; font-size: 1.05rem; }
.jc-title { font-size: 1.04rem; font-weight: 600; color: #0F172A; margin: 0; line-height: 1.3; }
.jc-meta { color: #475569; font-size: .87rem; margin: 3px 0 8px 0; }
.jc-meta span { margin-right: 12px; white-space: nowrap; }
.chip { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: .75rem;
  font-weight: 500; margin: 0 6px 5px 0; background: #F1F5F9; color: #334155; border: 1px solid #E2E8F0; }
.c-green { background:#ECFDF5; color:#047857; border-color:#A7F3D0; }
.c-amber { background:#FFFBEB; color:#B45309; border-color:#FDE68A; }
.c-red   { background:#FEF2F2; color:#B91C1C; border-color:#FECACA; }
.c-blue  { background:#EFF6FF; color:#1D4ED8; border-color:#BFDBFE; }
.c-violet{ background:#F5F3FF; color:#6D28D9; border-color:#DDD6FE; }
.c-teal  { background:#F0FDFA; color:#0F766E; border-color:#99F6E4; }
.muted { color: #64748B; font-size: .84rem; }
.score { width: 62px; height: 62px; border-radius: 50%; display: flex; align-items: center;
  justify-content: center; margin-left: auto; }
.score div { width: 50px; height: 50px; border-radius: 50%; background: #fff; display: flex;
  align-items: center; justify-content: center; font-weight: 700; font-size: .9rem; color: #0F172A; }
.section-title { font-weight: 600; color: #0F172A; font-size: 1.05rem; margin: 6px 0 10px 0; }

/* buttons */
.stButton button, .stDownloadButton button, .stLinkButton a { border-radius: 9px !important;
  font-weight: 500 !important; }
.stButton button[kind="primary"] { background: linear-gradient(120deg,#3B82F6,#6366F1) !important;
  border: none !important; }
</style>
""", unsafe_allow_html=True)

STATUS_CHIP = {"Applied": "c-blue", "Viewed": "c-violet", "In review": "c-amber",
               "Assessment": "c-amber", "Interview": "c-green", "Offer": "c-green",
               "Rejected": "c-red", "No response": ""}
TRACK_CHIP = {"AI/ML": "c-violet", "IT": "c-blue", "Non-IT": "c-teal"}
LOGO_COLORS = ["#3B82F6", "#6366F1", "#8B5CF6", "#0EA5E9", "#14B8A6", "#10B981",
               "#F59E0B", "#EF4444", "#EC4899"]


# ---------------------------------------------------------------- helpers
def esc(s) -> str:
    return html.escape(str(s or ""))


def chip(text, cls=""):
    return f'<span class="chip {cls}">{esc(text)}</span>'


def hero(title, subtitle=""):
    st.markdown(f'<div class="cp-hero"><h1>{esc(title)}</h1>'
                f'{f"<p>{esc(subtitle)}</p>" if subtitle else ""}</div>',
                unsafe_allow_html=True)


def company_logo(name):
    n = (name or "?").strip()
    color = LOGO_COLORS[sum(map(ord, n)) % len(LOGO_COLORS)]
    initials = "".join(w[0] for w in n.split()[:2]).upper() or "?"
    return f'<div class="jc-logo" style="background:{color}">{esc(initials)}</div>'


def score_ring(s):
    if s is None:
        return ('<div class="score" style="background:#E2E8F0" title="Upload resume">'
                '<div style="font-size:.7rem;color:#64748B">—</div></div>')
    color = "#10B981" if s >= 70 else "#F59E0B" if s >= 45 else "#EF4444"
    return (f'<div class="score" style="background:conic-gradient({color} {s * 3.6}deg,#E2E8F0 0)">'
            f'<div>{s:.0f}%</div></div>')


def exp_label(n):
    if n is None:
        return "Experience not stated"
    return "Fresher / 0 yrs" if n == 0 else f"{n}+ yrs"


def ago(t):
    if not t:
        return ""
    d = db.now() - t
    if d < timedelta(hours=1):
        return "just now"
    if d < timedelta(days=1):
        return f"{int(d.total_seconds() // 3600)}h ago"
    return f"{d.days}d ago"


def get_profile(uid):
    r = db.get_resume(uid)
    if not r:
        return None, {}
    return r, json.loads(r["profile_json"] or "{}")


def gmail_compose_link(to, subject, body):
    q = urllib.parse.urlencode({"view": "cm", "fs": "1", "to": to or "", "su": subject,
                                "body": body})
    return f"https://mail.google.com/mail/?{q}"


def user_roles(u):
    if u["roles"]:
        return u["roles"]
    return list(dict.fromkeys(r for t in u["tracks"] for r in track_roles(cfg, t)))


def quick_plan(u, n_cities=2, n_roles=4):
    """Small, fast search for one user: their top roles x their top cities."""
    plan = []
    for t in u["tracks"]:
        roles = [r for r in user_roles(u) if r in track_roles(cfg, t)][:n_roles]
        cities = [c for c in (u["cities"] or cfg["priority_cities"]) if c in track_cities(cfg, t)]
        for c in cities[:n_cities]:
            plan += [(t, r, c) for r in roles]
    return plan


@st.fragment(run_every=2)
def fetch_progress():
    s = fetchers.STATUS
    was = st.session_state.get("_was_running", False)
    if s["running"]:
        st.session_state["_was_running"] = True
        pct = s["done"] / s["total"] if s["total"] else 0
        st.progress(pct, text=f"⚡ {s['phase']} · {s['done']}/{s['total']} · "
                              f"**{s['new']} new jobs** (they appear in the Job Board right away)")
    elif was:
        st.session_state["_was_running"] = False
        st.toast(f"Fetch finished: {s['new']} new jobs", icon="✅")
        st.rerun(scope="app")


# ---------------------------------------------------------------- AI tools panel
def job_tools(U, job: dict, key: str):
    r, profile = get_profile(U["id"])
    if not r:
        st.info("Upload your resume in **Resume Studio** first.")
        return
    ai_ok = llm.available()
    if not ai_ok:
        st.caption("Tip: add your free Gemini key in **My Profile → AI key** to unlock AI resume tailoring.")
    t1, t2, t3 = st.tabs(["JD match", "Tailored resume", "HR email"])

    with t1:
        skills = set(json.loads(r["skills"] or "[]"))
        sc, matched, missing = matcher.score(job.get("description") or "", job["title"],
                                             skills, user_roles(U))
        c1, c2 = st.columns([1, 3])
        c1.metric("Match", f"{sc:.0f}%")
        c2.markdown("**Matching skills**  \n" + ("".join(chip(m, "c-green") for m in matched) or "-"),
                    unsafe_allow_html=True)
        c2.markdown("**Missing skills**  \n" + ("".join(chip(m, "c-red") for m in missing) or "-"),
                    unsafe_allow_html=True)
        if ai_ok and st.button("Run deep AI analysis", key=f"dm{key}"):
            with st.spinner("Comparing your resume with this job..."):
                try:
                    st.session_state[f"dm_res{key}"] = resume.deep_match(r["text"], job)
                except llm.LLMError as e:
                    st.error(str(e))
        res = st.session_state.get(f"dm_res{key}")
        if res:
            st.metric("AI match", f"{res.get('score', '?')}%")
            st.write(res.get("verdict", ""))
            a, b = st.columns(2)
            a.markdown("**Strong points**\n" + "\n".join(f"- {x}" for x in res.get("strong_points", [])))
            b.markdown("**Gaps**\n" + "\n".join(f"- {x}" for x in res.get("missing_skills", [])))
            st.markdown("**Prepare for interview:** " + ", ".join(res.get("interview_topics", [])))

    with t2:
        st.caption("Rewrites your resume for this job using only facts already in your resume.")
        if st.button("Generate tailored resume", key=f"tr{key}", type="primary", disabled=not ai_ok):
            with st.spinner("Tailoring your resume..."):
                try:
                    st.session_state[f"tr_res{key}"] = resume.tailor(r["text"], profile, job)
                except llm.LLMError as e:
                    st.error(str(e))
        tr = st.session_state.get(f"tr_res{key}")
        if tr:
            data = resume.build_docx(tr)
            fname = resume.safe_filename(profile.get("name") or U["name"], job["company"],
                                         job["title"]) + ".docx"
            st.session_state[f"tr_file{key}"] = (data, fname)
            st.download_button("Download tailored resume (.docx)", data, fname, key=f"dl{key}",
                               icon=":material/download:")
            with st.expander("Preview"):
                st.write(f"**{tr.get('headline', '')}**")
                st.write(tr.get("summary", ""))
                for e in tr.get("experience", []):
                    st.write(f"**{e.get('role')} - {e.get('company')}**")
                    for bl in e.get("bullets", []):
                        st.write(f"• {bl}")

    with t3:
        if st.button("Write HR email", key=f"he{key}", type="primary"):
            with st.spinner("Writing email..."):
                st.session_state[f"he_res{key}"] = resume.hr_email(profile, job, r["text"])
        em = st.session_state.get(f"he_res{key}")
        if em:
            to = st.text_input("To (HR / recruiter email)",
                               value=job.get("recruiter_email") or "", key=f"to{key}")
            subj = st.text_input("Subject", value=em.get("subject", ""), key=f"sj{key}")
            body = st.text_area("Email", value=em.get("body", ""), height=240, key=f"bd{key}")
            c1, c2 = st.columns(2)
            c1.link_button("Open in Gmail", gmail_compose_link(to, subj, body),
                           icon=":material/open_in_new:")
            tailored = st.session_state.get(f"tr_file{key}")
            up = None if tailored else st.file_uploader("Resume to attach", type=["pdf", "docx"],
                                                         key=f"up{key}")
            if tailored:
                c2.caption(f"Will attach: {tailored[1]}")
            can_send = mailer.configured(U.get("email")) and bool(to)
            if c2.button("Send from my Gmail", key=f"sd{key}", disabled=not can_send,
                         icon=":material/send:"):
                att = tailored or ((up.getvalue(), up.name) if up else (None, None))
                try:
                    mailer.send_email(U["email"], to, subj, body, att[0], att[1] or "Resume.docx")
                    st.success(f"Sent to {to}")
                    return "sent"
                except Exception as e:
                    st.error(f"Could not send: {e}")
            if not mailer.configured(U.get("email")):
                c2.caption("Connect your Gmail in **My Profile → Gmail connection** to send directly.")


# ---------------------------------------------------------------- pages
def page_overview(U):
    hero(f"Welcome back, {U['name']}",
         f"Your job search at a glance · Tracks: {', '.join(U['tracks'])}")
    fetch_progress()
    feed = db.user_feed(U["id"], ("New",))
    apps = db.list_applications(U["id"])
    today = [j for j in feed if j["fetched_at"] and j["fetched_at"] > db.now() - timedelta(hours=26)]
    counts = pd.Series([a["status"] for a in apps]).value_counts() if apps else pd.Series(dtype=int)
    responded = sum(counts.get(s, 0) for s in ("Viewed", "In review", "Assessment",
                                               "Interview", "Offer", "Rejected"))
    c = st.columns(5)
    c[0].metric("New jobs · 24h", len(today))
    c[1].metric("Applications", len(apps))
    c[2].metric("Interviews", int(counts.get("Interview", 0)))
    c[3].metric("Offers", int(counts.get("Offer", 0)))
    c[4].metric("Response rate", f"{(100 * responded / len(apps)):.0f}%" if apps else "—")

    steps = [("Upload your resume", "Resume Studio", bool(db.get_resume(U["id"]))),
             ("Choose your job preferences", "My Profile → ①", bool(U.get("prefs_done"))),
             ("Connect your Gmail", "My Profile → ②", mailer.configured(U.get("email"))),
             ("Add your free AI key", "My Profile → ③", llm.available()),
             ("Get your first jobs", "Job Board → Refresh jobs", bool(feed))]
    done = sum(x[2] for x in steps)
    if done < len(steps):
        with st.container(border=True):
            st.markdown(f'<div class="section-title">Finish setting up · {done}/{len(steps)}</div>',
                        unsafe_allow_html=True)
            st.progress(done / len(steps))
            cols = st.columns(len(steps))
            for col, (label, where, ok) in zip(cols, steps):
                col.markdown(f"{'✅' if ok else '⬜'} **{label}**  \n"
                             f"<span class='muted'>{where}</span>", unsafe_allow_html=True)

    left, right = st.columns([3, 2], gap="large")
    with left:
        for track in U["tracks"]:
            items = [j for j in (today or feed) if j["category"] == track]
            if track == "Non-IT":
                items = [j for j in items if j.get("salary_lpa")]
            items = sorted(items, key=lambda j: (j["match_score"] or 0, j.get("salary_lpa") or 0),
                           reverse=True)[:4]
            st.markdown(f'<div class="section-title">Top {esc(track)} matches</div>',
                        unsafe_allow_html=True)
            if not items:
                st.caption("No jobs yet. Press **Refresh jobs** on the Job Board.")
            for j in items:
                with st.container(border=True):
                    sal = chip(f"₹ up to {j['salary_lpa']:.1f} LPA", "c-green") if j.get("salary_lpa") else ""
                    a, b = st.columns([6, 1])
                    a.markdown(
                        f'<div class="jc">{company_logo(j["company"])}<div>'
                        f'<p class="jc-title">{esc(j["title"])}</p>'
                        f'<p class="jc-meta"><span>{esc(j["company"])}</span>'
                        f'<span>📍 {esc(j["city"])}</span><span>{esc(j["source"]).title()}</span></p>'
                        f'{sal}{chip(j["work_mode"].title())}</div></div>', unsafe_allow_html=True)
                    b.markdown(score_ring(j["match_score"]), unsafe_allow_html=True)
    with right:
        with st.container(border=True):
            st.markdown('<div class="section-title">Application pipeline</div>',
                        unsafe_allow_html=True)
            if apps:
                order = [s for s in db.STATUSES if s in counts.index]
                st.bar_chart(counts.reindex(order), color="#6366F1", height=220)
            else:
                st.caption("No applications yet.")
        due = [a for a in apps if a["status"] in ("Applied", "Viewed") and a["last_update_at"]
               and a["last_update_at"] < db.now() - timedelta(days=cfg.get("follow_up_days", 7))]
        if due:
            with st.container(border=True):
                st.markdown('<div class="section-title">Follow up</div>', unsafe_allow_html=True)
                for a in due[:6]:
                    st.markdown(f"**{esc(a['company'])}** · {esc(a['title'])} "
                                f"<span class='muted'>({ago(a['last_update_at'])})</span>",
                                unsafe_allow_html=True)
        if U.get("role") != "admin":
            return
        with st.container(border=True):
            st.markdown('<div class="section-title">Team</div>', unsafe_allow_html=True)
            rows = []
            for u in db.list_users():
                ua = db.list_applications(u["id"])
                rows.append({"Member": u["name"], "New jobs": len(db.user_feed(u["id"], ("New",))),
                             "Applied": len(ua),
                             "Interviews": sum(a["status"] == "Interview" for a in ua)})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def portal_links(U):
    with st.expander("Search directly on LinkedIn, Naukri, Indeed and more with your filters",
                     icon=":material/travel_explore:"):
        st.caption(f"Past {cfg.get('hours_old', 24)}h · "
                   f"{', '.join(cfg.get('experience_levels', []))} · "
                   f"{', '.join(cfg.get('workplace_types', []))} · "
                   f"{cfg.get('distance_miles')} mi radius")
        c1, c2, c3 = st.columns([2, 2, 1])
        cities = U["cities"] or all_cities(cfg)
        city = c1.selectbox("City", cities, key="pl_city",
                            format_func=lambda c: f"{c} ({STATE_OF.get(c, '')})")
        role = c2.selectbox("Role", user_roles(U) + ["(type your own)"], key="pl_role")
        if role == "(type your own)":
            role = c2.text_input("Keywords", "artificial intelligence engineer", key="pl_kw")
        easy = c3.toggle("Easy Apply", key="pl_easy")
        cols = st.columns(6)
        cols[0].link_button("LinkedIn", links.linkedin(role, city, cfg, easy), width="stretch")
        for col, name in zip(cols[1:5], ["Naukri", "Indeed", "Foundit", "Google Jobs"]):
            col.link_button(name, links.PORTALS[name](role, city, cfg), width="stretch")
        cols[5].link_button("Hiring posts", links.linkedin_posts(role, city), width="stretch")


def page_jobs(U):
    hero("Job Board", "Fresh openings matched to your resume · updated every morning")
    a, b, c = st.columns([2, 2, 3])
    if a.button("Refresh jobs", type="primary", icon=":material/bolt:", width="stretch",
                disabled=fetchers.STATUS["running"],
                help="Fast search: your top roles in your top 2 cities, all portals in parallel"):
        fetchers.start_background(cfg, quick_plan(U))
        st.rerun()
    if b.button("Full search", icon=":material/travel_explore:", width="stretch",
                disabled=fetchers.STATUS["running"],
                help="Today's full plan for all users (takes longer, runs in background)"):
        fetchers.start_background(cfg, fetchers.plan_searches(cfg))
        st.rerun()
    c.markdown(f"<div class='muted' style='padding-top:8px'>Last update: "
               f"{db.get_setting('last_fetch', db.get_setting('last_daily_run', 'never'))} UTC</div>",
               unsafe_allow_html=True)
    fetch_progress()
    portal_links(U)

    jobs = db.user_feed(U["id"], ("New", "Saved"))
    if not jobs:
        st.info("No jobs yet. Press **Refresh jobs**: results start appearing within a minute.")
        return
    job_cities = sorted({j["city"] for j in jobs})
    with st.container(border=True):
        track_sel = st.pills("Track", U["tracks"], selection_mode="multi",
                             default=U["tracks"], key="trk") or U["tracks"]
        f1, f2, f3, f4 = st.columns([3, 2, 2, 2])
        pri = [c for c in cfg["priority_cities"] if c in job_cities]
        cities = f1.multiselect("City", job_cities, default=pri or None,
                                format_func=lambda c: f"{c} ({STATE_OF.get(c, 'Other')})")
        modes = f2.multiselect("Work mode", ["onsite", "hybrid", "unknown", "remote"],
                               default=["onsite", "hybrid", "unknown"],
                               format_func=str.title)
        sources = f3.multiselect("Portal", sorted({j["source"] for j in jobs}),
                                 format_func=str.title)
        min_score = f4.slider("Min match %", 0, 100, 0, 5)
        topic_names = list((cfg.get("topic_keywords") or {}).keys())
        picked = st.pills("Topics", topic_names, selection_mode="multi", key="topics") or []
        g1, g2, g3, g4 = st.columns([3, 2, 2, 2])
        q = g1.text_input("Search", "", placeholder="Title, company or skill",
                          label_visibility="collapsed")
        hours = g2.selectbox("Posted within", [24, 48, 72, 168, 720], index=1,
                             format_func=lambda h: f"Last {h // 24} day(s)",
                             label_visibility="collapsed")
        only_saved = g3.toggle("Saved only")
        entry_only = g4.toggle(f"Entry level (≤{cfg.get('max_experience_years', 2)} yrs)",
                               value=True)
        if "Non-IT" in track_sel:
            default_min = float(U.get("min_salary_lpa") or
                                cfg["tracks"].get("Non-IT", {}).get("min_salary_lpa", 4))
            s1, s2 = st.columns([3, 2])
            min_sal = s1.slider("Non-IT minimum salary (LPA)", 0.0, 20.0, default_min, 0.5)
            show_unknown = s2.toggle("Include Non-IT jobs without salary", value=False)

    cutoff = db.now() - timedelta(hours=hours)
    res = []
    for j in jobs:
        if j["category"] not in track_sel:
            continue
        if j["category"] == "Non-IT":
            if j.get("salary_lpa") is None and not show_unknown:
                continue
            if j.get("salary_lpa") is not None and j["salary_lpa"] < min_sal:
                continue
        if cities and j["city"] not in cities:
            continue
        if modes and j["work_mode"] not in modes:
            continue
        if sources and j["source"] not in sources:
            continue
        if min_score and (j["match_score"] or 0) < min_score:
            continue
        if only_saved and j["status"] != "Saved":
            continue
        if picked and not set(picked) & set((j.get("topics") or "").split(", ")):
            continue
        if entry_only and j.get("min_exp") is not None and \
                j["min_exp"] > cfg.get("max_experience_years", 2):
            continue
        t = j["posted_at"] or j["fetched_at"]
        if t and t < cutoff:
            continue
        if q and q.lower() not in f"{j['title']} {j['company']} {j['description']}".lower():
            continue
        res.append(j)

    if "Non-IT" in track_sel:
        res.sort(key=lambda j: (j["category"] == "Non-IT",
                                -((j.get("salary_lpa") or 0) if j["category"] == "Non-IT"
                                  else (j["match_score"] or 0))))
    per = 15
    pages = max(1, (len(res) + per - 1) // per)
    h1, h2 = st.columns([4, 1])
    h1.markdown(f'<div class="section-title">{len(res)} jobs</div>', unsafe_allow_html=True)
    page = h2.number_input("Page", 1, pages, 1, label_visibility="collapsed") if pages > 1 else 1
    for j in res[(page - 1) * per: page * per]:
        with st.container(border=True):
            a, s, b = st.columns([6, 1, 2])
            posted = j["posted_at"].strftime("%d %b") if j["posted_at"] else ago(j["fetched_at"])
            sal = chip(f"₹ up to {j['salary_lpa']:.1f} LPA", "c-green") if j.get("salary_lpa") else ""
            exp_cls = "c-green" if j.get("min_exp") is not None and j["min_exp"] <= 1 else ""
            a.markdown(
                f'<div class="jc">{company_logo(j["company"])}<div>'
                f'<p class="jc-title">{esc(j["title"])}</p>'
                f'<p class="jc-meta"><span>🏢 {esc(j["company"] or "—")}</span>'
                f'<span>📍 {esc(j["location"])}</span><span>🕒 {esc(posted)}</span>'
                f'<span>via {esc(j["source"]).title()}</span></p>'
                f'{chip(j["category"], TRACK_CHIP.get(j["category"], ""))}{sal}'
                f'{chip(j["work_mode"].title())}{chip(exp_label(j.get("min_exp")), exp_cls)}'
                f'{"".join(chip(t, "c-violet") for t in (j.get("topics") or "").split(", ") if t)}'
                f'{chip("Saved", "c-amber") if j["status"] == "Saved" else ""}'
                f'{chip("✉ " + j["recruiter_email"], "c-blue") if j["recruiter_email"] else ""}'
                f'</div></div>', unsafe_allow_html=True)
            if j["missing"]:
                a.markdown(f'<span class="muted">Skills to add: {esc(j["missing"])}</span>',
                           unsafe_allow_html=True)
            s.markdown(score_ring(j["match_score"]), unsafe_allow_html=True)
            if j["url"]:
                b.link_button("Apply", j["url"], type="primary", width="stretch",
                              icon=":material/open_in_new:")
            b1, b2, b3 = b.columns(3)
            if b1.button("", key=f"ap{j['id']}", help="Mark as applied", icon=":material/check:"):
                db.add_application(U["id"], {"job_id": j["id"], "title": j["title"],
                                             "company": j["company"], "location": j["city"],
                                             "platform": j["source"], "url": j["url"]})
                db.set_user_job(U["id"], j["id"], status="Applied")
                st.toast(f"Added to Applications: {j['company']}", icon="✅")
                st.rerun()
            if b2.button("", key=f"sv{j['id']}", help="Save / unsave",
                         icon=":material/bookmark:" if j["status"] == "Saved"
                         else ":material/bookmark_border:"):
                db.set_user_job(U["id"], j["id"],
                                status="New" if j["status"] == "Saved" else "Saved")
                st.rerun()
            if b3.button("", key=f"hd{j['id']}", help="Not interested",
                         icon=":material/visibility_off:"):
                db.set_user_job(U["id"], j["id"], status="Hidden")
                st.rerun()
            with st.expander("Job description · AI match · tailored resume · HR email"):
                st.markdown((j["description"] or "Description will appear after the next refresh.")[:6000])
                st.divider()
                job_tools(U, j, f"j{j['id']}")


def page_posts(U):
    hero("Recruiter Posts", "Hiring posts from recruiters, with their contact details in one place")
    all_posts = db.list_posts(U["id"])
    n_email = sum(bool(p["recruiter_email"]) for p in all_posts)
    k = st.columns(4)
    k[0].metric("Total posts", len(all_posts))
    k[1].metric("With HR email", n_email)
    k[2].metric("Emailed", sum(p["status"] == "Emailed" for p in all_posts))
    k[3].metric("Applied", sum(p["status"] == "Applied" for p in all_posts))

    t1, t2, t3, t4, t5 = st.columns([2.2, 1.6, 1.4, 1.4, 1.2])
    q = t1.text_input("Search", placeholder="Role, company, city or skill",
                      label_visibility="collapsed")
    status_f = t2.multiselect("Status", ["New", "Emailed", "Applied"],
                              placeholder="All statuses", label_visibility="collapsed")
    only_email = t3.toggle("Has HR email")
    view = t4.segmented_control("View", ["Cards", "Table"], default="Cards",
                                label_visibility="collapsed") or "Cards"
    with t5.popover("Add post", icon=":material/add:", width="stretch"):
        with st.form("post_form", clear_on_submit=True, border=False):
            text = st.text_area("Paste the post", height=160,
                                placeholder="We're hiring! Python Developer | Hyderabad | 0-2 yrs | "
                                            "Share your CV to hr@company.com")
            url = st.text_input("Post link (optional)")
            if st.form_submit_button("Save", type="primary") and text.strip():
                p = resume.extract_post(text)
                p["post_url"] = url
                db.add_post(U["id"], p)
                st.rerun()

    posts = [p for p in all_posts
             if (not status_f or p["status"] in status_f)
             and (not only_email or p["recruiter_email"])
             and (not q or q.lower() in " ".join(str(p[x] or "") for x in
                                                 ("role", "company", "location", "skills",
                                                  "post_text")).lower())]
    if not all_posts:
        with st.container(border=True):
            st.markdown('<div class="section-title">No recruiter posts yet</div>'
                        '<p class="muted">When you see a LinkedIn post like "We\'re hiring, '
                        'send your CV to hr@...", press <b>Add post</b> and paste it. '
                        'Use <b>Hiring posts</b> on the Job Board to find them on LinkedIn.</p>',
                        unsafe_allow_html=True)
        return
    st.markdown(f'<div class="section-title">{len(posts)} posts</div>', unsafe_allow_html=True)

    if view == "Table":
        df = pd.DataFrame([{"Role": p["role"], "Company": p["company"], "City": p["location"],
                            "Recruiter": p["recruiter_name"], "HR email": p["recruiter_email"],
                            "Phone": p["recruiter_phone"], "Experience": p["experience"],
                            "Status": p["status"], "Added": p["created_at"],
                            "Link": p["post_url"] or None} for p in posts])
        st.dataframe(df, hide_index=True, width="stretch", height=520,
                     column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open"),
                                    "Added": st.column_config.DatetimeColumn(format="DD MMM, HH:mm")})
        return

    grid = st.columns(2, gap="medium")
    for i, p in enumerate(posts):
        with grid[i % 2].container(border=True):
            st.markdown(
                f'<div class="jc">{company_logo(p["company"] or p["role"])}<div>'
                f'<p class="jc-title">{esc(p["role"] or "Role not clear")}</p>'
                f'<p class="jc-meta"><span>🏢 {esc(p["company"] or "—")}</span>'
                f'<span>📍 {esc(p["location"] or "—")}</span>'
                f'{"<span>" + esc(p["experience"]) + "</span>" if p["experience"] else ""}</p>'
                f'{chip("✉ " + p["recruiter_email"], "c-blue") if p["recruiter_email"] else chip("No email", "c-amber")}'
                f'{chip("☎ " + p["recruiter_phone"]) if p["recruiter_phone"] else ""}'
                f'{chip(p["status"], "c-green" if p["status"] != "New" else "")}</div></div>',
                unsafe_allow_html=True)
            c1, c2, c3 = st.columns(3)
            if p["post_url"]:
                c1.link_button("Post", p["post_url"], width="stretch", icon=":material/open_in_new:")
            if c2.button("Applied", key=f"pa{p['id']}", icon=":material/check:", width="stretch"):
                db.add_application(U["id"], {"post_id": p["id"],
                                             "title": p["role"] or "Unknown role",
                                             "company": p["company"] or "Unknown",
                                             "location": p["location"],
                                             "platform": "LinkedIn post / email",
                                             "url": p["post_url"]})
                db.set_post(p["id"], status="Applied")
                st.rerun()
            if c3.button("Hide", key=f"ph{p['id']}", icon=":material/visibility_off:",
                         width="stretch"):
                db.set_post(p["id"], status="Hidden")
                st.rerun()
            with st.expander("Email HR · tailored resume · match"):
                st.caption(p["post_text"][:600])
                job = {"title": p["role"] or "", "company": p["company"] or "",
                       "location": p["location"] or "", "description": p["post_text"],
                       "recruiter_email": p["recruiter_email"] or ""}
                if job_tools(U, job, f"p{p['id']}") == "sent":
                    db.set_post(p["id"], status="Emailed")


def page_applications(U):
    hero("Applications", "Every application in one place · statuses update from your Gmail")
    apps = db.list_applications(U["id"])
    counts = pd.Series([a["status"] for a in apps]).value_counts() if apps else {}
    cols = st.columns(len(db.STATUSES))
    for c, s in zip(cols, db.STATUSES):
        c.metric(s, int(counts.get(s, 0)) if len(apps) else 0)

    with st.expander("Add an application manually (company website, referral, walk-in...)",
                     icon=":material/add:"):
        with st.form("add_app", clear_on_submit=True, border=False):
            x1, x2, x3 = st.columns(3)
            company = x1.text_input("Company *")
            title = x2.text_input("Job title *")
            location = x3.selectbox("City", all_cities(cfg) + ["Other"])
            y1, y2, y3 = st.columns(3)
            platform = y1.selectbox("Platform", ["LinkedIn", "Naukri", "Indeed", "Company website",
                                                 "Email to HR", "Referral", "Walk-in", "Foundit",
                                                 "Other"])
            status = y2.selectbox("Status", db.STATUSES)
            url = y3.text_input("Job link")
            notes = st.text_input("Notes")
            if st.form_submit_button("Add", type="primary") and company and title:
                db.add_application(U["id"], {"company": company, "title": title,
                                             "location": location, "platform": platform,
                                             "status": status, "url": url, "notes": notes})
                st.rerun()

    if not apps:
        st.info("When you apply for a job, press ✓ on it in the Job Board and it appears here.")
        return
    f1, f2 = st.columns([3, 2])
    show = f1.multiselect("Show statuses", db.STATUSES,
                          default=[s for s in db.STATUSES if s not in ("Rejected", "No response")])
    q = f2.text_input("Search company / title")
    for a in apps:
        if show and a["status"] not in show:
            continue
        if q and q.lower() not in f"{a['company']} {a['title']}".lower():
            continue
        with st.container(border=True):
            l, r = st.columns([5, 2])
            l.markdown(
                f'<div class="jc">{company_logo(a["company"])}<div>'
                f'<p class="jc-title">{esc(a["title"])}</p>'
                f'<p class="jc-meta"><span>🏢 {esc(a["company"])}</span>'
                f'<span>📍 {esc(a["location"] or "—")}</span>'
                f'<span>via {esc(a["platform"] or "—")}</span>'
                f'<span>Applied {a["applied_at"]:%d %b %Y}</span></p>'
                f'{chip(a["status"], STATUS_CHIP.get(a["status"], ""))}'
                f'<span class="muted">Updated {ago(a["last_update_at"])}</span></div></div>',
                unsafe_allow_html=True)
            idx = db.STATUSES.index(a["status"]) if a["status"] in db.STATUSES else 0
            new_status = r.selectbox("Status", db.STATUSES, index=idx, key=f"st{a['id']}",
                                     label_visibility="collapsed")
            if new_status != a["status"]:
                db.set_application_status(a["id"], new_status, "Changed manually")
                st.rerun()
            if a["url"]:
                r.link_button("Open job", a["url"], width="stretch", icon=":material/open_in_new:")
            with st.expander("Log a call or update · timeline · notes"):
                with st.form(f"log{a['id']}", clear_on_submit=True, border=False):
                    k1, k2 = st.columns([1, 3])
                    kind = k1.selectbox("Type", ["call", "email", "manual"], key=f"k{a['id']}")
                    msg = k2.text_input("What happened?",
                                        placeholder="HR called, technical interview Monday 11 AM")
                    st2 = st.selectbox("New status", db.STATUSES, index=idx, key=f"ns{a['id']}")
                    if st.form_submit_button("Save update") and msg:
                        db.set_application_status(a["id"], st2, msg, kind)
                        st.rerun()
                notes = st.text_area("Notes", a["notes"] or "", key=f"nt{a['id']}")
                if notes != (a["notes"] or "") and st.button("Save notes", key=f"sn{a['id']}"):
                    db.update_application(a["id"], notes=notes)
                    st.rerun()
                for u in db.list_updates(a["id"]):
                    icon = {"email": "📧", "call": "📞", "system": "⚙️"}.get(u["kind"], "✏️")
                    st.markdown(f'<span class="muted">{u["created_at"]:%d %b %H:%M}</span> '
                                f'{icon} **{esc(u["status"])}** – {esc(u["message"])}',
                                unsafe_allow_html=True)
                if st.button("Delete application", key=f"del{a['id']}", icon=":material/delete:"):
                    db.delete_application(a["id"])
                    st.rerun()


def page_resume(U):
    hero("Resume Studio", "Upload once. Every job gets a match score, and the AI can tailor "
                          "your resume for each role.")
    r, profile = get_profile(U["id"])
    with st.container(border=True):
        up = st.file_uploader("Upload resume (PDF or DOCX)", type=["pdf", "docx", "txt"])
        if up and st.button("Analyse resume", type="primary", icon=":material/auto_awesome:"):
            with st.spinner("Reading your resume..."):
                text = resume.read_file(up.name, up.getvalue())
                if len(text) < 100:
                    st.error("Could not read text from this file. If it's a scanned PDF, "
                             "upload the DOCX version instead.")
                    return
                prof = resume.parse_profile(text)
                db.save_resume(U["id"], text, json.dumps(prof.get("skills", [])),
                               json.dumps(prof), up.name)
                n = fetchers.rescore_user(U["id"], cfg)
            st.success(f"Resume saved. Match scores updated for {n} jobs.")
            st.rerun()
    if not r:
        return
    st.caption(f"Current file: **{r['file_name']}** · updated {ago(r['updated_at'])}")
    a, b = st.columns(2, gap="large")
    with a:
        with st.container(border=True):
            st.markdown(f'<div class="section-title">{esc(profile.get("name") or "Profile")}</div>',
                        unsafe_allow_html=True)
            for k in ("email", "phone", "location", "years_experience"):
                if profile.get(k) not in (None, ""):
                    st.write(f"**{k.replace('_', ' ').title()}:** {profile[k]}")
            if profile.get("titles"):
                st.write("**Suggested titles:** " + ", ".join(profile["titles"]))
            if profile.get("summary"):
                st.write(profile["summary"])
    with b:
        with st.container(border=True):
            st.markdown('<div class="section-title">Detected skills</div>', unsafe_allow_html=True)
            skills = json.loads(r["skills"] or "[]")
            st.markdown("".join(chip(s, "c-blue") for s in skills), unsafe_allow_html=True)
            extra = st.text_input("Add skills the parser missed (comma separated)")
            if extra and st.button("Add skills"):
                new = sorted(set(skills) | {s.strip().lower() for s in extra.split(",") if s.strip()})
                profile["skills"] = new
                db.save_resume(U["id"], r["text"], json.dumps(new), json.dumps(profile),
                               r["file_name"])
                fetchers.rescore_user(U["id"], cfg)
                st.rerun()
    with st.expander("Resume text"):
        st.text(r["text"][:8000])


ROLE_FIELDS_HELP = "Empty = all roles of the chosen tracks"


def prefs_fields(u: dict, key: str):
    """Job preferences (used by both admin and the member's own profile)."""
    tracks = st.multiselect("Job tracks", TRACKS, default=u.get("tracks") or ["IT"], key=f"tk{key}")
    options = list(dict.fromkeys(r for t in TRACKS for r in track_roles(cfg, t)))
    roles = st.multiselect("Roles", options, help=ROLE_FIELDS_HELP, key=f"rl{key}",
                           default=[r for r in (u.get("roles") or []) if r in options])
    cities = st.multiselect("Cities (empty = all · Non-IT is Hyderabad & Bangalore only)",
                            all_cities(cfg), key=f"ct{key}",
                            default=[c for c in (u.get("cities") or []) if c in all_cities(cfg)])
    d1, d2 = st.columns(2)
    min_sal = d1.number_input("Non-IT minimum salary (LPA)", 0.0, 50.0, key=f"ms{key}",
                              value=float(u.get("min_salary_lpa") or
                                          cfg["tracks"].get("Non-IT", {}).get("min_salary_lpa", 4)),
                              step=0.5)
    tg = d2.text_input("Telegram chat id (daily alerts, optional)", key=f"tg{key}",
                       value=u.get("telegram_chat_id") or "")
    return {"tracks": tracks, "roles": roles, "cities": cities, "min_salary_lpa": min_sal,
            "telegram_chat_id": tg.strip()}


def account_form(u: dict | None, key: str, admin_view: bool = True):
    """Admin: create or edit a member account."""
    u = u or {}
    new = not u.get("id")
    with st.form(f"af{key}", border=False):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Full name *", u.get("name", ""))
        username = c2.text_input("Username *", u.get("username") or "")
        email = c3.text_input("Email (login + Gmail sync)", u.get("email") or "",
                              placeholder="you@gmail.com, second@gmail.com")
        p1, p2 = st.columns(2)
        pw = p1.text_input("Password *" if new else "New password (empty = keep)", type="password")
        role = p2.selectbox("Role", ["member", "admin"],
                            index=1 if u.get("role") == "admin" else 0)
        prefs = prefs_fields(u, key)
        if st.form_submit_button("Create member" if new else "Save changes", type="primary"):
            uname = username.strip().lower()
            other = db.find_login(uname)
            if not name or not uname or not prefs["tracks"]:
                st.error("Name, username and at least one track are required.")
                return None
            if other and other["id"] != u.get("id"):
                st.error("That username or email is already used.")
                return None
            if new and len(pw) < 6:
                st.error("Password must be at least 6 characters.")
                return None
            data = {"name": name.strip(), "username": uname, "email": email.strip(),
                    "role": role, **prefs}
            if pw:
                data["password_hash"] = security.hash_password(pw)
            uid = db.save_user(data, u.get("id"))
            fetchers.rescore_user(uid, cfg)
            return uid
    return None


def page_team(U):
    hero("Team", "Admin · create member accounts, reset passwords and see everyone's progress")
    users = db.list_users()
    k = st.columns(4)
    k[0].metric("Members", len(users))
    k[1].metric("With resume", sum(bool(db.get_resume(u["id"])) for u in users))
    k[2].metric("Gmail linked", sum(mailer.configured(u["email"]) for u in users))
    k[3].metric("Applications", len(db.list_applications()))
    st.write("")
    for u in users:
        ua = db.list_applications(u["id"])
        with st.container(border=True):
            a, m, b = st.columns([4, 3, 1])
            has_cv = db.get_resume(u["id"])
            a.markdown(
                f'<div class="jc">{company_logo(u["name"])}<div>'
                f'<p class="jc-title">{esc(u["name"])} '
                f'{chip("Admin", "c-violet") if u.get("role") == "admin" else ""}</p>'
                f'<p class="jc-meta"><span>@{esc(u.get("username") or "no-username")}</span>'
                f'<span>{esc(u["email"] or "No email")}</span></p>'
                + "".join(chip(t, TRACK_CHIP.get(t, "")) for t in u["tracks"])
                + chip("Resume ✓" if has_cv else "No resume", "c-green" if has_cv else "c-amber")
                + chip(f"{len(mailer.linked(u['email']))} Gmail linked" if mailer.configured(u["email"])
                       else "Gmail not linked", "c-green" if mailer.configured(u["email"]) else "")
                + chip("Can log in" if u.get("password_hash") else "No password yet",
                       "" if u.get("password_hash") else "c-red")
                + "</div></div>", unsafe_allow_html=True)
            m.markdown(f"**{len(ua)}** applied · **{sum(x['status'] == 'Interview' for x in ua)}** "
                       f"interviews · **{len(db.user_feed(u['id'], ('New',)))}** new jobs")
            if u["id"] != U["id"] and b.button("", key=f"du{u['id']}", help="Delete member",
                                               icon=":material/delete:"):
                st.session_state[f"confirm_del{u['id']}"] = True
            if st.session_state.get(f"confirm_del{u['id']}"):
                st.warning(f"Delete {u['name']} and all their data?")
                if st.button("Yes, delete", key=f"dy{u['id']}"):
                    db.delete_user(u["id"])
                    st.session_state.pop(f"confirm_del{u['id']}", None)
                    st.rerun()
            with st.expander("Edit account · reset password"):
                if account_form(u, f"e{u['id']}"):
                    st.success("Saved.")
                    st.rerun()
    with st.container(border=True):
        st.markdown('<div class="section-title">Invite people</div>', unsafe_allow_html=True)
        i1, i2, i3 = st.columns([2, 1, 1])
        i1.markdown(f"Invite code: <code style='font-size:1.1rem'>{esc(invite_code())}</code>"
                    "<br><span class='muted'>Share the app link and this code. They open "
                    "<b>Create account</b> on the sign-in page.</span>", unsafe_allow_html=True)
        if i2.button("New code", icon=":material/refresh:", disabled=bool(env("SIGNUP_CODE"))):
            db.set_setting("invite_code", secrets.token_hex(3).upper())
            st.rerun()
        open_now = i3.toggle("Sign-ups open", value=signups_open())
        if open_now != signups_open():
            db.set_setting("signups_open", "1" if open_now else "0")
            st.rerun()
    with st.container(border=True):
        st.markdown('<div class="section-title">Add member</div>'
                    '<p class="muted">Create the account, then share the username and password '
                    'with your friend. They can change the password in My Profile.</p>',
                    unsafe_allow_html=True)
        if account_form(None, "new"):
            st.success("Member created.")
            st.rerun()


def invite_code() -> str:
    """Code a new person must enter to create an account (admin shares it)."""
    code = env("SIGNUP_CODE") or db.get_setting("invite_code")
    if not code:
        code = secrets.token_hex(3).upper()
        db.set_setting("invite_code", code)
    return code


def signups_open() -> bool:
    return db.get_setting("signups_open", "1") == "1"


def step_card(n: int, title: str, body: str, done: bool = False):
    color = "#10B981" if done else "#6366F1"
    mark = "✓" if done else str(n)
    st.markdown(
        f'<div style="display:flex;gap:14px;align-items:flex-start;margin:4px 0 2px 0">'
        f'<div style="min-width:30px;height:30px;border-radius:50%;background:{color};color:#fff;'
        f'display:flex;align-items:center;justify-content:center;font-weight:700">{mark}</div>'
        f'<div><div style="font-weight:600;color:#0F172A">{title}</div>'
        f'<div class="muted" style="font-size:.9rem">{body}</div></div></div>',
        unsafe_allow_html=True)


def page_profile(U):
    hero("My Profile", "Your own settings: job preferences, Gmail, AI key and password")
    saved_gmail = json.loads(security.decrypt(U.get("gmail_secrets")) or "{}")
    keys = json.loads(security.decrypt(U.get("api_secrets")) or "{}")
    t1, t2, t3, t4 = st.tabs(["① Job preferences", "② Gmail connection", "③ AI key",
                              "④ Password"])

    # ---------------- job preferences
    with t1:
        with st.form("prefs", border=False):
            prefs = prefs_fields(U, "me")
            if st.form_submit_button("Save preferences", type="primary"):
                if not prefs["tracks"]:
                    st.error("Choose at least one track.")
                else:
                    db.save_user({**prefs, "prefs_done": 1}, U["id"])
                    n = fetchers.rescore_user(U["id"], cfg)
                    st.success(f"Saved. Your Job Board now has {n} matching jobs.")

    # ---------------- Gmail
    with t2:
        st.markdown("Linking Gmail lets the app **update your application statuses** from "
                    "recruiter emails and **send HR emails** from your address. "
                    "It takes about 3 minutes.")
        with st.container(border=True):
            step_card(1, "Turn on 2-Step Verification",
                      "Sign in with the Gmail you use for job applications. Open the link, "
                      "click <b>2-Step Verification</b> and turn it on with your phone.")
            st.link_button("Open Google Security", "https://myaccount.google.com/security",
                           icon=":material/open_in_new:")
            step_card(2, "Create an App Password",
                      "Open the link. In <b>App name</b> type <b>CareerPilot</b> and click "
                      "<b>Create</b>. Google shows a 16-letter password, like "
                      "<code>abcd efgh ijkl mnop</code>. Copy it (it's only shown once).")
            st.link_button("Open App Passwords", "https://myaccount.google.com/apppasswords",
                           icon=":material/open_in_new:")
            step_card(3, "Paste it here and connect",
                      "The app tests the connection before saving. Spaces are fine.",
                      done=bool(saved_gmail))
            with st.form("gmail_add", clear_on_submit=True, border=False):
                g1, g2 = st.columns(2)
                addr = g1.text_input("Gmail address", placeholder="you@gmail.com")
                apw = g2.text_input("16-letter App Password", type="password")
                if st.form_submit_button("Connect Gmail", type="primary", icon=":material/link:"):
                    addr = addr.strip().lower()
                    if not (addr and apw):
                        st.error("Fill in both fields.")
                    else:
                        with st.spinner("Testing connection..."):
                            ok, msg = mailer.test_login(addr, apw)
                        if ok:
                            saved_gmail[addr] = apw.replace(" ", "")
                            emails = list(dict.fromkeys(mailer.addresses(U["email"]) + [addr]))
                            db.save_user({"gmail_secrets": security.encrypt(json.dumps(saved_gmail)),
                                          "email": ", ".join(emails)}, U["id"])
                            st.success(f"{addr} connected.")
                            st.rerun()
                        else:
                            st.error("Could not connect. Check the troubleshooting tips below. "
                                     f"(Google said: {msg})")
            step_card(4, "Done: statuses update by themselves",
                      "Every morning the app reads new recruiter emails. You can also sync now.",
                      done=bool(saved_gmail))
        if saved_gmail:
            st.markdown('<div class="section-title">Connected accounts</div>',
                        unsafe_allow_html=True)
            for a in list(saved_gmail):
                c1, c2 = st.columns([4, 1])
                c1.markdown(f"🟢 **{esc(a)}**")
                if c2.button("Remove", key=f"rm_{a}"):
                    saved_gmail.pop(a)
                    emails = [e for e in mailer.addresses(U["email"]) if e != a]
                    db.save_user({"gmail_secrets": security.encrypt(json.dumps(saved_gmail))
                                  if saved_gmail else None, "email": ", ".join(emails)}, U["id"])
                    st.rerun()
            if st.button("Sync my Gmail now", icon=":material/sync:"):
                out = []
                with st.spinner("Reading emails..."):
                    try:
                        mailer.sync_inbox(U, days=7, log=out.append)
                    except Exception as e:
                        out.append(f"Error: {e}")
                st.code("\n".join(out))
        with st.expander("Troubleshooting"):
            st.markdown(
                "- **\"The setting you are looking for is not available\"** on App Passwords: "
                "2-Step Verification is still off. Finish step 1 first. Work or school Google "
                "accounts may not allow App Passwords, so use a personal Gmail.\n"
                "- **\"Invalid credentials\"**: copy the App Password again (not your normal "
                "Gmail password), or create a new one.\n"
                "- **Gmail asks about IMAP**: Gmail → Settings → See all settings → "
                "Forwarding and POP/IMAP → Enable IMAP.\n"
                "- **To stop access at any time**: press Remove here, or delete *CareerPilot* "
                "in Google App Passwords.")
        st.caption("Your App Password is stored encrypted. It is only used to read job-related "
                   "emails (read-only) and to send emails you approve.")

    # ---------------- AI key
    with t3:
        st.markdown("Your own **free** AI key powers **tailored resumes, HR emails and deep "
                    "matching**. With your own key, your usage never uses up someone else's limit.")
        with st.container(border=True):
            step_card(1, "Open Google AI Studio",
                      "Sign in with any Google account. It's free and needs no card.")
            st.link_button("Open AI Studio API keys", "https://aistudio.google.com/apikey",
                           icon=":material/open_in_new:")
            step_card(2, "Create an API key",
                      "Click <b>Create API key</b> (choose any project, or let it create one). "
                      "Copy the key. It starts with <code>AIza…</code>.")
            step_card(3, "Paste it here and save",
                      "The app tests it straight away.", done=bool(keys.get("GEMINI_API_KEY")))
            with st.form("ai_keys", clear_on_submit=True, border=False):
                k1, k2 = st.columns(2)
                g = k1.text_input("Gemini API key", type="password",
                                  placeholder="AIza… (empty = keep current)")
                q = k2.text_input("Groq API key (optional backup)", type="password",
                                  placeholder="gsk_… (empty = keep current)")
                c1, c2 = st.columns([1, 4])
                if c1.form_submit_button("Save & test", type="primary"):
                    if g.strip():
                        keys["GEMINI_API_KEY"] = g.strip()
                    if q.strip():
                        keys["GROQ_API_KEY"] = q.strip()
                    db.save_user({"api_secrets": security.encrypt(json.dumps(keys))}, U["id"])
                    llm.use_keys(keys)
                    try:
                        llm.ask("Reply with OK")
                        st.success("Saved and tested: AI is working.")
                    except llm.LLMError as e:
                        st.warning(f"Saved, but the test failed: {e}")
                if c2.form_submit_button("Remove my keys"):
                    db.save_user({"api_secrets": None}, U["id"])
                    st.rerun()
        for name, label in (("GEMINI_API_KEY", "Gemini"), ("GROQ_API_KEY", "Groq")):
            st.markdown(f"{'🟢' if keys.get(name) else '⚪'} **{label}** "
                        f"{'saved (…' + keys[name][-4:] + ')' if keys.get(name) else 'not set'}")
        st.caption("Groq backup key (optional): console.groq.com/keys → Create API Key.")

    # ---------------- password
    with t4:
        with st.form("pw", clear_on_submit=True, border=False):
            cur = st.text_input("Current password", type="password")
            n1 = st.text_input("New password (min 6 characters)", type="password")
            n2 = st.text_input("Repeat new password", type="password")
            if st.form_submit_button("Change password", type="primary"):
                if not security.verify_password(cur, U.get("password_hash")):
                    st.error("Current password is wrong.")
                elif len(n1) < 6 or n1 != n2:
                    st.error("New passwords must match and be at least 6 characters.")
                else:
                    db.save_user({"password_hash": security.hash_password(n1)}, U["id"])
                    st.success("Password changed.")
        st.caption("Forgot your password? The admin can set a new one in Team.")


def page_sync(U):
    hero("Data Sync", "Admin · job collection, Gmail sync and connections")
    fetch_progress()
    c1, c2 = st.columns(2, gap="large")
    with c1:
        with st.container(border=True):
            st.markdown('<div class="section-title">Connections</div>', unsafe_allow_html=True)
            checks = [
                ("Database", True, env("DATABASE_URL", "SQLite (local)").split("@")[-1][:40]),
                ("AI (Gemini / Groq)", llm.available(), env("LLM_PROVIDER", "gemini").title()),
                ("Gmail", bool(mailer.gmail_accounts()), f"{len(mailer.gmail_accounts())} linked"),
                ("Telegram alerts", bool(env("TELEGRAM_BOT_TOKEN")), ""),
                ("Adzuna (optional)", bool(env("ADZUNA_APP_ID")), ""),
            ]
            for name, ok, detail in checks:
                st.markdown(f"{'🟢' if ok else '⚪'} **{name}** <span class='muted'>{esc(detail)}</span>",
                            unsafe_allow_html=True)
            st.caption(f"Last automatic run: {db.get_setting('last_daily_run', 'never')}")
    with c2:
        with st.container(border=True):
            st.markdown('<div class="section-title">Today\'s automatic plan</div>',
                        unsafe_allow_html=True)
            plan = fetchers.plan_searches(cfg)
            st.caption(f"{len(plan)} searches × {len(cfg['sites'])} portals "
                       f"({', '.join(cfg['sites'])}) · {cfg.get('parallel_workers', 8)} in parallel")
            st.dataframe(pd.DataFrame(plan, columns=["Track", "Role", "City"]),
                         hide_index=True, height=200, width="stretch")

    with st.container(border=True):
        st.markdown('<div class="section-title">Custom search</div>', unsafe_allow_html=True)
        x0, x1, x2 = st.columns([1, 2, 2])
        track = x0.selectbox("Track", TRACKS)
        t_cities = track_cities(cfg, track)
        sel_cities = x1.multiselect("Cities", t_cities,
                                    default=[c for c in cfg["priority_cities"] if c in t_cities][:2])
        roles = track_roles(cfg, track)
        mine = [r for r in user_roles(U) if r in roles]
        sel_roles = x2.multiselect("Roles", roles, default=(mine or roles)[:3])
        if st.button("Start search", type="primary", icon=":material/bolt:",
                     disabled=not (sel_cities and sel_roles) or fetchers.STATUS["running"]):
            fetchers.start_background(cfg, [(track, r, c) for c in sel_cities for r in sel_roles])
            st.rerun()
        if fetchers.STATUS["log"]:
            with st.expander("Activity log"):
                st.code("\n".join(fetchers.STATUS["log"][-25:]))

    with st.container(border=True):
        st.markdown('<div class="section-title">Gmail sync · all members</div>',
                    unsafe_allow_html=True)
        days = st.slider("Check emails from the last N days", 1, 30, 3)
        linked_users = [u for u in db.list_users() if mailer.configured(u.get("email"))]
        st.caption(f"{len(linked_users)} members have Gmail linked. Members link their own "
                   "Gmail in My Profile.")
        if st.button("Sync everyone's Gmail now", icon=":material/mail:",
                     disabled=not linked_users):
            out = []
            with st.spinner("Reading emails..."):
                for u in linked_users:
                    try:
                        mailer.sync_inbox(u, days=days, log=out.append)
                    except Exception as e:
                        out.append(f"{u['name']}: {e}")
            st.code("\n".join(out))
    db.mark_stale_no_response(cfg.get("no_response_days", 21))


# ---------------------------------------------------------------- login
def _do_login(uid):
    st.session_state["uid"] = uid
    st.rerun()


def login_screen():
    st.markdown("""<style>
    section[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] {display:none;}
    .block-container {max-width: 1100px; padding-top: 5vh;}
    .lg-brand {text-align:center; margin-bottom: 6px;}
    .lg-brand h2 {margin: 10px 0 2px 0; font-weight: 700;}
    .lg-brand p {color:#64748B; margin:0;}
    </style>""", unsafe_allow_html=True)
    users = db.list_users()
    _, mid, _ = st.columns([1, 1.25, 1])
    with mid:
        logo = (ASSETS / "icon.svg").read_text()
        st.markdown(f'<div class="lg-brand">{logo}<h2>CareerPilot AI</h2>'
                    f'<p>Job search, matching & application tracking</p></div>',
                    unsafe_allow_html=True)
        st.write("")
        with st.container(border=True):
            if not users:
                st.markdown("#### Create the admin account")
                st.caption("You're the first user. This account manages the team.")
                with st.form("setup", border=False):
                    name = st.text_input("Full name")
                    c1, c2 = st.columns(2)
                    username = c1.text_input("Username")
                    email = c2.text_input("Email")
                    pw = st.text_input("Password (min 6 characters)", type="password")
                    if st.form_submit_button("Create admin & sign in", type="primary",
                                             width="stretch"):
                        if name and username and len(pw) >= 6:
                            uid = db.save_user({"name": name.strip(),
                                                "username": username.strip().lower(),
                                                "email": email.strip(), "role": "admin",
                                                "tracks": ["IT"], "roles": [], "cities": [],
                                                "password_hash": security.hash_password(pw)})
                            invite_code()
                            _do_login(uid)
                        st.error("Fill all fields (password at least 6 characters).")
                return
            if not any(u.get("password_hash") for u in users):
                st.markdown("#### Set up the admin account")
                st.caption("Choose your existing profile. It becomes the admin, and all its data "
                           "is kept.")
                with st.form("claim", border=False):
                    pick = st.selectbox("Your profile", [u["id"] for u in users],
                                        format_func=lambda i: next(u["name"] for u in users
                                                                   if u["id"] == i))
                    username = st.text_input("Username")
                    pw = st.text_input("Password (min 6 characters)", type="password")
                    if st.form_submit_button("Save & sign in", type="primary", width="stretch"):
                        if username and len(pw) >= 6:
                            db.save_user({"username": username.strip().lower(), "role": "admin",
                                          "password_hash": security.hash_password(pw)}, pick)
                            invite_code()
                            _do_login(pick)
                        st.error("Enter a username and a password of at least 6 characters.")
                return

            tab_in, tab_up = st.tabs(["Sign in", "Create account"])
            with tab_in:
                with st.form("login", border=False):
                    login = st.text_input("Username or email")
                    pw = st.text_input("Password", type="password")
                    if st.form_submit_button("Sign in", type="primary", width="stretch"):
                        u = db.find_login(login)
                        if u and security.verify_password(pw, u.get("password_hash")):
                            _do_login(u["id"])
                        st.error("Wrong username/email or password.")
                st.caption("Forgot your password? Ask your admin to reset it.")
            with tab_up:
                if not signups_open():
                    st.info("New sign-ups are closed. Ask your admin to create your account.")
                else:
                    with st.form("signup", border=False):
                        name = st.text_input("Full name")
                        c1, c2 = st.columns(2)
                        username = c1.text_input("Choose a username")
                        email = c2.text_input("Your Gmail")
                        p1, p2 = st.columns(2)
                        pw1 = p1.text_input("Password (min 6)", type="password")
                        pw2 = p2.text_input("Repeat password", type="password")
                        tracks = st.multiselect("What jobs are you looking for?", TRACKS,
                                                default=["IT"])
                        code = st.text_input("Invite code", help="Ask the admin for this code")
                        if st.form_submit_button("Create account", type="primary",
                                                 width="stretch"):
                            uname = username.strip().lower()
                            err = None
                            if not (name and uname and tracks):
                                err = "Fill in your name, username and job type."
                            elif len(pw1) < 6 or pw1 != pw2:
                                err = "Passwords must match and be at least 6 characters."
                            elif code.strip().upper() != invite_code().upper():
                                err = "Wrong invite code. Ask your admin."
                            elif db.find_login(uname) or (email and db.find_login(email)):
                                err = "That username or email is already registered."
                            if err:
                                st.error(err)
                            else:
                                uid = db.save_user({"name": name.strip(), "username": uname,
                                                    "email": email.strip().lower(),
                                                    "role": "member", "tracks": tracks,
                                                    "roles": [], "cities": [],
                                                    "password_hash": security.hash_password(pw1)})
                                fetchers.rescore_user(uid, cfg)
                                _do_login(uid)


# ---------------------------------------------------------------- navigation
st.logo(str(ASSETS / "logo.svg"), icon_image=str(ASSETS / "icon.svg"), size="large")
U = db.get_user(st.session_state["uid"]) if st.session_state.get("uid") else None
if not U:
    st.session_state.pop("uid", None)
    login_screen()
    st.stop()
IS_ADMIN = U.get("role") == "admin"
try:  # this person's own AI keys (My Profile), else the shared .env keys
    llm.use_keys(json.loads(security.decrypt(U.get("api_secrets")) or "{}"))
except ValueError:
    llm.use_keys({})


def _page(fn, title, icon, default=False):
    def runner():
        fn(U)
    runner.__name__ = fn.__name__
    return st.Page(runner, title=title, icon=icon, url_path=fn.__name__.replace("page_", ""),
                   default=default)


sections = {
    "Workspace": [
        _page(page_overview, "Overview", ":material/space_dashboard:", default=True),
        _page(page_jobs, "Job Board", ":material/work:"),
        _page(page_posts, "Recruiter Posts", ":material/campaign:"),
        _page(page_applications, "Applications", ":material/fact_check:"),
        _page(page_resume, "Resume Studio", ":material/description:"),
    ],
    "Account": [_page(page_profile, "My Profile", ":material/person:")],
}
if IS_ADMIN:
    sections["Admin"] = [_page(page_sync, "Data Sync", ":material/sync:"),
                         _page(page_team, "Team", ":material/group:")]
nav = st.navigation(sections)

with st.sidebar:
    st.markdown(
        f'<div style="display:flex;gap:10px;align-items:center;padding:10px 4px 4px 4px;'
        f'border-top:1px solid #E6EAF2;margin-top:8px">{company_logo(U["name"])}'
        f'<div><div style="font-weight:600;color:#0F172A">{esc(U["name"])}</div>'
        f'<div class="muted">@{esc(U.get("username") or "")} · '
        f'{"Admin" if IS_ADMIN else "Member"}</div></div></div>', unsafe_allow_html=True)
    if st.button("Sign out", icon=":material/logout:", width="stretch"):
        st.session_state.clear()
        st.rerun()
    st.caption("CareerPilot AI · v4")
nav.run()
