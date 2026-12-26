"""Made-up projects for trying the tracker. No real organization is used."""
import json
import random
import sys
from datetime import date, datetime, timedelta, timezone

from . import auth, db, projects

PASSWORD = "Demo-Tracker-2026"
PEOPLE = [("meera", "Meera Demo", "manager"), ("arun", "Arun Demo", "manager"), ("divya", "Divya Demo", "auditor"),
          ("nikhil", "Nikhil Demo", "tester"), ("viewer", "Viewer Demo", "viewer")]
AUDITORS = ["Divya", "Nikhil", "Asha", "Ravi", "Tara", "Kiran"]
CLIENTS = [      # name, short name, sector, address, and its applications: (name, kinds, scope)
    ("Example Water Board", "WATERBOARD", "Government Sector", "Jala Bhavan, Kochi, Kerala 682001",
     [("CONSUMER PORTAL", "WEB", "Bill payment and new connections, https://consumer.water.example"), ("FIELD APP", "MOBILE", "Android app for meter readers, version 4.2"),
      ("BILLING API", "API", "38 endpoints, https://api.water.example/v2")]),
    ("Sample State Health Mission", "HEALTH", "Government Sector", "Arogya Soudha, Bengaluru, Karnataka 560001",
     [("E-HOSPITAL", "WEB", "Appointments and records, https://ehospital.health.example"), ("VACCINE DRIVE", "WEB / API", "Portal and its 14 services, https://vaccine.health.example"),
      ("DATA CENTRE", "NETWORK", "2 firewalls, 6 switches, 42 servers, 10.20.0.0/22")]),
    ("Testville Cooperative Bank", "TESTBANK", "Private Sector", "Mount Road, Chennai, Tamil Nadu 600001",
     [("NET BANKING", "WEB", "Retail net banking, https://netbanking.testbank.example"), ("MOBILE BANKING", "MOBILE", "Android 6.1 and iOS 6.1"),
      ("UPI SWITCH", "API", "Payment switch, 22 endpoints, test environment"), ("BRANCH NETWORK", "INFRASTRUCTURE", "Head office and 12 branches")]),
    ("Northwind Traders Pvt Ltd", "NORTHWIND", "Private Sector", "Hinjewadi Phase 2, Pune, Maharashtra 411057",
     [("DEALER PORTAL", "WEB", "Orders and invoices, https://dealers.northwind.example"), ("WAREHOUSE API", "API", "Stock service, https://stock.northwind.example")]),
    ("Acme Learning Systems", "ACME", "Private Sector", "Gachibowli, Hyderabad, Telangana 500032",
     [("STUDENT PORTAL", "WEB", "Courses and exams, https://learn.acme.example"), ("EXAM APP", "MOBILE", "Android app for online exams, version 2.8")]),
    ("Demo Metro Transport Authority", "METRO", "Public Sector", "Technopark, Thiruvananthapuram, Kerala 695581",
     [("TICKETING", "WEB / MOBILE", "Website and app, https://tickets.metro.example"), ("SMART CARD API", "API", "Card top-up service, 17 endpoints"),
      ("ISO 27001 REVIEW", "COMPLIANCE", "Controls of the control centre, ISO/IEC 27001:2022")]),
    ("Placeholder Electricity Board", "POWER", "Public Sector", "Vidyut Bhavan, Jaipur, Rajasthan 302005",
     [("OUTAGE MAP", "WEB", "Public map, https://outage.power.example"), ("SCADA NETWORK", "NETWORK", "Control network, 3 sites, read-only checks")]),
]
CONTACTS = ["Anjali Menon, IT Manager", "Suresh Iyer, Deputy Director", "Farah Khan, CISO", "Joseph Mathew, System Analyst", "Lakshmi Rao, Project Officer",
            "Imran Sheikh, Head of IT", "Deepa Nair, Security Officer"]
STATES = ["planned"] * 6 + ["due"] * 4 + ["ongoing"] * 9 + ["reported"] * 5 + ["ready"] * 3 + ["closed"] * 9 + ["changed"] * 4 + ["corrected"] + ["follow-up"] * 3 + ["third"] * 2 + ["hold"] * 2 + ["revoked"] * 2


