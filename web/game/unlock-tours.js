// Claude-written. When something the player bought or built starts to work (a research report arrives, a model upgrade finishes), offer a
// short tour: what it is, then where it now lives. Detected after each quarter from the Decisions view; each is offered once per game.
// To add one: give it an entry in UNLOCKS with a `where` (screen, section, target) and `found(view, summary)` that says if it just unlocked.
import { startTour, tourSeen, tourText, afterTour } from "./tour.js";
import { guideOff } from "./guide.js";

const model = (n) => (v) => (v.products?.level_term?.model_level ?? 0) >= n;
const bought = (name) => (v, s) => v.research_bought?.[name] === s.step - 1; // findings arrive in the quarter they are bought

/** key → { name, what, found, where: { screen, section?, group?, aid?, target, label }, task? } */
const UNLOCKS = {
  industry_stats: { name: "Industry statistics", found: bought("industry_stats"),
    what: "A snapshot of who is insured, at what price, by age and income. It fills the heatmap and the key-opportunity box.",
    where: { screen: "market", target: "#m-heatcard", label: "the heatmap on the Market page" },
    task: { text: "Click a square to pin its figures.", on: "#m-heatcard td[data-age]", event: "click", done: "That is how you read a niche: a low insured share with prices still high." } },
  expense_survey: { name: "Industry expense survey", found: bought("expense_survey"),
    what: "What rivals really spend per policy and as a share of premium, by size of book. It is the benchmark for your expense and commission assumptions.",
    where: { screen: "decisions", section: "pricing", group: "grp-expenses", aid: "costs", target: "#aid-costs", label: "Pricing, under Expenses and commission" } },
  rate_outlook: { name: "Interest-rate outlook", found: bought("rate_outlook"),
    what: "The rate model's expected path and a range for the next five years. It helps you pick the interest rate in your pricing basis.",
    where: { screen: "decisions", section: "pricing", group: "grp-basis", aid: "interest", target: "#aid-interest", label: "Pricing, in the pricing basis rates panel" } },
  reinsurance_quotes: { name: "Reinsurance quotes", found: (v, s) => s.step >= 4 || (v.reins?.turned_away ?? 0) > 0,
    what: "<b>Reinsurers now quote you a price.</b> Each prices from its own view of your book, and the card shows what each treaty does to your capital. Big sums above your retention limit need a treaty to be accepted.",
    where: { screen: "decisions", section: "reinsurance", target: "#t-kind", label: "Decisions, under Reinsurance" },
    task: { text: "<b>Try this:</b> choose <b>Quota share</b> in the New treaty box.", on: "#t-kind", event: "change", done: "Compare the quotes, then press <b>Use it</b> to fill the form. Nothing is bought until you run the quarter." } },
  own_mortality_study: { name: "Own mortality investigation", found: (v, s) => v.finding_steps?.own_mortality_study === s.step - 1,
    what: "<b>Your first mortality study is in.</b> It compares your deaths with what your prices expect, and says how much to trust that given how little data you have.",
    where: { screen: "decisions", section: "projects", group: "findings", target: '.finding[data-finding="own_mortality_study"]', label: "Decisions, Research and projects, under Your findings" },
    task: { text: "<b>Try this:</b> press <b>Use multiplier</b>.", on: '.finding[data-finding="own_mortality_study"] [data-use-finding]', event: "click", done: "It filled the multiplier in your pricing basis and pinned the finding beside it. Nothing changes until you run the quarter, and a change to the basis is a pricing project." } },
  external_mortality: { name: "External mortality data", found: (v, s) => ["ext_mortality_study", "ext_mortality_data_reinsurer", "ext_mortality_data_rival"].some((k) => v.finding_steps?.[k] === s.step - 1),
    what: "<b>Pooled data arrived.</b> It is other insurers' real deaths on your pricing basis. The card grades how alike their book is to yours: the less alike, the less your study trusts it.",
    where: { screen: "decisions", section: "projects", group: "findings", target: ".finding[data-finding^='ext_']", label: "Decisions, Research and projects, under Your findings" } },
  model_1: { name: "Full profit test (model level 1)", found: model(1),
    what: "Your profit test now shows NPV, IRR, margin and payback, and can solve for the premium that meets your rule.",
    where: { screen: "profit", target: "#pt-out .cols-main .card:last-child", label: "Key metrics on the Profit test page" } },
  model_2: { name: "Stress tests and capital (model level 2)", found: model(2),
    what: "The Profit test page now has stress tests, the margin strip and capital strain, so you can see how a price holds up when things go wrong.",
    where: { screen: "profit", target: "#pt-out .tabs", label: "the tabs on the Profit test page" },
    task: { text: "Open the Stress tab.", on: '#pt-out [data-tab="stress"]', event: "click", done: "Stresses show which assumption your price is most exposed to." } },
};

/** Wait (up to 4 s) for a page to draw the element a tour will point at. */
const waitFor = async (sel) => { for (let n = 0; n < 40 && !document.querySelector(sel)?.offsetParent; n++) await new Promise((r) => setTimeout(r, 100)); };
const idOf = (key, s) => `unlock-${s.seed}-${key}`;

/** Unlocks that have just arrived and not been offered yet, oldest first. */
export async function pendingUnlocks(py, summary) {
  if (!summary?.played_steps) return [];
  const v = await py.game("setup_view");
  return Object.entries(UNLOCKS).filter(([k, u]) => !tourSeen(idOf(k, summary)) && u.found(v, summary)).map(([k, u]) => ({ key: k, ...u }));
}

/** Offer the first pending unlock as a tour (after any tour now open). `nav(where)` takes the player there and returns when the page is drawn. */
export function offerUnlocks(list, summary, nav) {
  if (!list.length || guideOff()) return;
  const u = list[0], id = idOf(u.key, summary), w = u.where;
  const next = () => offerUnlocks(list.slice(1), summary, nav);
  afterTour(() => startTour({ id, onEnd: () => {}, steps: [
    { target: null, title: `Unlocked: ${u.name}`, body: tourText({ look: u.what, act: `It lives in ${w.label}. Want to see it?` }),
      actions: [{ label: "Show me →", run: async () => { await nav(w); await waitFor(w.target); startTour({ id: id + "-where", onEnd: () => afterTour(next), steps: [
        { target: w.target, place: "right", title: u.name, body: tourText({ look: `This is where <b>${u.name.toLowerCase()}</b> now shows.`, act: u.task ? u.task.text : undefined }), ...(u.task ? { task: { ...u.task } } : {}) },
      ] }); } }, { label: "Later", ghost: true }] },
  ] }));
}
