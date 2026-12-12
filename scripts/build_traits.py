"""Build Gauteng adult trait tables for Death Strain population.py.

Written by Claude (12 Dec 2026). Every input number is typed in below with its
source id (see traits-sources.md). Run: python build_traits.py OUTDIR
Outputs one long-format CSV per table. Probabilities rounded to 2 s.f.;
categorical rows are forced to sum to 1 by adjusting the largest category.
"""
import csv, math, sys, os
import numpy as np

OUT = sys.argv[1] if len(sys.argv) > 1 else "."
AGES = ["18-24", "25-34", "35-44", "45-54", "55-64", "65-74", "75+"]
SEXES = ["male", "female"]
BMIS = ["<18.5", "18.5-24.9", "25-29.9", "30-34.9", "35+"]
EDUS = [1, 2, 3, 4]
INC = [1, 2, 3, 4, 5]

# --- Internal weights (ASSUMED, approx Gauteng 2025 18+; replace with P0302 when the checklist thread has it)
AGE_W = dict(zip(AGES, [0.135, 0.26, 0.23, 0.15, 0.11, 0.075, 0.04]))
FEMALE_SHARE = dict(zip(AGES, [0.50, 0.49, 0.48, 0.50, 0.52, 0.56, 0.62]))
def w(age, sex):
    f = FEMALE_SHARE[age]
    return AGE_W[age] * (f if sex == "female" else 1 - f)

def sig2(x):
    if x == 0: return 0.0
    d = 2 - int(math.floor(math.log10(abs(x)))) - 1
    return round(x, d)

def clip(x, lo=0.0, hi=1.0): return max(lo, min(hi, x))

rows_all = {}
def emit(name, header, rows):
    rows_all[name] = (header, rows)
    with open(os.path.join(OUT, name), "w", newline="") as fh:
        wr = csv.writer(fh); wr.writerow(header); wr.writerows(rows)

def cat_rows(cond, dist, rel_unc, src, tag, note, low_high=None):
    """dist: dict category->p (sums to 1). Returns rows with 2 s.f. and exact row sum 1."""
    ps = {k: sig2(v) for k, v in dist.items()}
    big = max(ps, key=ps.get)
    ps[big] = round(ps[big] + (1 - sum(ps.values())), 5)   # largest category absorbs the rounding residual
    out = []
    for k, p in ps.items():
        if low_high and k in low_high:
            lo, hi = low_high[k]
        else:
            lo, hi = p * (1 - rel_unc), p * (1 + rel_unc)
        out.append(cond + [k, p, sig2(clip(lo)), sig2(clip(hi)), src, tag, note])
    return out

# ============ 1. EDUCATION | age, sex =========================================
# DHS 2016 (S02) ED_EDUC by 5-yr age: [NED,SPR,CPR,SSC,CSC,HGH] -> levels L1=NED+SPR+CPR, L2=SSC, L3=CSC, L4=HGH
dhs_edu = {
 "female": {"15-19":[0.2,2.8,4.9,81,9.6,1.4],"20-24":[0.4,2.3,3.2,45,35.6,13.5],"25-29":[0.4,3.9,2.5,41.6,36.6,14.9],
            "30-34":[1.8,3.9,3,45.1,31.8,14.4],"35-39":[2.2,5.7,3.4,44.5,29.9,14.4],"40-44":[4.3,8.5,3.4,42.3,27.4,14.1],
            "45-49":[7.5,14.2,7.6,36.8,22.4,11.5]},
 "male":   {"15-19":[0,6.6,7.8,78.3,7,0.3],"20-24":[1,4.9,1.5,51.1,31.1,10.4],"25-29":[0.5,6.1,4.8,42.3,29.1,17.3],
            "30-34":[1.8,5.1,4.8,45.4,26.9,16],"35-39":[3,8,5.6,43.5,28.1,11.8],"40-44":[6.2,9.9,6.2,41,25.3,11.4],
            "45-49":[4.8,10.3,6.2,36.2,28.8,13.6],"50-54":[6.6,25.8,3.6,35.7,17.6,10.7],"55-59":[15.7,30.3,2.8,24.6,11.3,15.3]}}
def L(v):
    a = np.array([v[0]+v[1]+v[2], v[3], v[4], v[5]], float); return a / a.sum()
