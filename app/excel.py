"""Excel in and out. Export fills the office's own workbook, so its formatting is kept."""
import csv
import io
import json
import math
import re
import zipfile
from copy import copy
from datetime import date, datetime

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .projects import clean_text


MAX_ROWS, MAX_COLS, MAX_UNPACKED = 10_000, 100, 150 * 1024 * 1024


# Row colours, the same as --new, --pending, --closed, --scheduled, --hold, --revoked and --mark in static/style.css.
FILLS = {k: PatternFill("solid", fgColor=c) for k, c in {"new": "ECE2F8", "pending": "FFF9D6", "closed": "D3EDBF", "scheduled": "DCE8F8", "hold": "FBE0CC", "revoked": "DADDE1", "changed": "FFE27A"}.items()}


class ImportProblem(Exception):
    pass


def norm(header):
    """Compare headers by their first line, ignoring case, bracketed notes and punctuation."""
    first = str(header or "").strip().split("\n")[0]
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\([^)]*\)", " ", first.lower())).strip()


def find_header(rows, model):
    """Return (row index, {column index: field key}, [unknown header, ...]) or None."""
    known = {norm(f["header"]): f["key"] for f in model.fields if f.get("header")}
    known |= {norm(f["label"]): f["key"] for f in model.fields if norm(f["label"]) not in known}
    best = None
    for i, row in enumerate(rows[:20]):
        cols, unknown = {}, []
        for c, cell in enumerate(row):
            key = known.get(norm(cell))
            if key and key not in cols.values():
                cols[c] = key
            elif norm(cell) and norm(cell) != "sl no":
                unknown.append(str(cell).split("\n")[0].strip()[:60])
        if len(cols) >= 3 and (best is None or len(cols) > len(best[1])):
            best = (i, cols, unknown)
    return best


# ---------- export ----------
def _put(cell, value):
    """Write text as text. A value starting with = must never become a live formula."""
    cell.value = value = clean_text(value) if isinstance(value, str) else value
    if isinstance(value, str):
        cell.data_type = "s"
        if value[:1] in "=+-@\t\r":
            cell.quotePrefix = True


def _lines(value, width):
    """How many lines a value needs in a wrapped cell of this width."""
    return sum(max(1, math.ceil(len(part) * 1.05 / max(width - 1, 1))) for part in value.split("\n"))


def export(template, model, projects, extra=False, local=lambda s: s):
    """The office template with the projects filled in and nothing else, or with `extra` also colours, added fields and a second sheet."""
    wb = openpyxl.load_workbook(template, rich_text=True)       # some headings are bold only in part
    ws = wb.worksheets[0]
    found = find_header([[c.value for c in r] for r in ws.iter_rows(min_row=1, max_row=20)], model)
    if not found:
        raise ImportProblem("The export template has no row with the office column headings.")
    head, cols, _ = found
    first = head + 2
    slno = next((c.column for c in ws[head + 1] if norm(c.value) == "sl no"), None)
    ncols = max([c + 1 for c in cols] + [slno or 1])
    for f in model.fields if extra else []:         # fields added in the app follow the office columns, in the same style
        if f.get("custom") and f["key"] not in cols.values():
            ncols += 1
            cols[ncols - 1] = f["key"]
            title = ws.cell(head + 1, ncols)
            title._style = copy(ws.cell(head + 1, ncols - 1)._style)
            _put(title, f["label"])
            ws.cell(first, ncols)._style = copy(ws.cell(first, ncols - 1)._style)
            ws.column_dimensions[get_column_letter(ncols)].width = max(24, min(50, len(f["label"]) + 4))
            if f["type"] == "date":
                ws.cell(first, ncols).number_format = "mm-dd-yy"        # Excel's own short date, shown day-first in India
    styles = {c: copy(ws.cell(first, c)._style) for c in range(1, ncols + 1)}
    widths = {c: ws.column_dimensions[get_column_letter(c)].width or 13 for c in range(1, ncols + 1)}
    wraps = {c: bool(ws.cell(first, c).alignment.wrap_text) for c in range(1, ncols + 1)}
    base = ws.row_dimensions[first].height or 15
    for n, p in enumerate(projects, 1):
        r, need = first + n - 1, 1
        fill = FILLS.get(model.colour(p, date.today())) if extra else None
        for c in range(1, ncols + 1):
            cell = ws.cell(r, c)
            cell._style = copy(styles[c])
            colour = FILLS["changed"] if extra and cols.get(c - 1) in p["to_upload"] else fill
            if colour:
                cell.fill = colour
        if slno:
            ws.cell(r, slno).value = n
        for c, key in cols.items():
            value = p["data"].get(key)
            if not value:
                ws.cell(r, c + 1).value = None
                continue
            cell = ws.cell(r, c + 1)
            if model.by_key[key]["type"] == "date":
                cell.value = datetime.fromisoformat(value)
                continue
            _put(cell, value)
            if extra and "\n" in value and not wraps[c + 1]:
                a = copy(cell.alignment)
                a.wrap_text = True
                cell.alignment = a
            if wraps[c + 1] or "\n" in value:
                need = max(need, _lines(value, widths[c + 1]))
        ws.row_dimensions[r].height = min(409, max(base, need * 15 + 6))
    if extra:
        _details_sheet(wb, model, projects, set(cols.values()), local)
    wb.properties.creator = "Audit Tracker"
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


