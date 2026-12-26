# OWASP secure coding check

The app was reviewed against the 14 areas of the OWASP Secure Coding Practices Quick Reference Guide. “Met” means the practice is in the code and tested or read through; gaps are named.

| Area | Result | How |
|---|---|---|
| 1. Input validation | Met | All values are checked on the server in one place (`Model.clean`, with the entry boxes in `entry.py` and the CERT rules in `check_process`): type, length, allowed choices, real dates. Control characters are removed. Redirect targets are limited to this site |
| 2. Output encoding | Met | Jinja escapes everything shown. Excel cells are written as text. The content security policy blocks inline script as a second barrier |
| 3. Authentication and passwords | Met, with gaps | scrypt hashes; same answer for every failed sign-in; lock after 5 failures; at least 8 characters (the office's choice, an admin can raise it), common ones and digits alone refused; one-time passwords expire after 7 days; changing a password needs the current one; users are told about failed sign-ins on their account. **Gaps:** no second factor, and no list of passwords already used before |
| 4. Session management | Met | 256-bit random tokens, new at each sign-in, stored as digests; Secure, HttpOnly, SameSite cookies; ended on sign-out, password change and disabling; idle and total limits; form tokens. **Choice:** the same user may be signed in on several devices |
| 5. Access control | Met | Everything needs sign-in unless listed as open. Roles are read from the database at every request. Admins, HR and the auditor change projects, and only admins and the auditor deal with the AMBAK number; with assigned testers switched on, those are limited per project and per field |
| 6. Cryptography | Met | Only standard libraries; random values from the operating system; the certificate key is readable by the service only |
| 7. Errors and logging | Met | Plain messages with a reference, details only in the server log. Successes and failures are logged. Logs cannot be changed through the app and hold no passwords or session tokens |
| 8. Data protection | Met, with a gap | Low-privilege service account; closed data folder; pages are not cached. **Gap:** the database and backups are not encrypted, so BitLocker is needed |
| 9. Communication | Met | HTTPS by default, TLS 1.2 or newer. HSTS is left out on purpose: with a self-made certificate it would lock people out |
| 10. System configuration | Met | Exact dependency versions with checksums; monthly scan for newly found faults; no debug mode; no version shown to visitors |
| 11. Database | Met | Bound values everywhere; foreign keys; logs protected by triggers; one transaction per change |
| 12. Files | Met | Uploads are read in memory and never stored or run; type, size and unpacked size checked; no file paths from ordinary users. An admin can name the backup folder, and that is logged |
| 13. Memory | Not applicable | Python manages memory. Uploads, rows and request sizes are limited |
| 14. General coding | Met | No `eval`, shell commands or unsafe unpacking in the app; updates of shared data are locked; code scanned by Bandit and Semgrep |

## Found in the review for version 1.0.1 and fixed

| Fault | Effect | Fix |
|---|---|---|
| Odd characters in an address were stored in the activity log | Anyone on the network could make the admin's log export fail | Removed on the way in and again on export |
| Very large numbers in an address | “Something went wrong” page instead of “Not found” | Limited, tested |
| Two people could give two projects the same AMBAK number in the same instant | Duplicate number | The check now happens inside the save |
| Two users could have the same full name | Swapping them on a project was lost, and the history could not tell them apart | Full names are unique; people are compared by account |
| Far-off dates in the activity filter | Error page on Windows | Ignored, tested |
| A file over the limit | The browser showed a lost connection | A readable page |
| One-time passwords never expired | A forgotten note stayed valid | They expire after 7 days |
| Import failed on Python 3.10 | Ubuntu 22.04 users could not import files | Fixed in 1.0, tested on that version |
| By-hand installs on Linux left data files readable by other accounts of that PC | Others with an account there could read them | Files are now private to the account that runs it |
