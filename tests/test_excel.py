"""FR7 export and FR8 import, using made-up rows in the office's own template."""
import io
import json
import zipfile
from copy import copy
from datetime import datetime, timedelta

import openpyxl
import pytest
from conftest import text

from app.config import APP_DIR
from app.excel import find_header, norm

TEMPLATE = APP_DIR / "export_template.xlsx"
ROW = {"date month": datetime(2026, 8, 12), "po number tender": "PO/1/2026", "ambak audit number": "AUD001", "mirox project code": "X-1",
       "mirox project name": "ACME/WEB/HOME", "client name": "Acme Example Ltd", "auditee": "Acme Example Ltd",
       "type of audit": "WEB", "audit progress": "Audit Started", "auditor name version wise": "Version 5 - Asha\nVersion 6- Asha",
       "auditing period": "Version 5  - 14-07-2026 to 21-07-2026\nVersion 6 - 21-09-2026 to- 24-10-2026", "overall status": "Ongoing",
       "ambak platform status": "Not Included"}


def look(c):
    return [repr(x) for x in (c.font, c.fill, c.border, c.alignment, c.number_format)]


def office_file(*rows, header=None):
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb.active
    heads = {norm(c.value): c.column for c in ws[3]}
    for r, row in enumerate(rows, 4):
        for k, v in row.items():
            ws.cell(r, heads[norm(k)] if norm(k) in heads else heads[k]).value = v
    if header:
        ws.cell(3, 23).value = header
        ws.cell(4, 23).value = "extra"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def upload(b, content, name="tracker.xlsx"):
    return b.post("/import", {"file": (io.BytesIO(content), name)}, content_type="multipart/form-data")


def export(b, query=""):
    r = b.get("/export" + query)
    assert r.status_code == 200
    return openpyxl.load_workbook(io.BytesIO(r.data), rich_text=False)


def test_template_holds_no_office_data():
    ws = openpyxl.load_workbook(TEMPLATE).active
    assert all(c.value is None for row in ws.iter_rows(min_row=4) for c in row)
    assert sum(c.value is not None for c in ws[3]) == 22
    with zipfile.ZipFile(TEMPLATE) as z:
        assert b"lastModifiedBy" not in z.read("docProps/core.xml")


@pytest.mark.work
def test_import_then_export_gives_the_same_sheet(browser):
    m = browser("rita")
    r = upload(m, office_file(ROW, {**ROW, "ambak audit number": "AUD002", "overall status": "Completed"}))
    assert r.status_code == 302
    page = text(m.get(r.location))
    assert "<b>2</b> ready" in page and "Testing" in page and "Closed" in page
    m.post(r.location)
    ws, tpl = export(m).worksheets[0], openpyxl.load_workbook(TEMPLATE).worksheets[0]
    assert ws.title == tpl.title and ws.freeze_panes == tpl.freeze_panes and ws.sheet_view.zoomScale == tpl.sheet_view.zoomScale
    for col, dim in tpl.column_dimensions.items():
        assert ws.column_dimensions[col].width == dim.width
    for a, b in zip(ws[3], tpl[3], strict=True):
        assert a.value == b.value and look(a) == look(b)
    assert ws.row_dimensions[3].height == tpl.row_dimensions[3].height
    heads = {norm(c.value): c.column for c in ws[3]}
    for r in (4, 5):
        for c in range(1, 23):
            a, b = ws.cell(r, c), tpl.cell(4, c)
            assert look(a) == look(b)
        assert ws.cell(r, 1).value == r - 3
        assert ws.row_dimensions[r].height >= tpl.row_dimensions[4].height
        for k, v in ROW.items():
            if k not in ("ambak audit number", "overall status"):
                assert ws.cell(r, heads[k]).value == v, k


