"""Section 7 of the requirements, and common web attacks."""
import re
import sqlite3
import time

import pytest
from conftest import BASE, PW, text

from app import auth

ADMIN = ["/activity", "/activity/export", "/users", "/fields", "/system"]
STAFF = ["/import", "/projects/new"]
ALL = ["/overview", "/notifications", "/projects", "/calendar", "/export", "/projects/1", "/password"]
POSTS = {"/projects/new": "manager", "/import": "manager", "/import/abc": "manager", "/projects/1/archive": "admin", "/projects/1/restore": "admin",
         "/projects/1/status": "manager", "/users": "admin", "/users/1/save": "admin", "/users/1/reset": "admin", "/users/sign-in-rules": "admin", "/fields": "admin", "/fields/1/save": "admin",
         "/fields/1/hide": "admin", "/system/backup": "admin", "/system/download": "admin", "/system/settings": "admin"}


# ---------- access ----------
def test_nothing_opens_without_signing_in(browser, add, con):
    add()
    b = browser()
    for url in ALL + STAFF + ADMIN:
        r = b.get(url)
        assert r.status_code == 302 and "/login" in r.location, url
    seen = con.execute("SELECT COUNT(*) FROM activity").fetchone()[0]
    assert b.get("/favicon.ico").status_code == 200 and con.execute("SELECT COUNT(*) FROM activity").fetchone()[0] == seen
    token = b.token("/login")
    for url in [*POSTS, "/projects/1/edit", "/projects/1/stage", "/projects/1/cert", "/projects/seen", "/notifications/read", "/logout"]:
        assert "/login" in b.post(url, token=token).location, url
    assert con.execute("SELECT COUNT(*) FROM activity WHERE outcome='blocked' AND event='Sign-in needed'").fetchone()[0] >= 20


def test_every_route_is_covered_by_a_check(app):
    """A new page must be listed here, so nobody forgets its permission test."""
    known = {re.sub(r"\d+|abc", "#", u) for u in [*ALL, *STAFF, *ADMIN, *POSTS, "/projects/1/edit", "/projects/1/stage", "/projects/1/cert", "/projects/seen", "/notifications/read",
             "/logout", "/", "/login", "/certificate", "/healthz", "/favicon.ico", "/help"]}
    rules = {re.sub(r"<any\((.+?)\):\w+>", lambda m: m[1].split(",")[0], r.rule) for r in app.url_map.iter_rules() if r.endpoint != "static"}
    assert {re.sub(r"<.+?>", "#", r) for r in rules} <= known


@pytest.mark.parametrize("name", ["mona", "rita", "tara", "vik"])
def test_roles_are_enforced_on_the_server(browser, add, name):
    add()
    b = browser(name)
    for url in ADMIN + ([] if name in ("mona", "rita") else STAFF):
        assert b.get(url).status_code == 403, url
    token = b.token()
    for url, need in POSTS.items():
        if need == "admin" or name not in ("mona", "rita"):
            assert b.post(url, {"username": "x", "role": "admin"}, token=token).status_code == 403, url


@pytest.mark.parametrize("name,own,other", [("boss", 302, 302), ("mona", 302, 302), ("rita", 302, 302), ("tara", 302, 403), ("vik", 403, 403)])
@pytest.mark.work
def test_who_may_change_a_project(browser, add, uid, con, name, own, other):
    """The whole permission table of section 3, for a project assigned to tara and one that is not."""
    b = browser(name)
    for expected, pid in ((own, add(testers=[uid["tara"]])), (other, add())):
        opened = b.get(f"/projects/{pid}/edit").status_code
        assert opened == (200 if expected == 302 else 403)
        assert b.post(f"/projects/{pid}/stage", {"stage": "Testing"}).status_code == expected
        assert b.post(f"/projects/{pid}/edit", {"version": "2", "remarks": "changed"}).status_code == expected
        row = con.execute("SELECT stage,data FROM projects WHERE id=?", (pid,)).fetchone()
        assert (row["stage"] == "Testing" and "changed" in row["data"]) == (expected == 302)
        assert b.get(f"/projects/{pid}").status_code == 200 and b.get("/export").status_code == (403 if name == "vik" else 200)


