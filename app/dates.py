"""Day-first dates (12-08-2026 is 12 August), as the office writes them."""
import re
from datetime import date, datetime

MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DATE = re.compile(
    r"(?<!\d)(?:(?P<y1>\d{4})[-/.](?P<m1>\d{1,2})[-/.](?P<d1>\d{1,2})"
    r"|(?P<d2>\d{1,2})[-/.](?P<m2>\d{1,2})[-/.](?P<y2>\d{4}|\d{2})"
    r"|(?P<d3>\d{1,2})(?:st|nd|rd|th)?[-\s]+(?P<m3>[A-Za-z]{3,9})[-,\s]+(?P<y3>\d{4}|\d{2}))(?!\d)")
_VERSION = re.compile(r"\bv(?:er(?:sion)?)?\s*\.?\s*(\d+)\b", re.I)


def _to_date(m):
    if m["y1"]:
        y, mo, d = m["y1"], m["m1"], m["d1"]
    elif m["y2"]:
        y, mo, d = m["y2"], m["m2"], m["d2"]
    else:
        y, mo, d = m["y3"], MONTHS.get(m["m3"][:3].lower(), 0), m["d3"]
    y = int(y) + (2000 if len(y) == 2 else 0)
    if not 1990 <= y <= 2100:
        return None
    try:
        return date(y, int(mo), int(d))
    except ValueError:
        return None


def parse_date(value):
    """date for a readable single date, otherwise None."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value if 1990 <= value.year <= 2100 else None
    text = re.sub(r"[ T]00:00(:00)?$", "", str(value).strip())
    m = _DATE.fullmatch(text)
    return _to_date(m) if m else None


def show_date(iso):
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return iso or ""


def version_events(text, mode):
    """Read dates out of version-wise lines. Returns ([(iso, label)], [problem, ...])."""
    events, problems = [], []
    for n, line in enumerate((text or "").split("\n"), 1):
        if not line.strip():
            continue
        v = _VERSION.search(line)
        tag = f"v{v[1]} " if v else ""
        found = [_to_date(m) for m in _DATE.finditer(line)]
        good = [d for d in found if d]
        if not good or None in found:
            if None in found or mode == "period" and re.search(r"\d[-/.]\d", line):
                problems.append(f"line {n} has a date that does not exist")
            if not good:
                continue
        if mode == "report":
            events.append((good[0].isoformat(), f"{tag}report"))
        else:
            events.append((good[0].isoformat(), f"{tag}audit starts"))
            if len(good) > 1:
                events.append((good[1].isoformat(), f"{tag}audit ends"))
                if good[1] < good[0]:
                    problems.append(f"line {n} ends before it starts")
    return events, problems
