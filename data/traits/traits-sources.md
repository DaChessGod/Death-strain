---
title: Gauteng adult trait tables: sources, methods, checks
built: 2026-12-12 (Claude, thread "Research Gauteng population traits")
script: build_traits.py (re-runs everything: `python build_traits.py OUTDIR`)
---

# Gauteng adult (18+) trait tables for population.py

All CSVs are long format: conditioning columns, category, `p`, `p_low`, `p_high`, `source_id`, `tag`, `note`.
Values are rounded to 2 significant figures. In categorical tables the **largest category absorbs the rounding residual**, so each row sums to exactly 1; that one cell can show more digits than it deserves.
Tags: `data` (straight from source), `adjusted` (source transformed; the note says how), `assumed` (no data; flagged below).

| Suggested ID | File | Table | Tag mix |
|---|---|---|---|
| A-POP-EDU | a_pop_edu.csv | education (1–4) given age band, sex | adjusted; 75+ and women 65–74 assumed |
| A-POP-INC | a_pop_inc.csv + a_pop_inc_cutoffs.csv | income band (1–5, fixed rand ranges) given education; band shares | adjusted (micro-simulation) |
| A-POP-OCC | a_pop_occ.csv | occupation class (1–4) given education (employed); not-employed share given education × {18–64, 65+} | assumed cross-tab, adjusted not-employed |
| A-POP-SMK | a_pop_smk.csv | smoker given sex, income band | adjusted |
| A-POP-BMI | a_pop_bmi.csv | BMI band given sex, age band | adjusted |
| A-POP-COND | a_pop_cond.csv | diabetes, hypertension, heart disease, cancer history given age band, BMI band, sex: `prev_total` and `diagnosed_share` | adjusted (HD assumed) |
| A-POP-HIV | a_pop_hiv.csv | HIV positive given age band, sex, income band | adjusted |
| A-POP-DEP | a_pop_dep.csv | dependants (0–5+) given age band, sex | **assumed** |
| A-POP-BOND | a_pop_bond.csv | has home loan given income band, age band | adjusted level, assumed shape |
| A-LIT-FRAILTY, A-LIT-KAPPA | a_lit_frailty_kappa.csv | literature ranges for σ² and anti-selection | data |

## Sources

