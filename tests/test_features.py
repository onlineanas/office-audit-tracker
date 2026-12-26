"""FR1 to FR11, plus fields added in the app and error handling."""
import json
import re
from html import unescape
from datetime import date, timedelta

import openpyxl
import pytest
from conftest import PW, text

from app import create_app, dates, db, entry
from app.auth import roles
from app.config import APP_DIR, VERSION, ConfigError


# ---------- FR1 users ----------
def test_first_start_makes_one_time_admin_password(folder, browser, app):
    info = (folder / "FIRST-LOGIN.txt").read_text()
    pw = re.search("Password: (.+)", info)[1]
    b = browser()
    assert b.login("admin", pw).status_code == 302
    assert b.get("/projects").location == "/password"
    assert b.post("/password", {"old": pw, "new": "my-own-secret-9", "again": "my-own-secret-9"}).status_code == 302
    assert b.get("/projects").status_code == 200
    assert not (folder / "FIRST-LOGIN.txt").exists()


@pytest.mark.work
def test_admin_adds_resets_and_disables_a_user(browser, con):
    boss = browser("boss")
    page = text(boss.post("/users", {"username": "new.person", "full_name": "New Person", "role": "tester"}))
    pw = re.search(r"<code>(.+?)</code>", page)[1]
    n = browser()
    assert n.login("new.person", pw).status_code == 302
    assert n.get("/projects").location == "/password"
    uid = con.execute("SELECT id FROM users WHERE username='new.person'").fetchone()[0]
    page = text(boss.post(f"/users/{uid}/reset"))
    pw2 = re.search(r"<code>(.+?)</code>", page)[1]
    assert n.get("/password").location.startswith("/login")
    assert browser().login("new.person", pw).status_code == 401
    b2 = browser()
    assert b2.login("new.person", pw2).status_code == 302
    boss.post(f"/users/{uid}/save", {"full_name": "New Person", "role": "tester", "active": "0"})
    assert b2.get("/password").location.startswith("/login")
    assert browser().login("new.person", pw2).status_code == 401


def test_user_form_refuses_bad_input(browser, uid):
    boss = browser("boss")
    for data in ({"username": "a b", "full_name": "X", "role": "tester"}, {"username": "okname", "full_name": "", "role": "tester"},
                 {"username": "okname", "full_name": "X", "role": "root"}, {"username": "MONA", "full_name": "X", "role": "tester"}):
        assert boss.post("/users", data).status_code == 400


def test_last_admin_cannot_be_lost(browser, uid):
    boss = browser("boss")
    boss.post(f"/users/{uid['admin']}/save", {"full_name": "Administrator", "role": "admin", "active": "0"})
    assert boss.post(f"/users/{uid['boss']}/save", {"full_name": "B", "role": "viewer", "active": "1"}).status_code == 400
    assert boss.post(f"/users/{uid['boss']}/save", {"full_name": "B", "role": "admin", "active": "0"}).status_code == 400


# ---------- FR2 projects ----------
def test_add_and_edit(browser, add):
    pid = add(project_code="T-1", entry_date="2026-08-12", remarks="line one\r\nline two")
    page = text(browser("mona").get(f"/projects/{pid}"))
    assert "12 Aug 2026" in page and "line one\nline two" in page
    m = browser("mona")
    assert m.post(f"/projects/{pid}/edit", {"version": "1", "project_code": "T-2"}).status_code == 302
    page = text(m.get(f"/projects/{pid}"))
    assert "<del>T-1</del>" in page and "<ins>T-2</ins>" in page and "Acme Example Ltd" in page


@pytest.mark.parametrize("bad,msg", [
    ({"project_name": ""}, "This is needed"), ({"client_name": "   "}, "This is needed"),
    ({"entry_date": "31-02-2026"}, "is not a date"), ({"due_date": "soon"}, "is not a date"),
    ({"overall_status": "Maybe"}, "is not one of"), ({"stage": "Flying"}, "Choose a stage"),
    ({"project_name": "x" * 301}, "Too long"), ({"testers": "9999"}, "no longer available")])
@pytest.mark.work
def test_invalid_values_are_refused_and_typing_is_kept(browser, con, bad, msg):
    r = browser("mona").post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", "stage": "Proposal", "remarks": "keep me", **bad})
    assert r.status_code == 400 and msg in text(r) and "keep me" in text(r)
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0


def test_audit_number_is_unique(browser, add):
    pid = add(ambak_audit_number="AUD1")
    other = add(project_name="OTHER")
    r = browser("rita").post(f"/projects/{other}/edit", {"version": "1", "ambak_audit_number": "aud1"})
    assert r.status_code == 400 and f"Project {pid} already has this number" in text(r)
    assert browser("rita").post(f"/projects/{pid}/edit", {"version": "1", "ambak_audit_number": "AUD1", "remarks": "x"}).status_code == 302


def test_two_people_editing_different_fields_both_win(browser, add):
    pid = add(remarks="old", po_number="1")
    m, b = browser("mona"), browser("boss")
    assert m.post(f"/projects/{pid}/edit", {"version": "1", "remarks": "new", "po_number": "1"}).status_code == 302
    assert b.post(f"/projects/{pid}/edit", {"version": "1", "remarks": "old", "po_number": "2"}).status_code == 302
    page = text(m.get(f"/projects/{pid}"))
    assert "<dd><span>new</span>" in page and "<dd><span>2</span>" in page


def test_two_people_editing_the_same_field_are_told(browser, add, con):
    pid = add(remarks="old")
    browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "remarks": "mona's"})
    b = browser("boss")
    r = b.post(f"/projects/{pid}/edit", {"version": "1", "remarks": "boss's"})
    assert r.status_code == 409 and "mona&#39;s" in text(r) and "boss&#39;s" in text(r)
    assert "mona's" in con.execute("SELECT data FROM projects").fetchone()[0]
    v = re.search(r'name="version" value="(\d+)"', text(r))[1]
    assert b.post(f"/projects/{pid}/edit", {"version": v, "remarks": "boss's"}).status_code == 302


def test_audit_number_stays_unique_when_editing(browser, add):
    add(ambak_audit_number="AUD1")
    pid = add(ambak_audit_number="AUD2")
    r = browser("rita").post(f"/projects/{pid}/edit", {"version": "1", "ambak_audit_number": "AUD1", "remarks": "keep me"})
    assert r.status_code == 400 and "already has this number" in text(r) and "keep me" in text(r)


@pytest.mark.parametrize("value", ["தமிழ் മലയാളം हिन्दी", "O'Brien & Sons <Ltd>", "a" * 300, "  spaces around  ", "x\u200by"])
def test_unusual_but_valid_text_is_kept(browser, con, value):
    m = browser("mona")
    assert m.post("/projects/new", {"project_name": value, "client_name": "C", "audit_progress": "Audit Started", "stage": "Proposal"}).status_code == 302
    assert con.execute("SELECT json_extract(data,'$.project_name') FROM projects").fetchone()[0] == value.strip()
    assert m.get("/export").status_code == 200


@pytest.mark.work
def test_every_date_field_refuses_nonsense(browser, app):
    m = browser("mona")
    for f in (f for f in app.config["MODEL"].fields if f["type"] == "date"):
        for bad in ("2026-02-30", "00-00-0000", "1/1", "99999999", "2026-13-01", "1889-01-01", "<b>"):
            r = m.post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", "stage": "Proposal", f["key"]: bad})
            assert r.status_code == 400 and "is not a date" in text(r), (f["key"], bad)


# ---------- FR3 search ----------
@pytest.mark.work
def test_search_finds_only_matches(browser, add, uid):
    add(project_name="ALPHA/WEB", project_code="C-100", entry_date="2026-08-12")
    add(project_name="BETA/API", testers=[uid["tara"]], stage="Testing", remarks="100% done_now")
    v = browser("vik")

    def found(q):
        page = text(v.get("/projects?" + q))
        return ["ALPHA" in page, "BETA" in page]
    assert found("q=alpha") == [True, False]
    assert found("q=tara") == [False, True]
    assert found("q=12-08-2026") == [True, False]
    assert found("q=testing+beta") == [False, True]
    assert found("q=100%25") == [False, True]      # % and _ are ordinary characters
    assert found("q=done_") == [False, True]
    assert found("q=nothinglikethis") == [False, False]
    assert found("stage=Testing") == [False, True]
    assert found(f"tester={uid['tara']}") == [False, True]
    assert found("") == [True, True]


def test_every_sort_and_odd_parameters_work(browser, add, app):
    add()
    v = browser("vik")
    for key in ["id", "stage", "updated", "nonsense", *[f["key"] for f in app.config["MODEL"].fields]]:
        for d in ("asc", "desc", "x"):
            assert v.get(f"/projects?sort={key}&dir={d}").status_code == 200
    for q in ("page=0", "page=-4", "page=abc", "page=99999999999999999999", "tester=abc", "tester=99999999999999999999999", "stage=zz", "view=zz", "cols=all"):
        assert v.get("/projects?" + q).status_code == 200


