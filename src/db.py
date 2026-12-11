"""Build the project DuckDB database from the raw Wikidata and OpenAlex files, and report status.

    .venv\\Scripts\\python.exe src\\db.py build     # (re)create data/processed/project.duckdb
    .venv\\Scripts\\python.exe src\\db.py status    # funnel and per-country counts

Can be run while the OpenAlex fetch is incomplete; it uses whatever batches exist.

Tables
    wikidata_people          person, orcid, gender, country (citizenship, often null)
    openalex_authors         one row per OpenAlex author profile
    openalex_author_orcids   author_id <-> every ORCID observed on that profile
    openalex_affiliations    author_id, institution, country_code, year
    openalex_queried_orcids  every ORCID sent to OpenAlex so far (to measure the match rate)

Views
    person_profile   per Wikidata person: the matched OpenAlex profile with the most works
                     (profiles sharing an ORCID are usually splinters of the same person)
    person_country   person, gender group, OpenAlex last-known institution country
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent / "ingest"))
from wikidata import FEMALE, MALE, read_person_tsv  # noqa: E402
from openalex import OPENALEX_RAW, latest_wikidata_tsv  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "processed" / "project.duckdb"
PROCESSED = ROOT / "data" / "processed"


def build() -> None:
    tsv = latest_wikidata_tsv()
    date = tsv.stem.rsplit("_", 1)[-1]
    oa_dir = OPENALEX_RAW / f"authors_{date}"
    batches = sorted(oa_dir.glob("batch_*.jsonl.gz"))
    if not batches:
        sys.exit(f"No OpenAlex batches in {oa_dir.relative_to(ROOT)}. Run src/ingest/openalex.py fetch first.")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    people = read_person_tsv(tsv)
    people["orcid"] = people["orcid"].str.upper()
    con.register("people_df", people)
    con.execute("CREATE OR REPLACE TABLE wikidata_people AS SELECT * FROM people_df")
    con.unregister("people_df")

    glob = (oa_dir / "batch_*.jsonl.gz").as_posix()
    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW raw_authors AS
        SELECT * FROM read_json('{glob}', format='newline_delimited', union_by_name=true)
    """)
    con.execute("""
        CREATE OR REPLACE TABLE openalex_authors AS
        SELECT DISTINCT ON (author_id) * FROM (
            SELECT
                replace(id, 'https://openalex.org/', '') AS author_id,
                upper(replace(orcid, 'https://orcid.org/', '')) AS orcid,
                display_name,
                full_name,
                display_name_alternatives,
                works_count,
                cited_by_count,
                is_claimed,
                created_date,
                last_known_institutions[1].country_code AS last_known_country,
                last_known_institutions[1].display_name AS last_known_institution,
                len(last_known_institutions) AS n_last_known
            FROM raw_authors
        )
    """)
    con.execute("""
        CREATE OR REPLACE TABLE openalex_author_orcids AS
        SELECT DISTINCT
            replace(id, 'https://openalex.org/', '') AS author_id,
            upper(replace(o, 'https://orcid.org/', '')) AS orcid
        FROM raw_authors, unnest(observed_orcids) AS t(o)
    """)
    con.execute("""
        CREATE OR REPLACE TABLE openalex_affiliations AS
        SELECT DISTINCT
            replace(id, 'https://openalex.org/', '') AS author_id,
            replace(aff.institution.id, 'https://openalex.org/', '') AS institution_id,
            aff.institution.display_name AS institution,
            aff.institution.country_code AS country_code,
            y AS year
        FROM raw_authors, unnest(affiliations) AS t(aff), unnest(aff.years) AS u(y)
    """)

    # Bulk-load the queried ORCIDs straight from the .orcids.txt files (one per line).
    # (Row-by-row executemany took >10 min for ~800k ORCIDs.)
    orcid_glob = (oa_dir / "batch_*.orcids.txt").as_posix()
    con.execute(f"""
        CREATE OR REPLACE TABLE openalex_queried_orcids AS
        SELECT DISTINCT trim(column0) AS orcid
        FROM read_csv('{orcid_glob}', header=false, columns={{'column0': 'VARCHAR'}}, delim='\\t')
        WHERE trim(column0) <> ''
    """)

    con.execute(f"""
        CREATE OR REPLACE VIEW person_profile AS
        SELECT DISTINCT ON (p.person)
            p.person, a.author_id, a.display_name, a.works_count, a.last_known_country
        FROM (SELECT DISTINCT person, orcid FROM wikidata_people) p
        JOIN openalex_author_orcids ao USING (orcid)
        JOIN openalex_authors a USING (author_id)
        ORDER BY p.person, a.works_count DESC, a.author_id
    """)
    con.execute(f"""
        CREATE OR REPLACE VIEW person_country AS
        SELECT
            pp.person,
            CASE
                WHEN count(DISTINCT g.gender) > 1 THEN 'multiple'
                WHEN any_value(g.gender) = '{FEMALE}' THEN 'female'
                WHEN any_value(g.gender) = '{MALE}' THEN 'male'
                ELSE 'other'
            END AS gender_group,
            any_value(pp.last_known_country) AS country
        FROM person_profile pp
        JOIN wikidata_people g USING (person)
        GROUP BY pp.person
    """)
    con.close()
    print(f"Built {DB_PATH.relative_to(ROOT)} from {len(batches):,} OpenAlex batches.")