def test_a_viewer_only_looks(browser, app, add):
    pid, v = add(), browser("vik")
    page = text(v.get("/projects")) + text(v.get(f"/projects/{pid}")) + text(v.get("/overview"))
    for word in ("Export to Excel", "Import", "Add project", ">Edit", "Re-verification", "Correct"):
        assert word not in page, word
    for url in ("/export", "/export?extra=1", "/import", "/projects/new", f"/projects/{pid}/edit"):
        assert v.get(url).status_code == 403, url
    app.config["CFG"]["viewers_export"] = True
    assert v.get("/export").status_code == 200 and "Export to Excel" in text(v.get("/projects"))


def test_unknown_role_or_field_cannot_be_slipped_in(browser, add, con):
    """Extra form fields are ignored or refused, never stored."""
    pid = add()
    m = browser("mona")
    m.post(f"/projects/{pid}/edit", {"version": "1", "remarks": "x", "archived": "1", "created_by": "1", "id": "99", "nonsense": "1"})
    row = con.execute("SELECT * FROM projects").fetchone()
    assert row["archived"] == 0 and row["id"] == pid and "nonsense" not in row["data"]


def test_role_change_applies_at_once(browser, uid):
    m = browser("mona")
    assert m.get("/projects/new").status_code == 200
    browser("boss").post(f"/users/{uid['mona']}/save", {"full_name": "Mona Test", "role": "viewer", "active": "1"})
    assert m.get("/projects/new").status_code == 403


def test_someone_elses_import_cannot_be_opened(browser):
    r = browser("mona").post("/import", {"cells": "Mirox Project Name\tClient Name\tRemarks\nA\tB\tC"})
    assert browser("mona").get(r.location).status_code == 200
    assert browser("boss").get(r.location).status_code == 404


# ---------- password guessing ----------
def test_five_wrong_passwords_lock_for_five_minutes(browser, monkeypatch, con):
    start = time.time()
    monkeypatch.setattr(auth.time, "time", lambda: start)       # a slow computer must not use up the five minutes
    b = browser()
    for _ in range(5):
        assert b.login("vik", "wrong-password").status_code == 401
    assert b.login("vik", PW).status_code == 429
    assert browser(ip="10.0.0.99").login("vik", PW).status_code == 429
    assert browser("mona")
    monkeypatch.setattr(auth.time, "time", lambda: start + 299)
    assert b.login("vik", PW).status_code == 429
    monkeypatch.setattr(auth.time, "time", lambda: start + 302)
    assert b.login("vik", PW).status_code == 302
    events = [r[0] for r in con.execute("SELECT event FROM activity WHERE user_name='vik' ORDER BY id")]
    assert events.count("Sign-in failed") == 5 and "Sign-in blocked" in events and events[-1] == "Signed in"


def test_unknown_names_answer_the_same_and_lock_too(browser):
    a, b = browser(), browser(ip="10.0.0.7")
    ra, rb = a.login("nobody.here", "wrong-password"), b.login("vik", "wrong-password")

    def strip(r):
        return re.sub(r'value="[^"]*"', "", text(r))
    assert ra.status_code == rb.status_code and strip(ra) == strip(rb)
    for _ in range(4):
        a.login("nobody.here", "x")
    assert a.login("nobody.here", "x").status_code == 429


def test_one_address_cannot_try_many_names(browser):
    b = browser(ip="10.0.0.66")
    codes = [b.login(f"user{i}", "x").status_code for i in range(31)]
    assert codes[-1] == 429 and browser("mona")


