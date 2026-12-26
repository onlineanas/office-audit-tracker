import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth, create_app, db  # noqa: E402
from app.config import APP_DIR  # noqa: E402
from app.projects import FROM_CERT  # noqa: E402

PW = "correct-horse-42"
BASE = "https://localhost"


class Browser:
    """A test client that behaves like a browser: keeps cookies and sends the page's form token."""
    def __init__(self, app, ip="10.0.0.5"):
        self.c, self.ip = app.test_client(), ip

    def get(self, url, **kw):
        return self.c.get(url, base_url=BASE, environ_overrides={"REMOTE_ADDR": self.ip},
                          headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/143.0 Safari/537.36",
                                   "Accept-Language": "en-IN,en;q=0.9"}, **kw)

    def token(self, page=None):
        html = self.get(page or "/password").get_data(as_text=True)
        return re.search(r'name="_token" value="([0-9a-f]+)"', html)[1]

    def post(self, url, data=None, token=True, page=None, follow=False, **kw):
        data = dict(data or {})
        if token is True:
            data["_token"] = self.token(page)
        elif token:
            data["_token"] = token
        return self.c.post(url, data=data, base_url=BASE, environ_overrides={"REMOTE_ADDR": self.ip}, follow_redirects=follow, **kw)

    def login(self, name, pw=PW):
        r = self.post("/login", {"username": name, "password": pw, **self.sum(self.get("/login"))}, page="/login")
        if r.status_code == 401 and "enter your password again" in r.get_data(as_text=True):     # the name has to answer, not the address
            r = self.post("/login", {"username": name, "password": pw, **self.sum(r)}, page="/login")
        return r

    @staticmethod
    def sum(page):
        """The answer to the question on a sign-in page, as a person would give it."""
        found = re.search(r'name="question" value="([^"]+)">\s*<label>What is (\w+) plus (\w+)\?', page.get_data(as_text=True))
        return {"question": found[1], "answer": str(sum(auth.WORDS.index(w) + 1 for w in found.groups()[1:]))} if found else {}


def text(resp):
    return resp.get_data(as_text=True)


@pytest.fixture
def folder(tmp_path):
    return tmp_path


STAGES = ["Proposal", "Work order", "Assigned", "Testing", "Report", "Delivered", "Closed"]


@pytest.fixture
def app(folder, request):
    if request.node.get_closest_marker("work"):
        spec = json.loads((APP_DIR / "fields.json").read_text(encoding="utf-8"))
        for f in spec["fields"]:
            f.pop("hidden", None)
        (folder / "fields.json").write_text(json.dumps({**spec, "stages": STAGES, "assign_testers": True}), encoding="utf-8")
    app = create_app(folder)
    con = db.connect(folder)
    with db.tx(con):
        for name, role in (("boss", "admin"), ("mona", "manager"), ("rita", "auditor"), ("tara", "tester"), ("theo", "tester"), ("vik", "viewer")):
            uid, _ = auth.create_user(con, name, name.title() + " Test", role, PW)
            con.execute("UPDATE users SET must_change=0 WHERE id=?", (uid,))
    con.close()
    return app


@pytest.fixture
def con(app, folder):
    con = db.connect(folder)
    yield con
    con.close()


@pytest.fixture
def uid(con):
    return {r["username"]: r["id"] for r in con.execute("SELECT id,username FROM users")}


@pytest.fixture
def browser(app):
    def make(name=None, **kw):
        b = Browser(app, **kw)
        if name:
            assert b.login(name).status_code == 302
        return b
    return make


@pytest.fixture
def add(app, browser, con):
    """Add a project as HR and return its id. What comes from CERT is stored directly, as an import does."""
    mona, model = browser("mona"), app.config["MODEL"]

    def go(testers=(), **values):
        data = {"project_name": "ACME/WEB/PORTAL", "client_name": "Acme Example Ltd", **values}
        if set(data) & FROM_CERT:
            who = con.execute("SELECT * FROM users WHERE username='mona'").fetchone()
            stage = data.pop("stage", "Proposal") if model.stages else ""
            values, errors = model.clean(data)
            assert not errors
            with db.tx(con):
                return model.add(con, who, values, stage, testers)
        rule, model.no_past_dates = model.no_past_dates, "never"        # tests need older projects too
        r = mona.post("/projects/new", {"stage": "Proposal", "testers_shown": "1", "testers": [str(t) for t in testers], "audit_progress": "Audit Started", **data})
        model.no_past_dates = rule
        assert r.status_code == 302, text(r)
        return int(r.location.rsplit("/", 1)[1])
    return go


@pytest.fixture
def old_dates(app):
    """For tests that type fixed dates of the past."""
    app.config["MODEL"].no_past_dates = "never"