def test_second_import_skips_what_is_already_there(browser, con):
    m, f = browser("rita"), office_file(ROW, {"mirox project name": "NO NUMBER", "client name": "C"})
    for expected in (2, 2):
        r = upload(m, f)
        m.post(r.location)
        assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == expected
    assert "Same as project" in text(m.get(upload(m, f).location))


def test_bad_rows_are_reported_and_good_ones_added(browser, con):
    m = browser("rita")
    bad = [{**ROW, "ambak audit number": "A2", "client name": None}, {**ROW, "ambak audit number": "A3", "date month": "31-02-2026"},
           {**ROW, "ambak audit number": "A4", "overall status": "Perhaps"}, {**ROW}]
    r = upload(m, office_file(ROW, *bad))
    page = text(m.get(r.location))
    for t in ("Client Name: This is needed", "31-02-2026” is not a date", "Perhaps” is not one of", "Same as row 4", "<b>1</b> ready"):
        assert t in page
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0      # nothing before confirming
    token = m.token()
    assert m.post(r.location, token=token).status_code == 302
    assert m.post(r.location, token=token).status_code == 404       # a double click does not import twice
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 1


def test_paste_with_and_without_headings(browser, con):
    m = browser("rita")
    heads = [str(c.value) for c in openpyxl.load_workbook(TEMPLATE).active[3]]
    cells = ["1", "12-08-2026", "PO", "AUD9", "X-9", "ACME/PASTE", "Acme", "Acme", "Kochi", "", "WEB", "", "", "Audit Started",
             '"Version 1 - A\nVersion 2 - B"', "", "", "Ongoing", "", "", "", ""]
    r = m.post("/import", {"cells": "\t".join(cells)})
    m.post(r.location)
    assert "Version 1 - A\\nVersion 2 - B" in con.execute("SELECT data FROM projects").fetchone()[0]
    quoted = ['"' + h.replace('"', '""') + '"' for h in heads]
    r = m.post("/import", {"cells": "\t".join(quoted[4:7]) + "\r\nX-10\tACME/SECOND\tAcme\r\n"})
    m.post(r.location)
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 2
    for junk in ("just words", "a\tb\nc\td", ""):
        assert m.post("/import", {"cells": junk}).status_code == 400


def test_damaged_or_wrong_files_are_refused(browser):
    m = browser("rita")
    empty = io.BytesIO()
    openpyxl.Workbook().save(empty)
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", b"0" * (200 * 1024 * 1024))
    for content, name in ((b"not a zip", "a.xlsx"), (b"", "a.xlsx"), (b"x", "a.xls"), (b"x", "a.exe"), (empty.getvalue(), "a.xlsx"),
                          (bomb.getvalue(), "a.xlsx"), (office_file(ROW)[:3000], "a.xlsx")):
        assert upload(m, content, name).status_code == 400


def test_xml_entity_attack_is_refused(browser):
    src, out = zipfile.ZipFile(io.BytesIO(office_file(ROW))), io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for i in src.infolist():
            data = src.read(i)
            if i.filename == "xl/workbook.xml":
                body = data.split(b"?>", 1)[-1]
                data = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]>' + body
            z.writestr(i.filename, data)
    assert upload(browser("rita"), out.getvalue()).status_code == 400


def test_formulas_stay_text(browser, add):
    evil = '=HYPERLINK("http://evil.example","click")'
    add(project_name=evil, remarks="+1+1", client_name="@SUM(1)", auditee_name="-2+3")
    for q in ("", "?extra=1"):
        wb = export(browser("rita"), q)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    assert c.data_type != "f"
        assert any(c.value == evil and c.quotePrefix for c in wb.worksheets[0][4])


@pytest.mark.work
def test_export_follows_the_filter_and_adds_details(browser, add, uid):
    add(project_name="ONE", stage="Testing", testers=[uid["tara"]], due_date="2026-05-06")
    add(project_name="TWO")
    v = browser("rita")
    names = [r[5].value for r in export(v, "?q=one").worksheets[0].iter_rows(min_row=4, max_row=5)]
    assert names == ["ONE", None]
    ws = export(v, "?extra=1")["App details"]
    assert [c.value for c in ws[2]][:5] == [1, None, "ONE", "Testing", "Tara Test"] and datetime(2026, 5, 6) in [c.value for c in ws[2]]


