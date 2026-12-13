"""Builds ready-made search links with your filters already applied, for
LinkedIn, Naukri, Indeed, Foundit and Google Jobs. Clicking one opens the portal
exactly like a manual search (e.g. Past 24 hours + Entry level + Hybrid/On-site)."""
from urllib.parse import quote_plus, urlencode

LI_EXP = {"internship": "1", "entry_level": "2", "associate": "3", "mid_senior": "4"}
LI_WT = {"onsite": "1", "remote": "2", "hybrid": "3"}
LI_JT = {"fulltime": "F", "parttime": "P", "contract": "C", "internship": "I"}


def linkedin(role: str, city: str, cfg: dict, easy_apply: bool = False) -> str:
    hours = int(cfg.get("hours_old", 24))
    p = {
        "keywords": role,
        "location": f"{city}, India",
        "distance": str(cfg.get("distance_miles", 25)),
        "f_TPR": f"r{hours * 3600}",
        "f_E": ",".join(LI_EXP[e] for e in cfg.get("experience_levels", []) if e in LI_EXP),
        "f_WT": ",".join(LI_WT[w] for w in cfg.get("workplace_types", []) if w in LI_WT),
        "f_JT": ",".join(LI_JT[j] for j in cfg.get("job_types", []) if j in LI_JT),
        "sortBy": "DD",
    }
    if easy_apply:
        p["f_AL"] = "true"
    return "https://www.linkedin.com/jobs/search/?" + urlencode({k: v for k, v in p.items() if v})


def naukri(role: str, city: str, cfg: dict) -> str:
    slug = "-".join(role.lower().replace("/", " ").split())
    days = max(1, int(cfg.get("hours_old", 24)) // 24)
    p = {"k": role, "l": city, "experience": "0",  # 0 = fresher; Naukri also shows 0-2 yr jobs
         "jobAge": str(days)}
    return f"https://www.naukri.com/{slug}-jobs-in-{city.lower()}?" + urlencode(p)


def indeed(role: str, city: str, cfg: dict) -> str:
    days = max(1, int(cfg.get("hours_old", 24)) // 24)
    return "https://in.indeed.com/jobs?" + urlencode(
        {"q": f"{role} fresher OR entry level", "l": city, "fromage": str(days),
         "sort": "date"})


def foundit(role: str, city: str, cfg: dict) -> str:
    return "https://www.foundit.in/srp/results?" + urlencode(
        {"query": role, "locations": city, "experienceRanges": "0~2"})


def google_jobs(role: str, city: str, cfg: dict) -> str:
    return ("https://www.google.com/search?ibp=htl;jobs&q="
            + quote_plus(f"{role} jobs in {city} since yesterday"))


def linkedin_posts(role: str, city: str) -> str:
    """LinkedIn post search for recruiter 'we are hiring ... send CV to' posts."""
    q = f'hiring "{role}" {city} "send" OR "share" resume email'
    return "https://www.linkedin.com/search/results/content/?" + urlencode(
        {"keywords": q, "datePosted": '"past-24h"', "sortBy": '"date_posted"'})


PORTALS = {"LinkedIn": linkedin, "Naukri": naukri, "Indeed": indeed, "Foundit": foundit,
           "Google Jobs": google_jobs}
