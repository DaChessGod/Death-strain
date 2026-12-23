"""model_doc.py: the model documentation, generated from the code so it cannot drift.

Claude-assisted (13 Dec 2026): written in the "Write the model documentation page" thread to Devon's
ask that "someone reviewing this as a portfolio project should be able to understand where the
numbers originate". Logged in docs/AUTHORSHIP.md.

Two outputs, both built from the live engine objects:
  sections(inputs)   the prose of the model, as Markdown with HTML <sub>/<sup> for exam notation,
                     every number read from the code (defaults of the assumption dataclasses and the
                     module constants), never typed a second time;
  registry()         every A- tagged assumption: tag, where in the code, current value, description,
                     status (Data / Derived / Rule / Convention / Assumption / Placeholder) and source.

`render_markdown(inputs)` gives docs/model.md (scripts/build_model_doc.py writes it; a test fails when the
file is out of date). `as_json(inputs)` feeds the Model page of the game (web/game/model.js).
The STATUS table is the one hand-kept list: a test fails when a tag in the code has no row here.
"""

from __future__ import annotations

import json
from dataclasses import MISSING, fields

import numpy as np

from deathstrain import capital, commission, experience, operations, overview, products, profit_test, shareholders, tables
from deathstrain.game_state import BasisChoice, ProfitCriterion
from deathstrain.lapses import LapseAssumptions
from deathstrain.rates import RateAssumptions
from deathstrain.alm import AlmAssumptions
from deathstrain.programmes import ProgAssumptions
from deathstrain.launches import LaunchAssumptions
from deathstrain.intel import IntelAssumptions
from deathstrain.market import MarketAssumptions
from deathstrain.mortality import N_NORM_BANDS, MortalityAssumptions
from deathstrain.operations import OpsAssumptions
from deathstrain.policies import SelectionAssumptions, StubAssumptions
from deathstrain.population import PopulationAssumptions
from deathstrain.reinsurers import ReinsAssumptions
from deathstrain.factors import CoxAssumptions
from deathstrain.studies import StudyAssumptions
from deathstrain.progression import ProgressionAssumptions
from deathstrain.world import SimAssumptions

# ---------------------------------------------------------------------------
# Status of every tag
# ---------------------------------------------------------------------------

STATUS_LEGEND = {
    "Data": "copied or read from a published source",
    "Derived": "computed from sourced data by a stated method (some cells may be assumed; see the source note)",
    "Rule": "a statutory or regulatory rule",
    "Convention": "standard actuarial practice",
    "Assumption": "a judgement; no source found, or only the order of magnitude is evidenced",
    "Placeholder": "a game-balance value, to be tuned by play-testing",
}

