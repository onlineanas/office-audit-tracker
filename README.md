# Office Audit Tracker

A web app that replaces the Excel audit tracker. It runs on one office PC, and everyone else opens it in a browser on the office network. It needs no internet to run.

![Overview](docs/overview.png)

![Project list](docs/projects.png)

**What it does**

- Opens with what is waiting: projects to register with CERT, changes CERT does not have yet, projects ready to close
- Shows the 22 columns of the office sheet as a bordered table, in the same order and wording, with coloured rows
- Keeps auditors, dates and report date for each audit version, and starts the next one for a re-verification
- Keeps a changed project highlighted until the auditor marks it as updated at CERT
- Notifications sorted by project updates, CERT updates, users and sign-ins; each person tidies only their own list
- Puts a project on hold or marks it as revoked, with the reason; it stays in the list and in the sheet
- Exports to the office's own Excel template with nothing added; colours and added fields come as a separate export
- Imports the existing Excel file, or cells pasted from Excel, and shows problems before saving anything
- Searches everything while you type: every field, including auditors, AMBAK number, address, scope and remarks
- Shows audit periods and report dates on a calendar
- Highlights what others changed since you last looked, and keeps who changed what, when, with old and new values
- Logs every request, including failed and blocked ones, with user, IP address, browser, language and device ID

## Install

Install it on **one** computer that stays switched on. Everyone else only needs a browser.

**New to this? Follow the [step-by-step installation guide](docs/INSTALL-GUIDE.md).** It covers Windows, Linux, servers, Docker, VirtualBox, computers with little memory, and XAMPP or other web servers. You do not need a web server, a database, Python or Docker beforehand.

### Which way to choose

