// Claude-written. What growth costs, shown beside the choices (stage 2D): what marketing has built up, what uses capital,
// what an endowment buyer earns, inflation against the target, and level term cover that rises with inflation.
// Numbers come from setup_view (ops_info, capital, endowment) and rate_view.
import { COLORS, lineChart } from "./charts.js";
import { q, tip } from "./decisions-help.js";
import { $, N, P, R, Rm } from "./ui.js";

const TARGET = 0.03, BAND = 0.01; // the Reserve Bank's 3% target with a tolerance of one point

// ---------- marketing ----------
const adstockAfter = (o, budget) => o.adstock_keep * o.adstock + (1 - o.adstock_keep) * budget / o.price_index;
const reach = (o, a) => 1 - Math.exp(-a / (o.marketing_m0 * o.crowding));
const crowdWord = (c) => (c > 1.05 ? "a crowded market" : c < 0.95 ? "a quiet market" : "a normal market");

/** The line under the key lever: what this budget buys this quarter. */
export function leverReach(v) {
  if (!$("lever-reach")) return;
  const o = v.ops_info, m = parseFloat($("m-budget").value) || 0;
  $("lever-reach").innerHTML = `Direct reach <b>${P(reach(o, adstockAfter(o, m)), 0)}</b> this quarter · ${P(o.trust, 0)} of buyers will consider you`;
}

const stat = (label, value, note = "") => `<div><div class="note">${label}</div><div class="big">${value}</div><div class="note">${note}</div></div>`;

export function marketCard(v, rep) {
  const o = v.ops_info, sold = rep?.new_business?.[1];
  const broker = (v.products.level_term ?? Object.values(v.products)[0]);
  const c0 = Math.min(broker.assumptions.commission_initial, v.products.level_term ? 0.65 : 1), rate = broker.rates_term20.male[1];
  return `<div class="card inner" id="mkt-card" style="margin-top:.8rem"><div class="hd"><h3>What your marketing has built</h3><span class="note">awareness, trust and competition</span></div>
    <div class="mkt-grid">${stat("Advertising people remember", `<span id="mc-ad"></span>`, `<span id="mc-ad-note"></span>`)}
      ${stat("Buyers who will consider you", P(o.trust, 0), `about ${P(o.trust_next_year, 0)} a year from now, more with brand building`)}
      ${stat("Rivals' advertising", `${o.crowding.toFixed(2)}×`, `${crowdWord(o.crowding)}: the same reach takes ${o.crowding.toFixed(2)} times the spend it would in a normal market`)}
      ${stat("Cost per sale, last quarter", sold > 0 ? R(v.marketing_budget / sold) : "–", sold > 0 ? "marketing ÷ direct sales" : "no direct sales yet")}</div>
    <p class="note">A broker sale costs ${P(c0, 0)} of the first year's premium instead (the legal cap on 20-year cover is 65%): about ${R(c0 * rate * 500)} for a 35-year-old man with R500,000 over 20 years, paid only when they sell. Trust grows with years of trading (new insurers start low), so early marketing buys less than it will later.</p></div>`;
}

export function syncMarketCard(v, m) {
  if (!$("mc-ad")) return;
  const o = v.ops_info, now = adstockAfter(o, m);
  $("mc-ad").textContent = Rm(now * o.price_index);
  $("mc-ad-note").textContent = `after this quarter (now ${Rm(o.adstock * o.price_index)}); steady spending settles near ${Rm(m)} a quarter`;
}

// ---------- capital ----------
const RISKS = [["claims", "Claims", "Deaths running higher than expected: bad luck in one year, a lasting rise, or a pandemic. Net of reinsurance."],
  ["interest", "Interest rates", "A fall in rates when your reserves are longer than your assets (endowment savings)."],
  ["expense", "Expenses", "Running costs that turn out higher than planned."],
  ["operational", "Operations", "Mistakes, fraud and systems failures: a share of premiums."]];

