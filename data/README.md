# data/: mortality tables

*Claude-written (script, CSVs and this note). Built by `scripts/build_tables.py`. Engine code that reads these files is Devon's.*

## Files in `tables/`

| File | Source | Spec ID | Ages |
|---|---|---|---|
| `am92_ultimate.csv`, `am92_select.csv` | SOA table 2360 (CMI AM92) | D-05 | ult 17–120 (17–18 typed from *Formulae and Tables*, see note 7); select entry 17–89 |
| `af92_ultimate.csv`, `af92_select.csv` | SOA table 2361 (CMI AF92) | D-11 | ult 17–120; select entry 17–90 |
| `sa8590_light_*.csv` | SOA table 993 (ASSA SA85-90 light) | D-04 | ult 15–104; select entry 15–80 |
| `sa8590_heavy_*.csv` | SOA table 994 (SA85-90 heavy) | D-04 | same |
| `sa8590_combined_*.csv` | SOA table 995 (SA85-90 combined) | D-04 | same |
| `wpp2024_za_male.csv`, `wpp2024_za_female.csv` | UN WPP 2024 complete life tables, medium variant, South Africa, 2023 | D-03 | 0–100+ |

Column conventions:

- `*_ultimate.csv`: `age, q_x`.
- `*_select.csv`: `entry_age, q_sel_0, q_sel_1[, q_sel_2]`, where `q_sel_d` $= q_{[x]+d}$ for a life selected at age $x$. Once the select period ends (2 years for AM92/AF92, 3 for SA85-90), use $q_{x+d}$ from the ultimate file. This is the entry age × duration layout that spec §4.2.1 asks for, so it drops straight into a 2-D array.
- `wpp2024_za_*.csv`: `age, q_x, m_x, l_x, e_x`. Age 100 is the open interval 100+, so $q_{100} = 1$.

All rates are copied as published (no smoothing, no rounding beyond the source).

## Checks (`python scripts/build_tables.py check`)

AM92 at 4% against *Formulae and Tables*:

| Value | Script | F&T |
|---|---|---|
| $l_{60}/l_{40}$ | 0.942263 | 9287.2164 / 9856.2863 = 0.942263 |
| $\ddot a_{40}$, $A_{40}$ | 20.005, 0.23056 | 20.005, 0.23056 |
| $\ddot a_{50}$, $A_{50}$ | 17.444, 0.32907 | 17.444, 0.32907 |
| $\ddot a_{60}$, $A_{60}$ | 14.134, 0.45640 | 14.134, 0.45640 |
| $\ddot a_{[40]}$ | 20.009 | 20.009 |
| $\ddot a_{[60]}$ | 14.167 | 14.167 |

UN WPP 2024, South Africa 2023, against D-10 (SAMRC): ${}_{45}q_{15}$ = 0.327 (M) and 0.213 (F) against about 32% and 20%; $e_0$ = 62.6 (M) and 69.6 (F).

The F&T figures in the script were typed in from memory of the printed tables, so tick them off against your own copy once. They are also good test cases for `tables.py`.

## Things to know before using these

1. **The SOA select files don't all use the same layout.** AM92 and AF92 rows are by *attained* age ($q_{[x]}$, $q_{[x-1]+1}$, the F&T layout). SA85-90 rows are by *entry* age ($q_{[x]}, q_{[x]+1}, q_{[x]+2}$). The script converts everything to entry age. Evidence: AF92's SOA description says "q[x-t]+t"; for AM92 only the attained reading reproduces $\ddot a_{[40]} = 20.009$; for SA85-90 the attained reading would put select rates above the ultimate rate, which can't be right.
2. **SA85-90 is unisex.** The SOA metadata doesn't give a sex, and the twentythirdfloor post in `sources.md` says no distinction was made between males and females. So in spec §4.2.1 you need the general case with a sex mix $p_x$, not the male-only shortcut $p_x = 0$.
3. **SA85-90 has no select effect below about age 40.** For entry ages under ~40, the "select" rates equal the ultimate rates (light and combined). That's how SOA has the table, not a bug in the script.
4. **SA85-90 heavy looks odd in two places.** (a) Entry ages 51–52: $q_{[x]+1}$ is up to 2% above $q_{x+1}$ (the script prints a warning). (b) The select rows for entry ages 15–20 partly repeat the *combined* table's values. Both are in SOA's copy. If you can get the original ASSA publication, check those rows. Otherwise label it as a known data quirk.
5. **AF92 is freely available** (SOA table 2361), which closes the D-11 question. The ratio $R_x = q^{\text{AF92}}_x / q^{\text{AM92}}_x$ can be built from the two ultimate files for ages 17–120.
6. **The AF92/AM92 ratio is not smooth.** It is about 0.33 at age 20, 0.80 at 40, 0.63 at 60 and 0.55 at 80. If you use it for ratio borrowing, think about whether to smooth it first (your call, it's analysis).
7. **SA85-90 stops at age 104** with $q_{104} \approx 0.57$, not 1. If you need a closed table, close it with $q_{105} = 1$ (an assumption, so log it).

## Rebuilding from source

```bash
python scripts/build_tables.py all   # fetch + build + check
```

`fetch` downloads the SOA XTbML files into `data/raw/soa/` and streams the two WPP files (about 200 MB each, multi-member gzip), keeping only South Africa's rows in `data/raw/wpp/`. The raw files are kept so the build is reproducible offline.

7. **AM92 ultimate ages 17–18 come from *Formulae and Tables*, not SOA** (added 12 Dec 2026). The SOA copy of table 2360 starts the ultimate column at 19, but F&T prints it from 17 (radix $l_{17} = 10{,}000$). Devon typed $q_{17} = 0.000600$ and $q_{18} = 0.000594$ from the printed book; `build_tables.py` adds them (`FT_EXTRA_ULTIMATE`). Check: with them, $10{,}000 \prod_{x=17}^{19}(1-q_x) = 9982.2006 = l_{20}$ as printed.

Note: in this first run the files in `data/raw/soa/` are slimmed copies of the SOA exports (the rate values only, without SOA's descriptive metadata), and the copy of `data/raw/wpp/` holds only the 2023 South Africa rows and the columns the script uses, because it was extracted in the browser with HTTP range requests rather than the full download. Running `fetch` on your machine replaces both with every year from 1950 to 2023 (all columns). The CSVs it builds are the same.

## Population data (`population/`, 12 Dec 2026)

- `gauteng_age_sex_2026.csv`: Gauteng adults 18+ by age group and sex, counts and shares, from Stats SA P0302 (2026 mid-year) Table 10(a). Built by `scripts/build_age_sex_shares.py`. Only 18–19 is derived (2/5 of the published 15–19).
- `gauteng_e0_by_sex.csv`: Gauteng life expectancy at birth by sex for five-year periods 2001–2006 to 2021–2026 (Stats SA P0302 2026, Figures 11 and 12), plus national 2026 annual values. Values come from the charts' data labels, not a table. `mortality.py` calibrates the province multiplier on a Gauteng 2026 estimate, `loaders.mortality.load_gauteng_e0_2026`: national 2026 + (Gauteng 2021–2026 average − mean of national 2022–2026) = 67.1 male, 72.2 female (the 2021–2026 row itself is 66.1 and 71.4, and includes the 2021 COVID dip). These are Stats SA's basis, about 3 years above WPP 2024 for men, so M_prov moves the WPP table to Stats SA's level as well as to Gauteng's; the 2025 edition printed 65.3 and 71.2 for the same period, so treat them as good to about ±1 year.
