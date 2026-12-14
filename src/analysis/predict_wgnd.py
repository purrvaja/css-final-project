"""Predict gender from given names with WGND 2.0 (World Gender Name Dictionary).

    .venv\\Scripts\\python.exe src\\analysis\\predict_wgnd.py load              # WGND CSVs -> DuckDB tables
    .venv\\Scripts\\python.exe src\\analysis\\predict_wgnd.py run --dry-run     # coverage only, writes nothing
    .venv\\Scripts\\python.exe src\\analysis\\predict_wgnd.py run               # write rows to `predictions`

Needs: src/ingest/wgnd.py (download) and src/analysis/names.py build (table `names`).
Close notebooks/access_explore_data.ipynb first: load/run write to the database file.

Three conditions, one row per person each (so coverage is measured over everyone):
    name_country  WGND name x country file. p_female = w_F / (w_F + w_M) for the matched entry.
    name          WGND "nocode" file, names with ONE gender worldwide. Names WGND considers
                  ambiguous across countries are absent from that file, so they come out unknown
                  (match_type 'ambiguous_global'); that is WGND's design, not a lookup failure.
    name_country_fallback   name_country if that entry has a gender, else name (match_type
                  prefixed 'global_'). Main WGND condition: the country lists are tiny for most
                  countries (183 of 196 have < 5,000 names; MX 40, BR 448, HK absent).

Lookup chain for each person, first hit wins (match_type records which one):
    given2 (compound, "mohammad reza") > given > hyphen variants of given ("jean-pierre" ->
    "jean pierre", "jeanpierre", "jean") > the same in ASCII ("josé" -> "jose").
    In name_country, an entry whose weight is all "?" (known name, unknown gender) only counts
    if no later candidate has a gender.

Default label (thresholds are applied later in the analysis, from p_female):
    name_country  the largest of w_F, w_M, w_? ; "?" or a tie -> unknown (NULL)
    name          the gender in the nocode file

Table `predictions` (shared by all tools): person, tool, condition, pred_gender ('female' |
'male' | NULL = unknown), p_female, matched_name, match_type, run_at.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from names import to_ascii  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "processed" / "project.duckdb"
WGND_RAW = ROOT / "data" / "raw" / "wgnd"
TOOL = "wgnd2"


def load() -> None:
    code_csv = (WGND_RAW / "wgnd_2_0_name-gender-code.csv").as_posix()
    nocode_csv = (WGND_RAW / "wgnd_2_0_name-gender_nocode.csv").as_posix()
    if not Path(code_csv).exists():
        sys.exit("WGND files missing. Run: src/ingest/wgnd.py")
    con = duckdb.connect(str(DB_PATH))
    con.execute(f"""
        CREATE OR REPLACE TABLE wgnd_country AS
        SELECT name, code AS country,
               coalesce(sum(wgt) FILTER (gender = 'F'), 0) AS w_f,
               coalesce(sum(wgt) FILTER (gender = 'M'), 0) AS w_m,
               coalesce(sum(wgt) FILTER (gender = '?'), 0) AS w_unk
        FROM read_csv('{code_csv}', columns={{'name':'VARCHAR','code':'VARCHAR','gender':'VARCHAR','wgt':'DOUBLE'}},
                      header=true)
        GROUP BY name, code
    """)
    # DuckDB reads the string "NA" (Namibia) as text, not NULL; the count below checks that.
    con.execute(f"""
        CREATE OR REPLACE TABLE wgnd_global AS
        SELECT DISTINCT name, gender
        FROM read_csv('{nocode_csv}', columns={{'name':'VARCHAR','gender':'VARCHAR'}}, header=true)
    """)
    n1, c1 = con.execute("SELECT count(*), count(DISTINCT country) FROM wgnd_country").fetchone()
    n2 = con.execute("SELECT count(*) FROM wgnd_global").fetchone()[0]
    na = con.execute("SELECT count(*) FROM wgnd_country WHERE country = 'NA'").fetchone()[0]
    con.close()
    print(f"wgnd_country: {n1:,} name x country rows, {c1} countries (Namibia 'NA' rows: {na:,})")
    print(f"wgnd_global:  {n2:,} names")


def candidates(given: str, given2: str | None) -> list[tuple[str, str]]:
    """(candidate, match_type) in priority order, without duplicates."""
    base = []
    if given2:
        base.append((given2, "given2"))
    base.append((given, "given"))
    if "-" in given:
        parts = [p for p in given.split("-") if p]
        base += [(" ".join(parts), "hyphen_space"), ("".join(parts), "hyphen_joined"), (parts[0], "hyphen_first")]
    out = base + [(to_ascii(c), f"{t}_ascii") for c, t in base]
    seen, uniq = set(), []
    for c, t in out:
        if c and c not in seen:
            seen.add(c)
            uniq.append((c, t))
    return uniq


def predict(con: duckdb.DuckDBPyConnection) -> None:
    """Create temp table wgnd_pred (person-level, both conditions)."""
    keys = con.execute("SELECT DISTINCT given, given2 FROM names WHERE status = 'ok'").fetchall()
    rows = [(g, g2, c, prio, t) for g, g2 in keys for prio, (c, t) in enumerate(candidates(g, g2))]
    cand = pd.DataFrame(rows, columns=["given", "given2", "cand", "prio", "match_type"])
    con.register("cand_df", cand)
    con.execute("CREATE OR REPLACE TEMP TABLE cand AS SELECT * FROM cand_df")
    con.unregister("cand_df")

    con.execute("""
        CREATE OR REPLACE TEMP TABLE hits_country AS
        SELECT n.person,
               arg_min({'name': c.cand, 'type': c.match_type, 'f': w.w_f, 'm': w.w_m, 'u': w.w_unk},
                       ((w.w_f + w.w_m = 0)::INT, c.prio)) AS hit
        FROM names n
        JOIN cand c ON c.given = n.given AND c.given2 IS NOT DISTINCT FROM n.given2
        JOIN wgnd_country w ON w.name = c.cand AND w.country = n.country
        WHERE n.status = 'ok'
        GROUP BY n.person
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE hits_global AS
        SELECT n.person, arg_min({'name': c.cand, 'type': c.match_type, 'g': w.gender}, c.prio) AS hit
        FROM names n
        JOIN cand c ON c.given = n.given AND c.given2 IS NOT DISTINCT FROM n.given2
        JOIN wgnd_global w ON w.name = c.cand
        WHERE n.status = 'ok'
        GROUP BY n.person
    """)
    # People whose name appears in the country file somewhere: absent from the global file = ambiguous.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE known_any AS
        SELECT DISTINCT n.person
        FROM names n
        JOIN cand c ON c.given = n.given AND c.given2 IS NOT DISTINCT FROM n.given2
        WHERE n.status = 'ok' AND c.cand IN (SELECT name FROM wgnd_country)
    """)
    run_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE wgnd_pred AS
        SELECT n.person, '{TOOL}' AS tool, 'name_country' AS condition,
               CASE WHEN h.hit IS NULL THEN NULL
                    WHEN h.hit.f > h.hit.m AND h.hit.f > h.hit.u THEN 'female'
                    WHEN h.hit.m > h.hit.f AND h.hit.m > h.hit.u THEN 'male' END AS pred_gender,
               CASE WHEN h.hit.f + h.hit.m > 0 THEN h.hit.f / (h.hit.f + h.hit.m) END AS p_female,
               h.hit.name AS matched_name,
               CASE WHEN n.status <> 'ok' THEN 'no_given_name'
                    WHEN n.country IS NULL THEN 'no_country'
                    WHEN h.hit IS NULL THEN 'no_match'
                    WHEN h.hit.f + h.hit.m = 0 THEN 'unknown_gender'
                    ELSE h.hit.type END AS match_type,
               TIMESTAMPTZ '{run_at}' AS run_at
        FROM names n LEFT JOIN hits_country h USING (person)
        UNION ALL
        SELECT n.person, '{TOOL}', 'name',
               CASE h.hit.g WHEN 'F' THEN 'female' WHEN 'M' THEN 'male' END,
               CASE h.hit.g WHEN 'F' THEN 1.0 WHEN 'M' THEN 0.0 END,
               h.hit.name,
               CASE WHEN n.status <> 'ok' THEN 'no_given_name'
                    WHEN h.hit IS NOT NULL THEN h.hit.type
                    WHEN k.person IS NOT NULL THEN 'ambiguous_global'
                    ELSE 'no_match' END,
               TIMESTAMPTZ '{run_at}'
        FROM names n LEFT JOIN hits_global h USING (person) LEFT JOIN known_any k USING (person)
    """)
    # Country lists are tiny for most countries (183 of 196 have < 5,000 names; MX 40, HK none),
    # so the realistic use is: country entry if it has a gender, else the global list.
    con.execute("""
        INSERT INTO wgnd_pred
        SELECT c.person, c.tool, 'name_country_fallback',
               CASE WHEN c.p_female IS NOT NULL THEN c.pred_gender ELSE g.pred_gender END,
               CASE WHEN c.p_female IS NOT NULL THEN c.p_female ELSE g.p_female END,
               CASE WHEN c.p_female IS NOT NULL THEN c.matched_name ELSE g.matched_name END,
               CASE WHEN c.p_female IS NOT NULL THEN c.match_type
                    WHEN g.match_type = 'no_given_name' THEN g.match_type
                    ELSE 'global_' || g.match_type END,
               c.run_at
        FROM wgnd_pred c JOIN wgnd_pred g ON g.person = c.person AND g.condition = 'name'
        WHERE c.condition = 'name_country'
    """)


def report(con: duckdb.DuckDBPyConnection, table: str) -> None:
    """Coverage only (share of people who get a female/male label); no accuracy."""
    print("\nMatch types")
    print(con.execute(f"""
        PIVOT (SELECT condition, match_type FROM {table} WHERE tool = '{TOOL}')
        ON condition USING count(*) ORDER BY match_type
    """).df().to_string(index=False))
    print("\nCoverage (share labelled female/male), binary ground truth, countries >= 1,500 people")
    print(con.execute(f"""
        SELECT n.country, count(*) FILTER (p.condition = 'name') AS n,
               round(avg((p.pred_gender IS NOT NULL)::INT) FILTER (p.condition = 'name'), 3) AS cov_name,
               round(avg((p.pred_gender IS NOT NULL)::INT) FILTER (p.condition = 'name_country'), 3) AS cov_name_country,
               round(avg((p.pred_gender IS NOT NULL)::INT) FILTER (p.condition = 'name_country_fallback'), 3) AS cov_fallback
        FROM {table} p JOIN names n USING (person)
        WHERE p.tool = '{TOOL}' AND n.gender_group IN ('female', 'male') AND n.country IS NOT NULL
        GROUP BY n.country HAVING count(*) FILTER (p.condition = 'name') >= 1500
        ORDER BY cov_fallback
    """).df().to_string(index=False))


def run(dry_run: bool) -> None:
    con = duckdb.connect(str(DB_PATH), read_only=dry_run)
    if dry_run:
        # A read-only connection can still create temp tables.
        predict(con)
        report(con, "wgnd_pred")
        print("\nDry run: nothing written.")
        con.close()
        return
    predict(con)
    con.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            person VARCHAR, tool VARCHAR, condition VARCHAR, pred_gender VARCHAR,
            p_female DOUBLE, matched_name VARCHAR, match_type VARCHAR, run_at TIMESTAMPTZ)
    """)
    con.execute(f"DELETE FROM predictions WHERE tool = '{TOOL}'")
    con.execute("INSERT INTO predictions SELECT * FROM wgnd_pred")
    n = con.execute(f"SELECT count(*) FROM predictions WHERE tool = '{TOOL}'").fetchone()[0]
    print(f"Wrote {n:,} rows to `predictions` (tool = {TOOL}).")
    report(con, "predictions")
    con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("load", help="load the WGND CSVs into DuckDB")
    r = sub.add_parser("run", help="predict and write to `predictions`")
    r.add_argument("--dry-run", action="store_true", help="print coverage, write nothing")
    args = parser.parse_args()
    load() if args.cmd == "load" else run(args.dry_run)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
