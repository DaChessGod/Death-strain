// Claude-written. The tables of a quarter report, and closing the "show me the maths" drawer.
const $ = (id) => document.getElementById(id);
const rand = (x) => (x == null ? "–" : "R" + Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
const n0 = (x) => (x == null ? "–" : Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
const f2 = (x) => (x == null ? "–" : x.toFixed(2));
const pc = (x) => (x == null ? "–" : (x * 100).toFixed(1) + "%");
const sum = (a) => (a ?? []).reduce((s, v) => s + v, 0);

import { claimsNotes } from "./milestones.js";
/** The two tables of a quarter's report (Reports page). */
export function reportTables(r) {
  const row = (label, v, key) => `<tr><td${key ? ` data-explain="${key}"` : ""}>${label}</td><td>${v}</td></tr>`;
  const ch = (a) => `${n0(a?.[0])} broker · ${n0(a?.[1])} direct`;
  return `
  <div class="cols">
  <table><thead><tr><th>Book</th><th></th></tr></thead><tbody>
    ${row("In force, start", ch(r.in_force_start), "policies")}${row("New business", ch(r.new_business))}
    ${row("Deaths", ch(r.deaths), "ae")}${row("Lapses", ch(r.lapses))}${row("Expiries", ch(r.expiries))}
    ${row("In force, end", ch(r.in_force_end))}
    ${row("A/E by count", r.ae_count == null ? "–" : f2(r.ae_count), "ae")}${row("A/E by amount", r.ae_amount == null ? "–" : f2(r.ae_amount), "ae")}
    ${row("Lost sales (no underwriter time)", n0(r.lost_sales), "lost_sales")}${row("Declined", n0(r.declined))}
  </tbody></table>
  <table><thead><tr><th>Money</th><th></th></tr></thead><tbody>
    ${row("Premiums", rand(r.premiums), "profit")}${row("Claims paid", rand(r.claims_paid), "profit")}${row("Commission", rand(r.commission))}${row("Commission refunded on lapses", rand(r.commission_refund))}
    ${row("Expenses", rand(r.expenses))}${row("Overhead", rand(r.overhead))}${row("Investment income", rand(r.investment_income))}
    ${row("Expected death strain", rand(r.eds), "strain")}${row("Actual death strain", rand(r.ads), "strain")}
    ${row("Reserves, end", rand(r.reserves_end), "reserves")}${row("SCR", rand(r.scr), "scr")}
    ${row("Assets", rand(r.assets), "scr_cover")}${row("Free assets", rand(r.free_assets_end), "free_assets")}
    ${row("Cover ratio", r.cover_ratio == null ? "–" : f2(r.cover_ratio), "scr_cover")}${row("Market share", pc(r.market_share), "market_share")}
  </tbody></table></div>
  ${claimsNotes(r).map((n) => `<p class="note">• ${n}</p>`).join("")}
  ${r.year_end ? `<h3>Year end</h3><p>Cumulative A/E ${f2(r.year_end.ae_count_cum)} (interval ${f2(r.year_end.ae_count_interval?.[0])} to ${f2(r.year_end.ae_count_interval?.[1])}),
     credibility ${f2(r.year_end.credibility)}, suggested multiplier ${f2(r.year_end.suggested_m)}, mortality profit ${rand(r.year_end.mortality_profit)}, tax ${rand(r.year_end.tax_paid)}.</p>` : ""}
  <p class="note">Status: ${r.status}.</p>`;
}

export function closeMaths() { $("drawer").hidden = true; }
