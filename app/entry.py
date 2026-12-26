"""Entry boxes for sheet columns that hold several things: versions, choices with "Others", and contact persons.

The database keeps the text of the Excel sheet. These functions split it into boxes and put it together again.
Text that does not fit the boxes is shown and edited as it is, so nothing from an old sheet is lost.
"""
import re
from datetime import date

from .dates import _DATE, _to_date, parse_date

VERSIONS = {"auditor_names": ("auditors",), "auditing_period": ("start", "end"), "report_status": ("report",)}
CONTACT = ("name", "role", "email")
OTHER = "Others"
KINDS = ("First audit", "Follow-up audit")     # version 1 is the first by default, later ones follow it up
_LINE = re.compile(rf"\s*v(?:er(?:sion)?)?\s*\.?\s*(\d{{1,3}})\s*(?:\(({'|'.join(KINDS)})\))?\s*[-:–]*\s*(.*)", re.I)
_OWN = re.compile(r"(?:^|,\s*)(\d{2}-\d{2}-\d{4})(?: to (\d{2}-\d{2}-\d{4}))?$")
_BETWEEN = r",(?![^()]*\))"        # a comma inside brackets does not end a person
_NUMBERED = re.compile(r"\s*(\d{1,2})[.)]\s+(.+)")
_EMAIL = re.compile(r"[^@\s,]+@[^@\s,]+\.[^@\s,]+")


# ---------- versions ----------
def crew_lines(text):
    """The auditors of one version, one text each, as the sheet has them."""
    return [p.strip() for p in re.split(_BETWEEN, text or "") if p.strip()]


def usual_kind(n):
    return KINDS[0 if int(n) == 1 else 1]


def crew(text):
    """[(name, role, start, end)] from "Asha (Lead Auditor, 10-07-2026 to 12-07-2026), Ravi". The dates are the person's own."""
    out = []
    for part in crew_lines(text):
        m = re.fullmatch(r"([^()]*)\(([^()]*)\)", part)
        role, start, end = m[2].strip() if m else "", "", ""
        own = _OWN.search(role)
        if own and parse_date(own[1]) and (not own[2] or parse_date(own[2])):
            role, start, end = role[:own.start()], *(parse_date(d).isoformat() if d else "" for d in own.groups())
        out.append((m[1].strip() if m else part, role, start, end))
    return out


def _column(key, text):
    """{version number: {box: value}} for one column, or None when it is free text."""
    out = {}
    for line in filter(str.strip, (text or "").split("\n")):
        m = _LINE.fullmatch(line)
        if not m or int(m[1]) in out:
            return None
        n, rest = int(m[1]), m[3].strip()
        if key == "auditor_names":
            out[n] = {"auditors": rest, "kind": m[2].capitalize() if m[2] else usual_kind(n)}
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
    return [{"no": n, "kind": usual_kind(n), **{b: "" for boxes in VERSIONS.values() for b in boxes}, **{k: v for c in cols.values() for k, v in c.get(n, {}).items()}}
            for n in sorted({n for c in cols.values() for n in c})]


def changed_versions(before, data):
    """{column: {version numbers}} that differ from what CERT has. All of them where that cannot be told."""
    out = {}
    for key in set(before) & set(VERSIONS):
        was, is_now = _column(key, before[key]), _column(key, data.get(key))
        out[key] = {n for n in is_now if was is None or was.get(n) != is_now[n]} if is_now else set()
    return out


def lines_with_changes(old, new):
    """[(line, whether it is new)] of a value. When lines only went away, everything counts as changed."""
    lines, was = (new or "").split("\n"), set((old or "").split("\n"))
    fresh = [line not in was for line in lines]
    return list(zip(lines, fresh if any(fresh) else [True] * len(lines), strict=True))


def _dmy(iso):
    return date.fromisoformat(iso).strftime("%d-%m-%Y")


def _read_versions(form, current, raw, errors):
    numbers = [n.strip() for n in form.getlist("v_no")]
    sent = {b: form.getlist(f"v_{b}") for boxes in VERSIONS.values() for b in boxes if f"v_{b}" in form}
    kinds = form.getlist("v_kind")
    before = versions(current) or []

    def unusual(n, kind):
        """The audit type is only written in the sheet when it is not the usual one for this version."""
        return "" if not n.isdecimal() or kind == usual_kind(n) else kind
    for key, boxes in VERSIONS.items():
        if not all(b in sent and len(sent[b]) == len(numbers) for b in boxes):
            continue
        rows, lines, problem = {}, [], None
        for i, n in enumerate(numbers):
            got = [sent[b][i].strip() for b in boxes]
            if key == "auditor_names":
                got.append(unusual(n, kinds[i]) if len(kinds) == len(numbers) else "")
            if not any(got):
                continue
            if not re.fullmatch(r"[1-9]\d{0,2}", n):
                problem = "Every version needs a number."
            elif int(n) in rows:
                problem = f"Version {n} is there twice."
            elif key == "auditor_names":
                got[0] = " ".join(got[0].split())
                if got[1] not in ("", *KINDS):
                    problem = f"Choose the audit type of version {n}."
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
        was = {r["no"]: [r[b] for b in boxes] + ([unusual(str(r["no"]), r["kind"])] if key == "auditor_names" else []) for r in before}
        if rows == {n: got for n, got in was.items() if any(got)}:
            raw[key] = current.get(key, "")         # nothing new: keep the sheet's own spelling
            continue
        for n, got in sorted(rows.items()):
            if key == "auditor_names":
                for name, _, start, end in crew(got[0]) if got != was.get(n) else []:
                    if not name:
                        errors[key] = f"Write the name of each auditor of version {n}, not only the role."
                    elif end and end < start:
                        errors[key] = f"The dates of {name} in version {n} end before they start."
                lines.append(f"Version {n}{f' ({got[1]})' if got[1] else ''}{f' - {got[0]}' if got[0] else ''}")
            else:
                lines.append(f"Version {n} - " + " to ".join(_dmy(d) for d in got if d))
        raw[key] = "\n".join(lines)


