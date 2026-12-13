"""Companies: add one (and get its access key), list them, export or erase one.

    python -m scripts.company add ncg "NCG Kyl AB"     # prints the key once; only its hash is stored
    python -m scripts.company new-key ncg              # a new key; the old one stops working within a minute
    python -m scripts.company add-user ncg anna@ncg.se "Anna Berg" admin
                                                       # a personal login; prints a one-time password
    python -m scripts.company list
    python -m scripts.company export ncg > ncg.json    # every job of that company (GDPR access, end of contract)
    python -m scripts.company erase ncg                # deletes its jobs, photos, settings and spend; asks first

Needs DATABASE_URL (the session or direct connection string, like migrations),
and for add-user also SUPABASE_URL and SUPABASE_SECRET_KEY.
Once a company has its first personal login, its shared key stops working.
Without Postgres, give companies keys with COMPANY_KEYS="ncg=<key>" instead.
"""
from __future__ import annotations

import json
import secrets
import sys

from app import auth, db, filestore, tenant


def _need_db() -> None:
    if not db.ENABLED:
        sys.exit("Set DATABASE_URL first (or use COMPANY_KEYS without a database).")


def add(company_id: str, name: str) -> str:
    if not tenant.valid_id(company_id) or company_id == tenant.DEMO:
        sys.exit("Company id: 2-40 lower-case letters, digits, - or _, and not 'demo'.")
    key = secrets.token_urlsafe(24)
    db.add_company(company_id, name, tenant.hash_key(key))
    return key


def main(argv: list[str]) -> None:
    _need_db()
    cmd = argv[0] if argv else ""
    if cmd == "add" and len(argv) == 3:
        key = add(argv[1], argv[2])
        print(f"Company {argv[1]} added. Its key (shown once, keep it safe):\n\n  {key}\n")
        print(f"Open the app on each of its devices once as https://<host>/?key={key}")
    elif cmd == "new-key" and len(argv) == 2:
        rows = {r[0]: r for r in db.list_companies()}
        if argv[1] not in rows:
            sys.exit(f"No company {argv[1]}")
        print(f"New key for {argv[1]}:\n\n  {add(argv[1], rows[argv[1]][1])}\n")
    elif cmd == "add-user" and len(argv) == 5:
        if not auth.enabled():
            sys.exit("Set SUPABASE_URL and SUPABASE_SECRET_KEY too.")
        if argv[1] not in {r[0] for r in db.list_companies()}:
            sys.exit(f"No company {argv[1]}. Add it first.")
        first = not db.company_has_members(argv[1])
        try:
            person, pw = auth.add_person(argv[1], argv[2], argv[3], argv[4])
        except auth.AuthError as e:
            sys.exit(e.message)
        print(f"{person.email} can sign in at https://<host>/login with this one-time password:\n\n  {pw}\n")
        print("They choose their own password at first sign-in.")
        if first:
            print(f"This is {argv[1]}'s first login: its shared key no longer works.")
    elif cmd == "list":
        for cid, name, has_key, jobs, photos, created in db.list_companies():
            print(f"{cid:20} {name:30} key={'yes' if has_key else 'no ':3} jobs={jobs:<6} photos={photos:<6} {created:%Y-%m-%d}")
    elif cmd == "export" and len(argv) == 2:
        with tenant.use(argv[1]):
            json.dump({"company_id": argv[1], "jobs": db.all_jobs()}, sys.stdout, ensure_ascii=False, indent=1)
    elif cmd == "erase" and len(argv) == 2:
        cid = argv[1]
        if cid == tenant.DEMO:
            sys.exit("Use the reset button for the demo.")
        if input(f"Erase every job, photo and setting of {cid}? Type the id to confirm: ").strip() != cid:
            sys.exit("Not erased.")
        for m in db.members_of(cid):                  # their logins go too
            auth.remove_person(m["user_id"])
        paths = db.delete_company_rows(cid)
        if paths and filestore.ENABLED:
            filestore.delete(paths)
        print(f"Erased {cid}: its rows and {len(paths)} photo files. Its key no longer works.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
