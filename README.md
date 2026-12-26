# Office Audit Tracker

A web app that replaces the Excel audit tracker. It runs on one office PC, and everyone else opens it in a browser on the office network. It needs no internet after installation.

![Overview](docs/overview.png)

![Project list](docs/projects.png)

**What it does**

- Opens with what is waiting: projects to register with CERT, changes CERT does not have yet, projects ready to close
- Shows the 22 columns of the office sheet as a bordered table, in the same order and wording, with coloured rows
- Keeps auditors, dates and report date for each audit version, and starts the next one for a re-verification
- Keeps a changed project highlighted until the auditor marks it as updated at CERT
- Notifications sorted by project updates, CERT updates, users and sign-ins; each person tidies only their own list
- Exports to the office's own Excel template with nothing added; colours and added fields come as a separate export
- Imports the existing Excel file, or cells pasted from Excel, and shows problems before saving anything
- Searches everything while you type: every field, including auditors, AMBAK number, address, scope and remarks
- Shows audit periods and report dates on a calendar
- Highlights what others changed since you last looked, and keeps who changed what, when, with old and new values
- Logs every request, including failed and blocked ones, with user, IP address, browser, language and device ID

## Install

Pick one. The Windows setup is a single file. For the others, first download this repository: green **Code** button → **Download ZIP**, then right-click the ZIP → **Extract All**.

