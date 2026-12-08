"""Collect the Wikidata ground truth: people with an ORCID iD (P496) and a gender (P21).

Two subcommands:

    counts   Feasibility check. One aggregate query: people with ORCID + gender,
             broken down by citizenship (P27) and gender, plus overall totals.
             Writes data/processed/wikidata_counts_by_country.csv and prints a summary.

    fetch    Person-level pull of every ORCID + gender holder, with citizenship
             where present, as TSV in data/raw/wikidata/. Names are NOT taken
             from Wikidata: they come from OpenAlex later (src/ingest/openalex.py),
             because the names researchers publish under are what gender tools see.

Run from the repo root:

    .venv\\Scripts\\python.exe src\\ingest\\wikidata.py counts
    .venv\\Scripts\\python.exe src\\ingest\\wikidata.py fetch

Endpoint: QLever (University of Freiburg), which mirrors Wikidata and answers
large aggregates in seconds. The official query.wikidata.org times out (60 s)
on the global queries used here. QLever's copy lags Wikidata by days to weeks;
the snapshot date is logged with each raw file.

Caching: raw responses are saved with a date stamp, and a same-day file is
reused instead of re-querying. Pass --refresh to force a new query.

Notes on the data (see notes/ for discussion):
- A person with several citizenships is counted once per country, so
  per-country rows do not sum to the overall total.
- Gender values other than female (Q6581072) and male (Q6581097) are kept and
  reported, never silently dropped.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "wikidata"
PROCESSED_DIR = ROOT / "data" / "processed"

QLEVER = "https://qlever.cs.uni-freiburg.de/api/wikidata"
HEADERS = {"User-Agent": "css-term-project/0.1 (academic research script; python-requests)"}

FEMALE = "Q6581072"
MALE = "Q6581097"

PREFIXES = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

# People with ORCID + gender, by citizenship and gender.
COUNTS_BY_COUNTRY = PREFIXES + """
SELECT ?country ?countryLabel ?gender (COUNT(DISTINCT ?p) AS ?n) WHERE {
  ?p wdt:P496 ?orcid ; wdt:P21 ?gender ; wdt:P27 ?country .
  OPTIONAL { ?country rdfs:label ?countryLabel . FILTER(LANG(?countryLabel) = "en") }
}
GROUP BY ?country ?countryLabel ?gender
"""

# Overall totals by gender, regardless of citizenship, with gender labels.
TOTALS_BY_GENDER = PREFIXES + """
SELECT ?gender ?genderLabel (COUNT(DISTINCT ?p) AS ?n) WHERE {
  ?p wdt:P496 ?orcid ; wdt:P21 ?gender .
  OPTIONAL { ?gender rdfs:label ?genderLabel . FILTER(LANG(?genderLabel) = "en") }
}
GROUP BY ?gender ?genderLabel
ORDER BY DESC(?n)
"""

# How many of those also have a citizenship at all.
TOTAL_WITH_CITIZENSHIP = PREFIXES + """
SELECT (COUNT(DISTINCT ?p) AS ?n) WHERE {
  ?p wdt:P496 ?orcid ; wdt:P21 ?gender ; wdt:P27 ?country .
}
"""

# Person-level rows. One row per (person, orcid, gender, citizenship) combination.
PERSON_LEVEL = PREFIXES + """
SELECT ?person ?orcid ?gender ?country WHERE {
  ?person wdt:P496 ?orcid ; wdt:P21 ?gender .
  OPTIONAL { ?person wdt:P27 ?country }
}
"""


def run_query(query: str, accept: str, retries: int = 4, timeout: int = 600) -> requests.Response:
    """POST a SPARQL query, retrying with backoff on rate limits and server errors."""
    for attempt in range(retries):
        try:
            r = requests.post(
                QLEVER,
                data={"query": query},
                headers={**HEADERS, "Accept": accept},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            wait = 10 * 2**attempt
            print(f"  request failed ({exc.__class__.__name__}), retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
            continue
        if r.status_code == 200:
            return r
        if r.status_code in (429, 500, 502, 503, 504):
            wait = int(r.headers.get("Retry-After", 10 * 2**attempt))
            print(f"  HTTP {r.status_code}, retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
            continue
        r.raise_for_status()
    raise RuntimeError(f"Query failed after {retries} attempts")


def cached_json(name: str, query: str, refresh: bool) -> dict:
    """Return today's cached JSON result for `name`, or run the query and cache it."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{name}_{dt.date.today():%Y%m%d}.json"
    if path.exists() and not refresh:
        print(f"  using cache {path.relative_to(ROOT)}")
        return json.loads(path.read_text(encoding="utf-8"))["response"]
    t = time.time()
    response = run_query(query, "application/sparql-results+json").json()
    print(f"  queried {name} in {time.time() - t:.1f}s")
    record = {
        "fetched_at": dt.datetime.now().isoformat(timespec="seconds"),
        "endpoint": QLEVER,
        "query": query,
        "response": response,
    }
    path.write_text(json.dumps(record), encoding="utf-8")
    return response


# Wikidata "unknown value" statements come back as skolemised IRIs
# (.../.well-known/genid/<hash>) or, on some endpoints, as blank nodes.
UNKNOWN_VALUE = "unknown_value"


def _value(v: dict) -> str:
    if v["type"] == "bnode" or "/.well-known/genid/" in v["value"]:
        return UNKNOWN_VALUE
    if v["type"] == "uri":
        return v["value"].rsplit("/", 1)[-1]
    return v["value"]


