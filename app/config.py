"""Settings. Everything the office can change lives in the data folder, so upgrades never touch it."""
import json
import os
import re
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
VERSION = "1.0.4"

DEFAULTS = {
    "host": "0.0.0.0",              # listen on the whole office network  # nosec B104
    "port": 8443,
    "https": True,
    "http_redirect_port": 8080,     # sends http:// visitors to https://; 0 turns it off
    "behind_web_server": False,     # true when Apache or nginx on this same computer passes visitors on
    "hostnames": [],                # extra names or IPs to put in the certificate
    "session_idle_hours": 8,
    "backup_time": "13:00",         # daily, in this computer's time
    "backup_keep": 30,
    "backup_second_folder": "",     # e.g. "E:\\TrackerBackups" or a network drive
    "sign_in_question": "after_failures",   # a small sum at sign-in: "after_failures", "always" or "off"
    "password_min": 8,              # shortest password someone may choose; 8 or more
    "viewers_export": False,        # whether the role Viewer may export to Excel
    "security_notices": "admin",    # who sees everyone's events in the notifications: "admin" or "all"
}

FIELD_TYPES = {"text", "long", "date", "choice", "suggest", "versions"}
CORE_FIELDS = {"project_name", "project_code", "client_name", "audit_type", "overall_status",
               "audit_progress", "report_status", "po_number", "auditor_names", "auditing_period",
               "ambak_audit_number", "ambak_status"}


class ConfigError(Exception):
    pass


def data_dir() -> Path:
    path = Path(os.environ.get("AUDIT_TRACKER_DATA") or APP_DIR.parent / "data").resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} is not valid JSON: line {exc.lineno}, {exc.msg}") from exc


def load_config(folder: Path) -> dict:
    path = folder / "config.json"
    if not path.exists():
        path.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    stored = _read_json(path)
    unknown = set(stored) - set(DEFAULTS)
    if unknown:
        print(f"config.json: ignoring unknown settings {sorted(unknown)}", file=sys.stderr)
    cfg = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(cfg["backup_time"])):
        raise ConfigError('config.json: backup_time must look like "13:00"')
    if cfg["sign_in_question"] not in ("after_failures", "always", "off"):
        raise ConfigError('config.json: sign_in_question must be "after_failures", "always" or "off"')
    for key in ("viewers_export", "behind_web_server"):
        if type(cfg[key]) is not bool:
            raise ConfigError(f"config.json: {key} must be true or false")
    if cfg["security_notices"] not in ("admin", "all"):
        raise ConfigError('config.json: security_notices must be "admin" or "all"')
    for key, low, high in (("port", 1, 65535), ("http_redirect_port", 0, 65535),
                           ("session_idle_hours", 1, 72), ("backup_keep", 1, 3650), ("password_min", 8, 64)):
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ConfigError(f"config.json: {key} must be a whole number from {low} to {high}")
    names = os.environ.get("AUDIT_TRACKER_HOSTNAMES", "")
    cfg["hostnames"] = list(cfg["hostnames"]) + [n.strip() for n in names.split(",") if n.strip()]
    return cfg


def save_config(folder: Path, changes: dict) -> None:
    """Change some settings and keep the rest of the file as it is."""
    path = folder / "config.json"
    part = folder / "config.json.part"
    part.write_text(json.dumps({**_read_json(path), **changes}, indent=2), encoding="utf-8")
    part.replace(path)


def load_fields(folder: Path):
    """Return (stages, fields, whether testers are assigned to projects, whether managers register with CERT, which dates cannot be in the past). A fields.json in the data folder wins over the built-in one."""
    path = folder / "fields.json"
    if not path.exists():
        path = APP_DIR / "fields.json"
    spec = _read_json(path)
    stages, fields = spec.get("stages"), spec.get("fields")
    if not isinstance(stages, list) or not fields:
        raise ConfigError(f"{path}: 'stages' (may be empty) and 'fields' are both needed")
    fields = [f for f in fields if not f.get("hidden")]
    seen = set()
    for f in fields:
        key = f.get("key", "")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", key) or key in seen or key in ("stage", "testers"):
            raise ConfigError(f"{path}: field key {key!r} is invalid, reserved or repeated")
        seen.add(key)
        if f.get("type") not in FIELD_TYPES or not f.get("label") or not f.get("group"):
            raise ConfigError(f"{path}: field {key!r} needs a label, a group and a known type")
        if f["type"] == "choice" and not f.get("options"):
            raise ConfigError(f"{path}: choice field {key!r} needs options")
    if CORE_FIELDS - seen:
        raise ConfigError(f"{path}: these fields can be renamed but not removed: {sorted(CORE_FIELDS - seen)}")
    past = spec.get("no_past_dates", "always")
    if past not in ("always", "new", "never"):
        raise ConfigError(f"{path}: 'no_past_dates' must be always, new or never")
    return stages, fields, spec.get("assign_testers") is True, spec.get("managers_register") is True, past


def template_path(folder: Path) -> Path:
    custom = folder / "export_template.xlsx"
    return custom if custom.exists() else APP_DIR / "export_template.xlsx"