def fill(app, count=50):
    """Projects in every state. Each step is made the way the app makes it, on a made-up date."""
    rnd, model, today = random.Random(11), app.config["MODEL"], date.today()        # nosec B311 - demo data only
    con = db.connect(app.config["FOLDER"])
    if con.execute("SELECT 1 FROM projects").fetchone():
        sys.exit("This tracker already has projects. Demo data only goes into an empty one.")
    clock = [datetime.now(timezone.utc)]
    real, projects.now = projects.now, lambda: clock[0].strftime("%Y-%m-%dT%H:%M:%SZ")
    steps = []          # (days ago, what to do); done oldest first, so that ids and times agree
    try:
        with db.tx(con):
            ids = {}
            for name, full, role in PEOPLE:
                role = "manager" if role == "tester" and not model.assign else role
                ids[name], _ = auth.create_user(con, name, full, role, PASSWORD)
                con.execute("UPDATE users SET must_change=0 WHERE id=?", (ids[name],))
        who = {n: con.execute("SELECT * FROM users WHERE id=?", (i,)).fetchone() for n, i in ids.items()}
        jobs = [(c, a) for c in CLIENTS for a in c[4]]
        states = [STATES[i * 7 % len(STATES)] for i in range(count)]
        for n, state in enumerate(states, 1):
            steps += _story(n, state, jobs[(n * 5) % len(jobs)], rnd, model, con, who, today)
        # the steps of one project are about an hour apart, so their times follow their order
        for ago, _, do in sorted(((days * 1440 + 560 - order % 100 * 55 - order // 100, -order, do) for days, order, do in steps), key=lambda s: s[:2], reverse=True):
            clock[0] = datetime.now(timezone.utc) - timedelta(minutes=max(ago, 3))
            do()
        # everyone has read what is older than two days
        old = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        con.execute("UPDATE users SET baseline=(SELECT COALESCE(MAX(id),0) FROM changes WHERE at<?)", (old,))
    finally:
        projects.now = real
        con.close()
    print(f"Added {count} made-up projects and these users: {', '.join(p[0] for p in PEOPLE)}. Password for all: {PASSWORD}\n"
          "Do not use this data folder for real work.")


def _story(n, state, job, rnd, model, con, who, today):
    """The steps of one project: [(days ago, order, function)]."""
    (client, short, sector, address, _), (app_name, kind, scope) = job
    began = {"planned": rnd.randint(1, 9), "due": rnd.randint(2, 6), "ongoing": rnd.randint(4, 14), "reported": rnd.randint(15, 30)}.get(state, rnd.randint(32, 95))
    start = today + timedelta(days=rnd.randint(2, 25)) if state == "planned" else today - timedelta(days=max(began - 2, 0) if state != "due" else 0)
    end = start + timedelta(days=rnd.randint(5, 9))
    crew = ", ".join(f"{a} ({r})" for a, r in zip(rnd.sample(AUDITORS, rnd.choice([1, 2, 2, 3])), ["Lead Auditor", "Auditor", "Trainee"], strict=False))
    contact = rnd.sample(CONTACTS, 1 if n % 4 else 2)
    mails = [f"{c}, {c.split()[0].lower()}@{short.lower()}.example" for c in contact]
    v = {"entry_date": (today - timedelta(days=began)).isoformat(), "project_name": f"{short}/{kind.split(' / ')[0]}/{app_name}" if n % 11 else "Not assigned",
         "project_code": f"DEMO-{100 + n}-{today.year}" if n % 7 else "Not assigned", "po_number": f"PO/{today.year}/{2000 + n * 13}" if n % 6 else "Not assigned",
         "client_name": client, "auditee_name": client, "auditee_address": address, "auditee_sector": sector, "audit_type": kind, "audit_scope": scope,
         "auditee_contact": mails[0] if len(mails) == 1 else "\n".join(f"{i}. {m}" for i, m in enumerate(mails, 1)),
         "auditor_names": f"Version 1 - {crew}", "auditing_period": f"Version 1 - {start:%d-%m-%Y} to {end:%d-%m-%Y}", "overall_status": "Ongoing", "ambak_status": "Not Included",
         "audit_progress": "Not Started" if state in ("planned", "due") else "Audit Started"}
    clean, errors = model.clean({k: x for k, x in v.items() if k in model.by_key})
    if errors:
        raise RuntimeError(errors)
    hr, auditor, made, out = who[rnd.choice(["meera", "arun"])], who["divya"], {}, []

    def step(days, do):
        out.append((max(days, 0), n * 100 + len(out), do))

    def change(user, **new):
        row = con.execute("SELECT version, data FROM projects WHERE id=?", (made["id"],)).fetchone()
        data = json.loads(row["data"])
        model.update(con, user, made["id"], row["version"], {k: x(data) if callable(x) else x for k, x in new.items()})

    def add():
        with db.tx(con):
            made["id"] = model.add(con, hr, clean, model.stages[0] if model.stages else "", [])

    def marked():
        model.uploaded(con, auditor, made["id"], con.execute("SELECT version FROM projects WHERE id=?", (made["id"],)).fetchone()[0])

    def report(no, day):
        return lambda: change(hr, report_status=lambda d: "\n".join(filter(None, (d.get("report_status"), f"Version {no} - {day:%d-%m-%Y}"))))

    def again(no, first, people):
        return lambda: change(hr, audit_progress="Audit Started" if first <= today else "Not Started",
                              auditor_names=lambda d: f"{d['auditor_names']}\nVersion {no} - {people}",
                              auditing_period=lambda d: f"{d['auditing_period']}\nVersion {no} - {first:%d-%m-%Y} to {first + timedelta(days=3):%d-%m-%Y}")
    step(began, add)
    if state in ("planned", "due"):
        return out
    step(began - 1, lambda: change(auditor, ambak_audit_number=f"AUD{today.year}{n:06d}"))
    if state == "ongoing":
        return out
    reported = end + timedelta(days=2)
    if reported <= today:
        step((today - reported).days, report(1, reported))
        if state != "reported" or n % 2:
            step((today - reported).days, marked)
    if state in ("ready", "closed"):
        step((today - reported).days - 4, again(2, reported + timedelta(days=4), rnd.choice(AUDITORS) + " (Lead Auditor)"))
        step((today - reported).days - 5, marked)
        step((today - reported).days - 8, lambda: change(hr, overall_status="Completed"))
        if state == "closed":
            done = {"ambak_status": "Finalized"} | ({"certificate_status": "Issued", "certificate_number": f"DEMO/CERT/{n:03d}"} if n % 5 else {})
            step((today - reported).days - 10, lambda: change(auditor, **done))
    elif state in ("changed", "corrected"):
        step(1, lambda: change(hr, audit_scope=lambda d: d["audit_scope"] + ", and the new admin console https://admin." + ("exmaple" if state == "corrected" else "demo.example")))
        if state == "corrected":
            step(0, lambda: change(auditor, audit_scope=lambda d: d["audit_scope"].replace("exmaple", "demo.example")))
        else:
            step(0, lambda: change(hr, auditee_contact=rnd.choice(CONTACTS) + f", it@{short.lower()}.example"))
    elif state == "follow-up":
        first = today + timedelta(days=rnd.randint(1, 6))
        step(1, again(2, first, f"{rnd.choice(AUDITORS)} (Lead Auditor), {rnd.choice(AUDITORS)} (Auditor, {first:%d-%m-%Y} to {first + timedelta(days=1):%d-%m-%Y})"))
    elif state == "third":
        step(20, again(2, today - timedelta(days=20), rnd.choice(AUDITORS) + " (Lead Auditor)"))
        step(19, marked)
        step(14, report(2, today - timedelta(days=14)))
        step(0, again(3, today + timedelta(days=2), rnd.choice(AUDITORS) + " (Auditor)"))
    elif state in ("hold", "revoked"):
        to, why = ("On Hold", ["Client is moving its servers and asked to wait until next month", "Waiting for the test environment"][n % 2]) if state == "hold" else \
            ("Revoked", ["The client dropped the project, budget not approved", "The client will replace the application instead"][n % 2])
        when = today - timedelta(days=n % 5)
        step(n % 5, lambda: change(hr, overall_status=to, remarks=f"{to} ({when:%d-%m-%Y}): {why}"))
        if state == "revoked" and n % 2:
            step(n % 5, marked)
    return out
