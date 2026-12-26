"""Pages."""
import calendar as cal
import io
import json
import re
import secrets
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, make_response, redirect, render_template, request, send_file, url_for

from . import auth, backup, entry, excel, notices
from .auth import MANAGERS, is_admin, is_manager, may_export, may_register, role_required
from .config import save_config
from .db import meta, now, set_meta, tx
from .projects import AMBAK, FROM_CERT, HALTED, NEW, NUMBER, STOPPED, Conflict, Duplicate, clean_text, mark_seen, tester_names

bp = Blueprint("main", __name__)
OPEN = {"main.login", "main.healthz", "main.favicon", "main.guide", "main.certificate", "static"}
PAGE = 100
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def M():
    return current_app.config["MODEL"]


def log_event(event, detail="", outcome=None):
    g.event, g.detail = event, detail
    if outcome:
        g.outcome = outcome


def people(active_only=True):
    """Users who can be assigned to a project."""
    return g.db.execute("SELECT id,full_name,active FROM users WHERE role!='viewer' AND active>=? "
                        "ORDER BY full_name COLLATE NOCASE", (int(active_only),)).fetchall()


def get_project(pid):
    row = g.db.execute("SELECT p.*, c.full_name AS created_name, u.full_name AS updated_name FROM projects p "
                       "JOIN users c ON c.id=p.created_by JOIN users u ON u.id=p.updated_by WHERE p.id=?", (pid,)).fetchone()
    if not row or (row["archived"] and not is_admin()):
        abort(404)
    p = {**dict(row), "data": json.loads(row["data"]), "to_upload": json.loads(row["to_upload"])}
    p["tester_ids"] = {r[0] for r in g.db.execute("SELECT user_id FROM project_testers WHERE project_id=?", (pid,))}
    p["testers"] = tester_names(g.db, pid)
    return p


def every_key():
    return {f["key"] for f in M().fields} | ({"testers"} if M().assign else set()) | ({"stage"} if M().stages else set())


def manager_keys():
    """What someone who adds projects may fill in. The AMBAK number and status belong to whoever registers with CERT."""
    return every_key() - (set() if may_register() else {NUMBER, AMBAK})


def editable(p):
    """Field keys this user may change on this project."""
    if p["archived"]:
        return set()
    if is_manager():
        return manager_keys()
    if M().assign and g.user["role"] == "tester" and g.user["id"] in p["tester_ids"]:
        return M().tester_keys
    return set()


# ---------- sign in ----------
@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect("/")
    if request.method == "GET":
        return render_template("login.html", next=request.args.get("next", ""), question=auth.new_question(g.db))
    name, pw = request.form.get("username", "").strip(), request.form.get("password", "")
    result, user = auth.verify(g.db, name, pw, request.form.get("question", ""), request.form.get("answer", "")) if name and len(pw) <= 200 else ("wrong", None)
    if result != "ok":
        g.log_user = auth.masked_name(g.db, name) if name else None
        event, detail, outcome, error, code = {
            "locked": ("Sign-in blocked", "Too many wrong passwords", "blocked", "Too many wrong attempts. Wait 5 minutes and try again.", 429),
            "ask": ("Sign-in question", "Asked before looking at the password", "ok", "Answer the question and enter your password again.", 401),
            "sum": ("Sign-in failed", "Wrong answer to the question", "failed", "The answer to the question is not right. Try the new one.", 401),
            "wrong": ("Sign-in failed", "Wrong username or password", "failed", "That username and password do not match.", 401)}[result]
        log_event(event, detail, outcome)
        return render_template("login.html", error=error, username=name, next=request.form.get("next", ""),
                               question=None if result == "locked" else auth.new_question(g.db, name)), code
    g.log_user = user["username"]
    if user["must_change"] and user["temp_until"] and user["temp_until"] < time.time():
        log_event("Sign-in failed", "The one-time password has expired", "failed")
        return render_template("login.html", username=name, error="This one-time password has expired. Ask your admin for a new one."), 401
    resp = redirect(auth.safe_next(request.form.get("next")))
    failed = failures_since_last_sign_in(user["username"])
    auth.set_cookie(resp, auth.cookie_name(), auth.start_session(g.db, user["id"]))
    log_event("Signed in")
    if failed:
        flash(f"{failed} failed sign-in{'s' if failed > 1 else ''} on your account since you were last here. "
              "If that was not you, tell your admin.", "note-plain")
    return resp


def failures_since_last_sign_in(username):
    last = g.db.execute("SELECT MAX(id) FROM activity WHERE user_name=? AND event='Signed in'", (username,)).fetchone()[0]
    return g.db.execute("SELECT COUNT(*) FROM activity WHERE id>? AND user_name=? AND event IN ('Sign-in failed','Sign-in blocked')",
                        (last or 0, username)).fetchone()[0]


@bp.post("/logout")
def logout():
    auth.end_session(g.db)
    log_event("Signed out")
    resp = redirect(url_for("main.login"))
    resp.delete_cookie(auth.cookie_name(), path="/", secure=current_app.config["HTTPS"], httponly=True, samesite="Lax")
    return resp


@bp.route("/password", methods=["GET", "POST"])
def password():
    error = None
    if request.method == "POST":
        old, new = request.form.get("old", ""), request.form.get("new", "")
        result, _ = auth.verify(g.db, g.user["username"], old[:200], signed_in=True)
        if result == "locked":
            error = "Too many wrong attempts. Wait 5 minutes and try again."
        elif result != "ok":
            error = "The current password is wrong."
        elif new != request.form.get("again", ""):
            error = "The two new passwords are different."
        elif new == old:
            error = "Choose a password you are not using now."
        else:
            error = auth.password_problem(new, g.user["username"])
        if not error:
            with tx(g.db):
                auth.set_password(g.db, g.user["id"], new, False)
            if g.user["username"].lower() == "admin":
                (current_app.config["FOLDER"] / "FIRST-LOGIN.txt").unlink(missing_ok=True)
            log_event("Changed own password")
            flash("Password changed.")
            resp = redirect("/")
            auth.set_cookie(resp, auth.cookie_name(), auth.start_session(g.db, g.user["id"]))
            return resp
        log_event("Password change failed", error, "failed")
    return render_template("password.html", error=error, least=current_app.config["CFG"]["password_min"]), 400 if error else 200


# ---------- project list ----------
@bp.get("/")
def home():
    return redirect(url_for("main.projects" if M().stages else "main.overview"))