_MORT = "Devon's choice (12 Dec 2026), not data; spreads risk between people, the level is set by the calibration"
_SOA = "SOA table database"
_TR = "data/traits/traits-sources.md"
# tag -> (status, source or reason)
STATUS: dict[str, tuple[str, str]] = {
    "A-MKT-ENDBETA": ("Placeholder", "price sensitivity of endowment buyers"),
    "A-MKT-ENDBETA0": ("Placeholder", "appeal of an endowment priced at the savings alternative"),
    "A-OPS-ADKEEP": ("Placeholder", "share of last quarter's advertising still remembered"),
    "A-OPS-TRUST0": ("Placeholder", "share of shoppers who consider a brand-new insurer"),
    "A-OPS-TRUSTYEARS": ("Placeholder", "years that close 63% of the trust gap"),
    "A-OPS-INCYEARS": ("Assumption", "the established insurers start with 5 years of trading"),
    "A-OPS-CROWD": ("Placeholder", "rivals' adstock that counts as normal advertising"),
    "A-OPS-CROWDMIN": ("Placeholder", "floor on rivals' advertising relative to normal"),
    "A-OPS-CROWDMAX": ("Placeholder", "cap on rivals' advertising relative to normal"),
    "A-SCR-LEVEL": ("Assumption", "15% mortality stress, as in published descriptions of the South African standard formula (Deloitte; Milliman)"),
    "A-SCR-LEVELYEARS": ("Placeholder", "years of expected claims the level stress is charged on"),
    "A-SCR-CAT": ("Placeholder", "pandemic stress: the European figure from memory, the South African standard not checked"),
    "A-SCR-EXPENSE": ("Placeholder", "expense risk as a share of maintenance cost"),
    "A-SCR-OPPREM": ("Placeholder", "operational risk on premiums"),
    "A-SCR-OPEND": ("Assumption", "0.45% operational charge on reserves, as in published descriptions of the South African standard formula"),
    "A-SCR-EXPFLOOR": ("Assumption", "minimum capital requirement is at least 25% of yearly operating expenses (Milliman)"),
    "A-END-INTEREST": ("Placeholder", "endowment pricing and valuation interest"),
    "A-COM-CAPYEAR": ("Rule", "Long-term Insurance Act regulations Part 3A Table 1: 3.25% of the premiums payable over the term (acts.co.za, read 22 Dec 2026)"),
    "A-COM-CAPMAX": ("Rule", "same table: at most 85% of the first year's premium up front"),
    "A-COM-NILMONTHS": ("Rule", "Reg. 3.5(2) refund scale: nil for 0 to 6 months of premiums"),
    "A-COM-EARNMONTHS": ("Rule", "Reg. 3.5(2) refund scale: months / 24, all earned at 24 months"),
    "A-END-COMMI": ("Placeholder", "endowment starting initial commission"),
    "A-END-COMMR": ("Placeholder", "endowment starting renewal commission"),
    "A-END-MARGIN": ("Placeholder", "endowment starting margin"),
    "A-END-SAVFEE": ("Placeholder", "charges on ordinary savings"),
    "A-END-SAVTAX": ("Placeholder", "tax on ordinary savings"),
    "A-SIM-ESCCAP": ("Placeholder", "cap on a year's rise in inflation-linked cover"),
    "A-CHK-IMPR": ("Assumption", "No sourced South African improvement rate found (the ASSA 1995-98 assured lives study gives none); used only by scripts/broker_ae_check.py"),
    "A-EXP-FULL": ("Convention", "Limited-fluctuation full credibility, (1.645/0.05)^2 = 1,082 deaths (Klugman et al. 2009; sources.md)"),
    "A-LAP-WB": ("Assumption", "sources.md known gap: no lapse rates by channel; ASISA gives only a crude upper bound (about 8.7m lapses on 37m in force, 2025)"),
    "A-LAP-WD": ("Assumption", "as A-LAP-WB"),
    "A-LAP-WF": ("Assumption", "chosen: funeral lapses are far higher than term; ASISA figures give no separate funeral rate"),
    "A-LAP-LAMBDA": ("Assumption", "price-sensitive lapse; direction from the spec, size chosen for play"),
    "A-LAP-ETA": ("Assumption", "adverse lapse selection (healthy lives leave first); direction from the spec, size chosen for play"),
    "A-LAP-GAPMIN": ("Assumption", "clip on the price gap"),
    "A-LAP-GAPMAX": ("Assumption", "clip on the price gap"),
    "A-LAP-FEE": ("Placeholder", "price of the paid lapse survey"),
    "A-LIT-FRAILTY": ("Data", "literature range for gamma frailty variance, " + _TR + " item 10"),
    "A-LIT-KAPPA": ("Data", "literature range for the anti-selection correlation, " + _TR + " item 10"),
    "A-MKT-SHOP": ("Assumption", "share of uninsured adults shopping each year; scales market size. The engine default is shown; the game starts at 0.4 (Start screen: market activity)"),
    "A-MKT-REACHB": ("Assumption", "broker reach by income band"),
    "A-MKT-REACHD": ("Assumption", "direct reach by income band"),
    "A-MKT-OLDAGE": ("Assumption", "age at which direct reach is cut"),
    "A-MKT-OLDFAC": ("Assumption", "factor on direct reach at old ages"),
    "A-MKT-B0": ("Assumption", "logit intercept, demand at the reference price"),
    "A-MKT-BP": ("Assumption", "logit price sensitivity"),
    "A-MKT-BB": ("Assumption", "brand weight (0 in the demo)"),
    "A-MKT-KAPPA": ("Assumption", "self-knowledge weight of own hidden risk in the buy decision"),
    "A-MKT-BCOMM": ("Placeholder", "broker reach elasticity to first-year commission relative to the market (direction from broker practice, size chosen for play)"),
    "A-MKT-COMMCLIP": ("Placeholder", "limit on the commission effect on broker reach"),
    "A-OPS-FEEBROKER": ("Placeholder", "price of the broker survey"),
    "A-OPS-FEECOMP": ("Placeholder", "price of competitor intelligence"),
    "A-OPS-FEEPRICE": ("Placeholder", "price of the price-sensitivity study"),
    "A-INTEL-BROKERS": ("Placeholder", "brokers a survey reaches"),
    "A-INTEL-BNOISE": ("Placeholder", "noise in a surveyed broker's stated response"),
    "A-OPS-FEERESURV": ("Placeholder", "price of the reinsurance market survey"),
    "A-PROG-UWBUILD": ("Placeholder", "build cost of automated underwriting"),
    "A-PROG-UWRUN": ("Placeholder", "running cost of automated underwriting"),
    "A-PROG-UWCUT": ("Placeholder", "underwriter time saved by automated underwriting (simplified applications need none)"),
    "A-PROG-CLMBUILD": ("Placeholder", "set-up cost of claims management"),
    "A-PROG-CLMRUN": ("Placeholder", "running cost of claims management"),
    "A-PROG-CLMREC": ("Placeholder", "share of early-duration claims recovered (non-disclosure): real insurers report small single-digit shares"),
    "A-PROG-CLMYRS": ("Placeholder", "policy years in which claims are investigated"),
    "A-PROG-CLMREP": ("Placeholder", "awareness lost a year to repudiations"),
    "A-PROG-DIGBUILD": ("Placeholder", "build cost of the digital platform"),
    "A-PROG-DIGRUN": ("Placeholder", "running cost of the digital platform"),
    "A-PROG-DIGREACH": ("Placeholder", "rise in direct reach among younger people"),
    "A-PROG-DIGAGE": ("Placeholder", "age below which the digital platform lifts reach"),
    "A-PROG-CAMPMIN": ("Placeholder", "smallest brand campaign"),
    "A-PROG-CAMPMAX": ("Placeholder", "largest brand campaign"),
    "A-PROG-CAMPB0": ("Placeholder", "campaign spend that closes 63% of the awareness gap"),
    "A-OPS-FEESCEN": ("Placeholder", "price of the economic scenario report"),
    "A-ALM-SHOCK": ("Placeholder", "size of the rate fall behind the interest-rate SCR term (the standard formula's interest shock is of this order; check the figure)"),
    "A-ALM-GIVEUP": ("Placeholder", "yield a matched strategy gives up"),
    "A-ALM-HEDGE": ("Placeholder", "share of the reserve duration a matched strategy hedges"),
    "A-ALM-DURCAP": ("Placeholder", "cap on the measured reserve duration"),
    "A-ALM-DUR0": ("Placeholder", "reserve duration before the first year-end measurement"),
    "A-INTEL-PNOISE": ("Placeholder", "noise in the price-sensitivity estimate"),
    "A-MKT-PEND": ("Placeholder", "share of income bands 4 and 5 who want a savings product (endowment) when an insurer sells it"),
    "A-FUN-WAIT": ("Assumption", "funeral waiting period: six months is the usual market practice for natural deaths"),
    "A-MKT-PFUN": ("Placeholder", "share of income bands 1 to 3 who want funeral cover when an insurer sells it"),
    "A-MKT-PDEC": ("Placeholder", "share of home-loan holders who want bond cover (decreasing term) when an insurer sells it"),
    "A-MKT-BPREF": ("Assumption", "broker share when both channels reach the person"),
    "A-MKT-PMIX": ("Assumption", "demand by product type (level term only in the demo)"),
    "A-MKT-SA": ("Assumption", "sum insured chosen by income band"),
    "A-MKT-TERMCUT": ("Assumption", "age cuts for the term-demand groups"),
    "A-MKT-TERMP": ("Assumption", "term chosen by age group"),
    "A-MKT-REFMARGIN": ("Placeholder", "loading in the reference price Gbar that buyers compare against"),
    "A-MORT-INC": ("Assumption", _MORT),
    "A-MORT-SMK": ("Assumption", _MORT + "; the shape (ratio falling with age) follows the usual smoker-differential pattern"),
    "A-MORT-SMKGAP": ("Assumption", _MORT + "; the hidden factor that makes the truth differ from any basis"),
    "A-MORT-BMI": ("Assumption", _MORT),
    "A-MORT-COND": ("Assumption", _MORT),
    "A-MORT-HIV": ("Assumption", _MORT),
    "A-MORT-OCC": ("Assumption", _MORT),
    "A-MORT-TAPERFROM": ("Assumption", _MORT + "; relative risks fade at old ages"),
    "A-MORT-TAPERTO": ("Assumption", _MORT),
    "A-MORT-TAPER": ("Assumption", _MORT),
    "A-REINS-EXPENSE": ("Placeholder", "reinsurer expense load; typical 2% to 5% of ceded premium"),
    "A-REINS-LR": ("Placeholder", "claims ratio a reinsurer assumes for an empty book"),
    "A-REINS-PRIOR": ("Assumption", "reinsurers trust your pricing basis until your A/E is credible"),
    "A-REINS-COMMCAP": ("Placeholder", "cap on reinsurance commission"),
    "A-REINS-XOLMIN": ("Placeholder", "minimum excess-of-loss rate"),
    "A-REINS-EVENT": ("Placeholder", "per-event cover rate (pays nothing yet)"),
    "A-REINS-LGD": ("Assumption", "SAM counterparty risk uses loss given default about 50% on reinsurance recoverables; simplified here"),
    "A-REINS-RETFLOOR": ("Placeholder", "retention limit on one life, floor"),
    "A-REINS-RETSHARE": ("Placeholder", "retention limit as a share of own funds"),
    "A-REINS-FINADV": ("Placeholder", "financing quota share allowance"),
    "A-REINS-FINSPREAD": ("Placeholder", "financing quota share interest over prime"),
    "A-REINS-FINTERM": ("Placeholder", "financing quota share term"),
    "A-REINS-MIX": ("Placeholder", "sums insured assumed for an empty book"),
    "A-REINS-MIXW": ("Placeholder", "their weights"),
    "A-REINS-TERM": ("Placeholder", "ordinary treaty term"),
    "A-REINS-PANEL": ("Placeholder", "three fictional reinsurers: house view, margin, default probability (ratings-style one-year PDs, rounded)"),
    "A-OPS-ALLOC": ("Placeholder", "allocation key, operations cost to renewal"),
    "A-OPS-BROKERFEE": ("Placeholder", "broker signing fee"),
    "A-OPS-COVENANT": ("Placeholder", "sub-loan covenant cover"),
    "A-OPS-COVSURCH": ("Placeholder", "covenant breach surcharge"),
    "A-OPS-DECLINE": ("Placeholder", "underwriting decline threshold"),
    "A-OPS-RATETHRESH": ("Placeholder", "visible multiplier above which a rated applicant is charged more"),
    "A-OPS-RATESHARE": ("Assumption", "share of premium that pays for mortality (the rest is expenses, commission, margin): loading = share x extra mortality"),
    "A-OPS-REVGUAR": ("Placeholder", "years a reviewable premium is guaranteed from the policy start (3)"),
    "A-OPS-REVMAX": ("Placeholder", "largest single increase on reviewable policies (50%), at most one review a year per product"),
    "A-OPS-RATECAP": ("Placeholder", "largest premium multiple charged to a rated applicant"),
    "A-OPS-RATEDECLINE": ("Placeholder", "with rating on, decline only above this visible multiplier"),
    "A-OPS-FEERATE": ("Placeholder", "price of the interest-rate outlook report"),
    "A-OPS-FEEEXP": ("Placeholder", "price of the industry expense survey"),
    "A-OPS-FEELAPSE": ("Placeholder", "price of the industry lapse study"),
    "A-OPS-FEEMORT": ("Placeholder", "price of the industry mortality study"),
    "A-OPS-FEEMREINS": ("Rule", "reinsurers give their cedants pooled data, so it is free with a treaty"),
    "A-OPS-FEEMRIVAL": ("Placeholder", "price of a rival's anonymised block through a consultant"),
    "A-OPS-FEESCALE": ("Placeholder", "consultants price by scope: base fee plus a share of the book's annual premium"),
    "A-OPS-PRODKEEP": ("Placeholder", "yearly upkeep of each product on sale beyond the first"),
    "A-OPS-RETCOST": ("Placeholder", "yearly cost of the retention programme (service calls, win-back offers)"),
    "A-OPS-RETCUT": ("Placeholder", "proportional cut in the lapse chance of policies the retention programme reaches"),
    "A-OPS-RETETA": ("Placeholder", "how much of the programme's cut falls on the price-sensitive lapses"),
    "A-LAP-ASSUMED": ("Placeholder", "lapse rates a product line's profit test starts with"),
    "A-COX-MINDEATHS": ("Placeholder", "deaths needed on your own book before a Cox model can be built"),
    "A-COX-EPV": ("Assumption", "about ten deaths for every fitted term is the usual rule of thumb for a stable regression"),
    "A-COX-PRIORSD": ("Placeholder", "spread of true log hazard ratios used to shrink fitted ones towards 1"),
    "A-COX-REFIT": ("Placeholder", "growth in deaths needed before a Cox model can be refitted"),
    "A-STUDY-MINLAPSES": ("Placeholder", "lapses in the last year needed before an own lapse investigation can run"),
    "A-STUDY-MINDEATHS": ("Placeholder", "expected deaths needed before an own mortality investigation can run"),
    "A-STUDY-REFIT": ("Placeholder", "growth in expected deaths needed before a repeat investigation"),
    "A-STUDY-LAG": ("Assumption", "industry studies are published with a lag of about two years"),
    "A-STUDY-RELHI": ("Placeholder", "relevance grade threshold"),
    "A-STUDY-RELLO": ("Placeholder", "relevance grade threshold"),
    "A-STUDY-MINE": ("Convention", "smallest expected deaths in a cell before its A/E is shown"),
    "A-LAUNCH-BOND": ("Placeholder", "bond cover launch rule"),
    "A-LAUNCH-FUNERAL": ("Placeholder", "funeral launch rule"),
    "A-LAUNCH-TERM": ("Placeholder", "level term launch rule"),
    "A-LAUNCH-ENDOW": ("Placeholder", "endowment launch rule"),
    "A-LAUNCH-TRUST": ("Placeholder", "trust in a new product"),
    "A-LAUNCH-TRUSTQ": ("Placeholder", "quarters to full trust in a new product"),
    "A-OPS-FEESTAT": ("Placeholder", "price of industry statistics"),
    "A-OPS-HEADOFF": ("Placeholder", "head office cost"),
    "A-OPS-HODESKS": ("Placeholder", "desks used by head office"),
    "A-OPS-INFL": ("Assumption", "fallback yearly escalation (4.5%) used only when no game is running; in a game costs follow the simulated price level (A-RATE-INFL*)"),
    "A-OPS-LTV": ("Placeholder", "mortgage as a share of building value"),
    "A-OPS-M0": ("Placeholder", "marketing scale: reach is 1 - exp(-M/M0)"),
    "A-BRAND-B0": ("Placeholder", "brand-building scale: effort is 1 - exp(-B/B0)"),
    "A-BRAND-BUILD": ("Assumption", "awareness gained a year at full effort (share of the gap to 1); chosen so that a steady spend takes 1 to 2 years to show"),
    "A-BRAND-DECAY": ("Assumption", "awareness fades 30% a year without spending"),
    "A-BRAND-LIFTD": ("Assumption", "direct reach lifted by up to 50% at full awareness"),
    "A-BRAND-LIFTB": ("Assumption", "broker reach lifted by up to 25% at full awareness"),
    "A-OPS-MAINT": ("Placeholder", "building upkeep"),
    "A-OPS-MEDFULL": ("Placeholder", "medical evidence, full underwriting"),
    "A-OPS-MEDSIMP": ("Placeholder", "medical evidence, simplified"),
    "A-OPS-MORTMARGIN": ("Placeholder", "mortgage margin over prime"),
    "A-OPS-MORTYEARS": ("Placeholder", "mortgage term"),
    "A-OPS-OFFICES": ("Placeholder", "office sizes, desks, moving cost and rent"),
    "A-OPS-OPSCAP": ("Placeholder", "policies one operations clerk looks after"),
    "A-OPS-OUTSRC": ("Placeholder", "outsourcing cost per policy above capacity"),
    "A-OPS-PRICES": ("Placeholder", "office purchase prices"),
    "A-OPS-PRIME": ("Assumption", "prime = repo + 3.5%; the game's prime moves with the CIR short rate (rates.py), this is the fixed fallback"),
    "A-OPS-PROPG": ("Placeholder", "building value growth"),
    "A-OPS-RECRUIT": ("Placeholder", "recruitment fee"),
    "A-OPS-SALGRAD": ("Placeholder", "graduate actuary pay"),
    "A-UW-PRICESENS": ("Placeholder", "applicants' taste for an underwriting discount"),
    "A-UW-HASSLE": ("Placeholder", "applicants' effort at each underwriting level"),
    "A-UW-CHECK": ("Placeholder", "how much risk each underwriting level reveals"),
    "A-UW-RISKW": ("Placeholder", "applicants avoid checks in proportion to their own risk"),
    "A-OPS-EXPGAIN": ("Placeholder", "largest output gain from experience"),
    "A-OPS-EXPTAU": ("Placeholder", "years to earn most of the experience gain"),
    "A-OPS-SALTRAIN": ("Placeholder", "trainee underwriter and clerk pay"),
    "A-OPS-GRADOUT": ("Placeholder", "graduate output (Devon: 0.4)"),
    "A-OPS-STUDY": ("Placeholder", "exam support costs, study time and pass chance"),
    "A-OPS-QUIT": ("Placeholder", "yearly leaving chance at market pay"),
    "A-OPS-PAYSENS": ("Placeholder", "how much pay above market reduces leaving"),
    "A-OPS-SALACT": ("Placeholder", "actuary cost to company"),
    "A-OPS-SALOPS": ("Placeholder", "operations clerk cost to company"),
    "A-OPS-SALUW": ("Placeholder", "underwriter cost to company"),
    "A-OPS-SCALEHI": ("Placeholder", "economy of scale: book size at the maximum gain"),
    "A-OPS-SCALELO": ("Placeholder", "economy of scale: book size where the gain starts"),
    "A-OPS-SCALEMAX": ("Placeholder", "economy of scale: best capacity gain per head"),
    "A-OPS-SELLCOST": ("Placeholder", "selling costs of a building"),
    "A-OPS-SEVER": ("Placeholder", "severance"),
    "A-OPS-STANDBYCOVER": ("Placeholder", "cover needed for a standby facility"),
    "A-OPS-STANDBYFEE": ("Placeholder", "standby commitment fee"),
    "A-OPS-SUBCAP": ("Placeholder", "largest sub loan as a share of SCR"),
    "A-OPS-SUBSPREAD": ("Placeholder", "sub loan spread over prime by cover ratio"),
    "A-OPS-SUBYEARS": ("Placeholder", "sub loan term"),
    "A-OPS-UWCAP": ("Placeholder", "applications one underwriter assesses"),
    "A-POP-AGESEX": ("Data", "Stats SA P0302 (2026) Table 10(a), Gauteng 18+; only the 18-19 group is derived (data/population)"),
    "A-POP-TRAITS": ("Derived", "the nine trait tables below, " + _TR),
    "A-POP-EDU": ("Derived", "SADHS 2016 shape shifted to Gauteng; 75+ and women 65-74 assumed; " + _TR),
    "A-POP-INC": ("Derived", "no source publishes Gauteng income by education: 400k-person micro-simulation; " + _TR),
    "A-POP-OCC": ("Derived", "assumed cross-tab, not-employed share adjusted; " + _TR),
    "A-POP-SMK": ("Derived", "adjusted to published prevalence; " + _TR),
    "A-POP-BMI": ("Derived", "adjusted to published prevalence; " + _TR),
    "A-POP-COND": ("Derived", "scaled to published age x sex totals (heart disease assumed); " + _TR),
    "A-POP-HIV": ("Derived", "SABSSM VI 2022 x 0.92 for Gauteng; 65+ split assumed; " + _TR),
    "A-POP-DEP": ("Assumption", "no survey publishes it; negative-binomial with an assumed mean; " + _TR),
    "A-POP-BOND": ("Derived", "level adjusted, shape assumed; " + _TR),
    "A-POP-OLDAGE": ("Derived", "survival weights from the table, shaping the open top age group"),
    "A-POP-FRAILTY": ("Assumption", "inside the literature range A-LIT-FRAILTY (0.09-0.29), at the low end because traits already explain much; " + _TR),
    "A-POP-KAPPA": ("Assumption", "inside the literature range A-LIT-KAPPA (0 to 0.33); " + _TR),
    "A-PROD-PRIME": ("Placeholder", "game prime rate, loan rate of decreasing term (growth.md section 5)"),
    "A-PROG-HIV": ("Assumption", "new infections per year among HIV-negative adults under 50"),
    "A-PROG-HIVAGE": ("Convention", "15-49 is the usual window for HIV incidence"),
    "A-PROG-SCALE": ("Assumption", "multiplier on condition incidence read from the trait tables"),
    "A-PT-FLOOR": ("Convention", "floor reserves at 0 in the profit test"),
    "A-FAIR-PROFIT": ("Placeholder", "what counts as a reasonable profit when the Market page says rivals charge more than a fair price"),
    "A-PT-STRESS": ("Placeholder", "the Level 2 stress set"),
    "A-SH-OHSHARE": ("Placeholder", "chosen: half of overhead serves policies in force, half is spending on growth"),
    "A-SH-EXPBOOK": ("Placeholder", "chosen: a start-up is valued on the unit cost it is heading for"),
    "A-SH-PEVBAND": ("Placeholder", "chosen for play, inside the range listed SA life insurers have traded in"),
    "A-SH-PEVDAMP": ("Placeholder", "chosen for play: one year's return says little"),
    "A-SH-PEVSPEED": ("Placeholder", "chosen for play: the multiple should not jump"),
    "A-SH-CAPINC": ("Placeholder", "chosen for play: makes the established insurers clearly bigger than a start-up"),
    "A-SIM-FUNSA": ("Assumption", "funeral sums insured R10k to R100k (products.md)"),
    "A-SIM-FUNREF": ("Placeholder", "sum insured the funeral starter price is worked out for"),
    "A-PT-SURR": ("Placeholder", "surrender penalty (products.md section 5)"),
    "A-SEL-BROKER": ("Assumption", "order of magnitude from SA85-90 light select/ultimate ratios (scripts/selection_evidence.py); the round number is assumed"),
    "A-SEL-DIRECT": ("Assumption", "order of magnitude from SA85-90 heavy select/ultimate ratios; the round number is assumed"),
    "A-SEL-TAU": ("Assumption", "fade about 2 years in SA85-90 heavy and AF92; AM92 male fades faster (0.5-0.9)"),
    "A-SIM-MLEVEL": ("Assumption", "chosen: true death rates differ from a published table by a few per cent"),
    "A-SIM-MLEVELRANGE": ("Assumption", "chosen: keeps the hidden level playable"),
    "A-SIM-CAPITAL": ("Placeholder", "starting capital"),
    "A-SIM-SCRFLOOR": ("Placeholder", "minimum SCR floor"),
    "A-SIM-CLAIMEXP": ("Placeholder", "starter plan: claim expense f"),
    "A-SIM-INIT": ("Placeholder", "starter plan: initial expense I"),
    "A-SIM-RENEW": ("Placeholder", "starter plan: renewal expense e"),
    "A-SIM-MARGIN": ("Placeholder", "starter plan margin"),
    "A-SIM-MAXAGE": ("Assumption", "oldest buying age"),
    "A-SIM-NOTABLE": ("Placeholder", "size at which a claim is reported as notable"),
    "A-SIM-OVERHEAD": ("Placeholder", "unused since operations.py"),
    "A-SIM-REFSUM": ("Placeholder", "sum insured the starter list is worked out for"),
    "A-SIM-RESMETH": ("Convention", "gross premium reserves by default, net available (valuation.py)"),
    "A-SIM-SA": ("Assumption", "sums insured of new policies"),
    "A-SIM-SAP": ("Assumption", "probabilities of those sums"),
    "A-SIM-TERMP": ("Assumption", "probabilities of the terms"),
    "A-SIM-TERMS": ("Assumption", "terms on offer"),
    "A-SIM-YIELD": ("Assumption", "long-run asset yield 8.05% (fitted long-run short rate 6.8% + 1.25% spread), above the 4% pricing rate on purpose (investment spread); valuation and the profit test default use it, actual earnings follow the CIR path"),
    "A-RATE-START": ("Assumption", "short rate at game start = repo 7.25%"),
    "A-RATE-THETA": ("Derived", "Fitted: CIR long-run short rate 6.8%. Maximum likelihood on quarterly SA 3-month interbank rates, 2000-2026 (FRED/OECD IR3TIB01ZAM156N; scripts/fit_cir.py)"),
    "A-RATE-KAPPA": ("Derived", "Fitted: CIR reversion speed 0.22 a year (half-life 3.1 years), same fit as A-RATE-THETA (post-2009 only gives 0.33, pre-Covid 0.24)"),
    "A-RATE-SIGMA": ("Derived", "Fitted: CIR volatility 0.045: the rate moves about 1.2 points a year at 7%, same fit as A-RATE-THETA"),
    "A-RATE-INFLA": ("Assumption", "inflation = a + b x short rate + shock, a = 1.8%: with b this puts long-run inflation at 3.5%, inside the 3% plus or minus 1 point target. The old fit (2000-2025) covers a higher target"),
    "A-RATE-INFLB": ("Assumption", "how far inflation follows the short rate (0.25)"),
    "A-RATE-INFLKAPPA": ("Assumption", "the inflation shock fades at 0.5 a year"),
    "A-RATE-INFLSIGMA": ("Assumption", "inflation shock scale 0.012"),
    "A-RATE-ASSETSPREAD": ("Assumption", "assets earn the short rate + 1.25% (8.05% at the long-run level); judgement: the long government yield averaged 2.1 points above the 3-month rate in 2000-2026 and assets are part cash, part bonds"),
    "A-RATE-PRIMESPREAD": ("Derived", "prime = repo + 3.5 points (SA convention); the 3-month interbank rate averaged 0.18 points below repo in 2000-2026, so prime = short rate + 3.68% (10.48% at the long-run level)"),
    "A-SIM-ZERO": ("Convention", "reserves floored at 0 policy by policy (zeroisation)"),
    "A-STUB-AGE": ("Placeholder", "test harness: stub book, oldest buyer"),
    "A-STUB-BUY": ("Placeholder", "test harness: stub book, buying rate"),
    "A-STUB-CHAN": ("Placeholder", "test harness: stub book, broker share"),
    "A-STUB-LAPSE": ("Placeholder", "test harness: stub book, flat lapse rate"),
    "A-STUB-SA": ("Placeholder", "test harness: stub book, sum insured"),
    "A-STUB-TERM": ("Placeholder", "test harness: stub book, term"),
    "A-TAB-FAR": ("Assumption", "how far an uploaded table may sit from the reference before a warning"),
    "A-TAB-PFEM": ("Assumption", "NO SOURCE FOUND: female share of the 1985-90 data behind SA85-90 (0.25 = a male-dominated insured book)"),
    "A-TAB-RATIO": ("Assumption", "AF92/AM92 ratio held flat outside the common ages"),
    "A-TAX-CAP": ("Rule", "assessed-loss set-off capped at the larger of R1m and 80% of taxable income (companies since 2023; growth.md section 4.8)"),
}

