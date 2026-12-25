"""Entry boxes for sheet columns that hold several things: versions, choices with "Others", and a contact person.

The database keeps the text of the Excel sheet. These functions split it into boxes and put it together again.
Text that does not fit the boxes is shown and edited as it is, so nothing from an old sheet is lost.
"""
import re
from datetime import date

from .dates import _DATE, _to_date, parse_date

VERSIONS = {"auditor_names": ("auditors",), "auditing_period": ("start", "end"), "report_status": ("report",)}
CONTACT = ("name", "role", "email")
OTHER = "Others"
_LINE = re.compile(r"\s*v(?:er(?:sion)?)?\s*\.?\s*(\d{1,3})\s*[-:–]*\s*(.*)", re.I)
_EMAIL = re.compile(r"[^@\s,]+@[^@\s,]+\.[^@\s,]+")


# ---------- versions ----------
def _column(key, text):
    """{version number: {box: value}} for one column, or None when it is free text."""
    out = {}
    for line in filter(str.strip, (text or "").split("\n")):
        m = _LINE.fullmatch(line)
        if not m or int(m[1]) in out:
            return None
        n, rest = int(m[1]), m[2].strip()
        if key == "auditor_names":
            out[n] = {"auditors": rest}
            continue
        boxes = VERSIONS[key]
        days = [_to_date(d) for d in _DATE.finditer(rest)]
        if None in days or len(days) > len(boxes) or re.sub(r"\bto\b|[-–\s]", "", _DATE.sub("", rest), flags=re.I):
            return None
        out[n] = dict(zip(boxes, [d.isoformat() for d in days], strict=False))
    return out


def versions(values):
    """One row per audit version, or None when one of the three columns is free text."""
    cols = {key: _column(key, values.get(key)) for key in VERSIONS}
    if None in cols.values():
        return None
    return [{"no": n, **{b: "" for boxes in VERSIONS.values() for b in boxes}, **{k: v for c in cols.values() for k, v in c.get(n, {}).items()}}
            for n in sorted({n for c in cols.values() for n in c})]


def _dmy(iso):
    return date.fromisoformat(iso).strftime("%d-%m-%Y")


def _read_versions(form, current, raw, errors):
    numbers = [n.strip() for n in form.getlist("v_no")]
    sent = {b: form.getlist(f"v_{b}") for boxes in VERSIONS.values() for b in boxes if f"v_{b}" in form}
    before = versions(current) or []
    for key, boxes in VERSIONS.items():
        if not all(b in sent and len(sent[b]) == len(numbers) for b in boxes):
            continue
        rows, lines, problem = {}, [], None
        for i, n in enumerate(numbers):
            got = [sent[b][i].strip() for b in boxes]
            if not any(got):
                continue
            if not re.fullmatch(r"[1-9]\d{0,2}", n):
                problem = "Every version needs a number."
            elif int(n) in rows:
                problem = f"Version {n} is there twice."
            elif key == "auditor_names":
                got[0] = " ".join(got[0].split())
            else:
                days = [parse_date(d) if d else None for d in got]
                if any(d and not x for d, x in zip(got, days, strict=True)):
                    problem = f"Version {n} has a date that does not exist."
                elif key == "auditing_period" and not days[0]:
                    problem = f"Version {n} needs a start date."
                elif key == "auditing_period" and days[1] and days[1] < days[0]:
                    problem = f"Version {n} ends before it starts."
                got = [d.isoformat() if d else "" for d in days]
            if problem:
                break
            rows[int(n)] = got
        if problem:
            errors[key] = problem
            continue
        if rows == {r["no"]: [r[b] for b in boxes] for r in before if any(r[b] for b in boxes)}:
            raw[key] = current.get(key, "")         # nothing new: keep the sheet's own spelling
            continue
        for n, got in sorted(rows.items()):
            lines.append(f"Version {n} - " + (got[0] if key == "auditor_names" else " to ".join(_dmy(d) for d in got if d)))
        raw[key] = "\n".join(lines)


def sent_rows(form):
    """The version rows as they were typed, to show them again next to an error."""
    count = len(form.getlist("v_no"))
    cols = {b: form.getlist(f"v_{b}") for boxes in VERSIONS.values() for b in boxes}
    return [{"no": n, **{b: v[i] if len(v) == count else "" for b, v in cols.items()}} for i, n in enumerate(form.getlist("v_no"))]


