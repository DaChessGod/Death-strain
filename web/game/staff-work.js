// Claude-written. Staffing tab: how hard each team worked last quarter, projects in progress and projects finished
// (game_api.work_view).
import { RESEARCH } from "./research.js";

const PRODUCT = { level_term: "level term", decreasing_term: "decreasing term", endowment: "endowment", funeral: "funeral cover" };
const words = (x) => String(x).replaceAll("_", " ");
const product = (c) => PRODUCT[c] ?? words(c);
const plural = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
const TEAM = { valuation: "Valuation team", pricing: "Pricing team", product: "Product team" };

export function projectLabel(kind, name) {
  const list = name ? name.split(", ").map(product).join(", ") : "";
  return {
    reprice: `Reprice ${list}`, pricing_basis: "Change the pricing basis", reserving_basis: "Change the reserving basis",
    launch: `Launch ${list}`, model_upgrade: `Model upgrade, ${list}`, factor_pricing: "Price by risk factor", cox_model: "Cox model",
    report: `Digest report: ${RESEARCH[name]?.name ?? words(name)}`, own_mortality_study: "Own mortality investigation",
    own_lapse_study: "Own lapse investigation", alm_study: "Asset and liability matching study", automated_uw: "Automated underwriting",
    claims_management: "Claims management", digital_platform: "Digital platform", brand_campaign: "Brand campaign",
    treaty_renegotiation: "Treaty renegotiation",
  }[kind] ?? words(kind);
}

/** What one team did last quarter: {share of capacity used (0 to 1+, null if unknown), text, tone}. */
function load(v, team) {
  const w = v.work;
  if (TEAM[team] && !v.staff[`actuary_${team}`]) return { share: 0, text: "no qualified actuary, so no projects get done here" };
  if (!w.played) return { share: null, text: "no quarter played yet" };
  if (team === "underwriter" || team === "operations") {
    const u = w.use[team === "underwriter" ? "underwriters" : "operations"];
    if (u == null) return { share: null, text: "nobody to do the work", tone: "bad" };
    if (team === "underwriter") {
      const lost = w.lost_sales;
      return { share: u, text: `${Math.round(u * 100)}% busy${lost ? `, turned away ${plural(lost, "applicant")}` : ""}`, tone: lost ? "bad" : u >= 0.85 ? "warn" : "" };
    }
    return { share: u, text: `${Math.round(u * 100)}% busy${u > 1 ? ", the extra policies are outsourced" : ""}`, tone: u > 1 ? "bad" : u >= 0.85 ? "warn" : "" };
  }
  const slots = w.teams.slots?.[team] ?? 0, used = w.teams.used?.[team] ?? 0;
  if (team === "valuation" && w.teams.year_end) return { share: 1, text: "fully taken by the year-end valuation", tone: "warn" };
  if (!slots) return { share: 0, text: "no whole project free" };
  const waiting = w.queue.some((x) => x.ahead !== 0);
  return { share: used / slots, text: `worked on ${used} of ${plural(slots, "possible project")}`, tone: used === slots && waiting ? "warn" : "" };
}

/** The workload bar shown in a team's header row. */
export function teamBar(v, team) {
  const l = load(v, team), pct = l.share == null ? 0 : Math.min(100, Math.round(l.share * 100));
  return `<span class="teamload ${l.tone ? `load-${l.tone}` : ""}"><span>Last quarter</span><span class="teamload-track"><i style="width:${pct}%"></i></span><span>${l.text}</span></span>`;
}

/** Inside an actuarial team: what it should work on in the next quarter run. */
export function teamNext(v, team) {
  if (!TEAM[team] || !(v.staff[`actuary_${team}`] + (v.hires_arriving[`actuary_${team}`] ?? 0))) return "";
  const next = v.work.queue.filter((x) => x.ahead === 0 && x.team === team).map((x) => projectLabel(x.kind, x.name));
  if (team === "valuation" && v.work.next_year_end) return `<div class="note team-next"><b>Next quarter:</b> the year-end valuation takes the whole team.</div>`;
  return `<div class="note team-next"><b>Next quarter:</b> ${next.length ? next.join(", ") : "nothing booked yet, so it has room for a project"}.</div>`;
}

const when = (ahead) => ahead == null ? "more than 3 years away with today's team" : ahead === 0 ? "finishes when you run the next quarter" : `finishes in ${ahead + 1} quarters`;

/** The "projects in progress" and "completed" lists. */
export function workLists(v) {
  const w = v.work, groups = new Map();
  for (const x of w.queue) {
    const key = `${x.kind}|${x.name}`;
    const g = groups.get(key) ?? { ...x, parts: 0, teams: new Set() };
    g.parts += 1;
    g.ahead = x.ahead;  // the queue is in order, so the last part finishes last
    if (x.team) g.teams.add(TEAM[x.team]);
    groups.set(key, g);
  }
  const rows = [...groups.values()].map((g) => `<tr><td><b>${projectLabel(g.kind, g.name)}</b></td><td>${[...g.teams].join(", ") || "–"}</td><td>${g.parts > 1 ? `${g.parts} team-quarters left` : "1 team-quarter left"}</td><td>${when(g.ahead)}</td></tr>`)
    .concat(w.launching.filter((x) => x.stage !== "design").map((x) => `<tr><td><b>Launch ${product(x.code)}</b></td><td>designed</td><td>${{ filing: "waiting to be filed", approval: "with the regulator", ready: "approved: ready to sell" }[x.stage]}</td><td>see Research and projects</td></tr>`));
  const done = [...w.done].reverse().map((q) => `<tr><td>Year ${q.year}, Q${q.q}</td><td>${q.items.map((x) => `<b>${projectLabel(x.kind, x.name)}</b> <span class="note">${TEAM[x.team] ?? ""}</span>`).join("<br>")}</td></tr>`);
  const finished = w.done.reduce((n, q) => n + q.items.length, 0);
  return `<details class="worklist"><summary>Projects in progress (${rows.length})</summary>
      ${rows.length ? `<div class="scroll-x"><table class="cmp"><thead><tr><th>Project</th><th>Team</th><th>Work left</th><th>Expected</th></tr></thead><tbody>${rows.join("")}</tbody></table></div>
      <p class="note">Dates assume nobody leaves or qualifies and people already hired arrive. Projects you tick now join the back of the queue.</p>` : `<p class="note">Nothing is waiting. Start research or a project in the Research and projects tab.</p>`}</details>
    <details class="worklist"><summary>Completed (${finished})</summary>
      ${done.length ? `<div class="scroll-x"><table class="cmp"><thead><tr><th>Finished in</th><th>Project</th></tr></thead><tbody>${done.join("")}</tbody></table></div>` : `<p class="note">No projects finished yet. Your first set-up applies at once, so it is not listed.</p>`}</details>`;
}
