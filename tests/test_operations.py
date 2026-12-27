"""Backup, restore, the real server over HTTPS, and size."""
import http.client
import json
import os
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import text

from app import backup, create_app, db
from app.config import load_config

ROOT = Path(__file__).resolve().parent.parent


def test_backup_and_restore(browser, add, folder):
    add(project_name="BEFORE")
    cfg = {**load_config(folder), "backup_second_folder": str(folder / "usb")}
    saved = backup.backup(folder, cfg)
    assert (folder / "usb" / saved.name).exists()
    add(project_name="AFTER")
    m = browser("mona")
    safety = backup.restore(folder, folder / "usb" / saved.name, cfg)
    assert m.get("/projects").status_code == 302        # everyone signs in again
    page = text(browser("mona").get("/projects"))
    assert "BEFORE" in page and "AFTER" not in page
    backup.restore(folder, safety, cfg)                  # and the restore itself can be undone
    assert "AFTER" in text(browser("mona").get("/projects"))


def test_bad_backups_are_refused(folder, app):
    junk = folder / "junk.db"
    junk.write_bytes(b"hello" * 1000)
    for f in (junk, folder / "missing.db"):
        with pytest.raises(backup.BackupError):
            backup.restore(folder, f, load_config(folder))


def test_failing_second_folder_is_reported(browser, folder, app):
    blocker = folder / "file"
    blocker.write_text("x")
    backup.backup(folder, {**load_config(folder), "backup_second_folder": str(blocker / "sub")})
    assert "failed" in text(browser("boss").get("/system"))


def test_backups_at_the_same_moment(folder, app, monkeypatch):
    """Found by the attack scan: they used to write to the same file."""
    cfg = app.config["CFG"]
    with ThreadPoolExecutor(8) as pool:
        made = list(pool.map(lambda _: backup.backup(folder, cfg), range(16)))
    assert len(set(made)) == 16 and not list((folder / "backups").glob("*.part"))
    for f in made:
        backup.check(f)

    def busy(*_a, **_k):
        raise PermissionError
    monkeypatch.setattr(Path, "unlink", busy)       # Windows, while an old backup is being downloaded
    backup._trim(folder / "backups", 1)


def test_old_backups_are_trimmed(folder, app):
    for _ in range(4):
        backup.backup(folder, {**load_config(folder), "backup_keep": 2})
    assert len(list((folder / "backups").glob("tracker-*.db"))) == 2


def test_password_reset_from_the_command_line(folder, app, browser):
    out = subprocess.run([sys.executable, str(ROOT / "manage.py"), "--data", str(folder), "reset-password", "boss"], capture_output=True, text=True, check=True)
    assert browser().login("boss", out.stdout.strip().rsplit(" ", 1)[1]).status_code == 302


def test_backup_settings_from_the_screen(browser, folder, app):
    boss, usb = browser("boss"), folder.parent / (folder.name + "-usb")
    assert "Keep a backup away" in text(boss.get("/overview"))
    for bad in ({"backup_time": "25:00"}, {"backup_time": "09:00", "backup_second_folder": "relative/path"},
                {"backup_time": "09:00", "backup_second_folder": str(folder / "inside")}):
        assert boss.post("/system/settings", bad).status_code == 400
    assert boss.post("/system/settings", {"backup_time": "09:30", "backup_second_folder": str(usb)}).status_code == 302
    assert len(list(usb.glob("tracker-*.db"))) == 1 and not list(usb.glob("*.tmp"))
    cfg = load_config(folder)       # still there after a restart
    assert (cfg["backup_time"], cfg["backup_second_folder"], cfg["port"]) == ("09:30", str(usb), 8443)


def test_data_from_version_1_0_is_upgraded(folder, app, browser):
    con = db.connect(folder)
    con.execute("ALTER TABLE users DROP COLUMN temp_until")
    con.close()
    db.init(folder)
    assert browser("vik").get("/projects").status_code == 200


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live(tmp_path):
    port, plain = free_port(), free_port()
    (tmp_path / "config.json").write_text(json.dumps({"port": port, "http_redirect_port": plain}))
    p = subprocess.Popen([sys.executable, str(ROOT / "manage.py"), "--data", str(tmp_path), "run"], stderr=subprocess.PIPE, env=os.environ.copy())
    threading.Thread(target=p.stderr.read, daemon=True).start()
    for _ in range(150):
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            break
        except OSError:
            time.sleep(0.2)
    yield port, plain, tmp_path, p
    p.kill()
    p.wait()


def fetch(port, folder, path="/healthz"):
    ctx = ssl.create_default_context(cafile=str(folder / "certificate.crt"))
    with urllib.request.urlopen(f"https://localhost:{port}{path}", context=ctx, timeout=15) as r:
        return r.status


def test_real_server_uses_https_with_a_matching_certificate(live):
    port, plain, folder, _ = live
    assert fetch(port, folder) == 200
    c = http.client.HTTPConnection("localhost", plain, timeout=5)
    c.request("GET", "/x", headers={"Host": f"officepc:{plain}"})
    r = c.getresponse()
    assert r.status == 302 and r.getheader("Location") == f"https://officepc:{port}/"
    with pytest.raises((ssl.SSLError, OSError)):        # old TLS is refused
        old = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        old.check_hostname, old.verify_mode = False, ssl.CERT_NONE
        old.minimum_version = old.maximum_version = ssl.TLSVersion.TLSv1_1
        old.wrap_socket(socket.create_connection(("127.0.0.1", port)), server_hostname="localhost")