# Words in the code that look like tags but are not (docstring examples, prefixes, a table id)
NOT_TAGS = {"A-FRA", "A-OPS", "A-SIM", "A-81-1986-395"}


# ---------------------------------------------------------------------------
# The registry: every tag, where it lives and its current value
# ---------------------------------------------------------------------------

_CLASSES = (
    ("world", "SimAssumptions", SimAssumptions),
    ("market", "MarketAssumptions", MarketAssumptions),
    ("commission", "CommissionRules", commission.CommissionRules),
    ("lapses", "LapseAssumptions", LapseAssumptions),
    ("rates", "RateAssumptions", RateAssumptions),
    ("mortality", "MortalityAssumptions", MortalityAssumptions),
    ("policies", "SelectionAssumptions", SelectionAssumptions),
    ("policies", "StubAssumptions", StubAssumptions),
    ("operations", "OpsAssumptions", OpsAssumptions),
    ("reinsurers", "ReinsAssumptions", ReinsAssumptions),
    ("studies", "StudyAssumptions", StudyAssumptions),
    ("cox", "CoxAssumptions", CoxAssumptions),
    ("intel", "IntelAssumptions", IntelAssumptions),
    ("alm", "AlmAssumptions", AlmAssumptions),
    ("programmes", "ProgAssumptions", ProgAssumptions),
    ("launches", "LaunchAssumptions", LaunchAssumptions),
    ("progression", "ProgressionAssumptions", ProgressionAssumptions),
    ("population", "PopulationAssumptions", PopulationAssumptions),
)

# Tagged values that are module constants or data files, not dataclass fields: (tag, where, value, description)
_EXTRAS = (
    ("A-SH-OHSHARE", "shareholders.OVERHEAD_TO_BOOK", shareholders.OVERHEAD_TO_BOOK, "Share of overhead charged to the policies in force in the embedded value"),
    ("A-SH-EXPBOOK", "shareholders.EXPENSE_BOOK", shareholders.EXPENSE_BOOK, "Fewest policies the running costs are spread over in the embedded value"),
    ("A-SH-PEVBAND", "shareholders.PEV_FLOOR, PEV_CAP", "0.7 to 1.4", "Range of the price / embedded value multiple"),
    ("A-SH-PEVDAMP", "shareholders.PEV_DAMP", shareholders.PEV_DAMP, "Share of the Gordon multiple's distance from 1 that investors believe"),
    ("A-SH-PEVSPEED", "shareholders.PEV_SPEED", shareholders.PEV_SPEED, "Share of the gap to the target multiple closed each step"),
    ("A-SH-CAPINC", "bots.default_rivals (BotSpec.capital)", "R100m to R450m", "Extra opening capital of the four established insurers"),
    ("A-CHK-IMPR", "scripts/broker_ae_check.py", 0.01, "Mortality improvement a year applied to SA85-90 in the A/E check (not in the game)"),
    ("A-LAP-ASSUMED", "game_state.DEFAULT_LAPSE_W", "10%, 10%, 10%", "Lapse rates by policy year 1, 2, 3+ a product line's profit test starts with"),
    ("A-EXP-FULL", "experience.N_FULL", experience.N_FULL, "Expected deaths for full credibility"),
    ("A-LIT-FRAILTY", "data/traits/a_lit_frailty_kappa.csv", "0.09 to 0.29 (central 0.15)", "Literature range for gamma frailty variance"),
    ("A-LIT-KAPPA", "data/traits/a_lit_frailty_kappa.csv", "0 to 0.33 (central 0.15)", "Literature range for the correlation of risk and buying cover"),
    ("A-POP-EDU", "data/traits/a_pop_edu.csv", "table", "Education by age band and sex"),
    ("A-POP-INC", "data/traits/a_pop_inc.csv", "table", "Income band by education"),
    ("A-POP-OCC", "data/traits/a_pop_occ.csv", "table", "Occupation class by education"),
    ("A-POP-SMK", "data/traits/a_pop_smk.csv", "table", "Smoker by sex and income band"),
    ("A-POP-BMI", "data/traits/a_pop_bmi.csv", "table", "BMI band by sex and age band"),
    ("A-POP-COND", "data/traits/a_pop_cond.csv", "table", "Diabetes, hypertension, heart disease, cancer history"),
    ("A-POP-HIV", "data/traits/a_pop_hiv.csv", "table", "HIV positive by age band, sex and income band"),
    ("A-POP-DEP", "data/traits/a_pop_dep.csv", "table", "Dependants by age band and sex"),
    ("A-POP-BOND", "data/traits/a_pop_bond.csv", "table", "Home loan by income band and age band"),
    ("A-PROD-PRIME", "products.DEFAULT_LOAN_RATE", products.DEFAULT_LOAN_RATE, "Loan rate of decreasing term (game prime)"),
    ("A-FUN-WAIT", "valuation.FUNERAL_WAIT_YEARS", 0.5, "Funeral cover pays no death benefit (only the premiums back) in the first half year"),
    ("A-PT-FLOOR", "profit_test (floor argument)", True, "Negative reserves set to 0"),
    ("A-FAIR-PROFIT", "overview.FAIR_CRITERION", f"profit margin {overview.FAIR_CRITERION[0]:.0%} at a {overview.FAIR_CRITERION[1]:.0%} risk discount rate",
     "The fair price on the Market page: the price giving this after-tax profit margin on the engine's starter expenses"),
    ("A-PT-STRESS", "profit_test.A_PT_STRESS", "; ".join(f"{lab}" for lab, _ in profit_test.A_PT_STRESS), "The Level 2 stress set"),
    ("A-TAB-FAR", "tables.A_TAB_FAR_RATIO", tables.A_TAB_FAR_RATIO, "Allowed range of an uploaded table's level against the reference"),
    ("A-TAB-PFEM", "tables.A_TAB_PFEM", tables.A_TAB_PFEM, "Female share behind SA85-90 in ratio borrowing"),
    ("A-TAB-RATIO", "tables.ratio_borrow_table", "held flat outside common ages", "AF92/AM92 ratio outside the common ages"),
    ("A-TAX-CAP", "capital.SETOFF_FLOOR, capital.SETOFF_SHARE", f"max(R{capital.SETOFF_FLOOR:,.0f}, {capital.SETOFF_SHARE:.0%})", "Assessed-loss set-off cap"),
)


