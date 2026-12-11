# %% [markdown]
# # Explore the Wikidata + OpenAlex data
#
# Run in VS Code cell by cell: click **Run Cell** above each `# %%`, or press
# Shift+Enter. The cells run in the Interactive window on the `.venv` kernel
# (pick it with "Select Kernel" the first time).
#
# Tips
# - Every table here is a pandas DataFrame. Open the **Jupyter: Variables** panel and
#   double-click a DataFrame to browse, sort and filter it in the Data Viewer.
# - Run your own SQL with `sql("SELECT ...")`, which returns a DataFrame.
# - `show_person("0000-0002-...")` or `show_person("Q12345")` shows everything about one person.
# - `find_name("Nguyen")` searches OpenAlex names.
#
# Needs `data/processed/project.duckdb`. To create or update it:
#     .venv\Scripts\python.exe src\db.py build
# Run the last cell (or restart the kernel) before rebuilding, because an open
# connection locks the database file on Windows.
#
# Person-level data (names + gender) stays on this machine: don't commit outputs
# from this file, and clear outputs before sharing it.

# %% Setup
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1] if "__file__" in globals() else Path.cwd()
if not (ROOT / "data").exists():  # Interactive window may start in notebooks/
    ROOT = ROOT.parent
DB = ROOT / "data" / "processed" / "project.duckdb"
PROCESSED = ROOT / "data" / "processed"
if not DB.exists():
    raise FileNotFoundError(f"{DB} not found. Run: .venv\\Scripts\\python.exe src\\db.py build")

con = duckdb.connect(str(DB), read_only=True)


def sql(query: str) -> pd.DataFrame:
    """Run SQL against the project database and return a DataFrame."""
    return con.execute(query).df()


pd.set_option("display.max_columns", 30)
pd.set_option("display.width", 160)
pd.set_option("display.max_colwidth", 60)

# Chart style: one blue for single-series charts, light grid, grey axis text.
BLUE = "#257de0"
plt.rcParams.update(
    {
        "figure.figsize": (8, 4),
        "figure.dpi": 110,
        "axes.edgecolor": "#c2c2c2",
        "axes.labelcolor": "#666666",
        "axes.titlecolor": "#191919",
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": "#e7e7e7",
        "grid.linewidth": 0.8,
        "xtick.color": "#666666",
        "ytick.color": "#666666",
        "text.color": "#191919",
    }
)

# Labels for Wikidata Q-ids (written by `src/ingest/wikidata.py counts`).
country_labels = pd.read_csv(PROCESSED / "wikidata_counts_by_country.csv")[["country", "countryLabel"]]
gender_labels = pd.read_csv(PROCESSED / "wikidata_totals_by_gender.csv")[["gender", "genderLabel"]]
con.register("country_labels", country_labels)
con.register("gender_labels", gender_labels)

# %% [markdown]
# ## 1. What's in the database

# %% Tables and row counts
tables = sql("""
    SELECT table_name, table_type FROM information_schema.tables
    WHERE table_schema = 'main' ORDER BY table_type, table_name
""")
tables["rows"] = [sql(f"SELECT count(*) AS n FROM {t}")["n"][0] for t in tables["table_name"]]
tables

# %% Columns of each table
for t in tables["table_name"]:
    print(f"\n{t}")
    print(sql(f"DESCRIBE {t}")[["column_name", "column_type"]].to_string(index=False))

# %% Funnel: how many people survive each step
funnel = pd.DataFrame(
    [
        ("Wikidata people (ORCID + gender)", sql("SELECT count(DISTINCT person) n FROM wikidata_people")["n"][0]),
        ("ORCIDs sent to OpenAlex so far", sql("SELECT count(DISTINCT orcid) n FROM openalex_queried_orcids")["n"][0]),
        (
            "... matched to an OpenAlex profile",
            sql("""SELECT count(DISTINCT orcid) n FROM openalex_queried_orcids
                   WHERE orcid IN (SELECT orcid FROM openalex_author_orcids)""")["n"][0],
        ),
        ("People with a matched profile", sql("SELECT count(*) n FROM person_country")["n"][0]),
        ("... with an institution country", sql("SELECT count(*) n FROM person_country WHERE country IS NOT NULL")["n"][0]),
    ],
    columns=["step", "count"],
)
funnel