def _details_sheet(wb, model, projects, used, local):
    """Second sheet for what the office sheet has no column for."""
    extra = [f for f in model.fields if f["key"] not in used]
    rows = [[n, p["data"].get("project_code", ""), p["data"].get("project_name", ""), *([p["stage"]] if model.stages else []), *([", ".join(p["testers"])] if model.assign else []),
             *[(datetime.fromisoformat(v) if f["type"] == "date" else v) if (v := p["data"].get(f["key"])) else None for f in extra],
             local(p["updated_at"]), p["updated_name"]] for n, p in enumerate(projects, 1)]
    head = ["Sl No", "Project code", "Project name", *(["Stage"] if model.stages else []), *(["Assigned testers"] if model.assign else []), *[f["label"] for f in extra],
            "Last changed", "Changed by"]
    table(wb.create_sheet("App details"), head, rows, [7, 24, 34, *([14] if model.stages else []), *([30] if model.assign else [])] + [20] * len(extra) + [20, 22])


def table(ws, head, rows, widths):
    ws.append(head)
    for c in ws[1]:
        c.font = Font(name="Calibri", size=11, bold=True)
        c.fill = PatternFill("solid", fgColor="92D050")
        c.alignment = Alignment(vertical="center")
    for r, row in enumerate(rows, 2):
        for c, v in enumerate(row, 1):
            cell = ws.cell(r, c)
            if isinstance(v, str):
                _put(cell, v)
            else:
                cell.value = v
                if isinstance(v, datetime):
                    cell.number_format = "dd-mm-yyyy"
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def simple_workbook(title, head, rows, widths):
    wb = openpyxl.Workbook()
    wb.active.title = title
    table(wb.active, head, rows, widths)
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out


# ---------- import ----------
def read_workbook(stream):
    """Rows of the first sheet that has the office headings; falls back to the first sheet."""
    try:
        with zipfile.ZipFile(stream) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise ImportProblem("This workbook is too large to open safely.")
        stream.seek(0)
        wb = openpyxl.load_workbook(stream, read_only=True, data_only=True)
        sheets = []
        for ws in wb.worksheets[:10]:
            ws.reset_dimensions()       # do not trust the size the file claims
            rows = []
            for row in ws.iter_rows(max_col=MAX_COLS, max_row=MAX_ROWS + 21, values_only=True):
                rows.append(list(row))
            sheets.append(rows)
        return sheets
    except ImportProblem:
        raise
    except Exception as exc:        # openpyxl raises many kinds of error on damaged files
        raise ImportProblem("This file could not be read. Save it in Excel as “Excel Workbook (.xlsx)” "
                            "without a password and try again.") from exc


def read_paste(text):
    if "\t" not in text:
        raise ImportProblem("No columns found. Select the cells in Excel, copy them, and paste here.")
    try:
        return [list(r) for r in csv.reader(io.StringIO(text.replace("\r\n", "\n").replace("\r", "\n")), delimiter="\t")]
    except csv.Error as exc:
        raise ImportProblem("The pasted cells could not be read. Copy them from Excel again.") from exc


