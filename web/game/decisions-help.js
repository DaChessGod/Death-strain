// Claude-written. Explanations for the Decisions page: tooltips (data-tip), the pricing-table descriptions, the starter-preset
// philosophies, the profit-test rule help, and the guided tour (tour.js). Text only; decisions.js wires it in.
// Facts about the mortality tables come from data/README.md, docs/sources.md and the SOA table database pages (checked 13 Dec 2026).
import { startTour, tourText } from "./tour.js";
import { $ } from "./ui.js";

/** Escape a string for use inside a data-tip="..." attribute. */
export const tip = (html) => String(html).replaceAll("&", "&amp;").replaceAll('"', "&quot;");
/** A small (?) that carries a tip: hover or focus it. */
export const q = (html) => `<span class="qm" tabindex="0" data-tip="${tip(html)}">?</span>`;

// ---------- mortality tables ----------
// "Lives studied" is what the source says; "use when" is advice for the player. Female/male ratio figures are from data/README.md note 6.
export const TABLES = {
  "SA85-90 light": { lives: "South African assured (life-insured) lives, 1985 to 1990, from the Actuarial Society of South Africa's continuing investigation. 'Light' is the part of that experience from the traditional life-insurance market, the people who bought cover before the 1990s.",
    sex: "One table for both sexes.", select: "3 years", use: "The game's default, and the mortality of a wealthy, well-underwritten book (the broker channel's top income groups land near it). Choose it if you expect to sell mainly to higher-income buyers with full underwriting.",
    watch: "It pre-dates the HIV epidemic, so it can understate deaths in a mass-market book. Watch A/E." },
  "SA85-90 heavy": { lives: "The same 1985 to 1990 South African investigation, the other part of it: lives from the newer, emerging markets. Its mortality is considerably higher than light.",
    sex: "One table for both sexes.", select: "3 years", use: "Choose it if you will sell to lower-income buyers, or simplified or no underwriting, where more of your policyholders are in poorer health. It gives higher premiums and a safer reserve.",
    watch: "Higher rates mean higher prices, so rivals on 'light' will undercut you. The source copy has two oddities (some select rows at ages 51 to 52, and rows for ages 15 to 20 that partly repeat the combined table)." },
  "SA85-90 combined": { lives: "The 1985 to 1990 South African experience as a whole: light and heavy blended, weighted by how many lives each had at the time.",
    sex: "One table for both sexes.", select: "3 years", use: "A middle road between the two. Choose it if you expect a mixed book and want one basis.",
    watch: "The weights reflect 1985 to 1990, not your book, so it fits few real portfolios exactly. Let your own experience set the multiplier m." },
  "AM92/AF92": { lives: "The UK Continuous Mortality Investigation, 1991 to 94: direct permanent assurances (whole life and endowment), medical and non-medical issues combined. AM92 is for males, AF92 for females, so this basis prices the two sexes differently. Ages 17 upwards.",
    sex: "Separate male and female rates (female mortality is about a third of male at 20, about 0.8 of it at 40, about 0.6 at 60).", select: "2 years",
    use: "The textbook table: it is what the exam *Formulae and Tables* print, so it is the one to learn on and to check your own calculations against. Choose it if you want sex-specific prices.",
    watch: "These are British lives, not South African: they have no HIV experience, so expect actual deaths above it in a mass-market book." },
};
export const tableHelp = (name) => {
  const t = TABLES[name];
  return t ? `<b>${name}</b><br><b>Lives studied:</b> ${t.lives}<br><b>Sex:</b> ${t.sex} <b>Select period:</b> ${t.select}.<br><b>Use it when:</b> ${t.use}<br><b>Watch out:</b> ${t.watch}` : "";
};

