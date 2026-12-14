# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Final project for a university Computational Social Science course. It's at an early stage: the folder layout exists, but `src/`, `notebooks/`, `docs/` and `notes/` are still empty. Python 3.11, with Jupyter, pandas/numpy, requests/httpx and BeautifulSoup for collecting data.

## Environment
• We are on Windows. Always execute Python and pip using .venv\Scripts\python.exe and .venv\Scripts\pip.exe. Update requirements.txt whenever adding a new package.

The virtualenv is at `.venv/` (Windows layout).

```powershell
.venv\Scripts\Activate.ps1          # PowerShell
pip install -r requirements.txt
```

Only `ipykernel` and the Jupyter server/nbconvert pieces are installed, not the `notebook` or `jupyterlab` front-ends. Notebooks are meant to be run against this venv's kernel, for example from VS Code. To run one headless: `jupyter nbconvert --to notebook --execute --inplace notebooks/<name>.ipynb`.

`requirements.txt` is a full `pip freeze`. After adding a dependency, regenerate it with `pip freeze > requirements.txt` while the venv is active.

No test runner, linter or formatter is configured yet.

• API & Secrets: "Read API keys via python-dotenv from .env. Never hardcode keys or print them to stdout. Document every required variable name in .env.example."
• Data Protection: "Save all raw API responses to data\raw\ with timestamps or caching so we don't exhaust API rate limits during testing. Never read large CSV/JSON files directly into context—write a quick Python snippet to inspect columns and row counts."
Research Traceability: "When summarizing findings, papers, or data anomalies, save clean Markdown notes in notes\ with dates and source links so they can be cited in the final term report."

## Pipeline

The project audits name-based gender inference tools. The plan and the weekly milestones are in `notes/2026-12-08 Project plan.md`.

- `src/ingest/wikidata.py` (`counts` | `fetch`): gets the ground truth, Wikidata people with ORCID + gender. It queries the **QLever** mirror, because query.wikidata.org times out on these global queries. Raw files are cached per day; `--refresh` re-queries. Names are deliberately taken from OpenAlex, not Wikidata.
- `src/ingest/openalex.py` (`plan` | `fetch`): gets the OpenAlex author profiles for those ORCIDs. **It has a paid budget:** a free key allows about $1 a day, and each request costs $0.0001. It sends 80 ORCIDs per request, stops by itself when the daily budget runs low, and on rerun skips the batches it already saved. Always run `plan` or `fetch --max-requests N` before a large run. One ORCID can match several "splinter" profiles.
- `src/db.py` (`build` | `status`): loads the raw files into `data/processed/project.duckdb` and prints the match rate and per-country counts. The `person_profile` view picks one profile per person: the matched profile with the most works.
- `notebooks/access_explore_data.ipynb`: notebook for browsing the DuckDB database: tables, funnel, distributions, charts, and the `show_person()` / `find_name()` lookups. It opens the database read-only. Close it with the last cell before running `src/db.py build`, because Windows locks the file.
- `src/analysis/names.py` (`selftest` | `build` | `status`): cleans OpenAlex display names into table `names` (given name, compound given2, status ok/initials_only/single_token, script). The surname is assumed to be the last token. Run `selftest` after changing any rule.
- `src/ingest/wgnd.py` downloads WGND 2.0 from Harvard Dataverse. `src/analysis/predict_wgnd.py` (`load` | `run [--dry-run]`) writes tool `wgnd2` rows to the shared `predictions` table: one row per person × condition, with pred_gender NULL = unknown. The main condition is `name_country_fallback`, because WGND's per-country lists are tiny for most countries.
- Build order: `db.py build` → `names.py build` → `predict_wgnd.py load` → `predict_wgnd.py run`. Rebuilding with `db.py` leaves `names`/`predictions` in place but stale.
- The country variable is the OpenAlex institution country, not Wikidata citizenship (P27), which is missing for 78% of people.

## Layout and conventions

- `src/ingest/`: code that collects or scrapes data and writes it to `data/raw/`.
- `src/analysis/`: code that turns raw data into `data/processed/` and produces results.
- `notebooks/`: exploration and reporting. Put reusable logic in `src/` and import it, rather than repeating it across notebooks.
- `data/raw/` and `data/processed/` are gitignored apart from their `.gitkeep` files. Data never gets committed, so pipelines must be able to rebuild it from source.
- Secrets (API keys etc.) go in `.env`, which is gitignored, and are loaded with `python-dotenv`. When you add a new variable, put its name with no value in `.env.example`.