| id | Source | Year | Table / page used | URL |
|---|---|---|---|---|
| S01 | Census 2022 results for Gauteng (GCRO/Stats SA, "Statistical surprises", via UKESA) | 2022 | Table 26: education of adults 20+, Gauteng; dependency ratio 38.9 | https://www.ukesa.info/download/WzP4R0QIOUrNjm2HtoC9S1uY5xpZD7yM/Statistical_surprises__key_results_from_Census_2022_for_Gauteng.pdf |
| S02 | SADHS 2016 via DHS Program API (indicators ED_EDUC_*, AN_NUTS_*, AH_TOBC_*) | 2016 | education by 5-yr age (women 15–49, men 15–59); BMI 15–19 / 20–24 split | https://api.dhsprogram.com/rest/dhs/data?countryIds=ZA&surveyIds=ZA2016DHS |
| S03 | SADHS 2016 Final Report (NDoH, Stats SA, SAMRC, ICF), FR337 | 2019 | T16.2 (self-reported diagnosed conditions, p.276); p.271 + Fig 16.10/16.11 (adjusted HbA1c by age, by BMI, p.272); T17.1.1, T17.1.2 (BMI by age, Gauteng row, pp.304–305); T17.2 (BMI ≥35, p.306); T18.1.1, T18.1.2 (smoking by age, wealth, Gauteng, pp.318–319) | https://www.dhsprogram.com/pubs/pdf/FR337/FR337.pdf |
| S04 | Hypertension trends 1998–2016 from SADHS (PMC10445958) | 2023 | Table 1 (prevalence by age × sex, 2016), Table 2 (awareness by age × sex) | https://pmc.ncbi.nlm.nih.gov/articles/PMC10445958/ |
| S05 | GATS-SA 2021 fact sheet (SAMRC / NDoH) | 2022 | current smokers 15+: men 41.2%, women 11.5% | https://knowledgehub.health.gov.za/system/files/2024-06/2021%20GATS%20SA%20Peliminary%20Results%20Fact%20Sheet%20Released%20on%2031%20May%202022.pdf |
| S06 | SABSSM VI national launch (HSRC) | 2023 | HIV by sex × 5-yr age; province 15+ (Gauteng 15.0, SA 16.3) | https://hsrc.ac.za/wp-content/uploads/2023/11/SABSSM-FINAL-LAUNCH-presentation-27November2023-1.pdf |
| S07 | SABSSM VI Gauteng presentation (HSRC) | 2024 | Gauteng ART coverage 73.4% (F 77.9, M 64.8) | https://hsrc.ac.za/wp-content/uploads/2024/08/SABSSM-GP_Presentation_FINAL.pdf |
| S08 | Stats SA QLFS Q3 2025 (P0211) | 2025 | Table 2.3 Gauteng: absorption 45.6%, unemployment 33.1%; Table 3.2 mining 101k of 5,237k employed; Table C occupations | https://www.statssa.gov.za/publications/P0211/P02113rdQuarter2025.pdf |
| S09 | Stats SA Labour Market Dynamics 2024 (Report 02-11-02) | 2025 | employment by education (tertiary 71.8, matric 44.7, below matric 30.1); Gauteng skilled-occupation share 30.8% | https://www.statssa.gov.za/publications/Report-02-11-02/Report-02-11-022024.pdf |
| S10 | Stats SA Monthly earnings 2017–2022 (02-11-20) | 2024 | Table 6 median by education; Table 3 Gauteng median R7,500 (2022); Table 1.2 percentiles | https://www.statssa.gov.za/publications/02-11-20/02-11-202022.pdf |
| S11 | NCR Consumer Credit Market Report Q2 2025 | 2025 | Table 2.5: 1,640,996 mortgage accounts; Table 5: 33,715 of 34,087 new bonds to incomes >R15k | https://www.ncr.org.za/documents/CCMR/CCMR_Q2 2025.pdf |
| S12 | Manton, Stallard & Vaupel (1986) JASA 81:635 | 1986 | gamma σ² US Medicare 65+: M 0.21, F 0.29 (Gompertz); 0.09 / 0.14 (Weibull) | https://user.demogr.mpg.de/jwv/pdf/Vaupel-JASA-81-1986-395.pdf |
| S13 | Demographic Research 31(19), 2014 (gamma-Gompertz review) | 2014 | Table 2: σ² 0.12 (Sweden F 1950), 0.096 (Turin), 0.12 (Sweden F 1900 cohort); Missov range 0.10–0.14 | https://www.demographic-research.org/volumes/vol31/19/31-19.pdf |
| S14 | Hendren (2013) Econometrica, "Private information and insurance rejections" | 2013 | life: private info 0.059 rejectees, 0.025 (n.s.) non-rejectees | https://scholar.harvard.edu/sites/scholar.harvard.edu/files/hendren/files/ecta10931.pdf |
| S15 | Cawley & Philipson (1999), NBER w5669 | 1996 | no adverse selection; bulk discounts | https://www.nber.org/papers/w5669.pdf |
| S16 | He (2009) J Public Econ 93:1090 | 2009 | people who die within 12 years were 19% more likely to have bought | https://ideas.repec.org/a/eee/pubeco/v93y2009i9-10p1090-1097.html |
| S17 | Wu & Gan (2013), NBER w19629 | 2013 | error correlation (buy, die) −0.034 pooled; 0.11 / 0.33 within preference types | https://www.nber.org/papers/w19629.pdf |
| S18 | Cutler, Finkelstein & McGarry (2008), NBER w13746 | 2008 | advantageous selection in life cover (smokers 2–3 pp less likely to hold term cover) | https://www.nber.org/papers/w13746.pdf |
| S19 | Diabetes in SADHS 2016, unadjusted HbA1c (PMC8889060) | 2022 | 22% "diabetic" unadjusted: shows how sensitive diabetes level is to calibration (not used for levels) | https://pmc.ncbi.nlm.nih.gov/articles/PMC8889060 |
| S20 | Hartemink et al. (2017), "Stochasticity, heterogeneity, and variance in longevity" (PMC5336383) | 2017 | heterogeneity explains under 10% of lifespan variance in cohorts | https://pmc.ncbi.nlm.nih.gov/articles/PMC5336383 |
| S22 | SAnews, social grant increases April 2025 | 2025 | old-age R2,315, child support R560, SRD R370 | https://www.sanews.gov.za/south-africa/social-grants-set-increase-april |
| S23 | Census 2022 Gauteng household size 2.8 (Jacaranda FM summary of Stats SA) | 2023 | avg household size, 5.3m households | https://www.jacarandafm.com/news/news/census-2022-gauteng-sees-drop-number-people-singlehome |

