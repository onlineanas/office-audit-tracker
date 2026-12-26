"""Logins, sessions, roles and form tokens."""
import hashlib
import hmac
import re
import secrets
import threading
import time
from functools import wraps

from flask import abort, current_app, g, redirect, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .db import now, tx

ROLES = {
    "admin": "Admin", "manager": "HR", "auditor": "Auditor", "tester": "Tester", "viewer": "Viewer"}
MANAGERS = ("admin", "manager", "auditor")       # may add and change projects


def roles(model, keep=None):
    """Roles an admin can give. Tester means something only when testers are assigned to projects."""
    return {k: t for k, t in ROLES.items() if k != "tester" or model.assign or keep == "tester"}


ROLE_HELP = {
    "admin": "Everything, including users, roles, fields and the activity log",
    "manager": "HR team and project managers: add and edit projects, start re-verifications and close. Not the AMBAK number or CERT updates",
    "auditor": "The person who reports to CERT: everything HR can do, registers projects, enters the AMBAK number and marks changes as updated at CERT",
    "tester": "View and export; update status, report dates and remarks on own projects",
    "viewer": "View only"}
MAX_FAILS, MAX_IP_FAILS, LOCK_SECONDS = 5, 30, 300
TEMP_DAYS = 7
ABSOLUTE_HOURS = 24
COMMON = {"password", "passw0rd", "administrator", "welcome", "qwerty", "letmein", "changeme",
          "audittracker", "iloveyou", "admin", "adminadmin", "passpass", "pass", "abc", "abcd", "abcde", "abcdef", "abcdefg", "abcdefgh",
          "asdfghjk", "asdfghjkl", "asdf", "qwert", "qwertyui", "qwertyuiop", "qwer", "zxcvbnm", "qazwsx", "qazwsxedc", "qweasd", "qweasdzxc", "qaz", "wsx",
          "test", "testtest", "user", "login", "secret", "default", "monkey", "dragon", "football", "cricket", "sunshine", "princess", "superman", "batman",
          "trustno", "whatever", "computer", "internet", "windows", "microsoft", "google", "office", "company", "india", "bharat", "krishna", "ganesh",
          "mirox", "miroxindia", "certin", "ambak", "audit", "auditor", "tracker", "welcomehome", "helloworld", "hello"}
_login_lock = threading.Lock()
_dummy_hash = generate_password_hash(secrets.token_hex(16))


def is_manager():
    return g.user["role"] in MANAGERS


def is_admin():
    return g.user["role"] == "admin"


def may_register():
    """May register a project with CERT and enter its AMBAK number."""
    return g.user["role"] in ("admin", "auditor") or (is_manager() and current_app.config["MODEL"].managers_register)


def may_export():
    return g.user["role"] != "viewer" or current_app.config["CFG"]["viewers_export"]


def role_required(*roles):
    def deco(fn):
        @wraps(fn)
        def inner(*a, **k):
            if g.user["role"] not in roles:
                g.detail = f"Needs role: {' or '.join(roles)}"
                abort(403)
            return fn(*a, **k)
        return inner
    return deco


# ---------- sessions ----------
def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def cookie_name():
    return "__Host-session" if current_app.config["HTTPS"] else "session_id"


def start_session(con, user_id):
    token, t = secrets.token_urlsafe(32), time.time()
    with tx(con):
        con.execute("DELETE FROM sessions WHERE created_at < ?", (t - ABSOLUTE_HOURS * 3600,))
        con.execute("INSERT INTO sessions VALUES(?,?,?,?)", (_digest(token), user_id, t, t))
    return token


def set_cookie(resp, name, value, max_age=None):
    resp.set_cookie(name, value, max_age=max_age, httponly=True, samesite="Lax",
                    secure=current_app.config["HTTPS"], path="/")


