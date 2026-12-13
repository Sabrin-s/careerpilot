"""Runs everything automatically for every user. Used by GitHub Actions each morning,
or run by hand:

    python daily_run.py            # fetch jobs + Gmail sync + reminders + Telegram digests
    python daily_run.py --no-fetch # skip job fetching
"""
import sys
from datetime import timedelta

from core import db, fetchers, mailer, notify
from core.config import load_config


def main():
    cfg = load_config()
    if "--no-fetch" not in sys.argv:
        print("== 1. Fetching new jobs ==")
        fetchers.run_fetch(cfg)

    users = db.list_users()
    print(f"\n== 2. Gmail updates for {len(users)} users ==")
    for u in users:
        try:
            mailer.sync_inbox(u, days=3)
        except Exception as e:
            print(f"{u['name']}: Gmail sync skipped: {e}")

    print("\n== 3. Marking stale applications ==")
    print(f"{db.mark_stale_no_response(cfg.get('no_response_days', 21))} marked 'No response'.")

    print("\n== 4. Daily digest per user ==")
    since = db.now() - timedelta(hours=26)
    fu_cut = db.now() - timedelta(days=cfg.get("follow_up_days", 7))
    for u in users:
        fresh = [j for j in db.user_feed(u["id"], ("New",))
                 if j["fetched_at"] and j["fetched_at"] >= since
                 and not (j["category"] == "Non-IT" and j.get("salary_lpa") is None)]
        followups = [a for a in db.list_applications(u["id"])
                     if a["status"] in ("Applied", "Viewed") and a["last_update_at"]
                     and fu_cut - timedelta(days=1) < a["last_update_at"] < fu_cut]
        text = notify.build_digest(u["name"], fresh, followups, cfg.get("digest_min_score", 50))
        print(f"--- {u['name']} ---\n{text}\n")
        if u.get("telegram_chat_id") and notify.telegram(text, u["telegram_chat_id"]):
            print(f"Telegram sent to {u['name']}.")
    db.set_setting("last_daily_run", db.now().isoformat(timespec="minutes"))


if __name__ == "__main__":
    main()
