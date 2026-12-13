"""Collects fresh job openings from free sources and assigns them to each user.

1. JobSpy (free, open-source, no key): LinkedIn, Indeed, Naukri, Google Jobs, Glassdoor.
   Reads PUBLIC job listings only. Never logs in to anyone's account.
2. Adzuna (free developer key, optional).
"""
import datetime as dt
import json
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from . import db, matcher
from .config import all_cities, env, load_config, track_cities, track_roles

TRACK_ORDER = ["AI/ML", "IT", "Non-IT"]


# ---------------- planning ----------------
def todays_cities(cfg: dict, day: dt.date | None = None) -> list[str]:
    """Priority cities every day + a few other cities in rotation."""
    day = day or dt.date.today()
    priority = cfg.get("priority_cities", [])
    others = [c for c in all_cities(cfg) if c not in priority]
    n = cfg.get("rotating_cities_per_day", 3)
    rotating = []
    if others and n:
        start = (day.toordinal() * n) % len(others)
        rotating = [others[(start + i) % len(others)] for i in range(min(n, len(others)))]
    return list(dict.fromkeys(priority + rotating))


def wanted_roles(cfg: dict) -> dict[str, list[str]]:
    """Roles to search per track = union of what users picked (or all, if no users)."""
    users = db.list_users()
    out = {}
    for track in cfg.get("tracks", {}):
        all_r = track_roles(cfg, track)
        if not users:
            out[track] = all_r
            continue
        picked = set()
        for u in users:
            if track in u["tracks"]:
                picked |= set(r for r in (u["roles"] or all_r) if r in all_r)
        if picked:
            out[track] = [r for r in all_r if r in picked]
    return out


def plan_searches(cfg: dict, day: dt.date | None = None) -> list[tuple[str, str, str]]:
    """List of (track, role, city) for today, capped at max_searches_per_day with rotation."""
    day = day or dt.date.today()
    today = todays_cities(cfg, day)
    combos = []
    for track, roles in wanted_roles(cfg).items():
        cities = [c for c in today if c in track_cities(cfg, track)]
        if track == "Non-IT":  # non-IT has its own fixed cities
            cities = track_cities(cfg, track)
        for city in cities:
            for role in roles:
                combos.append((track, role, city))
    # de-duplicate same role+city across tracks (e.g. Python Developer in AI/ML and IT)
    seen, uniq = set(), []
    for c in combos:
        if (c[1], c[2]) not in seen:
            seen.add((c[1], c[2]))
            uniq.append(c)
    cap = cfg.get("max_searches_per_day", 45)
    if len(uniq) <= cap:
        return uniq
    # Fair share: rotate each track's list by day, then take turns between tracks,
    # so AI/ML, IT and Non-IT all get searched every day.
    per_track: dict[str, list] = {}
    for c in uniq:
        per_track.setdefault(c[0], []).append(c)
    for t, lst in per_track.items():
        k = (day.toordinal() * 7) % len(lst)
        per_track[t] = lst[k:] + lst[:k]
    out, i = [], 0
    while len(out) < cap and any(i < len(l) for l in per_track.values()):
        for lst in per_track.values():
            if i < len(lst) and len(out) < cap:
                out.append(lst[i])
        i += 1
    return out


# ---------------- sources ----------------
def _clean(v):
    if v is None:
        return None
    try:
        import pandas as pd
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


_SITE_LIMITS: dict = {}
_SITE_LOCK = threading.Lock()


def _site_sem(site: str, cfg: dict) -> threading.Semaphore:
    """Max parallel requests per portal (keeps each portal happy, avoids blocks)."""
    with _SITE_LOCK:
        if site not in _SITE_LIMITS:
            _SITE_LIMITS[site] = threading.Semaphore(cfg.get("per_site_parallel", 2))
        return _SITE_LIMITS[site]


