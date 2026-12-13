// Claude-written. Quiet milestone badges (Devon, 13 Dec 2026: subtle, serious tone) and one-line claims-experience notes.
// Everything is derived from the quarterly log and the report, so every milestone is a real engine number.
import { N, P, Rm } from "./ui.js";

const first = (rows, f) => rows.findIndex(f);
export const MILESTONES = [
  { id: "sold", t: "First policy sold", d: "Your book is open.", f: (r) => r.in_force > 0 },
  { id: "year", t: "First year survived", d: "Four quarters, still solvent.", f: (r, i) => i >= 3 && r.status !== "ruined" },
  { id: "profit", t: "First profitable quarter", d: "Operating profit above zero.", f: (r) => r.profit > 0 },
  { id: "prem1m", t: "R1m of premium in a quarter", d: "Premium written has passed R1 million.", f: (r) => r.premiums >= 1e6 },
  { id: "share5", t: "5% market share", d: "One policy in twenty is yours.", f: (r) => r.market_share >= 0.05 },
  { id: "share10", t: "10% market share", d: "One policy in ten is yours.", f: (r) => r.market_share >= 0.1 },
  { id: "share20", t: "20% market share", d: "A fifth of the market.", f: (r) => r.market_share >= 0.2 },
  { id: "cover2", t: "Strong capital: cover above 2", d: "SCR cover above 2 with a real book (over 100 policies).", f: (r) => r.cover_ratio != null && r.cover_ratio >= 2 && r.in_force > 100 },
  { id: "value", t: "Value created", d: "Market cap plus dividends, less capital raised, above your start.", f: (r) => r.value_created > 0 },
  { id: "top3", t: "Top three by value created", d: "Among the leading insurers.", f: (r, i, all) => r.rank <= 3 && r.n_ranked > 3 },
  { id: "first", t: "Number one", d: "The biggest value created of all insurers.", f: (r) => r.rank === 1 && r.n_ranked > 1 },
];

export function milestonesCard(rows) {
  if (!rows.length) return "";
  const got = MILESTONES.map((m) => ({ m, i: first(rows, (r, i) => m.f(r, i, rows)) }));
  const chip = ({ m, i }) => i >= 0
    ? `<span class="badge on" title="${m.d} Reached in Y${rows[i].year} Q${rows[i].q}."><b>✓</b> ${m.t} <em>Y${rows[i].year}Q${rows[i].q}</em></span>`
    : `<span class="badge" title="${m.d}">${m.t}</span>`;
  const n = got.filter((g) => g.i >= 0).length;
  return `<div class="card"><div class="hd"><h3>Milestones</h3><span class="note">${n} of ${MILESTONES.length}</span></div><div class="badges">${got.map(chip).join("")}</div></div>`;
}

const sum = (a) => (a ?? []).reduce((s, v) => s + v, 0);

/** One-line notes on how claims went, from the report (no jokes: plain statements of what the numbers say). */
export function claimsNotes(r) {
  const act = sum(r.deaths), exp = sum(r.expected_deaths), out = [];
  if (exp >= 0.5 && act === 0) out.push(`No deaths this quarter against ${exp.toFixed(1)} expected.`);
  else if (exp >= 3 && act / exp > 1.3) out.push(`Deaths ran ${((act / exp - 1) * 100).toFixed(0)}% above your pricing basis (${N(act)} against ${exp.toFixed(1)} expected). Watch A/E over the year before re-pricing.`);
  else if (exp >= 3 && act / exp < 0.7) out.push(`Mortality came in light: ${N(act)} deaths against ${exp.toFixed(1)} expected.`);
  if (r.eds > 0 && r.ads > 2 * r.eds) out.push(`Actual death strain of ${Rm(r.ads)} was more than twice the expected ${Rm(r.eds)}: a few large claims, not a trend.`);
  return out;
}