def test_passwords_are_hashed_and_never_logged(browser, con, folder):
    b = browser()
    b.login("vik", "Typed-Secret-1")
    b.login("Typed-Secret-1", "x")          # password typed in the username box
    b.get("/login?password=Typed-Secret-1")
    b = browser("vik")
    b.get("/projects?password=Typed-Secret-1&token=Typed-Secret-1")
    b.post("/password", {"old": PW, "new": "Typed-Secret-1", "again": "Typed-Secret-1"})
    assert all(r[0].startswith("scrypt:") for r in con.execute("SELECT password_hash FROM users"))
    dump = "\n".join(con.iterdump()) + "".join(p.read_text() for p in (folder / "logs").iterdir())
    assert "Typed-Secret-1" not in dump and PW not in dump


def test_one_time_passwords_expire(browser, con, monkeypatch):
    page = text(browser("boss").post("/users", {"username": "late", "full_name": "Late", "role": "viewer"}))
    pw = re.search(r"<code>(.+?)</code>", page)[1]
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 8 * 86400)
    r = browser().login("late", pw)
    assert r.status_code == 401 and "has expired" in text(r)


def test_user_is_told_about_failed_sign_ins(browser):
    browser("vik")
    browser().login("vik", "wrong-password")
    b = browser("vik")
    assert "1 failed sign-in on your account" in text(b.get("/projects"))
    assert "failed sign-in" not in text(browser("vik").get("/projects"))


# ---------- injection ----------
SQLI = ["' OR '1'='1", "'; DROP TABLE projects;--", "\" OR 1=1 --", "%' UNION SELECT password_hash FROM users--", "\\", "\x00"]


def test_sql_injection(browser, add, con):
    add()
    b, a = browser("boss"), browser()
    for s in SQLI:
        assert a.login(s, s).status_code in (401, 429)
        for k in ("q", "sort", "dir", "stage", "tester", "view"):
            r = b.get("/projects", query_string={k: s})
            assert r.status_code == 200 and "scrypt" not in text(r)
        assert "ACME" not in text(b.get("/projects", query_string={"q": "zzz" + s}))
        for k in ("q", "user", "from", "to", "show", "page"):
            assert b.get("/activity", query_string={k: s}).status_code == 200
        pid = add(project_name="N" + s, remarks=s)
        assert b.get(f"/projects/{pid}").status_code == 200
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == len(SQLI) + 1


def test_script_injection_is_escaped_everywhere(browser, add, uid):
    x = '"><script>alert(1)</script><img src=x onerror=alert(1)>'
    boss = browser("boss")
    boss.post("/users", {"username": "evil", "full_name": x, "role": "tester"})
    boss.post("/fields", {"label": x, "type": "text"})
    pid = add(project_name=x, client_name=x, remarks=x, due_date="2026-03-01", custom_1=x)
    m = browser("mona")
    r = m.post("/import", {"cells": f"Mirox Project Name\tClient Name\t{x.replace(chr(34), '')}\n{x.replace(chr(34), '')}\tB\tC"})
    pages = [f"/projects?q={x}", "/projects?cols=all", f"/projects/{pid}", f"/projects/{pid}/edit", "/calendar?month=2026-03",
             "/users", "/fields", f"/activity?show=all&q={x}", f"/login?next={x}", f"/{x}"]
    boss.get("/projects", query_string={"q": x})
    for url in pages:
        assert "<script>alert" not in text(boss.get(url)) and "<img src=x" not in text(boss.get(url)), url
    assert "<script>alert" not in text(m.get(r.location))


# ---------- forged requests ----------
@pytest.mark.work
def test_posts_need_the_form_token(browser, add, con):
    add()
    b = browser("boss")
    for token in (None, "0" * 64, "é", browser("mona").token()):
        for url in ("/projects/1/stage", "/projects/1/cert", "/users", "/system/backup", "/logout"):
            assert b.post(url, {"stage": "Closed"}, token=token).status_code == 400
    assert con.execute("SELECT stage FROM projects").fetchone()[0] == "Proposal"
    assert browser().post("/login", {"username": "boss", "password": PW}, token=None).status_code == 400
    assert con.execute("SELECT COUNT(*) FROM activity WHERE event='Form refused' AND outcome='blocked'").fetchone()[0] == 21


