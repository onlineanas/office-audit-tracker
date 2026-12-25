"""Activity log: one row for every request, successful, failed or blocked."""
import re
import secrets
from urllib.parse import parse_qsl, urlencode

from flask import current_app, g, request

from .db import now
from .projects import clean_text

SKIP = ("/static/", "/healthz", "/favicon.ico")
DEVICE_COOKIE = "device_id"


def ensure_device_id():
    value = request.cookies.get(DEVICE_COOKIE, "")
    g.new_device = not re.fullmatch(r"[0-9a-f]{32}", value)
    g.device_id = secrets.token_hex(16) if g.new_device else value


def browser_name(ua):
    ua = ua or ""
    system = next((n for k, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                  ("iPad", "iPad"), ("Mac OS X", "Mac"), ("Linux", "Linux")) if k in ua), "")
    for pat, name in ((r"Edg(?:e|A|iOS)?/(\d+)", "Edge"), (r"OPR/(\d+)", "Opera"), (r"(?:Firefox|FxiOS)/(\d+)", "Firefox"),
                      (r"(?:Chrome|CriOS)/(\d+)", "Chrome"), (r"Version/(\d+).*Safari", "Safari")):
        m = re.search(pat, ua)
        if m:
            return f"{name} {m[1]}" + (f" on {system}" if system else "")
    return ua.split(" ")[0][:40] or "Not given"


def safe_path():
    """Path plus query, without anything that could be a secret."""
    if not request.query_string or request.path == "/login":
        return request.path[:300]
    pairs = [(k, "[hidden]" if re.search("pass|pwd|token|secret", k, re.I) else v)
             for k, v in parse_qsl(request.query_string.decode("utf-8", "replace"), keep_blank_values=False)]
    return (request.path + ("?" + urlencode(pairs) if pairs else ""))[:500]


def record(resp):
    if request.path.startswith(SKIP):
        return
    status = resp.status_code
    outcome = g.get("outcome") or (
        "error" if status >= 500 else "blocked" if status in (401, 403, 429)
        else "failed" if status >= 400 else "ok")
    user = g.get("user")
    ua = request.headers.get("User-Agent", "")[:400]
    event = g.get("event") or {
        403: "Not allowed", 404: "Page not found", 405: "Not allowed", 413: "Upload too large"}.get(status) or (
        "Server error" if status >= 500 else "Viewed page" if request.method in ("GET", "HEAD") else "Request")
    values = (now(), g.get("log_user") or (user["username"] if user else None), event, outcome,
              (g.get("detail") or "")[:1000], request.remote_addr, request.method[:10], safe_path(), status,
              browser_name(ua), ua, request.headers.get("Accept-Language", "")[:100], g.get("device_id"))
    g.db.execute(
        "INSERT INTO activity(at,user_name,event,outcome,detail,ip,method,path,status,browser,user_agent,language,device_id)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [clean_text(v) if isinstance(v, str) else v for v in values])


def record_safely(resp):
    try:
        record(resp)
    except Exception:
        current_app.logger.exception("Could not write the activity log for %r", request.path)
