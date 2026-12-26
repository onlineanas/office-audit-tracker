"""Made-up projects for trying the tracker. No real organization is used."""
import random
import sys
from datetime import date, timedelta

from . import auth, db

PASSWORD = "Demo-Tracker-2026"
PEOPLE = [("meera", "Meera Demo", "manager"), ("arun", "Arun Demo", "manager"), ("divya", "Divya Demo", "auditor"),
          ("nikhil", "Nikhil Demo", "tester"), ("viewer", "Viewer Demo", "viewer")]
CLIENTS = [("Example Water Board", "Government Sector", "Kochi, Kerala 682001"),
           ("Sample Health Mission", "Government Sector", "Bengaluru, Karnataka 560001"),
           ("Testville Cooperative Bank", "Private Sector", "Chennai, Tamil Nadu 600001"),
           ("Northwind Traders Pvt Ltd", "Private Sector", "Pune, Maharashtra 411001"),
           ("Acme Learning Systems", "Private Sector", "Hyderabad, Telangana 500001"),
           ("Demo Transport Authority", "Government Sector", "Thiruvananthapuram, Kerala 695001")]
APPS = ["PORTAL", "CITIZEN APP", "PAYMENTS", "HOMEPAGE", "INTRANET", "BOOKING"]


def fill(app, count=48):
    rnd, model = random.Random(7), app.config["MODEL"]      # nosec B311 - demo data only
    con = db.connect(app.config["FOLDER"])
    if con.execute("SELECT 1 FROM projects").fetchone():
        sys.exit("This tracker already has projects. Demo data only goes into an empty one.")
    with db.tx(con):
        ids = {}
        for name, full, role in PEOPLE:
            role = "manager" if role == "tester" and not model.assign else role
            ids[name], _ = auth.create_user(con, name, full, role, PASSWORD)
            con.execute("UPDATE users SET must_change=0 WHERE id=?", (ids[name],))
        boss = con.execute("SELECT * FROM users WHERE username='meera'").fetchone()
        again = []
        for n in range(1, count + 1):
            client, sector, address = rnd.choice(CLIENTS)
            stage = rnd.choices(range(7), [2, 3, 3, 6, 4, 2, 4])[0]
            kind = rnd.choice(["WEB", "WEB", "API", "MOBILE", "NETWORK"])
            start = date.today() - timedelta(days=rnd.randint(0, 90))
            who = rnd.sample(["arun", "divya", "nikhil"], rnd.choice([1, 1, 2])) if stage >= 2 else []
            first = client.split()[0].upper()
            v = {"project_name": f"{first}/{kind}/{rnd.choice(APPS)}", "project_code": f"DEMO-{100 + n}-2026", "client_name": client,
                 "entry_date": start.isoformat(), "auditee_name": client, "auditee_address": address, "auditee_sector": sector,
                 "audit_type": kind, "audit_scope": f"https://app{n}.example.com", "proposal_date": start.isoformat(),
                 "auditee_contact": f"Contact {n}, IT Officer, contact{n}@example.com" if n % 5 else f"1. Contact {n}, IT Officer, contact{n}@example.com\n2. Second {n}, Manager, second{n}@example.com",
                 "overall_status": "Completed" if stage == 6 else "Ongoing",
                 "audit_progress": "Audit Started" if stage >= 3 else "Not Started"}
            if stage >= 1:
                v |= {"po_number": f"PO/{200 + n}/2026", "work_order_date": (start + timedelta(days=5)).isoformat(),
                      "due_date": (start + timedelta(days=rnd.randint(30, 110))).isoformat()}
            if stage >= 2:
                v["ambak_audit_number"] = f"AUD2026{n:08d}"
                v["ambak_status"] = "Finalized" if stage >= 5 else "Added"
            a, b = start + timedelta(days=10), start + timedelta(days=17)
            if stage < 3:       # planned
                a = date.today() + timedelta(days=rnd.choice([0, 0, 3, 6, 12, 20, 30]))
                b = a + timedelta(days=7)
            name = ", ".join(f"{w} ({r})" for w, r in zip(rnd.sample(["Arun", "Divya", "Nikhil"], rnd.choice([1, 2])), ["Lead Auditor", "Auditor"], strict=False))
            v["auditor_names"] = f"Version 1 - {name}"
            v["auditing_period"] = f"Version 1 - {a:%d-%m-%Y} to {b:%d-%m-%Y}"
            if stage >= 4:
                v["report_status"] = f"Version 1 - {b + timedelta(days=3):%d-%m-%Y}"
            if stage == 6:
                v |= {"certificate_status": "Issued", "certificate_number": f"DEMO/CERT/{n:03d}"}
            clean, errors = model.clean(v)
            if errors:
                raise RuntimeError(errors)
            pid = model.add(con, boss, clean, model.stages[stage] if model.stages else "", [ids[w] for w in who])
            if n in (6, 13, 27) and clean.get("auditing_period"):       # a few re-verifications waiting for an upload
                again.append((pid, clean))
    for pid, v in again:
        c = date.today() + timedelta(days=4)
        model.update(con, boss, pid, 1, {"auditor_names": f"{v['auditor_names']}\nVersion 2 - Divya (Lead Auditor), Arun (Auditor, {c:%d-%m-%Y} to {c + timedelta(days=2):%d-%m-%Y})",
                                         "auditing_period": f"{v['auditing_period']}\nVersion 2 - {c:%d-%m-%Y} to {c + timedelta(days=5):%d-%m-%Y}"})
    con.close()
    print(f"Added {count} made-up projects and these users: {', '.join(p[0] for p in PEOPLE)}. Password for all: {PASSWORD}\n"
          "Do not use this data folder for real work.")