// ---------- starter presets ----------
export const PRESET_INFO = {
  starter: { name: "Recommended starter", idea: "Get a normal, balanced business going.",
    why: "A 10% margin is the game's own starting price list, R1m of marketing is enough reach for a start-up, and both channels with a broker agreement open the whole market. It is meant to be a safe first quarter, not the best play.",
    risk: "Nothing sets it apart from rivals; you win by price and reach alone." },
  cautious: { name: "Cautious", idea: "Protect capital first, grow later.",
    why: "A fatter 15% margin and half the marketing, direct only, so fewer applications, little commission to pay and no broker fee. Each policy earns more, losses stay small, and cover stays well above the 1.5 target while you learn how your own deaths and costs behave.",
    risk: "You will sell little at 20% if rivals are cheaper, and a small book gives little experience to learn from." },
  growth: { name: "Aggressive growth", idea: "Buy market share now, earn it back later.",
    why: "A 3% margin and R3m of marketing across both channels. Cheaper than rivals fills your book quickly; policies that stay in force pay back over many years, and a big book spreads your fixed costs.",
    risk: "Every new policy needs a reserve and commission up front, so cover can fall fast. Check NPV and cover in the impact preview before you run it." },
};
export const presetHelp = `<b>Starter presets</b> set the three key levers (and the office) in one click. Nothing is final: change any number afterwards. Choosing one shows its idea and its risk under the levers.
<p class="note">They are three <b>philosophies</b>, not the only ways to play: a different margin, a narrow target group, a different table or lean staffing can beat all three. The Market page shows where.</p>`;
export function presetCard(name) {
  const p = PRESET_INFO[name]; if (!p) return "";
  return `<div class="info" style="margin-top:.6rem"><b>${p.name}: ${p.idea}</b> ${p.why}<br><span class="note"><b>Risk:</b> ${p.risk} Change any lever afterwards to make it your own.</span></div>`;
}

// ---------- the key levers and channels ----------
export const TIP = {
  margin: `<b>Margin (loading)</b><p>The profit you build into each premium, as a share of the premium. The rate card is the premium at which expected claims, expenses and commission are covered, plus this loading.</p><p class="note">Higher: more profit per policy, fewer sales. Lower: more sales, thinner profit. Rough guide: about 5 to 15%; the Market page's "fair price" is what a 10% after-tax margin looks like.</p>`,
  marketing: `<b>Marketing budget</b><p>Rand a quarter spent on reaching shoppers on the <b>direct</b> channel. Reach rises with spend, with diminishing returns, and does not help the broker channel.</p><p class="note">Spend roughly what your underwriters can process: extra applications you cannot underwrite are turned away, and you have paid for them.</p>`,
  channels: `<b>Distribution channels</b><p>How buyers find you. You can use one or both.</p>
    <p><b>Broker:</b> independent advisers who sell you to their clients. They reach many more people, especially in the higher income bands (about 60% of the top band and 2% of the lowest), and clients lapse less (about 15% a year at first, against 25% direct). They take <b>commission</b> and you need a one-off <b>agreement</b>.</p>
    <p><b>Direct:</b> your own website and call centre. No commission and no agreement, but reach depends on your marketing budget (and falls for buyers over 55). Direct buyers lapse faster, and their early deaths run lower than a table expects (a stronger "select" effect, fading over about two years), so early A/E looks flattering.</p>`,
  broker: `<b>Broker channel</b><p>Needs a signed agreement (a one-off fee). Wide reach, commission paid, lower lapses. Switch it off to stop selling through brokers; policies already sold stay.</p>`,
  direct: `<b>Direct channel</b><p>Sell without a middleman. Reach comes from your marketing budget. No commission, higher lapses.</p>`,
};

// ---------- pricing ----------
export const RATE_CARD = `<b>The rate card</b> is your price list: the rate per R1,000 of cover, for each age, sex and term. The game builds it for you from your <b>pricing basis</b> (mortality table, multiplier, interest), your <b>expense and commission assumptions</b> and your <b>margin</b>: it is the premium that exactly meets your profit-test rule, so it is the "correct" price on your own numbers.`;
export const SCALE_HELP = `<b>Premium level vs the rate card</b>
<p>The slider multiplies <b>every</b> rate on the card by one number. 1.00 charges the rate card as built; 0.90 charges 10% less; 1.10 charges 10% more.</p>
<p class="note">It is a quick price knob when you do not want to rebuild the card. Below 1 you sell more but give away margin you built in, so check NPV in the impact preview. Above 1 you earn more per policy and sell less. To change what the card is built from, change the margin or the assumptions instead.</p>`;

