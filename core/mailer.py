"""Gmail (free) via App Password: read status emails (IMAP) and send HR emails (SMTP)."""
import email
import imaplib
import json
import re
import smtplib
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.message import EmailMessage

from . import db, llm
from .config import env

# Rule-based status detection (free). AI is used only when rules are unsure.
RULES = [
    ("Offer", r"offer letter|pleased to offer|job offer|offer of employment"),
    ("Rejected", r"unfortunately|regret to inform|not (?:be )?moving forward|not selected|"
                 r"decided to (?:move|proceed) with other|position has been filled|"
                 r"not shortlisted|no longer under consideration"),
    ("Interview", r"interview (?:schedule|invitation|invite|call|round)|schedule (?:an|your) "
                  r"interview|invite you (?:for|to) (?:an? )?interview|technical round|hr round"),
    ("Assessment", r"assessment|coding test|online test|hackerrank|hackerearth|codility|"
                   r"mettl|take-home|assignment"),
    ("In review", r"under review|being reviewed|shortlisted|recruiter (?:is )?interested|"
                  r"moved to the next|next steps"),
    ("Viewed", r"viewed your application|application was viewed|recruiter viewed|"
               r"seen by the recruiter"),
    ("Applied", r"application (?:was )?(?:sent|submitted|received)|thank you for applying|"
                r"successfully applied|we have received your application"),
]
JOB_SENDERS = ("linkedin.com", "naukri.com", "indeed.com", "foundit.in", "glassdoor",
               "instahyre", "hirist", "cutshort", "wellfound", "iimjobs", "shine.com",
               "greenhouse", "lever.co", "workday", "smartrecruiters", "zoho", "darwinbox",
               "keka", "freshteam")
STATUS_RANK = {s: i for i, s in enumerate(
    ["Applied", "Viewed", "In review", "Assessment", "Interview", "Offer"])}


def gmail_accounts() -> dict[str, str]:
    """Each user's Gmail App Password from .env:
    GMAIL_ACCOUNTS=ravi@gmail.com:abcdefghijklmnop;priya@gmail.com:qrstuvwxyzabcdef
    (the single GMAIL_ADDRESS / GMAIL_APP_PASSWORD pair also works)."""
    out = {}
    for part in env("GMAIL_ACCOUNTS").split(";"):
        if ":" in part:
            addr, pw = part.split(":", 1)
            out[addr.strip().lower()] = pw.replace(" ", "").strip()
    # App Passwords each member saved in the app (My Profile), stored encrypted
    from .security import decrypt
    for u in db.list_users():
        try:
            saved = json.loads(decrypt(u.get("gmail_secrets")) or "{}")
        except ValueError:
            saved = {}
        for addr, pw in saved.items():
            out.setdefault(addr.strip().lower(), pw.replace(" ", ""))
    if env("GMAIL_ADDRESS") and env("GMAIL_APP_PASSWORD"):
        out.setdefault(env("GMAIL_ADDRESS").strip().lower(),
                       env("GMAIL_APP_PASSWORD").replace(" ", ""))
    return out


def addresses(field: str | None) -> list[str]:
    """A user's Gmail field can hold several addresses: 'a@gmail.com, b@gmail.com'."""
    return [a.strip().lower() for a in re.split(r"[,;\s]+", field or "") if "@" in a]


def linked(field: str | None) -> list[str]:
    acc = gmail_accounts()
    return [a for a in addresses(field) if a in acc]


def configured(field: str | None) -> bool:
    return bool(linked(field))


def _creds(field: str) -> tuple[str, str]:
    """Credentials of the first linked address (used for sending)."""
    ok = linked(field)
    if not ok:
        raise RuntimeError(f"No Gmail App Password for {field}. Add it to GMAIL_ACCOUNTS in .env.")
    return ok[0], gmail_accounts()[ok[0]]


def _dec(v) -> str:
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def _body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(
                    part.get("Content-Disposition")):
                return part.get_payload(decode=True).decode(errors="ignore")
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                html = part.get_payload(decode=True).decode(errors="ignore")
                return re.sub(r"<[^>]+>", " ", html)
        return ""
    payload = msg.get_payload(decode=True) or b""
    return payload.decode(errors="ignore")


def classify(subject: str, body: str) -> str | None:
    text = f"{subject}\n{body}".lower()
    for status, pattern in RULES:
        if re.search(pattern, text):
            return status
    return None