def test_silent_connections_do_not_block_others(live):
    port, _, folder, _ = live
    held = [socket.create_connection(("127.0.0.1", port)) for _ in range(10)]
    t = time.time()
    assert fetch(port, folder) == 200 and time.time() - t < 3
    for s in held:
        s.close()


def test_oversized_upload_gets_a_readable_answer(live):
    port, _, folder, _ = live
    c = http.client.HTTPSConnection("localhost", port, timeout=30, context=ssl.create_default_context(cafile=str(folder / "certificate.crt")))
    c.request("POST", "/login", body=b"a=" + b"x" * (14 * 1024 * 1024), headers={"Content-Type": "application/x-www-form-urlencoded"})
    r = c.getresponse()
    assert r.status == 413 and b"limit is 10 MB" in r.read()


def test_garbage_does_not_stop_the_server(live):
    port, _, folder, p = live
    for junk in (b"GET / HTTP/1.1\r\n\r\n", b"\x00" * 5000, b"\x16\x03\x01\xff\xff"):
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            s.sendall(junk)
    assert fetch(port, folder) == 200 and p.poll() is None


def test_data_survives_a_sudden_stop(live):
    port, _, folder, p = live
    p.kill()
    p.wait()
    again = subprocess.Popen([sys.executable, str(ROOT / "manage.py"), "--data", str(folder), "run"], stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                assert fetch(port, folder) == 200
                break
            except urllib.error.URLError:
                time.sleep(0.2)
        else:
            pytest.fail("did not come back")
    finally:
        again.kill()
        again.wait()


def test_ten_thousand_projects_stay_quick(app, browser, con, uid):
    """The assumed size: 10,000 projects. Limits are generous so a slow PC does not fail them."""
    model = app.config["MODEL"]
    boss = con.execute("SELECT * FROM users WHERE username='boss'").fetchone()
    with db.tx(con):
        for i in range(10_000):
            model.add(con, boss, {"project_name": f"CLIENT{i % 300}/WEB/APP{i}", "client_name": f"Client {i % 300}", "project_code": f"P-{i}",
                                  "due_date": f"2026-{i % 12 + 1:02d}-{i % 28 + 1:02d}", "auditing_period": "Version 1 - 01-02-2026 to 09-02-2026"},
                      "", [uid["tara"]] if i % 3 == 0 else [])
    v, took = browser("rita"), {}
    for url, limit in (("/overview", 3), ("/projects", 3), ("/projects?q=app9876", 3), ("/projects?view=new&sort=client_name", 3), ("/calendar?month=2026-03", 4), ("/export", 60)):
        t = time.time()
        assert v.get(url).status_code == 200
        took[url] = round(time.time() - t, 2)
        assert took[url] < limit, took
    print("\n10,000 projects, seconds:", took)


def test_users_of_an_older_version_are_kept_when_the_auditor_role_is_added(folder):
    create_app(folder)
    con = db.connect(folder)
    con.execute("PRAGMA foreign_keys=OFF")
    sql = con.execute("SELECT sql FROM sqlite_master WHERE name='users'").fetchone()[0].replace("'auditor',", "")
    con.executescript("ALTER TABLE users RENAME TO gone;" + sql + ";INSERT INTO users SELECT * FROM gone;DROP TABLE gone;")
    before = [tuple(r) for r in con.execute("SELECT * FROM users")]
    con.close()
    for _ in range(2):
        create_app(folder)
    con = db.connect(folder)
    assert before and [tuple(r) for r in con.execute("SELECT * FROM users")] == before
    con.execute("UPDATE users SET role='auditor'")
    assert not con.execute("PRAGMA foreign_key_check").fetchall()
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE users SET role='king'")
    con.close()


def test_demo_data_has_every_state(folder):
    """The made-up projects show what the app can do, with a believable history."""
    from datetime import date

    from app import create_app, demo
    app = create_app(folder)
    demo.fill(app)
    con = db.connect(folder)
    counts = app.config["MODEL"].upload_counts(con, date.today())
    assert counts.pop("") == 50 and all(counts.values()), counts
    assert con.execute("SELECT COUNT(DISTINCT substr(at,1,10)) FROM changes").fetchone()[0] > 20
    assert con.execute("SELECT MAX(at) FROM changes").fetchone()[0] <= db.now()
    text = " ".join(r[0] for r in con.execute("SELECT data FROM projects"))
    assert "Not assigned" in text and "Version 3" in text and "2. " in text
    con.close()


def test_visitor_address_behind_a_web_server():
    from app.server import real_visitor
    seen = []
    wrapped = real_visitor(lambda environ, start: seen.append(environ["REMOTE_ADDR"]))
    for peer, header in (("127.0.0.1", "192.168.1.20"), ("127.0.0.1", "6.6.6.6, 192.168.1.20"),   # the visitor made up the first one
                         ("192.168.1.30", "6.6.6.6"), ("127.0.0.1", "<script>"), ("127.0.0.1", "")):
        wrapped({"REMOTE_ADDR": peer, "HTTP_X_FORWARDED_FOR": header}, None)
    assert seen == ["192.168.1.20", "192.168.1.20", "192.168.1.30", "127.0.0.1", "127.0.0.1"]


def test_linux_installer_never_needs_the_package_sources():
    """A broken apt source on the computer stopped version 1.0.3. Only a bare system without any downloader may use it."""
    text = (ROOT / "installers" / "linux" / "install.sh").read_text(encoding="utf-8")
    before, rest = text.split("add_downloader() {", 1)
    assert "apt-get" not in before + rest.split("\n}\n", 1)[1]
