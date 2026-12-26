"""Project records: validation, saving with history, searching."""
import json
import re

from .dates import parse_date, show_date, version_events
from .db import meta, now, set_meta, tx

LIMITS = {"text": 300, "suggest": 300, "choice": 100, "date": 40, "long": 5000, "versions": 5000}
CUSTOM_GROUP = "More details"
NUMBER, AMBAK = "ambak_audit_number", "ambak_status"
FROM_CERT = {NUMBER, AMBAK, "certificate_status", "certificate_number"}     # known only after a project is registered
NOT_FOR_CERT = FROM_CERT | {"overall_status", "remarks", "stage", "testers"}      # a change here needs no new upload
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


# Where a project stands with CERT, as fixed SQL.
CLOSED = "(COALESCE(json_extract(p.data,'$.ambak_status'),'')='Finalized')"
STOPPED = {"On Hold": "hold", "Revoked": "revoked"}      # overall status: what the row is called on the screens
HALTED = "(NOT " + CLOSED + " AND COALESCE(json_extract(p.data,'$.overall_status'),'') IN ('On Hold','Revoked'))"
NEW = f"(NOT {CLOSED} AND NOT {HALTED} AND json_extract(p.data,'$.ambak_audit_number') IS NULL)"
CHANGED = "(p.to_upload!='[]')"                 # only projects with a number get these marks, closed ones too
STEPS = {"to_register": NEW, "to_update": CHANGED, "at_cert": f"(NOT {CLOSED} AND NOT {HALTED} AND NOT {NEW} AND NOT {CHANGED})", "closed": f"({CLOSED} AND NOT {CHANGED})",
         "scheduled": f"(NOT {CLOSED} AND NOT {HALTED} AND json_extract(p.data,'$.audit_progress')='Not Started')",
         "ready": f"(NOT {CLOSED} AND NOT {NEW} AND NOT {CHANGED} AND json_extract(p.data,'$.overall_status')='Completed')",
         "hold": f"({HALTED} AND json_extract(p.data,'$.overall_status')='On Hold')",
         "revoked": f"({HALTED} AND json_extract(p.data,'$.overall_status')='Revoked')",
         "register_now": f"({NEW} AND COALESCE(p.start_date,'')<=?)"}        # the only one with a value to bind: today


class Conflict(Exception):
    """Someone else changed the same fields first. .theirs maps field to their value."""
    def __init__(self, theirs, version, who):
        super().__init__("conflict")
        self.theirs, self.version, self.who = theirs, version, who


class Duplicate(Exception):
    """Another project already uses a value that has to be unique."""
    def __init__(self, key, pid):
        super().__init__("duplicate")
        self.key, self.pid = key, pid


def clean_text(value):
    """Drop characters that no one can type and that Excel refuses."""
    return _CONTROL.sub("", str(value))