export const COST = {
  I: { name: "Initial expense per policy", what: "The one-off cost of taking on a new policy: underwriting, medical evidence, setting up the record, issue paperwork.",
    up: "Raise it if you underwrite fully, buy medical evidence, or your experience report shows a unit cost above this.", down: "Lower it if you simplify underwriting or your systems are cheap; a lower figure lowers the premium and wins sales, but it is only safe if the real cost is that low." },
  e: { name: "Renewal expense per policy", what: "The yearly cost of keeping a policy on the books: billing, servicing, admin, the share of overhead per policy.",
    up: "Raise it while your book is small, since fixed costs are spread over few policies, or if the experience analysis shows a higher unit cost.", down: "Lower it as the book grows and fixed costs spread out. It is paid every year, so an error compounds over a 20-year policy." },
  f: { name: "Claim expense", what: "The cost of handling each death claim: assessment, investigation, payment.",
    up: "Raise it if you check claims closely or expect disputed claims.", down: "Lower it if you pay claims quickly with little checking. It is small next to the claim itself, so it moves the price least." },
  c0: { name: "Initial commission", what: "A share of the <b>first</b> year's premium paid to the broker who sold the policy. Rivals typically pay a large first-year share and a small renewal share. By law a broker gets at most 3.25% for each year of the term and never more than 85%, so anything above the cap is not paid (funeral cover has no cap). If a policy lapses early the broker pays some back: all of it up to 6 months, half at a year, none after two years.",
    up: "Raise it to attract brokers and sales; it is a cost the premium has to cover, so rates rise.", down: "Lower it if you sell mainly direct (no broker is paid) or want a cheaper rate card. Brokers may then favour rivals. If you set it below what you actually pay, you lose money on every sale." },
  cr: { name: "Renewal commission", what: "A share of <b>every later</b> year's premium, paid for as long as the policy stays in force. It keeps the broker interested in the client.",
    up: "Raise it to keep brokers loyal and lapses low, at the cost of higher rates.", down: "Lower it for a cheaper card, but a broker has less reason to keep the client. It runs for many years, so a small share adds up." },
};
export const costTip = (k) => { const c = COST[k]; return `<b>${c.name}</b><p>${c.what}</p><p><b>Raise it when:</b> ${c.up}</p><p><b>Lower it when:</b> ${c.down}</p><p class="note">These are what you <b>assume</b> when pricing. What you actually pay shows in the experience analysis (unit costs), and the industry expense survey (Research and projects) shows what rivals spend.</p>`; };

export const INTEREST_HELP = `<b>Interest i</b>
<p>The yearly rate used to discount the claims and expenses you will pay in the future. A <b>higher</b> i makes future costs look cheaper, so the premium falls (and reserves fall). A <b>lower</b> i is prudent: higher premium, bigger reserve.</p>
<p class="note"><b>How to choose:</b> 4% is the standard textbook rate (the exam <i>Formulae and Tables</i> use it; it is what to pick to check your work). Your assets earn the current market rate, which moves from quarter to quarter (shown under "Interest rates now" below), and loans cost prime on top. Price a point or two <b>below</b> the rate you expect to earn over the life of the policy, not today's rate, so a fall in rates does not turn the policy loss-making; the profit test's "earned rate −1 point" stress shows how much it matters. Do not price at the earned rate itself unless you accept the profit vanishing when rates fall.</p>`;
export const MULT_HELP = `<b>Multiplier m</b><p>Scales the table's death rates. 1.00 uses the table as printed; 1.20 assumes 20% more deaths. Start at 1 and move it as your A/E (actual over expected deaths) builds credibility.</p>`;

