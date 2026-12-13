"""Free, offline matching: skills, match score, city and work-mode detection.
No AI calls here, so scoring thousands of jobs costs nothing."""
import re

# Skills vocabulary (lower-case). Add your own freely.
SKILLS = {
    # languages
    "python", "java", "javascript", "typescript", "c++", "c#", "go", "golang", "rust", "scala",
    "r", "sql", "bash", "kotlin",
    # AI / ML
    "machine learning", "deep learning", "nlp", "natural language processing",
    "computer vision", "generative ai", "genai", "llm", "llms", "large language models",
    "rag", "retrieval augmented generation", "prompt engineering", "fine-tuning", "fine tuning",
    "langchain", "langgraph", "llamaindex", "hugging face", "huggingface", "transformers",
    "openai", "gemini", "agents", "ai agents", "mcp", "vector database", "faiss", "chroma",
    "pinecone", "weaviate", "qdrant", "milvus", "embeddings",
    "tensorflow", "pytorch", "keras", "scikit-learn", "sklearn", "xgboost", "lightgbm",
    "opencv", "yolo", "cnn", "rnn", "lstm", "bert", "gpt", "statistics", "time series",
    "mlops", "mlflow", "kubeflow", "model deployment", "data science", "feature engineering",
    # data
    "pandas", "numpy", "matplotlib", "seaborn", "power bi", "tableau", "excel", "spark",
    "pyspark", "hadoop", "airflow", "kafka", "etl", "data engineering", "databricks",
    "snowflake", "bigquery",
    # backend / web
    "django", "flask", "fastapi", "rest api", "rest apis", "graphql", "microservices",
    "node.js", "nodejs", "express", "react", "angular", "vue", "next.js", "html", "css",
    "spring boot", "spring",
    # databases
    "mysql", "postgresql", "postgres", "mongodb", "redis", "sqlite", "oracle", "elasticsearch",
    "dynamodb", "supabase", "firebase",
    # cloud / devops
    "aws", "azure", "gcp", "google cloud", "docker", "kubernetes", "terraform", "jenkins",
    "ci/cd", "git", "github", "gitlab", "linux", "sagemaker", "lambda", "ec2", "s3",
    # practices
    "oops", "oop", "data structures", "algorithms", "dsa", "system design", "agile", "scrum",
    "unit testing", "pytest", "selenium", "jira",
}

ALIASES = {
    "golang": "go", "natural language processing": "nlp", "genai": "generative ai",
    "llms": "llm", "large language models": "llm", "retrieval augmented generation": "rag",
    "huggingface": "hugging face", "sklearn": "scikit-learn", "fine tuning": "fine-tuning",
    "nodejs": "node.js", "postgres": "postgresql", "google cloud": "gcp", "rest apis": "rest api",
    "oop": "oops", "dsa": "data structures", "ai agents": "agents",
}

# Ambiguous short words are matched only when written in a clear skill context
_AMBIGUOUS = {"r", "go", "c#", "c++", "agents", "excel", "spring", "lambda", "gpt"}

CITY_ALIASES = {
    "bengaluru": "Bangalore", "bangalore": "Bangalore", "hyderabad": "Hyderabad",
    "secunderabad": "Hyderabad", "chennai": "Chennai", "madras": "Chennai",
    "coimbatore": "Coimbatore", "salem": "Salem", "madurai": "Madurai",
    "trichy": "Trichy", "tiruchirappalli": "Trichy", "kochi": "Kochi", "cochin": "Kochi",
    "ernakulam": "Kochi", "trivandrum": "Trivandrum", "thiruvananthapuram": "Trivandrum",
    "visakhapatnam": "Visakhapatnam", "vizag": "Visakhapatnam", "vijayawada": "Vijayawada",
    "pune": "Pune", "mumbai": "Mumbai", "navi mumbai": "Mumbai", "noida": "Noida",
    "gurgaon": "Gurgaon", "gurugram": "Gurgaon", "mysore": "Mysore", "mysuru": "Mysore",
    "delhi": "Delhi", "new delhi": "Delhi", "kolkata": "Kolkata", "ahmedabad": "Ahmedabad",
}


def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def extract_skills(text: str) -> set[str]:
    t = " " + _norm(text) + " "
    found = set()
    for sk in SKILLS:
        if sk in _AMBIGUOUS:
            continue
        pattern = r"(?<![a-z0-9+#])" + re.escape(sk) + r"(?![a-z0-9+#])"
        if re.search(pattern, t):
            found.add(ALIASES.get(sk, sk))
    # Ambiguous ones: only in a list-like context (comma / bullet / "skills:")
    for sk in _AMBIGUOUS:
        pattern = r"(?:^|[,|/•·:;(\n]\s*)" + re.escape(sk) + r"(?:\s*[,|/•·;)\n]|$)"
        if re.search(pattern, _norm(text).replace(" , ", ", ")):
            found.add(ALIASES.get(sk, sk))
    return found


