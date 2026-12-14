# Project plan: auditing name-based gender inference

8 Dec 2026 · based on the pitch deck and `Term project assessment auditing name-based gender inference.md` (29 Nov)

## Fixed dates

- **1 Feb 2027: final presentation.** It needs real results: at least RQ1 and a first RQ3 estimate.
- **15 Mar 2027: term paper** (15–20 pages).

So there are 7.5 weeks until the presentation, including the holidays. **Results freeze on 25 Jan.** Anything not done by then goes into the paper phase, not the talk.

## Scope decisions (from the assessment, updated)

- **Headline RQ:** RQ3, how much women's share of a country's authors changes with the tool and with the rule for handling "unknown". RQ1 and RQ2 explain the mechanism.
- **Tools:** an LLM run locally through Ollama on the MSI laptop (main tool), genderize.io, WGND 2.0 and the Heiberger SSA-based classifier. A closed API model is a stretch goal for after the presentation.
- **Ground truth:** Wikidata people with ORCID + gender (833,943 available, see `2026-12-08 Wikidata ground-truth feasibility.md`).
- **Country variable:** OpenAlex institution country, *not* Wikidata citizenship (missing for 78% and skewed by bulk imports).
- **Sample:** a stratified **labelled sample** of about 1,500 people per country across 8 countries (about 12k people), not all 834k. That keeps the genderize.io and LLM runs feasible before 1 Feb.
- **Database:** DuckDB, one file at `data/processed/project.duckdb`.

## Milestones

Each milestone has a measurable "done when" condition. Progress numbers go into the log at the bottom.

### Week 2: 8–14 Dec, feasibility

- [x] `src/ingest/wikidata.py`: per-country counts and the person-level pull (**833,943 people**)
- [x] Feasibility note with the per-country table
- [ ] Apply for genderize.io academic access. *Done when:* email sent.
- [ ] Check the laptop's GPU and VRAM (`nvidia-smi`), install Ollama, and pull a 7–9B instruct model. *Done when:* one test prompt returns JSON.
- [ ] Read Lockhart et al. 2023, Santamaría & Mihaljević 2018, Heiberger 2022, plus 2024–26 papers on LLM gender inference. *Done when:* `notes/` has a table of the metrics each paper uses.

### Week 3: 15–21 Dec, pipeline

- [x] `src/ingest/openalex.py`: author records for the Wikidata ORCIDs (display name, last known institution country, works count), batched 80 ORCIDs per request, raw responses cached. Check OpenAlex's current API-key and rate-limit rules first. *Done when:* the match rate Wikidata→OpenAlex is known.
- [x] Load Wikidata and OpenAlex into DuckDB (`src/db.py`; the `names` and `predictions` tables come with the name cleaning and the tools).
- [ ] **Choose the 8 countries** by OpenAlex institution country. Aim for at least 1,500 matched people per country and coverage of each region (Western Europe/US, East Asia, South Asia, Southeast Asia, Middle East, Africa, Latin America). *Done when:* the selection rule and counts are written in `notes/`.

### Weeks 4–5: 22 Dec–4 Jan, names and first tools (holidays, lighter)

- [x] Name cleaning: extract first names; flag initials-only and hyphenated names. *Done when:* a table shows how many people are lost at each step. (`src/analysis/names.py`; 771,166 usable, see `2026-12-14 Name cleaning and WGND setup.md`)
- [ ] Draw the stratified labelled sample and list its unique first names and unique name+country pairs.
- [ ] Download WGND 2.0 and run the lookup. *Done when:* the WGND predictions are in `predictions`. (Downloaded and loaded; lookup ready and dry-run checked: `src/analysis/predict_wgnd.py run`.)
- [ ] Start genderize.io on the unique names. *Done when:* names done / total is logged daily.
- [ ] LLM pilot: 200 names × 3 input conditions (first name / first name + country / full name) × 2–3 prompt wordings. *Done when:* the protocol is frozen in `notes/` (model tag, prompt, temperature 0, batch size).

### Week 6: 5–11 Jan, all tools

- [ ] Heiberger model: reproduce one of its published numbers, then apply it to the sample.
- [ ] Full local LLM run on the sample (all 3 conditions).
- [ ] Stability rerun: 500 names × 3 runs. *Done when:* `predictions` has every tool × name × condition and the share of answers that change is reported.

### Week 7: 12–18 Jan, RQ1 + RQ3 (presentation core)

- [ ] **RQ1:** misclassification rate and unknown rate per tool × country, with bootstrap 95% confidence intervals, plus accuracy-vs-coverage curves over thresholds.
- [ ] **RQ3 (first version):** pull an unlabelled OpenAlex sample (one field, one year, the 8 countries). Compute women's share per country under each tool × {drop unknowns, count unknowns}, and how much the country ranking changes.

### Week 8: 19–25 Jan, RQ2 + freeze

- [ ] **RQ2:** a logistic regression of wrong-or-unknown on true gender × country, tool and name frequency.
- [ ] Finished figures for RQ1, RQ2 and RQ3. **Results freeze on 25 Jan.**

### Week 9: 26 Jan–1 Feb, presentation

- [ ] Slides, reusing the pitch structure and applying the fixes listed in the assessment (citations, the "not reproducible" wording, typos).
- [ ] **1 Feb: present.**

### 2 Feb–15 Mar: paper

- [ ] Use the presentation feedback. Stretch goals: a second (closed) LLM, a full RQ3 sample, and correcting the estimates using the measured error rates.
- [ ] Draft in this order: methods and data (by 15 Feb), results (by 25 Feb), motivation and discussion (by 5 Mar).
- [ ] The repo runs from a fresh clone and the README documents every step. Submit by 15 Mar.

## Open decisions

- Which local model to use. Pick it after checking VRAM; record the exact Ollama tag and date for every run.
- Whether trans woman and trans man map to female and male in scoring (recommended: yes, stated in the methods).
- How to handle the Wikidata entries with undisclosed, non-binary or other gender values (373 people). Report them and exclude them from binary scoring.

## Progress log

Add one row per week, using the counts the pipeline prints.

| Date | Wikidata people (ORCID+gender) | Matched in OpenAlex | Countries ≥ 1,500 | Labelled sample | Unique first names | Predictions rows (tool×name×condition) | genderize names done |
|---|---|---|---|---|---|---|---|
| 2026-12-08 | 833,943 | – | – | – | – | 0 | 0 |
| 2026-12-11 | 833,943 | 797,272 ORCIDs (95.9%); 796,115 people with a country | 45 | – | – | 0 | 0 |
| 2026-12-14 | 833,943 | 797,272 ORCIDs (95.9%); 771,166 with a usable given name + country | 45 | – | 50,254 (123,255 name×country) | 0 | 0 |