# %% [markdown]
# ## 2. Wikidata: the ground truth
# One row per (person, ORCID, gender, citizenship) combination, so a person with two
# citizenships appears twice. Q-ids can be looked up at https://www.wikidata.org/wiki/Q...

# %% Sample rows, with labels
sql("""
    SELECT w.person, w.orcid, w.gender, g.genderLabel, w.country, c.countryLabel
    FROM wikidata_people w
    LEFT JOIN gender_labels g USING (gender)
    LEFT JOIN country_labels c USING (country)
    USING SAMPLE 10 ROWS
""")

# %% Gender values
sql("""
    SELECT w.gender, g.genderLabel, count(DISTINCT person) AS people,
           round(100 * count(DISTINCT person) / sum(count(DISTINCT person)) OVER (), 3) AS pct
    FROM wikidata_people w LEFT JOIN gender_labels g USING (gender)
    GROUP BY ALL ORDER BY people DESC
""")

# %% How complete is citizenship? Duplicates?
sql("""
    WITH per_person AS (
        SELECT person,
               count(DISTINCT gender) AS n_gender,
               count(DISTINCT orcid) AS n_orcid,
               count(DISTINCT country) AS n_country
        FROM wikidata_people GROUP BY person
    )
    SELECT count(*) AS people,
           round(100 * avg((n_country = 0)::INT), 1) AS pct_no_citizenship,
           sum((n_country > 1)::INT) AS several_citizenships,
           sum((n_gender > 1)::INT) AS several_gender_values,
           sum((n_orcid > 1)::INT) AS several_orcids
    FROM per_person
""")

# %% Top citizenships (Wikidata P27)
cit = sql("""
    SELECT coalesce(c.countryLabel, w.country) AS citizenship,
           count(DISTINCT person) FILTER (gender = 'Q6581072') AS female,
           count(DISTINCT person) FILTER (gender = 'Q6581097') AS male,
           count(DISTINCT person) AS total
    FROM wikidata_people w LEFT JOIN country_labels c USING (country)
    WHERE w.country IS NOT NULL
    GROUP BY ALL ORDER BY total DESC LIMIT 25
""")
cit

# %% [markdown]
# ## 3. OpenAlex: author profiles
# Names come from here, not Wikidata. One ORCID can match several profiles
# ("splinters" of the same person).

# %% Sample profiles
sql("""
    SELECT author_id, orcid, display_name, works_count, cited_by_count,
           last_known_country, last_known_institution, n_last_known, created_date
    FROM openalex_authors USING SAMPLE 10 ROWS
""")

# %% Summary numbers
sql("""
    SELECT count(*) AS profiles,
           round(100 * avg((last_known_country IS NOT NULL)::INT), 1) AS pct_with_country,
           round(100 * avg((n_last_known > 1)::INT), 1) AS pct_several_last_institutions,
           round(100 * avg(is_claimed::INT), 1) AS pct_claimed,
           median(works_count) AS median_works,
           max(works_count) AS max_works
    FROM openalex_authors
""")

# %% Works per profile (log scale)
works = sql("SELECT works_count FROM openalex_authors WHERE works_count > 0")["works_count"]
fig, ax = plt.subplots()
bins = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
ax.hist(works, bins=bins, color=BLUE, edgecolor="white", linewidth=2)
ax.set_xscale("log")
ax.set_xticks(bins, [str(b) for b in bins])
ax.set_title(f"Works per OpenAlex profile (n = {len(works):,})", loc="left")
ax.set_xlabel("works_count (log scale)")
ax.set_ylabel("profiles")
ax.grid(axis="x", visible=False)
plt.show()

