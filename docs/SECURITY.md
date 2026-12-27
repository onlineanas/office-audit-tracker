# Security test report

Version 1.0.4, tested 27 December 2026; the attack scan is from version 1.0.3. Version 1.0.4 changed the installers and added one setting that is off by default. The tests run with `python -m pytest`; the code scans run with them on GitHub, and the attack scan in the workflow `Attack scan`.

| Threat | Protection | How it was tested | Result |
|---|---|---|---|
| Unauthorised access | Sign-in on every page; the server checks the role on every request | Every page and action opened without signing in and with each lower role. A new page without a permission test fails the build | Pass |
| Staff changing what they may not | A viewer changes nothing and cannot export; HR cannot enter the AMBAK number or clear a change that CERT does not have; only admins reach users, fields and logs | Forged forms for forbidden actions and fields, for each role | Pass |
| Password guessing | scrypt hashes; at least 8 characters, which an admin can raise; common passwords and digits alone refused; 5 failures lock the account for 5 minutes, 30 lock the address | Repeated wrong sign-ins, also from another address, and the time limit | Pass |
| Simple guessing programs | A small sum after 2 wrong tries for that name or address. The server keeps the answer, takes it once within 5 minutes and checks it before the password. A wrong answer counts as a wrong try; an unanswered, used or expired question does not, and the password is not looked at. It is asked for made-up names too | Missing, wrong, reused, expired and borrowed answers, and requests sent without the page | Pass |
| Finding valid usernames | Same answer for unknown and known names | Compared both answers | Pass |
| Guide without sign-in | The page `How to use` is fixed text | Holds no client data, folder or version number; nothing else opens without signing in | Pass |
| SQL injection | Values are bound, never pasted into SQL | Attack strings in sign-in, search, sort, filters, project fields and the log filter | Pass |
| Script injection | Output is escaped; the content security policy allows no inline script | Attack strings in names, fields, field labels, imports and addresses, checked on every page | Pass |
| Forged requests | Form token tied to the session; SameSite cookies | Missing, wrong and another user's token | Pass |
| Stolen or old session | Random token stored only as a digest; ended on sign-out, password change and disabling; 8 h idle and 24 h total limit | Replayed old cookies | Pass |
| Excel formula injection | User text is written as text | Exported values starting with `=`, `+`, `-` and `@` | Pass |
| Harmful uploads | Size limits, unpacked-size limit, XML entities refused | Zip bomb, entity attack, damaged, empty and wrong file types | Pass |
| Log tampering | The database refuses to change or delete log and history rows | Update, delete and replace on both tables | Pass |
| Passwords in logs | Form contents are not logged; secrets in addresses are hidden; unknown usernames are shortened | Searched the whole database and log files after typing passwords in wrong places | Pass |
| Reading files | Only the static folder is served | Path tricks for the database, key and settings | Pass |
| Eavesdropping | HTTPS with TLS 1.2 or newer, on by default | Real server with certificate check; old TLS refused | Pass |
| Holding the server up | Time limits; TLS set-up cannot block other visitors | Silent connections and garbage while others work | Pass |

Code scans: `pip-audit` on the exact dependency versions found no known vulnerabilities, Semgrep (OWASP Top Ten, Python, Flask, JavaScript and secrets rules) found nothing, and `bandit` gave two notes, reviewed and harmless: an empty default and the demo password.

## Attack scan

OWASP ZAP attacked the running tracker as a signed-in admin on 26 December 2026. The last run, on the program code of version 1.0.3, made about 32,000 requests.

- **Found and fixed:** two backups started in the same second wrote to the same temporary file, so one failed with an error page. Backups now wait for each other (`test_backups_at_the_same_moment`). Three missing browser protection headers were added.
- **Last run:** no server errors. ZAP listed the first two alerts below as high; the third came up in an earlier run. A low one names an internal network address, which is the scope of a made-up demo project. Each was checked by hand and is a false alarm:

| Alert | Why it is not a fault | Test |
|---|---|---|
| Stored script, downloading a backup | The backup file contains the text that was typed. It is sent as a download with type sniffing off, so a browser does not run it | `test_a_downloaded_backup_is_never_shown_as_a_page` |
| Path traversal, saving a user | ZAP saved the word `save` as a person's name. No file is opened on that page | `test_saving_a_user_takes_every_value_as_text` |
| SQL injection, saving a user | ZAP changed the Active box, where every value except 1 means off, so different texts gave the same page. The value never becomes part of the SQL | `test_saving_a_user_takes_every_value_as_text` |

The workflow lets only these through, for these addresses and boxes. Any other medium or high alert, or a server error, fails it. The scan used plain HTTP on the test machine, so HTTPS has its own test above. It ran as an admin; the permissions of the other roles are covered by the tests above.

## What this does not cover

- This is automated testing by the author of the code, not an independent penetration test.
- An administrator of the PC can open the database file directly and could replace it. Limit who has administrator rights and keep the second backup elsewhere.
- The database and backups are not encrypted. Turn on BitLocker.
- Someone who knows a username can keep that account locked by failing on purpose. An admin can see the address in the activity log.
- Requests too broken to be read as HTTP are dropped by the web server and are not in the activity log. Page styles, icons and the health check are left out of it too.
- The sum at sign-in is simple on purpose. It stops ready-made scripts, but a program written for this tracker can solve it. The limits of 5 wrong tries per account and 30 per address are the real protection.
- There is no second sign-in factor. Keep the tracker off the internet.
- The activity log is kept forever. At about 0.5 KB per request this is small, but decide how long the office wants to keep it.