def _match_application(apps: list[dict], sender: str, subject: str, body: str):
    text = f"{sender} {subject} {body[:4000]}".lower()
    best, best_len = None, 0
    for a in apps:
        comp = (a.get("company") or "").lower().strip()
        comp_core = re.sub(r"\b(pvt|private|ltd|limited|inc|llp|technologies|technology|"
                           r"solutions|software|services|india|corp|corporation)\b\.?", "",
                           comp).strip(" .,")
        for key in {comp, comp_core}:
            if len(key) >= 3 and key in text and len(key) > best_len:
                best, best_len = a, len(key)
    return best


def sync_inbox(user: dict, days: int = 7, log=print) -> int:
    """Read this user's recent job emails and update their application statuses."""
    accounts = linked(user.get("email"))
    if not accounts:
        log(f"{user['name']}: Gmail not configured.")
        return 0
    total = 0
    for addr in accounts:
        log(f"Reading {addr} ...")
        try:
            total += _sync_account(user, addr, gmail_accounts()[addr], days, log)
        except imaplib.IMAP4.error as e:
            log(f"{addr}: login failed. Check the App Password in .env ({e})")
    return total


def _sync_account(user: dict, addr: str, pw: str, days: int, log) -> int:
    apps = [a for a in db.list_applications(user["id"])
            if a["status"] not in ("Rejected", "Offer")]
    if not apps:
        log("No active applications to update.")
        return 0
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    made = 0
    with imaplib.IMAP4_SSL("imap.gmail.com") as M:
        M.login(addr, pw)
        M.select("INBOX", readonly=True)
        _, ids = M.search(None, f'(SINCE "{since}")')
        id_list = ids[0].split()[-300:]
        log(f"Checking {len(id_list)} emails from the last {days} days...")
        for i in id_list:
            _, data = M.fetch(i, "(RFC822)")
            msg = email.message_from_bytes(data[0][1])
            ref = msg.get("Message-ID") or f"imap-{i.decode()}"
            if db.update_ref_exists(ref):
                continue
            sender = _dec(msg.get("From")).lower()
            subject = _dec(msg.get("Subject"))
            body = _body(msg)
            app = _match_application(apps, sender, subject, body)
            if not app:
                continue
            is_job_mail = any(s in sender for s in JOB_SENDERS)
            status = classify(subject, body)
            if status is None and llm.available():
                try:
                    res = llm.ask_json(
                        "Classify this email about a job application. Return JSON "
                        '{"related": true/false, "status": one of '
                        '["Applied","Viewed","In review","Assessment","Interview","Offer",'
                        '"Rejected","None"], "summary": "one line"}\n\n'
                        f"FROM: {sender}\nSUBJECT: {subject}\nBODY:\n{body[:3000]}")
                    if res.get("related") and res.get("status") not in (None, "None"):
                        status = res["status"]
                except llm.LLMError:
                    pass
            if not status:
                continue
            if not is_job_mail and status in ("Applied", "Viewed"):
                continue  # avoid false positives from random emails
            cur = app["status"]
            # never move backwards (e.g. "Viewed" mail arriving after "Interview")
            if status not in ("Rejected",) and STATUS_RANK.get(status, 0) < STATUS_RANK.get(cur, 0):
                db.set_application_status(app["id"], cur, f"Email: {subject}", "email", ref)
                continue
            db.set_application_status(app["id"], status, f"Email: {subject}", "email", ref)
            app["status"] = status
            made += 1
            log(f"  {app['company']}: {cur} -> {status}  ({subject[:60]})")
    log(f"{addr}: done, {made} status updates.")
    return made


def test_login(addr: str, pw: str) -> tuple[bool, str]:
    try:
        with imaplib.IMAP4_SSL("imap.gmail.com") as M:
            M.login(addr.strip(), pw.replace(" ", ""))
        return True, "Connected"
    except Exception as e:
        return False, str(e)[:200]


def send_email(from_addr: str, to: str, subject: str, body: str,
               attachment: bytes | None = None, attachment_name: str = "Resume.docx"):
    addr, pw = _creds(from_addr)
    msg = EmailMessage()
    msg["From"] = addr
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if attachment:
        if attachment_name.lower().endswith(".pdf"):
            maintype, subtype = "application", "pdf"
        else:
            maintype, subtype = ("application",
                                 "vnd.openxmlformats-officedocument.wordprocessingml.document")
        msg.add_attachment(attachment, maintype=maintype, subtype=subtype,
                           filename=attachment_name)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(addr, pw)
        s.send_message(msg)
