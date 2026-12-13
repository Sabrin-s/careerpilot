"""Free daily digest via Telegram bot."""
import requests

from .config import env


def telegram(text: str, chat_id: str | None = None) -> bool:
    token, chat = env("TELEGRAM_BOT_TOKEN"), (chat_id or env("TELEGRAM_CHAT_ID"))
    if not (token and chat):
        return False
    for i in range(0, len(text), 3900):  # Telegram message limit is 4096
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text[i:i + 3900],
                            "disable_web_page_preview": True}, timeout=30)
    return True


def build_digest(name: str, jobs: list[dict], followups: list[dict], min_score: float) -> str:
    def ok(j):
        if j.get("match_score") is None:  # no resume yet -> show newest
            return True
        return j["match_score"] >= min_score
    good = [j for j in jobs if ok(j)][:30]
    lines = [f"Hi {name}! JobPilot found {len(good)} good new jobs for you today"]
    groups: dict[tuple, list] = {}
    for j in good:
        groups.setdefault((j["category"], j["city"]), []).append(j)
    for (cat, city), items in sorted(groups.items()):
        lines.append(f"\n{cat} · 📍 {city}")
        for j in items:
            extra = f"{j['match_score']:.0f}% match" if j.get("match_score") is not None else j["work_mode"]
            if j.get("salary_lpa"):
                extra += f", up to {j['salary_lpa']:.1f} LPA"
            lines.append(f"• {j['title']} - {j['company']} ({extra})\n  {j['url']}")
    if followups:
        lines.append("\n⏰ Follow up today:")
        for a in followups:
            lines.append(f"• {a['title']} - {a['company']} (applied {a['applied_at']:%d %b})")
    return "\n".join(lines)