def _show(v) -> str:
    if isinstance(v, float):
        return f"{v:g}"
    if isinstance(v, (tuple, list)):
        return "(" + ", ".join(_show(x) for x in v) + ")"
    if isinstance(v, np.ndarray):
        return "array"
    return str(v)


def registry() -> list[dict]:
    """Every A- tagged assumption in the code: tag, where, value, description, status, source."""
    rows = []
    for module, cls_name, cls in _CLASSES:
        for f in fields(cls):
            if "a_id" not in f.metadata:
                continue
            value = f.default if f.default is not MISSING else "table"
            rows.append({"tag": f.metadata["a_id"], "where": f"{module}.{cls_name}.{f.name}", "value": _show(value),
                         "description": f.metadata["description"]})
    for tag, where, value, desc in _EXTRAS:
        rows.append({"tag": tag, "where": where, "value": _show(value), "description": desc})
    seen = set()
    for r in rows:
        if r["tag"] in seen:
            raise ValueError(f"tag {r['tag']} is defined twice")
        seen.add(r["tag"])
        r["status"], r["source"] = STATUS.get(r["tag"], ("UNCLASSIFIED", "add this tag to model_doc.STATUS"))
    return sorted(rows, key=lambda r: r["tag"])


def _v_float(tag: str) -> float:
    return float(_v(tag))


def _v(tag: str) -> str:
    """Current value of a tag, as text, for use inside the prose."""
    for r in registry():
        if r["tag"] == tag:
            return r["value"]
    raise KeyError(tag)


# ---------------------------------------------------------------------------
# The prose. Numbers come from the objects below; the text around them is hand-written.
# ---------------------------------------------------------------------------

_MA, _LA, _SEL, _SA, _OA, _RA = MortalityAssumptions(), LapseAssumptions(), SelectionAssumptions(), SimAssumptions(), OpsAssumptions(), ReinsAssumptions()
_I, _RDR = BasisChoice('t').interest, ProfitCriterion().rdr
_CA = CoxAssumptions()
_MA_MKT = MarketAssumptions()
from deathstrain import products as _PR
_IA = IntelAssumptions()
_AA = AlmAssumptions()
_PG = ProgAssumptions()
_LN = LaunchAssumptions()
_MA = MarketAssumptions()
_PCT = lambda x, d=0: f"{x * 100:.{d}f}%"  # noqa: E731
_CA = CoxAssumptions()
_R = lambda x: "R" + f"{x:,.0f}".replace(",", " ")  # noqa: E731