def status(min_n: int, top: int) -> None:
    if not DB_PATH.exists():
        sys.exit("No database yet. Run: src/db.py build")
    con = duckdb.connect(str(DB_PATH), read_only=True)
    q = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731

    wd_people = q("SELECT count(DISTINCT person) FROM wikidata_people")
    queried = q("SELECT count(DISTINCT orcid) FROM openalex_queried_orcids")
    matched = q("""SELECT count(DISTINCT orcid) FROM openalex_queried_orcids
                   WHERE orcid IN (SELECT orcid FROM openalex_author_orcids)""")
    profiles = q("SELECT count(*) FROM openalex_authors")
    multi = q("""SELECT count(*) FROM (SELECT orcid FROM openalex_author_orcids
                 WHERE orcid IN (SELECT orcid FROM openalex_queried_orcids)
                 GROUP BY orcid HAVING count(*) > 1)""")
    persons = q("SELECT count(*) FROM person_country")
    with_country = q("SELECT count(*) FROM person_country WHERE country IS NOT NULL")

    print("Funnel")
    print(f"  Wikidata people (ORCID + gender):       {wd_people:>9,}")
    print(f"  ORCIDs queried in OpenAlex so far:      {queried:>9,}")
    print(f"  ... matched to >= 1 OpenAlex profile:   {matched:>9,}  ({matched / max(queried, 1):.1%})")
    print(f"  ... matched to > 1 profile (splinters): {multi:>9,}")
    print(f"  OpenAlex profiles fetched:              {profiles:>9,}")
    print(f"  Wikidata people with a matched profile: {persons:>9,}")
    print(f"  ... with a last-known country:          {with_country:>9,}  ({with_country / max(persons, 1):.1%})")

    by_country = con.execute("""
        SELECT country,
               count(*) FILTER (gender_group = 'female') AS female,
               count(*) FILTER (gender_group = 'male') AS male,
               count(*) FILTER (gender_group NOT IN ('female', 'male')) AS other,
               count(*) AS total,
               round(count(*) FILTER (gender_group = 'female')
                     / nullif(count(*) FILTER (gender_group IN ('female', 'male')), 0), 3) AS share_female
        FROM person_country
        WHERE country IS NOT NULL
        GROUP BY country
        ORDER BY total DESC
    """).df()
    out = PROCESSED / "openalex_counts_by_country.csv"
    by_country.to_csv(out, index=False)
    print(f"\nCountries (OpenAlex last-known institution) with >= {min_n} people: "
          f"{(by_country['total'] >= min_n).sum()} of {len(by_country)}")
    if top:
        print(by_country.head(top).to_string(index=False))
    print(f"\nWrote {out.relative_to(ROOT)}")
    con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="(re)create the DuckDB database from raw files")
    s = sub.add_parser("status", help="print funnel and per-country counts")
    s.add_argument("--min-n", type=int, default=1500, help="threshold for 'enough people' per country")
    s.add_argument("--top", type=int, default=30, help="country rows to print")
    args = parser.parse_args()
    if args.cmd == "build":
        build()
    else:
        status(args.min_n, args.top)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
