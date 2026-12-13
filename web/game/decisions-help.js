// Claude-written. Explanations for the Decisions page: tooltips (data-tip), the pricing-table descriptions, the starter-preset
// philosophies, the profit-test rule help, and the guided tour (tour.js). Text only; decisions.js wires it in.
// Facts about the mortality tables come from data/README.md, docs/sources.md and the SOA table database pages (checked 13 Dec 2026).
import { startTour } from "./tour.js";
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
    why: "A 15% margin is the game's own starting price list, R1m of marketing is enough reach for a start-up, and both channels with a broker agreement open the whole market. It is meant to be a safe first quarter, not the best play.",
    risk: "Nothing sets it apart from rivals; you win by price and reach alone." },
  cautious: { name: "Cautious", idea: "Protect capital first, grow later.",
    why: "A fatter 20% margin and half the marketing, direct only, so fewer applications, little commission to pay and no broker fee. Each policy earns more, losses stay small, and cover stays well above the 1.5 target while you learn how your own deaths and costs behave.",
    risk: "You will sell little at 20% if rivals are cheaper, and a small book gives little experience to learn from." },
  growth: { name: "Aggressive growth", idea: "Buy market share now, earn it back later.",
    why: "An 8% margin and R3m of marketing across both channels. Cheaper than rivals fills your book quickly; policies that stay in force pay back over many years, and a big book spreads your fixed costs.",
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
  margin: `<b>Margin (loading)</b><p>The profit you build into each premium, as a share of the premium. The rate card is the premium at which expected claims, expenses and commission are covered, plus this loading.</p><p class="note">Higher: more profit per policy, fewer sales. Lower: more sales, thinner profit. Rough guide: about 10 to 20%; the Market page's "fair price" is what a 10% after-tax margin looks like.</p>`,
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
  c0: { name: "Initial commission", what: "A share of the <b>first</b> year's premium paid to the broker who sold the policy. Rivals typically pay a large first-year share and a small renewal share.",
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
    { target: null, title: "The Decisions page", body: `<p>This is where you run the company. Each quarter you change what you want, see what it would do, then press <b>Run quarter</b>.</p>
      <p>The page has <b>key levers</b> at the top (the few things that move results most), a set of <b>decision tabs</b> down the left, and an <b>impact preview</b> on the right that recalculates as you type.</p>
      <p class="note">Nothing is final until you run the quarter, and your draft is kept if you visit other pages.</p>` },
    { target: ".lev-grid", title: "The key levers", body: `<p>Three numbers do most of the work, so they sit at the top:</p>
      <p><b>Margin:</b> the profit you build into the price. It decides how many people buy and how much you keep on each. Try about 10 to 20%.</p>
      <p><b>Marketing budget:</b> money spent on being found. No marketing, no direct sales. Roughly match what your underwriters can handle.</p>
      <p><b>Distribution channels:</b> broker and/or direct, as covered by the (?) tips. Brokers give reach, direct gives cheaper policies.</p>
      <p><b>You can change all of them, any quarter.</b> Hover over each name for a fuller explanation.</p>` },
    { target: "#preset-label", title: "Starter presets", body: `<p>A preset fills the key levers in one click, so you can begin with a plan.</p>
      <p><b>Recommended starter</b>: balanced, a 15% margin, R1m marketing, both channels. <b>Cautious</b>: a 20% margin, half the marketing, direct only: protect capital, grow slowly. <b>Aggressive growth</b>: an 8% margin and R3m marketing: buy market share and wait for profit.</p>
      <p>They are three philosophies, not the only choices. Anything between, or a niche from the Market page, may be better for your plan.</p>` },
    { target: ".dec-nav", place: "right", title: "Several decision tabs", body: `<p>There is more than pricing. <b>Core decisions</b>: Pricing, Marketing, Distribution, Underwriting, Staffing, and Research and projects. <b>Advanced</b> (click to open): Reserving basis, Reinsurance, Loans and financing, and Office.</p>
      <p>Click any name to see its options. Right now we are on <b>Pricing</b>, so we will go through it line by line.</p>`, before: pricing },
    { target: ".slider", title: "Pricing: premium level", body: `<p>The <b>rate card</b> is your price list, built from your assumptions and margin. This slider multiplies every price on it by one number.</p>
      <p><b>Why it matters:</b> price is the biggest reason a buyer picks you or a rival. <b>How to decide:</b> start at 1.00 and look at your prices against rivals on the Market page. A little under the cheapest rival wins sales; check the NPV in the impact preview stays positive.</p>`, before: pricing },
    { target: "#grp-expenses", title: "Pricing: expenses and commission", body: `<p>What you <b>assume</b> a policy costs. The price has to cover them, so each one moves your rates.</p>
      <ul><li><b>Initial expense</b>: set-up cost of a new policy. Higher if you underwrite fully.</li><li><b>Renewal expense</b>: yearly running cost per policy. Starts high with a small book.</li><li><b>Claim expense</b>: cost of handling a claim. Small effect.</li><li><b>Initial / renewal commission</b>: share of premium paid to brokers in year one / every later year.</li></ul>
      <p><b>How to decide:</b> start from the defaults, which are the game's starter figures. After a few quarters the experience analysis shows what you really pay per policy: move the assumptions towards it. The industry expense survey shows what rivals spend. Set too low and you lose money on every sale; too high and rivals undercut you.</p>`, before: group("grp-expenses") },
    { target: "#aid-costs", title: "Pricing: what do costs and commission really look like?", body: `<p>Under expenses there is a <b>statistics button</b>. It opens, right here, your own costs per policy from last year, what rivals of your size spend, and what commission is normal, so you can set these numbers without leaving the page.</p><p>Every decision that has a number behind it gets a button like this, with a pointer to the full page when you want more.</p>`, before: () => { group("grp-expenses")(); showAid("costs"); } },
    { target: "#grp-basis", title: "Pricing: the pricing basis", body: `<p>The mortality assumptions behind your price.</p>
      <ul><li><b>Table</b>: whose deaths your price assumes. Hover each table for the lives studied. SA85-90 are South African insured lives; AM92/AF92 are British.</li><li><b>Multiplier m</b>: scales the table up or down. Start at 1 and change it as your A/E builds up.</li><li><b>Interest i</b>: the rate used to discount future costs. Higher i gives cheaper prices but riskier ones. The box below shows where market interest rates are now and how they have moved: they change every quarter.</li></ul>
      <p><b>How to decide:</b> use a table that matches who you sell to (heavy for mass market, light for wealthy buyers), and an interest rate a point or two below what you expect to earn.</p>`, before: group("grp-basis") },
    { target: "#aid-basis", title: "Pricing: compare tables and see my own experience", body: `<p>This button puts the mortality tables side by side, death rates per 1,000 by age, and shows <b>your own experience</b>: actual against expected deaths and how much to trust them. It also suggests a multiplier once you have a year of data.</p><p>The <b>multiplier</b> and <b>interest</b> labels above are clickable too: they open options for scaling mortality, and the history and forecast of interest rates.</p>`, before: () => { group("grp-basis")(); showAid("basis"); } },
    { target: "#grp-profit", title: "Pricing: the profit-test rule", body: `<p>The standard your price must meet, which is how the rate card is built.</p>
      <ul><li><b>Rule</b>: margin, NPV, IRR or payback: how profit is measured.</li><li><b>Target</b>: the number you want to hit on that rule. Its meaning changes with the rule: hover it.</li><li><b>Lapses</b>: whether pricing assumes some policyholders leave. Hover it for the pros and cons.</li></ul>
      <p><b>How to decide:</b> margin of 5 to 10% is a reasonable aim at first. IRR above your RDR (12%) means the policy beats your cost of capital.</p>`, before: group("grp-profit") },
    { target: "#aid-profit", title: "Pricing: where my policy stands against this rule", body: `<p>This panel shows a model policy's <b>profit margin, NPV, IRR and payback</b> against the target you chose, and explains the <b>RDR</b>, the yearly return you demand. Change the rule or the target above and you can see straight away whether the price passes.</p>`, before: () => { group("grp-profit")(); showAid("profit"); } },
    { target: "#grp-review", title: "Pricing: reviewable premiums", body: `<p>Normally a policy keeps its premium for life. Tick <b>reviewable</b> and new policies can have their premium raised after a guarantee period, so you can start cheaper.</p><p>The <b>raise</b> box lifts premiums on reviewable policies past their guarantee, once a year, up to a cap. <b>Beware:</b> a raise makes people lapse, healthiest first, so the book that remains is riskier.</p>`, before: group("grp-review") },
    { target: ".panel[data-sec=marketing] .mkt-grid", title: "Marketing tab", body: `<p>Marketing is how people hear of you on the <b>direct</b> channel. The slider here is the same budget as the key lever; the readout shows how much of the market it reaches, with diminishing returns, and how far each extra R100,000 goes.</p>
      <p><b>What to do here:</b> set the budget, then look at last quarter's results below it: applicants lost for lack of underwriter time means you are spending more than you can process. Brand building, below the readout, builds awareness slowly over years. Faded items marked 🔒 are what you can unlock later.</p>`, before: () => openSection("marketing") },
    { target: ".panel[data-sec=distribution] table.reach", title: "Distribution tab", body: `<p>Compares the <b>broker</b> and <b>direct</b> channels: who they reach, what they cost and how long customers stay. <b>Signing a broker agreement</b> costs a one-off fee and opens the broker channel from the next quarter; after that you pay commission only on policies brokers sell.</p>`, before: () => openSection("distribution") },
    { target: ".panel[data-sec=underwriting] table.uwm", title: "Underwriting tab", body: `<p>Instead of one level for everyone, you now offer a <b>menu</b>: full medical, simplified or none, each with its own premium adjustment, and <b>each applicant chooses</b>. A discount for a full medical attracts healthy buyers; a loading on "none" is the price of not knowing who you are insuring.</p><p>Tick which levels to offer, set the adjustment, and watch the share of sales and deaths per 1,000 policy-years for each level as the data builds. Hover a level for what it means. Rivals offer menus too.</p>`, before: () => openSection("underwriting") },
    { target: ".panel[data-sec=staffing] details.team", title: "Staffing tab", body: `<p>Your actuaries work in <b>three teams</b>: a qualified actuary gives a project a quarter, and <b>junior analysts</b> add 0.4 each and can qualify if you pay for exams. You <b>choose everyone's pay</b> as a % of the market rate; pay well and they stay, pay badly and rivals poach them. Hover a job for what it does. Hires arrive next quarter.</p>`, before: () => openSection("staffing") },
    { target: ".panel[data-sec=projects] .info", title: "Research and projects", body: `<p>This is <b>how your company makes progress</b>.</p>
      <p><b>Research</b> costs money and gives you knowledge: market statistics, what rivals spend, where interest rates may go, why people lapse. <b>Projects</b> cost your actuaries' time: repricing, model upgrades, new products. Hover any report for what it does, what it costs and how heavy it is.</p>
      <p>More actuaries means more projects a quarter; better knowledge means better decisions on every other tab.</p>`, before: () => openSection("projects") },
    { target: ".panel[data-sec=reserving] .info", title: "Advanced: reserving basis", body: `<p>The <b>Advanced</b> tabs are used less often but matter. <b>Reserving</b> is the money you hold back for policies already sold.</p>
      <p>You may reserve on different assumptions from your pricing ones: prices can be hopeful to win business, reserves should be honest or cautious. Heavier assumptions lower profit and cover today and cushion you later; lighter ones flatter today and risk a correction at the year-end.</p>`, before: () => { $("adv-list").hidden = false; openSection("reserving"); } },
    { target: ".panel[data-sec=reinsurance] .info", title: "Advanced: reinsurance", body: `<p><b>Reinsurance is insurance for your insurance company.</b> A reinsurer takes part of your risk for part of your premium. It lowers the capital you must hold and steadies results, at the cost of some profit.</p>
      <p>Hover each treaty card to see how that kind works: a share of everything (quota share), only the big policies (surplus), or only the big claims or bad years (excess of loss).</p>`, before: () => { $("adv-list").hidden = false; openSection("reinsurance"); } },
    { target: ".panel[data-sec=financing] .info", title: "Advanced: loans and financing", body: `<p>You borrow, or raise shares, to <b>get capital you cannot earn fast enough</b>: to grow, to lift a low solvency cover, to buy an office or to survive a cash squeeze. Debt costs interest every quarter and has to be repaid, so borrow for a reason you can name.</p>
      <p>Each card shows what the option costs and when it is allowed.</p>`, before: () => { $("adv-list").hidden = false; openSection("financing"); } },
    { target: ".panel[data-sec=office] .off-grid", title: "Advanced: office", body: `<p>The office decides how big each team can grow: a number of <b>leaders</b> (qualified people) and <b>juniors</b> under them, in every team. Each card shows an office size with those limits, its rent, moving cost and purchase price. Hiring above the limits is refused, so move up a size before you grow a team. Renting is flexible; buying ties up capital but stops the rent.</p>`, before: () => { $("adv-list").hidden = false; openSection("office"); } },
    { target: "#note-field", title: "Your note", body: `<p>A line on <b>why</b> you made these changes. It is saved with the quarter in your History, so later you can check whether your reasoning held up. A decision you cannot remember the reason for is one you cannot learn from.</p>`, before: pricing },
    { target: "#impact", place: "left", title: "The impact preview", body: `<p>Every change on this page flows into this panel, <b>as you type</b>:</p>
      <ul><li><b>Rates</b> per R1,000: your new price list against the old one (margin, expenses, commission and table all move it).</li><li><b>Share of new sales</b>: how the market would react to your prices, if rivals keep theirs.</li><li><b>Profit per policy (NPV), IRR and margin</b>: what your assumptions and rule give. Needs a model upgrade.</li><li><b>SCR cover and free assets</b>: whether you can afford the growth.</li></ul>
      <p><b>Try it:</b> change the margin or an expense now and watch the numbers move. The arrows show before → after. They are expected values: the quarter still has random deaths.</p>`, before: pricing },
    { target: null, title: "That is the Decisions page", body: `<p>Pick a preset or set your own numbers, check the preview, add a note and press <b>Run quarter</b>. You can replay this tour from the button at the top of the page.</p>` },
  ] });
}
