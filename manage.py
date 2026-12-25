"""Command line for the Audit Tracker. Run `python manage.py --help`."""
import argparse
import os
import sys
from pathlib import Path

from app import auth, backup, create_app, db
from app.config import ConfigError, data_dir, load_config


def main():
    ap = argparse.ArgumentParser(description="Office Audit Tracker")
    ap.add_argument("--data", metavar="FOLDER", help="data folder (default: AUDIT_TRACKER_DATA, or ./data)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="start the tracker")
    sub.add_parser("check", help="check settings, fields and database, then stop")
    p = sub.add_parser("reset-password", help="give a user a new one-time password and enable the account")
    p.add_argument("username")
    sub.add_parser("backup", help="back up the database now")
    p = sub.add_parser("restore", help="replace all data with a backup")
    p.add_argument("file", type=Path)
    p.add_argument("--yes", action="store_true", help="do not ask first")
    sub.add_parser("new-certificate", help="make a new HTTPS certificate, for example after the PC's name or IP changed")
    sub.add_parser("demo", help="fill an empty tracker with made-up projects")
    a = ap.parse_args()
    if os.name == "posix":
        os.umask(0o077)      # files with client data are for this account only
    if a.data:
        os.environ["AUDIT_TRACKER_DATA"] = a.data
    folder = data_dir()

    if a.cmd == "run":
        from app.server import run
        run(create_app(folder))
    elif a.cmd == "check":
        create_app(folder)
        print(f"Everything is in order. Data folder: {folder}")
    elif a.cmd == "reset-password":
        db.init(folder)
        con = db.connect(folder)
        u = con.execute("SELECT * FROM users WHERE username=?", (a.username,)).fetchone()
        if not u:
            sys.exit(f"There is no user called {a.username}")
        pw = auth.temp_password()
        with db.tx(con):
            auth.set_password(con, u["id"], pw, True)
            con.execute("UPDATE users SET active=1 WHERE id=?", (u["id"],))
            con.execute("DELETE FROM login_guard")
            con.execute("INSERT INTO activity(at,event,outcome,detail) VALUES(?,?,?,?)",
                        (db.now(), "Reset password", "ok", f"{u['username']}, from the command line"))
        print(f"Username: {u['username']}\nOne-time password: {pw}")
    elif a.cmd == "backup":
        print(f"Saved {backup.backup(folder, load_config(folder))}")
    elif a.cmd == "restore":
        backup.check(a.file)
        if not a.yes and input(f"Replace ALL current data with {a.file.name}? Type yes: ").strip().lower() != "yes":
            sys.exit("Nothing was changed.")
        safety = backup.restore(folder, a.file, load_config(folder))
        print(f"Restored. The data from before is in {safety}\nEveryone needs to sign in again.")
    elif a.cmd == "new-certificate":
        from app.server import certificate_info, make_certificate
        make_certificate(folder, load_config(folder)["hostnames"])
        print("New certificate for: " + ", ".join(certificate_info(folder)["names"]) + "\nRestart the tracker to use it.")
    elif a.cmd == "demo":
        from app.demo import fill
        fill(create_app(folder))


if __name__ == "__main__":
    try:
        main()
    except (ConfigError, backup.BackupError) as exc:
        sys.exit(f"Error: {exc}")
    except OSError as exc:
        sys.exit(f"Error: {exc}")
