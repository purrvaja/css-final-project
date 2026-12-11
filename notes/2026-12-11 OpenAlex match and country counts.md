# OpenAlex match and country counts

11 Dec 2026 · produced by `src/ingest/openalex.py fetch` (10–11 Dec) and `src/db.py build` / `status`

Source: OpenAlex API (https://api.openalex.org/authors), author profiles for the ORCIDs of Wikidata people with a gender (see `2026-12-08 Wikidata ground-truth feasibility.md`). The fetch is complete: all 10,394 batches, fetched 10–11 Dec 2026 over two daily budgets, about 10,400 requests and about $1.04 in total. Raw files are in `data/raw/openalex/authors_20261208/`, which is not in git. Table: `data/processed/openalex_counts_by_country.csv`.

## Funnel

| Step | Count |
|---|---|
| Wikidata people (ORCID + gender) | 833,943 |
| Valid ORCIDs queried in OpenAlex | 831,497 |
| ... matched to at least 1 OpenAlex profile | 797,272 (**95.9%**) |
| ... matched to more than 1 profile ("splinters") | 50,662 (6.4% of matched) |
| OpenAlex profiles fetched | 863,978 |
| Wikidata people with a matched profile | 800,383 |
| ... with a last-known institution country | **796,115** (99.5%) |

The institution country is the last-known institution of the person's profile with the most works.

## Country coverage

- 211 countries in total, and **45 with at least 1,500 people**. By comparison, only 49 citizenship values reached the much lower bar of 300 people in Wikidata.
- The citizenship skew is gone. The US (158,305) is now first, then Germany (74,737) and the UK (60,686). Turkey falls from 1st to 10th (22,210). This supports the bulk-import explanation for the citizenship counts.

Candidates by region, with total people and women's share (female / (female + male)):

| Region | Country (n, share female) |
|---|---|
| Anglophone / W. Europe | US (158,305, 0.34), DE (74,737, 0.31), GB (60,686, 0.37) |
| E. Europe | PL (34,854, 0.48), RU (11,159, 0.44) |
| Latin America | BR (21,875, 0.43), MX (6,316, 0.32), PE (5,231, 0.53) |
| E. Asia | CN (7,510, 0.23), JP (7,424, **0.11**), KR (3,645, 0.27) |
| S. Asia | IN (4,375, 0.27), PK (1,432, 0.16) |
| SE Asia | ID (2,381, 0.45), MY (1,030, 0.33), TH (551, 0.35), VN (291, 0.19) |
| Middle East / N. Africa | TR (22,210, 0.41), IR (2,934, 0.38), EG (1,075, 0.41) |
| Sub-Saharan Africa | ZA (4,177, 0.41), NG (1,350, 0.25), KE (751, 0.28) |

Still thin: **Vietnam 291 (54 women)**, Sri Lanka 91 (30 women), Bangladesh 523, Ethiopia 261.

## Implications

1. Eight countries with at least 1,500 people each can cover every region. The exceptions are Southeast Asia beyond Indonesia and Sub-Saharan Africa beyond South Africa: Nigeria (1,350) and Pakistan (1,432) are just under the bar.
2. Vietnam can't support a per-country estimate with confidence intervals (54 women). There are three options: (a) a pooled "Southeast Asia" group (ID + MY + TH + VN + PH, about 4,600 people); (b) define groups by **name origin** rather than institution country, so that Vietnamese-named researchers working abroad count too; (c) drop Vietnam and say so. Option (b) fits the research question best, but it needs a name-origin classifier, which adds a tool. Decide before drawing the sample.
3. Women's share in this ground truth varies widely (JP 0.11 to PT 0.54). It's a non-probability sample, so these are not population estimates. They do set the base rates the tools will be scored against.
4. Data note: Namibia's ISO code is `NA`, which pandas reads as missing by default. Use `keep_default_na=False` when reading these CSVs.