Blocked or unavailable from here: the IDF Atlas page errored; National Cancer Registry, NIDS, FinScope mortgage tables and GHS tenure tables weren't reachable in a usable form; Thembisa wasn't needed because SABSSM VI 2022 gives age × sex.

## Method per table and checks

**Internal weights (assumed).** Gauteng 18+ age shares 13.5 / 26 / 23 / 15 / 11 / 7.5 / 4% and female shares by age (50% at 18–24 rising to 62% at 75+) are used only to aggregate and check. Swap in Stats SA P0302 when the checklist thread has it, then re-run the script.

**1. A-POP-EDU.** Levels: L1 = none + some primary + completed primary, L2 = some secondary, L3 = completed secondary, L4 = more than secondary. Age × sex shape from SADHS 2016 (S02), shifted ~9 years by cohort for ages 35+ (2016 men 50–59 become 2025 men 59–68). Then raked to the Census 2022 Gauteng 20+ marginal (S01: 10.8 / 29.5 / 43.3 / 16.4% after dropping "other"). Check: the model gives 0.108 / 0.295 / 0.433 / 0.164, matching exactly. The rake multipliers are large (0.56, 0.70, 1.65, 1.25), so DHS 2016 national counts far fewer matric holders than Census 2022 Gauteng. One flat multiplier pushes matric up at every age, including 75+. p_high for L4 is ×1.6, because GCRO QoL 6 found 26% tertiary against Census's 16%.

**2. A-POP-INC.** No source publishes Gauteng personal-income quintiles by education, so this table comes from a 400k-person micro-simulation:
- Employment by education is QLFS/LMD absorption scaled to Gauteng's 45.6%, with an assumed age profile and an assumed sex gap.
- Earnings use the 2022 national medians by education (S10 T6), ×1.2 for Gauteng within each education level, ×1.16 for wage growth to 2025, with lognormal spread.
- Grants: old-age grant for about 70% of 65+, SRD for about 45% of non-employed 18–64, child support grant for women caregivers.
- Check: simulated employed P25 / P50 / P75 = R4,800 / R9,100 / R19,500. Gauteng's 2022 median of R7,500 × 1.16 ≈ R8,700, which is consistent.

