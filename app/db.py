"""SQLite storage. The change history and activity log are append-only, enforced by the database."""
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Page views are most of the activity log. The index on the rest keeps the notifications quick.
NOT_A_VIEW = "event NOT IN ('Viewed page','Viewed project','Searched','Request','Sign-in needed')"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('admin','manager','auditor','tester','viewer')),
  active INTEGER NOT NULL DEFAULT 1, password_hash TEXT NOT NULL,
  must_change INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL,
  baseline INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  created_at REAL NOT NULL, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS login_guard(
  key TEXT PRIMARY KEY, fails INTEGER NOT NULL, last_at REAL NOT NULL, locked_until REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, answer INTEGER NOT NULL, device_id TEXT NOT NULL, made_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL, stage TEXT NOT NULL,
  search_text TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, created_by INTEGER NOT NULL REFERENCES users(id),
  updated_at TEXT NOT NULL, updated_by INTEGER NOT NULL REFERENCES users(id));
CREATE INDEX IF NOT EXISTS projects_stage ON projects(archived, stage);
CREATE TABLE IF NOT EXISTS project_testers(
  project_id INTEGER NOT NULL REFERENCES projects(id), user_id INTEGER NOT NULL REFERENCES users(id),
  PRIMARY KEY(project_id, user_id));
CREATE INDEX IF NOT EXISTS testers_user ON project_testers(user_id);
CREATE TABLE IF NOT EXISTS events(
  project_id INTEGER NOT NULL REFERENCES projects(id), date TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_date ON events(date);
CREATE INDEX IF NOT EXISTS events_project ON events(project_id);
CREATE TABLE IF NOT EXISTS changes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id INTEGER NOT NULL REFERENCES projects(id),
  version INTEGER NOT NULL, user_id INTEGER NOT NULL, user_name TEXT NOT NULL, at TEXT NOT NULL,
  action TEXT NOT NULL, field TEXT, old TEXT, new TEXT);
CREATE INDEX IF NOT EXISTS changes_project ON changes(project_id, id);
CREATE TABLE IF NOT EXISTS custom_fields(
  id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL UNIQUE COLLATE NOCASE, type TEXT NOT NULL,
  options TEXT NOT NULL DEFAULT '[]', tester_edit INTEGER NOT NULL DEFAULT 0, calendar INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS seen(
  user_id INTEGER NOT NULL, project_id INTEGER NOT NULL, change_id INTEGER NOT NULL,
  PRIMARY KEY(user_id, project_id));
CREATE TABLE IF NOT EXISTS notices(
  user_id INTEGER NOT NULL, src TEXT NOT NULL, ref INTEGER NOT NULL, gone INTEGER NOT NULL,
  PRIMARY KEY(user_id, src, ref)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS imports(
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created_at REAL NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, user_name TEXT, event TEXT NOT NULL,
  outcome TEXT NOT NULL, detail TEXT, ip TEXT, method TEXT, path TEXT, status INTEGER,
  browser TEXT, user_agent TEXT, language TEXT, device_id TEXT);
CREATE INDEX IF NOT EXISTS activity_at ON activity(at);
CREATE INDEX IF NOT EXISTS activity_events ON activity(id) WHERE {NOT_A_VIEW};
CREATE TRIGGER IF NOT EXISTS changes_no_update BEFORE UPDATE ON changes
  BEGIN SELECT RAISE(ABORT, 'change history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS changes_no_delete BEFORE DELETE ON changes
  BEGIN SELECT RAISE(ABORT, 'change history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS activity_no_update BEFORE UPDATE ON activity
  BEGIN SELECT RAISE(ABORT, 'activity log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS activity_no_delete BEFORE DELETE ON activity
  BEGIN SELECT RAISE(ABORT, 'activity log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS projects_no_delete BEFORE DELETE ON projects
  BEGIN SELECT RAISE(ABORT, 'projects are archived, never deleted'); END;
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def db_path(folder: Path) -> Path:
    return folder / "tracker.db"


def connect(folder: Path) -> sqlite3.Connection:
    con = sqlite3.connect(db_path(folder), timeout=15, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    # An upsert that replaces a row must also obey the append-only triggers.
    con.execute("PRAGMA recursive_triggers=ON")
    return con


@contextmanager
def tx(con):
    """One all-or-nothing write."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def allow_auditor_role(con):
    """Added in 1.0.1. SQLite cannot change a CHECK, so the users table is copied into a new one."""
    old = "('admin','manager','tester','viewer')"
    sql = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()[0]
    if old not in sql:
        return
    body = sql[sql.index("("):].replace(old, "('admin','manager','auditor','tester','viewer')")
    con.execute("PRAGMA foreign_keys=OFF")
    try:
        with tx(con):
            con.execute("CREATE TABLE users_new " + body)
            con.execute("INSERT INTO users_new SELECT * FROM users")
            con.execute("DROP TABLE users")
            con.execute("ALTER TABLE users_new RENAME TO users")
            if con.execute("PRAGMA foreign_key_check").fetchone():
                raise sqlite3.IntegrityError("users could not be upgraded")
    finally:
        con.execute("PRAGMA foreign_keys=ON")


def init(folder: Path) -> None:
    con = connect(folder)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        allow_auditor_role(con)
        if "temp_until" not in {r["name"] for r in con.execute("PRAGMA table_info(users)")}:     # added in 1.0.1
            con.execute("ALTER TABLE users ADD COLUMN temp_until REAL")
        if "notice_base" not in {r["name"] for r in con.execute("PRAGMA table_info(users)")}:    # added in 1.0.3
            con.execute("ALTER TABLE users ADD COLUMN notice_base INTEGER NOT NULL DEFAULT 0")   # last activity entry read
            con.execute("UPDATE users SET notice_base=(SELECT COALESCE(MAX(id),0) FROM activity)")
        if "cert_version" not in {r["name"] for r in con.execute("PRAGMA table_info(projects)")}:  # added in 1.0.1
            con.execute("ALTER TABLE projects ADD COLUMN cert_version INTEGER")         # version last uploaded to CERT
            con.execute("ALTER TABLE projects ADD COLUMN to_upload TEXT NOT NULL DEFAULT '[]'")    # fields changed since then
            con.execute("ALTER TABLE projects ADD COLUMN start_date TEXT")              # start of the latest version
            con.execute("UPDATE projects SET cert_version=version WHERE json_extract(data,'$.ambak_audit_number') IS NOT NULL")
        con.execute("DELETE FROM imports WHERE created_at < strftime('%s','now') - 86400")
        con.execute("INSERT OR IGNORE INTO meta VALUES('secret', ?)", (secrets.token_hex(32),))
    finally:
        con.close()


def meta(con, key, default=None):
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(con, key, value):
    con.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