// ---------- profit-test rule ----------
export const RULE = {
  margin: { label: "Profit margin", unit: "share of premium", def: "Profit margin: the profit (NPV) as a share of the present value of premiums, both discounted at the risk discount rate (RDR, the yearly return you require on money tied up in the business, 12%).",
    target: "The share of every rand of premium you want left as profit after claims, costs and commission, in today's money. 0.05 = 5%. About 0.05 to 0.15 is usual; the Market page's fair price uses 10% after tax." },
  npv: { label: "Net present value (NPV)", unit: "rand per policy", def: "The value today of every year's profit on one policy, each discounted at the RDR: the risk discount rate, the yearly return you demand on money tied up in the business (12% by default). A rand of profit in ten years is worth less to you than a rand now, and RDR says how much less.",
    target: "Rand of profit you want per policy, in today's money. 0 = just earn the RDR; anything above is extra. A big policy earns more rand than a small one, so margin is the fairer rule across sizes." },
  irr: { label: "Internal rate of return (IRR)", unit: "a year, as a fraction", def: "The yearly return that makes the policy's profits worth exactly nothing in present value terms: the rate of return on the money you put in at the start.",
    target: "The return you demand on the capital you tie up in a policy. 0.15 = 15% a year. Should be above the RDR; unlike margin it ignores how big the profit is." },
  payback: { label: "Discounted payback", unit: "years", def: "How many years until the policy's discounted profits have repaid its up-front loss (new-business strain).",
    target: "The longest you will wait to get your money back. 5 = repaid within five years. Shorter protects cash and capital; a 20-year policy that only pays back in year 15 is risky." },
};
export const RULE_HELP = `<b>Profit-test rule</b><p>The standard a price must meet. The game solves for the premium that exactly meets it, and that premium becomes your rate card.</p>
<p><b>Rule</b> says how you measure profit: margin, NPV, IRR or payback (pick one and the box below explains it). <b>Target</b> is the number you want to hit on that measure. <b>RDR</b> (risk discount rate, 12%) is the yearly return you require on money tied up in the business: profit is worth less to you the later it comes.</p>`;
export const ruleHint = (kind) => { const r = RULE[kind]; return r ? `<b>${r.label}</b> (${r.unit}).<br>${r.def}<br><b>Target:</b> ${r.target}` : ""; };

export const REVIEWABLE_HELP = `<b>Reviewable premiums</b><p>Policies sold on reviewable terms keep their premium for a guarantee period, then you may raise it. It lets you start cheaper and correct later if claims or costs come in worse than you priced for.</p><p><b>Risk:</b> a raise makes some policyholders lapse, and the healthiest ones leave first, so the people who stay are riskier. Rivals who did not raise win those customers. Only policies sold after you switch this on are reviewable; policies already sold keep their premium for life.</p>`;
export const REVIEW_HELP = `<b>Raise in-force premiums</b><p>Raises the premium on every reviewable policy that is past its guarantee, by the percentage you set. Allowed once a year, at most the cap shown. Premiums rise next quarter. Expect extra lapses: the bigger the raise compared with rivals' prices, the more people leave.</p>`;
export const LAPSE_HELP = `<b>Allow for lapses in pricing</b>
<p>Ticked: the profit test assumes some policyholders will lapse (stop paying) and prices on that. Unticked: it assumes every policy stays in force to the end of its term.</p>
<p><b>Pros:</b> a more honest price. Policies that lapse early often have not repaid their set-up cost, so ignoring lapses overstates profit. Rate cards that allow for lapses are usually a little <b>cheaper</b> on pure risk cover, because fewer people are around to claim in the later, high-mortality years.</p>
<p><b>Cons:</b> you are betting on your lapse assumption. If fewer people lapse than you assumed, you under-charged; and a lapse-supported price can fall short badly if lapses are low, especially for policies that build reserves. Prudent pricers leave lapses out and treat them as a bonus.</p>
<p class="note">The lapse survey (Research and projects) shows what the industry saw.</p>`;
export const NOTE_HELP = `<b>Your note</b>
<p>A line explaining <b>why</b> you made this quarter's changes. It is saved with the quarter in your History.</p>
<p class="note">Why keep one: in six quarters you will not remember why you cut the margin. Looking back at the note next to the result tells you whether the reasoning was right, and that is how you learn which decisions work. It also helps you see whether a result came from luck or from your choice.</p>`;