def load_user(con):
    """The signed-in user for this request, looked up fresh so role changes apply at once."""
    g.token = request.cookies.get(cookie_name(), "")
    if not g.token:
        return None
    t = time.time()
    row = con.execute(
        "SELECT u.*, s.created_at AS s_created, s.last_seen AS s_seen FROM sessions s "
        "JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND u.active=1", (_digest(g.token),)).fetchone()
    if not row:
        return None
    idle = current_app.config["CFG"]["session_idle_hours"] * 3600
    if t - row["s_seen"] > idle or t - row["s_created"] > ABSOLUTE_HOURS * 3600:
        con.execute("DELETE FROM sessions WHERE token_hash=?", (_digest(g.token),))
        return None
    if t - row["s_seen"] > 60:
        con.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (t, _digest(g.token)))
    return row


def end_session(con):
    con.execute("DELETE FROM sessions WHERE token_hash=?", (_digest(g.token),))


def end_all_sessions(con, user_id):
    con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


# ---------- form tokens ----------
def form_token():
    """Tied to the session, or to this browser on the login page."""
    basis = f"s:{g.token}" if g.user else f"d:{g.device_id}"
    return hmac.new(current_app.config["SECRET_KEY"].encode(), basis.encode(), "sha256").hexdigest()


def check_form_token():
    sent = request.form.get("_token", "")
    if not hmac.compare_digest(sent.encode(), form_token().encode()):
        g.event, g.outcome, g.detail = "Form refused", "blocked", "Missing or wrong form token"
        abort(400, "This page was open too long or your browser blocked its cookies. Go back, reload the page and try again.")


# ---------- passwords ----------
def password_problem(password, user_name=""):
    least = current_app.config["CFG"]["password_min"]
    if len(password) < least:
        return f"Use at least {least} characters."
    if len(password) > 200:
        return "Use 200 characters or fewer."
    low = password.casefold()
    stem = re.sub(r"[^a-z]", "", low)
    plain = re.sub(r"[^a-z]", "", low.translate(str.maketrans("@430$!1", "aaeosii")))       # p@ssw0rd
    if low.isdecimal():
        return "Use letters too, not only digits."
    if {low, stem, plain} & COMMON or len(set(low)) < 5:
        return "That password is too easy to guess."
    if user_name and user_name.casefold() in low:
        return "Do not include the username in the password."
    return None


def temp_password():
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(3))


def set_password(con, user_id, password, must_change):
    con.execute("UPDATE users SET password_hash=?, must_change=?, temp_until=? WHERE id=?",
                (generate_password_hash(password), int(must_change), time.time() + TEMP_DAYS * 86400 if must_change else None, user_id))
    end_all_sessions(con, user_id)


def create_user(con, username, full_name, role, password=None, expires=True):
    password = password or temp_password()
    baseline = con.execute("SELECT COALESCE(MAX(id),0) FROM changes").fetchone()[0]
    cur = con.execute(
        "INSERT INTO users(username,full_name,role,password_hash,created_at,baseline,temp_until,notice_base) VALUES(?,?,?,?,?,?,?,(SELECT COALESCE(MAX(id),0) FROM activity))",
        (username, full_name, role, generate_password_hash(password), now(), baseline,
         time.time() + TEMP_DAYS * 86400 if expires else None))
    return cur.lastrowid, password


# ---------- guessing protection ----------
def _locked(con, key, t):
    row = con.execute("SELECT locked_until FROM login_guard WHERE key=?", (key,)).fetchone()
    return bool(row and row["locked_until"] > t)


def _count_failure(con, key, limit, t):
    row = con.execute("SELECT fails,last_at FROM login_guard WHERE key=?", (key,)).fetchone()
    fails = row["fails"] + 1 if row and t - row["last_at"] < LOCK_SECONDS else 1
    until = 0
    if fails >= limit:
        fails, until = 0, t + LOCK_SECONDS
    con.execute("INSERT INTO login_guard VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                "fails=excluded.fails,last_at=excluded.last_at,locked_until=excluded.locked_until",
                (key, fails, t, until))


