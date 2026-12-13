// Claude-written. Hover/focus tooltips for any element with a data-tip attribute (plain text or a little HTML).
// One floating box, event delegation, so tips work on elements drawn later. Also usable from keyboard: add tabindex="0".
let box = null, owner = null;

function place(el) {
  const r = el.getBoundingClientRect(), b = box.getBoundingClientRect();
  let x = Math.min(Math.max(8, r.left + r.width / 2 - b.width / 2), innerWidth - b.width - 8);
  let y = r.bottom + 8;
  if (y + b.height > innerHeight - 8) y = Math.max(8, r.top - b.height - 8);
  box.style.left = x + "px"; box.style.top = y + "px";
}
function open(el) {
  if (!box) { box = Object.assign(document.createElement("div"), { className: "tip", role: "tooltip" }); document.body.append(box); }
  owner = el; box.innerHTML = el.dataset.tip; box.hidden = false; place(el);
}
function close() { owner = null; if (box) box.hidden = true; }

export function initTips() {
  const find = (e) => e.target.closest?.("[data-tip]");
  document.addEventListener("mouseover", (e) => { const el = find(e); if (el && el !== owner) open(el); else if (!el && owner) close(); });
  document.addEventListener("focusin", (e) => { const el = find(e); if (el) open(el); });
  document.addEventListener("focusout", close);
  document.addEventListener("scroll", close, true);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
}
