// Claude-written. The money bar (stage 3 part 3B): available capital, money in, money out, profit and cover, fixed at the top
// of every game page, with what the draft decisions are expected to do to each.
//
// It reads game_api.forecast(decisions_json, quarters) -> {refused, quarters, before:{rows,year}, after:{rows,year}, why, notes}
// and, for "What each change does", game_api.forecast_split(decisions_json) -> {items:[{text, profit, available_capital}]}.
// While the engine has no forecast (part 3A) the bar stays hidden; add ?sample to the address to see it on made-up figures.
//
//   const bar = createMoneyBar({ host, game, draft, summary })
//   bar.screen(name)        the page changed          bar.changed()    the draft may have changed
//   bar.reset()             another game was loaded   bar.live()       true once forecasts are being shown
//   bar.beforeRun(draft)    a quarter is about to run bar.afterRun(report) / bar.runFailed()
import { F2, N, Rm } from "./ui.js";

const WAIT = 300; // ms after the last edit

// [key, label, value of a ROW, good when up, a stock (end of period) rather than a flow]
const FIGURES = [
  ["capital", "Available capital", (r) => r.available_capital, true, true],
  ["in", "Money in", (r) => r.money_in.total, true],
  ["out", "Money out", (r) => r.money_out.total, false],
  ["profit", "Profit", (r) => r.profit, true],
  ["cover", "Cover", (r) => r.cover, true, true],
];

const OUT = [["claims", "Claims"], ["commission", "Commission"], ["staff", "Staff"], ["marketing", "Marketing"], ["office", "Office"],
  ["other", "Other running costs"], ["one_off", "One-off costs"], ["reinsurance", "Reinsurance premiums"], ["repayments", "Loan repayments"]];
const IN = [["premiums", "Premiums"], ["investment", "Investment income"], ["reinsurance", "Reinsurance paid back"], ["commission_refund", "Commission paid back on lapses"]];

const fmt = (key, x) => (key === "cover" ? F2(x) : key === "count" ? N(x) : Rm(x));

/** "+R0.9m" in teal (better for you) or magenta-red (worse); nothing when the change would not show. */
function diff(key, now, was, goodUp) {
  if (now == null || was == null) return "";
  const v = now - was, size = fmt(key, Math.abs(v));
  if (Math.abs(v) < (key === "cover" ? 0.005 : key === "count" ? 0.5 : 500)) return `<span class="flat">no change</span>`;
  return `<span class="${(v > 0) === goodUp ? "mb-good" : "mb-bad"}">${v > 0 ? "+" : "−"}${size}</span>`;
}

/** The last quarter as played, in the same shape as a forecast row (only what the bar compares). */
function actualRow(r) {
  const money_in = r.premiums + r.investment_income + r.reinsurance_recoveries + r.reinsurance_commission + (r.commission_refund ?? 0);
  const costs = r.expenses + r.overhead, money_out = r.claims_paid + r.commission + costs + r.reinsurance_premium;
  const reserve_change = r.reserves_end - r.reserves_start;
  return { premiums: r.premiums, claims: r.claims_paid, commission: r.commission, costs, investment: r.investment_income,
    reinsurance: r.reinsurance_recoveries + r.reinsurance_commission - r.reinsurance_premium, reserve_change,
    money_in, money_out, profit: money_in - money_out - reserve_change };
}

/** "You expected R1.4m, you made R0.6m: claims were R0.9m higher." */
function surprise(expected, report) {
  const a = actualRow(report), e = expected, o = e.money_out;
  // [name, expected, actual, sign of its effect on profit, plural]
  const lines = [["claims", o.claims, a.claims, -1, true], ["premiums", e.money_in.premiums, a.premiums, 1, true],
    ["commission", o.commission, a.commission, -1], ["running costs", o.staff + o.marketing + o.office + o.other + o.one_off, a.costs, -1, true],
    ["investment income", e.money_in.investment, a.investment, 1], ["reinsurance, net,", e.money_in.reinsurance - o.reinsurance, a.reinsurance, 1],
    ["the money set aside as reserves", e.reserve_change, a.reserve_change, -1]];
  const gap = a.profit - e.profit;
  let text = `You expected a profit of <b>${Rm(e.profit)}</b> and made <b>${Rm(a.profit)}</b>`;
  if (Math.abs(gap) < Math.max(50_000, 0.05 * Math.abs(e.profit))) return text + ": about what was expected.";
  const main = lines.map(([n, x, y, s, many]) => ({ n, d: y - x, effect: s * (y - x), many })).sort((p, q) => (q.effect - p.effect) * Math.sign(gap))[0];
  return text + `: ${main.n} ${main.many ? "were" : "was"} <b>${Rm(Math.abs(main.d))} ${main.d > 0 ? "higher" : "lower"}</b> than expected.`;
}

