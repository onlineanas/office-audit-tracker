"""Office Audit Tracker."""
import logging
import logging.handlers
import re
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

from flask import Flask, g, redirect, render_template, request, url_for
from markupsafe import Markup, escape
from werkzeug.exceptions import HTTPException

from . import activity, auth, db, excel
from .config import VERSION, data_dir, load_config, load_fields, template_path
from .dates import show_date
from .projects import Model


def local_time(stamp):
    """Stored UTC time as this office computer's local time."""
    if not stamp:
        return ""
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().strftime("%d %b %Y, %H:%M")


def ago(stamp):
    if not stamp:
        return ""
    t = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    s = (datetime.now(t.tzinfo) - t).total_seconds()
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 7 * 86400:
        n = int(s // 86400)
        return f"{n} day{'s' if n > 1 else ''} ago"
    return t.astimezone().strftime("%d %b %Y")


def breakable(name):
    """Let CLIENT/WEB/APP names wrap after a slash instead of inside a word."""
    return escape(name).replace("/", Markup("/<wbr>"))


def setup_logging(folder: Path):
    logs = folder / "logs"
    logs.mkdir(exist_ok=True)
    log = logging.getLogger("tracker")
    for old in list(log.handlers):
        log.removeHandler(old)
        old.close()
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handlers = [logging.handlers.RotatingFileHandler(logs / "app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    for h in handlers:
        h.setFormatter(fmt)
        log.addHandler(h)
    return log


def create_app(folder: Path | None = None) -> Flask:
    folder = Path(folder or data_dir())
    cfg = load_config(folder)
    model = Model(*load_fields(folder))
    model.template = template_path(folder)
    db.init(folder)
    log = setup_logging(folder)

    app = Flask("app", root_path=str(Path(__file__).parent))
    con = db.connect(folder)
    try:
        secret = db.meta(con, "secret")
        first_run(con, folder, log)
        model.load_custom(con)
        if not model.assign:        # without assigned testers, a tester can do what a viewer can
            con.execute("UPDATE users SET role='viewer' WHERE role='tester'")
        model.fill_start_dates(con)
        model.heading_notes = excel.heading_notes(model)
    finally:
        con.close()
    app.config.update(
        SECRET_KEY=secret, CFG=cfg, HTTPS=cfg["https"], FOLDER=folder, MODEL=model,
        MAX_CONTENT_LENGTH=12 * 1024 * 1024, MAX_FORM_MEMORY_SIZE=12 * 1024 * 1024, MAX_FORM_PARTS=1000,
        SESSION_COOKIE_NAME="messages", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=cfg["https"], PROPAGATE_EXCEPTIONS=False)
    app.logger = log
    app.jinja_env.trim_blocks = app.jinja_env.lstrip_blocks = True
    app.jinja_env.filters.update(local=local_time, ago=ago, day=show_date, breakable=breakable)
    app.jinja_env.globals.update(form_token=auth.form_token, ROLES=auth.ROLES, model=model, VERSION=VERSION,
                                 is_manager=auth.is_manager, is_admin=auth.is_admin, may_register=auth.may_register, may_export=auth.may_export, today=date.today)

    from .views import OPEN, bp
    app.register_blueprint(bp)

    @app.before_request
    def before():
        g.user = None
        g.token = ""
        activity.ensure_device_id()
        g.db = db.connect(folder)
        if request.path.startswith(activity.SKIP):
            return None
        g.user = auth.load_user(g.db)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not g.user and request.endpoint not in OPEN:
                g.event, g.outcome = "Sign-in needed", "blocked"
                return redirect(url_for("main.login"))
            auth.check_form_token()
        if request.endpoint in OPEN:
            return None
        if not g.user:
            if request.path != "/":
                g.event, g.outcome = "Sign-in needed", "blocked"
            return auth.login_redirect()
        if g.user["must_change"] and request.endpoint not in ("main.password", "main.logout"):
            return redirect(url_for("main.password"))
        return None

    @app.after_request
    def after(resp):
        if "db" in g:
            activity.record_safely(resp)
        if g.get("new_device"):
            auth.set_cookie(resp, activity.DEVICE_COOKIE, g.device_id, max_age=400 * 86400)
        h = resp.headers
        h["Content-Security-Policy"] = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
                                        "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        h["X-Frame-Options"] = "DENY"
        h["X-Content-Type-Options"] = "nosniff"
        h["Referrer-Policy"] = "same-origin"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Cross-Origin-Embedder-Policy"] = "require-corp"
        h["Permissions-Policy"] = "camera=(), geolocation=(), microphone=()"
        if not request.path.startswith("/static/"):
            h["Cache-Control"] = "no-store"
        return resp

    @app.teardown_request
    def close(_exc):
        con = g.pop("db", None)
        if con:
            con.close()

    @app.errorhandler(HTTPException)
    def http_error(e):
        if e.code == 413:       # take in the rest, or the browser reports a lost connection instead of this page
            body, left = request.environ["wsgi.input"], 64 * 1024 * 1024
            while left > 0 and (chunk := body.read(65536)):
                left -= len(chunk)
        text = {
            400: e.description,
            403: "Your role does not allow this. Ask an admin if you need it.",
            404: "This page or project does not exist.",
            405: "This address cannot be opened directly.",
            413: "That is too large. The limit is 10 MB.",
        }.get(e.code, e.description)
        title = {400: "That did not work", 403: "Not allowed", 404: "Not found", 413: "Too large"}.get(e.code, "That did not work")
        return render_template("error.html", title=title, text=text), e.code

    @app.errorhandler(Exception)
    def crash(e):
        ref = datetime.now().strftime("%H%M%S")
        log.exception("Error %s on %r %r", ref, request.method, request.path)
        if "db" in g and g.db.in_transaction:
            g.db.execute("ROLLBACK")
        g.detail = f"{type(e).__name__}, reference {ref}"
        busy = isinstance(e, sqlite3.OperationalError) and re.search("locked|busy", str(e))
        text = "The tracker is busy. Wait a few seconds and try again." if busy else \
            f"Nothing was saved. Try again, and if it happens again give your admin this reference: {ref}."
        return render_template("error.html", title="Something went wrong", text=text), 503 if busy else 500

    return app


def first_run(con, folder, log):
    """Create the first admin with a random one-time password."""
    if con.execute("SELECT 1 FROM users").fetchone():
        return
    _, password = auth.create_user(con, "admin", "Administrator", "admin", expires=False)
    path = folder / "FIRST-LOGIN.txt"
    path.touch(mode=0o600)
    path.write_text(f"Username: admin\nPassword: {password}\n\nYou choose your own password when you first sign in. "
                    "This file is then deleted.\n", encoding="utf-8")
    log.info("First sign-in details are in %s", path)