def sent_rows(form):
    """The version rows as they were typed, to show them again next to an error."""
    count = len(form.getlist("v_no"))
    cols = {b: form.getlist(f"v_{b}") for b in ("kind", *(b for boxes in VERSIONS.values() for b in boxes))}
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


# ---------- contact persons ----------
def contact(text):
    """{name, role, email}, or None when the text holds something else, such as two people."""
    parts = [p.strip() for p in re.split(r"[,\n]", text or "") if p.strip()]
    mails = [p for p in parts if "@" in p]
    if len(mails) > 1 or mails and (parts[-1] != mails[0] or not _EMAIL.fullmatch(mails[0])):
        return None
    rest = parts[:-1] if mails else parts
    return {"name": rest[0] if rest else "", "role": ", ".join(rest[1:]), "email": mails[0] if mails else ""}


def people(text):
    """The contact persons in one cell, or None when the text cannot be split safely.

    One person is "Name, Role, email". Several are written one per line and numbered: "1. Name, Role, email".
    """
    lines = [x for x in (text or "").split("\n") if x.strip()]
    marks = [_NUMBERED.fullmatch(x) for x in lines]
    if len(lines) > 1 and all(marks) and [int(m[1]) for m in marks] == [*range(1, len(lines) + 1)]:
        found = [contact(m[2]) for m in marks]
    elif len(lines) > 1 and all("," in x and contact(x) for x in lines):
        found = [contact(x) for x in lines]
    elif contact(text) is not None:
        return [contact(text)]
    else:       # each email address ends one person
        chunks = re.findall(r"[^@]*@[^,\n]*", text)
        found = [contact(c) for c in chunks] if "".join(chunks).strip() == text.strip() else [None]
    return found if all(p and p["name"] for p in found) else None


def sent_people(form, key):
    """The persons as they were typed."""
    cols = [[" ".join(v.split()).strip(" ,") for v in form.getlist(f"{key}_{b}")] for b in CONTACT]
    return [dict(zip(CONTACT, who, strict=True)) for who in zip(*cols, strict=False)] or [dict.fromkeys(CONTACT, "")]


def _read_contact(f, form, current, raw, errors):
    key = f["key"]
    got = [{**p, "name": p["name"].replace(",", " ")} for p in sent_people(form, key) if any(p.values())]
    for p in got:
        if p["email"] and not _EMAIL.fullmatch(p["email"]):
            errors[key] = f"“{p['email'][:60]}” is not an email address."
        elif not p["name"]:
            errors[key] = "Write the name too."
    if got == [p for p in people(current.get(key)) or [] if any(p.values())]:
        raw[key] = current.get(key, "")
    else:
        lines = [", ".join(v for v in p.values() if v) for p in got]
        raw[key] = lines[0] if len(lines) == 1 else "\n".join(f"{n}. {x}" for n, x in enumerate(lines, 1))


# ---------- the whole form ----------
def read(model, form, current):
    """(raw values by field, errors) from the project form, with the boxes put together."""
    parts = {"v_no", "v_kind", "form_shown", *(f"v_{b}" for boxes in VERSIONS.values() for b in boxes)}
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
        return "The expected start date is in the past. Choose today or later."
    return None


def _days(f, values):
    """{place: date} for every date in one field. The place tells which version and box it is in."""
    text = values.get(f["key"]) or ""
    if f["type"] == "date":
        return {"": text} if text else {}
    if f["key"] not in VERSIONS:
        return {}
    rows = _column(f["key"], text)
    if rows is None:
        return {("", d.isoformat()): d.isoformat() for d in map(_to_date, _DATE.finditer(text)) if d}
    if f["key"] == "auditor_names":
        return {(n, d): d for n, r in rows.items() for _, _, *own in crew(r["auditors"]) for d in own if d}
    return {(n, box): d for n, r in rows.items() for box, d in r.items()}


def past_dates(model, new, old, today):
    """{field: message} for dates that are filled in now and lie in the past. old is None for a new project.

    Dates that were saved before stay valid, and an Excel import does not come here. With the rule "new", only new
    projects and the start of a new follow-up are checked, so that report dates can be typed in later.
    """
    rule, out = model.no_past_dates, {}
    if rule == "never":
        return out
    was, known = old or {}, {r["no"] for r in versions(old or {}) or []}
    for f in model.fields:
        if f["key"] not in new:
            continue
        before = _days(f, was)
        for place, day in _days(f, new).items():
            follow_up = f["key"] == "auditing_period" and place[1] == "start" and place[0] not in known | {1}
            if day < today.isoformat() and before.get(place) != day and (old is None or rule == "always" or follow_up):
                which = f"Version {place[0]} has a date in the past" if place and place[0] else "This date is in the past"
                out[f["key"]] = f"{which}. Choose today or later."
    return out
