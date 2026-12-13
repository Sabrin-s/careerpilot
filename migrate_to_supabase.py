"""Copy everything from your laptop (jobpilot.db) to the online Supabase database.

Usage (in the jobpilot folder):
    py migrate_to_supabase.py "postgresql://postgres.xxxx:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"

It also prints the APP_SECRET_KEY you must paste into Streamlit Cloud and GitHub,
so the Gmail and AI keys your members saved keep working online.
"""
import sys

from sqlalchemy import create_engine, func, insert, select, text  # noqa: F401

from core import db
from core.config import ROOT


def main():
    if len(sys.argv) < 2 or not sys.argv[1].startswith(("postgres://", "postgresql://")):
        print(__doc__)
        sys.exit(1)
    problem = db.check_supabase_url(sys.argv[1])
    if problem:
        print("\nPROBLEM WITH THE LINK:\n  " + problem + "\n")
        sys.exit(1)
    target_url = sys.argv[1]
    local_file = ROOT / "jobpilot.db"
    if not local_file.exists():
        print(f"No local database found at {local_file}")
        sys.exit(1)

    src = create_engine(f"sqlite:///{local_file}")
    print("Connecting to Supabase...")
    try:
        dst = db.make_engine(target_url)
        with dst.connect():
            pass
    except Exception as e:
        msg = str(e)
        print("\nCOULD NOT CONNECT TO SUPABASE.")
        if "password" in msg.lower() or "28P01" in msg:
            print("  The password in the link is wrong. Reset it in Supabase "
                  "(letters and numbers only) and put the new one in the link.")
        elif "CERTIFICATE_VERIFY_FAILED" in msg:
            print("  Supabase's security certificate is missing. In Supabase open\n"
                  "  Project Settings > Database > SSL Configuration > Download certificate,\n"
                  "  then save the file in this folder with the name:  supabase-ca.crt")
        elif "Tenant or user not found" in msg:
            print("  The user/host don't match. Copy the Session pooler link again.")
        else:
            print("  " + msg[:300])
        sys.exit(1)
    db.metadata.create_all(dst)
    db._migrate(src)  # make sure the local copy has all the newest columns
    db._migrate(dst)

    with src.connect() as s, dst.begin() as d:
        for table in db.metadata.sorted_tables:
            if d.execute(select(func.count()).select_from(table)).scalar():
                print(f"  {table.name}: online table already has data, skipped")
                continue
            rows = [dict(r._mapping) for r in s.execute(select(table))]
            if rows:
                d.execute(insert(table), rows)
            print(f"  {table.name}: {len(rows)} rows copied")
            # keep Postgres auto-numbering in step with the copied ids
            if "id" in table.c and rows and table.c.id.autoincrement:
                d.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                               f"(SELECT MAX(id) FROM {table.name}))"))

    key_file = ROOT / ".secret.key"
    print("\nDone! Your data is now in Supabase.")
    if key_file.exists():
        print("\nIMPORTANT: use this as APP_SECRET_KEY in Streamlit Cloud and GitHub secrets:")
        print(f"\n    {key_file.read_text().strip()}\n")
        print("(Without it, saved Gmail App Passwords and AI keys can't be read online, and "
              "members would have to enter them again.)")


if __name__ == "__main__":
    main()