| Way | Choose it when | Internet while installing | Starts with the computer |
|---|---|---|---|
| [Windows setup file](#windows-setup-file) | You have a normal Windows office PC. **Recommended** | No | Yes |
| [Linux installer](#linux-installer) | You have a Linux computer or server | Yes | Yes |
| [Docker](#docker) | The computer already runs Docker | Yes, for the first build | Yes, with Docker |
| [By hand](#by-hand) | You want to try it, or to change the code | Yes | No |

### Requirements

| | Windows setup file | Linux installer | Docker | By hand |
|---|---|---|---|---|
| System | Windows 10 or 11, 64-bit | 64-bit Linux: Ubuntu, Debian, Parrot, Fedora and others | Docker with Compose 2 | Windows or Linux with Python 3.10 or newer |
| Rights | Administrator, once | `sudo` | Permission to run Docker | None |
| Installed by itself | Python and all parts, included in the file | Only what is missing: Python and the parts, downloaded | Python and all parts, downloaded | Nothing |

For every way:

| | Needed |
|---|---|
| Memory | 4 GB in the computer is plenty, 1 GB is enough on a Linux server. The tracker itself uses about 60 MB, and about 210 MB while exporting 10,000 projects |
| Disk | 1 GB free is a comfortable start. Add room for backups: 30 are kept, each as large as the data |
| Network | A fixed address in the office network. Port **8443** for the tracker, port **8080** to forward `http://` visitors |
| Internet | Not needed to run it. Nothing is sent out |
| Browser | A current Chrome or Edge, on a computer or phone |

**Tested:** Windows 11 on a real PC with Chrome and Edge (version 1.0.3); the Windows setup file and an upgrade on a clean Windows Server; the Linux installer with its service on clean Ubuntu 22.04 and 24.04 and Debian 12, and in minimal containers of Parrot 7, Debian 13, Ubuntu 20.04, Rocky Linux 9, Fedora, openSUSE and Arch; Docker on Ubuntu 24.04. All were 64-bit Intel or AMD machines.
**Not tested:** Windows 10, ARM processors, Docker on Windows or Mac, a real VirtualBox machine, Firefox and Safari. They may work.

### Windows setup file

1. Sign in to GitHub, because the repository is private. Download **AuditTracker-Setup.exe** from [Releases](https://github.com/onlineanas/office-audit-tracker/releases/latest).
2. Double-click it. If a blue “Windows protected your PC” box appears, choose **More info** → **Run anyway**. It appears because the file has no paid publisher certificate.
3. Choose **Yes** when Windows asks for permission, then **Install**. It takes about a minute.
4. The last page shows the username `admin` and a one-time password. Write it down and choose **Finish**.
5. The tracker opens. Sign in and choose your own password.
6. Continue with [Let the office connect](#let-the-office-connect).

Setup starts the tracker with Windows, restarts it if it stops, opens the firewall for the office network and puts an **Audit Tracker** icon on the desktop. A Python that is already on the PC is not touched. If another program uses port 8443, setup picks a free one, and the desktop icon has the right address.

| | Where |
|---|---|
| Program | `C:\Program Files\AuditTracker` |
| Data and backups | `C:\ProgramData\AuditTracker`, which only administrators can open |
| Setup log | `C:\ProgramData\AuditTracker-install.log` |

Without the setup file: download the repository, extract it and double-click `Install-Windows.bat`. This way needs internet.

### Download the repository

For the ways below: green **Code** button → **Download ZIP**, then extract it. On Linux: `unzip office-audit-tracker-main.zip && cd office-audit-tracker-main`.

### Linux installer

1. Open a terminal in the extracted folder.
2. Run `sudo bash installers/linux/install.sh`. It looks at the computer first, adds only what is missing, installs the tracker and starts it as a service. Add `--check` to look without changing anything.
3. It ends with the address, the username `admin` and a one-time password.
4. Open the address in a browser. The first visit shows a certificate warning: choose **Advanced** → **Proceed**, or [remove the warning](#remove-the-browser-warning).
5. Sign in and choose your own password.

It uses the system's Python if that is 3.10 or newer, otherwise a private copy. It does not use `apt` or other package sources, so a fault there does not stop it. If an upgrade fails, the earlier version is put back.

If the firewall `ufw` or `firewalld` is on, the installer opens the two ports. With another firewall, open 8443 and 8080 yourself.

| | Where |
|---|---|
| Program | `/opt/audit-tracker` |
| Data and backups | `/var/lib/audit-tracker`, which only the tracker's own account and root can open |
| State and log | `systemctl status audit-tracker` and `journalctl -u audit-tracker` |

### Docker

On Linux, `sudo bash installers/linux/docker.sh` does the steps below for you. By hand:

1. In the extracted folder, create a file called `.env` with this computer's name and IP address, so that the certificate matches:

   ```
   AUDIT_TRACKER_HOSTNAMES=office-pc,192.168.1.10
   TZ=Asia/Kolkata
   ```
2. Build and start it: `docker compose up -d --build`
3. Show the first password: `docker compose exec tracker cat /data/FIRST-LOGIN.txt`
4. Open `https://localhost:8443`, sign in as `admin` and choose your own password.

Data is in the Docker volume `tracker-data`. `docker compose down` keeps it; `docker compose down -v` **deletes it**. With Docker Desktop on Windows or Mac, the activity log shows Docker's address instead of each computer's IP.

### By hand

1. Install Python 3.10 or newer. On Windows, get it from [python.org](https://www.python.org/downloads/) and tick **Add python.exe to PATH**. On Ubuntu: `sudo apt install python3 python3-venv`.
2. In the extracted folder, on Windows:

   ```bat
   py -m venv .venv
   .venv\Scripts\pip install --require-hashes -r requirements.txt
   .venv\Scripts\python manage.py run
   ```

   On Linux:

   ```sh
   python3 -m venv .venv
   .venv/bin/pip install --require-hashes -r requirements.txt
   .venv/bin/python manage.py run
   ```
3. The first password is in `data/FIRST-LOGIN.txt`. Open `https://localhost:8443` and sign in as `admin`.

It runs until you close the window and does not start with the computer. To look around with made-up projects first, run `manage.py --data demo-data demo`, then `manage.py --data demo-data run`.

## Let the office connect

1. Find the address of the tracker PC. On Windows, open Command Prompt, run `ipconfig` and note the **IPv4 Address**, for example `192.168.1.10`. On Linux, run `hostname -I`.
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
7. **Hold or revoke**: when the client pauses or drops a project, choose which and write the reason. Overall Status becomes `On Hold` or `Revoked`, and the reason with its date is added to Remarks. The auditor is asked to update CERT if the project is registered. **Resume project** continues it with the status it had before.

Several representatives or auditors share one cell of the office sheet. The tracker writes them like this and reads them back:

- `1. Asha Rao, IT Head, asha@example.com` and `2. Ravi, Manager`, one per line
- `Version 1 - Asha (Lead Auditor), Ravi (Auditor, 10-07-2026 to 12-07-2026)`. The dates are the auditor's own and may be left out
- `Version 2 (First audit) - Tara`, only when the audit type is not the usual one for that version

| Colour | Meaning |
|---|---|
| Violet row | New, no AMBAK number yet |
| Yellow row | Pending update to CERT. The changed details are a darker yellow. This shows over blue and green. Remarks, the certificate and the AMBAK columns do not count, and overall status only when a project is stopped or resumed |
| Blue row | Scheduled: Audit Progress is Not Started. A new project stays blue until its start date |
| Green row | Closed: AMBAK Platform Status is Finalized |
| Orange row | On hold. Yellow shows first while CERT does not know yet |
| Grey row | Revoked. Yellow shows first here too |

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

## Upgrade

Your projects, users, history and settings are kept. The Windows and Linux ways make a backup first.

| Installed with | Do this |
|---|---|
| Windows setup file | Download the new **AuditTracker-Setup.exe** and run it like the first time |
| Linux installer | Download and extract the new ZIP, then run `sudo bash installers/linux/install.sh` in it |
| Docker | Make a backup under **System**. Extract the new ZIP over the old folder, then `docker compose up -d --build` |
| By hand | Make a backup. Replace the program files but keep the `data` folder, run the `pip install` line again and start it |

The version is shown under **Admin → Backups and system**.

## Remove

| Installed with | Do this |
|---|---|
| Windows setup file | **Settings → Apps → Installed apps → Audit Tracker → Uninstall** |
| `Install-Windows.bat` | Double-click `Uninstall-Windows.bat` |
| Linux installer | `sudo bash installers/linux/uninstall.sh` |
| Docker | `docker compose down` |
| By hand | Delete the folder |

Your data and backups stay until you delete the data folder yourself. Only when it ran by hand are they inside that folder, in `data`.

## Settings

`config.json` in the data folder. Restart after a change.

| Setting | Default | Meaning |
|---|---|---|
| `port` | 8443 | Address port. On Windows, run setup again after changing it, to update the firewall |
| `https` | true | Keep on. Off sends passwords unprotected |
| `http_redirect_port` | 8080 | Sends `http://` visitors to the secure address; 0 turns it off |
| `behind_web_server` | false | `true` only when Apache or nginx on this computer passes visitors on, see the [guide](docs/INSTALL-GUIDE.md#h-with-xampp-apache-or-nginx) |
| `hostnames` | [] | Extra names or IPs for the certificate |
| `session_idle_hours` | 8 | Sign out after this long without use |
| `sign_in_question` | after_failures | A small sum at sign-in: `after_failures` (2 wrong tries), `always` or `off`. Also under **Users and roles** |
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
| The Linux installer stops | See the [guide](docs/INSTALL-GUIDE.md#when-something-goes-wrong). Running it again is safe |
| Setup did not finish on Windows | Read `C:\ProgramData\AuditTracker-install.log`. The last lines name the reason. Running setup again is safe |
| “Your connection is not private” | Expected until the computer trusts the tracker's own certificate, see [Remove the browser warning](#remove-the-browser-warning) |
| The address with the PC's name does not open | Use the IP address instead |
| The address changed | The router gave the PC a new one. Ask for a fixed address, then run `new-certificate` |
| “Too many wrong attempts” | Wait 5 minutes, or an admin gives a new password under **Users** |
| No admin can sign in | `reset-password admin` |
| “Something went wrong” with a reference | Find that number in `logs\app.log` |
| An import row is refused | The page names the row, column and reason. Fix it in Excel and import again; rows already in are skipped |

## How it works

[How the tracker works](docs/HOW-IT-WORKS.md) explains the parts, where data is kept, the roles, the CERT process, security, backups and the technology used, and why.

## For developers

Python, Flask, SQLite and the Cheroot web server; plain HTML, CSS and JavaScript with no build step.

```sh
pip install -r requirements.txt pytest
python -m pytest
```

GitHub Actions runs the tests on Windows and Linux, tries each installer on a clean machine, and publishes a new setup file when `VERSION` in `app/config.py` changes.

For a new release, read `app/templates/help.html` through and correct it, raise the version there and in `app/config.py`, and push to `main`. The tests fail while the guide has an older version.

- [Installation guide](docs/INSTALL-GUIDE.md)
- [How it works](docs/HOW-IT-WORKS.md)
- [Test cases by requirement](docs/TEST-CASES.md)
- [Security test report](docs/SECURITY.md)
- [OWASP secure coding check](docs/OWASP-CHECK.md)

Never commit office data. `.gitignore` blocks Excel files and databases except the empty template.
