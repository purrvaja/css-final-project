# Name cleaning and WGND setup

14 Dec 2026 · code: `src/analysis/names.py`, `src/ingest/wgnd.py`, `src/analysis/predict_wgnd.py` · data: `data/processed/project.duckdb` (tables `names`, `wgnd_country`, `wgnd_global`)

## Name cleaning

Input: the OpenAlex `display_name` of each Wikidata person's matched profile (800,383 people). The rules are in the `names.py` docstring and are tested by `names.py selftest` (27 examples). In short:
- titles, degrees and bracketed text are dropped
- "Last, First" is reordered
- the surname is the **last token**
- the given name is the first token that is not an initial
- surname particles (de, del, van …) are never taken as given names

| Step (binary Wikidata gender only) | People |
|---|---|
| female/male in Wikidata, matched in OpenAlex | 799,810 |
| … with an institution country | 795,546 |
| … with a usable given name (status `ok`) | 771,166 (96.9%) |
| … of which the given name is in Latin script | 769,623 |

**Unique given names: 50,254. Unique given name × country pairs: 123,255.** These set the cost of the genderize.io and LLM runs.

### Findings worth citing

- **Unusable names differ by gender.** Initials-only names make up 2.2% of women (6,623 of 296,315) but 3.6% of men (17,963 of 503,495). Any tool that drops unclassifiable names therefore overstates women's share slightly, before it makes a single prediction error. This is relevant to RQ3's "drop unknowns" rule.
- **Initials-only names are concentrated in Russia and Ukraine (21.7% each).** They come from the Cyrillic "А. В. Фамилия" convention. Next are Italy, France and the Netherlands at about 4.5%, and India at 4.3%, where names like "K Pushpalatha" (initial plus given name) are classified as initials-only under the surname-last rule.
- **Non-Latin scripts are rare in OpenAlex display names.** 1,419 given names are in Cyrillic, 126 in Greek, 14 in Han and 13 in Arabic. OpenAlex shows almost all names romanised, so script is not the main problem for East Asian names; romanisation loses the information.
- **Assumption: given name first.** OpenAlex shows Chinese, Korean and Hungarian names given-name-first in the samples checked. Names in surname-first order will be wrong without any warning; WGND, for example, lists `nguyen` as male in VN. This is a limitation for the paper.

## WGND 2.0

Source: Raffo, J. (2021). *WGND 2.0*. Harvard Dataverse, https://doi.org/10.7910/DVN/MSEGSJ (version 1, released 2023-03-21). Downloaded on 14 Dec 2026, 2 files, 137 MB.

- `wgnd_2_0_name-gender-code.csv`: name × ISO2 country → F/M/? with weights that sum to 1 per name × country. It has 4.65M name × country pairs across 195 countries. Names are lowercase, keep their accents, and include compounds such as `mohammad reza` and `jae-wook`.
- `wgnd_2_0_name-gender_nocode.csv`: 3.49M names, each with **one** gender worldwide. Names that are ambiguous across countries (`andrea`: F in DE, M in IT) are absent from it.

**The country lists are very uneven.** 183 of 196 countries have fewer than 5,000 names:

| Country | WGND names |
|---|---|
| Ethiopia (ET) | 3 |
| Singapore (SG) | 8 |
| Mexico (MX) | 40 |
| Vietnam (VN) | 326 |
| Brazil (BR) | 448 |
| Germany (DE) | 5,553 |
| US | 97,498 |
| China (CN) | 964,437 |
| India (IN) | 2.89M |

Hong Kong is missing entirely. CN entries are mostly in Han script, so they rarely match OpenAlex's romanised names.

### Conditions in `predictions` (tool `wgnd2`)

| Condition | What WGND sees |
|---|---|
| `name` | given name → global list (ambiguous names come out unknown) |
| `name_country` | given name × institution country, strict |
| `name_country_fallback` | country entry if it has a gender, else the global list. **Main WGND condition** |

Lookup order: compound given name → given name → hyphen variants → ASCII versions of each.

### Coverage from the dry run (share of people labelled female or male)

The dry run measured only coverage, not accuracy:
- With the fallback, coverage is 96–98% for Western Europe, the US, Canada and Australia.
- It is lowest for Indonesia (60%), Korea (61%), China (61%), Russia (71%), Ukraine (76%) and India (78%).
- Strict name × country coverage falls below 25% for every Latin American country, Hong Kong, Singapore, Indonesia, Korea and China.

That is a property of the dictionary, not of the names.

## Next

- Run `predict_wgnd.py run`, which writes the rows to `predictions`, then compute the first RQ1 table: error and unknown rates by country × true gender.
- Possible later sensitivity check: WGND's language-family file (`wgnd_2_0_name-gender-langcode.csv`, 372 MB) as an intermediate fallback.
- Possible later sensitivity check: use OpenAlex `display_name_alternatives` to recover full given names for people whose display name is initials-only.
