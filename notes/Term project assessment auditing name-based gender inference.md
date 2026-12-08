# Term project assessment: auditing name-based gender inference

Nov 29, 2026 · @Purrvaja

## Verdict

This is a strong topic for this module, and feasible in one semester if you cut the scope by about half. It sits squarely in the instructors' own area (data quality, measurement, algorithmic fairness), builds directly on a paper from the reading list (Heiberger 2022), and uses exactly the skills the course teaches: APIs, joining sources in a database, ML, and a critical discussion of data quality.

The main risks are not the topic but the plan: too many tools and data sources for a 15–20 page paper, a ground truth (Wikidata) that is itself a biased sample, and RQ1/RQ2 being largely answered already by prior benchmarks. Make RQ3 (how much downstream statistics move with the tool) the centre of the paper and it becomes both more original and more clearly social science.

Rating at a glance: module fit very high, research question good (could be sharper), feasibility good after trimming, ethics manageable with a few explicit choices.

## Alignment with the module

The project meets every stated exam requirement and touches most of the course pipeline. The one gap is that it uses no text mining, which is fine since the requirement is "methods introduced in class", not all of them.

| What the module asks for (intro slides) | How the pitch covers it | Strength |
| --- | --- | --- |
| Own project using web data on a social science problem | Gender gaps in science measured with web-sourced names (OpenAlex, Wikidata, genderize.io) | Strong |
| "Non-standard" data | Name-to-gender APIs, Wikidata SPARQL, OpenAlex authors | Strong |
| Collecting data via APIs and scraping | genderize.io API, Wikidata SPARQL, OpenAlex REST | Strong |
| Setting up a database (SQL) | Joining Wikidata and OpenAlex on ORCID is a natural SQL use case | Strong, say so explicitly |
| (Un)supervised and interpretable ML | Logistic-regression classifier following Heiberger; could model *who* gets misclassified | Medium, can be made strong |
| Critical perspective on data quality | The whole project is a data quality audit | Very strong |
| Non-probability samples (lecture 8 Dec) | Wikidata and OpenAlex are non-probability samples of people | Not used yet, easy win |
| git and GitHub repository | Not mentioned in the pitch | Add a line |
| Term paper: motivation, data, methods, results, critical discussion, 15–20 pages | Structure fits naturally | Strong |

On the reading list, Heiberger (2022) is your direct starting point. Hargittai (2020) on omitted voices, Wagner et al. (2021) on measuring algorithmically infused societies, and Törnberg and Törnberg (2018) on the limits of computation are good framing citations for the motivation and discussion. The instructor's listed areas include algorithmic fairness and measurement, so expect the topic to be well received but also read critically on exactly those points.

## Research questions

The framing ("does it work for everyone, and does it matter?") is clear and well motivated, but the three RQs carry very different value.

- **RQ1 (accuracy and coverage by region)** is well established. Benchmarks such as Santamaría and Mihaljević (2018, PeerJ Computer Science) and Lockhart, King and Munsch (2023) already show worse performance on Asian and other non-Western names. Replicating it is useful as a validation step, not as a finding.
- **RQ2 (gender asymmetry × region)** is more interesting, and the interaction is less documented. It is still close to what Lockhart et al. report, so position it as "extending to more tools and a reproducible pipeline".
- **RQ3 (how much statistics shift with the tool)** is the real contribution. It turns a tool benchmark into a social science question: are published conclusions about gender gaps an artefact of measurement? Make this the headline RQ.

Three things to sharpen:

1. **Define "region a name comes from".** Citizenship (P27) or institution country is not the origin of a name; a Vietnamese-named researcher in Germany is a common case. Say which proxy you use and why.
2. **Make RQ3 concrete.** The speaker note ("find papers that used these tools and replicate") is vague. Concretely: for a set of countries, compute women's share of OpenAlex authors under each tool and each "unknown" handling rule, and report how much the estimates and the country ranking change.
3. **Treat the slide 3 gap claim carefully.** "Not reproducible" is a strong claim about published work. Phrase it as "no open, multi-tool pipeline that traces errors through to downstream estimates", unless you have checked that their materials are unavailable.

## Feasibility

All the data is reachable without special permission, so the project can be done. The risks are scope and the quality of the ground truth.

### Data