def score(job_text: str, job_title: str, resume_skills: set[str],
          target_roles: list[str]) -> tuple[float, list[str], list[str]]:
    """Returns (score 0-100, matched skills, missing skills)."""
    jd_skills = extract_skills(f"{job_title}\n{job_text}")
    matched = sorted(jd_skills & resume_skills)
    missing = sorted(jd_skills - resume_skills)

    if jd_skills:
        skill_part = len(matched) / len(jd_skills)
    else:  # description too short - fall back to title words
        skill_part = 0.4

    title = _norm(job_title)
    title_part = 0.0
    for role in target_roles:
        words = [w for w in _norm(role).split() if len(w) > 1]
        if words and all(w in title for w in words):
            title_part = 1.0
            break
        if words:
            title_part = max(title_part, sum(w in title for w in words) / len(words))

    total = 100 * (0.7 * skill_part + 0.3 * title_part)
    return round(min(total, 100), 1), matched, missing


def detect_city(location: str, known: list[str]) -> str:
    loc = _norm(location)
    for alias, city in CITY_ALIASES.items():
        if re.search(r"\b" + re.escape(alias) + r"\b", loc):
            return city
    for c in known:
        if c.lower() in loc:
            return c
    return (location or "").split(",")[0].strip() or "Unknown"


def detect_work_mode(*texts, is_remote=None) -> str:
    t = _norm(" ".join(str(x or "") for x in texts))
    if "hybrid" in t:
        return "hybrid"
    if is_remote is True or re.search(r"\b(remote|work from home|wfh)\b", t):
        if re.search(r"\b(work from office|wfo|onsite|on-site|in-office)\b", t):
            return "onsite"
        return "remote"
    if re.search(r"\b(work from office|wfo|onsite|on-site|in-office|office based)\b", t):
        return "onsite"
    return "onsite" if is_remote is False else "unknown"


_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(\d{1,2})?\s*\+?\s*(?:years|yrs|year|yr)")


def min_years(text: str) -> int | None:
    """Smallest experience requirement mentioned, e.g. '3-5 years' -> 3, 'fresher' -> 0."""
    t = _norm(text)
    if re.search(r"\b(fresher|freshers|entry[- ]level|graduate trainee|intern(ship)?|"
                 r"0\s*-\s*\d+\s*(years|yrs))\b", t):
        return 0
    nums = []
    for m in _YEARS_RE.finditer(t):
        ctx = t[max(0, m.start() - 40): m.end() + 30]
        if "experience" in ctx or "exp" in ctx:
            n = int(m.group(1))
            if n <= 20:
                nums.append(n)
    return min(nums) if nums else None


def is_entry_level(title: str, text: str, cfg: dict) -> bool:
    tl = " " + _norm(title) + " "
    for w in cfg.get("exclude_title_words", []):
        if re.search(r"(?<![a-z])" + re.escape(w.lower()) + r"(?![a-z])", tl):
            return False
    limit = cfg.get("max_experience_years")
    if limit is None:
        return True
    yrs = min_years(f"{title}\n{text}")
    return yrs is None or yrs <= limit


def topics(text: str, cfg: dict) -> list[str]:
    t = " " + _norm(text) + " "
    out = []
    for name, words in (cfg.get("topic_keywords") or {}).items():
        for w in words:
            if re.search(r"(?<![a-z0-9])" + re.escape(w.lower()) + r"(?![a-z0-9])", t):
                out.append(name)
                break
    return out


def salary_lpa(min_amount=None, max_amount=None, interval=None, currency=None,
               text: str = "") -> float | None:
    """Upper salary in lakhs per year (INR). None if unknown."""
    amt = max_amount or min_amount
    if amt and (currency in (None, "", "INR")):
        try:
            amt = float(amt)
            iv = (interval or "yearly").lower()
            yearly = amt * {"yearly": 1, "monthly": 12, "weekly": 52, "daily": 260,
                            "hourly": 2080}.get(iv, 1)
            if yearly >= 50000:
                return round(yearly / 1e5, 2)
        except (TypeError, ValueError):
            pass
    t = _norm(text)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lacs?|l\.p\.a)", t)
    if m:
        return float(m.group(2))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:lpa|lakhs? per annum|lacs? per annum|l\.p\.a)", t)
    if m:
        return float(m.group(1))
    m = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]{4,9})\s*(?:-|to|–)?\s*(?:(?:₹|rs\.?|inr)?\s*([\d,]{4,9}))?"
                  r"\s*(?:per month|/month|/ month|pm|monthly|per annum|/year|pa|yearly)?", t)
    if m:
        hi = float((m.group(2) or m.group(1)).replace(",", ""))
        window = t[m.start(): m.end() + 15]
        if re.search(r"month|\bpm\b", window) or hi < 200000:
            hi *= 12
        return round(hi / 1e5, 2)
    return None


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}")


def find_emails(text: str) -> list[str]:
    bad = ("example.com", "noreply", "no-reply", ".png", ".jpg")
    return [e for e in dict.fromkeys(EMAIL_RE.findall(text or ""))
            if not any(b in e.lower() for b in bad)]


def find_phones(text: str) -> list[str]:
    return list(dict.fromkeys(PHONE_RE.findall(text or "")))
