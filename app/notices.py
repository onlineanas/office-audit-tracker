"""Notifications: what happened, sorted by kind.

They are read from the project history and the activity log, which nobody can change. A person only marks entries
as read or removes them from their own list.
"""
from .db import NOT_A_VIEW, tx
from .projects import AMBAK, NUMBER, mark_seen

KINDS = {"projects": "Project updates", "cert": "CERT updates", "users": "Users and settings", "files": "Excel and backups",
         "signins": "Sign-ins and errors"}
PRIVATE = ("users", "files", "signins")
USERS = ("Added user", "Changed user", "Reset password", "Changed own password", "Changed sign-in rules", "Added field", "Changed field", "Hid field",
         "Showed field again", "Changed backup settings")
FILES = ("Checked an import", "Exported to Excel", "Exported activity log", "Backed up", "Daily backup", "Downloaded a backup")
# These are in the project history, with the values, or only tidy someone's own list. Every other event in the log is an entry.
ELSEWHERE = ("Added project", "Edited project", "Moved project", "Archived project", "Restored project", "Closed project", "Entered AMBAK number",
             "Marked as updated at CERT", "Marked as ready to close", "Put project on hold", "Revoked project", "Resumed project", "Marked all changes as seen", "Marked all notifications as read",
             "Removed read notifications")
ROUTINE = ("Signed in", "Signed out", "Sign-in question", "Daily backup")       # listed, but not counted as unread
PAGE = 50


def kinds(user, cfg):
    """The kinds this person may see."""
    return [k for k in KINDS if k not in PRIVATE or user["role"] == "admin" or cfg["security_notices"] == "all"]


def _marks(names):
    return ",".join("?" * len(names))


def _entries(user, allowed, unread=False):
    """(sql, params) for every entry of the allowed kinds and all of the person's own. Imported projects are one entry, not one each."""
    me, name, admin = user["id"], user["username"], user["role"] == "admin"
    sql = ("SELECT 'c' src, MAX(c.id) ref, MAX(c.at) at, c.project_id, c.version, "  # nosec B608
           "CASE WHEN MAX(c.action='uploaded' OR COALESCE(c.field,'') IN (?,?)) THEN 'cert' ELSE 'projects' END kind, "
           "MAX(c.id) > MAX(?, COALESCE(MAX(s.change_id),0)) AND c.user_id!=? unread, c.user_id=? own "
           "FROM changes c JOIN projects p ON p.id=c.project_id LEFT JOIN seen s ON s.project_id=c.project_id AND s.user_id=? "
           f"WHERE c.action!='imported' AND p.archived<=? {'AND c.id>?' if unread else ''} GROUP BY c.project_id, c.version ")
    params = [NUMBER, AMBAK, user["baseline"], me, me, me, int(admin), *([user["baseline"]] if unread else [])]
    own = "COALESCE(a.user_name,'')=? COLLATE NOCASE"
    everyone = set(PRIVATE) <= set(allowed)
    sql += ("UNION ALL SELECT 'a', a.id, a.at, NULL, NULL, CASE WHEN a.event='Imported projects' THEN 'projects' WHEN a.outcome!='ok' THEN 'signins' "  # nosec B608
            f"WHEN a.event IN ({_marks(USERS)}) THEN 'users' WHEN a.event IN ({_marks(FILES)}) THEN 'files' ELSE 'signins' END, "
            f"a.id>? AND NOT (a.outcome='ok' AND a.event IN ({_marks(ROUTINE)})) AND NOT {own}, {own} "
            f"FROM activity a WHERE {NOT_A_VIEW} AND NOT (a.outcome='ok' AND a.event IN ({_marks(ELSEWHERE)})) {'AND a.id>?' if unread else ''} "
            f"{'' if everyone else 'AND (a.event=? OR ' + own + ')'}")
    params += [*USERS, *FILES, user["notice_base"], *ROUTINE, name, name, *ELSEWHERE, *([user["notice_base"]] if unread else []),
               *([] if everyone else ["Imported projects", name])]
    sql = ("SELECT e.*, n.gone IS NOT NULL touched, COALESCE(n.gone,0) gone FROM (" + sql + ") e "  # nosec B608
           "LEFT JOIN notices n ON n.user_id=? AND n.src=e.src AND n.ref=e.ref")
    return sql, [*params, me]


