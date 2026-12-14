"""Clean OpenAlex display names and extract the given name each gender tool will see.

    .venv\\Scripts\\python.exe src\\analysis\\names.py selftest   # run the examples below
    .venv\\Scripts\\python.exe src\\analysis\\names.py build      # write table `names` to the DuckDB
    .venv\\Scripts\\python.exe src\\analysis\\names.py status     # funnel: how many people keep a usable given name

Run after `src/db.py build` (it reads the `person_profile` and `person_country` views).
Close notebooks/access_explore_data.ipynb first: building writes to the database file.

Rules (in order), applied to OpenAlex `display_name`:
  1. Unicode NFC; all hyphen-like characters -> "-"; drop quotes and digits.
  2. Parentheses: "M. (Miloslava) Vajdlová" -> the bracketed word replaces the initial it
     expands; any other bracketed text is dropped.
  3. Commas: "Parent, Boris" -> "Boris Parent"; "Giulia Ottaviani, MD, PhD" -> "Giulia Ottaviani".
  4. Leading titles (Dr., Prof., Mr., Sir, ...) are dropped.
  5. Tokens are split on whitespace. The surname is assumed to be the LAST token
     (OpenAlex shows names in given-first order, also for Chinese/Korean/Hungarian authors;
     this is an assumption and an error source, recorded as a limitation).
  6. given  = first non-initial token before the surname. If the first token is an initial
     and a later one is not ("J. Anthony G. Scott"), that one is used (given_source='middle').
     given2 = first two given tokens joined by a space, when both are full words and a
     surname follows ("Mohammad Reza Sharif" -> "mohammad reza"); WGND lists such compounds.

status: ok | initials_only ("A. A. Белов", "K Pushpalatha") | single_token ("Rusdarti") | empty
script: script of the given name (latin, cyrillic, han, hangul, kana, arabic, ...). Non-Latin
given names keep status ok: whether a tool can read them is part of what we measure.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "processed" / "project.duckdb"

HYPHENS = {ord(c): "-" for c in "‐‑‒–—―−﹣－"}
TITLES = {"dr", "dra", "drs", "prof", "professor", "profa", "mr", "mrs", "ms", "miss", "sir", "dame",
          "ing", "dipl", "mag", "assoc", "asst", "doc"}
# Suffix parts after a comma that are degrees/roles, not a given name.
SUFFIX = re.compile(r"^(?:ph\.?\s?d\.?|m\.?d\.?|dr\b.*|jr\.?|sr\.?|[ivx]+|advisor|editor|.*surgeon.*)$",
                    re.IGNORECASE)
SUFFIX_CAPS = re.compile(r"^[A-Z]{2,6}$")  # MD, MPH, FASA ... (case-sensitive, or "Boris" would match)


def is_suffix(part: str) -> bool:
    return bool(SUFFIX.match(part) or SUFFIX_CAPS.match(part))


# Surname particles: never a given name ("D. del Campo", "F. De Canio").
PARTICLES = {"de", "del", "della", "delle", "dei", "di", "da", "das", "dos", "do", "du", "des", "la", "le",
             "van", "von", "der", "den", "ter", "ten", "y", "e", "bin", "binti", "al", "el", "st", "zu"}
LETTER = r"[^\W\d_]"
SCRIPT_PREFIX = [("LATIN", "latin"), ("CYRILLIC", "cyrillic"), ("GREEK", "greek"), ("CJK", "han"),
                 ("HIRAGANA", "kana"), ("KATAKANA", "kana"), ("HANGUL", "hangul"), ("ARABIC", "arabic"),
                 ("HEBREW", "hebrew"), ("DEVANAGARI", "devanagari"), ("BENGALI", "bengali"),
                 ("TAMIL", "tamil"), ("THAI", "thai"), ("GEORGIAN", "georgian"), ("ARMENIAN", "armenian")]
# Letters NFKD does not decompose to ASCII.
ASCII_EXTRA = str.maketrans({"ı": "i", "ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "ß": "ss",
                             "æ": "ae", "œ": "oe", "ŀ": "l"})


def script_of(text: str) -> str | None:
    for ch in text:
        if ch.isalpha():
            name = unicodedata.name(ch, "")
            for prefix, script in SCRIPT_PREFIX:
                if name.startswith(prefix):
                    return script
            return "other"
    return None


def to_ascii(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.translate(ASCII_EXTRA))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def lower(tok: str) -> str:
    """Lowercase; Turkish dotted İ -> i (plain .lower() gives i + combining dot)."""
    return tok.replace("İ", "i").lower()


def is_initial(tok: str, all_caps_name: bool) -> bool:
    core = tok.replace(".", "").replace("-", "")
    if len(core) <= 1:
        return True
    if "." in tok and all(len(p) <= 2 for p in re.split(r"[.\-]", tok) if p):
        return True  # "A.G.", "J.-P.", "M.-Th."
    # "JP Smith", "MRS Farias": short all-caps token in an otherwise mixed-case name
    return not all_caps_name and tok.isupper() and len(core) <= 3


def clean_name(display_name: str | None) -> dict:
    out = {"clean_name": None, "given": None, "given2": None, "given_ascii": None, "n_tokens": 0,
           "script": None, "status": "empty", "given_source": None, "hyphenated": False,
           "had_title": False, "had_suffix": False, "comma_swapped": False, "paren_used": False}
    if not display_name or not display_name.strip():
        return out
    s = unicodedata.normalize("NFC", display_name).translate(HYPHENS).replace("­", "")
    s = re.sub(r"[\"“”„«»0-9]", " ", s)

    # 2. parentheses
    def paren(m: re.Match) -> str:
        before, inner = m.group(1), m.group(2).strip()
        if (re.fullmatch(rf"{LETTER}\.?", before) and re.fullmatch(rf"{LETTER}{{2,}}", inner)
                and inner[0].lower() == before[0].lower()):
            out["paren_used"] = True
            return inner
        return before
    s = re.sub(r"(\S+)\s*\(([^)]*)\)", paren, s)
    s = re.sub(r"\([^)]*\)?", " ", s)

    # 3. commas
    if "," in s:
        parts = [p.strip() for p in s.split(",") if p.strip()]
        if len(parts) >= 2 and len(parts[0].split()) == 1 and not is_suffix(parts[1]):
            s = f"{parts[1]} {parts[0]}"
            out["comma_swapped"] = True
            out["had_suffix"] = len(parts) > 2
        elif parts:
            s = parts[0]
            out["had_suffix"] = len(parts) > 1

    tokens = [t.strip("-'’.") if not is_initial(t, False) else t for t in s.split()]
    tokens = [t for t in tokens if t and any(ch.isalpha() for ch in t)]

    # 4. leading titles
    while len(tokens) > 1 and tokens[0].rstrip(".").lower() in TITLES and not (
            tokens[0].isupper() and len(tokens[0].rstrip(".")) > 2):
        tokens.pop(0)
        out["had_title"] = True

    out["clean_name"] = " ".join(tokens) or None
    out["n_tokens"] = len(tokens)
    if not tokens:
        return out
    if len(tokens) == 1:
        out["status"] = "single_token"
        out["script"] = script_of(tokens[0])
        return out

    letters = [ch for ch in "".join(tokens) if ch.isalpha()]
    all_caps = all(ch.isupper() for ch in letters if ch.lower() != ch.upper())
    initial = [is_initial(t, all_caps) for t in tokens]
    # Last token = surname. After a first-token initial, a particle starts the surname
    # ("D. del Campo"); in first position it may be a given name ("Le Wang"), so keep it there.
    candidates = []
    for i in range(len(tokens) - 1):
        if i > 0 and lower(tokens[i]) in PARTICLES:
            break
        if not initial[i]:
            candidates.append(i)
    if not candidates:
        out["status"] = "initials_only"
        out["script"] = script_of(tokens[0])
        return out

    i = candidates[0]
    given = lower(tokens[i])
    out["given"] = given
    out["given_ascii"] = to_ascii(given)
    out["given_source"] = "first" if i == 0 else "middle"
    out["hyphenated"] = "-" in given
    out["script"] = script_of(given)
    out["status"] = "ok"
    if i + 2 < len(tokens) and not initial[i + 1] and lower(tokens[i + 1]) not in PARTICLES:
        out["given2"] = f"{given} {lower(tokens[i + 1])}"
    return out


EXAMPLES = {
    "Maria Nágila Carneiro Matos": ("ok", "maria", "maria nágila"),
    "M. (Miloslava) Vajdlová": ("ok", "miloslava", None),
    "Parent, Boris": ("ok", "boris", None),
    "BRENDEL, Oliver": ("ok", "oliver", None),
    "Giulia Ottaviani, MD, PhD": ("ok", "giulia", None),
    "Barrett, Karen Caplovitz, advisor": ("ok", "karen", "karen caplovitz"),
    "Prof. Dr. Frank Tietze": ("ok", "frank", None),
    "MRS Farias": ("initials_only", None, None),
    "In‐Kyu Park": ("ok", "in-kyu", None),
    "J. Anthony G. Scott": ("ok", "anthony", None),
    "A. A. Белов": ("initials_only", None, None),
    "A.G. Filho": ("initials_only", None, None),
    "K Pushpalatha": ("initials_only", None, None),
    "Rusdarti": ("single_token", None, None),
    "SANG-HYOP LEE": ("ok", "sang-hyop", None),
    "Mohammad Reza Sharif": ("ok", "mohammad", "mohammad reza"),
    "Алла Константиновна Болотова": ("ok", "алла", "алла константиновна"),
    "László (10025449)\" Szilvássy": ("ok", "lászló", None),
    "Leo Y.-C. Lin": ("ok", "leo", None),
    "Jonas Aditya PRAMUDITA": ("ok", "jonas", "jonas aditya"),
    "İsmail Aksu": ("ok", "ismail", None),
    "D. del Campo": ("initials_only", None, None),
    "F. De Canio": ("initials_only", None, None),
    "M.‐Th. Hütt": ("initials_only", None, None),
    "Maria da Silva Santos": ("ok", "maria", None),
    "Le Wang": ("ok", "le", None),
    "": ("empty", None, None),
}


def selftest() -> None:
    bad = 0
    for name, (status, given, given2) in EXAMPLES.items():
        r = clean_name(name)
        got = (r["status"], r["given"], r["given2"])
        ok = got == (status, given, given2)
        bad += not ok
        print(f"{'ok ' if ok else 'BAD'} {name!r:40} -> {got}" + ("" if ok else f"  expected {(status, given, given2)}"))
    print(f"\n{len(EXAMPLES) - bad}/{len(EXAMPLES)} examples pass")
    if bad:
        sys.exit(1)


def build() -> None:
    con = duckdb.connect(str(DB_PATH))
    people = con.execute("""
        SELECT pp.person, pp.author_id, pc.country, pc.gender_group, pp.display_name
        FROM person_profile pp JOIN person_country pc USING (person)
    """).df()
    cleaned = pd.DataFrame([clean_name(n) for n in people["display_name"]], index=people.index)
    names = pd.concat([people, cleaned], axis=1)
    con.register("names_df", names)
    con.execute("CREATE OR REPLACE TABLE names AS SELECT * FROM names_df")
    con.unregister("names_df")
    con.close()
    print(f"Wrote table `names`: {len(names):,} people.")
    status()


def status() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    sql = lambda q: con.execute(q).df()  # noqa: E731
    total = con.execute("SELECT count(*) FROM names").fetchone()[0]
    print(f"\nPeople with a matched OpenAlex profile: {total:,}")
    print("\nBy gender group and status")
    print(sql("""PIVOT (SELECT gender_group, status FROM names) ON status USING count(*)
                 ORDER BY gender_group""").to_string(index=False))
    print("\nFunnel (binary ground truth only)")
    print(sql("""
        SELECT 'female/male in Wikidata' AS step, count(*) AS n FROM names WHERE gender_group IN ('female','male')
        UNION ALL SELECT '... with a country', count(*) FROM names
            WHERE gender_group IN ('female','male') AND country IS NOT NULL
        UNION ALL SELECT '... with a usable given name (status ok)', count(*) FROM names
            WHERE gender_group IN ('female','male') AND country IS NOT NULL AND status = 'ok'
        UNION ALL SELECT '...... of which Latin script', count(*) FROM names
            WHERE gender_group IN ('female','male') AND country IS NOT NULL AND status = 'ok' AND script = 'latin'
    """).to_string(index=False))
    print("\nScripts of usable given names")
    print(sql("SELECT script, count(*) n FROM names WHERE status='ok' GROUP BY 1 ORDER BY 2 DESC").to_string(index=False))
    print("\nFlags (status ok)")
    print(sql("""SELECT count(*) FILTER (given_source='middle') AS given_from_middle,
                        count(*) FILTER (hyphenated) AS hyphenated,
                        count(*) FILTER (given2 IS NOT NULL) AS has_given2,
                        count(*) FILTER (had_title) AS had_title,
                        count(*) FILTER (comma_swapped) AS comma_swapped,
                        count(*) FILTER (paren_used) AS paren_used
                 FROM names WHERE status='ok'""").to_string(index=False))
    print("\nUnique given names (status ok):",
          f"{con.execute('SELECT count(DISTINCT given) FROM names WHERE status=$$ok$$').fetchone()[0]:,};",
          "given x country:",
          f"{con.execute('SELECT count(DISTINCT (given, country)) FROM names WHERE status=$$ok$$').fetchone()[0]:,}")
    print("\nShare without a usable given name, countries with >= 1,500 people (worst first)")
    print(sql("""
        SELECT country, count(*) AS n,
               round(avg((status = 'initials_only')::INT), 3) AS initials_only,
               round(avg((status NOT IN ('ok','initials_only'))::INT), 3) AS other_unusable,
               round(avg((status = 'ok' AND script <> 'latin')::INT), 3) AS non_latin
        FROM names WHERE country IS NOT NULL AND gender_group IN ('female','male')
        GROUP BY country HAVING count(*) >= 1500
        ORDER BY initials_only + other_unusable DESC
    """).head(15).to_string(index=False))
    con.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", choices=["selftest", "build", "status"])
    args = parser.parse_args()
    {"selftest": selftest, "build": build, "status": status}[args.cmd]()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