// The help beside the controls (decisions-effects.js) reads the same answers, so nothing is forecast twice: every time they
// change, a "forecast" event carries {step, q1, q4, extras, stale} (null when there is no forecast). It can ask for more drafts
// with extras(draftJson) -> [{id, draft}], worked out over a year after the bar's own, one request at a time.
export function createMoneyBar({ host, game, draft, summary, extras }) {
  const root = Object.assign(document.createElement("div"), { id: "money-bar", hidden: true });
  root.setAttribute("aria-label", "Money: expected figures");
  host.after(root);
  const sample = new URLSearchParams(location.search).has("sample");

  let screen = "start", missing = false, quarters = 1, open = null, phoneOpen = false;
  let data = { 1: null, 4: null }, shownFor = { 1: null, 4: null }; // the last answer for one and four quarters, and its draft
  let actual = null, actualStep = null, note = "", expected = null, split = null, failed = "";
  let seq = 0, timer = null, running = false, paused = false, wanted = null, drawn = "";
  let more = {}, told = ""; // the extra answers, {id: {key, answer}}

  function tell() {
    const key = shownFor[4] ?? shownFor[1], step = key == null ? null : +key.slice(0, key.indexOf("|"));
    const got = Object.fromEntries(Object.entries(more).filter(([, x]) => x.key === key).map(([id, x]) => [id, x.answer]));
    const detail = missing || key == null ? null : { step, q1: data[1], q4: data[4], extras: got, stale: wanted !== shownFor[4] };
    const sig = JSON.stringify([key, shownFor[1], Object.keys(got), detail?.stale, missing]);
    if (sig === told) return;
    told = sig;
    document.dispatchEvent(new CustomEvent("forecast", { detail }));
  }

  // the bar's height, so that sticky panels, scrolling and tours stay clear of it
  const measure = () => document.documentElement.style.setProperty("--moneybar-h", (root.hidden ? 0 : root.querySelector(".mb-bar")?.offsetHeight ?? 0) + "px");
  new ResizeObserver(measure).observe(root);

  const json = () => { try { const d = draft(); delete d.note; return JSON.stringify(d); } catch { return null; } };
  const drafted = (key) => key != null && key !== "{}";
  const stale = () => { const k = `${summary()?.step}|${json()}`; return shownFor[quarters === 4 ? 4 : 1] !== k; };

  async function ask(fn, ...args) {
    if (sample) return (await import("./money-bar-sample.js"))[fn](...args);
    return game(fn, ...args);
  }

  function changed() {
    const s = summary();
    if (!s || s.game_over || s.status === "ruined" || missing) { paint(); return; }
    const d = json();
    if (d == null) return; // a half-typed box: keep what is shown
    const key = `${s.step}|${d}`;
    if (wanted === key && (running || (shownFor[4] === key && !due(key).length))) return; // nothing new: a repaint now could swallow a click on the bar
    wanted = key; seq++; clearTimeout(timer);
    paint(); // the old figures stay, dimmed
    if (!paused) timer = setTimeout(work, WAIT);
  }

  const due = (key) => (extras?.(key.slice(key.indexOf("|") + 1)) ?? []).filter((x) => more[x.id]?.key !== key);

  // one request at a time, so that running the quarter waits for at most the one already started
  async function work() {
    if (running || paused || !wanted) return;
    const my = seq, key = wanted, d = key.slice(key.indexOf("|") + 1), step = summary()?.step;
    running = true;
    try {
      if (actualStep !== step) {
        const r = summary().played_steps ? await game("last_report") : null;
        if (my !== seq) return;
        actual = r ? actualRow(r) : null; actualStep = step;
      }
      for (const q of [1, 4]) {
        if (shownFor[q] === key) continue;
        const answer = await ask("forecast", d, q);
        if (my !== seq || paused) return; // a newer edit: drop this answer
        data[q] = answer; shownFor[q] = key; failed = "";
        if (split && split.key !== key) split = null;
        paint();
        if (open === "split" && !split) loadSplit(key);
      }
      for (const x of due(key)) {
        const answer = await ask("forecast", x.draft, 4);
        if (my !== seq || paused) return;
        more[x.id] = { key, answer }; tell();
      }
    } catch (e) {
      if (/no attribute ['"]forecast['"]/.test(e.message)) missing = true;
      else if (my === seq) { failed = "The forecast could not be worked out."; console.error(e); }
      paint();
    } finally {
      running = false;
      // a newer edit, or a tab opened meanwhile that wants its own forecast
      if (!paused && !missing && (my !== seq || (!failed && wanted && due(wanted).length))) { clearTimeout(timer); timer = setTimeout(work, WAIT); }
    }
  }

  async function loadSplit(key) {
    split = { key, items: null }; paint();
    try { const out = await ask("forecast_split", key.slice(key.indexOf("|") + 1)); if (split?.key === key) { split.items = out.items; paint(); } }
    catch (e) { if (split?.key === key) { split.items = []; console.error(e); paint(); } }
  }

  function table(head, rows) {
    return `<table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }

  /** What sits behind one figure, or what each change does. */
  function panel(before, after, hasDraft) {
    if (!open) return "";
    if (open === "split") {
      const body = !hasDraft ? `<p class="note">Change something on the Decisions page and each change is listed here on its own.</p>`
        : !split?.items ? `<p class="note">Working out each change…</p>`
        : !split.items.length ? `<p class="note">No single change moves profit or capital.</p>`
        : table(["Change, on its own", "Profit, next year", "Available capital"], split.items.map((x) => [x.text, diff("profit", x.profit, 0, true), diff("capital", x.available_capital, 0, true)]));
      return `<div class="mb-panel"><h4>What each change does</h4>${body}</div>`;
    }
    const line = (label, get, goodUp, k = "money") => {
      const b = get(before), a = get(after);
      return hasDraft ? [label, fmt(k, b), fmt(k, a), diff(k, a, b, goodUp)] : [label, fmt(k, a)];
    };
    const head = hasDraft ? ["", "No change", "With your changes", "Difference"] : ["", "Expected"];
    const rows = [];
    if (open === "in") rows.push(...IN.map(([k, l]) => line(l, (r) => r.money_in[k] ?? 0, true)), line("<b>Money in</b>", (r) => r.money_in.total, true));
    if (open === "out") rows.push(...OUT.map(([k, l]) => line(l, (r) => r.money_out[k], false)), line("<b>Money out</b>", (r) => r.money_out.total, false));
    if (open === "profit") rows.push(line("Money in", (r) => r.money_in.total, true), line("Less money out", (r) => r.money_out.total, false), line("Add back loan repayments (not a cost)", (r) => r.money_out.repayments ?? 0, true),
      line("Less extra set aside as reserves", (r) => r.reserve_change, false), line("<b>Profit</b>", (r) => r.profit, true),
      line("Low end (8 in 10 land above)", (r) => r.profit_low, true), line("High end", (r) => r.profit_high, true));
    if (open === "capital" || open === "cover") rows.push(line("Assets", (r) => r.assets, true), line("Less reserves for policies sold", (r) => r.assets - r.available_capital - r.scr, false),
      line("Less required capital (SCR)", (r) => r.scr, false), line("<b>Available capital</b>", (r) => r.available_capital, true), line("<b>Cover</b> (own funds ÷ SCR)", (r) => r.cover, true, "cover"));
    if (open === "in") rows.push(line("Policies sold", (r) => r.sales, true, "count"));
    const title = { in: "Money in", out: "Money out, by type", profit: "Profit", capital: "Available capital", cover: "Cover" }[open];
    const notes = (data[quarters]?.notes ?? []).map((n) => `<p class="note">${n}</p>`).join("");
    return `<div class="mb-panel"><h4>${title}, ${quarters === 4 ? "next year" : "next quarter"}</h4>${table(head, rows)}${notes}</div>`;
  }

  function paint() {
    tell();
    const s = summary();
    const d = data[quarters] ?? data[1], q = data[quarters] ? quarters : 1;
    const show = !!s && !missing && screen !== "start" && !(s.game_over || s.status === "ruined") && (!!d || !!failed); // nothing until there is a first answer (none ever while the engine has no forecast)
    root.hidden = !show;
    if (!show) { measure(); return; }
    if (!d) { drawn = ""; root.innerHTML = `<div class="mb-bar"><span class="note">${failed}</span></div>`; measure(); return; }
    const key = shownFor[q], hasDraft = drafted(key?.slice(key.indexOf("|") + 1));
    const pick = (side) => (q === 4 ? side.year : side.rows[0]);
    const before = pick(d.before), after = d.refused ? before : pick(d.after), showDraft = hasDraft && !d.refused;
    const cells = FIGURES.map(([k, label, get, goodUp, stock]) => {
      const x = get(after);
      let sub = "";
      if (showDraft) sub = diff(k, x, get(before), goodUp) + (stock ? ` <span class="flat">was ${fmt(k, get(before))}</span>` : "");
      else if (k === "capital" && s.free_assets != null) sub = `<span class="flat">today ${Rm(s.free_assets)}</span>`;
      else if (k === "cover" && s.cover_ratio != null) sub = `<span class="flat">today ${F2(s.cover_ratio)}</span>`;
      else if (actual && !stock && q === 1) sub = `<span class="flat">last quarter ${Rm(actual[k === "in" ? "money_in" : k === "out" ? "money_out" : "profit"])}</span>`;
      return `<button type="button" class="mb-fig mb-${k}" data-mb="${k}" aria-expanded="${open === k}"><span class="mb-label">${label}</span><b>${fmt(k, x)}</b><small>${sub || "&nbsp;"}</small></button>`;
    }).join("");
    const range = note || after.profit_low == null ? "" : `<span class="mb-range">Likely profit: ${Rm(after.profit_low)} to ${Rm(after.profit_high)}</span>`;
    const why = d.refused ? `<span class="mb-bad">The engine would refuse these changes: ${String(d.refused).replace(/</g, "&lt;")}</span>`
      : note || (showDraft ? d.why?.[0]?.text ?? "No noticeable effect on these figures." : `Expected ${q === 4 ? "over the next year" : "next quarter"} if you change nothing.`);
    const also = showDraft && !note ? d.why?.slice(1).find((w) => w.key === "lost_applications" || w.key === "lost_sales") : null;
    // the year's budget: worked out with the year's forecast (quarters 4), shown with whichever period is on screen
    const over = showDraft && shownFor[4] === key ? data[4]?.over_budget ?? [] : [];
    const scroll = root.querySelector(".mb-panel")?.scrollTop;
    root.classList.toggle("mb-wait", stale());
    root.classList.toggle("mb-all", phoneOpen);
    const html = `<div class="mb-bar">
      <div class="mb-figs">${cells}</div>
      <div class="mb-when" role="group" aria-label="Period">${[[1, "Next quarter"], [4, "Next year"]].map(([n, t]) => `<button type="button" data-mbq="${n}" aria-pressed="${quarters === n}">${t}</button>`).join("")}${quarters !== q ? `<span class="note">working…</span>` : ""}</div>
      <div class="mb-why"><span>${why}${also ? " " + also.text : ""}${over.map((t) => ` <span class="mb-bad">${t}</span>`).join("")}${sample ? ` <span class="mb-sample">Sample figures, not your company.</span>` : ""}${failed ? ` <span class="mb-bad">${failed}</span>` : ""}</span>${range}
        ${showDraft ? `<button type="button" class="ghost" data-mb="split" aria-expanded="${open === "split"}">What each change does</button>` : ""}</div>
    </div>${panel(before, after, showDraft)}`;
    if (html !== drawn) root.innerHTML = drawn = html;
    if (scroll) root.querySelector(".mb-panel").scrollTop = scroll;
    measure();
  }

  root.addEventListener("click", (e) => {
    const q = e.target.closest("[data-mbq]");
    if (q) { quarters = +q.dataset.mbq; paint(); return; }
    const b = e.target.closest("[data-mb]"); if (!b) return;
    // on a phone only three figures show: the first tap brings out the rest, the next opens a breakdown
    if (matchMedia("(max-width: 768px)").matches && !phoneOpen && b.dataset.mb !== "split") { phoneOpen = true; paint(); return; }
    open = open === b.dataset.mb ? null : b.dataset.mb;
    if (!open) phoneOpen = false;
    if (open === "split" && !split && drafted(wanted?.slice(wanted.indexOf("|") + 1))) loadSplit(wanted); else paint();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && (open || phoneOpen) && !document.getElementById("tour")) { open = null; phoneOpen = false; paint(); } });
  document.addEventListener("draft", () => { if (note && drafted(json())) note = ""; changed(); });

  return {
    live: () => !missing && !!data[1],
    screen(name) { if (name !== screen) { if (screen === "play") note = ""; open = null; phoneOpen = false; } screen = name; changed(); },
    changed,
    reset() { seq++; clearTimeout(timer); data = { 1: null, 4: null }; shownFor = { 1: null, 4: null }; actual = actualStep = wanted = split = expected = open = null; more = {}; note = failed = ""; paused = false; paint(); },
    beforeRun(dec) {
      paused = true; seq++; clearTimeout(timer);
      const d = { ...dec }; delete d.note;
      expected = shownFor[1] === `${summary()?.step}|${JSON.stringify(d)}` && !data[1].refused ? data[1].after.rows[0] : null;
    },
    afterRun(report) { paused = false; note = expected ? surprise(expected, report) : ""; expected = wanted = split = open = null; data = { 1: data[1], 4: data[4] }; changed(); },
    runFailed() { paused = false; expected = wanted = null; changed(); },
  };
}