def _mortality(inputs) -> str:
    cal = ""
    if inputs is not None:
        from deathstrain.mortality import calibrate_province
        from deathstrain.tables import e_complete
        rows = []
        for sex, tab, target in zip(("male", "female"), inputs.wpp_tables, inputs.e0_targets):
            rows.append(f"| {sex} | {e_complete(tab, 'cfm')[0]:.1f} | {target:.1f} | {calibrate_province(tab, target):.3f} |")
        cal = ("\n| Sex | e&#778;<sub>0</sub> of the WPP 2024 table | Gauteng 2026 target | M<sub>prov</sub> |\n|---|---|---|---|\n" + "\n".join(rows) +
               "\n\nThe targets are Stats SA's basis, which sits about three years above WPP for men, so M<sub>prov</sub> is below 1: "
               "it moves the WPP table to Stats SA's level as well as to Gauteng's (`loaders/mortality.py`, `load_gauteng_e0_2026`).\n")
    return f"""Mortality is the only risk the model simulates person by person. Each of the people in the population has a hidden death probability each step, and the insurers only ever see the deaths.

**Base table (Data).** The UN World Population Prospects 2024 complete life table for South Africa, 2023 (D-03), by sex, extended from age 100+ to 120 by a relational logit (Brass) close to AM92/AF92 (`tables.close_table`). Check: <sub>45</sub>q<sub>15</sub> = 0.327 (M) and 0.213 (F) against about 32% and 20% in the SAMRC Rapid Mortality Surveillance Report 2024 (D-10).

**Individual death probability.** For person *i* of sex *s*, exact age *x*, over a step of length *h* (CFM within the year, `tables.hqu`):

&nbsp;&nbsp;&nbsp;*q*<sub>*i*</sub> = 1 − (1 − <sub>*h*</sub>q<sup>WPP</sup><sub>*x*</sub>)<sup>*M*<sub>*i*</sub></sup>,&nbsp;&nbsp; *M*<sub>*i*</sub> = *T*<sub>*i*</sub> × *M*<sub>prov,*s*</sub> × *Z*<sub>*i*</sub> × *M*<sub>sel,*i*</sub>

so *M* = 1 gives the base table back, and a multiplier acts on the force of mortality (proportional hazards).

**1. Traits, *T*<sub>*i*</sub> (Assumption).** The product of six relative-risk factors: income band (A-MORT-INC {_v('A-MORT-INC')}), BMI band (A-MORT-BMI {_v('A-MORT-BMI')}), occupation class (A-MORT-OCC {_v('A-MORT-OCC')}), HIV (A-MORT-HIV {_v('A-MORT-HIV')}), one factor per condition present (diabetes, hypertension, heart disease, cancer history; A-MORT-COND {_v('A-MORT-COND')}) and smoking. Smoking is age-graded and has a hidden factor: smoker multiplier = 1 + δ (*R*<sub>*x*</sub> − 1) with *R*<sub>*x*</sub> = {_v('A-MORT-SMK')} by age band and δ = {_v('A-MORT-SMKGAP')} (A-MORT-SMKGAP), so the truth differs from any basis a player can choose. Every other excess *f* − 1 is multiplied by a taper τ(*x*) that is 1 up to age {_v('A-MORT-TAPERFROM')}, falls in a straight line to {_v('A-MORT-TAPER')} at age {_v('A-MORT-TAPERTO')} and stays there, so relative risks fade in old age. Not data: these are Devon's choices (12 Dec 2026).

**2. Normalisation.** *T*<sub>*i*</sub> is the raw product divided by the average raw product of the living in the same cell ({N_NORM_BANDS} age cells × sex), computed on the starting population and refreshed once a game year. The traits therefore only spread risk between people; they do not change the average level.

**3. Calibration to Gauteng, *M*<sub>prov</sub> (Derived).** One multiplier per sex on adult mortality (ages 18 and over; children are never simulated), found by bisection so that the complete expectation of life of the scaled table equals the Gauteng 2026 target (Stats SA P0302, Figures 11 and 12: the Gauteng 2021-2026 average moved to 2026 by the national change; `data/population/gauteng_e0_by_sex.csv`).
{cal}
**4. Hidden frailty, *Z*<sub>*i*</sub> (Assumption inside literature).** Gamma, mean 1, variance σ² = {_v('A-POP-FRAILTY')} (A-POP-FRAILTY), fixed for life. This is the residual after sex, age and the traits above, so it sits at the low end of the all-cause literature range {_v('A-LIT-FRAILTY')} (A-LIT-FRAILTY). A hidden *propensity* to buy cover is correlated with it at κ = {_v('A-POP-KAPPA')} (A-POP-KAPPA; literature {_v('A-LIT-KAPPA')}); this is where anti-selection comes from.

**5. Selection effect, *M*<sub>sel</sub> (Assumption, order of magnitude evidenced).** A new policyholder is healthier than the population: *M*<sub>sel</sub> = 1 − *d* e<sup>−*s*/τ</sup>, *s* years since entry, *d* = {_PCT(_SEL.broker_discount)} broker (A-SEL-BROKER) and {_PCT(_SEL.direct_discount)} direct (A-SEL-DIRECT), τ = {_SEL.tau_years:g} years (A-SEL-TAU). The strongest cut applies to someone holding several policies. The round numbers are assumptions, but their size comes from the select/ultimate ratios of SA85-90 (light for broker, heavy for direct) and AM92/AF92 (`scripts/selection_evidence.py`): a duration-0 cut of about 0.3 (heavy) and 0.08 (light), fading with τ near 2.

**6. Progression.** HIV incidence {_v('A-PROG-HIV')} a year among HIV-negative adults under {_v('A-PROG-HIVAGE')} (A-PROG-HIV, A-PROG-HIVAGE); condition incidence is read from the trait tables (×{_v('A-PROG-SCALE')}, A-PROG-SCALE).

**What is *not* in the true mortality.** There is no improvement over calendar time: the base table is static for the whole game. A mortality improvement of {_PCT(0.01)} a year (A-CHK-IMPR) appears only in the A/E check below.

**Check against SA85-90.** `scripts/broker_ae_check.py` runs a broker-style book (income bands 4-5, HIV-negative, full engine mortality) and compares actual with expected deaths on the SA85-90 select tables. With SA85-90 improved by 1% a year from 1987.5 (A-CHK-IMPR, an assumption: no sourced South African rate was found) the recorded result (13 Dec 2026, `docs/AUTHORSHIP.md`) is A/E 1.16 for men, 0.84 for women and 1.01 overall against light; male A/E would be 1 at about 0.7% a year. Base mortality was kept and SA85-90 is treated as a rough guide, not a target. Re-run the script to refresh these numbers.

**Studying your own mortality (`studies.py`).** An *own mortality investigation* is a valuation-team project (one actuary-quarter). From the policies that really exist it works out actual and expected deaths on your pricing basis, with a 95% range (Wilson-Hilferty, deaths treated as Poisson), by entry-age band, sex, channel, underwriting level and policy year. The credibility is Z = min(1, √(expected deaths ÷ {_v('A-EXP-FULL')})) and the suggested multiplier is *m* × [Z × own A/E + (1 − Z) × complement], where the complement is the pooled external data (A/E 1 if none is bought). **External data** you can buy: the *industry pooled study* (every other insurer's policies, {_v('A-STUDY-LAG')} years old), the *reinsurer's pool* (the other insurers ceding to your reinsurer; free with a treaty) and a *rival block* through a consultant. These are real policies from other books, so their mix of underwriting levels and ages differs from yours and their A/E is a biased guide to yours. The card shows how alike the mixes are (relevance: 1 minus a quarter of the summed distance between the two mixes; High from {_v('A-STUDY-RELHI')}, Low under {_v('A-STUDY-RELLO')}; A-STUDY-RELHI, A-STUDY-RELLO) and widens the pooled range by 1 ÷ relevance, and each source is weighted by its expected deaths × relevance. **Gates (keeping research a decision all game).** Every report must be digested by an analyst before its findings open: one team-quarter from the pricing or valuation team, the same capacity that reprices and values (so a one-actuary start digests about one report a quarter, and none in Q4 when the valuation team does the year end). Report fees are a base fee plus {_PCT(_OA.fee_scale, 1)} of your annual premium in force (A-OPS-FEESCALE). An own mortality investigation needs {_v('A-STUDY-MINDEATHS')} expected deaths (A-STUDY-MINDEATHS), and a repeat needs {_PCT(_v_float('A-STUDY-REFIT'))} more than the last one used (A-STUDY-REFIT). An own lapse investigation needs {_v_float('A-STUDY-MINLAPSES'):.0f} lapses in the last year (A-STUDY-MINLAPSES). A findings card is out of date after its stale_after quarters and then loses its *Use it* button.

**Cox model and pricing by factor (`cox.py`, `factors.py`).** A *Cox model* is a pricing-team or valuation-team project of two actuary-quarters, and it needs your own mortality investigation done first. It fits, on your own policies, the effect of each factor you tick: smoker, build (BMI band), income band, occupation, diagnosed conditions. The hazard of death at age *t* is a baseline for that age times exp(Σ βx), so the baseline cancels out of the partial likelihood and only the β are fitted. Age is the time scale and each policy is watched from the age it was bought at (left truncation: nobody can be seen to die before they buy cover). The β are found by Newton-Raphson with step halving, with Breslow's rule for deaths at the same age, and the standard errors come from the observed information. For each level the card shows the hazard ratio against the most common level, its 95% range and p-value. Diagnosed conditions are only known for applicants who had a medical (full or simplified underwriting), so ticking them fits the model on those policies. It needs {_v('A-COX-MINDEATHS')} deaths and {_v('A-COX-EPV')} deaths per fitted term (A-COX-MINDEATHS, A-COX-EPV), and a refit needs {_PCT(_CA.refit_growth)} more deaths than the last (A-COX-REFIT). *Pricing by factor* is a pricing project per live product: premiums become the standard rate times a loading for each level the applicant declares. The suggested loading is exp(Z × β), with Z = τ² ÷ (τ² + se²) and τ = {_CA.prior_sd:g} (A-COX-PRIORSD), so a poorly measured effect is pulled towards 1. The loadings are made neutral on adoption: they are divided by the average loading on your book in force, so prices move between groups without a general price rise. Because applicants compare quotes, a group you load drifts to rivals that do not, which is real anti-selection across companies.

**Broker commission and market reports (`market.py`, `intel.py`).** A broker steers clients to the insurer that pays more: broker reach is multiplied by (your first-year commission ÷ the average among insurers whose broker channel is open) ^ β<sub>C</sub>, with β<sub>C</sub> = {_MA.beta_commission:g} (A-MKT-BCOMM) and the factor held between 1 ÷ {_MA.comm_clip:g} and {_MA.comm_clip:g} (A-MKT-COMMCLIP). Commission is also a pricing assumption, so paying more raises the premium or cuts margin. The *broker survey* ({_R(_OA.fee_broker_survey)}) shows each insurer's commission and broker sales and estimates β<sub>C</sub> from about {_IA.n_brokers:g} brokers with noise (spread {_IA.broker_noise:g} per broker on the log scale), giving a range for the sales gain from +10% commission and the cost to you. *Competitor intelligence* ({_R(_OA.fee_competitor_intel)}) lists each rival's sales by age band and channel, underwriting menu, commission and factor loadings, and the age band with the fewest rival policies per 1,000 uninsured adults. The *price-sensitivity study* ({_R(_OA.fee_price_sensitivity)}) estimates your sales elasticity by age band as −β<sub>P</sub> × (1 − your share of the band's sales) with noise that shrinks with the square root of your own sales in the band (spread {_IA.price_noise:g}; A-INTEL-PNOISE). They are market reports: out of date after four quarters.

**Economic scenarios and asset-liability matching (`alm.py`).** Assets are cash-like (no duration) while reserves are long-dated, so a fall in rates raises the economic value of the reserves and not of the assets. The reserve duration is measured at each year end by revaluing the in-force book at the reserving rate ± 0.5 points (capped at {_AA.max_duration:g} years (A-ALM-DURCAP); before the first measurement it is {_AA.default_duration:g} years; A-ALM-DUR0). The interest-rate SCR term is {_AA.shock:.1%} (A-ALM-SHOCK) × duration × endowment reserves × the unhedged share, and it adds to the other risks in quadrature before the minimum SCR applies. The *economic scenario report* ({_R(_OA.fee_economic_scenarios)}) runs five named shocks (rates ∓3 points, an inflation spike, stagflation, recession) through your own book: change in own funds = −duration × reserves × Δr on the reserve, plus the same on the hedged part of the assets, plus Δr × assets of investment income, less Δinflation × a year of costs; it shows the cover ratio afterwards. The *asset-liability matching study* is a valuation-team project, open only once you hold the scenario report, and offers a *matched* strategy: it hedges {_AA.hedge:.0%} of the duration (A-ALM-HEDGE) and gives up {_AA.giveup:.1%} a year of yield (A-ALM-GIVEUP). Bots stay on cash. The scenario report is a market-style report that is out of date after eight quarters.

**Operations projects (`programmes.py`).** Three *programmes* are projects with a one-off build and a running cost every year while they are kept: *automated underwriting* ({_R(_PG.uw_build)} to build, {_R(_PG.uw_run)} a year; A-PROG-UWBUILD, A-PROG-UWRUN) makes simplified applications need no underwriter time and cuts the time on full ones by {_PG.uw_cut:.0%} (A-PROG-UWCUT); *claims management* ({_R(_PG.claims_build)}, {_R(_PG.claims_run)} a year) investigates claims in the first {_PG.claims_years:g} policy years and recovers {_PG.claims_recover:.0%} of them (A-PROG-CLMREC), but awareness fades {_PG.claims_rep:.0%} a year while it runs (A-PROG-CLMREP); the *digital direct platform* ({_R(_PG.digital_build)}, {_R(_PG.digital_run)} a year) raises direct reach by {_PG.digital_reach:.0%} for people under {_PG.digital_age:g} (A-PROG-DIGREACH). Every product on sale beyond the first also costs {_R(_OA.product_upkeep)} a year, indexed (A-OPS-PRODKEEP). A *brand campaign* ({_R(_PG.campaign_min)} to {_R(_PG.campaign_max)}) closes a share 1 - exp(-spend / {_R(_PG.campaign_b0)}) of the gap between awareness and 100% at once (A-PROG-CAMPB0), after which awareness fades as usual. *Treaty renegotiation* needs an own mortality investigation and a running reinsurer treaty: each reinsurer re-quotes the treaty on today's book and experience, which can move the terms either way. The *reinsurance market survey* ({_R(_OA.fee_reinsurance_survey)}) shows each reinsurer's quote for the main treaty types beside the fair price on your own estimate of claims. Running costs sit in overhead. Bots do not build these programmes.

**Decreasing term (`valuation.py`, `market.py`).** A decreasing term policy pays the balance of a repayment loan (the starting sum insured is the loan, the rate is the game prime {_PCT(_PR.DEFAULT_LOAN_RATE, 2)}, A-PROD-PRIME) that falls each policy year, so the benefit on a death in policy year *t* is *b*<sub>*t*</sub> of the starting sum, *b*<sub>*t*</sub> = (1 − *v*<sup>*n*−*t*+1</sup>) ÷ (1 − *v*<sup>*n*</sup>). The valuation tables carry a second assurance factor *A*<sub>dec</sub>, so the same price, reserve and SCR formulas apply with the falling benefit; claims, the sum at risk and reinsurance use the benefit payable now. It is priced and reserved on the insurer's own bases. Home-loan holders want it: {_PCT(_MA.dec_share)} of them look for bond cover when any insurer sells it (A-MKT-PDEC), judge prices against a decreasing-term reference rate and are lapse-compared with the cheapest decreasing term. A later product goes through the launch pipeline (below); it opens at starter prices on your basis and assumptions, and you price it before putting it on sale.

**Commission rules (`commission.py`).** South African limits on broker commission for individual policies. The initial commission actually paid is the lower of the chosen rate and a cap for that policy's term: {_PCT(commission.RULES.cap_per_term_year)} × the term in years, never above {_PCT(commission.RULES.cap_first_year)} of one year's premium (32.5%, 48.8% and 65% for 10, 15 and 20 years). The price list, the profit test, the ledger and broker reach all use the capped rate, for the player and the rivals alike. If a broker policy lapses, the broker pays the unearned part back: all of it up to {commission.RULES.nil_months} months of premiums, then 1 − months ÷ {commission.RULES.earned_months}, and nothing from {commission.RULES.earned_months} months. Deaths are not clawed back. The refund is income (ledger line `commission_refund`). The profit test does not count the refund, so it is slightly cautious. Funeral cover has no cap and no refund. Not modelled: secondary commission (legally at most a third of the primary; the game's yearly renewal commission is not capped) and replacement policies.

**Marketing and trust (`operations.py`, `market.py`).** Advertising builds up: *adstock* *A* = {_OA.adstock_keep} *A* + {1 - _OA.adstock_keep:g} × budget ÷ price level each quarter (A-OPS-ADKEEP). Direct reach is the base reach × (1 − e<sup>−*A* ÷ (M0 *c*)</sup>), M0 = {_R(_OA.marketing_m0)}, where *c* = √clip(rivals' mean adstock ÷ {_R(_OA.crowd_norm)}, {_OA.crowd_min:g}, {_OA.crowd_max:g}) (A-OPS-CROWD). **Trust** *T* = 1 − {1 - _OA.trust_start:g} e<sup>−years trading ÷ {_OA.trust_years:g}</sup> × (1 − awareness) multiplies direct and broker reach (A-OPS-TRUST0, A-OPS-TRUSTYEARS); the established insurers start with {_OA.incumbent_years:g} years behind them.

**Cover that keeps up with prices (`sim.escalate`).** New sums insured are the standard list times the price level since the game began, rounded to 0.1. Level term sold with *cover rises with inflation* (on by default) rises on each anniversary with at least two years left by last year's inflation (0 to {_PCT(_SA.escalation_cap, 0)}; A-SIM-ESCCAP). The extra cover is charged at the attained-age rate for the rest of the term: premium + extra × *A*<sub>*k*</sub> ÷ *D*<sub>*k*</sub> ÷ (1 − margin − renewal commission), so the net reserve does not change at that moment.

**Endowment assurance (`valuation.py`, `sim.py`).** An endowment pays the sum insured on death and again to the survivors at the end of the term. The valuation tables carry the pure-endowment factor *E*, so the price is G (D<sub>0</sub>(1 − λ) − c<sub>0</sub> − c<sub>r</sub> C<sub>0</sub>) = (S + f) A<sub>0</sub> + S E<sub>0</sub> + I + e C<sub>0</sub> and the reserve adds S E<sub>k</sub> (so it is S at the end of the term). The premium is many times that of term cover because most of it is saved. At expiry the sum insured is paid out; a lapse pays the surrender value (1 − {_PCT(_SA.surrender_penalty)}) × reserve (A-PT-SURR, as in the profit test). Both are counted with benefits paid. Endowment funds pay tax on their investment return at the trustee rate ({_PCT(capital.TRUSTEE_TAX_RATE)}) instead of the profit tax: each step's return on the endowment reserves is added up and taxed at the year end, and taken out of the profit that the {_PCT(capital.TAX_RATE)} tax is charged on. Endowment buyers judge value: the premium is compared with what would buy the same benefits, with no expenses, if money earned (asset yield over the last year − {_PCT(_SA.savings_fee)}) × (1 − {_PCT(_SA.savings_tax)}), rounded to 0.5% (A-END-SAVFEE, A-END-SAVTAX), with utility {_MA_MKT.end_beta0} − {_MA_MKT.end_beta_price:g} ln(premium ÷ that) (A-MKT-ENDBETA0, A-MKT-ENDBETA). Endowments are priced and honestly valued at {_PCT(_SA.end_interest)} (A-END-INTEREST), not the pricing basis rate, and a new line starts at {_PCT(_SA.end_commission_initial)} initial and {_PCT(_SA.end_commission_renewal)} renewal commission with a {_PCT(_SA.end_margin)} margin. Their reserves carry no cost-of-reserves charge in the embedded value, because they grow until maturity. A treaty that names no products covers the risk products only: the savings part is not insurable risk. {_PCT(_MA.end_share)} of income bands 4 and 5 look for an endowment when any insurer sells it (A-MKT-PEND), and are lapse-compared with the cheapest endowment.

**Funeral cover (`valuation.py`, `market.py`).** Small sums insured ({_R(_SA.funeral_sums[0])} to {_R(_SA.funeral_sums[-1])}, A-SIM-FUNSA) for lower incomes, with no medical (applicants are written at the no-underwriting level with no price adjustment and use no underwriter time) and a half-year waiting period (A-FUN-WAIT): a death in it refunds the premiums paid, and the price and reserve use a factor *A*<sub>fun</sub> with no death benefit in those steps. The starter price spreads the fixed expenses over a {_R(_SA.funeral_ref_sum)} policy (A-SIM-FUNREF), which is why the rate per R1,000 is high. {_PCT(_MA.fun_share)} of income bands 1 to 3 look for it when an insurer sells it (A-MKT-PFUN). It is modelled as 20-year renewable cover: the price terms stop at 20 years, so true whole-of-life cover to age 100 is a later change.

**Lapses and retention (`lapse_studies.py`).** The *industry lapse study* gives market lapse rates by policy year, a 95% range and whether healthy lives are leaving first. Your *own lapse investigation* fits the price-gap effect λ by Poisson maximum likelihood (Newton's method) on your policy-years of the last year and blends it with the industry rates by credibility. Your profit test can use lapse rates (A-LAP-ASSUMED) when lapses are switched on in pricing. The *retention programme* costs {_v('A-OPS-RETCOST')} a year (A-OPS-RETCOST) and cuts lapse chances by {_v('A-OPS-RETCUT')} (A-OPS-RETCUT), mostly the price-sensitive ones (A-OPS-RETETA).

A cell with under {_v('A-STUDY-MINE')} expected deaths is shown as too thin (A-STUDY-MINE).
"""