def test_list_form_and_project_page_follow_the_excel_sheet(browser, add):
    """Every office column, in the sheet's order and wording, also when it is empty."""
    ws = openpyxl.load_workbook(APP_DIR / "export_template.xlsx").active
    office = [" ".join(str(c.value).split()) for c in ws[3]]
    assert len(office) == 22

    def shown(html, pattern):
        return [" ".join(unescape(re.sub("<.*?>", "", h)).replace(" needed", "").replace("↑", "").split()) for h in re.findall(pattern, html, re.S)]
    m = browser("mona")
    assert shown(text(m.get("/projects?cols=excel")), r"<th scope=\"col\".*?</th>")[:22] == office      # even with no projects
    pid = add()
    assert shown(text(m.get("/projects")), r"<th scope=\"col\".*?</th>")[:22] == office
    page = text(m.get(f"/projects/{pid}"))
    assert shown(page, r"<dt>(.*?)</dt>") == office
    form = r"<label for=.*?</label>|<span class=\"label\".*?</span>"
    assert shown(text(m.get(f"/projects/{pid}/edit")), form)[:22] == office
    # what CERT issues later is not asked for when a project is added
    assert shown(text(m.get("/projects/new")), form) == [h for h in office if not re.match("Sl No|AMBAK|Certificate|Report|Overall", h)]


def test_a_project_cannot_be_closed_without_its_number(browser, add):
    pid = add()
    assert "Enter the AMBAK number before closing" in text(browser("rita").post(f"/projects/{pid}/edit", {"version": "1", "ambak_status": "Finalized"}))


def test_short_list_is_remembered(browser, add):
    add()
    m = browser("mona")
    assert "Certificate Status" not in text(m.get("/projects?cols=short"))
    assert "Certificate Status" not in text(m.get("/projects"))
    assert "Certificate Status" in text(m.get("/projects?cols=excel")) and "Certificate Status" in text(m.get("/projects"))


# ---------- FR4 history ----------
def test_history_names_who_added_and_changed(browser, add, con):
    pid = add(remarks="a")
    browser("boss").post(f"/projects/{pid}/edit", {"version": "1", "remarks": "b"})
    rows = [dict(r) for r in con.execute("SELECT * FROM changes WHERE project_id=? ORDER BY id", (pid,))]
    assert (rows[0]["user_name"], rows[0]["action"]) == ("Mona Test", "added")
    assert (rows[1]["user_name"], rows[1]["field"], rows[1]["old"], rows[1]["new"]) == ("Boss Test", "remarks", "a", "b")
    assert rows[1]["at"]


def test_saving_without_changes_leaves_no_history(browser, add, con):
    pid = add(remarks="a")
    browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "remarks": "a"})
    assert con.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == 1


# ---------- FR5 and FR10 highlights ----------
def test_unseen_changes_are_highlighted_per_user(browser, add):
    v, m = browser("vik"), browser("mona")
    pid = add(remarks="a")
    assert ' unread"' in text(v.get("/projects")) and ' unread"' not in text(m.get("/projects"))
    v.get(f"/projects/{pid}")
    assert ' unread"' not in text(v.get("/projects"))
    m.post(f"/projects/{pid}/edit", {"version": "1", "remarks": "b"})
    assert "ACME" in text(v.get("/projects?view=new"))
    page = text(v.get(f"/projects/{pid}"))
    assert 'class="long fresh"' in page and "New</span>" in page
    assert "ACME" not in text(v.get("/projects?view=new"))
    m.post(f"/projects/{pid}/edit", {"version": "2", "remarks": "c"})
    v.post("/projects/seen")
    assert ' unread"' not in text(v.get("/projects"))


def test_recent_changes_are_marked(browser, add):
    add()
    assert 'class="when recent"' in text(browser("vik").get("/projects"))


# ---------- FR6 calendar ----------
@pytest.mark.work
def test_calendar_puts_dates_on_the_right_day(browser, add):
    pid = add(ambak_audit_number="A1", work_order_date="2026-03-05", due_date="2026-03-20", auditing_period="Version 2 - 10-03-2026 to- 12-03-2026",
              report_status="Version 2 - 15-03-2026")
    page = text(browser("vik").get("/calendar?month=2026-03"))
    for day, label in (("05", "Work Order"), ("20", "Due"), ("10", "V2 audit starts"), ("12", "V2 audit ends"), ("15", "V2 report")):
        cell = page.split(f'datetime="2026-03-{day}"')[1].split("</td>")[0]
        assert label in cell and f"/projects/{pid}" in cell
    assert "ACME" not in text(browser("vik").get("/calendar?month=2026-05"))
    for bad in ("2026-13", "0000-00", "9999-12", "x"):
        assert browser("vik").get(f"/calendar?month={bad}").status_code == 200


def test_dates_are_day_first():
    p = dates.parse_date
    assert p("12-08-2026") == p("12/08/26") == p("2026-08-12") == p("12 Aug 2026") == p("2026-08-12 00:00:00") == date(2026, 8, 12)
    assert p("31-02-2026") is p("13-13-2026") is p("hello") is p("") is None
    events, problems = dates.version_events("Version 1 - 18-11-2026", "report")
    assert events == [("2026-11-18", "v1 report")] and not problems
    assert dates.version_events("V1 - 20-01-2026 to 10-01-2026\nv2 - 31-02-2026", "period")[1] == \
        ["line 1 ends before it starts", "line 2 has a date that does not exist"]


# ---------- roles and workflow ----------
@pytest.mark.work
@pytest.mark.usefixtures("old_dates")
def test_tester_updates_only_own_projects_and_fields(browser, add, uid):
    mine, other = add(testers=[uid["tara"]]), add(testers=[uid["theo"]])
    t = browser("tara")
    assert t.post(f"/projects/{mine}/edit", {"version": "1", "report_status": "Version 1 - 01-02-2026", "remarks": "ok"}).status_code == 302
    assert t.post(f"/projects/{mine}/stage", {"stage": "Report"}).status_code == 302
    assert t.post(f"/projects/{mine}/edit", {"version": "3", "client_name": "Hacked"}).status_code == 403
    assert t.post(f"/projects/{mine}/edit", {"version": "3", "testers": str(uid["tara"])}).status_code == 403
    assert t.get(f"/projects/{other}").status_code == 200
    assert t.get(f"/projects/{other}/edit").status_code == 403
    assert t.post(f"/projects/{other}/edit", {"version": "1", "remarks": "x"}).status_code == 403
    assert t.post(f"/projects/{other}/stage", {"stage": "Closed"}).status_code == 403


@pytest.mark.work
def test_disabled_tester_stays_on_the_project_when_it_is_edited(browser, add, uid, con):
    pid = add(testers=[uid["tara"]])
    browser("boss").post(f"/users/{uid['tara']}/save", {"full_name": "Tara Test", "role": "tester", "active": "0"})
    browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "testers_shown": "1", "remarks": "x"})
    assert con.execute("SELECT user_id FROM project_testers").fetchone()[0] == uid["tara"]


@pytest.mark.work
def test_two_testers_with_the_same_name(browser, add, uid, con):
    """Found on the office PC: a swap between namesakes was lost."""
    con.execute("UPDATE users SET full_name='Same Name' WHERE username IN ('tara','theo')")
    pid = add(testers=[uid["tara"]])
    browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "testers_shown": "1", "testers": str(uid["theo"])})
    assert [r[0] for r in con.execute("SELECT user_id FROM project_testers")] == [uid["theo"]]


@pytest.mark.work
def test_full_names_are_unique(browser, uid):
    boss = browser("boss")
    r = boss.post("/users", {"username": "tara2", "full_name": "tara  TEST", "role": "tester"})
    assert r.status_code == 400 and "already called" in text(r)
    assert boss.post(f"/users/{uid['theo']}/save", {"full_name": "Tara Test", "role": "tester", "active": "1"}).status_code == 400


def test_shared_project_code_is_pointed_out(browser, add):
    first = add(project_code="C-1")
    pid = add(project_code="c-1")
    m = browser("mona")
    assert "is also used" not in text(m.get(f"/projects/{pid}"))
    m.post(f"/projects/{pid}/edit", {"version": "1", "project_code": "C-1"})
    assert f"also used by project {first}" in text(m.get(f"/projects/{pid}"))


# ---------- uploads to CERT ----------
def in_list(b, view):
    return "ACME" in text(b.get(f"/projects?view={view}"))


def test_new_project_waits_for_its_ambak_number(browser, add, con):
    pid = add(ambak_status="Not Included")
    m, v = browser("rita"), browser("vik")
    assert in_list(v, "to_register") and not in_list(v, "to_update") and not in_list(v, "at_cert")
    assert m.post(f"/projects/{pid}/cert", {"version": "1", "number": " "}, follow=True).status_code == 200
    assert in_list(v, "to_register")
    m.post(f"/projects/{pid}/cert", {"version": "1", "number": "AUD9"})
    data = json.loads(con.execute("SELECT data FROM projects").fetchone()[0])
    assert (data["ambak_audit_number"], data["ambak_status"]) == ("AUD9", "Added")
    assert in_list(v, "at_cert") and not in_list(v, "to_register")
    assert "<ins>AUD9</ins>" in text(m.get(f"/projects/{pid}"))
    other = add(project_name="OTHER")
    assert f"Project {pid} already has this number" in text(m.post(f"/projects/{other}/cert", {"version": "1", "number": "aud9"}, follow=True))