@bp.get("/overview")
def overview():
    """What is waiting, for the person who is looking."""
    if M().stages:
        return redirect(url_for("main.projects"))
    today = date.today()
    if may_register():
        lists = [("register_now", "Register with CERT now", "Register", "Nothing to register now."),
                 ("to_update", "Pending update to CERT", "Review changes", "CERT has every change."),
                 ("ready", "Ready to close", "Close", "Nothing is waiting to be closed.")]
    else:
        lists = [("to_register", "Waiting to be registered with CERT", "Open", "Every project is registered."),
                 ("to_update", "Changes waiting to be updated at CERT", "Open", "CERT has every change."),
                 ("scheduled", "Planned audits", "Open", "No audit is planned.")]
    counts = M().upload_counts(g.db, today)
    rows = {v: M().search(g.db, g.user, {"view": v, **({"sort": "updated"} if v == "to_update" else {"sort": "start", "dir": "asc"})}, today, 6) for v, *_ in lists}
    latest = g.db.execute(
        "SELECT c.project_id, c.user_name, c.action, MAX(c.at) at, GROUP_CONCAT(c.field) fields, json_extract(p.data,'$.project_name') project_name, json_extract(p.data,'$.client_name') client_name "
        "FROM (SELECT * FROM changes ORDER BY id DESC LIMIT 300) c JOIN projects p ON p.id=c.project_id WHERE p.archived=0 "
        "GROUP BY c.project_id, c.version ORDER BY MAX(c.id) DESC LIMIT 7").fetchall()
    return render_template("overview.html", lists=lists, rows=rows, counts=counts, latest=latest, steps=first_steps())


