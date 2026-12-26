"""Checks that an upgrade in place keeps every project, change, user and log entry. Needs only Python.

    python installers/check_upgrade.py before DATA-FOLDER            writes down what is there
    python installers/check_upgrade.py after DATA-FOLDER ADDRESS     compares, then signs in to the new version
"""
import json
import re
import sqlite3
import sys
from pathlib import Path

step, folder = sys.argv[1], Path(sys.argv[2])
con = sqlite3.connect(folder / "tracker.db", timeout=30)
note = Path("before-upgrade.json")
TABLES = ("projects", "changes", "users", "custom_fields", "project_testers", "activity")
settings = (folder / "config.json").read_text(encoding="utf-8")


def rows(table, columns, last=None):
    where = f" WHERE id<={last}" if last is not None else ""
    return [list(r) for r in con.execute(f"SELECT {','.join(columns)} FROM {table}{where} ORDER BY 1,2")]       # fixed names


if step == "before":
    kept = {}
    for t in TABLES:
        columns = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
        last = con.execute("SELECT MAX(id) FROM activity").fetchone()[0] if t == "activity" else None
        kept[t] = [columns, last, rows(t, columns, last)]
    assert len(kept["projects"][2]) > 40 and len(kept["changes"][2]) > 40 and len(kept["users"][2]) > 3, "too little data for a real check"
    note.write_text(json.dumps([settings, kept]), encoding="utf-8")
    print({t: len(k[2]) for t, k in kept.items()})
else:
    old_settings, kept = json.loads(note.read_text(encoding="utf-8"))
    assert json.loads(settings) == json.loads(old_settings), "config.json changed"
    for t, (columns, last, was) in kept.items():
        assert json.loads(json.dumps(rows(t, columns, last))) == was, f"{t} changed"
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    sys.argv[1:] = [sys.argv[3], ""]
    from check_install import get, version
    page = get("/projects").decode()
    assert re.search(r"SMOKE/(<wbr>)?TEST", get("/projects?q=smoke").decode()) and "Sl No" in page
    want = re.search(r'VERSION = "(.+)"', (Path(__file__).parents[1] / "app" / "config.py").read_text(encoding="utf-8"))[1]
    assert version() == want, f"{version()} is running, not {want}"
    print("Upgrade kept", {t: len(k[2]) for t, k in kept.items()}, "and", want, "is running")
