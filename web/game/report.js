// Claude-written. Quarter report screen and the "show me the maths" drawer.
const $ = (id) => document.getElementById(id);
const rand = (x) => (x == null ? "–" : "R" + Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
const n0 = (x) => (x == null ? "–" : Math.round(x).toLocaleString("en-ZA").replace(/\s/g, " "));
const f2 = (x) => (x == null ? "–" : x.toFixed(2));
const pc = (x) => (x == null ? "–" : (x * 100).toFixed(1) + "%");
const sum = (a) => (a ?? []).reduce((s, v) => s + v, 0);

// Each entry: title, a function giving formula lines with the live numbers filled in.
const MATHS = {
  ae: (r) => ({
    title: "Actual over expected deaths (A/E)",
    lines: [
      "A/E = actual deaths ÷ expected deaths, where expected deaths come from your own reserving basis (table × m).",
      `This quarter: actual ${n0(sum(r.deaths))}, expected ${f2(sum(r.expected_deaths))}, so A/E = ${r.ae_count == null ? "not defined yet" : f2(r.ae_count)} by count and ${r.ae_amount == null ? "–" : f2(r.ae_amount)} by amount.`,
      r.year_end ? `Cumulative A/E ${f2(r.year_end.ae_count_cum)}, interval ${f2(r.year_end.ae_count_interval?.[0])} to ${f2(r.year_end.ae_count_interval?.[1])}. Credibility Z = ${f2(r.year_end.credibility)}; suggested multiplier ${f2(r.year_end.suggested_m)}.`
        : "The confidence interval and credibility Z are worked out at each year end.",
      "A small book has few deaths, so one quarter's A/E swings widely. The interval shows how much to trust it.",
    ],
  }),
  strain: (r) => ({
    title: "Death strain",
    lines: [
      "Death strain at risk (DSAR) for a policy = sum insured − its reserve (never below 0). It is what a death costs you beyond the reserve you already hold.",
      "Expected death strain (EDS) = Σ q × DSAR over the policies in force, where q is the reserving-basis death probability for the quarter. Actual death strain (ADS) = Σ DSAR of the lives that actually died.",
      `This quarter EDS ${rand(r.eds)}, ADS ${rand(r.ads)}.`,
      `Mortality profit = EDS − ADS = ${rand(r.eds - r.ads)}. Positive means deaths cost less than your basis expected.`,
    ],
  }),
  cover: (r) => ({
    title: "Cover ratio, free assets and status",
    lines: [
      "SCR = 2.576 × √( Σ q(1−q) × DSAR² ) over the policies in force: a one-year, 99.5% claims-risk proxy.",
      "Cover ratio = (assets − reserves) ÷ SCR. Launching a new product needs at least 1.5 and no supervision.",
      `Assets ${rand(r.assets)}, reserves ${rand(r.reserves_end)}, SCR ${rand(r.scr)}, so cover ratio = ${r.cover_ratio == null ? "no SCR yet" : f2(r.cover_ratio)}.`,
      "Free assets = assets − half an owned building's value − reserves − mortgage − the part of the sub loan above half of SCR − SCR.",
      `Free assets now ${rand(r.free_assets_end)}. Below 0 means supervision; assets below reserves means ruin, which is final.`,
    ],
  }),
  reserves: (r) => ({
    title: "Reserves",
    lines: [
      "By default the reserve is a gross premium reserve on your reserving basis: expected present value of future claims, expenses (renewal and claim) and renewal commission, less future premiums actually charged. A net-premium method (no expenses) is the alternative setting.",
      `Start of quarter ${rand(r.reserves_start)}; end ${rand(r.reserves_end)}.`,
      "A heavier table, higher multiplier or lower interest rate raises the reserve now and lowers future profit.",
    ],
  }),
  income: (r) => ({
    title: "Where the quarter's money went",
    lines: [
      `Premiums ${rand(r.premiums)} + investment income ${rand(r.investment_income)} − claims ${rand(r.claims_paid)} − commission ${rand(r.commission)} − expenses ${rand(r.expenses)} − overhead ${rand(r.overhead)}.`,
      "The change in reserves is not a cash flow, but it reduces profit.",
    ],
  }),
};

let last = null;

export function showReport(report) {
  last = report;
  const r = report;
  const row = (label, v, key) => `<tr><td>${label}${key ? ` <button class="maths ghost" data-m="${key}">maths</button>` : ""}</td><td>${v}</td></tr>`;
  const ch = (a) => `${n0(a?.[0])} broker · ${n0(a?.[1])} direct`;
  $("report").innerHTML = `
  <div class="cols">
  <table><thead><tr><th>Book</th><th></th></tr></thead><tbody>
    ${row("In force, start", ch(r.in_force_start))}${row("New business", ch(r.new_business))}
    ${row("Deaths", ch(r.deaths), "ae")}${row("Lapses", ch(r.lapses))}${row("Expiries", ch(r.expiries))}
    ${row("In force, end", ch(r.in_force_end))}
    ${row("A/E by count", r.ae_count == null ? "–" : f2(r.ae_count), "ae")}${row("A/E by amount", r.ae_amount == null ? "–" : f2(r.ae_amount))}
    ${row("Lost sales (no underwriter time)", n0(r.lost_sales))}${row("Declined", n0(r.declined))}
  </tbody></table>
  <table><thead><tr><th>Money</th><th></th></tr></thead><tbody>
    ${row("Premiums", rand(r.premiums), "income")}${row("Claims paid", rand(r.claims_paid))}${row("Commission", rand(r.commission))}
    ${row("Expenses", rand(r.expenses))}${row("Overhead", rand(r.overhead))}${row("Investment income", rand(r.investment_income))}
    ${row("Expected death strain", rand(r.eds), "strain")}${row("Actual death strain", rand(r.ads))}
    ${row("Reserves, end", rand(r.reserves_end), "reserves")}${row("SCR", rand(r.scr))}
    ${row("Assets", rand(r.assets))}${row("Free assets", rand(r.free_assets_end), "cover")}
    ${row("Cover ratio", r.cover_ratio == null ? "–" : f2(r.cover_ratio), "cover")}${row("Market share", pc(r.market_share))}
  </tbody></table></div>
  ${r.lost_sales > 0 ? `<p class="warn">You turned away ${n0(r.lost_sales)} applicants for lack of underwriter time. Hire underwriters (and desks) or move to simplified underwriting.</p>` : ""}
  ${r.year_end ? `<h3>Year end</h3><p>Cumulative A/E ${f2(r.year_end.ae_count_cum)} (interval ${f2(r.year_end.ae_count_interval?.[0])} to ${f2(r.year_end.ae_count_interval?.[1])}),
     credibility ${f2(r.year_end.credibility)}, suggested multiplier ${f2(r.year_end.suggested_m)}, mortality profit ${rand(r.year_end.mortality_profit)}, tax ${rand(r.year_end.tax_paid)}.</p>` : ""}
  <p class="note">Status: ${r.status}. Projects done: ${(r.projects_completed ?? []).join(", ") || "none"}. Waiting: ${(r.projects_waiting ?? []).map((p) => `${p[0]} (${p[1]})`).join(", ") || "none"}.</p>`;
  $("report").querySelectorAll(".maths").forEach((b) => (b.onclick = () => openMaths(b.dataset.m)));
}

function openMaths(key) {
  if (!last) return;
  const m = MATHS[key](last);
  $("drawer-body").innerHTML = `<h3>${m.title}</h3>` + m.lines.map((l) => `<p>${l}</p>`).join("");
  $("drawer").hidden = false;
}
export function closeMaths() { $("drawer").hidden = true; }