def bindings_to_df(response: dict) -> pd.DataFrame:
    return pd.DataFrame([{k: _value(v) for k, v in b.items()} for b in response["results"]["bindings"]])


def cmd_counts(args: argparse.Namespace) -> None:
    print("Totals by gender (ORCID + gender, any citizenship):")
    totals = bindings_to_df(cached_json("totals_by_gender", TOTALS_BY_GENDER, args.refresh))
    totals["n"] = totals["n"].astype(int)
    if "genderLabel" not in totals:
        totals["genderLabel"] = ""
    totals.loc[totals["gender"] == UNKNOWN_VALUE, "genderLabel"] = "(unknown value)"
    totals = (
        totals.groupby(["gender", "genderLabel"], as_index=False, dropna=False)["n"]
        .sum()
        .sort_values("n", ascending=False)
    )
    with_cit = int(
        bindings_to_df(cached_json("total_with_citizenship", TOTAL_WITH_CITIZENSHIP, args.refresh))["n"].iloc[0]
    )

    print("Counts by citizenship x gender:")
    df = bindings_to_df(cached_json("counts_by_country", COUNTS_BY_COUNTRY, args.refresh))
    df["n"] = df["n"].astype(int)
    df["group"] = df["gender"].map({FEMALE: "female", MALE: "male"}).fillna("other")
    if "countryLabel" not in df:
        df["countryLabel"] = ""
    df["countryLabel"] = df["countryLabel"].fillna("")

    table = (
        df.pivot_table(index=["country", "countryLabel"], columns="group", values="n", aggfunc="sum", fill_value=0)
        .reindex(columns=["female", "male", "other"], fill_value=0)
        .reset_index()
    )
    table["total"] = table[["female", "male", "other"]].sum(axis=1)
    table["share_female"] = (table["female"] / (table["female"] + table["male"])).round(3)
    table = table.sort_values("total", ascending=False).reset_index(drop=True)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out = PROCESSED_DIR / "wikidata_counts_by_country.csv"
    table.to_csv(out, index=False)
    totals.to_csv(PROCESSED_DIR / "wikidata_totals_by_gender.csv", index=False)

    n_all = int(totals["n"].sum())  # people with several gender values counted more than once
    print()
    print(f"People with ORCID + gender (sum over gender values): {n_all:,}")
    print(f"  of which with any citizenship (distinct people):   {with_cit:,}")
    print()
    print("Gender values:")
    print(totals.to_string(index=False))
    print()
    print(f"Countries with >= {args.min_n} people: {(table['total'] >= args.min_n).sum()} of {len(table)}")
    print()
    print(table.head(args.top).to_string(index=False))
    print(f"\nWrote {out.relative_to(ROOT)}")


def _clean_tsv_cell(s: str | float) -> str | float:
    """Turn a SPARQL-TSV term into a plain value: <IRI> -> Q-id, "literal"^^type -> literal."""
    if not isinstance(s, str):
        return s
    if s.startswith("<"):
        iri = s[1:-1]
        return UNKNOWN_VALUE if "/.well-known/genid/" in iri else iri.rsplit("/", 1)[-1]
    if s.startswith("_:"):
        return UNKNOWN_VALUE
    if s.startswith('"'):
        return s[1 : s.rfind('"')]
    return s


def read_person_tsv(path: Path) -> pd.DataFrame:
    """Load a raw person-level TSV from `fetch` with clean columns: person, orcid, gender, country."""
    df = pd.read_csv(path, sep="\t", dtype=str, quoting=3, keep_default_na=False, na_values=[""])
    df.columns = [c.lstrip("?") for c in df.columns]
    for col in df.columns:
        df[col] = df[col].map(_clean_tsv_cell)
    return df


def cmd_fetch(args: argparse.Namespace) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"orcid_gender_{dt.date.today():%Y%m%d}.tsv"
    if path.exists() and not args.refresh:
        print(f"Using cache {path.relative_to(ROOT)}")
    else:
        t = time.time()
        r = run_query(PERSON_LEVEL, "text/tab-separated-values")
        path.write_bytes(r.content)
        meta = {"fetched_at": dt.datetime.now().isoformat(timespec="seconds"), "endpoint": QLEVER, "query": PERSON_LEVEL}
        path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        print(f"Fetched in {time.time() - t:.1f}s -> {path.relative_to(ROOT)}")

    # Summarise without printing any person-level rows.
    df = read_person_tsv(path)
    print(f"Rows: {len(df):,}")
    print(f"Distinct people: {df['person'].nunique():,}")
    print(f"Distinct ORCIDs: {df['orcid'].nunique():,}")
    per_person = df.groupby("person").agg(n_gender=("gender", "nunique"), n_orcid=("orcid", "nunique"))
    print(f"People with >1 gender value: {(per_person['n_gender'] > 1).sum():,}")
    print(f"People with >1 ORCID: {(per_person['n_orcid'] > 1).sum():,}")
    print(f"People with a citizenship: {df.dropna(subset=['country'])['person'].nunique():,}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--refresh", action="store_true", help="ignore today's cache and query again")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("counts", help="per-country feasibility counts")
    c.add_argument("--top", type=int, default=40, help="rows to print")
    c.add_argument("--min-n", type=int, default=300, help="threshold for 'enough people' per country")
    c.set_defaults(func=cmd_counts)
    f = sub.add_parser("fetch", help="person-level ORCID + gender pull")
    f.set_defaults(func=cmd_fetch)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
