"use strict";
document.documentElement.classList.add("js");
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

// Menus close when you click elsewhere or press Escape.
document.addEventListener("click", e => $$("details.menu[open]").forEach(d => { if (!d.contains(e.target)) d.open = false; }));
document.addEventListener("keydown", e => {
  if (e.key === "Escape") $$("details.menu[open]").forEach(d => { d.open = false; $("summary", d).focus(); });
  if (e.key === "/" && !e.target.closest("input,textarea,select")) {
    const box = $("#search input[type=search]");
    if (box) { e.preventDefault(); box.focus(); box.select(); }
  }
});

// Search while typing: fetch the same page and swap the list.
const search = $("#search");
if (search) {
  let timer, turn = 0;
  const go = async () => {
    const mine = ++turn;
    const url = new URL(search.action);
    for (const [k, v] of new FormData(search)) if (v) url.searchParams.set(k, v);
    try {
      const r = await fetch(url);
      const page = new DOMParser().parseFromString(await r.text(), "text/html");
      if (mine !== turn) return;
      if (!r.ok || !$("#results", page)) { location.href = url; return; }
      $("#results").replaceWith($("#results", page));
      $("[data-filtered]").href = $("[data-filtered]", page).href;
      history.replaceState(null, "", url);
    } catch { if (mine === turn) location.href = url; }
  };
  search.addEventListener("input", e => { clearTimeout(timer); timer = setTimeout(go, e.target.tagName === "SELECT" ? 0 : 250); });
  search.addEventListener("submit", e => { e.preventDefault(); clearTimeout(timer); go(); });
}

// Click anywhere on a project row.
document.addEventListener("click", e => {
  const row = e.target.closest("tr");
  const link = row && $("a.row", row);
  if (link && !e.target.closest("a,button") && !String(getSelection())) link.click();
});