- **Ground truth is the weak point.** Wikidata P21 is not self-reported, and people on Wikidata are notable people, mostly Western and mostly men. Your accuracy estimates will describe "notable researchers on Wikidata", not researchers in general. Name this as a non-probability sample and discuss it with the 8 Dec lecture.
- **The Wikidata to ORCID to OpenAlex join will shrink fast.** Many Wikidata researchers lack an ORCID, and the matched set for some regions may be only dozens of people. Run a quick count per country early, before committing to regions.
- **Watch for leakage.** If a reference dataset (for example WGND or genderize's sources) was built partly from Wikipedia or Wikidata, tools will look better than they are on your ground truth. Check the documentation of each source.
- **genderize.io quota.** The free tier is small (on the order of 100 names per day, check the current limit). Query unique first names, not people, which cuts calls dramatically, and ask about their academic access.
- **Redundant sources.** UCI Gender by Name and the R gender package's SSA data both reflect Anglophone birth records, as does Heiberger's model. You do not need all three.

### Methods

- Report two separate rates, not one accuracy number: misclassification among classified names, and the share left "unknown". Standard benchmark metrics (error with and without unknowns, gender bias of errors) exist in the literature; reuse them.
- The p ≥ 0.95 threshold drives the accuracy/coverage trade-off. Show results across thresholds rather than at one cut-off.
- Small regional groups need bootstrapped confidence intervals, which your limitations slide already anticipates.

### Scope

The pitch lists 4 to 5 classifiers, 6 data sources, a replication and 3 RQs. With a 15–20 page paper and other coursework, that is roughly twice what fits. See the suggested cut below.

### Ethics

- Most tools force a binary. Decide how Wikidata entries with non-binary or other values are handled and report how many there are, rather than dropping them silently.
- Wikidata can contain outdated gender or names for trans people. Acknowledge this as a limitation of the ground truth.
- Names plus gender are personal data under GDPR, even when public. In the GitHub repo, publish code and aggregated or per-first-name results, not person-level tables of names and inferred gender.

## Suggestions to strengthen it

1. **Lead with RQ3.** Retitle around downstream impact, for example "How much does the choice of gender-inference tool change what we conclude about women in science?" Keep RQ1 and RQ2 as the mechanism that explains RQ3.
2. **Make the LLM a main tool, with three contrasting baselines (updated after the professor's feedback).** LLM classifier (the main tool under test, ideally one closed and one open-weight model), genderize.io (the most widely used tool), WGND 2.0 (country-aware dictionary) and the Heiberger SSA-based classifier (US-trained, the reading-list replication). Drop UCI and the R gender package as redundant; gender-guesser is optional. Details of the LLM design are in the plan below.
3. **Use two samples on purpose.** A labelled sample (Wikidata linked to OpenAlex via ORCID) to measure error, and a larger unlabelled OpenAlex sample for a few countries or one field to measure how far estimates move between tools. This is the cleanest design for RQ3.
4. **Model the errors.** Fit a logistic regression (or a tree model with the interpretable-ML tools from class) of "misclassified or unknown" on name region, true gender and name frequency. That answers RQ2 directly and puts the ML lectures to use.
5. **Treat "unknown" handling as an analysis choice.** Compare dropping unknowns versus counting them, since dropping is what silently removes women with non-Western names from the denominator.
6. **Optional stretch:** correct a country estimate using the error rates you measured and show how much of the tool disagreement it removes.
7. **Show the pipeline.** Wikidata and OpenAlex into a SQL database, joined on ORCID, with the code on GitHub. The module explicitly grades this.
8. **Pick the \~5 to 8 countries early,** based on how many matched people each has, so the comparison has enough data per group.

The second idea in your notes (LLMs as "silicon survey respondents") is also interesting, but the gender-inference project is the better choice here: the data is easier to get, it builds on the reading list, and the ground truth is clearer.

## Evaluating the LLM tool

Putting the LLM at the centre makes the project more current and more original: the classic tools are well benchmarked, LLM-based inference much less so. It also brings new validity threats, so the design matters more than for the other tools.

- **Treat the prompt as part of the tool.** Fix one main prompt asking for female / male / unknown plus a confidence (0–1), returned as JSON. Allow "unknown" explicitly, otherwise coverage looks artificially perfect.
- **Vary the input, as a mini experiment.** Three conditions: first name only; first name + country; full name. This tests whether context helps for non-Western names.
- **Watch for memorisation.** With a full name of a notable person on Wikidata, the LLM may simply recall that person's gender. That would inflate accuracy on your ground truth but not on ordinary authors. Compare full-name and first-name-only results, and treat first-name-only as the fair comparison with the other tools.
- **Use two models if budget allows:** one closed API model and one open-weight model you can rerun later. Record the exact model version and date for every call.
- **Measure stability.** Temperature 0, and rerun a sample (for example 500 names, 3 times) to report how often answers change. Test 2–3 prompt wordings on that sample too.
- **Calibrate the confidence.** Check whether the LLM's stated confidence matches its actual accuracy, and apply the same p ≥ 0.95 style threshold you use for the other tools.
- **Keep cost low** by querying unique names (or name + country pairs), not people, and batching several names per request once the single-name pilot shows batching doesn't change answers.

## Step-by-step plan

Start with a data feasibility check, not with the tools. Everything else depends on how many people with a known gender you can match per country. Week numbers count from 1 December and assume a mid-March deadline; adjust if your run's dates differ.

### Phase 1: Set up and check the data (weeks 1–2)

1. **Create the GitHub repo now** with folders for `data/raw`, `data/processed`, `src`, `notebooks` and `paper`, plus a `.gitignore` that keeps raw person-level data out of the repo. Commit from day one; the module grades this.
2. **Read the core papers:** Lockhart, King and Munsch (2023), Santamaría and Mihaljević (2018), Heiberger (2022), and search for 2024–26 papers that evaluate LLMs for name-gender inference. Note the metrics they use so you can reuse them.
3. **Run one Wikidata SPARQL query** for humans with an ORCID (P496), a gender (P21) and a citizenship (P27), ideally with a researcher-type occupation. Count results per country and per gender value.
4. **Choose 6–8 countries** spanning regions (for example Germany, US, China, India, Vietnam, Nigeria, Brazil, Iran) where you have enough matched people, at least a few hundred each if possible. Write down the rule you used.

### Phase 2: Build the pipeline (weeks 2–4)

5. **Pull OpenAlex author records** for those ORCIDs (name, institution country, works count).
6. **Load everything into a SQL database** (SQLite or DuckDB): a `people` table, a `names` table, and one `predictions` table with columns tool, model, condition, name, prediction, confidence, date. Join Wikidata and OpenAlex on ORCID.
7. **Clean the names:** extract first names, flag initials-only and hyphenated names, and build the list of unique first names (and name + country pairs). Log how many people you lose at each step.

### Phase 3: Run the tools (weeks 4–7)

8. **Baselines first, as they are quick:** WGND lookup, genderize.io (with and without country), and the Heiberger model. Reproduce one result from Heiberger's own data before applying it to yours, as a sanity check.
9. **LLM pilot:** 200 names, all three input conditions, 2–3 prompt wordings. Fix the protocol based on the pilot and write it down before the full run.
10. **LLM full run** on all unique names, plus the stability rerun on a sample.
11. **Use the mid-term presentation or project check-in** to show the pipeline and the pilot results and get feedback on the design.

### Phase 4: Analyse (weeks 7–10)

12. **RQ1:** misclassification and unknown rates per tool × region, with bootstrapped confidence intervals, and accuracy-versus-coverage curves across thresholds.
13. **RQ2:** a logistic regression of "wrong or unknown" on true gender × region, tool and name frequency.
14. **RQ3:** take a larger, unlabelled OpenAlex sample (for example all authors in one field and year in your chosen countries), compute women's share per country under each tool and each unknown-handling rule, and show how much estimates and country rankings move.

### Phase 5: Write up (weeks 10–15)

15. **Draft the methods and data sections first,** while the pipeline is fresh, then results, then motivation and discussion.
16. **Discussion:** Wikidata as a non-probability ground truth, the binary assumption, LLM memorisation, and what researchers should do in practice.
17. **Final checks:** the repo runs end to end from a fresh clone, the README explains the steps, and the final presentation reuses the paper's figures.

The first concrete step this week is step 3. If the counts per country are low, you will want to know before building anything else.

## Small fixes to the pitch deck

| Slide | Fix |
| --- | --- |
| 2 | Cite the source of "3.5 times more likely" on the slide. The speaker note figures (up to 44% Chinese, 88% Vietnamese women) are striking; put them on the slide with a citation. |
| 3 | Soften "Not reproducible" (see Research questions). |
| 4 | Add a one-line "how" for RQ3 in place of the speaker note. |
| 5 | Remove the stray "8" in the corner. |
| 6 | Add a row for the SQL database and GitHub repo. |
| 7 | Fix "Genederize" typo; add the sample-selection bias of Wikidata as a limitation. |
| 8 | Add a title such as "Anticipated questions" and fix the small heading on the bottom-left card. |

Note: the course dates in the intro slides are from the 2025/26 run (submission 15 March, 15–20 pages). Check whether your run has the same deadline.