def _reserving() -> str:
    return f"""A **basis** is a table, a multiplier *m* on its mortality, and an interest rate *i* (`game_state.BasisChoice`; default interest {_PCT(_I)}). Each insurer chooses a *pricing* basis and a separate *reserving* basis for each product. Tables on offer: SA85-90 light, heavy and combined (unisex, select period 3 years, Data from the SOA database, ASSA) and AM92/AF92 (select period 2 years, Data, SOA table 2360 and 2361, ages 17-18 typed from *Formulae and Tables*). The AM92 table reproduces the *Formulae and Tables* values (for example ä<sub>40</sub> = 20.005 and A<sub>40</sub> = 0.23056 at 4%; `scripts/build_tables.py check`). A table's annual *q* becomes a step probability <sub>*h*</sub>q = 1 − (1 − *q*)<sup>*h*</sup> (`tables.q_path`: select, then ultimate).

**Timing (valuation.py).** The premium and the renewal expense are paid at the start of a step and a death benefit at the end of the step in which the policy dies. Per unit of sum insured, for a policy with *k* steps elapsed, A<sub>*k*</sub> is the present value of the death benefit, ä<sub>*k*</sub> the present value of 1 a year paid at the start of each step, and C<sub>*k*</sub> the same annuity from the second policy year on (what renewal items ride on).

**Equivalence premium (pricing).** With sum insured *S*, claim expense *f*, initial expense *I*, renewal expense *e* (from year 2), initial and renewal commission *c*<sub>0</sub> and *c*<sub>r</sub>, and margin λ:

&nbsp;&nbsp;&nbsp;*G* ( ä<sub>0</sub> (1 − λ) − *c*<sub>0</sub> − *c*<sub>r</sub> C<sub>0</sub> ) = (*S* + *f*) A<sub>0</sub> + *I* + *e* C<sub>0</sub>

**Gross premium reserve (default, A-SIM-RESMETH = {_SA.reserve_method}).** With the premium *G* actually charged,

&nbsp;&nbsp;&nbsp;V<sub>*k*</sub> = (*S* + *f*) A<sub>*k*</sub> + *e* C<sub>*k*</sub> − *G* ( ä<sub>*k*</sub> − *c*<sub>r</sub> C<sub>*k*</sub> )

**Net premium reserve (the other option; the profit test also uses net reserves).** No expenses, no lapses: V<sub>*k*</sub> = *S* ( A<sub>*k*</sub> − (A<sub>0</sub> / ä<sub>0</sub>) ä<sub>*k*</sub> ), i.e. the premium *P* = *S* A<sub>0</sub> / ä<sub>0</sub> makes V<sub>0</sub> = 0.

**Zeroisation (A-SIM-ZERO = {_SA.zeroise}).** Each policy's reserve is floored at 0, policy by policy, so a negative reserve is not a source of capital. It is simple, not rebuilt from earlier years.

**Death strain.** DSAR = max(0, *S* − V) is what a death costs beyond the reserve held. Expected death strain EDS = Σ *q* DSAR over the policies in force, actual ADS = the DSAR of those who died. Mortality profit = EDS − ADS.

**Experience.** A/E = actual ÷ expected deaths on the reserving basis. The 95% interval for A/E uses the Wilson-Hilferty approximation to the Poisson limits of the actual deaths (an exact Garwood interval is also available in `experience.py`). Credibility is limited fluctuation, *Z* = min(1, √(*n* / {experience.N_FULL:,})) with *n* expected deaths ({experience.N_FULL:,} = (1.645/0.05)<sup>2</sup>, A-EXP-FULL, Convention; Klugman et al. 2009). The suggested multiplier is *m*′ = *Z* × (actual ÷ expected deaths at multiplier 1 on the pricing table) + (1 − *Z*) × the opening multiplier. Each game also has a hidden level of death rates, exp({_SA.mortality_level_sd:g} z) held between {_SA.mortality_level_range[0]:g} and {_SA.mortality_level_range[1]:g} (A-SIM-MLEVEL, A-SIM-MLEVELRANGE), which only claims reveal.

**Ratio borrowing.** SA85-90 is unisex, and the game's built-in SA85-90 bases use the same table for both sexes. `tables.ratio_borrow` is the tool that splits a unisex rate into two sexes using the ratio *R*<sub>*x*</sub> = *q*<sup>AF92</sup><sub>*x*</sub> / *q*<sup>AM92</sup><sub>*x*</sub>: *q*<sub>0</sub> = *q*<sup>SA</sup> / (1 + *p* (*R* − 1)), *q*<sub>1</sub> = *R* *q*<sub>0</sub>, so that *q*<sup>SA</sup> = *p* *q*<sub>1</sub> + (1 − *p*) *q*<sub>0</sub> at every entry age and duration. *p*, the female share of the data behind SA85-90, is {_v('A-TAB-PFEM')} (A-TAB-PFEM): NO SOURCE FOUND, an assumption. The ratio is held at the first or last common age outside the ages both tables share (A-TAB-RATIO).
"""


def _expenses() -> str:
    return f"""There are two kinds of expense and the gap between them is the lesson.

**Assumed expenses (pricing).** The player sets *I* (initial, rand per policy), *e* (renewal, rand per policy a year), *f* (per claim), *c*<sub>0</sub> and *c*<sub>r</sub> (commission) and λ (margin) per product. The starter plan is *I* = {_R(_SA.initial_expense)} (A-SIM-INIT), *e* = {_R(_SA.renewal_expense)} (A-SIM-RENEW), *f* = {_R(_SA.claim_expense)} (A-SIM-CLAIMEXP), *c*<sub>0</sub> = 50%, *c*<sub>r</sub> = 5% (set in `sim._new_insurer`) and λ = {_PCT(_SA.starter_margin)} (A-SIM-MARGIN). All Placeholders; sources.md lists South African expense levels as a known data gap.

**Reviewable premiums (sim.py, lapses.py).** A product can be switched to *reviewable* terms (`reviewable` in the decisions). Policies sold from then on carry a flag. After a guarantee of {_OA.review_guarantee_years} years (A-OPS-REVGUAR) the insurer may order a *review* that raises those policies' in-force premiums by up to {_PCT(_OA.review_max, 0)} (A-OPS-REVMAX), at most once a year per product; guaranteed policies never change and benefits never change. The cheaper start is the player's own price choice. The cost is lapses: lapses are driven by the gap between the premium paid and the cheapest market rate, so a rise opens a gap, and healthy lives, who can leave and get cover elsewhere, lapse more (the health term of the lapse model). This is how a book hedges its costs against inflation. Rivals have the same option: two incumbents (Karoo Life, Protea Life) sell reviewable and raise their in-force premiums by 10% after any year with a loss.

**Actual expenses (the ledger, operations.py).** What the company really spends each step: salaries (underwriter {_R(_OA.salary_underwriter)}, operations clerk {_R(_OA.salary_operations)}, actuary {_R(_OA.salary_actuary)} a year, A-OPS-SAL*), medical evidence ({_R(_OA.medical_full)} full, {_R(_OA.medical_simplified)} simplified), outsourcing above capacity ({_R(_OA.outsource_fee)} a policy a year), rent or building upkeep, head office ({_R(_OA.head_office)} a year), marketing, commission and one-offs. Wages, rent, head office, outsourcing and medical evidence rise with the simulated price level (the inflation of the interest-rates section). A-OPS-INFL ({_PCT(_OA.inflation, 1)}) is only the fallback when no game runs. Underwriting and operations capacity are {_OA.uw_capacity:,.0f} applications and {_OA.ops_capacity:,.0f} in-force policies per head a year.

**Underwriting menu (operations.py, market.py).** Each insurer offers a menu of underwriting levels (full, simplified, none), each with a premium adjustment (for example −8%, 0, +15%). After an applicant has picked an insurer, they choose a level: utility = −{_OA.uw_price_sens} × ln(1 + adjustment) − hassle + {_OA.uw_risk_weight} × ln(risk) × (1 − check), so healthy applicants (ln risk below zero) take the medical and its discount while risky ones skip checks. They pay the premium adjusted for the level they chose; the level is recorded on the policy and a medical applicant may still be declined or rated. The insurer is chosen on base rates first, so the adjustment does not change which insurer wins. Rivals offer menus of their own.

**Niche pricing and aimed marketing (game_state.py, operations.py, market.py).** The price list is one rate for every sex, entry age and term, so a player can price an age band differently (the Pricing tab multiplies the rate card by a factor for each of four entry-age bands: 18-29, 30-39, 40-49, 50-65, the market heatmap's bands). Direct marketing can be aimed too: the budget *M* is split over the bands by shares *s*<sub>*b*</sub> (adding to 1), and a shopper in band *b* is reached with probability 1 − e<sup>−4 *M* *s*<sub>*b*</sub>/*M*<sub>0</sub></sup> (so an even split is exactly the unaimed reach). Rivals have the same options: some price older or younger ages differently and aim their marketing at an age group. Aiming is a bet: reach has diminishing returns, so it pays only where the band is under-served.

**Brand awareness (operations.py, market.py).** Each insurer has an awareness *a* between 0 and 1, built by a separate brand budget *B* a quarter: effort = 1 − e<sup>−*B*/{_R(_OA.brand_b0)}</sup>, and each step *a* ← *a* e<sup>−{_OA.brand_decay} *h*</sup> + (1 − *a*)(1 − e<sup>−{_OA.brand_build} · effort · *h*</sup>) (A-BRAND-B0, A-BRAND-BUILD, A-BRAND-DECAY). It lifts reach: direct reach × (1 + {_OA.brand_lift_direct} *a*), broker reach × (1 + {_OA.brand_lift_broker} *a*), capped at 1 (A-BRAND-LIFTD, A-BRAND-LIFTB). It is slow to build and fades, so it is a long-run lever against the quarter-by-quarter marketing budget. The brand budget is paid with marketing in the ledger.

**Rating (underwriting, operations.py).** With rating switched on for a channel, an applicant whose visible mortality multiplier *m* is above {_OA.rate_threshold} is accepted at a higher premium instead of being declined: premium × min({_OA.rate_cap}, 1 + {_OA.rate_share} (*m* − 1)) (A-OPS-RATETHRESH, A-OPS-RATESHARE, A-OPS-RATECAP). The {_PCT(_OA.rate_share)} is the share of a premium that pays for mortality, so a risk with double mortality pays about {_PCT(_OA.rate_share)} more. Applicants are declined only above *m* = {_OA.rate_decline} (A-OPS-RATEDECLINE). The loaded premium is fixed when the policy is sold. Buyers are assumed to accept the quote (no walk-away). Simplified underwriting rates only what it can see (smoking, declared conditions); no underwriting cannot rate.

**Allocation keys (growth.md section 6.2).** Initial = underwriters + medical evidence + marketing + underwriters' rent; renewal = {_PCT(_OA.ops_renewal_share)} of operations cost (A-OPS-ALLOC), claim = the other {_PCT(1 - _OA.ops_renewal_share)}; overhead = actuaries, head office, research, remaining rent, building upkeep, interest, programme running costs and the upkeep of extra products. The experience analysis reports unit costs Î = initial ÷ new policies, ê = renewal ÷ policy-years, f̂ = claim ÷ claims, so a player can see where the assumed *I*, *e*, *f* are wrong.

**Economies of scale.** Capacity per head rises with the in-force book *N* on a log scale: 1 + {_PCT(_OA.scale_max)} × min(1, ln(*N* / {_OA.scale_book_lo:,.0f}) / ln({_OA.scale_book_hi:,.0f} / {_OA.scale_book_lo:,.0f})) (A-OPS-SCALEMAX, SCALELO, SCALEHI), so a larger book spreads fixed cost over more policies and needs fewer staff per policy.

Every value in this section is a Placeholder for play-testing (growth.md section 5) except inflation, which is an Assumption near CPI.
"""


