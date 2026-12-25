# Security test report

Version 1.0.1, tested 26 December 2026. The tests run with `python -m pytest`; the code scans run with them on GitHub, and the attack scan in the workflow `Attack scan`.

| Threat | Protection | How it was tested | Result |
|---|---|---|---|
| Unauthorised access | Sign-in on every page; the server checks the role on every request | Every page and action opened without signing in and with each lower role. A new page without a permission test fails the build | Pass |
| Staff changing what they may not | The role Others changes nothing; HR cannot enter the AMBAK number or clear a change that CERT does not have; only admins reach users, fields and logs | Forged forms for forbidden actions and fields, for each role | Pass |
| Password guessing | scrypt hashes; at least 12 characters; 5 failures lock the account for 5 minutes, 30 lock the address | Repeated wrong sign-ins, also from another address, and the time limit | Pass |
| Finding valid usernames | Same answer for unknown and known names | Compared both answers | Pass |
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

Also run: `pip-audit` on the exact dependency versions (no known vulnerabilities) and `bandit` on the code (three notes, reviewed and harmless: listening on the office network is intended, an empty default, and the demo password).

## What this does not cover

- This is automated testing by the author of the code, not an independent penetration test.
- An administrator of the PC can open the database file directly and could replace it. Limit who has administrator rights and keep the second backup elsewhere.
- The database and backups are not encrypted. Turn on BitLocker.
- Someone who knows a username can keep that account locked by failing on purpose. An admin can see the address in the activity log.
- Requests too broken to be read as HTTP are dropped by the web server and are not in the activity log. Page styles, icons and the health check are left out of it too.
- There is no second sign-in factor. Keep the tracker off the internet.
- The activity log is kept forever. At about 0.5 KB per request this is small, but decide how long the office wants to keep it.