# ---------- choices with "Others" ----------
def picks(f, text):
    """(chosen options, other text) for a field where one or more options are ticked."""
    chosen, other = [], []
    for part in re.split(r"\s*[/,;\n]\s*" if f["pick"] == "many" else r"\n", text or ""):
        part = re.sub(rf"(?i)^{OTHER}\s*:\s*", "", part.strip())
        match = next((o for o in f["options"] if o.casefold() == part.casefold()), None)
        if match:
            chosen.append(match)
        elif part:
            other.append(part)
    return chosen, " / ".join(other)


def _read_picks(f, form, current, raw, errors):
    key = f["key"]
    ticked = form.getlist(key)
    chosen = [o for o in f["options"] if o in ticked]
    other = " ".join(form.get(f"{key}_other", "").split()) if OTHER in ticked or f["pick"] == "many" else ""
    if OTHER in ticked and not other:
        errors[key] = "Write what the other one is."
    if (sorted(chosen), other) == (sorted(set(picks(f, current.get(key))[0])), picks(f, current.get(key))[1]):
        raw[key] = current.get(key, "")
    else:
        raw[key] = " / ".join([*chosen, *([f"{OTHER}: {other}"] if other else [])])


# ---------- contact person ----------
def contact(text):
    """{name, role, email}, or None when the text holds something else, such as two people."""
    parts = [p.strip() for p in re.split(r"[,\n]", text or "") if p.strip()]
    mails = [p for p in parts if "@" in p]
    if len(mails) > 1 or mails and (parts[-1] != mails[0] or not _EMAIL.fullmatch(mails[0])):
        return None
    rest = parts[:-1] if mails else parts
    return {"name": rest[0] if rest else "", "role": ", ".join(rest[1:]), "email": mails[0] if mails else ""}


def _read_contact(f, form, current, raw, errors):
    key = f["key"]
    got = {b: " ".join(form.get(f"{key}_{b}", "").split()).strip(" ,") for b in CONTACT}
    if got["email"] and not _EMAIL.fullmatch(got["email"]):
        errors[key] = f"“{got['email'][:60]}” is not an email address."
    elif not got["name"] and (got["role"] or got["email"]):
        errors[key] = "Write the name too."
    raw[key] = current.get(key, "") if got == contact(current.get(key)) else ", ".join(v for v in got.values() if v)


# ---------- the whole form ----------
def read(model, form, current):
    """(raw values by field, errors) from the project form, with the boxes put together."""
    parts = {"v_no", "form_shown", *(f"v_{b}" for boxes in VERSIONS.values() for b in boxes)}
    raw, errors = {}, {}
    if "v_no" in form:
        _read_versions(form, current, raw, errors)
    for f in model.fields:
        if f"{f['key']}_shown" not in form:
            continue
        parts |= {f["key"], f"{f['key']}_shown", f"{f['key']}_other", f"{f['key']}_none", *(f"{f['key']}_{b}" for b in CONTACT)}
        if f.get("pick"):
            _read_picks(f, form, current, raw, errors)
        elif f.get("contact"):
            _read_contact(f, form, current, raw, errors)
        elif f.get("none"):
            raw[f["key"]] = f["none"] if f"{f['key']}_none" in form else form.get(f["key"], "")
    return {**{k: v for k, v in form.to_dict().items() if k not in parts}, **raw}, errors


def plan_problem(new, old, today):
    """A planned audit needs an expected start date, and a new one cannot be in the past."""
    now = {**old, **new}
    changed = {k for k in ("audit_progress", "auditing_period", "auditor_names") if (now.get(k) or "") != (old.get(k) or "")}
    rows = versions(now)
    if now.get("audit_progress") != "Not Started" or not changed or rows is None:
        return None
    if not rows or not rows[-1]["start"]:
        which = f" of version {rows[-1]['no']}" if rows else ""
        return f"A planned audit needs the expected start date{which}."
    if changed != {"auditor_names"} and rows[-1]["start"] < today.isoformat():
        return "The expected start date is in the past. Choose today or later, or set Audit Progress to Audit Started."
    return None