def _lapses() -> str:
    return f"""Lapses are **selective**: they depend on price and on health, not just on duration (lapses.py, spec section 6).

&nbsp;&nbsp;&nbsp;*w*<sub>*i*</sub> = *w*<sub>*d*</sub>(channel) × exp( λ<sub>L</sub> *g*<sub>*i*</sub> − η *r*<sub>*i*</sub> ), capped at 0.95, step probability 1 − (1 − *w*<sub>*i*</sub>)<sup>*h*</sup>

- **Base rate** *w*<sub>*d*</sub> by policy year 1, 2, 3+: broker {_v('A-LAP-WB')} (A-LAP-WB), direct {_v('A-LAP-WD')} (A-LAP-WD). An Assumption: no lapse rates by channel are published; ASISA's 2025 figures (about 8.7m risk-policy lapses against about 37m in force) give only a crude upper bound.
- **Funeral cover** has its own base rate, {_v('A-LAP-WF')} (A-LAP-WF), whatever the channel. The lapse survey reports it on its own.
- **Price gap** *g*<sub>*i*</sub> = ln(rate paid ÷ cheapest rate on the market today for the same sex, age and term), clipped to [{_LA.gap_min:g}, {_LA.gap_max:g}] (A-LAP-GAPMIN, A-LAP-GAPMAX). A level premium never rises; the "increase" a policyholder feels is a rival undercutting. λ<sub>L</sub> = {_LA.price_sensitivity:g} (A-LAP-LAMBDA).
- **Adverse lapse selection**: *r*<sub>*i*</sub> = ln(*q*<sub>*i*</sub> ÷ *q* of the average person of that sex and age); η = {_LA.health_eta:g} (A-LAP-ETA) makes healthier people lapse more, so the book that remains is worse than assumed.
- Expiry comes first. A lapsed person is uninsured again and can shop in a later step. The lapse survey (A-LAP-FEE = {_R(_LA.survey_fee)}) reports what the whole industry saw over the last year.
- The profit test uses the lapse rates *the player assumes*, not these; the gap is deliberate.
"""


def _interest() -> str:
    return f"""Four different rates are in play. Keeping them apart is the point.

| Rate | Value | Used for | Status |
|---|---|---|---|
| Pricing and reserving *i* | {_PCT(_I)} (`BasisChoice.interest`, editable per product) | the equivalence premium and the reserve | default of the basis; the player may change it |
| Asset yield *i*<sub>A</sub> | the short rate + {_PCT(_SA.rates.asset_spread, 2)} (A-RATE-ASSETSPREAD); long-run {_PCT(_SA.asset_yield, 1)} (A-SIM-YIELD) | investment income on assets each step (the live path); the long-run value is the profit test's default earned rate and is used in valuation | Assumption |
| Risk discount rate (RDR) | {_PCT(_RDR)} (`ProfitCriterion.rdr`; = the cost of equity in `shareholders`) | NPV and the embedded value | Assumption: asset yield + 3.5% |
| Prime | the short rate + {_PCT(_SA.rates.prime_spread, 2)} (A-RATE-PRIMESPREAD); {_PCT(_OA.prime, 2)} at the long-run level | mortgage and sub-loan rates (live, plus their spreads); decreasing term uses a fixed loan rate | Assumption |

Investment income each step is (assets after the step's premiums, commission, expenses and reinsurance) × ((1 + *i*<sub>A</sub>)<sup>*h*</sup> − 1) (`sim.py`). Reserves are discounted at {_PCT(_I)} but assets earn {_PCT(_SA.asset_yield, 1)}, so the spread (about {_PCT(_SA.asset_yield - _I, 1)}) is a source of profit that grows with the reserves held. That is intentional: the more advanced products hold more reserves and are meant to make more money. It is a demonstration assumption, not an estimate of South African bond yields.

**The short rate follows a CIR model** (`rates.py`). d*r* = κ(θ − *r*) d*t* + σ√*r* d*W*, simulated exactly with the noncentral chi-square transition, so it stays positive and reverts to θ. κ = {_PCT(_SA.rates.kappa, 0)} a year, θ = {_PCT(_SA.rates.theta, 2)}, σ = {_SA.rates.sigma} (A-RATE-KAPPA, A-RATE-THETA, A-RATE-SIGMA: fitted by maximum likelihood to quarterly South African 3-month interbank rates, 2000 to 2026; the start is the 7.25% repo rate). The path is fixed by the game seed. Assets earn *r* + {_PCT(_SA.rates.asset_spread, 2)}, prime is *r* + {_PCT(_SA.rates.prime_spread, 2)}. **Inflation** is simulated too: π = a + b *r* + *u*, with a = {_PCT(_SA.rates.infl_a, 2)}, b = {_SA.rates.infl_b} and *u* a mean-reverting shock (speed {_SA.rates.infl_kappa} a year, scale {_SA.rates.infl_sigma}) (A-RATE-INFLA, A-RATE-INFLB, A-RATE-INFLKAPPA, A-RATE-INFLSIGMA: judgement, long-run 3.5%, inside the 3% plus or minus 1 point target; players are shown year-on-year inflation from the price level). The price level is the running total of π. It raises the company's costs and the rivals' price lists; the player's own premiums and the benefits of policies already sold stay fixed unless the player acts, so inflation is a real risk to a book priced for low costs. The player sees the current inflation rate and the price level free; the rate outlook report can be extended to show it. The player's own pricing and reserving rate stays a choice, so a long run of falling rates squeezes the investment spread and can turn a price loss-making: the forecasting problem. The **rate outlook** report (research, {_R(_OA.fee_rate_outlook)}) gives the model's own expected path and a 10th to 90th percentile band for the next five years; free information is the current rate and the history.
"""


def _tax() -> str:
    return f"""Tax is taken from the profit signature in the profit test and from the ledger in the simulation.

- **Risk business and the company:** {_PCT(capital.TAX_RATE)} of each year's taxable profit (Rule: the South African corporate rate). Taxable profit = premiums + investment income − claims − commission − expenses − reinsurance net − increase in reserves.
- **Assessed loss.** A loss is carried forward. In a profitable year the set-off is capped at max(R{capital.SETOFF_FLOOR:,.0f}, {_PCT(capital.SETOFF_SHARE)} × that year's taxable profit) (A-TAX-CAP, Rule: the cap for companies since 2023; growth.md section 4.8), so early new-business strain shields later profit, but not completely. For a single model point in the profit test the R1m floor is 0, because it belongs to a whole company.
- **Individual policyholder fund (endowments):** {_PCT(capital.TRUSTEE_TAX_RATE)} of the investment return (the trustee principle of section 29A of the Income Tax Act), so such products are priced on a net-of-tax rate *i*(1 − {capital.TRUSTEE_TAX_RATE:g}).
- **Not modelled:** deferred tax, capital gains, the loss-absorbing effect of tax in the SCR, withholding tax on dividends.
- **Source check.** The rates and the 2023 set-off rule were recorded in growth.md section 4.8 from the legislation; re-verify against SARS before relying on them.

`capital.tax_due(taxable_profit, assessed_loss)` returns (tax, new assessed loss).
"""