**Bands (changed 12 Dec at Devon's request: utility over quintiles).** True quintiles are useless at the bottom: 24% of adults have R0 and many others have only a grant, so the quintile edges were R0 / R370 / R2,300 / R9,400. The bands are now fixed rand ranges (2025 R/month, personal income including grants), chosen around what each product needs:

| band | income | share of adults | game meaning |
|---|---|---|---|
| 1 | under R1,000 (none or grant only) | 47% | can't buy cover |
| 2 | R1,000–4,999 | 23% | funeral cover market |
| 3 | R5,000–11,999 | 14% | entry life cover |
| 4 | R12,000–29,999 | 10% | middle market (bonds start here) |
| 5 | R30,000+ | 6% | affluent, big sums assured |

Bands 3–5 hold about 30% of adults, so about 150k of a 500k population. The shares are a simulation result, not a published table (range roughly ±30%).

**3. A-POP-OCC.** Classes: 1 = managers, professionals, technicians, clerks. 2 = sales and services (excluding security), domestic, light elementary. 3 = craft and trades, operators, skilled agriculture, heavy elementary. 4 = mining, construction manual, security guards, long-distance drivers.
- Gauteng marginal target ≈ 0.42 / 0.30 / 0.16 / 0.12. Class 1 is the 30.8% skilled share (S09) plus about 11% clerks. Class 4 is mining 1.9% (S08) plus assumed shares of about 6% construction manual, 3–4% security and 1% drivers.
- The cross-tab by education is **assumed**. Check: weighted by the simulated employed education mix, it gives 0.40 / 0.32 / 0.16 / 0.12, which matches.
- Not-employed share given education is kept separate, for 18–64 and for 65+: L1 0.74, L2 0.69, L3 0.53, L4 0.25 at ages 18–64.

**4. A-POP-SMK.**
- Marginals are GATS 2021 (S05) × the SADHS Gauteng/national ratio: men 41.5%, women 9.6%.
- The income gradient is the SADHS **wealth**-quintile pattern (S03 T18.1) mapped onto the rand bands (b1 = mean of Q1 and Q2, b2 = Q3, b3 = Q4, b4 = b5 = Q5), then scaled to hit the marginal under each sex's own spread across the bands. Wealth is an asset index, not income, so this is a proxy.
- Check: the rounded table reproduces 0.415 / 0.097 (target 0.096).

**5. A-POP-BMI.**
- Source is SADHS 2016 15+ by age (S03 T17.1, T17.2), with 30–34.9 = (≥30) − (≥35). 18–24 = 0.2 × (15–19) + 0.8 × (20–24).
- Each band is multiplied by its Gauteng/national ratio, then renormalised. Women's underweight is ×0.58 and normal ×1.11; men's obesity is ×1.16.
- 75+ is assumed to sit a bit lower than 65+.
- These are 2016 levels. Obesity has probably risen since, so p_high on the obese bands is ×1.35.
- Check, 18+ women: 1.4 / 29 / 28 / 18 / 24%.

**6. A-POP-COND.** In each age × sex cell, a BMI risk-ratio vector is scaled so that the BMI-weighted average reproduces the published age × sex total (max error 0.0001).
- Diabetes: SADHS adjusted HbA1c ≥6.5% by age (Fig 16.10), +6% for diagnosed people with controlled HbA1c, ×0.85 for Gauteng (assumed; SADHS shows Gauteng women at 9% against 13% nationally). The BMI pattern is SADHS Fig 16.11, with ≥30 split 0.85 : 1.25 between 30–34.9 and 35+. Diagnosed share is 0.37 for women and 0.43 for men, from self-report 5.1% / 3.7% against the HbA1c totals.
- Hypertension: S04 T1 total (BP ≥140/90 or on medication); diagnosed share = awareness (S04 T2). BMI ratios are **assumed** (0.9 / 1 / 1.35 / 1.6 / 1.8).
- Heart disease: **assumed** age curve, about 3% at 18+. SADHS self-report (3.8% women, 2.2% men) includes chest pain, so it overstates.
- Cancer history: assumed age curve, scaled to SADHS self-report 15+ (women 1.2%, men 1.0%). "Total" ≈ diagnosed, because an exam finds a history only if it was diagnosed.
- 65–74 and 75+ share SADHS's single 65+ value for hypertension and diabetes.

**7. A-POP-HIV.** SABSSM VI 2022 national by sex × 5-year age, × 0.92 (Gauteng 15+ 15.0% / SA 16.3%). 18–24 = (2 × 15–19 + 5 × 20–24) / 7. The 65+ split is assumed (65–74 ×1.15, 75+ ×0.5).
Added 12 Dec: **income dependence.** SADHS 2016 HIV by wealth quintile (both sexes, 15–49; S02) is 24.1 / 24.9 / 23.2 / 18.2 / 13.8% against 21.2% overall, and higher education gives 12.2%. This becomes relative risks 1.16 / 1.09 / 0.86 / 0.75 / 0.65 for bands 1–5. Within each age × sex cell they are scaled so the band-weighted average still equals the SABSSM value (max error ~0). Example: women 35–44 are 36% in band 1 and 20% in band 5. The mapping from wealth quintile to rand band is approximate, and the men's wealth gradient in SADHS is noisy.

**8. A-POP-DEP.** **Assumed.** No SA survey publishes "people financially relying on you" by age and sex. Negative-binomial spread with an assumed mean per cell, peaking at about 2 for ages 35–54. The plausibility anchors are household size 2.8 (S23), dependency ratio 38.9 (S01) and 33% unemployment (S08). Treat this table as a design choice.

**9. A-POP-BOND.**
- Level: 1.64m mortgage accounts (S11) × an assumed 40% Gauteng share × 1.2 people per account (joint bonds), over 11.6m adults, gives about 6.8% of adults. Check: the table reproduces 0.068.
- Income shape follows the NCR fact that 99% of new bonds go to incomes above R15k: 45% of bondholders are in band 4, 45% in band 5 and 8% in band 3 (assumed).
- Life-cycle shape is assumed, peaking at 35–54. At ages 35–54, about 64% of band 5 and 41% of band 4 have a bond.

**10. Literature (A-LIT-FRAILTY, A-LIT-KAPPA).**
- Gamma frailty σ² for all-cause adult mortality is 0.09–0.29 (central about 0.15).
- In Death Strain, frailty is the residual left after sex, age, smoking, BMI, conditions and HIV, so use the low end: **σ² ≈ 0.1 (range 0.05–0.15)**.
- Anti-selection: the pooled correlation between holding cover and dying is about zero or slightly negative (Cawley-Philipson, Cutler et al., Wu-Gan −0.03). Within a preference type it is positive, at 0.11–0.33 (Wu-Gan). He (2009) finds a +19% purchase uplift among people who die soon. Hendren finds the private information sits mostly in people insurers would decline.
- **Suggested κ: 0.15 central, range 0–0.3**, applied to propensity η *after* conditioning on observed traits. Use the higher end for products without underwriting (funeral).

## Strong real-world links this structure misses
1. ~~HIV × income~~: added 12 Dec. HIV × education beyond income, and HIV × informal settlement, are still not modelled.
2. **Occupation × sex.** Mining, construction and security work are overwhelmingly male, and domestic work overwhelmingly female (not quantified here). Conditioning only on education gives women the same hazardous share as men.
3. **Smoking × age.** Men smoke 29% at 15–24, about 45% at 25–54 and 25% at 65+ (S03). The table has no age.
4. **BMI × income/sex.** Male obesity runs from 2% in the poorest wealth quintile to 22% in the richest (S03); women's runs from 27% to 43%. This is lost because BMI depends only on age and sex.
5. **Population group.** Race is the strongest single driver of education, income, smoking (Coloured women 39%), BMI and HIV in SA data. It is deliberately not modelled, so its effect is spread across the other traits.
6. Dependants × income and marital status; bond × education beyond income; hypertension and diabetes × HIV/ART; diabetes × income.

## Biggest uncertainties
1. Dependants (A-POP-DEP) is entirely assumed.
2. Income: band shares come from a simulation, and its Gauteng earnings uplift (×1.2) and wage growth (×1.16) are assumed.
3. Occupation × education cross-tab: only the Gauteng marginal is anchored.
4. Diabetes level: SADHS HbA1c used an unvalidated dried-blood-spot calibration. Unadjusted HbA1c gives 22% (S19) against 13% / 8% adjusted. The Gauteng factor is a guess.
5. Health data are from 2016 (SADHS). Obesity and diabetes have likely risen since, and treated HIV has aged the HIV peak upward.
6. Education raking: Census 2022 and DHS 2016 disagree a lot on matric, and Census may undercount post-matric.
7. Home loans: the Gauteng share of national bonds (40%) and people per account (1.2) are assumptions.
