# How the tracker works

The first half is for everyone. The [technical part](#technical-part) is for whoever looks after the computer or the code.

## What it is for

CERT requires every audit project, and each follow-up, to be registered in the AMBAK portal. The office kept that list in one Excel sheet. The tracker replaces the sheet with a page that several people can use at once, and it always shows what still has to be done at CERT.

It is not for work orders, deadlines or the work of individual people. It does not connect to the AMBAK portal: a person enters the details there and notes the result here.

## The parts

One office computer runs the tracker. Everyone else opens it in a browser. Nothing is installed on their computers, and nothing goes to the internet.

```
 HR, auditor, admin                    The tracker computer
 ┌───────────────┐   encrypted    ┌───────────────────────────────────┐
 │ Browser       │ ─────────────► │ Web server ─► Rules and rights    │
 │ PC or phone   │ ◄───────────── │                 │                 │
 └───────────────┘ office network │                 ▼                 │
                                  │  Database: projects, history, log │
 ┌───────────────┐                │                 │                 │
 │ AMBAK portal  │                │                 ▼                 │
 │ (by hand)     │                │  Backups, also on a second drive  │
 └───────────────┘                └───────────────────────────────────┘
```

## The path of a project

| Step | Who | What happens in the tracker | Row colour |
|---|---|---|---|
| 1. Add | HR or auditor | Details are filled in; planned or started | Blue while planned, violet once due |
| 2. Register | Auditor | Registers it in the portal, then enters the AMBAK number. Each number can be used once | White |
| 3. Change | HR or auditor | Any detail CERT has is changed. The tracker remembers the value CERT has | Yellow |
| 4. Review | Auditor | Sees both values, who changed them and when; corrects them if needed; updates the portal; marks it | White again |
| 5. Follow-up | HR or auditor | Adds the next version with its auditors and dates. The AMBAK number stays. Then step 4 again | Yellow |
| 6. Close | HR or auditor | Final scope and certificate number; closed in the portal too | Green |
| Hold or revoke | HR or auditor | The client paused or dropped it: the reason is kept in Remarks and step 4 follows. It stays in the sheet and can be resumed | Orange on hold, grey revoked |

## Roles

The server checks the role on every request. Hiding a button is only for comfort.

| | Admin | Auditor | HR | Viewer |
|---|---|---|---|---|
| See and search projects | ✓ | ✓ | ✓ | ✓ |
| Add, edit, follow up, hold, revoke, close, import, export | ✓ | ✓ | ✓ | |
| Enter the AMBAK number, mark as updated at CERT | ✓ | ✓ | | |
| Users, added fields, archive, activity log, backups | ✓ | | | |

The [README](../README.md#first-steps) has the exact names and settings.

## Where data is kept

Everything is in one folder on the tracker computer. The [README](../README.md#install) gives its place for each way of installing.

| File or folder | Holds |
|---|---|
| `tracker.db` | Projects, users, history and the activity log |
| `backups` | Daily copies of `tracker.db` |
| `config.json` | Settings |
| `certificate.crt`, `certificate.key` | The certificate for the encrypted connection |
| `logs` | Technical messages, for finding faults |

There are two records, and neither can be changed or deleted in the app:

- **History**, per project: who changed which detail, when, the old and the new value.
- **Activity log**, for admins: sign-ins, pages opened, changes, refused actions, with IP address, browser and device.

**Notifications** show the same events sorted by kind. Someone who marks one as read or removes it changes only their own list; the two records stay complete. Sign-ins, roles, settings and errors of other people are shown to admins only, unless `security_notices` is changed.

Projects are archived, never deleted.

## Excel

The export opens an empty copy of the office's own sheet and fills in the rows, so columns, headings, widths and colours stay as the office made them. A second export adds the row colours and added fields. The import reads the same sheet, or pasted cells, checks every row and shows the problems before anything is saved.

When one cell holds several things, such as the auditors of each version, the tracker writes them as text a person can read, and reads that text back.

## Backups

At every start and once a day, the tracker copies the database, checks that the copy opens, and only then keeps it. The newest 30 stay. If a second folder is set, the copy goes there too, and a problem is shown to the admin under **System**. A restore saves the present data first.

## Security in short

- The connection is encrypted. The tracker makes its own certificate, so a browser warns until the computer trusts it.
- Passwords are stored only as scrypt hashes. They cannot be read back, not even by an admin.
- Passwords need at least 8 characters; an admin can ask for more. Common ones and digits alone are refused.
- After two wrong tries the sign-in page also asks a small sum. The server makes it, keeps the answer and checks it before it looks at the password. It slows simple programs down; a program written for this page could solve it, so the locks below matter more.
- Five wrong passwords lock the account for five minutes; thirty from one address lock the address.
- Someone who leaves is disabled, which ends their session at once.
- It is meant for the office network. Do not open it to the internet.

What was tested, and what is not covered, is in the [security report](SECURITY.md) and the [OWASP check](OWASP-CHECK.md).

---

## Technical part

### Technology, and why

| Used | For | Why this |
|---|---|---|
| [Python](https://www.python.org) 3.10 or newer | The program | Runs on Windows and Linux; easy to read and maintain |
| [Flask](https://flask.palletsprojects.com) with Werkzeug and Jinja | Pages and forms | Small and well known. Jinja escapes text, which prevents script injection |
| [SQLite](https://sqlite.org) | Database | One file, no database server to install or look after. Enough for an office: tested with 10,000 projects |
| [Cheroot](https://cheroot.cherrypy.dev) | Web server with HTTPS | Pure Python, runs the same on Windows and Linux |
| [cryptography](https://cryptography.io) | Makes the certificate | The usual library for it |
| [openpyxl](https://openpyxl.readthedocs.io) with defusedxml | Reads and writes Excel | Keeps the template's format; Excel itself is not needed. defusedxml refuses harmful files |
| Plain HTML, CSS and JavaScript | Screens | No framework and no build step, so little to keep up to date. IBM Plex Sans is included, so no font is loaded from the internet |
| [Inno Setup](https://jrsoftware.org/isinfo.php) and PowerShell | Windows setup | One file with everything in it |
| systemd, Docker | Linux | The usual ways to run a service |
| pytest, Bandit, Semgrep, pip-audit, OWASP ZAP | Tests and scans | Run on GitHub, not on the office computer |

The exact versions are fixed in `requirements.txt` with checksums, so a changed download is refused.

### One request, step by step

1. Cheroot accepts the connection (32 at once, with time limits) and passes it to Flask.
2. `app/__init__.py` finds the session, loads the user and role from the database, and refuses what needs a sign-in. A form also needs its secret token, so another website cannot send it.
3. `app/views.py` checks the role for this page and reads the form.
4. `app/entry.py` turns the boxes for versions, auditors and representatives into the sheet's text. `Model.clean` in `app/projects.py` checks every value.
5. `Model.update` saves inside one transaction: the project, one history row per changed detail, and which details CERT does not have yet. If someone else changed the same detail in the meantime, nothing is lost and the person chooses.
6. A template makes the page. Security headers are added, and one row is written to the activity log.

### Files

| File | Does |
|---|---|
| `manage.py` | Start and admin commands |
| `app/config.py` | Settings and version |
| `app/fields.json` | The columns: names, types, order, choices |
| `app/db.py` | Tables, upgrade of older data, protection of history and log |
| `app/auth.py` | Passwords, sessions, roles, lockout |
| `app/projects.py` | Projects: saving, history, CERT state, search |
| `app/entry.py`, `app/dates.py` | Reading and writing cells with several values, and dates |
| `app/excel.py` | Export and import |
| `app/notices.py` | Notifications, read from the history and the log |
| `app/demo.py` | Made-up projects for trying the tracker |
| `app/activity.py`, `app/backup.py`, `app/server.py` | Log, backups, web server and certificate |
| `app/templates`, `app/static` | Pages, look and small scripts |
| `installers` | Windows and Linux setup and their checks |
| `tests` | Automatic tests, listed by requirement in [TEST-CASES.md](TEST-CASES.md) |

### Tables

`projects` holds the current details of each project as one JSON text, with its version number and the version CERT has. `changes` is the history, `activity` the log. Triggers in the database refuse to update or delete rows in both, and refuse to delete a project. `users`, `sessions`, `login_guard` and `questions` (the sums, each used once) belong to signing in; `notices` holds only what each person marked as read or removed; `custom_fields` holds fields added by an admin; `events` feeds the calendar.

What CERT does not have yet is worked out from the history: the values at the version that was last marked, compared with the present ones. Putting a value back removes the mark by itself.

### Known limits

- One computer runs it. If it is off, nobody can use the tracker.
- The database and backups are not encrypted. Turn on BitLocker or another disk encryption.
- There is no second sign-in factor.
- Tested with Chrome and Edge, not with Firefox or Safari.