def _plain(value, f):
    """Excel cell value to what the form would have sent."""
    if isinstance(value, (datetime, date)) and f["type"] != "date":
        return value.strftime("%d-%m-%Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value


def infer_stage(model, v):
    """The office sheet has no stage column, so start from what the row already says."""
    s = model.stages
    if not s:
        return ""
    pick = (6 if v.get("overall_status") == "Completed" else 4 if v.get("report_status")
            else 3 if v.get("audit_progress") == "Audit Started" else 1 if v.get("po_number") else 0)
    return s[min(pick, len(s) - 1)]


def build_preview(con, model, sheets, pasted=False):
    """Check every row without saving anything."""
    rows, found = sheets[0], None
    for candidate in sheets:
        found = find_header(candidate, model)
        if found:
            rows = candidate
            break
    if found:
        head, cols, unknown = found
    else:
        order = [f["key"] for f in _sheet_order(model)]
        width = max((len(r) for r in rows), default=0)
        if pasted and width in (len(order), len(order) + 1):
            head, unknown = -1, []
            cols = {i + width - len(order): k for i, k in enumerate(order)}
        else:
            raise ImportProblem("The column headings were not found. Include the heading row (Sl No, Date & Month, "
                                "PO Number / Tender …) with the rows.")
    if len(rows) - head - 1 > MAX_ROWS:
        raise ImportProblem(f"More than {MAX_ROWS:,} rows. Split the sheet and import it in parts.")

    def mark(v):
        return json.dumps({k: x for k, x in v.items() if x and k in set(cols.values())}, sort_keys=True)

    existing = {mark(json.loads(r["data"])): r["id"] for r in con.execute("SELECT id,data FROM projects")}
    uniques = [f["key"] for f in model.fields if f.get("unique")]
    taken = {(k, v.casefold()): f"project {r['id']}" for r in con.execute("SELECT id,data FROM projects")
             for k, v in json.loads(r["data"]).items() if k in uniques}
    seen, out = {}, []
    for i, row in enumerate(rows[head + 1:], head + 2):
        raw = {k: _plain(row[c], model.by_key[k]) for c, k in cols.items() if c < len(row)}
        if not any(str(v).strip() for v in raw.values() if v is not None):
            continue
        values, errors = model.clean(raw)
        item = {"row": i, "values": {k: v for k, v in values.items() if v}, "notes": model.notes(values),
                "errors": [f"{model.label(k)}: {e}" for k, e in errors.items()], "status": "ok"}
        if errors:
            item["status"] = "bad"
        else:
            m = mark(values)
            dup = f"project {existing[m]}" if m in existing else seen.get(m)
            dup = dup or next((taken[(k, values[k].casefold())] for k in uniques
                               if values.get(k) and (k, values[k].casefold()) in taken), None)
            if dup:
                item["status"], item["errors"] = "duplicate", [f"Same as {dup}"]
            else:
                seen[m] = f"row {i}"
                taken |= {(k, values[k].casefold()): f"row {i}" for k in uniques if values.get(k)}
                item["stage"] = infer_stage(model, values)
        out.append(item)
    if not out:
        raise ImportProblem("There are no rows below the headings.")
    return {"rows": out, "unknown": unknown[:20], "columns": [model.label(k) for k in cols.values()]}


def heading_notes(model):
    """What the office sheet adds after each short heading, such as "(Version-wise Report Dates)"."""
    ws = openpyxl.load_workbook(model.template, read_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(max_row=20, max_col=MAX_COLS, values_only=True)]
    found = find_header(rows, model)
    notes = {}
    for col, key in (found[1] if found else {}).items():
        heading, label = " ".join(str(rows[found[0]][col]).split()), model.label(key)
        if heading.startswith(label):
            notes[key] = heading[len(label):].strip()
    return notes


def _sheet_order(model):
    """Fields in the order of the office sheet, for rows pasted without headings."""
    ws = openpyxl.load_workbook(model.template, read_only=True).worksheets[0]
    rows = [list(r) for r in ws.iter_rows(max_row=20, max_col=MAX_COLS, values_only=True)]
    _, cols, _ = find_header(rows, model)
    return [model.by_key[cols[c]] for c in sorted(cols)]
