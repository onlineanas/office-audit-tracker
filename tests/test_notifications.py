"""The notifications: what each role sees, and that tidying a list never touches the history."""
import re
import time

from conftest import text

from app.notices import KINDS


def entries(b, show=""):
    page = text(b.get(f"/notifications?show={show}"))
    return re.findall(r"<li class=\"(unread)?\">(.*?)</div>\s*</li>", page, re.S)


def count(b):
    found = re.search(r'class="bell".*?</a>', text(b.get("/overview")), re.S)[0]
    return int((re.search(r"<b>(\d+)", found) or [0, 0])[1])


def test_changes_by_others_are_counted_until_read(browser, add):
    pid = add(project_name="Portal", ambak_audit_number="AUD1")
    m, r, v = browser("mona"), browser("rita"), browser("vik")
    for b in (m, r, v):
        b.post("/notifications/read", {"entry": "all"})
        assert count(b) == 0
    m.post(f"/projects/{pid}/edit", {"version": "1", "project_name": "New portal"})
    assert (count(m), count(r), count(v)) == (0, 1, 1)                      # not for the person who did it
    new, body = entries(r)[0]
    assert new and "Mona Test" in body and "<del>Portal</del>" in body and "<ins>New portal</ins>" in body and f'href="/projects/{pid}"' in body
    r.post(f"/projects/{pid}/cert", {"version": "2"})
    assert KINDS["cert"] in entries(v, "cert")[0][1] and "Rita Test" in entries(v, "cert")[0][1]
    assert "New portal" in entries(v, "projects")[0][1] and count(v) == 2
    v.get(f"/projects/{pid}")                                               # opening the project reads them
    assert count(v) == 0 and not entries(v, "unread")


def test_removing_changes_only_the_own_list(browser, add, con):
    pid = add(ambak_audit_number="AUD1")
    m, r, v = browser("mona"), browser("rita"), browser("vik")
    m.post(f"/projects/{pid}/edit", {"version": "1", "client_name": "Newer"})
    before = [tuple(x) for t in ("changes", "projects") for x in con.execute(f"SELECT * FROM {t}")]
    log = con.execute("SELECT MAX(id) FROM activity").fetchone()[0]
    old = [tuple(x) for x in con.execute("SELECT * FROM activity WHERE id<=?", (log,))]
    ref = con.execute("SELECT MAX(id) FROM changes").fetchone()[0]
    n, mine, others = count(r), len(entries(r)), len(entries(v))
    r.post("/notifications/read", {"entry": f"c-{ref}"})
    assert count(r) == n - 1 and len(entries(r)) == mine
    r.post("/notifications/remove", {"entry": f"c-{ref}"})
    assert len(entries(r)) == mine - 1 and len(entries(r, "removed")) == 1 and len(entries(v)) == others
    r.post("/notifications/restore", {"entry": f"c-{ref}"})
    assert len(entries(r)) == mine and not entries(r, "removed")
    r.post("/notifications/read", {"entry": "all"})
    r.post("/notifications/remove", {"entry": "all"})
    assert not entries(r) and len(entries(r, "removed")) == mine
    assert [tuple(x) for t in ("changes", "projects") for x in con.execute(f"SELECT * FROM {t}")] == before
    assert [tuple(x) for x in con.execute("SELECT * FROM activity WHERE id<=?", (log,))] == old


def test_users_and_sign_ins_are_for_admins(browser, app, uid, con):
    boss, mona = browser("boss"), browser("mona")
    boss.post("/notifications/read", {"entry": "all"})
    browser().login("mona", "wrong password")
    page = " ".join(b for _, b in entries(boss, "signins"))
    assert "Sign-in failed" in page and "10.0.0.5" in page and count(boss) == 1
    mona_id = uid["mona"]
    boss.post(f"/users/{mona_id}/save", {"full_name": "Mona Test", "role": "auditor", "active": "1"})
    assert "role: manager → auditor" in entries(boss, "users")[0][1]
    for kind in ("users", "files", "signins"):
        assert mona.get(f"/notifications?show={kind}").status_code == 403
    vik = browser("vik")
    page = text(vik.get("/notifications"))
    assert "Sign-in failed" not in page and "Changed user" not in page
    ref = con.execute("SELECT id FROM activity WHERE event='Changed user'").fetchone()[0]
    assert mona.post("/notifications/remove", {"entry": f"a-{ref}"}).status_code == 404
    # the office can open them to all, still without addresses
    app.config["CFG"]["security_notices"] = "all"
    try:
        page = text(vik.get("/notifications?show=users")) + text(vik.get("/notifications?show=signins"))
        failed = next(b for _, b in entries(vik, "signins") if "Sign-in failed" in b)
        assert "Changed user" in page and "10.0.0.5" not in failed and "Wrong username" not in failed
    finally:
        app.config["CFG"]["security_notices"] = "admin"


