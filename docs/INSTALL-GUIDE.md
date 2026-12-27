# Installation guide, step by step

For people who have never done this, and for those who have. Install the tracker on **one** computer. Everyone else only opens it in a browser.

- [Quick answers](#quick-answers)
- [Which way is for me?](#which-way-is-for-me)
- [How much memory?](#how-much-memory)
- [A. Windows](#a-windows)
- [B. Linux desktop: Ubuntu, Debian, Parrot, Kali, Mint, Fedora and others](#b-linux-desktop)
- [C. Linux server without a screen](#c-linux-server-without-a-screen)
- [D. Docker on Linux](#d-docker-on-linux)
- [E. Docker on Windows](#e-docker-on-windows)
- [F. By hand, without an installer](#f-by-hand-without-an-installer)
- [G. VirtualBox](#g-virtualbox)
- [H. With XAMPP, Apache or nginx](#h-with-xampp-apache-or-nginx)
- [After the installation](#after-the-installation)
- [When something goes wrong](#when-something-goes-wrong)

## Quick answers

| Question | Answer |
|---|---|
| Do I need a web server? | **No.** The tracker has its own, with HTTPS |
| Do I need XAMPP? | **No.** XAMPP is for PHP programs; the tracker is a Python program. If XAMPP is already there, leave it. Both run side by side |
| Do I need a database such as MySQL? | **No.** The database is a file that the tracker makes itself |
| Do I need Docker? | **No.** It is one more way, for people who already use it |
| Do I need to install Python? | **No.** The installers bring it when it is missing, and leave a Python you have alone |
| Does it run on a computer with little memory? | **Yes**, see [How much memory?](#how-much-memory) |
| Does it run in VirtualBox? | **Yes**, see [VirtualBox](#g-virtualbox) |
| Do I need internet? | Only while installing on Linux, with Docker or by hand. The Windows setup file needs none. Running never needs it |

## Which way is for me?

| You have | Take | Difficulty |
|---|---|---|
| A Windows 10 or 11 PC | [A. Windows](#a-windows) | Easy, a few clicks |
| A Linux computer with a desktop | [B. Linux desktop](#b-linux-desktop) | Easy, one command |
| A Linux server you reach over SSH | [C. Linux server](#c-linux-server-without-a-screen) | Easy, if you know SSH |
| A Linux computer that already runs Docker | [D. Docker on Linux](#d-docker-on-linux) | Medium |
| Windows with Docker Desktop | [E. Docker on Windows](#e-docker-on-windows). A is simpler and lighter | Medium |
| No administrator rights, or you only want to try it | [F. By hand](#f-by-hand-without-an-installer) | Medium |

**Not sure? Take A on Windows and B on Linux.**

## How much memory?

The tracker is small. The operating system around it needs far more.

| What | Memory |
|---|---|
| The tracker after starting | about 60 MB |
| The tracker during an export of 10,000 projects | about 210 MB |
| Smallest that was tested: Linux without a desktop, limited to 256 MB, one processor core, 10,000 projects | worked; the export took 3 seconds |

What to give the whole computer or virtual machine:

| System | Works from | Comfortable |
|---|---|---|
| Linux server, no desktop | 1 GB. Ubuntu's own setup from an ISO asks for 1.5 GB | 2 GB |
| Linux with a desktop | 2 GB with a light desktop | 4 GB; Ubuntu 26.04 recommends 6 GB |
| Windows 10 | 2 GB, slow | 4 GB |
| Windows 11 | 4 GB, Microsoft's minimum | 8 GB |
| Docker on Linux | 1 GB | 2 GB |
| Docker Desktop on Windows | 8 GB, Docker's own minimum | 8 GB or more |

**With little memory:** choose a Linux server without a desktop, do not use Docker, and open the tracker from another computer. The browser needs more memory than the tracker.

Disk: 1 GB free is enough to start. The processor must be 64-bit.

## A. Windows

**You need:** Windows 10 or 11, 64-bit, and an administrator password. Nothing else: no Python, no web server, no internet.

1. Sign in to GitHub in your browser. The project is private, so the download page is hidden otherwise.
2. Open [Releases](https://github.com/onlineanas/office-audit-tracker/releases/latest) and click **AuditTracker-Setup.exe**.
3. Open your **Downloads** folder and double-click **AuditTracker-Setup.exe**.
4. If a blue box says “Windows protected your PC”, click **More info**, then **Run anyway**. It appears because the file has no paid publisher certificate.
5. Click **Yes** when Windows asks for permission, then **Install**. It takes about a minute.
6. The last page shows the username `admin` and a password. **Write the password down.** Click **Finish**.
7. The tracker opens. Sign in, then choose your own password.
8. Go on with [After the installation](#after-the-installation).

**What setup checks by itself:** Windows version, 64-bit, memory, free disk space, an earlier version of the tracker, its own Python, the program parts, the firewall and whether the ports are free. It adds only what is missing, updates what is older, and leaves other programs alone. What it found is in `C:\ProgramData\AuditTracker-install.log`.

**Without the setup file** (needs internet): on GitHub choose **Code → Download ZIP**. Right-click the ZIP → **Extract All**. Open the extracted folder and double-click **Install-Windows.bat**.

**Only look, change nothing:** in the extracted folder, open a Command Prompt as administrator and run

```bat
powershell -ExecutionPolicy Bypass -File installers\windows\install.ps1 -CheckOnly
```

## B. Linux desktop

For 64-bit Ubuntu, Debian, Linux Mint, Parrot, Kali, Fedora, Rocky, openSUSE, Arch and similar systems. **You need:** internet and your password for `sudo`.

1. On GitHub choose **Code → Download ZIP**. It lands in your **Downloads** folder.
2. Open the **Terminal** program. Copy these lines one at a time and press Enter after each:

   ```sh
   cd ~/Downloads
   unzip office-audit-tracker-main.zip
   cd office-audit-tracker-main
   ```
3. See what the computer has. This changes nothing:

   ```sh
   sudo bash installers/linux/install.sh --check
   ```

   Linux asks for your password. Nothing appears while you type it. That is normal; press Enter.
4. Install:

   ```sh
   sudo bash installers/linux/install.sh
   ```
5. It ends with **Ready**, the address, the username `admin` and a password. **Write the password down.**
6. Open `https://localhost:8443` in the browser. The first time it shows a warning: choose **Advanced → Proceed** (Firefox: **Advanced → Accept the Risk**).
7. Sign in, choose your own password, and go on with [After the installation](#after-the-installation).

**What the installer does:**

| It looks at | If it is good | If not |
|---|---|---|
| Python 3.10 or newer | Uses it | Adds a private copy in `/opt/audit-tracker`. The system's Python stays as it is |
| Program parts | Keeps them | Downloads them, each checked by its fingerprint |
| An installed tracker | – | Backs up the data and upgrades. If the new version does not start, the old one is put back |
| Ports 8443 and 8080 | Uses them | A new installation takes a free one and says so |
| Firewall `ufw` or `firewalld` | Opens the two ports if it is on | – |

It does **not** use the system's package sources (`apt`, `dnf` and so on), so a fault there does not matter. The one exception is a bare system that has none of `curl`, `wget` and Python.

### Parrot: “NO_PUBKEY 7A8286AF0E81EE4A” or “lts Release … 404”

Version 1.0.3 of the installer stopped at this message. Since 1.0.4 it does not matter: **download the new version and run the installer again.**

The message itself means that Parrot's list of package sources on that computer is out of date. Other programs cannot be updated until it is repaired. To repair it:

1. Install Parrot's present signing key, from Parrot's own server:

   ```sh
   cd /tmp
   wget https://deb.parrot.sh/parrot/pool/main/p/parrot-archive-keyring/parrot-archive-keyring_2024.12_all.deb
   sudo dpkg -i parrot-archive-keyring_2024.12_all.deb
   ```
2. Find the line with the old `lts` source. It no longer exists on Parrot's server:

   ```sh
   grep -rnw lts /etc/apt/sources.list /etc/apt/sources.list.d/
   ```
3. Open the file it names, for example `sudo nano /etc/apt/sources.list.d/parrot.list`. Put a `#` in front of the line with `lts`. Save with **Ctrl+O**, Enter, **Ctrl+X**.
4. Run `sudo apt update`. The errors should be gone.

Do not run a full upgrade right after this without a backup: the source called `parrot` now means Parrot 7, and a full upgrade of an older Parrot is a big step.

## C. Linux server without a screen

The same installer. Nothing graphical is needed.

1. Download the ZIP on your own computer, then copy it to the server. In a terminal or PowerShell on your computer, with your own name and the server's address:

   ```sh
   scp office-audit-tracker-main.zip user@192.168.1.10:
   ```
2. Sign in to the server: `ssh user@192.168.1.10`
3. Unpack and install:

   ```sh
   sudo apt install unzip          # only if "unzip" is not found; Fedora and Rocky: sudo dnf install unzip
   unzip office-audit-tracker-main.zip
   cd office-audit-tracker-main
   sudo bash installers/linux/install.sh
   ```
4. Open the address it shows, such as `https://192.168.1.10:8443`, on your own computer.

For those who know: it runs as the systemd service `audit-tracker` under its own account without rights, program in `/opt/audit-tracker`, data in `/var/lib/audit-tracker`.

```sh
systemctl status audit-tracker          # is it running?
sudo systemctl restart audit-tracker    # restart
journalctl -u audit-tracker -n 50       # last messages
sudo audit-tracker --help               # admin commands
```

Keep the server inside the office network. A rented server on the internet is not what the tracker is made for.

## D. Docker on Linux

1. Check that Docker is there: `docker --version` and `docker compose version`. If not, follow [Docker's own steps](https://docs.docker.com/engine/install/), or take [B](#b-linux-desktop), which needs no Docker.
2. Download and unpack the ZIP as in [B](#b-linux-desktop), steps 1 and 2.
3. Run

   ```sh
   sudo bash installers/linux/docker.sh
   ```

   It checks Docker and the ports, writes this computer's name and address into a file `.env`, builds and starts the tracker, and shows the password.
4. Open `https://localhost:8443`.

By hand, the same is: create `.env` as shown in the [README](../README.md#docker), then `sudo docker compose up -d --build`.

| To | Run in the same folder |
|---|---|
| Stop | `sudo docker compose stop` |
| Start | `sudo docker compose up -d` |
| See messages | `sudo docker compose logs --tail 50` |
| Upgrade | Unpack the new ZIP over the folder, then `sudo bash installers/linux/docker.sh` |

`docker compose down -v` **deletes all data**. Never add `-v` unless you want that.

## E. Docker on Windows

Only if you already use Docker Desktop. It needs 8 GB of memory. [A](#a-windows) needs none of this.

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/), restart the PC, start Docker Desktop and wait until it says it is running.
2. Download the ZIP from GitHub, right-click → **Extract All**, and open the extracted folder.
3. Create a text file there called `.env` with these two lines, using your PC's name and address:

   ```
   AUDIT_TRACKER_HOSTNAMES=office-pc,192.168.1.10
   TZ=Asia/Kolkata
   ```

   In Notepad, choose **Save as type: All files**, so that it is not called `.env.txt`.
4. Click the address bar of the folder window, type `cmd` and press Enter. In the black window run:

   ```bat
   docker compose up -d --build
   docker compose exec tracker cat /data/FIRST-LOGIN.txt
   ```
5. Open `https://localhost:8443` and sign in with the password shown.

In Docker Desktop, turn on **Settings → General → Start Docker Desktop when you sign in**. It then starts only after someone signs in to Windows; way A starts without that.

## F. By hand, without an installer

No administrator rights are needed if Python 3.10 or newer is there. The steps for Windows and Linux are in the [README](../README.md#by-hand). It runs until you close the window and does not start with the computer.

On Debian, Ubuntu, Parrot or Kali, `python3 -m venv` may say that `ensurepip is not available`. Then run `sudo apt install python3-venv` first.

## G. VirtualBox

It works like on a real computer. Two things matter: memory and the network.

**Create the machine**

| Setting | Linux server | Linux desktop | Windows 11 |
|---|---|---|---|
| Memory | 1.5 to 2 GB | 4 GB | 4 GB, better 8 GB |
| Processors | 1 | 2 | 2 |
| Disk | 10 GB | 25 GB | 64 GB |

Leave at least half of the real computer's memory to the real computer. Then install the tracker inside the machine with way A, B or C.

**Let other computers reach it.** Switch the machine off, then open **Settings → Network → Adapter 1**:

- **For the office: Bridged Adapter.** The machine gets its own address in the office network. Start it, find the address (`hostname -I` on Linux, `ipconfig` on Windows) and open `https://THAT-ADDRESS:8443` on any computer.
- **Only for trying: NAT.** This is VirtualBox's own choice, with an address like `10.0.2.15` that nobody else can open. Choose **Advanced → Port Forwarding**, add a line with Host Port `8443` and Guest Port `8443`, and open `https://localhost:8443` on the real computer.

If the address changed after you switched the network, run `sudo audit-tracker new-certificate` and `sudo systemctl restart audit-tracker` in the Linux machine.

**For daily use**, remember that the tracker is off whenever the virtual machine is off. The real computer must stay on, and the machine must be started after each restart. Snapshots do not replace backups: set a [second backup folder](../README.md#backup-and-restore).

After a pause the clock inside a machine can be wrong, and downloads then fail with certificate errors. Restart the machine to correct it.

## H. With XAMPP, Apache or nginx

**You do not need this.** The tracker has its own web server on port 8443. XAMPP uses 80, 443 and 3306, so both run on one computer without touching each other. Do not copy the tracker into `htdocs`; it would not run there.

It makes sense only if you already run Apache or nginx and want an address without `:8443`, such as `https://tracker.office`. Apache or nginx then passes visitors on to the tracker. The tracker needs a name or port of its own; it cannot live under a path like `/tracker`.

1. Install the tracker in the normal way.
2. In its `config.json` (Linux `/var/lib/audit-tracker`, Windows `C:\ProgramData\AuditTracker`) set these, then restart the tracker:

   ```json
   "host": "127.0.0.1",
   "http_redirect_port": 0,
   "behind_web_server": true
   ```

   Now only this computer reaches the tracker directly, and the activity log still shows each visitor's real address.
3. Add one of the two files below. Use a certificate of your own, or copy `certificate.crt` and `certificate.key` from the data folder to a place only administrators can read.

**nginx on Linux**, `/etc/nginx/conf.d/audit-tracker.conf`, then `sudo nginx -t && sudo systemctl reload nginx`:

```nginx
server {
    listen 443 ssl;
    server_name tracker.office;
    ssl_certificate     /etc/ssl/tracker/certificate.crt;
    ssl_certificate_key /etc/ssl/tracker/certificate.key;
    client_max_body_size 15m;
    location / {
        proxy_pass https://127.0.0.1:8443;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_read_timeout 120s;
    }
}
```

**Apache on Linux**, `/etc/apache2/conf-available/audit-tracker.conf`, then `sudo a2enmod ssl proxy proxy_http && sudo a2enconf audit-tracker && sudo systemctl restart apache2`:

```apache
<VirtualHost *:443>
    ServerName tracker.office
    SSLEngine on
    SSLCertificateFile    /etc/ssl/tracker/certificate.crt
    SSLCertificateKeyFile /etc/ssl/tracker/certificate.key
    SSLProxyEngine on
    SSLProxyVerify none
    SSLProxyCheckPeerName off
    ProxyPreserveHost On
    ProxyPass        / https://127.0.0.1:8443/
    ProxyPassReverse / https://127.0.0.1:8443/
</VirtualHost>
```

**XAMPP on Windows:** put the same `<VirtualHost>` block at the end of `C:\xampp\apache\conf\extra\httpd-vhosts.conf`, with Windows paths for the certificate. In `C:\xampp\apache\conf\httpd.conf`, remove the `#` before the lines with `mod_proxy.so`, `mod_proxy_http.so` and `mod_ssl.so`. Restart Apache in the XAMPP control panel.

nginx and Apache were tested this way on Debian 12. XAMPP itself was not tested.

## After the installation

1. **Let the office connect:** find the address, reserve it in the router, and turn off sleep. The steps are in the [README](../README.md#let-the-office-connect).
2. **Add everyone** under **Admin → Users and roles**.
3. **Import** the present Excel sheet.
4. **Set a second backup folder** on another drive under **Admin → Backups and system**.

## When something goes wrong

Running any installer again is safe. It checks first, repairs what is missing and keeps your data.

| Message or problem | What to do |
|---|---|
| Linux: apt errors, `NO_PUBKEY`, `404`, `is not signed` | Download version 1.0.4 or newer. The installer no longer uses apt. For Parrot see [above](#parrot-no_pubkey-7a8286af0e81ee4a-or-lts-release--404) |
| `could not download …` | Check the internet and the computer's clock. An office firewall can block `github.com`, `files.pythonhosted.org` and `pypi.org` |
| `administrator rights are needed` | Put `sudo` in front, as shown |
| `sudo: … is not in the sudoers file` | Ask whoever set up the computer, or sign in with that account |
| `installers/linux/install.sh: No such file` | You are in the wrong folder. Run `ls`; you should see `README.md` and `installers`. Go there with `cd` |
| `the tracker did not start` | The lines above it say why. More: `journalctl -u audit-tracker -n 50`, on Windows `C:\ProgramData\AuditTracker\logs\app.log` |
| Linux: it stopped working after a big system upgrade | The system's Python changed. Run the installer again |
| `no systemd here` | You start it yourself with `sudo audit-tracker run`. The installer shows how to start it with the computer |
| Windows: “Windows protected your PC” | **More info → Run anyway** |
| Windows: the antivirus blocks setup | Allow the file, or ask your IT team |
| Another program uses port 8443 | A new installation takes another port by itself; the address at the end is the right one. Later, change `port` in `config.json` and run the installer again |
| It opens on this computer but not on others | Windows: set the network to **Private**. VirtualBox: use **Bridged Adapter**. Another firewall program: allow port 8443 |
| “Your connection is not private” | Expected the first time, see [Remove the browser warning](../README.md#remove-the-browser-warning) |
| Forgot the first password | Linux: `sudo cat /var/lib/audit-tracker/FIRST-LOGIN.txt`. Windows, as administrator: open `C:\ProgramData\AuditTracker\FIRST-LOGIN.txt`. After it was changed: `reset-password admin`, see [Admin commands](../README.md#admin-commands) |