export const CORE_TABS_HELP = `<b>Core decisions</b> are the ones you will revisit most often: pricing, marketing, distribution, underwriting, staffing, and research and projects. Click a name on the left to open its tab. <b>Advanced</b> (reserving basis, reinsurance, loans and office) is opened with the Advanced button and holds the less frequent decisions.`;

// ---------- the tour ----------
const openGroup = (id) => { const g = $(id); if (g) g.open = true; };
const closeGroups = () => document.querySelectorAll("#decisions-form details.grp").forEach((g) => (g.open = false));

export function startDecisionsTour(api) {
  const { openSection, showAid = () => {}, hideAids = () => {} } = api;
  const pricing = () => { closeGroups(); hideAids(); openSection("pricing"); };
  const group = (id) => () => { openSection("pricing"); closeGroups(); hideAids(); openGroup(id); };
  startTour({ id: "decisions", steps: [
    { target: null, title: "The Decisions page", body: tourText({
      look: "This is where you run the company. The page has <b>key levers</b> at the top, <b>decision tabs</b> down the left and an <b>impact preview</b> on the right.",
      act: ["Change what you want.", "Watch the preview react.", "Press <b>Run quarter</b>."], note: "Nothing is final until you run the quarter, and your draft is kept if you visit other pages." }) },
    { target: ".lev-grid", title: "The key levers", body: tourText({
      look: `Three numbers do most of the work:
        <ul><li><b>Margin</b>: the profit built into your price. Try 10 to 20%.</li><li><b>Marketing budget</b>: money spent on being found. No marketing, no direct sales.</li><li><b>Channels</b>: <b>broker</b> gives reach, <b>direct</b> gives cheaper policies.</li></ul>` }),
      task: { text: "Change the <b>margin</b>: drag the slider or type a number.", on: ".lev-grid input", event: "input",
        done: "The impact preview moves as you type. Only your draft changes until you run the quarter." } },
    { target: "#preset-label", title: "Starter presets", body: tourText({
      look: `A preset fills the key levers in one click:
        <ul><li><b>Recommended starter</b>: 10% margin, R1m marketing, both channels.</li><li><b>Cautious</b>: 15% margin, half the marketing, direct only. Slow, safe.</li><li><b>Aggressive growth</b>: 3% margin, R3m marketing. Buys share, waits for profit.</li></ul>`,
      note: "Three philosophies, not the only choices. Anything in between, or a niche from the Market page, may suit your plan better." }) },
    { target: ".dec-nav", place: "right", title: "The decision tabs", body: tourText({
      look: "<b>Core</b>: Pricing, Marketing, Distribution, Underwriting, Staffing, Research and projects. <b>Advanced</b> (click to open): Reserving, Reinsurance, Loans, Office." }),
      task: { text: "Click <b>Marketing</b>, then any other tab.", on: ".dec-nav button[data-sec]", done: "Each tab holds its own decisions. We will walk through them in a moment, starting with Pricing." }, before: pricing },
    { target: ".slider", title: "Pricing: premium level", body: tourText({
      look: "Your <b>rate card</b> is your price list. This slider multiplies every price on it by one number.",
      act: ["Start at <b>1.00</b>.", "Compare your prices with rivals on the Market page.", "Go a little below the cheapest rival to win sales, but keep the NPV in the preview positive."] }), before: pricing },
    { target: "#grp-expenses", title: "Pricing: expenses and commission", body: tourText({
      look: `What you <b>assume</b> a policy costs. The price must cover it.
        <ul><li><b>Initial</b>: set-up cost of a new policy.</li><li><b>Renewal</b>: yearly running cost per policy.</li><li><b>Claim</b>: cost of handling a claim.</li><li><b>Commission</b>: share of premium paid to brokers, in year one and later.</li></ul>`,
      act: "Start with the defaults. After a few quarters, move them towards what you really pay.", note: "Too low and you lose money on every sale. Too high and rivals undercut you." }), before: group("grp-expenses") },
    { target: "#aid-costs", title: "Pricing: cost statistics", body: tourText({
      look: "The statistics button under expenses opens, right here, <b>your own costs per policy</b>, what <b>rivals of your size</b> spend and what <b>commission</b> is normal.",
      note: "Any decision with a number behind it gets a button like this, with a link to the full page." }), before: () => { group("grp-expenses")(); showAid("costs"); } },
    { target: "#grp-basis", title: "Pricing: the pricing basis", body: tourText({
      look: `The mortality assumptions behind your price:
        <ul><li><b>Table</b>: whose deaths your price assumes. Hover each for the lives studied.</li><li><b>Multiplier m</b>: scales the table up or down. Start at 1.</li><li><b>Interest i</b>: discounts future costs. Higher gives cheaper but riskier prices.</li></ul>`,
      act: "Pick a table that matches who you sell to, and an interest rate a point or two below what you expect to earn." }), before: group("grp-basis") },
    { target: "#aid-basis", title: "Pricing: tables and your experience", body: tourText({
      look: "This button lays the tables side by side (death rates per 1,000 by age) and shows <b>your own experience</b>: actual against expected deaths, and how far to trust them.",
      note: "The multiplier and interest labels are clickable too: they open ways to scale mortality, and the history and forecast of interest rates." }), before: () => { group("grp-basis")(); showAid("basis"); } },
    { target: "#grp-profit", title: "Pricing: the profit-test rule", body: tourText({
      look: `The standard your price must meet. It is how the rate card is built.
        <ul><li><b>Rule</b>: margin, NPV, IRR or payback.</li><li><b>Target</b>: the number to hit on that rule. Hover it.</li><li><b>Lapses</b>: whether pricing assumes some policyholders leave.</li></ul>`,
      act: "A margin of 5 to 10% is a fair first aim. An IRR above your RDR (12%) beats your cost of capital." }), before: group("grp-profit") },
    { target: "#aid-profit", title: "Pricing: does the policy pass?", body: tourText({
      look: "A model policy's <b>margin, NPV, IRR and payback</b> against your target, and what the <b>RDR</b> (the yearly return you demand) means.",
      act: "Change the rule or target above and see at once whether the price passes." }), before: () => { group("grp-profit")(); showAid("profit"); } },
    { target: "#grp-review", title: "Pricing: reviewable premiums", body: tourText({
      look: "Normally a policy keeps its premium for life. <b>Reviewable</b> policies can be raised after a guarantee period, so you can start cheaper.",
      note: "<b>Beware:</b> a raise makes people lapse, healthiest first, so the book left behind is riskier." }), before: group("grp-review") },
    { target: ".panel[data-sec=marketing] .mkt-grid", title: "Marketing tab", body: tourText({
      look: "Marketing is how people hear of you on the <b>direct</b> channel. The budget is the same as the key lever. The readout shows how much of the market it reaches, with diminishing returns.",
      act: "Set the budget, then check last quarter's results: applicants lost for lack of underwriter time means you spend more than you can process.", note: "Items marked 🔒 are what you can unlock later." }), before: () => openSection("marketing") },
    { target: ".panel[data-sec=distribution] table.reach", title: "Distribution tab", body: tourText({
      look: "Compares <b>broker</b> and <b>direct</b>: who they reach, what they cost, how long customers stay.",
      note: "Signing a broker agreement costs a one-off fee and opens the channel from next quarter. After that you pay commission only on what brokers sell." }), before: () => openSection("distribution") },
    { target: ".panel[data-sec=underwriting] table.uwm", title: "Underwriting tab", body: tourText({
      look: "You offer a <b>menu</b>: full medical, simplified or none, each with its own premium adjustment. <b>Each applicant chooses.</b>",
      act: ["Tick the levels to offer.", "Set the adjustments: a discount for a full medical attracts healthy buyers, and a loading on none is the price of not knowing who you insure."], note: "Hover a level for what it means." }), before: () => openSection("underwriting") },
    { target: ".panel[data-sec=staffing] details.team", title: "Staffing tab", body: tourText({
      look: "Actuaries work in <b>three teams</b>. A qualified actuary gives a project a quarter; <b>junior analysts</b> add 0.4 each and can qualify with paid exams.",
      act: "Set everyone's pay as a % of the market rate. Pay well and they stay; pay badly and rivals poach them.", note: "Hover a job for what it does. Hires arrive next quarter." }), before: () => openSection("staffing") },
    { target: ".panel[data-sec=projects] .info", title: "Research and projects", body: tourText({
      look: `This is <b>how your company makes progress</b>.
        <ul><li><b>Research</b> costs money and buys knowledge: market statistics, rival costs, interest rates, why people lapse.</li><li><b>Projects</b> cost actuary time: repricing, model upgrades, new products.</li></ul>`,
      note: "Each card shows what it needs in colour, and <b>More</b> explains it. More actuaries means more projects a quarter." }), before: () => openSection("projects") },
    { target: ".panel[data-sec=reserving] .info", title: "Advanced: reserving basis", body: tourText({
      look: "<b>Reserves</b> are the money held back for policies already sold. You may reserve on different assumptions from your pricing ones.",
      note: "Prices can be hopeful to win business; reserves should be honest or cautious. Heavier assumptions cut profit today and cushion you later." }), before: () => { $("adv-list").hidden = false; openSection("reserving"); } },
    { target: ".panel[data-sec=reinsurance] .info", title: "Advanced: reinsurance", body: tourText({
      look: "<b>Insurance for your insurance company.</b> A reinsurer takes part of your risk for part of your premium. It lowers the capital you must hold and steadies results, at some cost to profit.",
      note: "Hover a treaty card: a share of everything (quota share), only big policies (surplus), or only big claims or bad years (excess of loss)." }), before: () => { $("adv-list").hidden = false; openSection("reinsurance"); } },
    { target: ".panel[data-sec=financing] .info", title: "Advanced: loans and financing", body: tourText({
      look: "Borrow, or raise shares, to <b>get capital you cannot earn fast enough</b>: to grow, lift solvency cover, buy an office or survive a cash squeeze.",
      note: "Debt costs interest every quarter and must be repaid, so borrow for a reason you can name. Each card shows its cost and when it is allowed." }), before: () => { $("adv-list").hidden = false; openSection("financing"); } },
    { target: ".panel[data-sec=office] .off-grid", title: "Advanced: office", body: tourText({
      look: "The office caps how big each team can grow: <b>leaders</b> and <b>juniors</b> in every team. Each card shows the limits, rent, moving cost and purchase price.",
      act: "Move up a size before you grow a team: hiring above the limit is refused.", note: "Renting is flexible. Buying ties up capital but stops the rent." }), before: () => { $("adv-list").hidden = false; openSection("office"); } },
    { target: "#note-field", title: "Your note", body: tourText({
      look: "A line on <b>why</b> you made these changes. It is saved with the quarter in your History.",
      note: "A decision you cannot remember the reason for is one you cannot learn from." }), before: pricing },
    { target: "#impact", place: "left", title: "The impact preview", body: tourText({
      look: `Every change flows in here <b>as you type</b>:
        <ul><li><b>Rates</b> per R1,000, old against new.</li><li><b>Share of new sales</b>, if rivals keep their prices.</li><li><b>Profit per policy</b> (NPV, IRR, margin). Needs a model upgrade.</li><li><b>SCR cover and free assets</b>: can you afford the growth?</li></ul>`,
      note: "Expected values: the quarter still has random deaths." }), before: pricing },
    { target: null, title: "That is the Decisions page", body: tourText({
      look: "You have seen every tab and the preview.", act: ["Pick a preset or set your own numbers.", "Check the preview and add a note.", "Press <b>Run quarter</b>."], note: "Replay this tour from the button at the top of the page." }),
      actions: [{ label: "Check prices: Profit test →", run: () => document.dispatchEvent(new CustomEvent("goto", { detail: { screen: "profit", tour: true } })) }, { label: "Stay here", ghost: true }] },
  ] });
}