def test_added_fields_export_after_the_office_columns_and_import_back(browser, add, con):
    browser("boss").post("/fields", {"label": "Invoice", "type": "text"})
    add(project_name="ONE", custom_1="INV-1")
    r = browser("rita").get("/export?extra=1")
    ws = openpyxl.load_workbook(io.BytesIO(r.data)).worksheets[0]
    assert ws.cell(3, 22).value == "Remarks" and ws.cell(3, 23).value == "Invoice" and ws.cell(4, 23).value == "INV-1"
    assert copy(ws.cell(3, 23).fill) == copy(ws.cell(3, 22).fill)
    m = browser("rita")
    page = text(m.get(upload(m, r.data).location))
    assert "Same as project" in page and "left out" not in page.split("<form")[1]


def test_unknown_columns_are_pointed_out(browser):
    m = browser("rita")
    assert "Billing code" in text(m.get(upload(m, office_file(ROW, header="Billing code")).location))


def test_all_office_columns_are_recognised(app):
    ws = openpyxl.load_workbook(TEMPLATE).active
    _, cols, unknown = find_header([[c.value for c in r] for r in ws.iter_rows(max_row=5)], app.config["MODEL"])
    assert len(cols) == 21 and not unknown      # all 22 except Sl No, which is numbered on export


def test_planned_is_read_as_the_sheets_not_started(browser, con):
    m = browser("rita")
    m.post(upload(m, office_file({**ROW, "audit progress": None}, {**ROW, "ambak audit number": "A2"})).location)
    r = m.post("/import", {"cells": "Mirox Project Name\tClient Name\tAudit Progress\nNEW/ONE\tC\tplanned\nNEW/TWO\tC\tStarted"})
    m.post(r.location)
    assert [x[0] for x in con.execute("SELECT json_extract(data,'$.audit_progress') FROM projects WHERE id>2 ORDER BY id")] == ["Not Started", "Audit Started"]


def test_export_colours_closed_scheduled_and_changed(browser, add):
    add(project_name="PLAIN", audit_progress="Audit Started")
    add(project_name="CLOSED", ambak_audit_number="1", ambak_status="Finalized")
    start = datetime.now() + timedelta(days=3)
    add(project_name="PLANNED", audit_progress="Not Started", auditing_period=f"Version 1 - {start:%d-%m-%Y}")
    changed = add(project_name="CHANGED", ambak_audit_number="2")
    browser("rita").post(f"/projects/{changed}/edit", {"version": "1", "audit_scope": "https://new.example.com"})
    ws, tpl = export(browser("rita"), "?extra=1").worksheets[0], openpyxl.load_workbook(TEMPLATE).active
    colours = [[ws.cell(r, c).fill.fgColor.rgb[-6:] if ws.cell(r, c).fill.fill_type else "" for c in (1, 6, 12, 22)] for r in range(4, 8)]
    assert colours == [["ECE2F8"] * 4, ["D3EDBF"] * 4, ["DCE8F8"] * 4, ["FFF9D6", "FFF9D6", "FFE27A", "FFF9D6"]]
    for r in range(4, 8):       # only the fill is new
        assert all([x for i, x in enumerate(look(ws.cell(r, c))) if i != 1] == [x for i, x in enumerate(look(tpl.cell(4, c))) if i != 1] for c in range(1, 23))


