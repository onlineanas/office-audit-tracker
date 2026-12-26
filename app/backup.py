"""Backups of the database, and putting one back."""
import logging
import shutil
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from . import db

log = logging.getLogger("tracker")
_one_at_a_time = threading.Lock()       # two backups in the same second would write to the same file


class BackupError(Exception):
    pass


def _copy(source: Path, target: Path):
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()


def check(path: Path):
    """Refuse anything that is not a healthy tracker database."""
    if not path.is_file():
        raise BackupError(f"There is no file at {path}")
    try:
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0]
            con.execute("SELECT COUNT(*) FROM projects").fetchone()
            admins = con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise BackupError(f"{path.name} is not a tracker backup ({exc})") from exc
    if ok != "ok" or not admins:
        raise BackupError(f"{path.name} is damaged")


def _new_name(place: Path, prefix: str) -> Path:
    """A name that is not used yet, even for two copies in the same second."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path, n = place / f"{prefix}-{stamp}.db", 1
    while path.exists():
        n += 1
        path = place / f"{prefix}-{stamp}-{n}.db"
    return path


def backup(folder: Path, cfg: dict) -> Path:
    """Back up now. A failing second folder is reported but does not lose the first copy."""
    with _one_at_a_time:
        return _backup(folder, cfg)


def _backup(folder: Path, cfg: dict) -> Path:
    main = folder / "backups"
    main.mkdir(exist_ok=True)
    target = _new_name(main, "tracker")
    part = target.with_suffix(".part")
    part.unlink(missing_ok=True)
    _copy(db.db_path(folder), part)
    check(part)
    part.replace(target)
    _trim(main, cfg["backup_keep"])
    note = ""
    if cfg["backup_second_folder"]:
        second = Path(cfg["backup_second_folder"])
        try:
            second.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, second / target.name)
            _trim(second, cfg["backup_keep"])
        except OSError as exc:
            note = f"The copy to {second} failed: {exc.strerror or exc}"
            log.error(note)
    con = db.connect(folder)
    try:
        db.set_meta(con, "last_backup", db.now())
        db.set_meta(con, "backup_problem", note)
    finally:
        con.close()
    return target


def try_folder(path: Path):
    """None if backups can be written there, otherwise what is wrong in plain words."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / "tracker-write-test.tmp"
        probe.write_bytes(b"ok")
        probe.unlink()
    except PermissionError:
        return f"The tracker is not allowed to write to {path}. The README shows how to give it access."
    except OSError as exc:
        return f"{path} cannot be used: {exc.strerror or 'not found'}."
    return None


def _trim(place: Path, keep: int):
    for old in sorted(place.glob("tracker-*.db"))[:-keep]:
        try:
            old.unlink(missing_ok=True)
        except OSError:         # someone is downloading it on Windows; it goes next time
            log.info("%s is in use and is kept for now", old.name)


def restore(folder: Path, source: Path, cfg: dict) -> Path:
    """Replace all data with a backup. The current data is backed up first. Returns that safety copy."""
    check(source)
    (folder / "backups").mkdir(exist_ok=True)
    safety = _new_name(folder / "backups", "before-restore")
    if db.db_path(folder).exists():
        _copy(db.db_path(folder), safety)
    _copy(source, db.db_path(folder))
    db.init(folder)
    con = db.connect(folder)
    try:
        con.execute("DELETE FROM sessions")     # everyone signs in again
    finally:
        con.close()
    return safety


def daily(folder: Path, cfg: dict):
    """Back up, and write the result to the activity log so that admins see it."""
    problem = "The backup could not be made. The reason is in logs/app.log."
    try:
        backup(folder, cfg)
        con = db.connect(folder)
        try:
            problem = db.meta(con, "backup_problem") or ""
        finally:
            con.close()
    finally:
        con = db.connect(folder)
        try:
            con.execute("INSERT INTO activity(at,event,outcome,detail) VALUES(?,'Daily backup',?,?)", (db.now(), "error" if problem else "ok", problem))
        finally:
            con.close()


def start_daily(folder: Path, cfg: dict):
    def loop():
        done = None
        while True:
            t = datetime.now()
            if t.strftime("%H:%M") == cfg["backup_time"] and done != t.date():
                done = t.date()
                try:
                    daily(folder, cfg)
                except Exception:
                    log.exception("Daily backup failed")
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="daily-backup").start()