export function capitalCard(v) {
  const c = v.capital, p = c.parts;
  const head = `<div class="hd"><h3>What uses your capital</h3><span class="note">after last quarter</span></div>`;
  if (!("claims" in p)) return `<div class="card" id="capital-card">${head}<p class="note">The capital you must hold is at least <b>${Rm(c.floor)}</b>. What makes it up appears after your first quarter.</p></div>`;
  const top = Math.max(c.scr, c.risks, c.minimum, 1);
  const bar = (label, x, help, strong) => `<div tabindex="0" data-tip="${tip(`<b>${label}</b><p>${help}</p>`)}" style="margin:.3rem 0"><div class="mini"><span>${strong ? `<b>${label}</b>` : label}</span><b>${Rm(x)}</b></div>
    <div style="height:.45rem;border-radius:3px;background:rgba(255,255,255,.08)"><div style="height:100%;border-radius:3px;width:${(100 * x / top).toFixed(1)}%;background:var(${strong ? "--accent" : "--teal"})"></div></div></div>`;
  const rule = c.rule === "risks" ? "your own risks" : c.rule === "floor" ? `the ${Rm(c.floor)} legal minimum` : `the minimum of ${P(c.expense_share, 0)} of a year's expenses`;
  return `<div class="card" id="capital-card">${head}
    ${RISKS.map(([k, label, help]) => bar(label, p[k], help)).join("")}
    ${bar("All risks together", c.risks, "Claims, interest and expense risk do not all go wrong at once, so they add up to less than their sum; operations risk is added on top.")}
    ${bar("Minimum", c.minimum, `The larger of ${Rm(c.floor)} and ${P(c.expense_share, 0)} of a year's expenses including commission.`)}
    ${bar("Capital you must hold (SCR)", c.scr, "The larger of your risks and the minimum.", true)}
    <p class="note" style="margin-bottom:0">Set now by <b>${rule}</b>. ${c.rule === "risks" ? "Growth and bigger sums insured need more capital; reinsurance lowers claims risk." : `Your risks need ${Rm(c.risks)}, so the book can grow before the requirement rises.`}</p></div>`;
}

// ---------- endowment ----------
/** The yearly return a policyholder who survives 20 years gets: premiums in, the sum insured out. */
export function customerReturn(ratePerMille) {
  const fv = (r) => { let s = 0; for (let t = 1; t <= 20; t++) s += (1 + r) ** t; return ratePerMille * s; };
  let lo = -0.5, hi = 0.5;
  for (let i = 0; i < 60; i++) { const mid = (lo + hi) / 2; if (fv(mid) > 1000) hi = mid; else lo = mid; }
  return lo;
}

export function endowmentReturn(v, ratePerMille) {
  const e = v.endowment, r = customerReturn(ratePerMille), ok = r >= e.savings_return - 0.0005;
  return `<div class="info" id="end-return" style="margin:.6rem 0"><b>Your customer earns <span class="${ok ? "up" : "dn"}">${P(r, 1)}</span> a year</b>, plus the life cover; savings elsewhere pay <b>${P(e.savings_return, 1)}</b> after tax.
    <div class="note">For this example if they live the 20 years. ${ok ? "You match or beat saving elsewhere, so buyers see good value; check that you still make money." : "The further below savings, the fewer buy. Lower the margin or commission, or price at a higher interest rate if your assets can earn it."}</div></div>`;
}

export function endowmentInterestField(v, a, product) {
  if (product !== "endowment") return "";
  const help = `<b>Endowment pricing interest</b><p>The return you assume on the savings you hold for the customer. It replaces the pricing basis rate for endowments. A higher rate makes the premium cheaper; if your assets earn less than this after ${P(0.3, 0)} tax, you lose money.</p>`;
  return `<label data-tip="${tip(help)}"><span>Endowment pricing interest ${q(help)}</span> <span class="inp"><input id="p-end-i" type="number" step="0.25" value="${+((a.interest ?? v.endowment.pricing_interest) * 100).toFixed(2)}"><em>% a year</em></span></label>`;
}

// ---------- inflation ----------
export const wageTarget = (now) => `<div class="note">target ${P(TARGET, 0)}, band ${P(TARGET - BAND, 0)} to ${P(TARGET + BAND, 0)}: ${now > TARGET + BAND ? "above it" : now < TARGET - BAND ? "below it" : "inside it"}</div>`;

export function inflationBlock(rv) {
  if (rv.inflation == null) return "";
  const h = rv.inflation_history ?? [];
  const chart = h.length < 2 ? "" : lineChart({ labels: h.map((_, i) => `Q${i + 1}`), fmt: (x) => P(x, 1), height: 150, title: "Inflation over the last 12 months",
    series: [{ name: "Inflation", color: COLORS.you, values: h }, ...[["Top of band", TARGET + BAND], ["Bottom of band", TARGET - BAND]].map(([name, y]) => ({ name, color: COLORS.industry, dashed: true, values: h.map(() => y) }))] });
  return `<div class="mkt-grid" style="margin:.4rem 0"><div><div class="note">Inflation, last 12 months</div><div class="big">${P(rv.inflation, 1)}</div>${wageTarget(rv.inflation)}</div>
    <div><div class="note">Prices since the start</div><div class="big">+${P(rv.price_index - 1, 0)}</div><div class="note">wages, rent and medical costs rise with them</div></div></div>${chart}`;
}

// ---------- cover that keeps up with prices ----------
export function coverRisesBlock(v, line, product) {
  if (product !== "level_term") return "";
  const help = `<b>Cover rises with inflation</b><p>On each policy anniversary the cover rises by last year's inflation (0% to 10%), and the extra cover is charged at the person's age then, for the rest of the term. Each increase pays for itself.</p><p class="note">On: your book and premiums keep their value and grow by themselves, and the sums at risk (and capital) grow too. Off: what you sell stays fixed in rand while your costs rise. Only new sales are affected.</p>`;
  return `<details class="grp" id="grp-escalate"><summary>Cover rises with inflation <span class="note">keep premiums and cover worth the same</span></summary>
    <div style="margin:.5rem 0"><label class="inline" data-tip="${tip(help)}"><input id="p-escalate" type="checkbox" ${line.escalate ? "checked" : ""}> New policies' cover rises each year with inflation ${q(help)}</label>
    <p class="note">${v.staffing.inflation_now > 0 ? `At today's ${P(v.staffing.inflation_now, 1)} inflation, R500,000 of cover would become ${R(500000 * (1 + Math.min(0.1, v.staffing.inflation_now)))} at the first anniversary.` : ""} Rivals sell their cover this way too.</p></div></details>`;
}