def test_get_never_changes_projects(browser, add):
    add()
    for url in ("/projects/1/stage", "/projects/1/cert", "/projects/1/archive", "/logout", "/system/backup", "/users/1/reset"):
        assert browser("boss").get(url).status_code == 405


# ---------- sessions ----------
def cookie(b):
    return b.c.get_cookie("__Host-session").value


def replay(app, value):
    c = app.test_client()
    c.set_cookie("__Host-session", value, secure=True, path="/")
    return c.get("/projects", base_url=BASE).status_code


def test_old_cookies_stop_working(app, browser, uid):
    b = browser("vik")
    old = cookie(b)
    assert replay(app, old) == 200
    b.post("/logout")
    assert replay(app, old) == 302
    b, other = browser("vik"), browser("vik")
    old = cookie(b)
    b.post("/password", {"old": PW, "new": "another-good-1", "again": "another-good-1"})
    assert replay(app, old) == 302 and replay(app, cookie(other)) == 302 and replay(app, cookie(b)) == 200
    browser("boss").post(f"/users/{uid['vik']}/save", {"full_name": "V", "role": "viewer", "active": "0"})
    assert replay(app, cookie(b)) == 302


def test_sessions_expire(app, browser, monkeypatch):
    b = browser("vik")
    real = time.time
    monkeypatch.setattr(auth.time, "time", lambda: real() + 8 * 3600 + 5)
    assert b.get("/projects").status_code == 302


def test_cookies_and_headers_are_strict(browser, con):
    b = browser()
    r = b.login("vik")
    c = next(h for h in r.headers.getlist("Set-Cookie") if h.startswith("__Host-session"))
    assert "Secure" in c and "HttpOnly" in c and "SameSite=Lax" in c
    raw = c.split("=", 1)[1].split(";")[0]
    assert raw not in "\n".join(con.iterdump())         # only a digest is stored
    h = b.get("/projects").headers
    assert "script-src 'self'" in h["Content-Security-Policy"] and "unsafe" not in h["Content-Security-Policy"]
    assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff" and h["Cache-Control"] == "no-store"


def test_sign_in_does_not_redirect_elsewhere(browser):
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)", "/\t/evil.example"):
        b = browser()
        assert b.post("/login", {"username": "vik", "password": PW, "next": bad}, page="/login").location == "/"
    b = browser()
    assert b.post("/login", {"username": "vik", "password": PW, "next": "/projects/3?x=1"}, page="/login").location == "/projects/3?x=1"


def test_files_outside_static_cannot_be_read(browser):
    for url in ("/static/../config.py", "/static/..%2f..%2fdata/tracker.db", "/static/%2e%2e/fields.json", "/tracker.db", "/certificate.key"):
        assert browser("boss").get(url).status_code == 404


def test_oversized_requests_are_refused(browser):
    b = browser("mona")
    r = b.post("/import", {"cells": "a" * (13 * 1024 * 1024)})
    assert r.status_code == 413 and "limit is 10 MB" in text(r)


# ---------- logs ----------
def test_logs_cannot_be_edited(browser, add, con):
    add()
    for table in ("activity", "changes"):
        for sql in (f"DELETE FROM {table}", f"UPDATE {table} SET at='x'",
                    f"INSERT OR REPLACE INTO {table} SELECT * FROM {table} LIMIT 1"):
            with pytest.raises(sqlite3.Error, match="append-only"):
                con.execute(sql)
    with pytest.raises(sqlite3.Error, match="never deleted"):
        con.execute("DELETE FROM projects")


def test_activity_shows_who_from_where_and_with_what(browser, con):
    b = browser("vik", ip="192.168.1.44")
    b.get("/users")
    b.get("/projects?q=water")
    r = con.execute("SELECT * FROM activity WHERE path='/users'").fetchone()
    assert (r["user_name"], r["ip"], r["browser"], r["outcome"], r["status"]) == ("vik", "192.168.1.44", "Chrome 143 on Windows", "blocked", 403)
    assert r["language"].startswith("en-IN") and re.fullmatch("[0-9a-f]{32}", r["device_id"]) and r["at"].endswith("Z")
    page = text(browser("boss").get("/activity?user=vik"))
    assert "192.168.1.44" in page and "Not allowed" in page and "water" not in page
    assert "water" in text(browser("boss").get("/activity?user=vik&show=all"))
    assert browser("boss").get("/activity/export").status_code == 200