class Model:
    def __init__(self, stages, fields, assign=False, managers_register=False, no_past_dates="always"):
        self.stages, self.base, self.assign, self.managers_register = stages, fields, assign, managers_register
        self.no_past_dates = no_past_dates      # "always", "new" (new projects and new follow-ups only) or "never"
        self._use([], {})

    def _use(self, custom, labels):
        self.fields = self.base + custom
        self.by_key = {f["key"]: f for f in self.fields}
        self.tester_keys = {f["key"] for f in self.fields if f.get("tester_edit")} | ({"stage"} if self.stages else set())
        self.labels = labels
        self.sheet = [f for f in self.fields if f.get("header")]            # the office columns, then fields added in the app
        self.extra = [f for f in self.fields if not f.get("header")]

    def load_custom(self, con):
        """Add the optional fields that admins created in the app. Hidden ones keep their name for the history."""
        custom, labels = [], {}
        for r in con.execute("SELECT * FROM custom_fields ORDER BY id"):
            key = f"custom_{r['id']}"
            labels[key] = r["label"]
            if r["active"]:
                f = {"key": key, "label": r["label"], "header": r["label"], "type": r["type"], "group": CUSTOM_GROUP,
                     "custom": True, "tester_edit": bool(r["tester_edit"])}
                if r["type"] == "choice":
                    f["options"] = json.loads(r["options"])
                if r["calendar"]:
                    f["calendar"] = "date"
                custom.append(f)
        self._use(custom, labels)

    def label(self, key):
        return {"stage": "Stage", "testers": "Assigned testers"}.get(key) or \
            self.by_key.get(key, {}).get("label") or self.labels.get(key) or key.replace("_", " ").capitalize()

    def show(self, key, value):
        return show_date(value) if self.by_key.get(key, {}).get("type") == "date" else (value or "")

    def title(self, data):
        """What to call a project. The client stands in while the project has no name of its own."""
        name = data.get("project_name")
        return name if name and name != self.by_key["project_name"].get("none") else data.get("client_name") or name or ""

    def groups(self):
        out = {}
        for f in self.fields:
            out.setdefault(f["group"], []).append(f)
        return out

    @property
    def version_keys(self):
        """Fields with one line per audit version."""
        return [f["key"] for f in self.base if f["type"] == "versions"]

    def next_version(self, values):
        """The values with a new version line started in every version-wise field."""
        lines = "\n".join(values.get(k) or "" for k in self.version_keys)
        n = max([int(m) for m in re.findall(r"(?i)\bv(?:er(?:sion)?)?\s*\.?\s*(\d{1,3})\b", lines)], default=0) + 1
        restart = {"audit_progress": "Not Started", "overall_status": "Ongoing"}
        if values.get(AMBAK) == "Finalized":
            restart[AMBAK] = "Added"        # a closed project opens again
        return {**values, **restart, **{k: f"{values.get(k) or ''}\nVersion {n} - ".lstrip("\n") for k in self.version_keys}}

    # ---------- validation ----------
    def clean_value(self, f, raw):
        """Return (value, error)."""
        if f["type"] == "date":
            if raw is None or str(raw).strip() == "":
                return "", None
            d = parse_date(raw)
            return (d.isoformat(), None) if d else \
                ("", f"“{str(raw)[:40]}” is not a date. Use day-month-year, like 14-07-2026.")
        text = clean_text(raw if raw is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if f["type"] in ("text", "suggest", "choice"):
            text = re.sub(r"\s*\n\s*", " ", text)
        if len(text) > LIMITS[f["type"]]:
            return text, f"Too long: {len(text)} characters, the limit is {LIMITS[f['type']]}."
        if text and f.get("aliases"):
            text = next((v for k, v in f["aliases"].items() if k.casefold() == text.casefold()), text)
        if f.get("none") and text.casefold() == f["none"].casefold():
            return f["none"], None          # left out on purpose
        if text and f.get("options"):
            match = next((o for o in f["options"] if o.casefold() == text.casefold()), None)
            if match:
                text = match
            elif f["type"] == "choice":
                return text, f"“{text[:40]}” is not one of: {', '.join(f['options'])}."
        return text, None

    def clean(self, raw, keys=None):
        """Validate the given raw values. Returns (values, errors) for `keys` (default: every field)."""
        values, errors = {}, {}
        for f in self.fields:
            if keys is not None and f["key"] not in keys:
                continue
            values[f["key"]], err = self.clean_value(f, raw.get(f["key"]))
            if err:
                errors[f["key"]] = err
            elif f.get("required") and not values[f["key"]]:
                errors[f["key"]] = "This is needed."
        return values, errors

    def notes(self, values):
        """Things worth a second look that do not stop saving."""
        out = []
        for f in self.fields:
            if f.get("calendar") in ("period", "report"):
                _, problems = version_events(values.get(f["key"], ""), f["calendar"])
                out += [f"{f['label']}: {p}" for p in problems]
        return out

    # ---------- derived data ----------
    def events(self, values):
        out = []
        for f in self.fields:
            mode, value = f.get("calendar"), values.get(f["key"])
            if not mode or not value:
                continue
            if mode == "date":
                out.append((value, f["key"], f["label"].removesuffix(" Date")))
            else:
                out += [(d, f["key"], label) for d, label in version_events(value, mode)[0]]
        return out

    def _index(self, con, pid, values, stage):
        """Refresh the search text and calendar entries of one project."""
        names = tester_names(con, pid)
        words = [stage, names]
        for f in self.fields:
            v = values.get(f["key"])
            if v:
                words.append(v)
                if f["type"] == "date":
                    y, m, d = v.split("-")
                    words += [f"{d}-{m}-{y}", f"{d}/{m}/{y}", show_date(v)]
        starts = [d for d, label in version_events(values.get("auditing_period"), "period")[0] if label.endswith("starts")]
        con.execute("UPDATE projects SET search_text=?, start_date=? WHERE id=?",
                    ("\n".join(words).casefold(), starts[-1] if starts else None, pid))
        con.execute("DELETE FROM events WHERE project_id=?", (pid,))
        con.executemany("INSERT INTO events VALUES(?,?,?,?)", [(pid, *e) for e in self.events(values)])

    def reindex_field(self, con, key):
        for r in con.execute("SELECT id,data,stage FROM projects WHERE json_extract(data,?) IS NOT NULL", (f"$.{key}",)).fetchall():
            self._index(con, r["id"], json.loads(r["data"]), r["stage"])

    def reindex_user(self, con, user_id):
        for r in con.execute("SELECT p.id,p.data,p.stage FROM projects p JOIN project_testers t ON t.project_id=p.id "
                             "WHERE t.user_id=?", (user_id,)).fetchall():
            self._index(con, r["id"], json.loads(r["data"]), r["stage"])

    # ---------- saving ----------
    def duplicate_of(self, con, values, ignore_id=0):
        """(field, project id) when a unique field is already used."""
        for f in self.fields:
            v = values.get(f["key"])
            if f.get("unique") and v:
                row = con.execute("SELECT id FROM projects WHERE id!=? AND lower(json_extract(data,?))=lower(?)",
                                  (ignore_id, f"$.{f['key']}", v)).fetchone()
                if row:
                    return f["key"], row["id"]
        return None

    def same_code(self, con, pid, values):
        """A hint, not an error: one code can cover several audits."""
        code = values.get("project_code")
        rows = con.execute("SELECT id FROM projects WHERE id!=? AND archived=0 AND lower(json_extract(data,'$.project_code'))=lower(?) LIMIT 3",
                           (pid, code)).fetchall() if code and code != self.by_key["project_code"].get("none") else []
        return f"The project code {code} is also used by project {', '.join(str(r['id']) for r in rows)}" if rows else None

    def add(self, con, user, values, stage, tester_ids=(), action="added"):
        """Insert one project. The caller holds the transaction."""
        t = now()
        data = {k: v for k, v in values.items() if v}
        pid = con.execute(
            "INSERT INTO projects(data,stage,search_text,created_at,created_by,updated_at,updated_by) VALUES(?,?,'',?,?,?,?)",
            (json.dumps(data, ensure_ascii=False), stage, t, user["id"], t, user["id"])).lastrowid
        con.executemany("INSERT INTO project_testers VALUES(?,?)", [(pid, u) for u in tester_ids])
        self._index(con, pid, data, stage)
        if data.get(NUMBER):
            self._set_uploaded(con, pid, 1, data)
        first = {**data, "stage": stage, "testers": tester_names(con, pid)}
        con.execute("INSERT INTO changes(project_id,version,user_id,user_name,at,action,new) VALUES(?,1,?,?,?,?,?)",
                    (pid, user["id"], user["full_name"], t, action, json.dumps(first, ensure_ascii=False)))
        return pid

    def update(self, con, user, pid, base_version, new, tester_ids=None):
        """Save changed fields. `new` may hold 'stage'. Returns the list of changed field labels.

        If somebody saved in between, untouched fields keep their change; a clash on the same field raises Conflict.
        """
        with tx(con):
            p = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
            old = {**json.loads(p["data"]), "stage": p["stage"], "testers": tester_names(con, pid)}
            new = dict(new)
            if tester_ids is not None:
                new["testers"] = names_of(con, tester_ids)
            if base_version != p["version"]:
                since = con.execute("SELECT * FROM changes WHERE project_id=? AND version>? AND field IS NOT NULL ORDER BY id",
                                    (pid, base_version)).fetchall()
                base, who = {}, set()
                for c in since:
                    base.setdefault(c["field"], c["old"])
                clash = {}
                for key, was in base.items():
                    if key not in new or new[key] == old.get(key, ""):
                        continue
                    if new[key] == was:                 # untouched here: keep the other person's value
                        new[key] = old.get(key, "")
                        if key == "testers":
                            tester_ids = None
                    else:
                        clash[key] = old.get(key, "")
                        who |= {c["user_name"] for c in since if c["field"] == key}
                if clash:
                    raise Conflict(clash, p["version"], ", ".join(sorted(who)))
            changed = [k for k, v in new.items() if (v or "") != (old.get(k) or "")]
            if tester_ids is not None and "testers" not in changed:
                now_on = {r[0] for r in con.execute("SELECT user_id FROM project_testers WHERE project_id=?", (pid,))}
                if set(tester_ids) != now_on:       # different people who share a name
                    changed.append("testers")
            if not changed:
                return []
            dup = self.duplicate_of(con, {k: new[k] for k in changed}, pid)
            if dup:
                raise Duplicate(*dup)
            registered = NUMBER in changed and new[NUMBER] and not old.get(NUMBER)
            if registered and AMBAK not in changed and old.get(AMBAK) in (None, "", "Not Included"):
                new[AMBAK] = "Added"        # CERT gave a number, so it is on the platform
                changed.append(AMBAK)
            t, version = now(), p["version"] + 1
            data = {k: v for k, v in {**json.loads(p["data"]), **{k: new[k] for k in changed}}.items()
                    if v and k not in ("stage", "testers")}
            stage = new.get("stage", p["stage"])
            con.execute("UPDATE projects SET data=?,stage=?,version=?,updated_at=?,updated_by=? WHERE id=?",
                        (json.dumps(data, ensure_ascii=False), stage, version, t, user["id"], pid))
            if tester_ids is not None and "testers" in changed:
                con.execute("DELETE FROM project_testers WHERE project_id=?", (pid,))
                con.executemany("INSERT INTO project_testers VALUES(?,?)", [(pid, u) for u in tester_ids])
            self._index(con, pid, data, stage)
            con.executemany(
                "INSERT INTO changes(project_id,version,user_id,user_name,at,action,field,old,new) VALUES(?,?,?,?,?,'changed',?,?,?)",
                [(pid, version, user["id"], user["full_name"], t, k, old.get(k) or "", new[k] or "") for k in changed])
            # The first number, and closing, mean that CERT has the details as this person saw them.
            # What someone else changed after they opened the page stays marked.
            seen = version if base_version == p["version"] else base_version
            closing = AMBAK in changed and new[AMBAK] == "Finalized"
            self._set_uploaded(con, pid, None if not data.get(NUMBER) else seen if registered or closing else p["cert_version"], data)
        return [self.label(k) for k in changed]

    def set_archived(self, con, user, pid, archived):
        with tx(con):
            p = con.execute("SELECT version,archived FROM projects WHERE id=?", (pid,)).fetchone()
            if bool(p["archived"]) == archived:
                return
            t = now()
            con.execute("UPDATE projects SET archived=?,version=version+1,updated_at=?,updated_by=? WHERE id=?",
                        (int(archived), t, user["id"], pid))
            con.execute("INSERT INTO changes(project_id,version,user_id,user_name,at,action) VALUES(?,?,?,?,?,?)",
                        (pid, p["version"] + 1, user["id"], user["full_name"], t, "archived" if archived else "restored"))

    # ---------- uploads to CERT ----------
    @staticmethod
    def state(p):
        """The colour of the row."""
        if p["data"].get(AMBAK) == "Finalized":
            return "closed"
        return STOPPED.get(p["data"].get("overall_status")) or ("scheduled" if p["data"].get("audit_progress") == "Not Started" else "")

    def colour(self, p, today):
        """The colour of the row in the list. A change CERT does not have yet wins, so it is never hidden."""
        state = self.state(p)
        due = not p["data"].get(NUMBER) and state not in ("closed", *STOPPED.values()) and (p["start_date"] or "") <= today.isoformat()
        return state if self.stages else "pending" if p["to_upload"] else "new" if due else state

    def missing(self, values):
        """Details CERT needs that are not filled in yet."""
        return [f["label"] for f in self.base if f.get("cert") and not values.get(f["key"])]

    def fill_start_dates(self, con):
        """Once, for projects saved before 1.0.1."""
        if meta(con, "start_dates"):
            return
        with tx(con):
            for r in con.execute("SELECT id,data,stage FROM projects").fetchall():
                self._index(con, r["id"], json.loads(r["data"]), r["stage"])
            set_meta(con, "start_dates", "1")

    def changed_since(self, con, pid, version, data):
        """{office column: value at the last upload} for those that differ now."""
        if version is None:
            return {}
        was = {}
        for c in con.execute("SELECT field,old FROM changes WHERE project_id=? AND version>? AND field IS NOT NULL ORDER BY id", (pid, version)):
            was.setdefault(c["field"], c["old"])
        # CERT hears of a project that was put on hold, revoked or resumed, but not of its other statuses.
        stopped = {was.get("overall_status"), data.get("overall_status")} & set(STOPPED)
        return {f["key"]: was[f["key"]] for f in self.base if f["key"] in was and (f["key"] not in NOT_FOR_CERT or stopped and f["key"] == "overall_status")
                and (data.get(f["key"]) or "") != (was[f["key"]] or "")}

    def _set_uploaded(self, con, pid, version, data):
        con.execute("UPDATE projects SET cert_version=?, to_upload=? WHERE id=?",
                    (version, json.dumps(list(self.changed_since(con, pid, version, data))), pid))

    def uploaded(self, con, user, pid, version):
        """The details as they were at `version` are now at CERT. Anything changed after that stays marked."""
        with tx(con):
            p = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
            data, t = json.loads(p["data"]), now()
            if not data.get(NUMBER) or not (p["cert_version"] or 0) < version <= p["version"] or p["to_upload"] == "[]":
                return False
            con.execute("INSERT INTO changes(project_id,version,user_id,user_name,at,action) VALUES(?,?,?,?,?,'uploaded')",
                        (pid, p["version"] + 1, user["id"], user["full_name"], t))
            con.execute("UPDATE projects SET version=version+1,updated_at=?,updated_by=? WHERE id=?", (t, user["id"], pid))
            self._set_uploaded(con, pid, version, data)
        return True

    def upload_counts(self, con, today):
        """How many projects are in each step of the handover to CERT."""
        sums = ", ".join(f"COALESCE(SUM({s}),0)" for s in STEPS.values())
        r = con.execute(f"SELECT COUNT(*), {sums} FROM projects p WHERE archived=0", (today.isoformat(),)).fetchone()  # nosec B608
        return dict(zip(["", *STEPS], r, strict=True))

    # ---------- searching ----------
    def query(self, user, args, today):
        """Build (FROM/WHERE sql, params, ORDER BY) from the page filters. All values are bound."""
        where, params = [], [user["id"], user["id"], user["baseline"]]
        view = args.get("view", "")
        where.append("p.archived=?")
        params.append(1 if view == "archived" else 0)
        for word in args.get("q", "").casefold().split()[:12]:
            where.append("p.search_text LIKE ? ESCAPE '\\'")
            params.append("%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if args.get("stage") in self.stages:
            where.append("p.stage=?")
            params.append(args["stage"])
        if self.assign and args.get("tester", "").isdecimal():
            where.append("EXISTS(SELECT 1 FROM project_testers t WHERE t.project_id=p.id AND t.user_id=?)")
            params.append(int(args["tester"][:12]))
        if view == "mine" and self.assign:
            where.append("EXISTS(SELECT 1 FROM project_testers t WHERE t.project_id=p.id AND t.user_id=?)")
            params.append(user["id"])
        elif view == "new":
            where.append("unread")
        elif view in STEPS:
            where.append(STEPS[view])
            params += [today.isoformat()] if view == "register_now" else []
        # Every condition above is fixed text; anything typed by a user is in params.
        sql = ("FROM (SELECT p.*, u.full_name AS updated_name, EXISTS(SELECT 1 FROM changes c WHERE c.project_id=p.id "
               "AND c.user_id!=? AND c.id > MAX(COALESCE((SELECT change_id FROM seen WHERE user_id=? AND project_id=p.id),0),?)) AS unread "
               "FROM projects p JOIN users u ON u.id=p.updated_by) p WHERE " + " AND ".join(where))  # nosec B608
        direction = "ASC" if args.get("dir") == "asc" else "DESC"
        sort = args.get("sort", "")
        if sort == "stage" and self.stages:
            order = "CASE p.stage " + " ".join(f"WHEN ? THEN {i}" for i in range(len(self.stages))) + f" END {direction}, p.id DESC"
            return sql, params, order, list(self.stages)
        if sort in self.by_key:         # a known key, already checked to be plain letters
            col = f"json_extract(p.data,'$.{sort}')"
            return sql, params, f"{col} IS NULL, {col} COLLATE NOCASE {direction}, p.id DESC", []
        if sort == "start":
            return sql, params, f"p.start_date {direction}, p.id", []
        if sort == "updated":
            return sql, params, f"p.updated_at {direction}, p.id {direction}", []
        return sql, params, "p.id " + ("ASC" if sort == "id" and direction == "ASC" else "DESC"), []

    def search(self, con, user, args, today, limit=None, offset=0):
        sql, params, order, order_params = self.query(user, args, today)
        page = " LIMIT ? OFFSET ?" if limit else ""
        rows = con.execute(f"SELECT p.* {sql} ORDER BY {order}{page}",  # nosec B608 - fixed text, bound values
                           [*params, *order_params, *([limit, offset] if limit else [])]).fetchall()
        testers = {}
        for t in con.execute("SELECT t.project_id, u.full_name FROM project_testers t JOIN users u ON u.id=t.user_id ORDER BY u.full_name"):
            testers.setdefault(t["project_id"], []).append(t["full_name"])
        return [{**dict(r), "data": json.loads(r["data"]), "testers": testers.get(r["id"], []),
                 "to_upload": json.loads(r["to_upload"])} for r in rows]

    def count(self, con, user, args, today):
        sql, params, _, _ = self.query(user, args, today)
        return con.execute(f"SELECT COUNT(*) {sql}", params).fetchone()[0]  # nosec B608

    def stage_counts(self, con, user, args, today):
        sql, params, _, _ = self.query(user, {**args, "stage": ""}, today)
        found = dict(con.execute(f"SELECT p.stage, COUNT(*) {sql} GROUP BY p.stage", params).fetchall())  # nosec B608
        return [(s, found.get(s, 0)) for s in self.stages]


def tester_names(con, pid):
    return ", ".join(r[0] for r in con.execute(
        "SELECT u.full_name FROM project_testers t JOIN users u ON u.id=t.user_id WHERE t.project_id=? "
        "ORDER BY u.full_name COLLATE NOCASE", (pid,)))


def names_of(con, ids):
    marks = ",".join("?" * len(ids))
    return ", ".join(r[0] for r in con.execute(
        f"SELECT full_name FROM users WHERE id IN ({marks}) ORDER BY full_name COLLATE NOCASE", list(ids)))  # nosec B608


def mark_seen(con, user_id, pid=None):
    """Remember that this user has seen everything so far, for one project or for all."""
    top = con.execute("SELECT COALESCE(MAX(id),0) FROM changes").fetchone()[0]
    if pid is None:
        con.execute("UPDATE users SET baseline=? WHERE id=?", (top, user_id))
    else:
        con.execute("INSERT INTO seen VALUES(?,?,?) ON CONFLICT(user_id,project_id) DO UPDATE SET change_id=excluded.change_id",
                    (user_id, pid, top))