def test_changes_stay_marked_until_uploaded_to_cert(browser, add, con):
    pid = add(ambak_audit_number="AUD1", auditor_names="Version 1 - Tara")
    m, v = browser("rita"), browser("vik")
    m.post(f"/projects/{pid}/edit", {"version": "1", "remarks": "internal note"})
    assert in_list(v, "at_cert")                                # remarks are not sent to CERT
    m.post(f"/projects/{pid}/edit", {"version": "2", "auditor_names": "Version 1 - Tara\nVersion 2 - Theo"})
    for _ in range(2):                                          # opening the project does not clear it
        assert '<td class="changed"><div class="pair"><span class="lines">Theo' in text(v.get(f"/projects/{pid}"))
        assert 'class="versions changed"' in text(v.get("/projects?view=to_update"))
    m.post(f"/projects/{pid}/edit", {"version": "3", "auditor_names": "Version 1 - Tara"})
    assert in_list(v, "at_cert")                                # put back as it was
    m.post(f"/projects/{pid}/edit", {"version": "4", "auditor_names": "Version 1 - Tara\nVersion 2 - Theo"})
    m.post(f"/projects/{pid}/edit", {"version": "5", "client_name": "Changed while uploading"})
    assert browser("mona").post(f"/projects/{pid}/cert", {"version": "6"}).status_code == 403       # HR cannot clear the mark
    page = text(v.get(f"/projects/{pid}")).split('class="was"')[1].split("</table>")[0]
    assert '<td data-head="At CERT">Acme Example Ltd</td><td data-head="Now" class="now"><div class="pair"><span><mark>Changed while uploading</mark></span>' in page       # old and new, before marking
    m.post(f"/projects/{pid}/cert", {"version": "5"})           # the page showed version 5
    assert json.loads(con.execute("SELECT to_upload FROM projects").fetchone()[0]) == ["client_name"]
    m.post(f"/projects/{pid}/cert", {"version": "7"})
    assert in_list(v, "at_cert") and "marked it as updated at CERT" in text(v.get(f"/projects/{pid}"))
    for bad in ("", "x", "-1", "9999999999"):
        assert m.post(f"/projects/{pid}/cert", {"version": bad}).status_code == 400


def test_the_auditor_reviews_corrects_and_marks(browser, add, con):
    pid = add(ambak_audit_number="AUD1", audit_scope="Old scope")
    m, r = browser("mona"), browser("rita")
    m.post(f"/projects/{pid}/edit", {"version": "1", "audit_scope": "Wrong scope", "client_name": "New client"})
    assert "Review changes" in text(r.get("/overview")) and "Review changes" in text(r.get("/projects?view=to_update"))

    def review(b):
        return text(b.get(f"/projects/{pid}")).split('class="was"')[1].split("</table>")[0]
    page = review(r)
    assert "Old scope" in page and "Wrong scope" in page and page.count("<b>Mona") == 2 and page.count("<time") == 2
    assert f'href="/projects/{pid}/edit#audit_scope"' in page
    assert 'id="audit_scope"' in text(r.get(f"/projects/{pid}/edit"))
    back = r.post(f"/projects/{pid}/edit", {"version": "2", "audit_scope": "Right scope"})
    assert back.headers["Location"].endswith(f"/projects/{pid}")            # the review again
    page = review(r).split("Correct Brief")[1].split("</tr>")[0]
    assert page.index("Old scope") < page.index("Right scope") < page.index("<b>Mona") < page.index("Wrong scope") < page.index("<b>Rita")
    assert "Mark as updated at CERT" not in text(m.get(f"/projects/{pid}"))
    r.post(f"/projects/{pid}/cert", {"version": "3"})
    assert in_list(r, "at_cert")
    assert [tuple(c) for c in con.execute("SELECT user_name, new FROM changes WHERE field='audit_scope' ORDER BY id")] == [("Mona Test", "Wrong scope"), ("Rita Test", "Right scope")]
    m.post(f"/projects/{pid}/edit", {"version": "4", "audit_scope": "Third scope"})
    page = review(r)
    assert "Right scope" in page and "Wrong scope" not in page and "Rita" not in page       # only what came after the last update


def test_only_the_changed_version_is_marked(browser, add):
    from app import entry
    old = "Version 1 - Asha\nVersion 2 - Ravi"
    pid = add(ambak_audit_number="AUD1", auditor_names=old)
    browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "auditor_names": old + "\nVersion 3 - Tara (Auditor)"})
    page = text(browser("rita").get(f"/projects/{pid}"))
    assert re.findall(r"<mark>(.*?)</mark>", page) == ["Version 3 - Tara (Auditor)"]
    assert page.count('<td class="changed">') == 1 and '<td class="changed"><div class="pair"><span class="lines">Tara' in page
    assert entry.changed_versions({"auditor_names": old}, {"auditor_names": "Version 1 - Asha"}) == {"auditor_names": set()}
    assert entry.changed_versions({"auditor_names": "free text"}, {"auditor_names": old}) == {"auditor_names": {1, 2}}
    assert entry.lines_with_changes("a\nb", "a") == [("a", True)] and entry.lines_with_changes("a", None) == [("", True)]


def test_the_newest_change_is_first_on_the_overview(browser, add, con):
    ids = [add(project_name=f"P{i}", ambak_audit_number=f"AUD{i}") for i in range(3)]
    m = browser("mona")
    for n, i in enumerate((1, 2, 0)):
        m.post(f"/projects/{ids[i]}/edit", {"version": "1", "client_name": "New"})
        con.execute("UPDATE projects SET updated_at=? WHERE id=?", (f"2026-01-0{n + 1}T00:00:00Z", ids[i]))
        con.commit()
    queue = text(browser("rita").get("/overview")).split('class="queue to_update"')[1].split("</section>")[0]
    assert re.findall(r">(P\d)<", queue) == ["P0", "P2", "P1"]


def test_a_change_made_while_registering_stays_marked(browser, add, con):
    pid = add()
    r = browser("rita")
    r.get(f"/projects/{pid}")                                                   # the auditor copies the details of version 1
    browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "client_name": "Newer"})
    r.post(f"/projects/{pid}/cert", {"version": "1", "number": "AUD1"})
    assert json.loads(con.execute("SELECT to_upload FROM projects").fetchone()[0]) == ["client_name"] and in_list(r, "to_update")


def test_the_certificate_and_a_closed_project_with_changes(browser, app, add, con):
    pid = add(ambak_audit_number="AUD1", ambak_status="Finalized")
    m, model = browser("mona"), app.config["MODEL"]
    m.post(f"/projects/{pid}/edit", {"version": "1", "certificate_number": "C-1", "certificate_status": "Issued"})
    assert stored(con, pid)["certificate_number"] == "C-1" and in_list(m, "closed") and not in_list(m, "to_update")
    m.post(f"/projects/{pid}/edit", {"version": "2", "client_name": "ACME 2"})
    assert in_list(m, "to_update") and not in_list(m, "closed")
    add(project_name="Q", client_name="D")
    counts = model.upload_counts(con, date.today())
    assert sum(counts[k] for k in ("to_register", "to_update", "at_cert", "closed")) == counts[""] == 2      # the tiles add up


def test_a_new_project_is_planned_or_started(browser, con):
    m = browser("mona")
    new = {"project_name": "P", "client_name": "C"}
    r = m.post("/projects/new", {**new, "audit_progress": ""})
    assert r.status_code == 400 and "planned or has started" in text(r) and m.post("/projects/new", new).status_code == 400
    r = m.post("/projects/new", {**new, "audit_progress": "Audit Started"}, follow=True)
    assert r.status_code == 200 and "start date is not filled in" in text(r)


def test_who_registers_is_told_so(browser, add):
    pid = add()
    mine, others = text(browser("rita").get(f"/projects/{pid}")), [text(browser(u).get(f"/projects/{pid}")) for u in ("mona", "vik")]
    assert "is given. Register it now, then enter the number CERT issues" in mine
    assert all("enter the number CERT issues" not in p and "The auditor registers it" in p for p in others)


def test_only_staff_who_manage_may_record_an_upload(browser, add, uid):
    pid = add(testers=[uid["tara"]])
    for name in ("tara", "vik"):
        assert browser(name).post(f"/projects/{pid}/cert", {"version": "1", "number": "X"}).status_code == 403
    assert "Save number" not in text(browser("tara").get(f"/projects/{pid}"))


def test_reverification_starts_the_next_version(browser, add, con):
    pid = add(ambak_audit_number="AUD1", auditor_names="Version 1 - Tara", auditing_period="Version 1 - 01-02-2026 to 05-02-2026")
    m = browser("mona")
    page = text(m.get(f"/projects/{pid}/edit?reverify=1"))
    assert re.findall(r'name="v_no" value="(\d+)"', page) == ["1", "2"] and '<option selected value="Not Started">' in page
    m.post(f"/projects/{pid}/edit", {"version": "1", "auditor_names": "Version 1 - Tara\r\nVersion 2 - Theo",
                                     "auditing_period": "Version 1 - 01-02-2026 to 05-02-2026\r\nVersion 2 - ", "report_status": "Version 2 - "})
    assert json.loads(con.execute("SELECT to_upload FROM projects").fetchone()[0]) == ["auditor_names"]


def test_imported_rows_with_a_number_are_already_at_cert(app, con):
    boss = con.execute("SELECT * FROM users WHERE username='boss'").fetchone()
    model = app.config["MODEL"]
    with db.tx(con):
        model.add(con, boss, {"project_name": "A", "ambak_audit_number": "1"}, "", action="imported")
        model.add(con, boss, {"project_name": "B"}, "", action="imported")
    assert model.upload_counts(con, date.today()) == {"": 2, "to_register": 1, "to_update": 0, "at_cert": 1, "closed": 0, "scheduled": 0, "ready": 0, "hold": 0, "revoked": 0, "register_now": 1}