def _capital() -> str:
    return f"""**SCR.** A simplified standard formula at the 99.5% level (*z* = {capital.SCR_Z}), worked out at the end of each step on the coming year:

&nbsp;&nbsp;&nbsp;*life* = √( *volatility*<sup>2</sup> + *level*<sup>2</sup> + *pandemic*<sup>2</sup> ), net of reinsurance<br>
&nbsp;&nbsp;&nbsp;*volatility* = √4 *z* √( Σ *q*<sub>*i*</sub> (1 − *q*<sub>*i*</sub>) DSAR<sub>*i*</sub><sup>2</sup> ) (*q* for one quarter)<br>
&nbsp;&nbsp;&nbsp;*level* = {_PCT(_RA.scr_level)} × {_RA.scr_level_years:g} years × yearly expected claims on the sum at risk (A-SCR-LEVEL, A-SCR-LEVELYEARS)<br>
&nbsp;&nbsp;&nbsp;*pandemic* = {_PCT(_RA.scr_cat, 2)} × total sum at risk (A-SCR-CAT)<br>
&nbsp;&nbsp;&nbsp;*expense* = {_SA.scr_expense:g} × yearly maintenance cost, operations salaries plus half the overhead (A-SCR-EXPENSE)<br>
&nbsp;&nbsp;&nbsp;*interest* = the asset-liability term (`alm.py`), on endowment reserves only<br>
&nbsp;&nbsp;&nbsp;*operational* = {_PCT(_SA.scr_op_premium)} × yearly premium (not endowments) + {_PCT(_SA.scr_op_endow, 2)} × endowment reserves (A-SCR-OPPREM, A-SCR-OPEND)<br>
&nbsp;&nbsp;&nbsp;**SCR** = max( √(*life*<sup>2</sup> + *interest*<sup>2</sup> + *expense*<sup>2</sup>) + *operational*, {_R(_SA.scr_floor)}, {_PCT(_SA.scr_expense_floor)} × yearly expenses including commission ) (A-SIM-SCRFLOOR, A-SCR-EXPFLOOR)

**Mass lapse is left out on purpose.** Own funds here take no credit for future profits on term policies, so a mass lapse costs nothing on this balance sheet.

**Net of reinsurance (`reinsurers.net_scr`).** The SCR is worked out on the book after reinsurance, as SAM does. A proportional treaty scales each policy's DSAR by the share kept; a surplus treaty keeps min(1, retention ÷ *S*); a per-risk excess of loss takes the layer off the claim; an aggregate excess of loss takes its layer off the year's stress claim. A **counterparty default charge** is added: loss given default ({_v('A-REINS-LGD')}, A-REINS-LGD) × the reinsurers' average one-year default probability (A-REINS-PANEL) × the sum at risk ceded. Treaties change the life part only; the minimum SCR still applies, so reinsurance frees no capital while the book is small. The retention floor rises with the price level. A **retention limit** (the larger of {_R(_RA.retention_floor)} and {_PCT(_RA.retention_share)} of own funds; A-REINS-RETFLOOR, A-REINS-RETSHARE) caps what you keep on one life: an applicant above it is only accepted when a treaty brings the amount kept under it.

**Quotes.** Three fictional reinsurers each price a treaty from their own estimate of your book: your expected claims on your pricing basis × their house view × (Z × your A/E + (1 − Z) × {_RA.prior}), plus margin (A-REINS-PANEL, A-REINS-PRIOR). A proportional treaty is quoted as a commission = 1 − claims ratio × (1 + margin) − {_PCT(_RA.expense_load)} expenses; an excess of loss as a rate = expected layer loss × (1 + margin) ÷ your premium. With no book yet the rate comes from the usual mix of sums insured (A-REINS-MIX, A-REINS-MIXW). A treaty runs at most two years (financing apart); choosing the same cover in its last quarter renews it.

**Cover and status.**

- Cover ratio = (assets − reserves) ÷ SCR. Target cover is {shareholders.TARGET_COVER}: green at 1.5 or more, amber from 1 to 1.5, red below 1.
- Free assets = assets − half an owned building's value − reserves − mortgage − the part of the sub loan above half the SCR − SCR. Free assets below 0 puts the insurer under **supervision**; assets (less any mortgage) below reserves is **ruin**, which is final (`capital.status_for`).
- A product launch needs a minimum cover ratio after its fee (see *Launching a product*) and no supervision. A sub loan is capped at {_PCT(_OA.sub_cap)} of the SCR (A-OPS-SUBCAP); its spread over prime is {_v('A-OPS-SUBSPREAD')} by cover (A-OPS-SUBSPREAD).

**Launching a product (`launches.py`).** A new insurer opens with one product, level term or funeral cover, chosen in the set-up quarter and on sale at once. Every later product goes through five steps: *design* (actuary-quarters of project work, which stops while a named actuary is missing from the staff), *filing* (the second half of the fee is paid; a filing the insurer cannot afford waits), the *regulator's approval* (a fixed number of quarters), *ready* (the player prices it) and *on sale*. A product newly on sale is trusted {_PCT(_LN.new_trust)} as much as the company, rising to 100% over {_LN.trust_quarters} quarters (A-LAUNCH-TRUST, A-LAUNCH-TRUSTQ). One launch at a time; cancelling before filing saves the second half of the fee. Start-up rivals follow the same rules; the four established insurers have their products approved already. Fees are in first-day rand and rise with prices.

| Product | Quarters trading first | Fee | Design, actuary-quarters | Approval, quarters | SCR cover after the fee | Staff |
| --- | --- | --- | --- | --- | --- | --- |
{"".join(f"| {n} | {r.quarters_trading} | {_R(r.fee)} | {r.design} | {r.approval} | {r.cover:g} | {'product and valuation actuary' if len(r.staff) > 1 else 'product actuary'} |{chr(10)}" for n, r in (("Bond cover (A-LAUNCH-BOND)", _LN.decreasing_term), ("Funeral (A-LAUNCH-FUNERAL)", _LN.funeral), ("Level term (A-LAUNCH-TERM)", _LN.level_term), ("Endowment (A-LAUNCH-ENDOW)", _LN.endowment)))}
**Capital in the profit test.** For a book of *N* identical policies the capital view is SCR/*N* per policy; return on capital = NPV ÷ PV of the capital held.
"""


def _shares() -> str:
    c = shareholders
    return f"""Everything is deterministic, so a price can be checked by hand. Full derivation: the docstring of `shareholders.py`.

**Embedded value.** Net worth NW = assets − reserves − mortgage − sub loan. The best-estimate reserve V<sub>BE</sub> is the gross premium value of the in-force book, not zeroised, on the insurer's pricing table with the multiplier the market can see (the credibility-weighted suggested multiplier), on industry lapse rates and on the costs in the expense ledger. The expenses a player types do not enter.

- *Lapses.* One level yearly rate *w* per product: each policy's industry rate over its next 8 policy years (A-LAP-WB, A-LAP-WD), averaged. Endowments use 0, because a lapse pays out most of the reserve.
- *Rates.* With nothing paid on a lapse, *w* is the same as a higher discount rate: *i*\\* = (1 + RDR) ÷ (1 − *w*) − 1 for premiums, claims and broker renewal commission, and *j* = (1 + *i*\\*) ÷ (1 + *f*) − 1 for expenses, which grow with long-run inflation *f*. Both are rounded to 0.5%, and the multiplier to 0.02.
- *Cost per policy.* *e* = (renewal + claim costs + {_PCT(c.OVERHEAD_TO_BOOK)} of overhead, without research and interest) ÷ the policy-years of the last year, counted as at least {c.EXPENSE_BOOK:,.0f} a year (A-SH-OHSHARE, A-SH-EXPBOOK).
- V<sub>BE</sub> = V(*i*\\*, no expenses) + *e* × V(*j*, sum insured 0, premium 0, expense 1 a year).

- PVFP before costs = (1 − *t*)(V<sub>held</sub> − V<sub>BE</sub>), with *t* = {_PCT(capital.TAX_RATE)}.
- Cost of reserves = (1 − *t*)(RDR − *i*<sub>A</sub>) V<sub>held</sub> *a*, because reserves earn *i*<sub>A</sub>, not the RDR.
- Cost of capital = (RDR − *i*<sub>A</sub>(1 − *t*)) SCR *a*, because the SCR is shareholders' money locked up.
- *a* = Σ<sub>*s*=1..*n*</sub> (1 − (*s* − 1)/*n*) *v*<sup>*s*</sup> at *i*\\* (the book's average *w*): both run off in a straight line over *n* years, the sum-insured-weighted mean outstanding term of the book.
- VIF = PVFP − cost of reserves − cost of capital; **EV = NW + VIF**.

The shape is the traditional embedded value that JSE life insurers (Sanlam, Old Mutual, Momentum) publish. Their RDRs sit a few points above the bond yield; here the asset yield {_PCT(_SA.asset_yield, 1)} + 3.5% = {_PCT(_RDR)}.

**Share price.**

- Spare capital SC = max(0, NW − {c.TARGET_COVER} SCR), worth 1:1 (it could be paid out). Business EV = EV − SC.
- RoEV = EV earnings over the last year ÷ EV a year ago, where earnings = EV<sub>now</sub> + dividends − capital raised − EV<sub>year ago</sub>. The *business* RoEV removes what the spare capital earned after tax.
- Payout = dividends ÷ earnings; growth *g* = clip(business RoEV (1 − payout), 0, {_PCT(c.GROWTH_CAP)}).
- Justified P/EV = (business RoEV − *g*) / (CoE − *g*) with CoE = {_PCT(c.COST_OF_EQUITY)} (the Gordon model), clipped to {c.RAW_PEV_MIN:g} to {c.RAW_PEV_MAX:g}. Investors believe only part of it: target = clip(1 + {c.PEV_DAMP} (that − 1), {c.PEV_FLOOR}, {c.PEV_CAP}), and 1 in the first year (A-SH-PEVBAND, A-SH-PEVDAMP). P/EV starts at 1 and moves {_PCT(c.PEV_SPEED)} of the way to the target each step (A-SH-PEVSPEED).
- The four established insurers open with R100m to R450m of extra capital (A-SH-CAPINC).
- Solvency factor: 1 at cover ≥ {c.TARGET_COVER}, 0.8 + 0.4 (cover − 1) from 1 to {c.TARGET_COVER}, {c.SUPERVISION_FACTOR} under supervision, 0 when ruined.
- Fair value = (SC + business EV × P/EV) × solvency factor, floored at 0; fair price = fair value ÷ shares. The price moves {_PCT(c.PRICE_SPEED)} of the way to it each step. **Market cap = price × shares.**

**Corporate actions.** Dividends are paid in the first step of a year, only if free assets stay ≥ 0 and cover stays ≥ {c.DIVIDEND_MIN_COVER}. Share issues are at {_PCT(1 - c.ISSUE_DISCOUNT)} of the price with {_PCT(c.ISSUE_COSTS)} costs (JSE rights offers are usually priced at a discount of 10% or more; costs about 2-3% of the amount raised). The board fires a human player at a year end under supervision with the price below {_PCT(c.BOARD_DROP)} of its 2-year high.

**Status.** The formulas follow practice; the constants (P/EV range, growth cap, price speed, issue terms) are modelling choices, not calibrated to data. The grounding for each is recorded in the `shareholders.py` docstring.
"""


def _reading() -> str:
    return """**Where a number comes from.** Every assumption in the code carries an ID such as `A-MORT-INC` (`state.assumption()`), and the table at the end of this page lists all of them with the file and field, the current value, a status and a source. Values on this page are read from the code when the page is built, so they cannot drift; a test fails if the page is out of date or if a tag in the code is missing from the table.

**Status of a value.**

| Status | Meaning |
|---|---|
""" + "\n".join(f"| {k} | {v} |" for k, v in STATUS_LEGEND.items()) + """

**Honest summary.** What is sourced: the base mortality tables (WPP 2024, SA85-90, AM92/AF92), the Gauteng age-sex structure and life expectancy (Stats SA), the trait distributions (adjusted published tables), the tax rates and rules, and the limited-fluctuation credibility standard. What is not: the mortality relative risks, channel selection sizes, lapse rates, all market behaviour, all expense levels, and the asset yield. Those are judgements, tagged as such, and the game lets the player find out how wrong they are, which is the point of the project.

**Notation.** Exam notation as in the *Formulae and Tables for Actuarial Examinations*: *q*<sub>*x*</sub>, <sub>*t*</sub>*p*<sub>*x*</sub>, A<sub>*x*</sub>, ä<sub>*x*</sub>, the select table *q*<sub>[*x*]+*t*</sub>, e&#778;<sub>0</sub> for the complete expectation of life.
"""


SECTIONS = (
    ("reading", "How to read this page", lambda inputs: _reading()),
    ("mortality", "Mortality", _mortality),
    ("reserving", "Reserving and pricing bases", lambda inputs: _reserving()),
    ("expenses", "Expenses and economies of scale", lambda inputs: _expenses()),
    ("lapses", "Lapses", lambda inputs: _lapses()),
    ("interest", "Interest rates", lambda inputs: _interest()),
    ("tax", "Taxation", lambda inputs: _tax()),
    ("capital", "Capital and solvency", lambda inputs: _capital()),
    ("shares", "Embedded value and the share price", lambda inputs: _shares()),
)

SOURCES_NOTE = ("Sources are listed in `sources.md` (project files) and `data/README.md`, `data/traits/traits-sources.md`; "
                "who wrote what is in `docs/AUTHORSHIP.md`.")


def sections(inputs=None) -> list[dict]:
    """[{id, title, md}]: the prose of the model. `inputs` (WorldInputs) adds the calibration numbers."""
    return [{"id": i, "title": t, "md": f(inputs).strip()} for i, t, f in SECTIONS]


def render_markdown(inputs=None) -> str:
    out = ["# Death Strain: model documentation",
           "",
           "*Generated by `scripts/build_model_doc.py` from the engine; do not edit by hand. "
           "The Model page in the game shows the same text.*",
           "",
           SOURCES_NOTE, ""]
    for s in sections(inputs):
        out += [f"## {s['title']}", "", s["md"], ""]
    out += ["## Assumption register", "",
            "Every tagged assumption in the engine: where it lives, its value in this build, its status and its source.", "",
            "| Tag | Where | Value | Status | What it is | Source or reason |", "|---|---|---|---|---|---|"]
    for r in registry():
        cell = lambda s: str(s).replace("|", "/").replace("\n", " ")  # noqa: E731
        out.append(f"| `{r['tag']}` | `{r['where']}` | {cell(r['value'])} | {r['status']} | {cell(r['description'])} | {cell(r['source'])} |")
    return "\n".join(out) + "\n"


def as_json(inputs=None) -> str:
    return json.dumps({"sections": sections(inputs), "registry": registry(), "legend": STATUS_LEGEND, "note": SOURCES_NOTE})
