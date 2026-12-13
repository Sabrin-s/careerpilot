"""Database layer (multi-user). Works with local SQLite or free Supabase Postgres."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import (Column, DateTime, Float, Integer, MetaData, String, Table, Text,
                        UniqueConstraint, and_, create_engine, delete, event, func, insert, select,
                        update)

from .config import ROOT, env

metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(120)),
    Column("email", String(300)),             # Gmail(s): login + status sync / sending
    Column("username", String(80)),
    Column("password_hash", String(200)),
    Column("role", String(20)),               # admin / member
    Column("gmail_secrets", Text),            # encrypted {gmail: app password}
    Column("api_secrets", Text),              # encrypted {GEMINI_API_KEY:..., GROQ_API_KEY:...}
    Column("tracks", Text),                   # json list: ["AI/ML","IT","Non-IT"]
    Column("roles", Text),                    # json list of chosen roles
    Column("cities", Text),                   # json list (empty = all)
    Column("min_salary_lpa", Float),          # for Non-IT
    Column("telegram_chat_id", String(60)),
    Column("prefs_done", Integer),
    Column("created_at", DateTime),
)

jobs = Table(  # shared by all users (fetched once)
    "jobs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("uid", String(64), unique=True, index=True),
    Column("category", String(20)),           # AI/ML / IT / Non-IT
    Column("title", String(300)),
    Column("company", String(300)),
    Column("city", String(120)),
    Column("location", String(300)),
    Column("work_mode", String(20)),
    Column("source", String(60)),
    Column("url", Text),
    Column("description", Text),
    Column("recruiter_email", String(200)),
    Column("salary", String(120)),
    Column("salary_lpa", Float),              # upper salary in lakhs per year (None = unknown)
    Column("topics", Text),
    Column("min_exp", Integer),
    Column("posted_at", DateTime),
    Column("fetched_at", DateTime),
)

user_jobs = Table(  # per-user match score & status
    "user_jobs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, index=True),
    Column("job_id", Integer, index=True),
    Column("score", Float),
    Column("matched", Text),
    Column("missing", Text),
    Column("status", String(20), default="New"),   # New / Saved / Applied / Hidden
    UniqueConstraint("user_id", "job_id", name="uq_user_job"),
)

hiring_posts = Table(
    "hiring_posts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, index=True),
    Column("post_text", Text),
    Column("post_url", Text),
    Column("company", String(300)),
    Column("role", String(300)),
    Column("location", String(300)),
    Column("recruiter_name", String(200)),
    Column("recruiter_email", String(200)),
    Column("recruiter_phone", String(60)),
    Column("experience", String(100)),
    Column("skills", Text),
    Column("created_at", DateTime),
    Column("status", String(30), default="New"),
)

applications = Table(
    "applications", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, index=True),
    Column("job_id", Integer, nullable=True),
    Column("post_id", Integer, nullable=True),
    Column("title", String(300)),
    Column("company", String(300)),
    Column("location", String(300)),
    Column("platform", String(60)),
    Column("url", Text),
    Column("status", String(30)),
    Column("applied_at", DateTime),
    Column("last_update_at", DateTime),
    Column("next_action", String(300)),
    Column("notes", Text),
)

updates = Table(
    "updates", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("application_id", Integer, index=True),
    Column("kind", String(20)),
    Column("status", String(30)),
    Column("message", Text),
    Column("ref", String(300)),
    Column("created_at", DateTime),
)

resume_tbl = Table(
    "resume", metadata,
    Column("user_id", Integer, primary_key=True),
    Column("text", Text),
    Column("skills", Text),
    Column("profile_json", Text),
    Column("file_name", String(300)),
    Column("updated_at", DateTime),
)

settings_tbl = Table(
    "settings", metadata,
    Column("key", String(100), primary_key=True),
    Column("value", Text),
)

STATUSES = ["Applied", "Viewed", "In review", "Assessment", "Interview",
            "Offer", "Rejected", "No response"]

_engine = None


def normalize_url(url: str) -> str:
    """Supabase gives 'postgresql://...'. We use pg8000, a pure-Python driver
    (no DLL files, so Windows Smart App Control can't block it)."""
    url = (url or "").strip().strip('"').strip("'")
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://",
                   "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql+pg8000://" + url[len(prefix):]
    return url


def check_supabase_url(url: str) -> str | None:
    """Returns a friendly problem description, or None if the link looks right."""
    if "supabase" not in url:
        return None
    if "[YOUR" in url.upper():
        return "The link still contains [YOUR-PASSWORD]. Replace it with your real password."
    if "@db." in url and "postgres." in url.split("@")[0]:
        return ("This link mixes two Supabase links: user 'postgres.xxxx' needs the POOLER host "
                "(aws-...pooler.supabase.com), not 'db.xxxx.supabase.co'. In Supabase choose "
                "Connect > Direct > Session pooler and copy that full link again.")
    if "@db." in url:
        return ("This is the Direct link (db.xxxx.supabase.co). It doesn't work on Streamlit Cloud. "
                "In Supabase choose Connect > Direct > Session pooler and copy that link.")
    if ":6543" in url:
        return "This is the Transaction pooler (port 6543). Choose Session pooler (port 5432)."
    return None


def make_engine(url: str):
    url = normalize_url(url)
    if url.startswith("postgresql+pg8000://"):
        import ssl
        from sqlalchemy.engine import make_url
        host = make_url(url).host or ""
        args = {}
        if host not in ("localhost", "127.0.0.1"):
            # Supabase signs its database certificates with its own CA. Download it once:
            # Supabase > Database settings > SSL Configuration > Download certificate,
            # and save it in the app folder as supabase-ca.crt (it is public, safe to upload).
            ca = env("SUPABASE_CA_CERT") or (str(ROOT / "supabase-ca.crt")
                                             if (ROOT / "supabase-ca.crt").exists() else None)
            ctx = ssl.create_default_context(cafile=ca)  # verifies chain + hostname
            if hasattr(ssl, "VERIFY_X509_STRICT"):
                # Python 3.13+ adds extra-strict checks some older CA certificates fail;
                # normal certificate and hostname verification stays on.
                ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
            args["ssl_context"] = ctx
        return create_engine(url, pool_pre_ping=True, pool_recycle=300, connect_args=args)
    return create_engine(url, pool_pre_ping=True)


def engine():
    global _engine
    if _engine is None:
        url = env("DATABASE_URL", f"sqlite:///{ROOT / 'jobpilot.db'}")
        url = normalize_url(url)
        if url.startswith("sqlite"):
            _engine = create_engine(url, connect_args={"check_same_thread": False,
                                                       "timeout": 30})

            @event.listens_for(_engine, "connect")
            def _wal(conn, _):  # lets the app read while the background fetch writes
                conn.execute("PRAGMA journal_mode=WAL")
        else:
            _engine = make_engine(url)
        metadata.create_all(_engine)
        _migrate(_engine)
    return _engine


def _migrate(eng):
    """Adds new columns to tables created by an older version (keeps your data)."""
    from sqlalchemy import inspect, text
    insp = inspect(eng)
    with eng.begin() as c:
        for table in metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {col["name"] for col in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    typ = col.type.compile(eng.dialect)
                    c.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {typ}'))


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_uid(title, company, city) -> str:
    key = "|".join(" ".join(str(x or "").lower().split()) for x in (title, company, city))
    return hashlib.sha1(key.encode()).hexdigest()


def _rows(q):
    with engine().connect() as c:
        return [dict(r._mapping) for r in c.execute(q)]


# ---------------- users ----------------
def _user_out(u: dict) -> dict:
    u = dict(u)
    for k in ("tracks", "roles", "cities"):
        u[k] = json.loads(u.get(k) or "[]")
    return u


def list_users() -> list[dict]:
    return [_user_out(u) for u in _rows(select(users).order_by(users.c.id))]


def get_user(user_id: int) -> dict | None:
    r = _rows(select(users).where(users.c.id == user_id))
    return _user_out(r[0]) if r else None


def save_user(data: dict, user_id: int | None = None) -> int:
    vals = {k: v for k, v in data.items() if k in users.c and k != "id"}
    for k in ("tracks", "roles", "cities"):
        if k in vals and not isinstance(vals[k], str):
            vals[k] = json.dumps(vals[k])
    with engine().begin() as c:
        if user_id:
            c.execute(update(users).where(users.c.id == user_id).values(**vals))
            return user_id
        vals["created_at"] = now()
        return c.execute(insert(users).values(**vals)).inserted_primary_key[0]


def find_login(login: str) -> dict | None:
    """Find a user by username or any of their email addresses (case-insensitive)."""
    key = (login or "").strip().lower()
    if not key:
        return None
    for u in list_users():
        emails = [e.strip().lower() for e in (u.get("email") or "").replace(";", ",").split(",")]
        if key == (u.get("username") or "").lower() or key in emails:
            return u
    return None


def delete_user(user_id: int):
    with engine().begin() as c:
        app_ids = [r[0] for r in c.execute(select(applications.c.id)
                                           .where(applications.c.user_id == user_id))]
        if app_ids:
            c.execute(delete(updates).where(updates.c.application_id.in_(app_ids)))
        for t in (applications, hiring_posts, user_jobs):
            c.execute(delete(t).where(t.c.user_id == user_id))
        c.execute(delete(resume_tbl).where(resume_tbl.c.user_id == user_id))
        c.execute(delete(users).where(users.c.id == user_id))


# ---------------- jobs ----------------
def upsert_job(job: dict) -> int | None:
    """Insert a job if new. Returns new job id, or None if it already existed."""
    job = dict(job)
    job["uid"] = job.get("uid") or make_uid(job.get("title"), job.get("company"), job.get("city"))
    job.setdefault("fetched_at", now())
    with engine().begin() as c:
        if c.execute(select(jobs.c.id).where(jobs.c.uid == job["uid"])).first():
            return None
        return c.execute(insert(jobs).values(**{k: v for k, v in job.items()
                                                if k in jobs.c})).inserted_primary_key[0]


def recent_jobs(days: int = 30) -> list[dict]:
    return _rows(select(jobs).where(jobs.c.fetched_at >= now() - timedelta(days=days)))


def get_job(job_id: int) -> dict | None:
    r = _rows(select(jobs).where(jobs.c.id == job_id))
    return r[0] if r else None


def set_job(job_id: int, **values):
    with engine().begin() as c:
        c.execute(update(jobs).where(jobs.c.id == job_id).values(**values))


def set_user_job(user_id: int, job_id: int, **values):
    with engine().begin() as c:
        exists = c.execute(select(user_jobs.c.id).where(
            and_(user_jobs.c.user_id == user_id, user_jobs.c.job_id == job_id))).first()
        if exists:
            c.execute(update(user_jobs).where(user_jobs.c.id == exists[0]).values(**values))
        else:
            values.setdefault("status", "New")
            c.execute(insert(user_jobs).values(user_id=user_id, job_id=job_id, **values))


def user_feed(user_id: int, status_in=("New", "Saved")) -> list[dict]:
    q = (select(jobs, user_jobs.c.score.label("match_score"), user_jobs.c.matched,
                user_jobs.c.missing, user_jobs.c.status)
         .join(user_jobs, user_jobs.c.job_id == jobs.c.id)
         .where(user_jobs.c.user_id == user_id, user_jobs.c.status.in_(status_in))
         .order_by(user_jobs.c.score.desc().nullslast(), jobs.c.fetched_at.desc()))
    return _rows(q)


def delete_old_jobs(days: int = 30):
    cutoff = now() - timedelta(days=days)
    with engine().begin() as c:
        keep = select(user_jobs.c.job_id).where(user_jobs.c.status.in_(["Saved", "Applied"]))
        old = [r[0] for r in c.execute(select(jobs.c.id).where(
            jobs.c.fetched_at < cutoff, jobs.c.id.not_in(keep)))]
        if old:
            c.execute(delete(user_jobs).where(user_jobs.c.job_id.in_(old)))
            c.execute(delete(jobs).where(jobs.c.id.in_(old)))


# ---------------- hiring posts ----------------
def add_post(user_id: int, post: dict) -> int:
    post = {k: v for k, v in post.items() if k in hiring_posts.c}
    post.update(user_id=user_id)
    post.setdefault("created_at", now())
    post.setdefault("status", "New")
    with engine().begin() as c:
        return c.execute(insert(hiring_posts).values(**post)).inserted_primary_key[0]


def list_posts(user_id: int) -> list[dict]:
    return _rows(select(hiring_posts).where(hiring_posts.c.user_id == user_id,
                                            hiring_posts.c.status != "Hidden")
                 .order_by(hiring_posts.c.created_at.desc()))


def set_post(post_id: int, **values):
    with engine().begin() as c:
        c.execute(update(hiring_posts).where(hiring_posts.c.id == post_id).values(**values))


# ---------------- applications ----------------
def add_application(user_id: int, app: dict) -> int:
    app = {k: v for k, v in app.items() if k in applications.c}
    t = now()
    app.update(user_id=user_id)
    app.setdefault("status", "Applied")
    app.setdefault("applied_at", t)
    app.setdefault("last_update_at", t)
    with engine().begin() as c:
        new_id = c.execute(insert(applications).values(**app)).inserted_primary_key[0]
        c.execute(insert(updates).values(application_id=new_id, kind="manual",
                                         status=app["status"], message="Marked as applied",
                                         created_at=t))
        return new_id


def list_applications(user_id: int | None = None) -> list[dict]:
    q = select(applications).order_by(applications.c.last_update_at.desc())
    if user_id is not None:
        q = q.where(applications.c.user_id == user_id)
    return _rows(q)


def set_application_status(app_id: int, status: str, message: str = "", kind: str = "manual",
                           ref: str | None = None):
    t = now()
    with engine().begin() as c:
        c.execute(update(applications).where(applications.c.id == app_id)
                  .values(status=status, last_update_at=t))
        c.execute(insert(updates).values(application_id=app_id, kind=kind, status=status,
                                         message=message, ref=ref, created_at=t))


def update_application(app_id: int, **values):
    with engine().begin() as c:
        c.execute(update(applications).where(applications.c.id == app_id).values(**values))


def delete_application(app_id: int):
    with engine().begin() as c:
        c.execute(delete(updates).where(updates.c.application_id == app_id))
        c.execute(delete(applications).where(applications.c.id == app_id))


def list_updates(app_id: int) -> list[dict]:
    return _rows(select(updates).where(updates.c.application_id == app_id)
                 .order_by(updates.c.created_at.desc()))


def update_ref_exists(ref: str) -> bool:
    with engine().connect() as c:
        return c.execute(select(func.count()).select_from(updates)
                         .where(updates.c.ref == ref)).scalar() > 0


def mark_stale_no_response(days: int) -> int:
    cutoff = now() - timedelta(days=days)
    ids = [r["id"] for r in _rows(select(applications.c.id).where(
        applications.c.status.in_(["Applied", "Viewed", "In review"]),
        applications.c.last_update_at < cutoff))]
    for i in ids:
        set_application_status(i, "No response", f"No update for {days} days", kind="system")
    return len(ids)


# ---------------- resume & settings ----------------
def save_resume(user_id: int, text: str, skills: str, profile_json: str, file_name: str):
    with engine().begin() as c:
        c.execute(delete(resume_tbl).where(resume_tbl.c.user_id == user_id))
        c.execute(insert(resume_tbl).values(user_id=user_id, text=text, skills=skills,
                                            profile_json=profile_json, file_name=file_name,
                                            updated_at=now()))


def get_resume(user_id: int) -> dict | None:
    r = _rows(select(resume_tbl).where(resume_tbl.c.user_id == user_id))
    return r[0] if r else None


def get_setting(key: str, default: str = "") -> str:
    r = _rows(select(settings_tbl.c.value).where(settings_tbl.c.key == key))
    return r[0]["value"] if r else default


def set_setting(key: str, value: str):
    with engine().begin() as c:
        c.execute(delete(settings_tbl).where(settings_tbl.c.key == key))
        c.execute(insert(settings_tbl).values(key=key, value=value))