def test_plain_export_is_the_office_template_and_nothing_else(browser, add):
    """No colours, added fields or extra sheets, whatever the projects look like."""
    browser("boss").post("/fields", {"label": "Invoice", "type": "text"})
    add(project_name="CLOSED", ambak_audit_number="1", ambak_status="Finalized", custom_1="INV-1", remarks="one\ntwo")
    changed = add(project_name="CHANGED", ambak_audit_number="2")
    browser("mona").post(f"/projects/{changed}/edit", {"version": "1", "audit_scope": "https://new.example.com"})
    out, tpl = export(browser("rita")), openpyxl.load_workbook(TEMPLATE)
    rich = [openpyxl.load_workbook(f, rich_text=True).worksheets[0]["H3"].value for f in (TEMPLATE, io.BytesIO(browser("rita").get("/export").data))]
    assert len(rich[0]) == 2 and repr(rich[0]) == repr(rich[1])         # a heading that is bold only in its first line
    assert out.sheetnames == tpl.sheetnames
    a, b = out.worksheets[0], tpl.worksheets[0]
    assert a.max_column == b.max_column == 22
    for r in (1, 2, 3):
        assert a.row_dimensions[r].height == b.row_dimensions[r].height
        assert all(look(a.cell(r, c)) == look(b.cell(r, c)) and a.cell(r, c).value == b.cell(r, c).value for c in range(1, 23))
    assert all(look(a.cell(r, c)) == look(b.cell(4, c)) for r in (4, 5) for c in range(1, 23))
    assert {k: v.width for k, v in a.column_dimensions.items()} == {k: v.width for k, v in b.column_dimensions.items()}
    assert (a.freeze_panes, a.merged_cells.ranges, a.sheet_view.zoomScale, a.page_setup.orientation, a.page_margins.left) == \
        (b.freeze_panes, b.merged_cells.ranges, b.sheet_view.zoomScale, b.page_setup.orientation, b.page_margins.left)


def test_several_people_survive_export_and_import(browser, app, add, con):
    """They share one cell of the office template."""
    was = {"auditee_contact": "1. Asha Rao, IT Head, asha@example.com\n2. Ravi, Manager", "auditor_names": "Version 1 - Asha (Lead Auditor, 10-07-2026 to 12-07-2026), Ravi (Auditor)\nVersion 2 (First audit) - Tara",
           "project_name": "Not assigned"}
    add(**was)
    b = browser("rita")
    sheet = b.get("/export").data
    con.execute("UPDATE projects SET data=json_set(data,'$.client_name','Other')")     # or the import would say that it is there already
    r = upload(b, sheet)
    b.post(r.location)
    data = [json.loads(r[0]) for r in con.execute("SELECT data FROM projects ORDER BY id")]
    assert len(data) == 2 and {k: data[1][k] for k in was} == was


def test_stopped_projects_in_the_sheet(browser, add, con):
    """The words go in the sheet's own Overall Status and Remarks columns, and come back from there."""
    pid = add(project_name="STOP")
    browser("mona").post(f"/projects/{pid}/status", {"do": "revoke", "reason": "Client dropped it"})
    ws = export(browser("rita")).worksheets[0]
    heads = {norm(c.value): c.column for c in ws[3]}
    assert ws.cell(4, heads["overall status"]).value == "Revoked" and ws.cell(4, heads["remarks"]).value.endswith(": Client dropped it")
    colour = export(browser("rita"), "?extra=1").worksheets[0].cell(4, 2).fill.fgColor.rgb
    assert colour.endswith("DADDE1")


def test_import_understands_stopped_projects(browser, con):
    m = browser("mona")
    r = upload(m, office_file({**ROW, "overall status": "on hold", "remarks": "On Hold (01-07-2026): Budget"}, {**ROW, "ambak audit number": "AUD002", "overall status": "Dropped"}))
    m.post(r.location)
    kept = [json.loads(d[0]) for d in con.execute("SELECT data FROM projects ORDER BY id")]
    assert [d["overall_status"] for d in kept] == ["On Hold", "Revoked"] and kept[0]["remarks"] == "On Hold (01-07-2026): Budget"
    assert "<b>Budget</b>" in text(m.get("/projects/1")) and "No reason is given" in text(m.get("/projects/2"))
