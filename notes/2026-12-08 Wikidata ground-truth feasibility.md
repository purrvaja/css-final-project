# Wikidata ground-truth feasibility

8 Dec 2026 · produced by `src/ingest/wikidata.py` (`counts` and `fetch`)

Source: Wikidata, queried via the QLever mirror (https://qlever.cs.uni-freiburg.de/api/wikidata) on 8 Dec 2026. Raw responses with the exact queries: `data/raw/wikidata/*_20261208.*` (not in git). Aggregated table: `data/processed/wikidata_counts_by_country.csv`.

## Headline numbers

| Quantity | Count |
|---|---|
| People with ORCID iD (P496) and gender (P21) | **833,943** |
| ... of which female (Q6581072) / male (Q6581097) | 309,757 / 524,003 (37.1% female) |
| ... with any other gender value | 373 (see below) |
| ... with a citizenship (P27) | 185,786 (**22%**) |
| People with more than one gender value | 253 |
| People with more than one ORCID | 2,411 |

## Implications for the design

1. **Do not use citizenship (P27) as the region variable.** It's missing for 78% of people, and the countries where it is present are badly skewed (next point). Use the **OpenAlex institution country** of each matched ORCID as the primary country variable, and citizenship only as a robustness check on the subset that has it. This also answers the assessment's point that citizenship is not a name's origin.
2. **Citizenship coverage looks like the result of bulk imports.** Turkey (28,187), Poland (20,034) and Peru (6,546) are each larger than Germany or the UK, and the top three countries hold 33% of all citizenship-coded people. A likely cause is national researcher registries being imported into Wikidata. That's still a hypothesis to check (for example, the item creation history for a sample). It's also a concrete example of Wikidata being a **non-probability sample** (lecture 8 Dec).
3. **The groups that matter most are thin by citizenship:** Vietnam 116, Sri Lanka 56, Philippines 72, Thailand 140, Egypt 228. Whether they become usable depends on the OpenAlex country counts.
4. **Ground-truth gender values other than female/male are rare but present** (373 people, about 0.04%). They have to be reported, not dropped silently. One decision is still open: whether trans woman and trans man (80 and 20 people) map to female and male for scoring. The ethically defensible choice is yes. Write it down in the methods.

## Gender values other than female/male

undisclosed gender 127 · non-binary 100 · trans woman 80 · *unknown value* 67 · trans man 20 · genderqueer 9 · intersex 5 · cisgender woman 4 · transmasculine 3 · transgender 3 · genderfluid 3 · agender 2 · bigender 2 · cisgender man 2 · transfeminine 2 · intersex man, intersex woman, intersex cis woman, intersex trans woman, demimasc, travesti, two-spirit, pangender: 1 each.

## Candidate countries by citizenship (ORCID + gender + P27)

| Country | Female | Male | Other | Total | Share female |
|---|---|---|---|---|---|
| Turkey | 11,318 | 16,869 | 0 | 28,187 | 0.40 |
| Poland | 9,609 | 10,420 | 5 | 20,034 | 0.48 |
| United States | 4,933 | 10,262 | 65 | 15,260 | 0.33 |
| Germany | 2,979 | 7,745 | 7 | 10,731 | 0.28 |
| Peru | 3,400 | 3,145 | 1 | 6,546 | 0.52 |
| United Kingdom | 1,593 | 3,962 | 18 | 5,573 | 0.29 |
| Brazil | 1,505 | 2,241 | 8 | 3,754 | 0.40 |
| Japan | 309 | 2,609 | 2 | 2,920 | 0.11 |
| South Korea | 792 | 1,760 | 2 | 2,554 | 0.31 |
| China (PRC) | 715 | 1,402 | 2 | 2,119 | 0.34 |
| India | 902 | 1,169 | 1 | 2,072 | 0.44 |
| Indonesia | 947 | 960 | 0 | 1,907 | 0.50 |
| Nigeria | 347 | 1,123 | 2 | 1,472 | 0.24 |
| South Africa | 559 | 744 | 0 | 1,303 | 0.43 |
| Iran | 438 | 753 | 0 | 1,191 | 0.37 |
| Mexico | 437 | 660 | 3 | 1,100 | 0.40 |
| Bangladesh | 188 | 376 | 1 | 565 | 0.33 |
| Pakistan | 180 | 304 | 0 | 484 | 0.37 |
| Kenya | 106 | 178 | 0 | 284 | 0.37 |
| Egypt | 71 | 157 | 0 | 228 | 0.31 |
| Thailand | 59 | 81 | 0 | 140 | 0.42 |
| Vietnam | 21 | 95 | 0 | 116 | 0.18 |
| Sri Lanka | 18 | 38 | 0 | 56 | 0.32 |

49 of 302 citizenship values have at least 300 people. A person with several citizenships is counted in each.

## Method notes

- Endpoint choice: the official Wikidata Query Service (query.wikidata.org) gave a 502 or a 60 s timeout on the global aggregates. QLever answers each in about 2 s. On a check query (US citizens with an ORCID), QLever returned 15,793 and the official service 15,856, a 0.4% gap that comes from snapshot lag.
- "Unknown value" statements (Wikidata *somevalue*) are grouped as `unknown_value`.
- Names are deliberately **not** taken from Wikidata. They come from OpenAlex, because the names authors publish under are what gender tools see in practice.
