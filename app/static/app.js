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
dates();

// One more row for the next audit version.
const body = $("#versions .entry tbody");
if (body && $("form[data-guard]")) {
  const more = $("#add-version");
  const plan = $("#audit_progress");
  const limit = () => {       // a planned start cannot be in the past; the server checks it too
    const now = new Date(), today = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    const boxes = $$("[name=v_start]", body);
    boxes.forEach((b, i) => {
      const planned = plan && plan.value === "Not Started" && i === boxes.length - 1 && (!b.defaultValue || b.value !== b.defaultValue);
      b.min = planned ? today : "1990-01-01";
    });
  };
  if (more) more.hidden = false;
  if (more) more.addEventListener("click", () => {
    const row = body.lastElementChild.cloneNode(true);
    const next = Math.max(0, ...$$("[name=v_no]", body).map(n => +n.value || 0)) + 1;
    $$("input", row).forEach(n => { n.value = n.defaultValue = n.name === "v_no" ? next : ""; });
    body.append(row);
    $("[name=v_auditors]", row).focus();
    dates();
    limit();
  });
  $("form[data-guard]").addEventListener("input", limit);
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