| Option | Best for | Effort |
|---|---|---|
| [Windows setup file](#windows-one-click) | A normal office PC | One double-click |
| [Linux installer](#linux-one-command) | An Ubuntu or Debian machine | One command |
| [Docker](#docker) | A machine that already runs Docker | One command |
| [By hand](#by-hand) | Trying it, or full control | A few commands |

### Windows, one click

Windows 10 or 11, 64-bit. The PC does not need internet.

1. Download **AuditTracker-Setup.exe** from [Releases](https://github.com/onlineanas/office-audit-tracker/releases/latest). Sign in to GitHub first, because the repository is private.
2. Double-click it and choose **Yes** when Windows asks. If a blue “Windows protected your PC” box appears, choose **More info** → **Run anyway**. It appears because the file has no paid publisher certificate.
3. The last page shows the username `admin` and a one-time password. Write it down, choose **Finish**, sign in and choose your own password.

Setup includes everything it needs, starts the tracker with Windows, restarts it if it stops, opens the firewall for the office network, and puts an **Audit Tracker** icon on the desktop. A Python that is already on the PC is not touched. If another program uses the usual port, 8443, setup picks a free one, and the desktop icon has the right address.

The program is in `C:\Program Files\AuditTracker`. Your data is in `C:\ProgramData\AuditTracker`, which only administrators can open. If setup fails, the reason is in `C:\ProgramData\AuditTracker-install.log`.

You can also install from the downloaded repository: extract the ZIP and double-click `Install-Windows.bat`. That way needs internet.

### Linux, one command

Ubuntu 22.04 or newer, Debian 12 or newer. In the extracted folder:

```sh
sudo bash installers/linux/install.sh
```

It prints the address and the first password. Data is in `/var/lib/audit-tracker`.

### Docker

In the extracted folder, create a file called `.env` with this PC's name and IP address, so the certificate matches:

```
AUDIT_TRACKER_HOSTNAMES=office-pc,192.168.1.10
TZ=Asia/Kolkata
```

Then:

```sh
docker compose up -d --build
docker compose exec tracker cat /data/FIRST-LOGIN.txt
```

Open `https://localhost:8443`. Data is in the Docker volume `tracker-data`. With Docker Desktop on Windows or Mac, the activity log shows Docker's address instead of each computer's IP, so use the Windows installer if you need the real addresses.

### By hand

Needs Python 3.10 or newer. On Windows, install it from [python.org](https://www.python.org/downloads/) and tick **Add python.exe to PATH**.

```bat
:: Windows
py -m venv .venv
.venv\Scripts\pip install --require-hashes -r requirements.txt
.venv\Scripts\python manage.py run
```

```sh
# Linux
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/python manage.py run
```

The first password is in `data/FIRST-LOGIN.txt`. The tracker runs until you close the window. Run by hand, it does not start with the PC.

To look around with made-up projects first, run `manage.py --data demo-data demo`, then `manage.py --data demo-data run`.

## Let the office connect

1. On the tracker PC, open Command Prompt, run `ipconfig` and note the **IPv4 Address**, for example `192.168.1.10`.
2. On another computer, open `https://192.168.1.10:8443`, or `https://PC-NAME:8443`.
3. Ask whoever manages the router to reserve that IP address for the PC, so it does not change.
4. On the tracker PC, turn off sleep: **Settings → System → Power → Sleep → Never**.

If other computers cannot connect, check that Windows treats the network as **Private** (**Settings → Network & internet → your connection**).

Do not open the ports on the internet router. The tracker is made for the office network only.

### Remove the browser warning

The tracker makes its own certificate, so other computers show a “not private” warning until they trust it. Once per computer:

1. Open `https://PC-NAME:8443/certificate`. The file `audit-tracker.crt` downloads.
2. Double-click it → **Install Certificate** → **Local Machine** → **Place all certificates in the following store** → **Trusted Root Certification Authorities** → **Finish**.
3. Restart the browser.

If the PC's name or IP address changes, run `new-certificate` (see [Admin commands](#admin-commands)), restart the tracker and repeat this.

## First steps

1. **Admin → Users and roles**: add everyone with a role. Each gets a one-time password that is shown once.
2. **Import** (on All projects): choose your current Excel file, check the rows and import. Dates are read day first.
3. **Admin → Fields**: add anything the office sheet lacks.

| Role | Can do |
|---|---|
| Admin | Everything, including users, fields, archive, activity log and backups |
| HR | Add, edit, import and export projects; start re-verifications; close. For the HR team and project managers |
| Auditor | Everything HR can, and registers with CERT: enters the AMBAK number and marks changes as updated. No users, fields or logs |
| Viewer | Look and search only. `viewers_export` lets this role export too |

Tell staff that activity is recorded. The sign-in page also says so, and its **How to use the tracker** button opens a guide for everyone, with the steps, roles and colours.

Date boxes follow the browser's language. If they show month first, set the browser's language to **English (India)**.

## Working with CERT

1. **Add project**: HR or the auditor fills in what is known. Tick **Not assigned** when there is no PO number, project code or project name; a project without a name is listed under its client. Choose whether the audit is planned or has started. A planned audit needs its expected start date. Dates in the past are refused everywhere except in an Excel import; dates that were saved before stay.
2. **Register with CERT now** on the auditor's overview lists projects whose start date has come. **Copy** puts a detail on the clipboard for the AMBAK portal. Then enter the number CERT issued. It cannot be used twice.
3. **Re-verification**: open the project and choose it. Fill in the next version's type (first or follow-up audit), auditors and start date, and the scope if it changed. The AMBAK number stays the same.
4. **Pending update to CERT** lists projects changed since the last update, with the old and new values, who changed them and when. **Correct** opens that detail for editing and returns to the review. Update CERT, then choose **Mark as updated at CERT**. A change made after you opened the page stays marked.
5. **All fixed, ready to close** tells the auditor that a project is finished.
6. **Close project**: confirm the final scope and enter the certificate number. A later re-verification opens the project again.

Several representatives or auditors share one cell of the office sheet. The tracker writes them like this and reads them back:

- `1. Asha Rao, IT Head, asha@example.com` and `2. Ravi, Manager`, one per line
- `Version 1 - Asha (Lead Auditor), Ravi (Auditor, 10-07-2026 to 12-07-2026)`. The dates are the auditor's own and may be left out
- `Version 2 (First audit) - Tara`, only when the audit type is not the usual one for that version

| Colour | Meaning |
|---|---|
| Violet row | New, no AMBAK number yet |
| Yellow row | Pending update to CERT. The changed details are a darker yellow. This shows over blue and green. Remarks, overall status, the certificate and the AMBAK columns do not count |
| Blue row | Scheduled: Audit Progress is Not Started. A new project stays blue until its start date |
| Green row | Closed: AMBAK Platform Status is Finalized |

The colours are set in `app/static/style.css` and `app/excel.py`.

## Backup and restore

A backup is made at every start and daily at 13:00, in the `backups` folder of the data folder. The newest 30 are kept. **Set a second folder on another drive**, because a backup on the same disk is lost with that disk.

1. Sign in as admin and open **System**.
2. Under **Second folder**, write the whole path, such as `E:\TrackerBackups`, and choose **Save and test**.
3. If it says the tracker is not allowed to write there, open Command Prompt as administrator, run this, and try again: `mkdir E:\TrackerBackups & icacls E:\TrackerBackups /grant "*S-1-5-19:(OI)(CI)M"`

**Download a backup** on the same page saves a copy to the computer you are sitting at.

To restore, use `restore` below with a backup file. The current data is saved first, so a restore can be undone. Test a restore once a quarter.

Backups hold all client data and are not encrypted. Keep that drive locked away, or encrypt it with BitLocker.

## Admin commands

| | Start commands with |
|---|---|
| Windows | `"C:\Program Files\AuditTracker\tracker.bat"` in Command Prompt as administrator |
| Linux | `sudo audit-tracker` |
| Docker | `docker compose exec tracker python manage.py` |

| Command | What it does |
|---|---|
| `reset-password admin` | New one-time password when an admin is locked out |
| `backup` | Back up now |
| `restore "path\to\tracker-….db"` | Replace all data with a backup |
| `new-certificate` | New HTTPS certificate |
| `check` | Check settings and database |

**Restart**: Windows `schtasks /end /tn "Audit Tracker"` then `schtasks /run /tn "Audit Tracker"`. Linux `sudo systemctl restart audit-tracker`. Docker `docker compose restart`.

## Upgrade and remove

**Upgrade**: download the new setup file, or the new ZIP, and run it like the first time. It backs up first and keeps all data, users and settings. With Docker, run `docker compose up -d --build`.

**Remove**: **Settings → Apps → Installed apps → Audit Tracker → Uninstall**. If you used `Install-Windows.bat`, double-click `Uninstall-Windows.bat`. On Linux run `sudo bash installers/linux/uninstall.sh`. Data and backups stay until you delete the data folder yourself.

## Settings

`config.json` in the data folder. Restart after a change.

| Setting | Default | Meaning |
|---|---|---|
| `port` | 8443 | Address port. On Windows, run setup again after changing it, to update the firewall |
| `https` | true | Keep on. Off sends passwords unprotected |
| `http_redirect_port` | 8080 | Sends `http://` visitors to the secure address; 0 turns it off |
| `hostnames` | [] | Extra names or IPs for the certificate |
| `session_idle_hours` | 8 | Sign out after this long without use |
| `password_min` | 8 | Shortest password someone may choose, 8 to 64. Also under **Users and roles** |
| `viewers_export` | false | `true` lets the role Viewer export to Excel |
| `security_notices` | admin | Who sees users, settings, exports, backups, sign-ins and errors of others under Notifications: `admin`, or `all`. IP addresses and the names typed in failed sign-ins stay with admins |
| `backup_time`, `backup_keep`, `backup_second_folder` | 13:00, 30, none | Backups |

Most extra fields are easiest to add in the app. To rename office fields or change their choices, copy `app/fields.json` to the data folder and edit the copy. To change the look of the export, save an edited, empty copy of `app/export_template.xlsx` in the data folder under the same name. Both survive upgrades. To let HR enter the AMBAK number and mark updates too, set `"managers_register"` to `true` in that copy. To accept past dates again, set `"no_past_dates"` to `"new"` (refused only for new projects and the start of a new follow-up) or `"never"` there.

The app can also follow stages, planning dates and assigned testers. They are off because the office tracks that work elsewhere. To use them, fill `"stages"` in that copy, for example `["Proposal", "Testing", "Closed"]`, and remove `"hidden": true` from the date fields, or set `"assign_testers"` to `true`. The Tester role then lets assigned people update progress, report dates, overall status and remarks.

## If something goes wrong

| Problem | Do this |
|---|---|
| Page does not open on the tracker PC | Restart the PC, wait two minutes. Then look at `logs\app.log` in the data folder |
| Opens on the PC but not on others | See [Let the office connect](#let-the-office-connect) |
| “Too many wrong attempts” | Wait 5 minutes, or an admin gives a new password under **Users** |
| No admin can sign in | `reset-password admin` |
| “Something went wrong” with a reference | Find that number in `logs\app.log` |
| An import row is refused | The page names the row, column and reason. Fix it in Excel and import again; rows already in are skipped |

## For developers

Python, Flask, SQLite and the Cheroot web server; plain HTML, CSS and JavaScript with no build step.

```sh
pip install -r requirements.txt pytest
python -m pytest
```

GitHub Actions runs the tests on Windows and Linux, tries each installer on a clean machine, and publishes a new setup file when `VERSION` in `app/config.py` changes.

For a new release, read `app/templates/help.html` through and correct it, raise the version there and in `app/config.py`, and push to `main`. The tests fail while the guide has an older version.

- [Test cases by requirement](docs/TEST-CASES.md)
- [Security test report](docs/SECURITY.md)
- [OWASP secure coding check](docs/OWASP-CHECK.md)

Never commit office data. `.gitignore` blocks Excel files and databases except the empty template.