// Date boxes follow the browser's language, so say the chosen date in words too.
const say = box => {
  let note = box.nextElementSibling;
  if (!note || !note.matches(".said")) {
    note = document.createElement("small");
    note.className = "said";
    box.after(note);
  }
  note.textContent = box.value ? new Date(box.value + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : "";
};
const dates = () => $$("input[type=date]").forEach(say);
document.addEventListener("input", e => { if (e.target.matches("input[type=date]")) say(e.target); });

// Auditors: a name, a role and perhaps own dates for each. The sheet's one text, "Name (Role, dates), Name (Role)", is
// kept in the box behind them.
const crew = box => {
  const least = box.form.dataset.least;
  const make = (tag, set, ...inside) => { const n = Object.assign(document.createElement(tag), set); n.append(...inside); return n; };
  const field = (text, value, set) => {
    const n = make("input", { value, defaultValue: value, autocomplete: "off", ...set });
    n.setAttribute("aria-label", `Auditor ${text}`);
    return n;
  };
  const turn = d => d.split("-").reverse().join("-");        // 2026-07-10 and 10-07-2026
  const team = make("div", { className: "team" });
  const write = () => {
    box.value = $$(".one", team).map(one => {
      const [name, role, start, end] = $$("input", one);
      const what = role.value.replace(/[()]/g, " ").trim();
      const own = start.value && turn(start.value) + (end.value ? ` to ${turn(end.value)}` : "");
      name.required = !!(what || own);
      start.required = !!end.value;
      const inside = [what, own].filter(Boolean).join(", "), who = name.value.replace(/[(),]/g, " ").trim();
      return who + (inside ? ` (${inside})` : "");
    }).map(t => t.trim()).filter(Boolean).join(", ");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const person = (name = "", role = "", start = "", end = "") => {
    const gone = make("button", { type: "button", className: "remove", textContent: "×" });
    gone.setAttribute("aria-label", "Remove this auditor");
    const who = field("name", name, { placeholder: "Name", maxLength: 120 }), what = field("role", role, { placeholder: "Role", maxLength: 120 });
    who.setAttribute("list", "auditor-names");
    what.setAttribute("list", "auditor-roles");
    const day = (text, value) => make("label", {}, text, field(`${text.toLowerCase()} date`, value, { type: "date", min: value || least, max: "2100-12-31" }));
    const own = make("div", { className: "own", hidden: !start }, day("From", start), day("To", end));
    const open = make("button", { type: "button", className: "link", textContent: "Own dates", hidden: !!start });
    open.addEventListener("click", () => { own.hidden = false; open.hidden = true; $("input", own).focus(); });
    const one = make("div", { className: "one" }, who, what, gone, open, own);
    gone.addEventListener("click", () => { one.remove(); if (!$(".one", team)) person(); write(); });
    one.addEventListener("input", write);
    more.before(one);
    return one;
  };
  const more = make("button", { type: "button", className: "link", textContent: "Add another auditor" });
  more.addEventListener("click", () => { $("input", person()).focus(); write(); });
  team.append(more);
  const now = box.value.split(/,(?![^()]*\))/).map(t => t.trim()).filter(Boolean);
  (now.length ? now : [""]).forEach(t => {
    const [, name, inside] = t.match(/^([^()]*)\(([^()]*)\)$/) || [t, t, ""];
    const own = inside.trim().match(/(?:^|,\s*)(\d\d-\d\d-\d{4})(?: to (\d\d-\d\d-\d{4}))?$/);
    person(name.trim(), own ? inside.trim().slice(0, own.index) : inside.trim(), own ? turn(own[1]) : "", own && own[2] ? turn(own[2]) : "");
  });
  box.hidden = true;
  box.after(team);
  if (box.autofocus) $("input", team).focus();
};
$$("input[name=v_auditors]").forEach(crew);
dates();

// More representatives of the auditee.
const addPerson = $("#add-person");
if (addPerson) {
  const all = () => $$(".person", addPerson.parentElement);
  const show = () => all().forEach((p, i, a) => { $(".remove", p).hidden = a.length < 2; });
  addPerson.hidden = false;
  addPerson.addEventListener("click", () => {
    const next = all().at(-1).cloneNode(true);
    $$("input", next).forEach(n => { n.value = ""; });
    addPerson.before(next);
    show();
    $("input", next).focus();
  });
  addPerson.parentElement.addEventListener("click", e => {
    if (!e.target.matches(".remove")) return;
    e.target.closest(".person").remove();
    show();
    addPerson.dispatchEvent(new Event("input", { bubbles: true }));
  });
  show();
}

// One more row for the next audit version.
const body = $("#versions .entry tbody");
if (body && $("form[data-guard]")) {
  const more = $("#add-version"), form = $("form[data-guard]"), { today, least, last, past } = form.dataset;
  const plan = $("#audit_progress");
  const limit = () => {       // today is the server's date, and the server checks all of this too
    if (least === today) return;
    const boxes = $$("[name=v_start]", body);
    const kept = b => b.defaultValue && b.value === b.defaultValue;
    boxes.forEach((b, i) => {
      const planned = plan && plan.value === "Not Started" && i === boxes.length - 1;
      const followUp = past !== "never" && +$("[name=v_no]", b.closest("tr")).value > Math.max(1, last);
      b.min = (planned || followUp) && !kept(b) ? today : least;
    });
    if (past === "always") $$("input[type=date]", form).forEach(b => { b.min = kept(b) ? least : today; });
  };
  if (more) more.hidden = false;
  if (more) more.addEventListener("click", () => {
    const row = body.lastElementChild.cloneNode(true);
    const next = Math.max(0, ...$$("[name=v_no]", body).map(n => +n.value || 0)) + 1;
    $$(".team", row).forEach(t => t.remove());
    $$("input", row).forEach(n => { n.value = n.defaultValue = n.name === "v_no" ? next : ""; });
    $("[name=v_kind]", row).selectedIndex = 1;
    body.append(row);
    crew($("[name=v_auditors]", row));
    $(".team input", row).focus();
    dates();
    limit();
  });
  form.addEventListener("input", limit);
  limit();
}

// "Add next version" continues the numbering in the office's own style.
$$(".add-version").forEach(b => {
  b.hidden = false;
  b.addEventListener("click", () => {
    const box = document.getElementById(b.dataset.for);
    const n = Math.max(0, ...[...box.value.matchAll(/v(?:er(?:sion)?)?\s*\.?\s*(\d+)/gi)].map(m => +m[1])) + 1;
    box.value = (box.value.trimEnd() ? box.value.trimEnd() + "\n" : "") + `Version ${n} - `;
    box.rows = box.value.split("\n").length + 1;
    box.focus();
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
});
$$(".copy-from").forEach(b => {
  b.hidden = false;
  b.addEventListener("click", () => {
    const box = document.getElementById(b.dataset.for);
    box.value = document.getElementById(b.dataset.from).value;
    box.dispatchEvent(new Event("input", { bubbles: true }));
  });
});

// "Not assigned" instead of a value.
$$("input[data-none]").forEach(b => {
  const box = document.getElementById(b.dataset.none);
  const set = () => { box.disabled = b.checked; };
  b.addEventListener("change", set);
  set();
});

// Copy a value into the AMBAK portal. Without a secure address the browser offers no clipboard, so the button stays hidden.
if (navigator.clipboard) $$("button.copy").forEach(b => {
  b.hidden = false;
  b.addEventListener("click", async () => {
    await navigator.clipboard.writeText(b.previousElementSibling.textContent.trim());
    b.textContent = "Copied";
    setTimeout(() => { b.textContent = "Copy"; }, 1500);
  });
});

// Do not lose typing by leaving the page.
const guard = $("form[data-guard]");
if (guard) {
  let dirty = false;
  guard.addEventListener("input", () => { dirty = true; });
  guard.addEventListener("submit", () => { dirty = false; });
  addEventListener("beforeunload", e => { if (dirty) e.preventDefault(); });
}

// Fields page: show only what fits the chosen kind.
const kind = $("#type");
if (kind) {
  const show = () => $$("[data-when]").forEach(el => { el.hidden = el.dataset.when !== kind.value; });
  kind.addEventListener("change", show);
  show();
}

// Say so before sending a file that is too large.
const file = $("#file");
if (file) file.addEventListener("change", () => {
  const big = file.files[0] && file.files[0].size > 10 * 1024 * 1024;
  file.setCustomValidity(big ? "This file is larger than 10 MB." : "");
  if (big) file.reportValidity();
});

// One click is enough.
document.addEventListener("submit", e => {
  if (e.target === search || e.defaultPrevented) return;
  setTimeout(() => $$("button:not([data-again])", e.target).forEach(b => { b.disabled = true; }));
});
addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
