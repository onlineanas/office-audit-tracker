"""Checks a fresh installation from the outside, as a browser would. Needs only Python.

    python installers/check_install.py https://localhost:8443 ONE-TIME-PASSWORD

With an empty password it only signs in, for check_upgrade.py.
"""
import http.cookiejar
import io
import re
import ssl
import sys
import urllib.parse
import urllib.request
import zipfile

base, first = sys.argv[1].rstrip("/"), sys.argv[2]
NEW = "smoke-test-pass-7"
ctx = ssl._create_unverified_context()      # self-signed; this only runs against the machine just installed
web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get(path):
    with web.open(base + path, timeout=30) as r:
        return r.read()


def post(path, page, **data):
    token = re.search(rb'name="_token" value="(\w+)"', get(page))[1].decode()
    with web.open(base + path, urllib.parse.urlencode({**data, "_token": token}).encode(), timeout=30) as r:
        return r.read().decode()


def version():
    return re.search(r"app\.js\?v=([\d.]+)", get("/projects").decode())[1]


if first:
    assert "Choose your own password" in post("/login", "/login", username="admin", password=first)
    assert "Password changed" in post("/password", "/password", old=first, new=NEW, again=NEW)
    assert "Project added" in post("/projects/new", "/projects/new", project_name="SMOKE/TEST", client_name="Example", audit_progress="Audit Started")
    assert b"SMOKE/<wbr>TEST" in get("/projects?q=smoke")
    with zipfile.ZipFile(io.BytesIO(get("/export"))) as z:
        assert b"SMOKE/TEST" in z.read("xl/worksheets/sheet1.xml") + (z.read("xl/sharedStrings.xml") if "xl/sharedStrings.xml" in z.namelist() else b"")
    assert "Backup saved" in post("/system/backup", "/system")
    assert b"Signed in" in get("/activity")
    print("Smoke test passed: sign in, password change, add, search, export, backup, activity log")
else:       # already set up, only sign in
    assert "Sign out" in post("/login", "/login", username="admin", password=NEW)