# %% Splinters: how many profiles per ORCID
sql("""
    SELECT profiles_per_orcid, count(*) AS orcids FROM (
        SELECT orcid, count(*) AS profiles_per_orcid FROM openalex_author_orcids
        WHERE orcid IN (SELECT orcid FROM openalex_queried_orcids) GROUP BY orcid
    ) GROUP BY ALL ORDER BY profiles_per_orcid
""")

# %% Name variants for a few profiles
sql("""
    SELECT display_name, full_name, len(display_name_alternatives) AS n_variants,
           display_name_alternatives[1:5] AS some_variants
    FROM openalex_authors USING SAMPLE 8 ROWS
""")

# %% Affiliation history: countries per person over time
sql("""
    SELECT count(*) AS authors_with_affiliations,
           min(first_year) AS earliest_year, max(last_year) AS latest_year,
           round(avg(n_countries), 2) AS avg_countries_per_author,
           round(100 * avg((n_countries > 1)::INT), 1) AS pct_with_several_countries
    FROM (SELECT author_id, min(year) AS first_year, max(year) AS last_year,
                 count(DISTINCT country_code) AS n_countries
          FROM openalex_affiliations GROUP BY author_id)
""")

# %% [markdown]
# ## 4. Joined: gender + country (the analysis table)
# `person_country`: one row per Wikidata person, with the OpenAlex profile that has
# the most works, and that profile's last-known institution country.

# %% Sample of the joined data
sql("""
    SELECT pc.person, pc.gender_group, pc.country, pp.display_name, pp.works_count
    FROM person_country pc JOIN person_profile pp USING (person)
    USING SAMPLE 10 ROWS
""")

# %% People per country (OpenAlex institution country)
by_country = sql("""
    SELECT country,
           count(*) FILTER (gender_group = 'female') AS female,
           count(*) FILTER (gender_group = 'male') AS male,
           count(*) FILTER (gender_group NOT IN ('female', 'male')) AS other,
           count(*) AS total,
           round(count(*) FILTER (gender_group = 'female')
                 / nullif(count(*) FILTER (gender_group IN ('female', 'male')), 0), 3) AS share_female
    FROM person_country WHERE country IS NOT NULL
    GROUP BY country ORDER BY total DESC
""")
by_country.head(30)

# %% Chart: the 20 largest countries
top = by_country.head(20).iloc[::-1]
fig, ax = plt.subplots(figsize=(8, 6))
ax.barh(top["country"], top["total"], color=BLUE, height=0.7)
ax.set_title("People with known gender, by OpenAlex institution country (top 20)", loc="left")
ax.set_xlabel("people")
ax.grid(axis="y", visible=False)
for y, v in zip(top["country"], top["total"]):
    ax.text(v, y, f" {v:,}", va="center", fontsize=8, color="#666666")
plt.tight_layout()
plt.show()

# %% Chart: women's share per country (countries with at least MIN_N people)
MIN_N = 20  # raise this (e.g. to 1500) once the full OpenAlex fetch is in
share = by_country[by_country["total"] >= MIN_N].sort_values("share_female")
fig, ax = plt.subplots(figsize=(8, max(3, 0.28 * len(share))))
ax.scatter(share["share_female"], share["country"], color=BLUE, s=40, zorder=3)
ax.axvline(0.5, color="#c2c2c2", linewidth=1)
ax.set_xlim(0, 1)
ax.set_title(f"Women's share in the Wikidata ground truth, countries with n >= {MIN_N}", loc="left")
ax.set_xlabel("female / (female + male)")
ax.grid(axis="y", visible=False)
ax.annotate("Wikidata is a non-probability sample: this is not women's share of all researchers.",
            xy=(0, 0), xycoords="axes fraction", xytext=(0, -42), textcoords="offset points",
            fontsize=8, color="#666666")