def fetch_site(site: str, role: str, city: str, cfg: dict, track: str) -> tuple[list[dict], str]:
    """One portal + one role + one city. Returns (jobs, log message)."""
    try:
        from jobspy import scrape_jobs
    except ImportError:
        return [], "JobSpy not installed: pip install python-jobspy"
    jt = cfg.get("job_types") or []
    kwargs = dict(site_name=[site], search_term=role, location=f"{city}, India",
                  distance=cfg.get("distance_miles", 50),
                  job_type=jt[0] if (len(jt) == 1 and track != "Non-IT") else None,
                  results_wanted=cfg.get("results_per_search", 15),
                  hours_old=cfg.get("hours_old", 24), country_indeed="India", verbose=0)
    if site == "google":
        kwargs["google_search_term"] = f"{role} jobs in {city} India since yesterday"
    if site == "linkedin":
        # Fast mode: get the list now, descriptions are filled in afterwards in parallel
        kwargs["linkedin_fetch_description"] = not cfg.get("fast_mode", True)
    try:
        with _site_sem(site, cfg):
            df = scrape_jobs(**kwargs)
            time.sleep(random.uniform(0.3, 1.0))
    except Exception as e:  # one portal failing must not stop the others
        return [], f"{site}: skipped {role} / {city} ({str(e)[:80]})"
    out = []
    for _, r in df.iterrows():
        row = {k: _clean(v) for k, v in r.to_dict().items()}
        desc = row.get("description") or ""
        salary = ""
        if row.get("min_amount") or row.get("max_amount"):
            salary = f"{row.get('min_amount') or ''}-{row.get('max_amount') or ''} " \
                     f"{row.get('currency') or ''} {row.get('interval') or ''}".strip()
        posted = row.get("date_posted")
        if posted is not None and not isinstance(posted, dt.datetime):
            try:
                posted = dt.datetime.combine(posted, dt.time())
            except TypeError:
                posted = None
        out.append({
            "title": row.get("title") or "", "company": row.get("company") or "",
            "location": str(row.get("location") or city), "source": row.get("site") or site,
            "url": row.get("job_url_direct") or row.get("job_url") or "",
            "description": desc, "recruiter_email": row.get("emails") or "",
            "salary": salary, "posted_at": posted, "is_remote": row.get("is_remote"),
            "salary_lpa": matcher.salary_lpa(row.get("min_amount"), row.get("max_amount"),
                                             row.get("interval"), row.get("currency"),
                                             desc[:5000]),
            "search_city": city, "category": track,
        })
    return out, f"{site}: {len(out)} jobs · {role} · {city}"


def linkedin_description(url: str) -> str:
    """Fetch one LinkedIn job's public description (no login)."""
    m = re.search(r"(?:view/|currentJobId=|-)(\d{8,12})", url or "")
    if not m:
        return ""
    try:
        r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}",
                         headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                "AppleWebKit/537.36 Chrome/131 Safari/537.36"},
                         timeout=15)
        if not r.ok:
            return ""
        h = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', r.text, re.S)
        html = h.group(1) if h else ""
        html = re.sub(r"<\s*(br|/p|/li|/ul)\s*/?>", "\n", html)
        html = re.sub(r"<li[^>]*>", "- ", html)
        text = re.sub(r"<[^>]+>", "", html)
        import html as _h
        return re.sub(r"\n{3,}", "\n\n", _h.unescape(text)).strip()
    except requests.RequestException:
        return ""