def avg(sex, groups, wts=None):
    wts = wts or [1]*len(groups)
    return sum(L(dhs_edu[sex][g])*x for g, x in zip(groups, wts)) / sum(wts)
base = {}
for s in SEXES:
    base[(s,"18-24")] = 0.2*L(dhs_edu[s]["15-19"]) + 0.8*L(dhs_edu[s]["20-24"])
    base[(s,"25-34")] = avg(s, ["25-29","30-34"])                  # cross-section 2016 (attainment ~complete)
    base[(s,"35-44")] = avg(s, ["25-29","30-34"])*0.5 + avg(s,["35-39","40-44"])*0.5  # cohort shift ~9y, blended
    base[(s,"45-54")] = avg(s, ["35-39","40-44"])                  # 2016 ages 36-45 -> 2025 45-54
    base[(s,"55-64")] = avg(s, ["45-49"]) if s=="female" else avg(s, ["45-49","50-54"])
m6574 = avg("male", ["50-54","55-59"])                             # 2016 men 50-59 -> 2025 59-68 (small n, pooled)
base[("male","65-74")] = m6574
base[("female","65-74")] = m6574 + np.array([0.04,0,-0.02,-0.02])  # ASSUMED: older women a bit less schooled
base[("male","75+")]   = np.array([0.55,0.25,0.10,0.10])           # ASSUMED (cohort extrapolation)
base[("female","75+")] = np.array([0.60,0.23,0.09,0.08])           # ASSUMED
# Rake to Census 2022 Gauteng 20+ marginal (S01, Table 26): none 3.9+primary 6.8, some sec 29.2, matric 42.9, tertiary 16.2 (other 0.9 dropped)
target = np.array([10.7, 29.2, 42.9, 16.2]); target = target/target.sum()
m = np.ones(4)
for _ in range(200):
    cur = sum(w(a,s)*base[(s,a)]*m/ (base[(s,a)]*m).sum() for s in SEXES for a in AGES) / sum(w(a,s) for s in SEXES for a in AGES)
    m *= target/cur
edu = {(s,a): base[(s,a)]*m/(base[(s,a)]*m).sum() for s in SEXES for a in AGES}
chk_edu = sum(w(a,s)*edu[(s,a)] for s in SEXES for a in AGES)/sum(w(a,s) for s in SEXES for a in AGES)
rows=[]
for s in SEXES:
    for a in AGES:
        tag = "assumed" if a=="75+" or (a=="65-74" and s=="female") else "adjusted"
        note = ("DHS2016 national age pattern (cohort-shifted) raked to Census 2022 Gauteng 20+ marginal; "
                f"rake multipliers {np.round(m,2).tolist()}")
        if tag=="assumed": note = "no age-specific data 65+/75+; cohort extrapolation then raked; " + note
        lh = {}
        for i,k in enumerate(EDUS):
            p=edu[(s,a)][i]; r = 0.5 if tag=="assumed" else 0.25
            if k==4: lh[k]=(p*(1-r), p*1.6)   # Census may undercount post-matric (QoL6 shows 26% tertiary)
            else: lh[k]=(p*(1-r), p*(1+r))
        rows += cat_rows([a,s], dict(zip(EDUS, edu[(s,a)])), 0.25, "S01;S02", tag, note, lh)