def test_no_stages_or_deadline_tracking(browser, add):
    pid = add(testers=[])
    b = browser("boss")
    assert b.post(f"/projects/{pid}/stage", {"stage": "Testing"}).status_code == 403
    for url in ("/projects", "/projects?cols=short", f"/projects/{pid}", "/projects/new", "/calendar", "/fields"):
        assert not re.search(r"Stage|Proposal|Overdue|\bDue\b|\bdue\b(?!=)|in 7 days", text(b.get(url))), url


SOON, LATER, PAST = (date.today() + timedelta(days=3)), (date.today() + timedelta(days=9)), (date.today() - timedelta(days=2))


# ---------- dates in the past ----------
def new_project(**more):
    return {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", **more}


@pytest.mark.parametrize("name", ["mona", "rita", "boss"])
def test_a_new_project_takes_no_past_date(browser, app, name, con):
    b, today = browser(name), date.today()
    page = text(b.get("/projects/new"))
    assert page.count(f'min="{today}"') == page.count('type="date"') == 3
    b_admin = browser("boss")
    b_admin.post("/fields", {"label": "Order date", "type": "date"})
    for bad in ({"entry_date": str(PAST)}, {"custom_1": str(PAST)}, rows((1, "A", PAST, "", "")), rows((1, "A", PAST, today, "")),
                {"auditing_period": f"Version 1 - {PAST:%d-%m-%Y}"}, {"auditing_period": f"started on {PAST:%d-%m-%Y}"}, {"report_status": f"Version 1 - {PAST:%d-%m-%Y}"}):
        r = b.post("/projects/new", new_project(**bad))
        assert r.status_code == 400 and "in the past" in text(r), bad
    assert not con.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
    assert b.post("/projects/new", new_project(entry_date=str(today), **rows((1, "A", today, LATER, "")))).status_code == 302


def test_no_past_date_on_an_existing_project(browser, add, con):
    """The office rule: what is filled in now is today or later. What was saved before stays."""
    old = {"entry_date": str(PAST), "auditing_period": f"Version 1 - {PAST:%d-%m-%Y}", "auditor_names": f"Version 1 - A (Auditor, {PAST:%d-%m-%Y})", "report_status": ""}
    pid = add(ambak_audit_number="AUD1", audit_progress="Audit Started", **old)
    today, dmy = date.today(), "{:%d-%m-%Y}".format

    def save(name="mona", **v):
        version = con.execute("SELECT version FROM projects WHERE id=?", (pid,)).fetchone()[0]
        return browser(name).post(f"/projects/{pid}/edit", {"version": str(version), **v})
    kept = f"A (Auditor, {dmy(PAST)})"
    assert save(remarks="x", entry_date=str(PAST), **rows((1, kept, PAST, "", ""))).status_code == 302 and stored(con, pid)["auditor_names"] == old["auditor_names"]
    for name in ("mona", "rita", "boss"):
        for bad in ({"entry_date": str(PAST - timedelta(days=1))}, rows((1, kept, PAST, PAST, "")), rows((1, kept, PAST, "", PAST)), rows((1, kept, PAST, today, ""), (2, "B", PAST, "", "")),
                    rows((1, f"{kept}, B (Auditor, {dmy(today - timedelta(days=1))})", PAST, "", "")), rows((1, kept, PAST, "", ""), (2, f"B ({dmy(PAST)})", today, "", ""))):
            r = save(name, **bad)
            assert r.status_code == 400 and "in the past" in text(r), bad
    assert save(**rows((1, f"{kept}, B (Auditor, {dmy(today)} to {dmy(LATER)})", PAST, today, today))).status_code == 302


def test_an_auditors_own_time_goes_to_cert(browser, add, con):
    m, r, dmy = browser("mona"), browser("rita"), "{:%d-%m-%Y}".format
    pid = add(ambak_audit_number="AUD1", audit_progress="Audit Started", auditing_period=f"Version 1 - {SOON:%d-%m-%Y}", auditor_names="Version 1 - Asha (Auditor)")
    version = 1
    for who in ("Asha (Lead Auditor)", "Asha (Lead Auditor), Ravi (Auditor)", f"Asha (Lead Auditor), Ravi (Auditor, {dmy(SOON)} to {dmy(LATER)})"):
        assert not in_list(r, "to_update")
        assert m.post(f"/projects/{pid}/edit", {"version": str(version), **rows((1, who, SOON, "", ""))}).status_code == 302
        assert in_list(r, "to_update") and stored(con, pid)["auditor_names"] == f"Version 1 - {who}"
        r.post(f"/projects/{pid}/cert", {"version": str(version + 1)})
        version += 2
    assert entry.crew(who)[1] == ("Ravi", "Auditor", str(SOON), str(LATER))
    bad = m.post(f"/projects/{pid}/edit", {"version": str(version), **rows((1, f"Asha ({dmy(LATER)} to {dmy(SOON)})", SOON, "", ""))})
    assert bad.status_code == 400 and "end before they start" in text(bad)


def test_past_dates_after_a_project_exists(browser, app, add, con):
    """The milder rule, for an office that types report dates in later."""
    m, model = browser("mona"), app.config["MODEL"]
    model.no_past_dates = "new"
    pid = add(ambak_audit_number="AUD1", audit_progress="Audit Started", auditing_period=f"Version 1 - {PAST:%d-%m-%Y}", auditor_names="Version 1 - A")

    def save(**v):
        version = con.execute("SELECT version FROM projects WHERE id=?", (pid,)).fetchone()[0]
        return m.post(f"/projects/{pid}/edit", {"version": str(version), **v})
    assert save(**rows((1, "A", PAST, PAST, PAST))).status_code == 302                              # typed in later, as the office does
    r = save(**rows((1, "A", PAST, PAST, PAST), (2, "B", PAST, "", "")))
    assert r.status_code == 400 and "Version 2 has a date in the past" in text(r)
    assert save(**rows((1, "A", PAST, PAST, PAST), (2, "B", date.today(), "", ""))).status_code == 302
    before = PAST - timedelta(days=1)
    assert save(entry_date=str(PAST)).status_code == 302
    model.no_past_dates = "always"
    assert save(entry_date=str(before)).status_code == 400 and save(entry_date=str(PAST), remarks="same date").status_code == 302
    model.no_past_dates = "never"
    assert save(entry_date=str(before)).status_code == 302


# ---------- no project name, several people ----------
def test_a_project_without_a_name_goes_by_its_client(browser, con):
    r = browser("rita")
    none = {"project_name_shown": "1", "project_name_none": "1", "project_code_shown": "1", "project_code_none": "1"}
    assert r.post("/projects/new", new_project(project_name="", project_name_shown="1")).status_code == 400
    for client in ("Kochi Example", "Pune Example"):
        assert r.post("/projects/new", {**new_project(client_name=client, **none), **rows((1, "A", date.today(), "", ""))}).status_code == 302
    assert stored(con, 1)["project_name"] == stored(con, 2)["project_name"] == "Not assigned"
    page = text(r.get("/projects/1"))
    assert "<h1>Kochi Example</h1>" in page and "No project name" in page
    assert ">Kochi Example</a>" in text(r.get("/overview")) and "</b>Kochi Example</a>" in text(r.get("/calendar"))
    assert ">Pune Example</a>" in text(r.get("/projects?cols=short")) and "Not assigned</a>" in text(r.get("/projects?cols=excel"))
    assert 'name="project_name_none" value="1" data-none="project_name" checked' in text(r.get("/projects/1/edit"))


def contacts(*people):
    return {"auditee_contact_shown": "1", **{f"auditee_contact_{k}": [p[i] for p in people] for i, k in enumerate(("name", "role", "email"))}}


def test_several_representatives(browser, con):
    m = browser("mona")
    asha, ravi = ("Asha Rao", "IT Head", "asha@example.com"), ("Ravi", "Manager, Security", "")
    assert m.post("/projects/new", {**new_project(), **contacts(asha, ("", "", ""), ravi, ("Meera", "", ""))}).status_code == 302
    was = stored(con, 1)["auditee_contact"]
    assert was == "1. Asha Rao, IT Head, asha@example.com\n2. Ravi, Manager, Security\n3. Meera"
    assert entry.people(was) == [dict(zip(entry.CONTACT, p, strict=True)) for p in (asha, ravi, ("Meera", "", ""))]
    assert text(m.get("/projects/1/edit")).count('name="auditee_contact_name"') == 3
    m.post("/projects/1/edit", {"version": "1", **contacts(asha, ravi, ("Meera", "", ""))})
    assert stored(con, 1)["auditee_contact"] == was
    m.post("/projects/1/edit", {"version": "1", **contacts(ravi)})
    assert stored(con, 1)["auditee_contact"] == "Ravi, Manager, Security"
    r = m.post("/projects/1/edit", {"version": "2", **contacts(asha, ("", "Head", "h@example.com"))})
    assert r.status_code == 400 and "Write the name too" in text(r) and 'value="h@example.com"' in text(r) and 'value="Asha Rao"' in text(r)


@pytest.mark.parametrize("old,names", [
    ("", [""]), ("Asha", ["Asha"]), ("Asha, IT Head, a@example.com", ["Asha"]), ("Asha\nIT Head\na@example.com", ["Asha"]),
    ("Asha, Head, a@example.com, Ravi, b@example.com", ["Asha", "Ravi"]), ("Asha, Head\nRavi, Manager", ["Asha", "Ravi"]),
    ("Asha, a@example.com\nRavi, b@example.com\n", ["Asha", "Ravi"]), ("1) Asha\n2) Ravi", ["Asha", "Ravi"]),
    ("a@example.com, b@example.com", None), ("Asha a@example.com and Ravi", None), ("Asha <a@example.com>, x, y", None)])
def test_representatives_in_old_sheets(browser, add, con, old, names):
    got = entry.people(old)
    assert (got and [p["name"] for p in got]) == names
    pid = add(auditee_contact=old)
    was = stored(con, pid).get("auditee_contact")
    if got:         # saving the page as it is changes nothing
        browser("mona").post(f"/projects/{pid}/edit", {"version": "1", "remarks": "x", **contacts(*[tuple(p.values()) for p in got])})
        assert stored(con, pid).get("auditee_contact") == was


def test_auditors_with_roles_and_the_audit_type(browser, add, con):
    pid = add(auditor_names="Version 1 - Asha, Ravi\nVersion 2- Tara")
    m = browser("mona")

    def save(version, *versions):
        return m.post(f"/projects/{pid}/edit", {"version": str(version), "v_no": [str(v[0]) for v in versions], "v_auditors": [v[1] for v in versions], "v_kind": [v[2] for v in versions],
                                                "v_start": [""] * len(versions), "v_end": [""] * len(versions)})
    first, follow = entry.KINDS
    save(1, (1, "Asha, Ravi", first), (2, "Tara", follow))
    assert stored(con, pid)["auditor_names"] == "Version 1 - Asha, Ravi\nVersion 2- Tara"            # the usual type is not written
    save(1, (1, "Asha (Lead Auditor), Ravi (Auditor, web)", first), (2, "Tara", first), (3, "", follow))
    assert stored(con, pid)["auditor_names"] == "Version 1 - Asha (Lead Auditor), Ravi (Auditor, web)\nVersion 2 (First audit) - Tara"
    assert entry.crew("Asha (Lead Auditor), Ravi (Auditor, web), Tara") == [("Asha", "Lead Auditor", "", ""), ("Ravi", "Auditor, web", "", ""), ("Tara", "", "", "")]
    page = text(m.get(f"/projects/{pid}/edit"))
    assert page.count("<option selected>First audit</option>") == 2 and "Follow-up audit" in page
    assert "Asha (Lead Auditor)" in text(m.get(f"/projects/{pid}")) and '<option value="Ravi">' in page
    r = save(2, (1, "(Lead Auditor)", first))
    assert r.status_code == 400 and "Write the name of each auditor" in text(r)
    r = save(2, (1, "Asha", "Something else"))
    assert r.status_code == 400 and "Choose the audit type" in text(r)


# ---------- the entry boxes ----------
def stored(con, pid):
    return json.loads(con.execute("SELECT data FROM projects WHERE id=?", (pid,)).fetchone()[0])


def rows(*versions):
    """Form values for the version table: (number, auditors, start, end, report)."""
    return {f"v_{k}": [str(v[i]) for v in versions] for i, k in enumerate(("no", "auditors", "start", "end", "report"))}


def test_boxes_write_the_sheets_own_text(browser, app, con):
    m = browser("mona")
    app.config["MODEL"].no_past_dates = "never"
    r = m.post("/projects/new", {
        "project_name": "P", "client_name": "C", "audit_progress": "Audit Started",
        "audit_type_shown": "1", "audit_type": ["API", "WEB", "Others"], "audit_type_other": "Red team",
        "auditee_sector_shown": "1", "auditee_sector": "Public Sector", "auditee_sector_other": "not chosen",
        "auditee_contact_shown": "1", "auditee_contact_name": "Asha  Rao", "auditee_contact_role": "IT Head", "auditee_contact_email": "asha@example.com",
        **rows((1, "Tara, Theo", "2026-02-01", "2026-02-05", "2026-02-09"), (2, "Theo", "2026-03-01", "", ""), (3, "", "", "", ""))})
    assert r.status_code == 302, text(r)
    d = stored(con, 1)
    assert (d["audit_type"], d["auditee_sector"], d["auditee_contact"]) == ("WEB / API / Others: Red team", "Public Sector", "Asha Rao, IT Head, asha@example.com")
    assert d["auditor_names"] == "Version 1 - Tara, Theo\nVersion 2 - Theo"
    assert d["auditing_period"] == "Version 1 - 01-02-2026 to 05-02-2026\nVersion 2 - 01-03-2026"
    assert d["report_status"] == "Version 1 - 09-02-2026"
    page = text(m.get("/projects/1/edit"))
    for shown in ('value="Tara, Theo"', 'value="2026-02-05"', 'value="Red team"', 'value="asha@example.com"', 'value="IT Head"'):
        assert shown in page


def test_saving_the_boxes_unchanged_keeps_the_sheets_spelling(browser, add, con):
    pid = add(auditor_names="Version 5 - Asha\nVersion 6- Asha", auditing_period="Version 5  - 14-07-2026 to 21-07-2026\nVersion 3 - 21-09-2026 to- 24-10-2026",
              audit_type="Web/API", auditee_contact="Asha Rao,IT Head, asha@example.com")
    before = stored(con, pid)
    page = text(browser("mona").get(f"/projects/{pid}/edit"))
    assert re.findall(r'name="v_no" value="(\d+)"', page) == ["3", "5", "6"]
    browser("mona").post(f"/projects/{pid}/edit", {
        "version": "1", "audit_type_shown": "1", "audit_type": ["WEB", "API"], "auditee_contact_shown": "1", "auditee_contact_name": "Asha Rao",
        "auditee_contact_role": "IT Head", "auditee_contact_email": "asha@example.com",
        **rows((3, "", "2026-09-21", "2026-10-24", ""), (5, "Asha", "2026-07-14", "2026-07-21", ""), (6, "Asha", "", "", ""))})
    assert stored(con, pid) == before and con.execute("SELECT version FROM projects").fetchone()[0] == 1


@pytest.mark.parametrize("values,box", [({"auditor_names": "Asha did both"}, 'name="auditor_names"'), ({"auditing_period": "Version 1 - 31-02-2026"}, 'name="auditing_period"'),
                                        ({"auditee_contact": "A, a@example.com and also B"}, 'name="auditee_contact"')])
def test_text_that_does_not_fit_the_boxes_stays_editable(browser, add, values, box):
    pid = add(**values)
    assert box in text(browser("mona").get(f"/projects/{pid}/edit"))


@pytest.mark.parametrize("bad,msg", [
    ({"audit_type_shown": "1", "audit_type": "Others", "audit_type_other": " "}, "Write what the other one is"),
    ({"auditee_contact_shown": "1", "auditee_contact_name": "A", "auditee_contact_role": "", "auditee_contact_email": "a@b"}, "is not an email address"),
    ({"auditee_contact_shown": "1", "auditee_contact_name": "", "auditee_contact_role": "Head", "auditee_contact_email": ""}, "Write the name too"),
    (rows((1, "A", "2026-02-05", "2026-02-01", "")), "Version 1 ends before it starts"), (rows((1, "A", "", "2026-02-01", "")), "Version 1 needs a start date"),
    (rows((1, "A", "", "", ""), (1, "B", "", "", "")), "Version 1 is there twice"), (rows(("x", "A", "", "", "")), "needs a number"),
    (rows((1, "A", "2026-02-31", "", "")), "a date that does not exist")])
def test_mistakes_in_the_boxes_are_explained(browser, con, bad, msg):
    r = browser("mona").post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", "remarks": "keep me", **bad})
    assert r.status_code == 400 and msg in text(r) and "keep me" in text(r)
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0


def test_planned_audit_needs_a_start_date_from_today_on(browser, con):
    m = browser("mona")

    def save(url, **v):
        return m.post(url, {"project_name": "P", "client_name": "C", "audit_progress": "Not Started", **v})
    assert "needs the expected start date" in text(save("/projects/new"))
    assert "in the past" in text(save("/projects/new", **rows((1, "A", PAST, "", ""))))
    assert save("/projects/new", **rows((1, "A", date.today(), LATER, ""))).status_code == 302
    assert save("/projects/new", **rows((1, "A", SOON, "", ""))).status_code == 302
    # a planned date that has passed since does not stop other changes
    con.execute("UPDATE projects SET data=json_set(data,'$.auditing_period',?) WHERE id=1", (f"Version 1 - {PAST:%d-%m-%Y}",))
    assert save("/projects/1/edit", version="1", remarks="x", **rows((1, "A", PAST, "", ""))).status_code == 302
    assert "in the past" in text(save("/projects/1/edit", version="2", **rows((1, "A", PAST - timedelta(days=1), "", ""))))
    assert "expected start date of version 2" in text(save("/projects/1/edit", version="2", **rows((1, "A", PAST, "", ""), (2, "B", "", "", ""))))


def test_registration_list_follows_the_start_date(browser, add):
    names = {"TODAY": date.today(), "LATER": LATER, "PASSED": None}
    for n, d in names.items():
        add(project_name=n, audit_progress="Not Started" if d else "Audit Started", auditing_period=f"Version 1 - {d or PAST:%d-%m-%Y}")
    v = browser("vik")
    ready, planned = text(v.get("/projects?view=register_now")), text(v.get("/projects?view=scheduled"))
    assert "TODAY" in ready and "PASSED" in ready and "LATER" not in ready and ready.index("PASSED") < ready.index("TODAY")
    assert "TODAY" in planned and "LATER" in planned and "PASSED" not in planned and 'class="scheduled' in planned
    assert "Register with CERT" in text(v.get(f"/calendar?month={LATER:%Y-%m}"))


def test_closing_a_project(browser, add, con):
    pid = add(audit_progress="Audit Started")
    m, v = browser("rita"), browser("vik")
    assert "AMBAK number before closing" in text(m.post(f"/projects/{pid}/cert", {"version": "1", "do": "close"}, follow=True))
    m.post(f"/projects/{pid}/cert", {"version": "1", "number": "AUD1"})
    m.post(f"/projects/{pid}/edit", {"version": "2", "audit_scope": "https://new.example.com"})
    assert "have to be updated at CERT first" in text(m.post(f"/projects/{pid}/cert", {"version": "3", "do": "close"}, follow=True))
    m.post(f"/projects/{pid}/cert", {"version": "3"})
    assert v.post(f"/projects/{pid}/cert", {"version": "4", "do": "close"}).status_code == 403
    m.post(f"/projects/{pid}/cert", {"version": "4", "do": "close", "certificate_number": "CERT-9"})
    d = stored(con, pid)
    assert (d["ambak_status"], d["overall_status"], d["certificate_status"], d["certificate_number"]) == ("Finalized", "Completed", "Issued", "CERT-9")
    page = text(v.get("/projects?view=closed"))
    assert "ACME" in page and 'class="closed' in page and not in_list(v, "at_cert")
    assert 'id="add-version"' not in text(m.get(f"/projects/{pid}/edit"))
    # a later re-verification opens it again with the same number
    assert 'name="reopen"' in text(m.get(f"/projects/{pid}/edit?reverify=1"))


def test_managers_do_not_enter_the_ambak_number(browser, add, con):
    pid = add()
    m, r = browser("mona"), browser("rita")
    page = text(m.get(f"/projects/{pid}"))
    assert "To register with CERT" in page and "Save number" not in page and "Save number" in text(r.get(f"/projects/{pid}"))
    assert 'name="ambak_audit_number"' not in text(m.get("/projects/new")) and 'name="ambak_audit_number"' in text(r.get(f"/projects/{pid}/edit"))
    assert m.post(f"/projects/{pid}/cert", {"version": "1", "number": "X"}).status_code == 403
    assert m.post(f"/projects/{pid}/edit", {"version": "1", "ambak_audit_number": "X"}).status_code == 403
    assert m.post(f"/projects/{pid}/edit", {"version": "1", "ambak_status": "Finalized"}).status_code == 403     # would clear the marks
    assert m.post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", "ambak_audit_number": "X"}).status_code == 400
    page = m.post("/import", {"cells": "Mirox Project Name\tClient Name\tAMBAK Audit Number\nA\tB\tX9"}).location
    assert "You cannot bring in AMBAK Audit Number" in text(m.get(page))
    m.post(page)
    assert "X9" not in "".join(x[0] for x in con.execute("SELECT data FROM projects")) and con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 2
    assert r.post(f"/projects/{pid}/cert", {"version": "1", "number": "X"}).status_code == 302
    assert stored(con, pid)["ambak_audit_number"] == "X"
    assert r.get("/users").status_code == r.get("/activity").status_code == 403


def test_a_new_project_is_not_asked_for_what_cert_issues(browser, con):
    for name in ("mona", "rita", "boss"):
        b = browser(name)
        page = text(b.get("/projects/new"))
        assert not re.search(r'name="(ambak_audit_number|ambak_status|certificate_number|certificate_status)"', page)
        for key in ("ambak_audit_number", "ambak_status", "certificate_number", "certificate_status"):
            assert b.post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", key: "Added"}).status_code == 400
    assert browser("mona").post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started"}).status_code == 302
    assert stored(con, 1)["ambak_status"] == "Not Included"


def test_managers_may_register_when_the_office_wants_that(browser, app, add, con):
    app.config["MODEL"].managers_register = True
    pid = add()
    browser("mona").post(f"/projects/{pid}/cert", {"version": "1", "number": "X"})
    assert stored(con, pid)["ambak_audit_number"] == "X"


@pytest.mark.usefixtures("old_dates")
def test_finished_projects_are_closed_with_their_final_scope(browser, add, con):
    pid = add(ambak_audit_number="AUD1", audit_scope="https://old.example.com", audit_progress="Audit Started", overall_status="Ongoing")
    m, r, v = browser("mona"), browser("rita"), browser("vik")
    assert "ready to close" in text(m.get(f"/projects/{pid}")) and "Close project" not in text(m.get(f"/projects/{pid}"))
    assert v.post(f"/projects/{pid}/cert", {"version": "1", "do": "finish"}).status_code == 403
    m.post(f"/projects/{pid}/cert", {"version": "1", "do": "finish"})
    assert in_list(v, "ready") and in_list(v, "at_cert") and not in_list(v, "to_update")
    assert "Ready to close" in text(r.get(f"/projects/{pid}"))
    r.post(f"/projects/{pid}/cert", {"version": "2", "do": "close", "audit_scope": "https://final.example.com"})
    d = stored(con, pid)
    assert d["ambak_status"] == "Finalized" and d["audit_scope"] == "https://final.example.com" and not in_list(v, "ready")
    page = text(v.get(f"/projects/{pid}"))
    assert "<del>https://old.example.com</del>" in page
    # a manager starts a re-verification: it is open again, with the same number, and CERT has to be told
    page = text(m.get(f"/projects/{pid}/edit?reverify=1"))
    assert 'name="reopen"' in page
    m.post(f"/projects/{pid}/edit", {"version": "3", "reopen": "1", "audit_progress": "Not Started", "overall_status": "Ongoing",
                                     **rows((1, "A", PAST, "", ""), (2, "B", SOON, "", ""))})
    d = stored(con, pid)
    assert (d["ambak_status"], d["ambak_audit_number"]) == ("Added", "AUD1") and in_list(v, "to_update")
    assert "Re-verification version 2: pending update to CERT" in text(v.get(f"/projects/{pid}"))
    r.post(f"/projects/{pid}/cert", {"version": "4"})
    assert "Version 2 ongoing at CERT" in text(v.get(f"/projects/{pid}"))


def test_po_number_and_project_code_can_be_marked_not_assigned(browser, add, con):
    r = browser("rita")
    for name in ("P1", "P2"):
        got = r.post("/projects/new", {"project_name": name, "client_name": "C", "audit_progress": "Audit Started", "po_number_shown": "1", "po_number_none": "1", "po_number": "typed",
                                       "project_code_shown": "1", "project_code_none": "1"})
        assert got.status_code == 302 and "also used" not in text(r.get(got.location))
    assert [(d["po_number"], d["project_code"]) for d in (stored(con, 1), stored(con, 2))] == [("Not assigned", "Not assigned")] * 2
    assert 'data-none="po_number" checked' in text(r.get("/projects/1/edit"))
    r.post("/projects/1/edit", {"version": "1", "po_number_shown": "1", "po_number": "PO-7"})
    assert stored(con, 1)["po_number"] == "PO-7" and stored(con, 1)["project_code"] == "Not assigned"
    page = r.post("/import", {"cells": "Mirox Project Name\tClient Name\tMirox Project Code\nP3\tC\tNOT ASSIGNED"}).location
    r.post(page)
    assert stored(con, 3)["project_code"] == "Not assigned"


def test_overview_shows_each_person_what_is_waiting(browser, add):
    add(project_name="NEWONE", audit_progress="Audit Started")
    add(project_name="LATERONE", audit_progress="Not Started", auditing_period=f"Version 1 - {LATER:%d-%m-%Y}")
    changed = add(project_name="CHANGEDONE", ambak_audit_number="A1")
    add(project_name="DONEONE", ambak_audit_number="A2", overall_status="Completed")
    browser("mona").post(f"/projects/{changed}/edit", {"version": "1", "client_name": "New"})

    def queues(name):
        b = browser(name)
        assert b.get("/").location == "/overview"
        page = text(b.get("/overview"))
        return {k: re.findall(r'class="row"[^>]*>(\w+)', part.split("</section>")[0]) for k, part in re.findall(r'class="queue (\w+)">(.*?)</section>', page, re.S)}
    work = {"register_now": ["NEWONE"], "to_update": ["CHANGEDONE"], "ready": ["DONEONE"]}
    assert queues("rita") == queues("boss") == work
    assert queues("mona") == queues("vik") == {"to_register": ["NEWONE", "LATERONE"], "to_update": ["CHANGEDONE"], "scheduled": ["LATERONE"]}
    assert "Add a project" in text(browser("mona").get("/overview")) and "Add project" not in text(browser("vik").get("/overview"))
    # after one is done the next one is offered
    after = browser("rita").post("/projects/1/cert", {"version": "1", "number": "A3"}, follow=True)
    assert "Next to update at CERT" in text(after) and "CHANGEDONE" in text(after)


def test_whole_row_is_marked_until_cert_is_up_to_date(browser, add, con):
    later, today_ = f"Version 1 - {LATER:%d-%m-%Y}", f"Version 1 - {date.today():%d-%m-%Y}"
    ids = {"wait": add(audit_progress="Not Started", auditing_period=later), "due": add(audit_progress="Not Started", auditing_period=today_),
           "open": add(ambak_audit_number="A1", audit_progress="Audit Started"), "planned": add(ambak_audit_number="A2", audit_progress="Not Started", auditing_period=later),
           "closed": add(ambak_audit_number="A3", ambak_status="Finalized")}
    v, m, r = browser("vik"), browser("mona"), browser("rita")

    def colours():
        for url in ("/projects", "/projects?cols=short"):
            page = text(v.get(url))
            got = {k: re.search(rf'<tr class="(\w*)[^>]*>\s*<td class="num">{i}</td>', page)[1] for k, i in ids.items()}
        return got
    assert colours() == {"wait": "scheduled", "due": "new", "open": "", "planned": "scheduled", "closed": "closed"}
    for k in ("open", "planned", "closed"):         # a change shows over blue and green too
        m.post(f"/projects/{ids[k]}/edit", {"version": "1", "client_name": "New"})
        for b in (m, r):
            b.get(f"/projects/{ids[k]}")
    assert colours() == {"wait": "scheduled", "due": "new", "open": "pending", "planned": "pending", "closed": "pending"}
    for k in ("open", "planned", "closed"):
        assert "Mark as updated at CERT" in text(r.get(f"/projects/{ids[k]}")) and "Mark as updated at CERT" not in text(m.get(f"/projects/{ids[k]}"))
        r.post(f"/projects/{ids[k]}/cert", {"version": "2"})
    assert colours() == {"wait": "scheduled", "due": "new", "open": "", "planned": "scheduled", "closed": "closed"}


@pytest.mark.work
@pytest.mark.usefixtures("old_dates")
def test_tester_fills_in_report_dates_only(browser, add, uid, con):
    pid = add(testers=[uid["tara"]], auditor_names="Version 1 - Tara", auditing_period="Version 1 - 01-02-2026")
    t = browser("tara")
    page = text(t.get(f"/projects/{pid}/edit"))
    assert 'name="v_report"' in page and 'name="v_auditors"' not in page and 'name="v_start"' not in page
    assert t.post(f"/projects/{pid}/edit", {"version": "1", "v_no": "1", "v_report": "2026-02-09"}).status_code == 302
    assert stored(con, pid)["report_status"] == "Version 1 - 09-02-2026"
    assert t.post(f"/projects/{pid}/edit", {"version": "2", "v_no": "1", "v_auditors": "Hacked"}).status_code == 403
    assert t.post(f"/projects/{pid}/edit", {"version": "2", "audit_type_shown": "1", "audit_type": "WEB"}).status_code == 403


def test_no_work_assignment(browser, add, con, uid):
    """Staff work is tracked elsewhere: no testers to pick, filter or give rights to."""
    pid = add(testers=[uid["tara"]])
    assert con.execute("SELECT COUNT(*) FROM project_testers").fetchone()[0] == 0
    b = browser("boss")
    for url in ("/projects", "/projects?cols=short", f"/projects/{pid}", "/projects/new", "/calendar", "/fields", "/users"):
        page = text(b.get(url))
        assert not re.search(r"[Aa]ssigned|Any tester|name=\"testers?\"", page.replace("Not assigned", "")), url
    assert 'value="tester"' not in text(b.get("/users")).split("<table")[0]
    assert b.post("/users", {"username": "newt", "full_name": "New T", "role": "tester"}).status_code == 400
    con.execute("INSERT INTO project_testers VALUES(?,?)", (pid, uid["tara"]))       # left from an older version
    assert browser("tara").post(f"/projects/{pid}/edit", {"version": "1", "remarks": "x"}).status_code == 403
    assert browser("tara").get(f"/projects/{pid}").status_code == 200


def test_search_looks_in_every_field(browser, app, con):
    values = {f["key"]: f"needle{i}" for i, f in enumerate(app.config["MODEL"].base) if f["type"] not in ("date", "choice")}
    values |= {"audit_progress": "Audit Started", "overall_status": "Ongoing", "ambak_status": "Added", "entry_date": "2026-08-12"}
    boss = con.execute("SELECT * FROM users WHERE username='boss'").fetchone()
    with db.tx(con):
        app.config["MODEL"].add(con, boss, values, "")
    v = browser("vik")
    for word in [*values.values(), "12-08-2026", "12 Aug 2026", "NEEDLE4 needle5"]:
        assert "<th scope=\"row\">" in text(v.get("/projects", query_string={"q": word})), word
    assert "<th scope=\"row\">" not in text(v.get("/projects?q=needle999"))


# ---------- FR11 archive ----------
def test_archive_is_admin_only_and_keeps_history(browser, add, con):
    pid = add()
    assert browser("mona").post(f"/projects/{pid}/archive").status_code == 403
    boss, v = browser("boss"), browser("vik")
    assert boss.post(f"/projects/{pid}/archive").status_code == 302
    assert "ACME" not in text(v.get("/projects")) and v.get(f"/projects/{pid}").status_code == 404
    assert v.get("/projects?view=archived").status_code == 403 and v.get("/export?view=archived").status_code == 403
    assert "ACME" in text(boss.get("/projects?view=archived"))
    assert boss.get(f"/projects/{pid}/edit").status_code == 403
    assert boss.post(f"/projects/{pid}/restore").status_code == 302
    assert "ACME" in text(v.get("/projects"))
    assert [r[0] for r in con.execute("SELECT action FROM changes ORDER BY id")] == ["added", "archived", "restored"]


# ---------- fields added in the app ----------
@pytest.mark.work
@pytest.mark.usefixtures("old_dates")
def test_admin_adds_optional_fields(browser, add, uid):
    boss = browser("boss")
    pid = add(testers=[uid["tara"]])
    assert boss.post("/fields", {"label": "Invoice number", "type": "text"}).status_code == 302
    assert boss.post("/fields", {"label": "Kick-off", "type": "date", "calendar": "1"}).status_code == 302
    assert boss.post("/fields", {"label": "Priority", "type": "choice", "options": "High\nLow", "tester_edit": "1"}).status_code == 302
    m = browser("mona")
    assert m.post(f"/projects/{pid}/edit", {"version": "1", "custom_1": "INV-77", "custom_2": "2026-03-09", "custom_3": "high"}).status_code == 302
    assert "ACME" in text(m.get("/projects?q=inv-77"))
    assert "Kick-off" in text(m.get("/calendar?month=2026-03"))
    assert browser("tara").post(f"/projects/{pid}/edit", {"version": "2", "custom_3": "Low"}).status_code == 302
    assert browser("tara").post(f"/projects/{pid}/edit", {"version": "3", "custom_1": "x"}).status_code == 403
    assert m.post(f"/projects/{pid}/edit", {"version": "3", "custom_3": "Medium"}).status_code == 400
    add(project_name="NO EXTRA NEEDED")         # still optional

    # hide, then show again: nothing is lost
    boss.post("/fields/1/hide")
    boss.post("/fields/2/hide")
    assert "INV-77" not in text(m.get(f"/projects/{pid}")).split("History")[0]
    assert "Invoice number" in text(m.get(f"/projects/{pid}")).split("History")[1]
    assert "Kick-off" not in text(m.get("/calendar?month=2026-03"))
    assert m.post(f"/projects/{pid}/edit", {"version": "3", "remarks": "while hidden"}).status_code == 302
    boss.post("/fields/1/show")
    boss.post("/fields/2/show")
    assert "INV-77" in text(m.get(f"/projects/{pid}")).split("History")[0]
    assert "Kick-off" in text(m.get("/calendar?month=2026-03"))

    # a choice that is no longer offered may stay on old projects
    boss.post("/fields/3/save", {"label": "Urgency", "options": "Now\nLater"})
    assert m.post(f"/projects/{pid}/edit", {"version": "4", "custom_3": "Low", "remarks": "z"}).status_code == 302
    assert m.post(f"/projects/{pid}/edit", {"version": "5", "custom_3": "High"}).status_code == 400


def test_field_rules(browser):
    boss = browser("boss")
    for bad in ({"label": "Remarks", "type": "text"}, {"label": "stage", "type": "text"}, {"label": "Mirox Project Name", "type": "text"},
                {"label": "", "type": "text"}, {"label": "***", "type": "text"}, {"label": "X", "type": "evil"},
                {"label": "X", "type": "choice", "options": "only one"}):
        assert boss.post("/fields", bad).status_code == 400
    assert browser("mona").get("/fields").status_code == 403
    assert browser("mona").post("/fields", {"label": "X", "type": "text"}).status_code == 403


def test_added_fields_survive_a_restart(browser, folder):
    browser("boss").post("/fields", {"label": "Invoice", "type": "text"})
    assert "custom_1" in create_app(folder).config["MODEL"].by_key


# ---------- errors ----------
@pytest.mark.work
def test_error_pages_are_friendly(browser, add):
    b = browser("boss")
    assert b.get("/projects/999").status_code == 404 and b.get("/nope").status_code == 404
    for url in ("/projects/99999999999999999999999", "/projects/-1", "/projects/0", "/projects/1.5"):
        assert b.get(url).status_code == 404
    assert b.post("/projects/1/stage", {"stage": "X"}).status_code == 404
    for day in ("0001-01-01", "9999-12-31", "1969-12-31", "2026-02-30"):
        assert b.get(f"/activity?from={day}&to={day}").status_code == 200
    pid = add()
    assert b.post(f"/projects/{pid}/stage", {"stage": "X"}).status_code == 400
    assert b.post(f"/projects/{pid}/edit", {"remarks": "no version"}).status_code == 400


def test_a_crash_shows_a_reference_and_saves_nothing(browser, app, monkeypatch, con):
    m = browser("mona")

    def boom(*a, **k):
        raise RuntimeError("secret internals")
    monkeypatch.setattr(app.config["MODEL"], "_index", boom)
    r = m.post("/projects/new", {"project_name": "P", "client_name": "C", "audit_progress": "Audit Started", "stage": "Proposal"})
    assert r.status_code == 500 and "reference" in text(r) and "secret internals" not in text(r)
    assert con.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 0
    assert con.execute("SELECT outcome FROM activity ORDER BY id DESC LIMIT 1").fetchone()[0] == "error"


@pytest.mark.parametrize("name,content", [("config.json", "{bad"), ("config.json", '{"port": "x"}'), ("config.json", '{"backup_time": "25:99"}'),
                                          ("fields.json", '{"stages": []}'), ("fields.json", json.dumps({"stages": ["A"], "fields": [
                                              {"key": "x') OR 1", "label": "x", "group": "g", "type": "text"}]}))])
def test_broken_settings_are_explained(tmp_path, name, content):
    (tmp_path / name).write_text(content)
    with pytest.raises(ConfigError, match=name):
        create_app(tmp_path)


def test_the_shortest_password_is_a_setting(browser, app, folder):
    boss, v = browser("boss"), browser("vik")
    for easy in ("sevench", "28374651", "p@ssw0rd", "Admin123", "qwerty12", "Welcome1", "abcd1234", "Mirox2026"):
        assert v.post("/password", {"old": PW, "new": easy, "again": easy}).status_code == 400, easy
    assert "At least 8 characters" in text(v.get("/password"))
    assert v.post("/password", {"old": PW, "new": "teal-ox7", "again": "teal-ox7"}).status_code == 302
    for bad in ("7", "65", "", "x", "-9", "9999"):
        assert "8 to 64" in text(boss.post("/users/sign-in-rules", {"password_min": bad, "sign_in_question": "off"})), bad
    boss.post("/users/sign-in-rules", {"password_min": "14", "sign_in_question": "after_failures"})
    assert json.loads((folder / "config.json").read_text())["password_min"] == 14
    v = browser()
    assert v.login("vik", "teal-ox7").status_code == 302                    # an existing password keeps working
    assert v.post("/password", {"old": "teal-ox7", "new": "good-longer", "again": "good-longer"}).status_code == 400
    assert "shortest password: 8 → 14" in text(boss.get("/notifications?show=users"))


def test_password_rules(browser):
    v = browser("vik")
    for new in ("short", "password123", "vik-vik-vik-1", "aaaaaaaaaaaa", PW):
        assert v.post("/password", {"old": PW, "new": new, "again": new}).status_code == 400
    assert v.post("/password", {"old": PW, "new": "good-long-pass", "again": "different-pass"}).status_code == 400
    assert v.post("/password", {"old": "wrong", "new": "good-long-pass", "again": "good-long-pass"}).status_code == 400


# ---------- the guide ----------
def test_the_guide_is_open_to_all_and_up_to_date(browser, app, add):
    """Every release: read app/templates/help.html, correct it, then raise the version in its first lines."""
    add(client_name="Secret Client Ltd")
    b = browser()
    assert 'href="/help"' in text(b.get("/login"))
    page = text(b.get("/help"))
    source = (APP_DIR / "templates" / "help.html").read_text(encoding="utf-8")
    assert f"Checked for version {VERSION} #" in source, "Read the guide again for this version"
    assert VERSION not in page.split("<main")[1] and "Secret Client" not in page and str(app.config["FOLDER"]) not in page
    for role in roles(app.config["MODEL"]).values():
        assert f'<th scope="row">{role}</th>' in page, role
    for word in (*entry.KINDS, "Not assigned"):
        assert word in page
    # What the guide calls a button, a list or a tab has to exist on the screens.
    screens = "".join(f.read_text(encoding="utf-8") for d in ("templates", "static") for f in (APP_DIR / d).glob("*.*") if f.suffix in (".html", ".js") and f.name != "help.html")
    screens += (APP_DIR / "views.py").read_text(encoding="utf-8")
    for name in ("Add project", "Copy", "Save number", "Edit", "Review changes", "Correct", "Mark as updated at CERT", "Re-verification", "All fixed, ready to close", "Close project", "Confirm and close", "Reopen for re-verification",
                 "Register with CERT now", "Pending update to CERT", "Ready to close", "Add another representative", "Add another auditor", "Own dates", "Export to Excel", "Import from Excel",
                 "Excel columns", "Short list", "Calendar", "History", "Notifications", "Mark as read", "Remove", "Removed", "Put back"):
        assert f"<b>{name}</b>" in page and name in screens, name
    assert 'href="/help"' in text(browser("vik").get("/overview"))


# ---------- on hold and revoked ----------
def test_a_project_on_hold_or_revoked(browser, add, con):
    pid = add(project_name="ACME/Portal", ambak_audit_number="AUD1", remarks="Old note", auditing_period="Version 1 - 01-01-2030")
    m, r, v = browser("mona"), browser("rita"), browser("vik")
    url = f"/projects/{pid}/status"
    assert "Give the reason" in text(m.post(url, {"do": "hold", "reason": "  "}, follow=True))
    assert "under 500" in text(m.post(url, {"do": "hold", "reason": "x" * 501}, follow=True))
    assert v.post(url, {"do": "hold", "reason": "no"}).status_code == 403
    page = text(m.post(url, {"do": "hold", "reason": "Client is moving\n office"}, follow=True))
    today = date.today().strftime("%d-%m-%Y")
    d = json.loads(con.execute("SELECT data FROM projects").fetchone()[0])
    assert d["overall_status"] == "On Hold" and d["remarks"] == f"Old note\nOn Hold ({today}): Client is moving office"
    assert "<b>Client is moving office</b>" in page and "Resume project" in page and "Re-verification</a>" not in page and "Mona Test" in page
    assert in_list(r, "to_update") and in_list(r, "hold") and not in_list(r, "at_cert") and not in_list(r, "scheduled")   # the portal has to know
    page = text(r.get(f"/projects/{pid}"))
    assert "Overall Status" in page.split('class="was"')[1].split("</table>")[0] and "Mark as updated at CERT" in page
    r.post(f"/projects/{pid}/cert", {"version": "2"})
    assert not in_list(r, "to_update") and in_list(v, "hold")
    # it stands still until it is resumed
    for data in ({"version": "3", "do": "finish"}, {"version": "3", "do": "close"}):
        assert "Resume it first" in text(r.post(f"/projects/{pid}/cert", data, follow=True))
    assert "Resume it first" in text(m.get(f"/projects/{pid}/edit?reverify=1", follow_redirects=True))
    for new in ("Ongoing", "Revoked"):
        assert "Use Resume" in text(m.post(f"/projects/{pid}/edit", {"version": "3", "overall_status": new})), new
    assert m.post(f"/projects/{pid}/edit", {"version": "3", "client_name": "Corrected"}).status_code == 302
    m.post(url, {"do": "revoke", "reason": "Client dropped it"})
    assert in_list(v, "revoked") and not in_list(v, "hold")
    assert "already revoked" in text(m.post(url, {"do": "revoke", "reason": "again"}, follow=True))
    assert not re.search(r"Portal", text(v.get("/calendar?month=2030-01")))
    m.post(url, {"do": "resume"})
    d = json.loads(con.execute("SELECT data FROM projects").fetchone()[0])
    assert d["overall_status"] == "Ongoing" and d["remarks"].splitlines()[-2:] == [f"Revoked ({today}): Client dropped it", f"Resumed ({today})"]
    assert "Portal" in text(v.get("/calendar?month=2030-01")) and "already running" in text(m.post(url, {"do": "resume"}, follow=True))
    steps = [tuple(c) for c in con.execute("SELECT old,new FROM changes WHERE field='overall_status' ORDER BY id")]
    assert [n for _, n in steps] == ["On Hold", "Revoked", "Ongoing"]
    assert "Revoked" in " ".join(text(v.get("/notifications?show=projects")).split())


def test_resuming_gives_back_the_status_from_before(browser, add, con):
    pid = add(project_name="ACME/Portal", ambak_audit_number="AUD1")
    m, r = browser("mona"), browser("rita")
    m.post(f"/projects/{pid}/cert", {"version": "1", "do": "finish"})
    assert in_list(r, "ready")
    for do in ("hold", "revoke"):
        m.post(f"/projects/{pid}/status", {"do": do, "reason": "Client asked"})
    r.post(f"/projects/{pid}/cert", {"version": str(con.execute("SELECT version FROM projects").fetchone()[0])})
    assert not in_list(r, "ready") and not in_list(r, "to_update")
    m.post(f"/projects/{pid}/status", {"do": "resume"})
    assert json.loads(con.execute("SELECT data FROM projects").fetchone()[0])["overall_status"] == "Completed"
    assert in_list(r, "to_update")          # the portal still says revoked
    r.post(f"/projects/{pid}/cert", {"version": str(con.execute("SELECT version FROM projects").fetchone()[0])})
    assert in_list(r, "ready")


def test_a_project_stopped_before_it_was_registered(browser, add, con):
    pid = add(auditing_period=f"Version 1 - {date.today():%d-%m-%Y}")
    m, r = browser("mona"), browser("rita")
    assert in_list(r, "to_register")
    m.post(f"/projects/{pid}/status", {"do": "revoke", "reason": "Dropped"})
    assert not in_list(r, "to_register") and not in_list(r, "to_update") and "Register now" not in text(r.get("/projects"))
    assert "Resume it first" in text(r.post(f"/projects/{pid}/cert", {"version": "2", "number": "AUD9"}, follow=True))
    assert "Use Hold or revoke" in text(m.post(f"/projects/{add()}/edit", {"version": "1", "overall_status": "On Hold"}))
    for bad in ("", "burn"):
        assert m.post(f"/projects/{pid}/status", {"do": bad, "reason": "x"}).status_code == 400
    done = add(ambak_audit_number="AUD2", ambak_status="Finalized")
    assert "is closed" in text(m.post(f"/projects/{done}/status", {"do": "hold", "reason": "x"}, follow=True))
