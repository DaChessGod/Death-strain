// Claude-written. The Model page: the model documentation (engine/deathstrain/model_doc.py, also docs/model.md).
// The text and every number come from the engine through game_api.model_doc(), so the page cannot drift from the code.
// Other screens link here with: document.dispatchEvent(new CustomEvent("model", { detail: { section: "tax", tag: "A-TAX-CAP" } })).
import { $ } from "./ui.js";

let doc = null;
const esc = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
// The generated text uses only <sub>, <sup>, &nbsp; and &#NNN; (exam notation): let those through, escape everything else.
const keep = (t) => t.replace(/&lt;(\/?)(sub|sup)&gt;/g, "<$1$2>").replace(/&amp;(nbsp|#\d+);/g, "&$1;");

/** Inline: **bold**, *italic*, `code`. Tag IDs (A-XXX-YYY) that are in the register become links to their row. */
function inline(t, known) {
  const parts = t.split(/(`[^`]+`)/);
  return parts.map((p) => {
    if (p.startsWith("`") && p.endsWith("`") && p.length > 2) return `<code>${esc(p.slice(1, -1))}</code>`;
    let h = keep(esc(p));
    h = h.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>");
    return h.replace(/\bA-[A-Z0-9]+(?:-[A-Z0-9]+)+/g, (m) => known.has(m) ? `<a href="#" class="tag" data-tag="${m}">${m}</a>` : m);
  }).join("");
}

/** Block level: paragraphs, bullet lists and pipe tables. */
function markdown(md, known) {
  const out = [], lines = md.split("\n");
  for (let i = 0; i < lines.length;) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (l.startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++]);
      const cells = (r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const [head, , ...body] = rows;
      out.push(`<div class="mtable"><table><thead><tr>${cells(head).map((c) => `<th>${inline(c, known)}</th>`).join("")}</tr></thead><tbody>${
        body.map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c, known)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
    } else if (l.startsWith("- ")) {
      const items = [];
      while (i < lines.length && lines[i].startsWith("- ")) items.push(lines[i++].slice(2));
      out.push(`<ul>${items.map((x) => `<li>${inline(x, known)}</li>`).join("")}</ul>`);
    } else if (l.startsWith("&nbsp;&nbsp;&nbsp;")) {
      out.push(`<p class="formula">${inline(l.replace(/^(&nbsp;)+/, ""), known)}</p>`); i++;
    } else {
      const para = [];
      while (i < lines.length && lines[i].trim() && !lines[i].startsWith("|") && !lines[i].startsWith("- ") && !lines[i].startsWith("&nbsp;")) para.push(lines[i++]);
      out.push(`<p>${inline(para.join(" "), known)}</p>`);
    }
  }
  return out.join("");
}

const badge = (s) => `<span class="badge st-${s.toLowerCase()}">${s}</span>`;

function register(rows, filter) {
  const q = (filter.q ?? "").toLowerCase();
  const shown = rows.filter((r) => (!filter.status || r.status === filter.status) && (!q || `${r.tag} ${r.where} ${r.description} ${r.source}`.toLowerCase().includes(q)));
  return `<p class="note">${shown.length} of ${rows.length} assumptions</p><div class="mtable"><table class="reg"><thead><tr><th>Tag</th><th>Where in the code</th><th>Value</th><th>Status</th><th>What it is</th><th>Source or reason</th></tr></thead><tbody>${
    shown.map((r) => `<tr id="reg-${r.tag}"><td><b>${r.tag}</b></td><td><code>${esc(r.where)}</code></td><td>${esc(r.value)}</td><td>${badge(r.status)}</td><td>${esc(r.description)}</td><td>${esc(r.source)}</td></tr>`).join("")}</tbody></table></div>`;
}

function flash(el) {
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "start" });
  el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 2200);
}

export async function showModel(py, target = {}) {
  if (!doc) doc = await py.game("model_doc");
  const body = $("model-body");
  if (!body.dataset.built) {
    const known = new Set(doc.registry.map((r) => r.tag));
    const filter = { status: "", q: "" };
    body.innerHTML = `<div class="model">
      <nav class="mtoc card"><h3>Model</h3>${doc.sections.map((s) => `<a href="#" data-sec="${s.id}">${s.title}</a>`).join("")}<a href="#" data-sec="register">Assumption register</a>
        <p class="note">Generated from the engine, so it matches this build. The same text is in <code>docs/model.md</code>.</p></nav>
      <div class="mbody">${doc.sections.map((s) => `<section class="card" id="sec-${s.id}"><h2>${s.title}</h2>${markdown(s.md, known)}</section>`).join("")}
        <section class="card" id="sec-register"><h2>Assumption register</h2>
          <p>Every tagged assumption in the engine, with where it lives, its value in this build, its status and its source.</p>
          <div class="filters"><input id="reg-q" type="search" placeholder="Search tags, files, words…">
            <select id="reg-status"><option value="">All statuses</option>${Object.keys(doc.legend).map((k) => `<option>${k}</option>`).join("")}</select></div>
          <div id="reg-table"></div></section></div></div>`;
    const draw = () => { $("reg-table").innerHTML = register(doc.registry, filter); };
    draw();
    $("reg-q").oninput = (e) => { filter.q = e.target.value; draw(); };
    $("reg-status").onchange = (e) => { filter.status = e.target.value; draw(); };
    body.addEventListener("click", (e) => {
      const a = e.target.closest("a[data-sec], a[data-tag]"); if (!a) return;
      e.preventDefault();
      if (a.dataset.sec) flash($("sec-" + a.dataset.sec));
      else { filter.q = filter.status = ""; $("reg-q").value = ""; $("reg-status").value = ""; draw(); flash($("reg-" + a.dataset.tag)); }
    });
    body.dataset.built = "1";
  }
  if (target.tag) { const row = $("reg-" + target.tag); if (row) flash(row); }
  else if (target.section) flash($("sec-" + target.section));
}