def unread(con, user, allowed):
    """{kind: how many are unread}"""
    sql, params = _entries(user, allowed, unread=True)
    return dict(con.execute(f"SELECT kind, COUNT(*) FROM ({sql}) WHERE unread AND NOT touched GROUP BY kind", params).fetchall())  # nosec B608  # nosemgrep: tainted-sql-string


def page(con, user, allowed, show, number):
    """(entries, whether there are more). `show` is a kind, "mine", "unread", "removed" or empty."""
    sql, params = _entries(user, allowed)
    where = "gone=1" if show == "removed" else "gone=0 AND unread AND NOT touched" if show == "unread" else "gone=0 AND own" if show == "mine" else "gone=0"
    if show in KINDS:
        where += " AND kind=?"
        params.append(show)
    rows = con.execute(f"SELECT src, ref, at, project_id, version, kind, own, unread AND NOT touched unread FROM ({sql}) WHERE {where} "  # nosec B608  # nosemgrep: tainted-sql-string
                       "ORDER BY at DESC, src DESC, ref DESC LIMIT ? OFFSET ?", [*params, PAGE + 1, (number - 1) * PAGE]).fetchall()
    return [_filled(con, dict(r), user["role"] == "admin") for r in rows[:PAGE]], len(rows) > PAGE


def _filled(con, e, admin):
    if e["src"] == "c":
        e["items"] = con.execute("SELECT user_name, action, field, old, new FROM changes WHERE project_id=? AND version=? ORDER BY id",
                                 (e["project_id"], e["version"])).fetchall()
        e["who"], e["action"] = e["items"][0]["user_name"], e["items"][0]["action"]
        e["data"] = con.execute("SELECT data FROM projects WHERE id=?", (e["project_id"],)).fetchone()[0]
        return e
    a = con.execute("SELECT a.event, a.outcome, a.detail, a.ip, a.browser, a.user_name, u.full_name FROM activity a "
                    "LEFT JOIN users u ON u.username=a.user_name WHERE a.id=?", (e["ref"],)).fetchone()
    # Addresses, and names typed by someone who could not sign in, are for admins and for the person's own entries.
    full = admin or e["own"]
    e.update(event=a["event"], outcome=a["outcome"], who=a["full_name"] or (a["user_name"] if full else None),
             detail=a["detail"] if full or e["kind"] != "signins" else None,
             place=" · ".join(filter(None, (a["ip"], a["browser"]))) if full and e["kind"] == "signins" else None)
    return e


def mark(con, user, allowed, src, ref, do):
    """Mark one entry as read, remove it from this person's list or put it back. False if they cannot see it."""
    sql, params = _entries(user, allowed)
    if not con.execute(f"SELECT 1 FROM ({sql}) WHERE src=? AND ref=?", [*params, src, ref]).fetchone():  # nosec B608  # nosemgrep: tainted-sql-string
        return False
    with tx(con):
        con.execute("INSERT INTO notices VALUES(?,?,?,?) ON CONFLICT(user_id,src,ref) DO UPDATE SET gone=excluded.gone",
                    (user["id"], src, ref, int(do == "remove")))
    return True


def all_read(con, user):
    with tx(con):
        mark_seen(con, user["id"])
        con.execute("UPDATE users SET notice_base=(SELECT COALESCE(MAX(id),0) FROM activity) WHERE id=?", (user["id"],))


def remove_read(con, user, allowed):
    """Remove everything this person has read."""
    sql, params = _entries(user, allowed)
    with tx(con):
        con.execute(f"INSERT OR REPLACE INTO notices SELECT ?, src, ref, 1 FROM ({sql}) WHERE gone=0 AND (touched OR NOT unread)",  # nosec B608  # nosemgrep: tainted-sql-string
                    [user["id"], *params])