emit("a_pop_edu.csv", ["age_band","sex","education","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 2. INCOME (personal, monthly, 2025 R) via micro-simulation ======
rng = np.random.default_rng(20261212)
N = 400_000
# employment probability by education (18-64) -- QLFS/LMD absorption (S09: tertiary 71.8, matric 44.7, below matric 30.1 national)
# scaled to Gauteng absorption 45.6% (S08) vs national ~41% -> x1.1; split below-matric into L1/L2 (ASSUMED L1 lower)
EMP = {1:0.27, 2:0.33, 3:0.49, 4:0.75}
AGE_EMP = dict(zip(AGES, [0.45, 1.05, 1.15, 1.10, 0.85, 0.20, 0.05]))   # ASSUMED age profile (youth unemployment, retirement)
# median monthly earnings by education, 2022 national (S10 Table 6) -> Gauteng within-education uplift 1.2 (ASSUMED from S10 Table 3 7500 vs 5417),
# wage growth 2022->2025 x1.16 (ASSUMED ~5%/yr)
MED = {1: 3000*1.2*1.16, 2: 3900*1.2*1.16, 3: 5700*1.2*1.16, 4: 21000*1.2*1.16}
SIG = {1:0.6, 2:0.65, 3:0.8, 4:0.85}  # ASSUMED within-education log-sd; overall checked vs S10 Table 1.2 IQR
OAG, CSG, SRD = 2315, 560, 370      # S22 April 2025
people = []
cells = [(a,s) for a in AGES for s in SEXES]
pw = np.array([w(a,s) for a,s in cells]); pw/=pw.sum()
ci = rng.choice(len(cells), size=N, p=pw)
age_i = np.array([AGES.index(cells[c][0]) for c in ci]); sex_f = np.array([cells[c][1]=="female" for c in ci])
edu_i = np.empty(N, int)
for c,(a,s) in enumerate(cells):
    idx = np.where(ci==c)[0]; edu_i[idx] = rng.choice(EDUS, size=len(idx), p=edu[(s,a)])
pemp = np.array([EMP[e] for e in edu_i]) * np.array([AGE_EMP[AGES[k]] for k in age_i])
pemp = np.where(sex_f, pemp*0.88, pemp*1.12)       # ASSUMED sex gap (QLFS: men absorption higher)
emp = rng.random(N) < np.clip(pemp,0,0.95)
med = np.array([MED[e] for e in edu_i]) * np.where(sex_f, 0.85, 1.12)   # S10: women earn less within education
earn = np.where(emp, med*np.exp(rng.normal(0,1,N)*np.array([SIG[e] for e in edu_i])), 0.0)
inc = earn.copy()
old = age_i >= 5
inc += np.where(old & (rng.random(N) < 0.70) & (earn < 8000), OAG, 0)          # ~70% of 65+ get OAG (means test) ASSUMED
young_ne = (~emp) & (~old)
inc += np.where(young_ne & (age_i<=4) & (rng.random(N) < 0.45), SRD, 0)        # SRD take-up among non-employed 18-64 ASSUMED
kids = sex_f & (age_i<=3) & (rng.random(N) < np.where(emp,0.15,0.45))          # women caregivers receiving CSG ASSUMED
inc += np.where(kids, CSG*rng.choice([1,2,3], size=N, p=[0.5,0.35,0.15]), 0)
zero_share = (inc==0).mean()
# Income bands (Devon 12 Dec: utility over quintiles): fixed rand cut-offs around product affordability
CUTS = [1000, 5000, 12000, 30000]   # 2025 R/month personal income incl. grants
band = np.digitize(inc, CUTS) + 1
cuts = CUTS
BAND_LABEL = {1:"<R1,000 (none or grant only)",2:"R1,000-4,999",3:"R5,000-11,999",4:"R12,000-29,999",5:"R30,000+"}
income_band = band
rows=[]
for e in EDUS:
    sel = edu_i==e; d = {b: (band[sel]==b).mean() for b in INC}
    rows += cat_rows([e], d, 0.3, "S08;S09;S10;S22", "adjusted",
        "micro-simulation: QLFS employment x Stats SA earnings by education (Gauteng-uplifted, 2025 R) + grants; bands are fixed rand ranges, not quintiles")
emit("a_pop_inc.csv", ["education","income_band","p","p_low","p_high","source_id","tag","note"], rows)
emit("a_pop_inc_cutoffs.csv", ["income_band","rand_per_month_2025","share_of_adults","note"],
     [[b, BAND_LABEL[b], sig2((band==b).mean()), "personal income incl. grants; simulated share of Gauteng adults 18+"] for b in INC] +
     [["zero_income","R0", sig2(zero_share), "inside band 1"]])

# ============ 3. OCCUPATION | education (+ not employed) ======================
# Employed occupation mix by education: ASSUMED, constrained to Gauteng occupational marginal (S08/S09 mapped, see md)
OCC = {1:[0.03,0.52,0.25,0.20], 2:[0.10,0.45,0.25,0.20], 3:[0.35,0.35,0.17,0.13], 4:[0.80,0.12,0.05,0.03]}
rows=[]
emp_mix = {e: (emp & (edu_i==e)).sum() for e in EDUS}; tot_emp = sum(emp_mix.values())
occ_marg = sum(np.array(OCC[e])*emp_mix[e] for e in EDUS)/tot_emp
for e in EDUS:
    rows += cat_rows([e,"employed"], dict(zip([1,2,3,4], OCC[e])), 0.35, "S08;S09", "assumed",
        "employed only; cross-tab assumed but reproduces Gauteng occupation marginal ~0.42/0.30/0.16/0.12 (check in md)")
for e in EDUS:
    for ag, mask in (("18-64", age_i<=4), ("65+", age_i>=5)):
        sel = (edu_i==e)&mask; ne = 1-emp[sel].mean()
        rows.append([e, "not_employed_"+ag, "not_employed", sig2(ne), sig2(clip(ne-0.08)), sig2(clip(ne+0.08)),
                     "S08;S09", "adjusted", "share not employed (unemployed+inactive) among adults in that age group; kept separate from occupation classes"])
emit("a_pop_occ.csv", ["education","row_type","occupation_class","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 4. SMOKER | sex, income band ====================================
# GATS 2021 (S05) current smokers 15+: men 41.2%, women 11.5%; Gauteng factor from SADHS (S03 T18.1): men 37.6/37.3, women 6.5/7.8
tgt = {"male": 0.412*37.6/37.3, "female": 0.115*6.5/7.8}
# S03 wealth quintiles M 40.9/36.8/35.8/37.7/35.6, W 4.9/4.1/7.8/10.7/11.1 mapped to bands: b1=avg(Q1,Q2), b2=Q3, b3=Q4, b4=b5=Q5 (proxy)
grad = {"male": np.array([38.85,35.8,37.7,35.6,35.6]), "female": np.array([4.5,7.8,10.7,11.1,11.1])}
rows=[]; smk_chk={}
for s in SEXES:
    sel = sex_f if s=="female" else ~sex_f
    share = np.array([(band[sel]==b).mean() for b in INC])
    g = grad[s]; k = tgt[s]/(share@g); p = g*k
    smk_chk[s] = (tgt[s], float(share@np.array([sig2(x) for x in p])))
    for b in INC:
        rows.append([s, b, "smoker", sig2(p[b-1]), sig2(p[b-1]*0.8), sig2(clip(p[b-1]*1.2)), "S05;S03", "adjusted",
                     "GATS 2021 sex marginal x SADHS Gauteng/national ratio; income gradient = SADHS WEALTH quintiles mapped onto rand bands (proxy)"])
emit("a_pop_smk.csv", ["sex","income_band","category","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 5. BMI | sex, age ==============================================
# S03 T17.1.1/17.1.2 (15+): thin, normal, overweight, obese(>=30); T17.2: >=35. 20-24/15-19 split from S02 API.
bmi_src = {
 "female": {"15-19":(6.8,66.3,16.0,10.9,4.5),"20-24":(5.0,42.2,32.9,19.9,7.1),"25-34":(2.6,31.2,29.1,37.3,17.4),"35-44":(1.8,20.8,24.8,52.6,26.5),
            "45-54":(0.7,17.4,24.9,57.0,29.0),"55-64":(2.2,16.5,26.7,54.5,29.9),"65+":(1.5,23.1,29.6,45.8,23.8)},
 "male":   {"15-19":(20.7,70.6,6.1,2.5,1.0),"20-24":(10.2,75.6,12.2,2.0,0.3),"25-34":(5.9,66.0,20.5,7.7,2.3),"35-44":(5.4,56.5,23.3,14.8,5.0),
            "45-54":(7.6,49.7,25.7,17.0,4.8),"55-64":(10.1,36.7,34.2,19.0,6.2),"65+":(6.9,38.7,29.8,24.5,4.0)}}
gp_ratio = {"female": np.array([1.5/2.6, 33.0/29.8, 26.7/26.5, (38.9-22.2)/(41.0-20.4), 22.2/20.4]),
            "male":   np.array([8.4/9.5, 58.1/59.2, 20.7/20.3, (12.8-3.4)/(11.0-3.1), 3.4/3.1])}
bmi = {}
for s in SEXES:
    src = bmi_src[s]
    def five(t): th,no,ow,ob,sev = t; return np.array([th,no,ow,ob-sev,sev],float)
    for a in AGES:
        if a=="18-24": v = 0.2*five(src["15-19"])+0.8*five(src["20-24"])
        elif a in ("65-74","75+"): v = five(src["65+"])
        else: v = five(src[a])
        if a=="75+": v = v*np.array([1.3,1.15,1.0,0.85,0.8])   # ASSUMED: lower BMI at 75+
        v = v/ v.sum() * gp_ratio[s]; v = v/v.sum()
        bmi[(s,a)] = v
rows=[]
for s in SEXES:
    for a in AGES:
        tag = "adjusted"; note = "SADHS 2016 national by age x Gauteng/national ratio per band; 2016 level (obesity has likely risen since; p_high allows for it)"
        if a=="75+": note = "65+ SADHS values shifted to lower BMI (assumed); " + note
        lh = {}
        for i,k in enumerate(BMIS):
            p=bmi[(s,a)][i]; up = 1.35 if i>=3 else 1.25
            lh[k]=(p*0.75, p*up)
        rows += cat_rows([s,a], dict(zip(BMIS,bmi[(s,a)])), 0.25, "S03;S02", tag, note, lh)
emit("a_pop_bmi.csv", ["sex","age_band","bmi_band","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 6. CONDITIONS | age, BMI, sex ===================================
def calibrate(target_p, bmi_dist, rr):
    """Find base b so sum_j bmi_j * clip(b*rr_j) = target (handles caps)."""
    lo, hi = 0.0, 5.0
    for _ in range(100):
        mid=(lo+hi)/2; v = sum(d*min(0.97, mid*r) for d,r in zip(bmi_dist, rr))
        lo,hi = (mid,hi) if v<target_p else (lo,mid)
    return mid
cond_rows=[]; cond_chk=[]
# Hypertension total (BP>=140/90 or meds) by age/sex: S04 Table 1 (SADHS 2016, 15+); awareness = diagnosed share (Table 2)
htn = {"male":{"18-24":21.2,"25-34":35.8,"35-44":52.5,"45-54":57.0,"55-64":72.8,"65-74":83.5,"75+":83.5},
       "female":{"18-24":20.1,"25-34":30.1,"35-44":45.2,"45-54":64.8,"55-64":79.1,"65-74":85.0,"75+":85.0}}
htn_aw = {"male":{"18-24":6.0,"25-34":9.6,"35-44":15.7,"45-54":24.8,"55-64":40.4,"65-74":55.3,"75+":55.3},
          "female":{"18-24":10.5,"25-34":13.5,"35-44":22.2,"45-54":37.4,"55-64":52.9,"65-74":63.0,"75+":63.0}}
htn_rr = [0.9,1.0,1.35,1.6,1.8]   # ASSUMED prevalence ratios by BMI (literature ORs 1.5-3 for obesity; see md)
# Diabetes (adjusted HbA1c>=6.5 or diagnosed): S03 Fig 16.10 by age; Fig 16.11 by BMI; self-report 5.1%/3.7% vs HbA1c 13%/8%
dm = {"male":{"18-24":2,"25-34":3,"35-44":7,"45-54":12,"55-64":23,"65-74":21,"75+":21},
      "female":{"18-24":1,"25-34":5,"35-44":12,"45-54":21,"55-64":29,"65-74":30,"75+":30}}
dm_rr = {"female":[3/5,1,10/5,23/5/1.15*0.85,23/5/1.15*1.25], "male":[1,1,14/4,24/4/1.15*0.85,24/4/1.15*1.25]}
DM_GP = 0.85   # ASSUMED Gauteng factor (SADHS GP women 9% vs 13% national; men not reported)
dm_diag = {"female":0.37, "male":0.43}   # self-report / total (S03 T16.2 vs p.271, incl. ~15% of diagnosed with HbA1c<6.5)
# Heart disease (IHD/heart failure etc.) ASSUMED age curve, calibrated so 15+ ~2.5% (between SADHS self-report incl chest pain 3.8%/2.2% and lower clinical estimates)
hd = {"18-24":0.3,"25-34":0.5,"35-44":1.2,"45-54":3.0,"55-64":6.0,"65-74":10.0,"75+":14.0}
hd_rr=[1.0,1.0,1.2,1.5,1.8]
# Cancer history (ever diagnosed): ASSUMED age curve scaled to SADHS self-report 15+ women 1.2%, men 1.0% (S03 T16.2)
ca = {"18-24":0.15,"25-34":0.3,"35-44":0.7,"45-54":1.5,"55-64":3.0,"65-74":5.0,"75+":7.0}
ca_rr=[1.0,1.0,1.05,1.15,1.25]
def chk15(curve, sexscale):
    tot=sum(w(a,s)*curve[a]*sexscale[s] for a in AGES for s in SEXES)/sum(w(a,s) for a in AGES for s in SEXES); return tot
ca_scale = {"female":1.2/chk15(ca,{"female":1,"male":1})*1.0, "male":1.0/chk15(ca,{"female":1,"male":1})}
hd_scale = {"female":1.0, "male":1.15}
for s in SEXES:
    for a in AGES:
        bd = bmi[(s,a)]
        specs = [
          ("diabetes", dm[s][a]/100*DM_GP*1.06, dm_rr[s], dm_diag[s], 0.35, "S03", "adjusted",
           "total = adjusted HbA1c>=6.5 (SADHS) +6% for controlled diagnosed; x0.85 Gauteng; BMI pattern from SADHS Fig 16.11; 65-74 & 75+ share the 65+ value"),
          ("hypertension", htn[s][a]/100, htn_rr, htn_aw[s][a]/100, 0.2, "S04", "adjusted",
           "total = BP>=140/90 or on meds (SADHS 2016 national, no Gauteng split); diagnosed = awareness; BMI ratios assumed and calibrated to age-sex total"),
          ("heart_disease", hd[a]/100*hd_scale[s], hd_rr, 0.7, 0.6, "S03", "assumed",
           "age curve assumed; level anchored between SADHS self-report (heart attack/angina/chest pain 3.8% W, 2.2% M) and lower clinical estimates"),
          ("cancer_history", ca[a]/100*ca_scale[s], ca_rr, 0.95, 0.5, "S03", "adjusted",
           "ever diagnosed; age curve assumed, scaled so 15+ matches SADHS self-report (W 1.2%, M 1.0%); undiagnosed history ~0 by definition"),
        ]
        for name, tot, rr, dshare, unc, src, tag, note in specs:
            b = calibrate(tot, bd, rr)
            achieved = sum(d*min(0.97,b*r) for d,r in zip(bd,rr))
            cond_chk.append((name,s,a,round(tot,4),round(achieved,4)))
            for j,k in enumerate(BMIS):
                p = min(0.97, b*rr[j])
                cond_rows.append([name, a, k, s, "prev_total", sig2(p), sig2(p*(1-unc)), sig2(clip(p*(1+unc))), src, tag, note])
                cond_rows.append([name, a, k, s, "diagnosed_share", sig2(dshare), sig2(clip(dshare*0.75)), sig2(clip(dshare*1.25)), src, tag,
                                  "share of the total that is already diagnosed (self-report/aware)"])
emit("a_pop_cond.csv", ["condition","age_band","bmi_band","sex","category","p","p_low","p_high","source_id","tag","note"], cond_rows)

# ============ 7. HIV | age, sex ===============================================
# SABSSM VI 2022 national (S06) by 5-yr age; Gauteng 15+ 15.0 vs national 16.3 (S06) -> x0.92
hiv5 = {"female":{"15-19":5.7,"20-24":8.0,"25-29":19.5,"30-34":26.2,"35-39":34.2,"40-44":33.8,"45-49":28.8,"50-54":29.1,"55-59":16.1,"60-64":11.3,"65+":6.1},
        "male":{"15-19":3.1,"20-24":4.0,"25-29":6.3,"30-34":10.8,"35-39":16.9,"40-44":19.9,"45-49":27.1,"50-54":23.0,"55-59":15.1,"60-64":12.0,"65+":4.9}}
GP_HIV = 15.0/16.3
# Income gradient: SADHS 2016 HIV by wealth quintile, both sexes 15-49 (S02): 24.1/24.9/23.2/18.2/13.8 vs 21.2 total
# -> RR mapped to rand bands (b1=avg Q1,Q2; b2=Q3; b3=Q4; b4=between Q4,Q5; b5=Q5), calibrated per age x sex so the
# band-weighted average reproduces the SABSSM age-sex value.
HIV_RR = np.array([1.16, 1.09, 0.86, 0.75, 0.65])
rows=[]; hiv_chk=[]
for s in SEXES:
    h=hiv5[s]
    vals = {"18-24": (2*h["15-19"]+5*h["20-24"])/7, "25-34": (h["25-29"]+h["30-34"])/2, "35-44": (h["35-39"]+h["40-44"])/2,
            "45-54": (h["45-49"]+h["50-54"])/2, "55-64": (h["55-59"]+h["60-64"])/2, "65-74": h["65+"]*1.15, "75+": h["65+"]*0.5}
    for k,a in enumerate(AGES):
        tot = vals[a]/100*GP_HIV
        sel = (age_i==k) & (sex_f if s=="female" else ~sex_f)
        bd = np.array([(band[sel]==b).mean() for b in INC])
        base_p = tot/(bd@HIV_RR); hiv_chk.append(abs(bd@(base_p*HIV_RR)-tot))
        note = "SABSSM VI 2022 national age-sex x Gauteng/national 0.92, split by income using SADHS 2016 wealth gradient (RR 1.16/1.09/0.86/0.75/0.65); Gauteng ART coverage 73%"
        if a in ("65-74","75+"): note = "65+ split assumed (65-74 x1.15, 75+ x0.5); " + note
        for b in INC:
            p = base_p*HIV_RR[b-1]
            rows.append([a, s, b, "hiv_pos", sig2(p), sig2(p*0.75), sig2(p*1.25), "S06;S07;S02", "adjusted", note])
emit("a_pop_hiv.csv", ["age_band","sex","income_band","category","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 8. DEPENDANTS | age, sex (ASSUMED model) ========================
# Mean dependants by age/sex, ASSUMED, anchored on: Gauteng avg household 2.8 (S23), dependency ratio 38.9 (S01),
# 33% unemployment (S08) -> non-earning adults also rely on earners. Negative binomial-ish spread.
meanD = {"male":  dict(zip(AGES,[0.3,1.1,1.9,2.0,1.6,0.9,0.5])),
         "female":dict(zip(AGES,[0.5,1.4,2.0,1.9,1.5,1.0,0.6]))}
def nb_dist(mu, k=2.5):
    p = k/(k+mu); probs=[math.comb(n+int(k)-1,n) if False else 0 for n in range(6)]
    from math import lgamma, exp, log
    pm=[exp(lgamma(n+k)-lgamma(k)-lgamma(n+1)+k*log(p)+n*log(1-p)) for n in range(5)]
    return pm+[1-sum(pm)]
rows=[]
for s in SEXES:
    for a in AGES:
        d = nb_dist(meanD[s][a], k=1.5 if a in ("18-24","65-74","75+") else 3.0)
        rows += cat_rows([a,s], dict(zip(["0","1","2","3","4","5+"], d)), 0.5, "S01;S08;S23", "assumed",
                         f"ASSUMED negative-binomial, mean {meanD[s][a]}; no SA survey publishes 'people financially relying on you' by age-sex")
emit("a_pop_dep.csv", ["age_band","sex","dependants","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 9. HOME LOAN | income band, age ================================
# NCR CCMR Q2 2025 (S11): 1,640,996 mortgage accounts nationally; 99% of new bonds to incomes >R15k/month.
# ASSUMED Gauteng share of accounts 40%, people per account 1.2 (joint bonds) -> ~0.79m adults ~ 6.5% of Gauteng 18+.
TARGET_BOND = 0.40*1_640_996*1.2/11.6e6
band_share = np.array([0.005,0.015,0.08,0.45,0.45])   # ASSUMED share of bond-holders by band (99% of new bonds to >R15k, S11)
age_f = dict(zip(AGES,[0.10,0.85,1.5,1.5,1.05,0.45,0.15]))   # ASSUMED life-cycle shape
rows=[]; bond_chk=0
for b in INC:
    sel = band==b; pb = TARGET_BOND*band_share[b-1]/sel.mean()          # P(bond | band)
    aw = np.array([(age_i[sel]==k).mean() for k in range(7)])
    norm = sum(aw[k]*age_f[AGES[k]] for k in range(7))
    for k,a in enumerate(AGES):
        p = clip(pb*age_f[a]/norm, 0, 0.8)
        bond_chk += sel.mean()*aw[k]*p
        rows.append([b, a, "home_loan", sig2(p), sig2(p*0.6), sig2(clip(p*1.5)), "S11", "assumed" if b<=3 else "adjusted",
                     "P(has bond); level from NCR account count x assumed Gauteng share 40% & 1.2 people/account; income & age shapes assumed"])
emit("a_pop_bond.csv", ["income_band","age_band","category","p","p_low","p_high","source_id","tag","note"], rows)

# ============ 10. Literature ranges ==========================================
rows = [
 ["frailty_sigma2","gamma frailty variance, all-cause adult mortality",0.15,0.09,0.29,"S12;S13;S20","data",
  "MSV 1986 US Medicare 65+: 0.21 M/0.29 F (Gompertz), 0.09/0.14 (Weibull); Swedish females 0.10-0.14 (Missov 2013 via S13). In-game frailty is a residual AFTER observed traits, so use the low end (0.1)"],
 ["kappa_within_type","correlation(hidden mortality risk, buying cover) within preference type",0.15,0.0,0.33,"S17","data",
  "Wu & Gan 2013 HRS bivariate probit: error correlation 0.11 (86% high-preference type), 0.33 (low type); pooled -0.03"],
 ["kappa_pooled","pooled correlation coverage vs mortality (raw positive-correlation test)",0.0,-0.05,0.05,"S15;S17;S18","data",
  "Cawley-Philipson 1999 & Cutler et al 2008: none/negative (advantageous selection); Wu-Gan pooled -0.034 (se 0.018)"],
 ["purchase_uplift_if_die","relative purchase probability of those who die within 12y vs survivors",1.19,1.05,1.35,"S16","data",
  "He 2009 (HRS potential new buyers, after risk class): +19%"],
 ["private_info_rejectees","Hendren minimum average private information, rejectee conditions",0.059,0.043,0.075,"S14","data",
  "nonrejectees 0.025 (n.s.) -> anti-selection mostly lives in people insurers would decline"],
]
emit("a_lit_frailty_kappa.csv", ["parameter","definition","p","p_low","p_high","source_id","tag","note"], rows)

# ---- checks printed
print("EDU rake check (model vs Census GP 20+):", np.round(chk_edu,3), "target", np.round(target,3))
print("income cuts:", [round(c) for c in cuts], "zero share", round(zero_share,3))
print("employed share 18-64:", round(emp[age_i<=4].mean(),3), " employed edu mix:", {e: round(emp_mix[e]/tot_emp,3) for e in EDUS})
print("occupation marginal (employed):", np.round(occ_marg,3))
print("smoking check (target, rounded-table weighted):", {k:(round(v[0],3),round(v[1],3)) for k,v in smk_chk.items()})
print("bond overall P:", round(bond_chk,4), "target", round(TARGET_BOND,4))
print("earnings employed P25/P50/P75:", np.round(np.percentile(earn[emp],[25,50,75])))
print("max cond calibration error:", max(abs(t-a) for _,_,_,t,a in cond_chk))
print("HIV max calibration error:", max(hiv_chk))
print("income band shares:", np.round(np.bincount(band,minlength=6)[1:]/N,3))
for s in SEXES:
    t = sum(w(a,s)*bmi[(s,a)] for a in AGES)/sum(w(a,s) for a in AGES); print("BMI 18+",s,np.round(t,3))
dmw = {s: sum(w(a,s)*sum(float(r[5]) * bmi[(s,a)][BMIS.index(r[2])] for r in cond_rows if r[0]=='diabetes' and r[1]==a and r[3]==s and r[4]=='prev_total') for a in AGES)/sum(w(a,s) for a in AGES) for s in SEXES}
print("diabetes 18+ by sex:", {k: round(v,3) for k,v in dmw.items()})
for nm in ["hypertension","heart_disease","cancer_history"]:
    print(nm, {s: round(sum(w(a,s)*sum(float(r[5]) * bmi[(s,a)][BMIS.index(r[2])] for r in cond_rows if r[0]==nm and r[1]==a and r[3]==s and r[4]=='prev_total') for a in AGES)/sum(w(a,s) for a in AGES),3) for s in SEXES})
# row-sum check
for name,(hdr,rs) in rows_all.items():
    if name in ("a_pop_edu.csv","a_pop_inc.csv","a_pop_bmi.csv","a_pop_dep.csv"):
        from collections import defaultdict
        sm=defaultdict(float); pi=hdr.index("p")
        for r in rs: sm[tuple(r[:pi-1])]+=float(r[pi])
        bad=[k for k,v in sm.items() if abs(v-1)>1e-6]; print(name,"rows:",len(sm),"bad sums:",bad[:3])