def test_my_activity(browser, add):
    pid = add(project_name="Portal")
    vik, mona = browser("vik"), browser("mona")
    mona.post(f"/projects/{pid}/edit", {"version": "1", "client_name": "Newer"})
    mona.get("/export")
    browser().login("mona", "wrong password")
    page = " ".join(b for _, b in entries(mona, "mine"))
    for word in ("Newer", "Exported to Excel", "Signed in", "Sign-in failed", "10.0.0.5"):
        assert word in page, word
    assert "Vik" not in page and "Boss" not in page
    page = " ".join(b for _, b in entries(vik, "mine"))
    assert "Signed in" in page and "Mona" not in page and "Newer" not in page
    seen = " ".join(b for _, b in entries(vik))
    assert "Newer" in seen and "Exported to Excel" not in seen and "Mona Test · " not in seen


def test_every_kind_of_event_reaches_an_admin(browser, app, folder, con, monkeypatch):
    """Whatever the app writes to the log is an entry, unless it is a page view or already in the project history."""
    from app import backup, notices
    from app.config import APP_DIR
    source = (APP_DIR / "views.py").read_text(encoding="utf-8") + (APP_DIR / "backup.py").read_text(encoding="utf-8")
    events = set(re.findall(r'log_event\("([^"]+)"', source)) - {"Viewed project", "Searched"}
    con.executemany("INSERT INTO activity(at,user_name,event,outcome) VALUES('2030-01-01T00:00:00Z','mona',?,'ok')", [(e,) for e in events])
    con.commit()
    boss = browser("boss")
    shown = " ".join(b for _, b in entries(boss) + entries(boss, "files") + entries(boss, "users"))
    missing = {e for e in events if f"<b>{e}</b>" not in shown}
    assert missing == events & set(notices.ELSEWHERE)
    backup.daily(folder, app.config["CFG"])
    monkeypatch.setattr(backup, "backup", lambda *a: 1 / 0)
    try:
        backup.daily(folder, app.config["CFG"])
    except ZeroDivisionError:
        pass
    n = count(boss)
    assert "Daily backup" in entries(boss, "files")[0][1] or "Daily backup" in " ".join(b for _, b in entries(boss, "files"))
    assert any(new and "Daily backup" in b and "could not be made" in b for new, b in entries(boss, "signins")) and n


def test_an_import_is_one_entry_and_archived_projects_are_hidden(browser, add, con):
    pid = add(project_name="Gone away")
    mona = browser("mona")
    assert any("Gone away" in b for _, b in entries(mona))
    browser("boss").post(f"/projects/{pid}/archive")
    assert not any("Gone away" in b for _, b in entries(mona))
    con.execute("INSERT INTO activity(at,user_name,event,outcome,detail) VALUES('2030-01-01T00:00:00Z','boss','Imported projects','ok','300 added')")
    con.commit()
    assert "300 added" in entries(mona, "projects")[0][1]


def test_wrong_requests(browser):
    b = browser("vik")
    for do, entry, code in (("remove", "c-1", 404), ("remove", "x-1", 404), ("remove", "a-" + "9" * 40, 404), ("remove", "", 404), ("restore", "all", 400), ("burn", "all", 404)):
        assert b.post(f"/notifications/{do}", {"entry": entry}).status_code == code, (do, entry)
    for page in ("0", "-1", "x", "99999999999"):
        assert b.get(f"/notifications?page={page}&show=<b>").status_code == 200


def test_many_entries_stay_quick(browser, add, con):
    pid = add()
    con.executemany("INSERT INTO changes(project_id,version,user_id,user_name,at,action,field,old,new) VALUES(?,?,999,'X','2026-01-01T00:00:00Z','changed','remarks','a','b')",
                    [(pid, v) for v in range(2, 20002)])
    con.executemany("INSERT INTO activity(at,user_name,event,outcome) VALUES('2026-01-01T00:00:00Z','x','Viewed page','ok')", [()] * 50000)
    con.commit()
    b = browser("boss")
    for url in ("/overview", "/notifications", "/notifications?page=300"):
        t = time.perf_counter()
        assert b.get(url).status_code == 200
        assert time.perf_counter() - t < 1.5, url


def test_an_older_data_folder_starts_without_a_flood(folder, app, con):
    from app import db
    con.execute("INSERT INTO activity(at,user_name,event,outcome) VALUES('2026-01-01T00:00:00Z','x','Sign-in failed','failed')")
    con.execute("DROP TABLE notices")
    con.execute("ALTER TABLE users DROP COLUMN notice_base")
    con.commit()
    db.init(folder)
    top = con.execute("SELECT MAX(id) FROM activity").fetchone()[0]
    assert {r[0] for r in con.execute("SELECT notice_base FROM users")} == {top}