# A small sum slows down simple scripts. It is asked, kept and checked here; the page never holds the answer.
WORDS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()
ASK_AFTER, QUESTION_SECONDS = 2, 300


def _needs_question(con, keys, t):
    mode = current_app.config["CFG"]["sign_in_question"]
    if mode != "after_failures":
        return mode == "always"
    rows = [con.execute("SELECT fails,last_at FROM login_guard WHERE key=?", (k,)).fetchone() for k in keys]
    return any(r and r["fails"] >= ASK_AFTER and t - r["last_at"] < LOCK_SECONDS for r in rows)


def new_question(con, username=""):
    """(id, text) when this address or name has to answer one, else None. The name need not exist."""
    t = time.time()
    if not _needs_question(con, ("ip:" + (request.remote_addr or "?"), "u:" + username.casefold()[:100]), t):
        return None
    a, b, qid = secrets.randbelow(20) + 1, secrets.randbelow(9) + 1, secrets.token_urlsafe(16)
    with tx(con):
        con.execute("DELETE FROM questions WHERE made_at < ?", (t - QUESTION_SECONDS,))
        con.execute("INSERT INTO questions VALUES(?,?,?,?)", (qid, a + b, g.device_id, t))
    return qid, f"What is {WORDS[a - 1]} plus {WORDS[b - 1]}?"


def _answered(con, qid, answer, t):
    """True, False for a wrong answer, or None when there is nothing to judge: no answer, or a used or expired question."""
    row = con.execute("DELETE FROM questions WHERE id=? RETURNING answer,device_id,made_at", (qid[:64],)).fetchone()     # works once
    answer = answer.strip()
    if not row or not answer or t - row["made_at"] > QUESTION_SECONDS or row["device_id"] != g.device_id:
        return None
    return answer.isascii() and answer.isdecimal() and len(answer) < 4 and int(answer) == row["answer"]


def verify(con, username, password, qid="", answer="", signed_in=False):
    """Return ('ok', user), ('wrong', None), ('locked', None), or ('ask', None) and ('sum', None) for a question not answered or answered wrongly.

    Unknown and disabled accounts take the same time and give the same answer as a wrong password.
    Someone already signed in, who changes their password, is not asked the question; wrong tries and the lock count as usual.
    """
    ukey, ikey = "u:" + username.casefold()[:100], "ip:" + (request.remote_addr or "?")
    with _login_lock:
        t = time.time()
        if _locked(con, ukey, t) or _locked(con, ikey, t):
            return "locked", None
        if not signed_in and _needs_question(con, (ukey, ikey), t):       # before the password, which is not looked at unless the sum is right
            right = _answered(con, qid, answer, t)
            if right is None:
                return "ask", None
            if not right:
                with tx(con):
                    _count_failure(con, ukey, MAX_FAILS, t)
                    _count_failure(con, ikey, MAX_IP_FAILS, t)
                return "sum", None
        user = con.execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
        good = check_password_hash(user["password_hash"] if user else _dummy_hash, password)
        with tx(con):
            con.execute("DELETE FROM login_guard WHERE last_at < ? AND locked_until < ?", (t - LOCK_SECONDS, t))
            if user and good:
                con.execute("DELETE FROM login_guard WHERE key=?", (ukey,))
                return "ok", user
            _count_failure(con, ukey, MAX_FAILS, t)
            _count_failure(con, ikey, MAX_IP_FAILS, t)
    return "wrong", None


def masked_name(con, username):
    """People sometimes type a password in the username box, so unknown names are not logged in full."""
    row = con.execute("SELECT username FROM users WHERE username=?", (username,)).fetchone()
    return row["username"] if row else f"unknown name “{username[:2]}…” ({len(username)} characters)"


def login_redirect():
    target = request.full_path.rstrip("?") if request.method == "GET" else "/"
    return redirect(url_for("main.login", next=target if target != "/" else None))


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target \
            and not re.search(r"[\x00-\x1f]", target):
        return target
    return "/"