plt.tight_layout()
plt.show()

# %% Citizenship vs institution country, for people who have both
sql("""
    SELECT coalesce(c.countryLabel, w.country) AS citizenship, pc.country AS institution_country,
           count(DISTINCT pc.person) AS people
    FROM person_country pc
    JOIN wikidata_people w USING (person)
    LEFT JOIN country_labels c ON c.country = w.country
    WHERE w.country IS NOT NULL AND pc.country IS NOT NULL
    GROUP BY ALL ORDER BY people DESC LIMIT 25
""")

# %% [markdown]
# ## 5. Names: a first look ahead of the gender tools
# How usable are the names? Initials-only first names ("J. Smith") can't be classified.

# %% First-name patterns
names = sql("""
    SELECT pp.display_name,
           split_part(trim(pp.display_name), ' ', 1) AS first_token,
           regexp_matches(split_part(trim(pp.display_name), ' ', 1), '^[A-Za-z]\\.?$') AS initial_only,
           contains(split_part(trim(pp.display_name), ' ', 1), '-') AS hyphenated,
           len(string_split(trim(pp.display_name), ' ')) AS n_tokens,
           pc.country, pc.gender_group
    FROM person_profile pp JOIN person_country pc USING (person)
""")
print(f"People: {len(names):,}")
print(f"Initial-only first token: {names['initial_only'].mean():.1%}")
print(f"Hyphenated first token:   {names['hyphenated'].mean():.1%}")
print(f"Unique first tokens:      {names['first_token'].str.lower().nunique():,}")
names["n_tokens"].value_counts().sort_index().rename("people by number of name tokens")

# %% Most common first names
names["first_token"].str.title().value_counts().head(25)

# %% [markdown]
# ## 6. Look up one person, or search names

# %% Helpers
def show_person(key: str) -> None:
    """Everything about one person. key = ORCID (0000-...) or Wikidata Q-id."""
    key = key.strip().upper()
    where = f"person = '{key}'" if key.startswith("Q") else f"orcid = '{key}'"
    wd = sql(f"""
        SELECT w.*, g.genderLabel, c.countryLabel FROM wikidata_people w
        LEFT JOIN gender_labels g USING (gender) LEFT JOIN country_labels c USING (country)
        WHERE {where}
    """)
    print("Wikidata:")
    display(wd)  # noqa: F821  (display exists in the Interactive window)
    if wd.empty:
        return
    orcids = "', '".join(wd["orcid"].unique())
    profiles = sql(f"""
        SELECT a.* EXCLUDE (display_name_alternatives) FROM openalex_authors a
        JOIN openalex_author_orcids ao USING (author_id) WHERE ao.orcid IN ('{orcids}')
    """)
    print("OpenAlex profiles:")
    display(profiles)  # noqa: F821
    if not profiles.empty:
        ids = "', '".join(profiles["author_id"])
        print("Affiliations:")
        display(sql(f"""
            SELECT author_id, institution, country_code, min(year) AS from_year, max(year) AS to_year
            FROM openalex_affiliations WHERE author_id IN ('{ids}')
            GROUP BY ALL ORDER BY to_year DESC
        """))


def find_name(text: str, limit: int = 20) -> pd.DataFrame:
    """Search OpenAlex display names (case-insensitive substring)."""
    return con.execute(
        """SELECT author_id, orcid, display_name, last_known_country, works_count
           FROM openalex_authors WHERE display_name ILIKE '%' || ? || '%'
           ORDER BY works_count DESC LIMIT ?""",
        [text, limit],
    ).df()


# Example: a random matched person
example = sql("SELECT person FROM person_country USING SAMPLE 1 ROWS")["person"][0]
show_person(example)

# %% Try your own
# show_person("Q...")
# find_name("Nguyen")

# %% Close the connection (run before `src\db.py build`)
con.close()