def fetch_adzuna(role: str, city: str, cfg: dict, track: str, log=None) -> list[dict]:
    app_id, app_key = env("ADZUNA_APP_ID"), env("ADZUNA_APP_KEY")
    if not (app_id and app_key):
        return []
    try:
        r = requests.get(
            "https://api.adzuna.com/v1/api/jobs/in/search/1",
            params={"app_id": app_id, "app_key": app_key, "what": role, "where": city,
                    "max_days_old": max(1, cfg.get("hours_old", 24) // 24),
                    "results_per_page": 30, "content-type": "application/json"},
            timeout=30)
        r.raise_for_status()
        results = r.json().get("results", [])
    except Exception as e:
        return []
    out = []
    for j in results:
        try:
            posted = dt.datetime.fromisoformat(j["created"].replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            posted = None
        out.append({
            "title": j.get("title", ""), "company": (j.get("company") or {}).get("display_name", ""),
            "location": (j.get("location") or {}).get("display_name", city), "source": "adzuna",
            "url": j.get("redirect_url", ""), "description": j.get("description", ""),
            "salary": "", "posted_at": posted, "is_remote": None,
            "salary_lpa": matcher.salary_lpa(j.get("salary_min"), j.get("salary_max"), "yearly",
                                             "INR", j.get("description", "")),
            "search_city": city, "category": track,
        })
    return out


# ---------------- filtering, saving, per-user assignment ----------------
def _track_cfg(cfg: dict, track: str) -> dict:
    t = dict(cfg)
    t.update({k: v for k, v in (cfg.get("tracks", {}).get(track) or {}).items()
              if k in ("exclude_title_words", "max_experience_years")})
    if track == "Non-IT":
        t.setdefault("max_experience_years", cfg.get("max_experience_years", 2))
    return t


def user_skills(user_id: int) -> set[str]:
    r = db.get_resume(user_id)
    return set(json.loads(r["skills"] or "[]")) if r else set()


def job_fits_user(job: dict, user: dict, cfg: dict) -> bool:
    if job.get("category") not in user["tracks"]:
        return False
    if user["cities"] and job["city"] not in user["cities"]:
        return False
    if job["category"] == "Non-IT":
        if job["city"] not in track_cities(cfg, "Non-IT"):
            return False
        need = user.get("min_salary_lpa") or cfg["tracks"]["Non-IT"].get("min_salary_lpa", 0)
        if job.get("salary_lpa") is not None and job["salary_lpa"] < need:
            return False
    return True


def assign_job(job: dict, cfg: dict, users_list=None, skills_cache=None):
    users_list = users_list if users_list is not None else db.list_users()
    skills_cache = skills_cache if skills_cache is not None else {}
    for u in users_list:
        if not job_fits_user(job, u, cfg):
            continue
        if u["id"] not in skills_cache:
            skills_cache[u["id"]] = user_skills(u["id"])
        skills = skills_cache[u["id"]]
        roles = u["roles"] or track_roles(cfg, job["category"])
        sc, matched, missing = matcher.score(job.get("description") or "", job["title"],
                                             skills, roles)
        db.set_user_job(u["id"], job["id"], score=sc if skills else None,
                        matched=", ".join(matched), missing=", ".join(missing[:15]))


def process_and_save(raw: list[dict], cfg: dict) -> int:
    known = all_cities(cfg)
    users_list, cache, new = db.list_users(), {}, 0
    for j in raw:
        if not j.get("title"):
            continue
        track = j.get("category", "IT")
        tcfg = _track_cfg(cfg, track)
        desc = j.get("description") or ""
        mode = matcher.detect_work_mode(j["title"], j["location"], desc[:3000],
                                        is_remote=j.get("is_remote"))
        wanted = cfg.get("workplace_types") or ["onsite", "hybrid", "remote"]
        if mode != "unknown" and mode not in wanted:
            continue
        if not matcher.is_entry_level(j["title"], desc, tcfg):
            continue
        city = matcher.detect_city(j["location"], known)
        if city == "Unknown" or city.lower() == "india":
            city = j.get("search_city") or city
        if track == "Non-IT":
            if city not in track_cities(cfg, "Non-IT"):
                continue
        emails = j.get("recruiter_email") or ", ".join(matcher.find_emails(desc)[:2])
        row = {
            "category": track, "title": j["title"][:300], "company": (j["company"] or "")[:300],
            "city": city, "location": j["location"][:300], "work_mode": mode,
            "source": j["source"], "url": j["url"], "description": desc,
            "recruiter_email": str(emails)[:200], "salary": (j.get("salary") or "")[:120],
            "salary_lpa": j.get("salary_lpa"),
            "topics": ", ".join(matcher.topics(f"{j['title']} {desc}", cfg)),
            "min_exp": matcher.min_years(f"{j['title']} {desc}"), "posted_at": j.get("posted_at"),
        }
        job_id = db.upsert_job(row)
        if job_id:
            row["id"] = job_id
            assign_job(row, cfg, users_list, cache)
            new += 1
    return new


# ---------------- running (fast, parallel, can run in background) ----------------
STATUS = {"running": False, "done": 0, "total": 0, "new": 0, "log": [], "phase": "",
          "started": None, "finished": None}
_RUN_LOCK = threading.Lock()


def _log(msg, log):
    STATUS["log"] = (STATUS["log"] + [msg])[-40:]
    if log:
        log(msg)


def enrich_linkedin(cfg: dict, log=None, limit: int = 300) -> int:
    """Fill missing LinkedIn descriptions in parallel, then re-score for all users."""
    todo = [j for j in db.recent_jobs(3) if j["source"] == "linkedin"
            and len(j.get("description") or "") < 80][:limit]
    if not todo:
        return 0
    STATUS.update(phase="Reading LinkedIn job descriptions", done=0, total=len(todo))
    users_list, cache, n = db.list_users(), {}, 0
    with ThreadPoolExecutor(max_workers=cfg.get("parallel_workers", 8)) as ex:
        futs = {ex.submit(linkedin_description, j["url"]): j for j in todo}
        for f in as_completed(futs):
            j = futs[f]
            STATUS["done"] += 1
            desc = f.result()
            if not desc:
                continue
            j.update(description=desc,
                     topics=", ".join(matcher.topics(f"{j['title']} {desc}", cfg)),
                     min_exp=matcher.min_years(f"{j['title']} {desc}"),
                     salary_lpa=j.get("salary_lpa") or matcher.salary_lpa(text=desc[:5000]))
            emails = j.get("recruiter_email") or ", ".join(matcher.find_emails(desc)[:2])
            db.set_job(j["id"], description=desc, topics=j["topics"], min_exp=j["min_exp"],
                       salary_lpa=j["salary_lpa"], recruiter_email=emails[:200])
            assign_job(j, cfg, users_list, cache)
            n += 1
    _log(f"Read {n} LinkedIn descriptions", log)
    return n


def run_fetch(cfg: dict | None = None, plan: list[tuple[str, str, str]] | None = None,
              log=print) -> int:
    """Searches all (role, city, portal) combinations in parallel. Jobs are saved
    as soon as each search finishes, so they appear in the app right away."""
    cfg = cfg or load_config()
    plan = plan or plan_searches(cfg)
    if not _RUN_LOCK.acquire(blocking=False):
        _log("A fetch is already running.", log)
        return 0
    try:
        tasks = [(site, track, role, city) for track, role, city in plan
                 for site in cfg.get("sites", [])]
        STATUS.update(running=True, done=0, total=len(tasks), new=0, log=[],
                      phase="Searching job portals", started=db.now(), finished=None)
        _log(f"{len(plan)} searches x {len(cfg.get('sites', []))} portals", log)
        with ThreadPoolExecutor(max_workers=cfg.get("parallel_workers", 8)) as ex:
            futs = [ex.submit(fetch_site, site, role, city, cfg, track)
                    for site, track, role, city in tasks]
            futs += [ex.submit(lambda t=t: (fetch_adzuna(t[1], t[2], cfg, t[0], log=None), "adzuna"))
                     for t in plan if env("ADZUNA_APP_ID")]
            for f in as_completed(futs):
                try:
                    raw, msg = f.result()
                except Exception as e:
                    raw, msg = [], f"error: {e}"
                n = process_and_save(raw, cfg) if raw else 0   # saved immediately
                STATUS["done"] += 1
                STATUS["new"] += n
                _log(f"{msg}{f'  -> {n} new' if n else ''}", log)
        if cfg.get("fast_mode", True) and "linkedin" in cfg.get("sites", []):
            enrich_linkedin(cfg, log)
        db.delete_old_jobs(30)
        db.set_setting("last_fetch", db.now().isoformat(timespec="minutes"))
        _log(f"Done. {STATUS['new']} new jobs added.", log)
        return STATUS["new"]
    finally:
        STATUS.update(running=False, phase="Finished", finished=db.now())
        _RUN_LOCK.release()


def start_background(cfg: dict, plan: list[tuple[str, str, str]]) -> bool:
    """Start fetching in a background thread so the app stays fast. False if already running."""
    if STATUS["running"]:
        return False
    threading.Thread(target=run_fetch, args=(cfg, plan, None), daemon=True).start()
    time.sleep(0.2)
    return True


def rescore_user(user_id: int, cfg: dict | None = None) -> int:
    """After a new resume or changed preferences: rebuild this user's job list."""
    cfg = cfg or load_config()
    u = db.get_user(user_id)
    if not u:
        return 0
    n = 0
    cache = {}
    for job in db.recent_jobs(30):
        if job_fits_user(job, u, cfg):
            assign_job(job, cfg, [u], cache)
            n += 1
    return n