@bp.get("/projects")
def projects():
    args = request.args.to_dict()
    if not args.get("sort"):        # the same order as the Excel sheet
        args.update(sort="start" if args.get("view") in ("to_register", "register_now", "scheduled") else "id", dir="asc")
    today = date.today()
    try:
        page = max(1, min(int(args.get("page", 1)), 100_000))
    except ValueError:
        page = 1
    if args.get("view") == "archived" and not is_admin():
        abort(403)
    total = M().count(g.db, g.user, args, today)
    pages = max(1, -(-total // PAGE))
    page = min(page, pages)
    rows = M().search(g.db, g.user, args, today, PAGE, (page - 1) * PAGE)
    uploads = {} if M().stages else M().upload_counts(g.db, today)
    views = [("", "All")]
    if not M().stages:
        views += [("to_register", "To register"), ("to_update", "Pending update"), ("at_cert", "Ongoing"), ("scheduled", "Scheduled"),
                  ("ready", "Ready to close"), ("closed", "Closed"), ("hold", "On hold"), ("revoked", "Revoked")]
    if M().assign and g.user["role"] != "viewer":
        views.insert(1, ("mine", "Assigned to me"))
    views.append(("new", "Unread"))
    if is_admin():
        views.append(("archived", "Archived"))
    counts = {**uploads, **{v: M().count(g.db, g.user, {"view": v}, today) for v, _ in views if v in ("mine", "new")}}
    if args.get("q"):
        log_event("Searched", f"“{args['q'][:100]}”, {total} found")
    recent = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def link(**kw):
        merged = {**{k: v for k, v in args.items() if k in LIST_ARGS and k not in ("page", "cols")}, **kw}
        return url_for("main.projects", **{k: v for k, v in merged.items() if v})
    short = short_view(args)
    page_html = render_template("projects.html", rows=rows, total=total, page=page, pages=pages, args=args, link=link,
                           views=views, counts=counts, stages=M().stage_counts(g.db, g.user, args, today) if M().stages else [],
                           people=people(False),
                           recent=recent, wide=not short, per_page=PAGE,
                           any_projects=total or g.db.execute("SELECT 1 FROM projects WHERE archived=0").fetchone())
    resp = make_response(page_html)
    if args.get("cols") in ("short", "excel"):      # remember the choice on this computer
        auth.set_cookie(resp, "list_view", args["cols"], max_age=400 * 86400)
    return resp


def short_view(args):
    return (args.get("cols") or request.cookies.get("list_view")) == "short"


def first_steps():
    """What an admin still has to do on a new tracker. Empty when all is done."""
    if not is_admin():
        return []
    steps = [("Add the people who will use it", url_for("main.users"), g.db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 1),
             ("Bring in your Excel tracker", url_for("main.import_start"), bool(g.db.execute("SELECT 1 FROM projects").fetchone())),
             ("Keep a backup away from this PC", url_for("main.system"),
              bool(current_app.config["CFG"]["backup_second_folder"] or meta(g.db, "backup_downloaded")))]
    return [] if all(done for _, _, done in steps) else steps


LIST_ARGS = {"q", "stage", "tester", "view", "sort", "dir", "page", "cols"}


@bp.post("/projects/seen")
def all_seen():
    mark_seen(g.db, g.user["id"])
    log_event("Marked all changes as seen")
    return redirect(url_for("main.projects"))


# ---------- notifications ----------
def my_kinds():
    return notices.kinds(g.user, current_app.config["CFG"])


@bp.app_context_processor
def notice_count():
    return {"unread_notices": lambda: sum(notices.unread(g.db, g.user, my_kinds()).values())}


@bp.get("/notifications")
def notifications():
    allowed, show = my_kinds(), request.args.get("show", "")
    if show in notices.PRIVATE and show not in allowed:
        abort(403)
    number = request.args.get("page", "")
    number = max(1, int(number)) if number.isdecimal() and len(number) < 7 else 1
    entries, more = notices.page(g.db, g.user, allowed, show, number)
    for e in entries:
        if e["src"] == "c":
            e["title"] = M().title(json.loads(e["data"]))
    return render_template("notifications.html", entries=entries, more=more, page=number, show=show, kinds={k: notices.KINDS[k] for k in allowed},
                           names=notices.KINDS, unread=notices.unread(g.db, g.user, allowed))


@bp.post("/notifications/<any(read, remove, restore):do>")
def notice_action(do):
    """Only this person's own list changes. The log and the project history stay as they are."""
    src, _, ref = request.form.get("entry", "").partition("-")
    if src == "all":
        if do == "read":
            notices.all_read(g.db, g.user)
            flash("Everything is marked as read.")
        elif do == "remove":
            notices.remove_read(g.db, g.user, my_kinds())
            flash("Everything you have read is removed from your list. It is still under Removed, and in the history.")
        else:
            abort(400)
        log_event({"read": "Marked all notifications as read", "remove": "Removed read notifications"}[do])
    elif src not in ("a", "c") or not ref.isdecimal() or len(ref) > 15 or not notices.mark(g.db, g.user, my_kinds(), src, int(ref), do):
        abort(404)
    show = request.form.get("show", "")
    return redirect(url_for("main.notifications", show=show if show in (*notices.KINDS, "mine", "unread", "removed") else None))


# ---------- one project ----------
def suggestions():
    """Values already used, offered while typing (client names and so on)."""
    out = {}
    for f in M().fields:
        if f.get("remember"):
            path = f"$.{f['key']}"
            out[f["key"]] = [r[0] for r in g.db.execute(
                "SELECT DISTINCT json_extract(data,?) v FROM projects WHERE v IS NOT NULL ORDER BY v COLLATE NOCASE LIMIT 1000", (path,))]
        elif f["type"] == "suggest":
            out[f["key"]] = f["options"]
    texts = g.db.execute("SELECT DISTINCT json_extract(data,'$.auditor_names') v FROM projects WHERE v IS NOT NULL LIMIT 1000").fetchall()
    names = {name for r in texts for v in entry.versions({"auditor_names": r["v"]}) or [] for name, *_ in entry.crew(v["auditors"]) if name}
    out["auditors"] = sorted(names, key=str.casefold)
    return out


def form_page(p, values, errors, status=200, **extra):
    allowed = editable(p) if p else every_key() - FROM_CERT - {"overall_status", "report_status"}
    if extra.get("again"):
        allowed &= {*M().version_keys, "audit_progress", "audit_scope"}
    rows = extra.pop("rows", None) or entry.versions(values)
    if rows == []:
        rows = [{"no": 1}]
    return render_template("form.html", p=p, rows=rows, entry=entry, last=max((int(r["no"]) for r in entry.versions(p["data"]) or []), default=0) if p else 0,
                           least=date.today().isoformat() if not p and M().no_past_dates != "never" else "1990-01-01", v=values, errors=errors, allowed=allowed, people=people(),
                           suggest=suggestions(), **{"theirs": {}, "message": None, **extra}), status


def check_process(values, old, errors):
    """Rules of the hand-over to CERT, for what is being changed now. old is None for a new project."""
    for key, message in entry.past_dates(M(), values, old, date.today()).items():
        errors.setdefault(key, message)
    old = old or {}
    problem = entry.plan_problem(values, old, date.today())
    if problem:
        errors.setdefault("auditing_period", problem)
    now_ = {**old, **values}
    status, was = values.get("overall_status", old.get("overall_status")), old.get("overall_status")
    if status != was and {status, was} & set(STOPPED):
        errors.setdefault("overall_status", "Use Resume on the project's page." if was in STOPPED else "Use Hold or revoke on the project's page, so the reason is kept.")
    if values.get(AMBAK) == "Finalized" != old.get(AMBAK) and not now_.get(NUMBER):
        errors.setdefault(AMBAK, "Enter the AMBAK number before closing the project.")


def picked_testers():
    """(ids, valid) from the form."""
    if not M().assign:
        return [], True
    valid = {u["id"] for u in people()}
    ids = {int(i) for i in request.form.getlist("testers") if i.isdecimal() and len(i) < 12}
    return sorted(ids & valid), ids <= valid


@bp.route("/projects/new", methods=["GET", "POST"])
@role_required(*MANAGERS)
def new_project():
    if request.method == "GET":
        return form_page(None, {"stage": (M().stages or [""])[0], "entry_date": date.today().isoformat(), "tester_ids": set(),
                                "audit_progress": "Not Started"}, {})
    raw, wrong = entry.read(M(), request.form, {})
    if set(raw) & FROM_CERT:
        abort(400, "The AMBAK number, its status and the certificate are filled in after the project is registered.")
    raw = {"overall_status": "Ongoing", **raw, AMBAK: "Not Included"}
    values, errors = M().clean(raw)
    errors |= wrong
    if "audit_progress" in M().by_key and not values.get("audit_progress"):
        errors.setdefault("audit_progress", "Choose whether the audit is planned or has started.")
    check_process(values, None, errors)
    stage = request.form.get("stage", "") if M().stages else ""
    ids, ok = picked_testers()
    if M().stages and stage not in M().stages:
        errors["stage"] = "Choose a stage."
    if not ok:
        errors["testers"] = "One of the chosen testers is no longer available."
    pid = None
    if not errors:
        with tx(g.db):
            dup = M().duplicate_of(g.db, values)
            if dup:
                errors[dup[0]] = f"Project {dup[1]} already has this number."
            else:
                pid = M().add(g.db, g.user, values, stage, ids)
    if errors:
        log_event("Project not saved", "; ".join(M().label(k) for k in errors), "failed")
        return form_page(None, {**raw, "stage": stage, "tester_ids": set(ids)}, errors, 400, rows=entry.sent_rows(request.form))
    log_event("Added project", f"#{pid} {M().title(values)}")
    flash("Project added.")
    for n in [*notes(values), M().same_code(g.db, pid, values)]:
        if n:
            flash(n, "note")
    return redirect(url_for("main.project", pid=pid))


def notes(values):
    """Things worth a second look that do not stop saving."""
    rows = entry.versions(values) if values.get("audit_progress") == "Audit Started" else None
    undated = rows is not None and not (rows and rows[-1]["start"])
    return [*M().notes(values), *(["The audit has started, but its start date is not filled in."] if undated else [])]


def follow_up(values):
    """The number of the latest version, or 0 while there was no re-verification."""
    last = max((int(r["no"]) for r in entry.versions(values) or [] if str(r["no"]).isdecimal()), default=0)
    return last if last > 1 else 0


@bp.get("/projects/<int(max=2147483647):pid>")
def project(pid):
    p = get_project(pid)
    seen = g.db.execute("SELECT change_id FROM seen WHERE user_id=? AND project_id=?", (g.user["id"], pid)).fetchone()
    since = max(seen[0] if seen else 0, g.user["baseline"])
    rows = g.db.execute("SELECT * FROM changes WHERE project_id=? ORDER BY id DESC", (pid,)).fetchall()
    history, fresh, trail = [], set(), {}
    for c in rows:
        if c["field"] in p["to_upload"] and c["version"] > p["cert_version"]:
            trail.setdefault(c["field"], []).insert(0, c)       # who changed it since the last update at CERT, oldest first
        unread = c["id"] > since and c["user_id"] != g.user["id"]
        if unread and c["field"]:
            fresh.add(c["field"])
        if not history or (history[-1]["version"], history[-1]["action"]) != (c["version"], c["action"]):
            history.append({**dict(c), "unread": unread, "items": []})
        if c["field"]:
            history[-1]["items"].insert(0, c)
    for h in history:
        if h["new"] and not h["field"]:
            first = json.loads(h["new"])
            h["first"] = [(k, first[k]) for k in ["stage", "testers", *[f["key"] for f in M().fields]] if first.get(k)]
    before = M().changed_since(g.db, pid, p["cert_version"], p["data"])
    mark_seen(g.db, g.user["id"], pid)
    log_event("Viewed project", f"#{pid} {M().title(p['data'])}")
    return render_template("project.html", p=p, entry=entry, following=next_in_line(pid) if request.args.get("done") else None, history=history, fresh=fresh, allowed=editable(p), notes=notes(p["data"]),
                           missing=M().missing(p["data"]), follow_up=follow_up(p["data"]), rows=entry.versions(p["data"]),
                           trail=trail, before=before, moved=entry.changed_versions(before, p["data"]), stopped=stopped(p, rows))


@bp.route("/projects/<int(max=2147483647):pid>/edit", methods=["GET", "POST"])
def edit_project(pid):
    p = get_project(pid)
    allowed = editable(p)
    if not allowed:
        g.detail = f"#{pid}: not assigned to this project" if g.user["role"] == "tester" else f"#{pid}"
        abort(403)
    current = {**p["data"], "stage": p["stage"], "tester_ids": p["tester_ids"], "version": p["version"]}
    if request.method == "GET":
        again = request.args.get("reverify") and set(M().version_keys) <= allowed
        if again and p["data"].get("overall_status") in STOPPED and p["data"].get(AMBAK) != "Finalized":
            flash("The project is on hold or revoked. Resume it first.", "error")
            return redirect(url_for("main.project", pid=pid))
        return form_page(p, M().next_version(current) if again else current, {}, again=again)
    known = {f["key"] for f in M().fields} | {"stage", "testers"}
    raw, wrong = entry.read(M(), request.form, p["data"])
    if (set(raw) & known) - allowed:
        log_event("Not allowed", f"#{pid}: tried to change {', '.join(sorted((set(raw) & known) - allowed))}")
        abort(403)
    if not request.form.get("version", "").isdecimal() or len(request.form["version"]) > 9:
        abort(400, "This form is incomplete. Reload the page and try again.")
    # Only what the form sent is changed, so a partial form can never blank other fields.
    values, errors = M().clean(raw, set(raw) & allowed)
    errors |= wrong
    for k in set(M().version_keys) & set(values):       # a version line that was started and left empty
        values[k] = re.sub(r"(?i)(?:^|\n)version \d+ *-?$", "", values[k])
    for k in [k for k in errors if p["data"].get(k) and values.get(k) == p["data"][k]]:
        del errors[k]       # an old value that is no longer offered may stay as it is
    check_process(values, p["data"], errors)
    again = request.form.get("reopen") == "1" and set(M().version_keys) <= allowed
    if again and AMBAK not in values and p["data"].get(AMBAK) == "Finalized":
        values[AMBAK] = "Added"         # a re-verification opens a closed project again
    ids = None
    if "stage" in request.form:
        values["stage"] = request.form["stage"]
        if values["stage"] not in M().stages:
            errors["stage"] = "Choose a stage."
    if "testers" in allowed and "testers_shown" in request.form:
        ids, ok = picked_testers()
        # Someone disabled since they were assigned is not on the form. Keep them on the project.
        ids = sorted(set(ids) | (p["tester_ids"] - {u["id"] for u in people()}))
        if not ok:
            errors["testers"] = "One of the chosen testers is no longer available."
    entered = {**current, **raw, "tester_ids": set(ids) if ids is not None else p["tester_ids"]}
    changed = []
    try:
        if not errors:
            changed = M().update(g.db, g.user, pid, int(request.form["version"]), values, ids)
    except Duplicate as d:
        errors[d.key] = f"Project {d.pid} already has this number."
    except Conflict as c:
        log_event("Edit clash", f"#{pid} with {c.who}", "failed")
        return form_page(p, {**entered, "version": c.version}, {}, 409, theirs=c.theirs, again=again, message=(
            f"{c.who} changed the same details while you were editing. Their values are shown below yours. "
            "Correct yours if needed, then save again."))
    if errors:
        log_event("Project not saved", f"#{pid} " + "; ".join(M().label(k) for k in errors), "failed")
        return form_page(p, entered, errors, 400, again=again, rows=entry.sent_rows(request.form))
    log_event("Edited project", f"#{pid}: {', '.join(changed)}" if changed else f"#{pid}: nothing changed")
    flash("Saved." if changed else "Nothing was changed.")
    new_code = values if values.get("project_code") != p["data"].get("project_code") else {}
    for n in [*M().notes({**p["data"], **values}), M().same_code(g.db, pid, new_code)]:
        if n:
            flash(n, "note")
    return redirect(url_for("main.project", pid=pid))


@bp.post("/projects/<int(max=2147483647):pid>/stage")
def set_stage(pid):
    p = get_project(pid)
    if "stage" not in editable(p):
        g.detail = f"#{pid}"
        abort(403)
    stage = request.form.get("stage", "")
    if stage not in M().stages:
        abort(400, "That stage does not exist.")
    if M().update(g.db, g.user, pid, p["version"], {"stage": stage}):
        log_event("Moved project", f"#{pid}: {p['stage']} → {stage}")
        flash(f"Moved to {stage}.")
    return redirect(url_for("main.project", pid=pid))


@bp.post("/projects/<int(max=2147483647):pid>/cert")
@role_required(*MANAGERS)
def cert(pid):
    """Record the AMBAK number of a new project, or that later changes were uploaded too."""
    p = get_project(pid)
    if p["archived"] or not request.form.get("version", "").isdecimal() or len(request.form["version"]) > 9:
        abort(400, "Reload the page and try again.")
    version = int(request.form["version"])
    if p["data"].get("overall_status") in STOPPED and p["data"].get(AMBAK) != "Finalized" and (request.form.get("do") or not p["data"].get(NUMBER)):
        flash("The project is on hold or revoked. Resume it first.", "error")
        return redirect(url_for("main.project", pid=pid))
    if request.form.get("do") == "finish":
        return finish(p, version)
    if request.form.get("do") == "close":
        return close(p, version)
    if not p["data"].get(NUMBER):
        if not may_register():
            g.detail = f"#{pid}: not allowed to enter the AMBAK number"
            abort(403)
        number, error = M().clean_value(M().by_key[NUMBER], request.form.get("number"))
        if not number or error:
            flash(error or "Type the AMBAK number first.", "error")
            return redirect(url_for("main.project", pid=pid))
        try:
            M().update(g.db, g.user, pid, version, {NUMBER: number})
        except (Duplicate, Conflict) as exc:
            log_event("Project not saved", f"#{pid} AMBAK number", "failed")
            flash(f"Project {exc.pid} already has this number." if isinstance(exc, Duplicate) else "Someone else just entered a number.", "error")
            return redirect(url_for("main.project", pid=pid))
        log_event("Entered AMBAK number", f"#{pid}: {number}")
        flash("AMBAK number saved.")
    elif not may_register():
        g.detail = f"#{pid}: not allowed to mark changes as updated at CERT"
        abort(403)
    elif M().uploaded(g.db, g.user, pid, version):
        log_event("Marked as updated at CERT", f"#{pid}")
        flash("Marked as updated at CERT.")
        if get_project(pid)["to_upload"]:
            flash("Something was changed after you opened the page. It is still marked, please check it.", "note")
    return redirect(url_for("main.project", pid=pid, done=1))


def next_in_line(pid):
    """The next project that waits for the same person, after one is dealt with."""
    if may_register():
        for view, text in (("register_now", "register"), ("to_update", "update at CERT"), ("ready", "close")):
            for r in M().search(g.db, g.user, {"view": view, "sort": "start", "dir": "asc"}, date.today(), 2):
                if r["id"] != pid:
                    return text, r
    return None


@bp.post("/projects/<int(max=2147483647):pid>/status")
@role_required(*MANAGERS)
def set_status(pid):
    """Put a project on hold, revoke it when the client drops it, or resume it. The reason is added to the remarks."""
    p, do = get_project(pid), request.form.get("do")
    to = {"hold": "On Hold", "revoke": "Revoked", "resume": status_before_stop(pid)}.get(do)
    was = p["data"].get("overall_status")
    back = redirect(url_for("main.project", pid=pid))
    reason = " ".join(clean_text(request.form.get("reason", "")).split())
    if not to or p["archived"]:
        abort(400, "Choose whether to put the project on hold or to revoke it.")
    if p["data"].get(AMBAK) == "Finalized":
        problem = "This project is closed. Reopen it for a re-verification first."
    elif to == was or (do == "resume" and was not in STOPPED):
        problem = f"The project is already {'running' if do == 'resume' else to.lower()}."
    elif not reason and do != "resume":
        problem = "Give the reason, so that everyone can see why."
    elif len(reason) > 500:
        problem = "Keep the reason under 500 characters."
    else:
        said = "Resumed" if do == "resume" else to
        line = f"{said} ({date.today():%d-%m-%Y}){': ' + reason if reason else ''}"
        remarks, problem = M().clean_value(M().by_key["remarks"], "\n".join(filter(None, (p["data"].get("remarks"), line))))
    if problem:
        flash(problem, "error")
        return back
    try:
        M().update(g.db, g.user, pid, p["version"], {"overall_status": to, "remarks": remarks})
    except Conflict:
        flash("Someone else changed this project just now. Check it and try again.", "error")
        return back
    log_event({"hold": "Put project on hold", "revoke": "Revoked project", "resume": "Resumed project"}[do], f"#{pid}: {reason}")
    flash({"hold": "The project is on hold.", "revoke": "The project is revoked. It stays in the list and in the Excel sheet.", "resume": "The project is running again."}[do])
    return back


def status_before_stop(pid):
    """The overall status before the project was put on hold or revoked, so that one that was ready to close is so again."""
    was = [r[0] for r in g.db.execute("SELECT old FROM changes WHERE project_id=? AND field='overall_status' ORDER BY id DESC", (pid,))]
    return next((s for s in was if s and s not in STOPPED), "Ongoing")


def stopped(p, history):
    """(who, when, why) for a project on hold or revoked."""
    if p["data"].get("overall_status") not in STOPPED:
        return None
    last = next((c for c in history if c["field"] == "overall_status"), None)
    found = re.findall(r"^(?:On Hold|Revoked) \([\d-]+\): (.+)$", p["data"].get("remarks") or "", re.M)
    return last and last["user_name"], last and last["at"], found[-1] if found else ""


def finish(p, version):
    """The office says every finding is fixed, so the project can be closed at CERT."""
    try:
        if p["data"].get(AMBAK) != "Finalized" and M().update(g.db, g.user, p["id"], version, {"overall_status": "Completed"}):
            log_event("Marked as ready to close", f"#{p['id']}")
            flash("Marked as ready to close.")
    except Conflict:
        flash("Someone else changed this project just now. Check it and try again.", "error")
    return redirect(url_for("main.project", pid=p["id"]))


def close(p, version):
    """Every finding is fixed and the project is closed in the AMBAK portal."""
    number = clean_text(request.form.get("certificate_number", "")).strip()[:300]
    scope, problem = M().clean_value(M().by_key["audit_scope"], request.form.get("audit_scope")) if "audit_scope" in M().by_key else ("", None)
    if not p["data"].get(NUMBER):
        flash("Enter the AMBAK number before closing the project.", "error")
    elif p["to_upload"]:
        flash("The changed details have to be updated at CERT first.", "error")
    elif problem:
        flash(f"Brief Scope of Audit: {problem}", "error")
    elif p["data"].get(AMBAK) != "Finalized":
        new = {AMBAK: "Finalized", "overall_status": "Completed"}
        if number:
            new |= {"certificate_number": number, "certificate_status": "Issued"}
        if scope:       # the old one stays in the history
            new["audit_scope"] = scope
        try:
            M().update(g.db, g.user, p["id"], version, new)
        except Conflict:
            flash("Someone else changed this project just now. Check it and close it again.", "error")
            return redirect(url_for("main.project", pid=p["id"]))
        log_event("Closed project", f"#{p['id']}")
        flash("Project closed.")
        if not number and not p["data"].get("certificate_number"):
            flash("There is no certificate number yet. Add it with Edit when it is issued.", "note")
    return redirect(url_for("main.project", pid=p["id"], done=1))


@bp.post("/projects/<int(max=2147483647):pid>/<any(archive,restore):action>")
@role_required("admin")
def archive(pid, action):
    get_project(pid)
    M().set_archived(g.db, g.user, pid, action == "archive")
    log_event("Archived project" if action == "archive" else "Restored project", f"#{pid}")
    flash("Archived. You can find it under Archived and restore it." if action == "archive" else "Restored.")
    return redirect(url_for("main.projects") if action == "archive" else url_for("main.project", pid=pid))


# ---------- calendar ----------
@bp.get("/calendar")
def calendar():
    today = date.today()
    m = re.fullmatch(r"(\d{4})-(\d{2})", request.args.get("month", ""))
    year, month = (int(m[1]), int(m[2])) if m else (today.year, today.month)
    if not (1990 <= year <= 2100 and 1 <= month <= 12):
        year, month = today.year, today.month
    mine = M().assign and request.args.get("mine") == "1"
    weeks = cal.Calendar(0).monthdatescalendar(year, month)
    # NEW is fixed text; every value is bound.
    sql = ("SELECT e.*, json_extract(p.data,'$.project_name') name, json_extract(p.data,'$.client_name') client, p.start_date, "
           f"{NEW} AS waiting "
           "FROM events e JOIN projects p ON p.id=e.project_id "
           f"WHERE p.archived=0 AND NOT {HALTED} AND e.date BETWEEN ? AND ?")  # nosec B608
    params = [weeks[0][0].isoformat(), weeks[-1][-1].isoformat()]
    if mine:
        sql += " AND EXISTS(SELECT 1 FROM project_testers t WHERE t.project_id=p.id AND t.user_id=?)"
        params.append(g.user["id"])
    days = {}
    for e in g.db.execute(sql + " ORDER BY e.date, name", params):
        e = dict(e)
        e["name"] = M().title({"project_name": e["name"], "client_name": e["client"]})
        if e["waiting"] and e["kind"] == "auditing_period" and e["date"] == e["start_date"] and e["label"].endswith("starts"):
            e |= {"kind": "register", "label": "Register with CERT"}
        days.setdefault(e["date"], []).append(e)
    for events in days.values():
        events.sort(key=lambda e: e["kind"] != "register")
    first = date(year, month, 1)
    return render_template("calendar.html", weeks=weeks, days=days, first=first, mine=mine,
                           prev=(first - timedelta(days=1)).strftime("%Y-%m"), next=(first + timedelta(days=32)).strftime("%Y-%m"))


# ---------- Excel ----------
@bp.get("/export")
def export():
    if not may_export():
        g.detail = "The role Viewer may not export"
        abort(403)
    args = request.args.to_dict()
    if args.get("view") == "archived" and not is_admin():
        abort(403)
    args = {k: v for k, v in args.items() if k in LIST_ARGS | {"extra"}}
    if not args.get("sort"):
        args.update(sort="id", dir="asc")
    rows = M().search(g.db, g.user, args, date.today())
    from . import local_time
    out = excel.export(M().template, M(), rows, args.get("extra") == "1", local_time)
    log_event("Exported to Excel", f"{len(rows)} projects")
    return send_file(out, mimetype=XLSX, as_attachment=True, download_name=f"Audit Tracker {date.today():%Y-%m-%d}.xlsx")


def without_ambak(rows):
    """Leave out what only comes from CERT. Returns the names of the columns that held something."""
    found = set()
    for r in rows:
        if r["values"].pop(NUMBER, None):
            found.add(NUMBER)
        if r["values"].get(AMBAK) not in (None, "", "Not Included"):
            r["values"][AMBAK] = "Not Included"
            found.add(AMBAK)
    return [M().label(k) for k in (NUMBER, AMBAK) if k in found]


@bp.route("/import", methods=["GET", "POST"])
@role_required(*MANAGERS)
def import_start():
    error = None
    if request.method == "POST":
        try:
            upload, text = request.files.get("file"), request.form.get("cells", "")
            if upload and upload.filename:
                if not upload.filename.lower().endswith((".xlsx", ".xlsm")):
                    raise excel.ImportProblem("Choose an Excel file ending in .xlsx. Older .xls files need to be saved as .xlsx first.")
                preview, source = excel.build_preview(g.db, M(), excel.read_workbook(io.BytesIO(upload.read()))), upload.filename[:100]
            elif text.strip():
                preview, source = excel.build_preview(g.db, M(), [excel.read_paste(text)], pasted=True), "pasted cells"
            else:
                raise excel.ImportProblem("Choose a file or paste some cells first.")
            preview["reserved"] = [] if may_register() else without_ambak(preview["rows"])
            iid = secrets.token_urlsafe(16)
            with tx(g.db):
                g.db.execute("DELETE FROM imports WHERE created_at < ?", (time.time() - 86400,))
                g.db.execute("INSERT INTO imports VALUES(?,?,?,?)",
                             (iid, g.user["id"], time.time(), json.dumps({**preview, "source": source}, ensure_ascii=False)))
            log_event("Checked an import", f"{source}: {len(preview['rows'])} rows")
            return redirect(url_for("main.import_check", iid=iid))
        except excel.ImportProblem as exc:
            error = str(exc)
            log_event("Import refused", error, "failed")
    return render_template("import.html", error=error), 400 if error else 200


@bp.route("/import/<iid>", methods=["GET", "POST"])
@role_required(*MANAGERS)
def import_check(iid):
    row = g.db.execute("SELECT * FROM imports WHERE id=? AND user_id=?", (iid, g.user["id"])).fetchone()
    if not row:
        abort(404)
    data = json.loads(row["payload"])
    rows = data["rows"]
    counts = {s: sum(r["status"] == s for r in rows) for s in ("ok", "bad", "duplicate")}
    if request.method == "GET":
        rows = sorted(rows, key=lambda r: ("bad", "duplicate", "ok").index(r["status"]))
        return render_template("import_check.html", data=data, rows=rows[:300], counts=counts, total=len(rows),
                               cols=[f for f in M().sheet if f["label"] in data["columns"]])
    added = late = 0
    with tx(g.db):
        if not g.db.execute("DELETE FROM imports WHERE id=?", (iid,)).rowcount:
            abort(404)      # a double click already imported it
        for r in rows:
            if r["status"] != "ok":
                continue
            if M().duplicate_of(g.db, r["values"]):     # added by someone else since the check
                late += 1
                continue
            M().add(g.db, g.user, r["values"], r["stage"], action="imported")
            added += 1
    skipped = len(rows) - added
    log_event("Imported projects", f"{added} added, {skipped} skipped, from {data['source']}")
    flash(f"{added} project{'s' if added != 1 else ''} added." + (f" {skipped} rows were left out." if skipped else ""))
    return redirect(url_for("main.projects"))


# ---------- activity log ----------
QUIET = ("Viewed page", "Viewed project", "Searched", "Request")


def activity_filter(args):
    where, params = ["1=1"], []
    if args.get("user"):
        where.append("user_name=? COLLATE NOCASE")
        params.append(args["user"][:200])
    if args.get("show") in ("failed", "blocked", "error"):
        where.append("outcome=?")
        params.append(args["show"])
    elif args.get("show") != "all":
        where.append(f"(outcome!='ok' OR event NOT IN ({','.join('?' * len(QUIET))}))")
        params += QUIET
    if args.get("q"):
        like = "%" + args["q"][:100].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        cols = ("event", "detail", "ip", "path", "browser", "device_id", "user_name")
        where.append("(" + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in cols) + ")")
        params += [like] * len(cols)
    for key, op, clock in (("from", ">=", "00:00:00"), ("to", "<=", "23:59:59")):
        try:
            t = datetime.fromisoformat(f"{args.get(key, '')}T{clock}").astimezone(timezone.utc)
        except (ValueError, OverflowError, OSError):     # OSError: Windows, for years it cannot convert
            continue
        where.append(f"at {op} ?")
        params.append(t.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return " AND ".join(where), params


@bp.get("/activity")
@role_required("admin")
def activity():
    args = request.args.to_dict()
    where, params = activity_filter(args)
    page = min(int(args["page"]), 100_000) if args.get("page", "").isdecimal() and len(args["page"]) < 9 else 1
    page = max(page, 1)
    rows = g.db.execute(f"SELECT * FROM activity WHERE {where} ORDER BY id DESC LIMIT ? OFFSET ?",  # nosec B608  # nosemgrep: tainted-sql-string
                        [*params, PAGE + 1, (page - 1) * PAGE]).fetchall()
    day = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    c = g.db.execute("SELECT COALESCE(SUM(event='Signed in'),0) signins, COALESCE(SUM(event='Sign-in failed'),0) fails, "
                     "COALESCE(SUM(outcome='blocked'),0) blocked, COALESCE(SUM(outcome='error'),0) errors "
                     "FROM activity WHERE at>=?", (day,)).fetchone()
    names = [r[0] for r in g.db.execute("SELECT username FROM users ORDER BY username")]

    def link(**kw):
        return url_for("main.activity", **{k: v for k, v in {**args, "page": None, **kw}.items() if v})
    return render_template("activity.html", rows=rows[:PAGE], more=len(rows) > PAGE, page=page, args=args, c=c, names=names, link=link)


@bp.get("/activity/export")
@role_required("admin")
def activity_export():
    from . import local_time
    where, params = activity_filter(request.args.to_dict())
    rows = g.db.execute(f"SELECT * FROM activity WHERE {where} ORDER BY id DESC LIMIT 50000", params).fetchall()  # nosec B608  # nosemgrep: tainted-sql-string
    out = excel.simple_workbook(
        "Activity", ["Time", "User", "What happened", "Result", "Details", "IP address", "Browser", "Language", "Device ID",
                     "Method", "Page", "Status", "Full browser text"],
        [[local_time(r["at"]), r["user_name"], r["event"], r["outcome"], r["detail"], r["ip"], r["browser"], r["language"],
          r["device_id"], r["method"], r["path"], r["status"], r["user_agent"]] for r in rows],
        [20, 18, 24, 10, 44, 16, 24, 18, 34, 9, 34, 8, 60])
    log_event("Exported activity log", f"{len(rows)} rows")
    return send_file(out, mimetype=XLSX, as_attachment=True, download_name=f"Activity log {date.today():%Y-%m-%d}.xlsx")


# ---------- users ----------
@bp.route("/users", methods=["GET", "POST"])
@role_required("admin")
def users():
    error, shown = None, None
    if request.method == "POST":
        name, full = request.form.get("username", "").strip(), " ".join(clean_text(request.form.get("full_name", "")).split())
        role = request.form.get("role", "")
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,40}", name):
            error = "Username: 3 to 40 letters, numbers, dots, dashes or underscores."
        elif not 1 <= len(full) <= 80:
            error = "Enter the person's name (up to 80 characters)."
        elif role not in auth.roles(M()):
            error = "Choose a role."
        elif name_taken(full):
            error = SAME_NAME.format(full)
        else:
            try:
                with tx(g.db):
                    _, pw = auth.create_user(g.db, name, full, role)
                shown = (name, pw)
                log_event("Added user", f"{name} as {role}")
            except sqlite3.IntegrityError:
                error = f"The username {name} is already used."
        if error:
            log_event("User not added", error, "failed")
    return users_page(error, shown)


SAME_NAME = "Someone is already called {}. Add an initial or a second name, so the history shows who did what."


def name_taken(full, uid=0):
    rows = g.db.execute("SELECT full_name FROM users WHERE id!=?", (uid,))
    return full.casefold() in {r["full_name"].casefold() for r in rows}


def users_page(error=None, shown=None):
    rows = g.db.execute("SELECT u.*, (SELECT COUNT(*) FROM project_testers t JOIN projects p ON p.id=t.project_id "
                        "WHERE t.user_id=u.id AND p.archived=0) AS n, (SELECT MAX(at) FROM activity a WHERE a.user_name=u.username "
                        "AND a.event='Signed in') AS last FROM users u ORDER BY u.active DESC, u.full_name COLLATE NOCASE").fetchall()
    return render_template("users.html", rows=rows, error=error, shown=shown, help=auth.ROLE_HELP, roles=auth.roles, form=request.form, questions=QUESTION, ask=current_app.config["CFG"]["sign_in_question"], least=current_app.config["CFG"]["password_min"]), 400 if error else 200


@bp.post("/users/<int(max=2147483647):uid>/<any(save,reset):action>")
@role_required("admin")
def user_action(uid, action):
    u = g.db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    if action == "reset":
        if uid == g.user["id"]:
            return users_page("Change your own password from the menu at the top right.")
        pw = auth.temp_password()
        with tx(g.db):
            auth.set_password(g.db, uid, pw, True)
            g.db.execute("DELETE FROM login_guard WHERE key=?", ("u:" + u["username"].casefold(),))
        log_event("Reset password", u["username"])
        return users_page(shown=(u["username"], pw))
    role, active = request.form.get("role", ""), request.form.get("active") == "1"
    full = " ".join(clean_text(request.form.get("full_name", "")).split())
    if role not in auth.roles(M(), u["role"]) or not 1 <= len(full) <= 80:
        return users_page("Enter a name and choose a role.")
    if full != u["full_name"] and name_taken(full, uid):
        log_event("User not changed", "Name already used", "failed")
        return users_page(SAME_NAME.format(full))
    with tx(g.db):
        others = g.db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND id!=?", (uid,)).fetchone()[0]
        if (role != "admin" or not active) and not others:
            problem = "This is the only active admin. Make someone else an admin first."
        elif uid == g.user["id"] and not active:
            problem = "You cannot disable your own account."
        else:
            problem = None
            g.db.execute("UPDATE users SET role=?, active=?, full_name=? WHERE id=?", (role, int(active), full, uid))
            if not active:
                auth.end_all_sessions(g.db, uid)
            if full != u["full_name"]:
                M().reindex_user(g.db, uid)
    if problem:
        log_event("User not changed", problem, "failed")
        return users_page(problem)
    parts = [f"{n}: {a} → {b}" for n, a, b in (("name", u["full_name"], full), ("role", u["role"], role),
             ("status", "active" if u["active"] else "disabled", "active" if active else "disabled")) if a != b]
    log_event("Changed user", f"{u['username']}: {', '.join(parts) or 'nothing changed'}")
    flash(f"{full} saved.")
    return redirect(url_for("main.users"))


QUESTION = {"after_failures": "After 2 wrong tries", "always": "Always", "off": "Never"}


@bp.post("/users/sign-in-rules")
@role_required("admin")
def sign_in_rules():
    """How long a new password has to be, and when to ask the question. Existing passwords keep working."""
    least, ask, cfg = request.form.get("password_min", ""), request.form.get("sign_in_question", ""), current_app.config["CFG"]
    if ask not in QUESTION:
        return users_page("Choose when to ask the question.")
    if not least.isdecimal() or len(least) > 3 or not 8 <= int(least) <= 64:
        return users_page("The shortest password can be 8 to 64 characters.")
    changed = {"password_min": int(least), "sign_in_question": ask}
    said = [f"{n}: {cfg[k]} → {changed[k]}" for k, n in (("password_min", "shortest password"), ("sign_in_question", "question")) if cfg[k] != changed[k]]
    save_config(current_app.config["FOLDER"], changed)
    cfg.update(changed)
    log_event("Changed sign-in rules", ", ".join(said) or "nothing changed")
    flash("Saved. Existing passwords keep working.")
    return redirect(url_for("main.users"))


# ---------- fields ----------
CUSTOM_TYPES = {"text": "Short text", "long": "Long text", "date": "Date", "choice": "List of choices"}
MAX_CUSTOM = 40


def field_form(ftype):
    """(label, options, error)"""
    label = " ".join(clean_text(request.form.get("label", "")).split())
    options = list(dict.fromkeys(o.strip() for o in clean_text(request.form.get("options", "")).splitlines() if o.strip()))
    if not 1 <= len(label) <= 60 or not excel.norm(label):
        return label, options, "Give the field a name of up to 60 characters."
    if ftype == "choice" and not (2 <= len(options) <= 50 and all(len(o) <= 100 for o in options)):
        return label, options, "Write 2 to 50 choices, one on each line."
    return label, options, None


def label_taken(label, own_key=None):
    mine = excel.norm(label)
    names = {f["key"]: (f["label"], f.get("header")) for f in M().base}
    names |= {k: (v, None) for k, v in M().labels.items()} | {"stage": ("Stage", "Sl No"), "testers": ("Assigned testers", None)}
    return any(mine == excel.norm(n) for k, pair in names.items() if k != own_key for n in pair if n)


@bp.route("/fields", methods=["GET", "POST"])
@role_required("admin")
def fields():
    error = None
    if request.method == "POST":
        ftype = request.form.get("type", "")
        label, options, error = field_form(ftype)
        if ftype not in CUSTOM_TYPES:
            error = "Choose what kind of field it is."
        elif not error and label_taken(label):
            error = f"There is already a field called {label}. If it was hidden, show it again instead."
        elif not error and len(M().labels) >= MAX_CUSTOM:
            error = f"The limit is {MAX_CUSTOM} extra fields."
        if not error:
            with tx(g.db):
                g.db.execute("INSERT INTO custom_fields(label,type,options,tester_edit,calendar,created_at) VALUES(?,?,?,?,?,?)",
                             (label, ftype, json.dumps(options if ftype == "choice" else [], ensure_ascii=False),
                              int("tester_edit" in request.form), int(ftype == "date" and "calendar" in request.form), now()))
            M().load_custom(g.db)
            log_event("Added field", f"{label} ({CUSTOM_TYPES[ftype]})")
            flash(f"{label} added. It is now on every project, as an optional field.")
            return redirect(url_for("main.fields"))
        log_event("Field not added", error, "failed")
    return fields_page(error)


def fields_page(error=None):
    rows = [{**dict(r), "options": json.loads(r["options"])} for r in g.db.execute("SELECT * FROM custom_fields ORDER BY active DESC, id")]
    return render_template("fields.html", rows=rows, types=CUSTOM_TYPES, error=error, form=request.form), 400 if error else 200


@bp.post("/fields/<int(max=2147483647):fid>/<any(save,hide,show):action>")
@role_required("admin")
def field_action(fid, action):
    r = g.db.execute("SELECT * FROM custom_fields WHERE id=?", (fid,)).fetchone()
    if not r:
        abort(404)
    key = f"custom_{fid}"
    if action == "save":
        label, options, error = field_form(r["type"])
        if not error and label_taken(label, key):
            error = f"There is already a field called {label}."
        if error:
            log_event("Field not changed", error, "failed")
            return fields_page(error)
        change = ("UPDATE custom_fields SET label=?, options=?, tester_edit=? WHERE id=?",
                  (label, json.dumps(options if r["type"] == "choice" else [], ensure_ascii=False), int("tester_edit" in request.form), fid))
    else:
        label = r["label"]
        change = ("UPDATE custom_fields SET active=? WHERE id=?", (int(action == "show"), fid))
    with tx(g.db):
        g.db.execute(*change)
    M().load_custom(g.db)
    if action != "save":
        with tx(g.db):
            M().reindex_field(g.db, key)
    log_event({"save": "Changed field", "hide": "Hid field", "show": "Showed field again"}[action], label)
    flash({"save": f"{label} saved.", "hide": f"{label} is hidden. What was filled in is kept.", "show": f"{label} is back."}[action])
    return redirect(url_for("main.fields"))


# ---------- system ----------
@bp.get("/system")
@role_required("admin")
def system():
    return system_page()


def system_page(error=None):
    from .server import certificate_info
    folder = current_app.config["FOLDER"]
    files = sorted((folder / "backups").glob("tracker-*.db"), reverse=True)
    return render_template("system.html", error=error, form=request.form, files=[(f.name, f.stat().st_size, f.stat().st_mtime) for f in files[:10]],
                           folder=folder, last=meta(g.db, "last_backup"), problem=meta(g.db, "backup_problem"),
                           cfg=current_app.config["CFG"], cert=certificate_info(folder), when=datetime.fromtimestamp,
                           stats=g.db.execute("SELECT (SELECT COUNT(*) FROM projects) p,(SELECT COUNT(*) FROM users WHERE active=1) u,"
                                              "(SELECT COUNT(*) FROM activity) a").fetchone()), 400 if error else 200


@bp.post("/system/backup")
@role_required("admin")
def backup_now():
    path = backup.backup(current_app.config["FOLDER"], current_app.config["CFG"])
    log_event("Backed up", path.name)
    flash(f"Backup saved: {path.name}")
    return redirect(url_for("main.system"))


@bp.post("/system/download")
@role_required("admin")
def backup_download():
    path = backup.backup(current_app.config["FOLDER"], current_app.config["CFG"])
    set_meta(g.db, "backup_downloaded", now())
    log_event("Downloaded a backup", path.name)
    return send_file(path, mimetype="application/octet-stream", as_attachment=True, download_name=path.name)


@bp.post("/system/settings")
@role_required("admin")
def backup_settings():
    cfg, folder = current_app.config["CFG"], current_app.config["FOLDER"]
    when, second = request.form.get("backup_time", ""), clean_text(request.form.get("backup_second_folder", "")).strip()
    error = None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", when):
        error = "Choose a time."
    elif second:
        path = Path(second)
        if len(second) > 250 or not path.is_absolute():
            error = "Write the whole folder path, for example E:\\TrackerBackups."
        elif path.resolve().is_relative_to(folder):
            error = "Choose a folder outside the tracker's own data folder, best on another drive."
        else:
            error = backup.try_folder(path)
    if error:
        log_event("Backup settings not saved", error, "failed")
        return system_page(error)
    changed = {"backup_time": when, "backup_second_folder": second}
    save_config(folder, changed)
    cfg.update(changed)
    path = backup.backup(folder, cfg)
    log_event("Changed backup settings", f"Daily at {when}, second folder: {second or 'none'}")
    flash(f"Saved, and a backup was made: {path.name}")
    return redirect(url_for("main.system"))


@bp.get("/certificate")
def certificate():
    """The public half only, so office computers can be told to trust it."""
    path = Path(current_app.config["FOLDER"]) / "certificate.crt"
    if not path.exists():
        abort(404)
    return send_file(path, mimetype="application/x-x509-ca-cert", as_attachment=True, download_name="audit-tracker.crt")


@bp.get("/help")
def guide():
    """How to use the tracker. Open to everyone who can reach the sign-in page."""
    return render_template("help.html", entry=entry, least=current_app.config["CFG"]["password_min"], notice_kinds=notices.KINDS, viewers_export=current_app.config["CFG"]["viewers_export"])


@bp.get("/favicon.ico")
def favicon():
    """Browsers ask for this address on their own."""
    return current_app.send_static_file("icon.svg")


@bp.get("/healthz")
def healthz():
    g.db.execute("SELECT 1").fetchone()
    return {"ok": True}