def test_control_characters_cannot_break_the_log(browser, folder):
    """Anyone can request an address with odd characters. The admin must still be able to export the log."""
    browser().get("/x%0b%01%0d%0a2026-01-01 INFO forged")
    browser().login("a\x0bb", "x")
    browser("vik").get("/projects?q=%0b%00%1f")
    assert browser("boss").get("/activity/export?show=all").status_code == 200
    assert not any(line.startswith("2026-01-01 INFO forged") for line in (folder / "logs" / "app.log").read_text().splitlines())


def test_backup_download_is_admin_only_and_logged(browser, con):
    r = browser("boss").post("/system/download")
    assert r.status_code == 200 and r.data.startswith(b"SQLite format 3")
    assert con.execute("SELECT COUNT(*) FROM activity WHERE event='Downloaded a backup' AND user_name='boss'").fetchone()[0] == 1


def test_forwarded_header_cannot_fake_the_address(app, con):
    app.test_client().get("/login", base_url=BASE, headers={"X-Forwarded-For": "6.6.6.6"})
    assert con.execute("SELECT ip FROM activity ORDER BY id DESC").fetchone()[0] == "127.0.0.1"


@pytest.mark.parametrize("bad", ["1 AND 1=1 -- ", "1' AND '1'='1' -- ", "0' OR '1'='1' -- ", "0' AND '1'='1' -- ", "x' OR 1=1 -- ", "x', role='admin', active=1 -- ", "x' UNION ALL SELECT NULL -- ", "1/0", "save", "/save",
                                 "../../../../etc/passwd", "c:/Windows/system.ini", "/WEB-INF/web.xml"])
def test_saving_a_user_takes_every_value_as_text(browser, uid, con, bad):
    """The attack scan guessed at SQL injection and path traversal here, so each box gets such values."""
    def users():
        return {r["id"]: tuple(r) for r in con.execute("SELECT id, username, full_name, role, active, password_hash FROM users")}
    b, vik, good = browser("boss"), uid["vik"], {"full_name": "Vik V", "role": "viewer", "active": "1"}
    assert b.post(f"/users/{vik}/save", good).status_code == 302
    before = users()
    for box in ("full_name", "role", "active"):
        page = b.post(f"/users/{vik}/save", {**good, box: bad})
        assert page.status_code == (400 if box == "role" else 302) and "root:" not in text(page) and "[drivers]" not in text(page)
        now = users()
        assert {i: u for i, u in now.items() if i != vik} == {i: u for i, u in before.items() if i != vik}
        want = {"full_name": (" ".join(bad.split()), "viewer", 1), "role": ("Vik V", "viewer", 1), "active": ("Vik V", "viewer", 0)}[box]
        assert now[vik][2:5] == want
        b.post(f"/users/{vik}/save", good)
    me = uid["boss"]            # the scan tried it on its own account, which cannot be switched off
    assert "cannot disable your own" in text(b.post(f"/users/{me}/save", {"full_name": users()[me][2], "role": "admin", "active": bad}))
    assert users()[me] == before[me]
    assert b.post(f"/users/{bad}/save", good).status_code in (404, 405)


def test_a_downloaded_backup_is_never_shown_as_a_page(browser, add):
    """It holds whatever text was typed, so the browser must save it and not read it as HTML."""
    add(project_name="<script>alert(1);</script>")
    r = browser("boss").post("/system/download")
    assert b"<script>alert(1);</script>" in r.data and r.mimetype == "application/octet-stream"
    assert r.headers["Content-Disposition"].startswith("attachment") and r.headers["X-Content-Type-Options"] == "nosniff"
