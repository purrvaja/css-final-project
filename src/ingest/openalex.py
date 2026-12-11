"""Fetch OpenAlex author records (names, institutions, countries) for the Wikidata ORCIDs.

Input:  the latest data/raw/wikidata/orcid_gender_YYYYMMDD.tsv (from wikidata.py fetch).
Output: data/raw/openalex/authors_<wikidata date>/batch_NNNNN.jsonl.gz, one author per line.

    .venv\\Scripts\\python.exe src\\ingest\\openalex.py plan              # requests, cost, budget; no data fetched
    .venv\\Scripts\\python.exe src\\ingest\\openalex.py fetch --max-requests 20   # small test
    .venv\\Scripts\\python.exe src\\ingest\\openalex.py fetch             # run until done or budget used

Limits (help.openalex.org, checked 8 Dec 2026):
- Filtered list request: 1 credit = $0.0001. Single-entity lookups are free.
- Daily budget: $1 with a free API key, $0.10 without (shared by everyone on the IP).
  Resets at midnight UTC. Per-second limit: 30/s with a key, 10/s without.
- Up to 100 values OR-ed in one filter; per_page max 100.

How this script stays inside them:
- 80 ORCIDs per request (orcid:A|B|...), so ~831k ORCIDs is ~10.4k requests (~$1.05),
  i.e. about two days on a free key. An ORCID can match several author profiles, so a
  batch occasionally needs a second page.
- At most `--rate` requests per second (default 5, well under the limit).
- Reads the remaining budget from the X-RateLimit-Remaining-USD header after every
  request and stops cleanly when it drops below `--reserve-usd`. Rerun the next
  day (after midnight UTC) and it resumes: finished batches are skipped.
- Each batch is written atomically (temp file, then rename), so an interrupted
  run never leaves a half-written batch.
- `select=` keeps the responses small (names, ORCIDs, institutions, counts).

Needs OPENALEX_API_KEY in .env (free key from https://openalex.org/settings/api).
The key is sent in the Authorization header, never in the URL, and never printed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import os
import re
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wikidata import RAW_DIR as WIKIDATA_RAW, read_person_tsv  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OPENALEX_RAW = ROOT / "data" / "raw" / "openalex"
API = "https://api.openalex.org/authors"
HEADERS = {"User-Agent": "css-term-project/0.1 (academic research script; python-requests)"}

# Up to 100 values may be OR-ed, but ORCIDs match ~1.05 profiles on average (duplicate
# "splinter" profiles), so 100 ORCIDs nearly always overflow a 100-result page and cost
# two requests. 80 ORCIDs (~84 profiles) almost always fit in one page.
BATCH_SIZE = 80
PER_PAGE = 100  # max page size
COST_PER_REQUEST = 0.0001
SELECT = ",".join(
    [
        "id",
        "orcid",
        "observed_orcids",
        "display_name",
        "display_name_alternatives",
        "full_name",
        "works_count",
        "cited_by_count",
        "is_claimed",
        "last_known_institutions",
        "affiliations",
        "created_date",
    ]
)
ORCID_RE = re.compile(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]")


class BudgetExhausted(Exception):
    pass


class RequestCapReached(Exception):
    pass


def latest_wikidata_tsv() -> Path:
    files = sorted(WIKIDATA_RAW.glob("orcid_gender_*.tsv"))
    if not files:
        sys.exit("No Wikidata TSV found. Run: src/ingest/wikidata.py fetch")
    return files[-1]


def load_orcids(tsv: Path) -> list[str]:
    """Unique, valid ORCIDs in a fixed order, so batch numbers stay stable between runs."""
    df = read_person_tsv(tsv)
    orcids = df["orcid"].dropna().str.upper()
    valid = orcids[orcids.str.fullmatch(ORCID_RE)]
    dropped = orcids.nunique() - valid.nunique()
    if dropped:
        print(f"Skipping {dropped} malformed ORCID(s)")
    return sorted(valid.unique())


class Client:
    def __init__(self, api_key: str | None, rate: float, reserve_usd: float, max_requests: int | None):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"
        self.min_interval = 1.0 / rate
        self.reserve_usd = reserve_usd
        self.max_requests = max_requests
        self.n_requests = 0
        self.remaining_usd: float | None = None
        self._last = 0.0

    def get(self, params: dict) -> dict:
        if self.max_requests is not None and self.n_requests >= self.max_requests:
            raise RequestCapReached(f"--max-requests {self.max_requests} reached")
        if self.remaining_usd is not None and self.remaining_usd < self.reserve_usd:
            raise BudgetExhausted(f"daily budget nearly used (${self.remaining_usd:.4f} left)")
        for attempt in range(6):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.session.get(API, params=params, timeout=60)
            except requests.RequestException as exc:
                backoff = 5 * 2**attempt
                print(f"  {exc.__class__.__name__}, retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                continue
            self.n_requests += 1
            if "X-RateLimit-Remaining-USD" in r.headers:
                self.remaining_usd = float(r.headers["X-RateLimit-Remaining-USD"])
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                # Either the per-second limit or the daily budget. The budget case
                # will not clear by waiting, so stop instead of retrying all day.
                if self.remaining_usd is not None and self.remaining_usd < self.reserve_usd:
                    raise BudgetExhausted("daily budget used (HTTP 429)")
                backoff = int(r.headers.get("Retry-After", 2 * 2**attempt))
                if backoff > 300:
                    raise BudgetExhausted(f"HTTP 429 with Retry-After {backoff}s; budget likely used")
                print(f"  HTTP 429, retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                continue
            if r.status_code >= 500:
                backoff = 5 * 2**attempt
                print(f"  HTTP {r.status_code}, retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                continue
            if r.status_code in (401, 403):
                raise SystemExit(f"HTTP {r.status_code}: check OPENALEX_API_KEY in .env")
            r.raise_for_status()
        raise RuntimeError("request kept failing after 6 attempts (~5 min); network down?")


def fetch_batch(client: Client, orcids: list[str]) -> list[dict]:
    """All author profiles matching any ORCID in the batch (paging if >100 profiles)."""
    params = {
        "filter": "orcid:" + "|".join(orcids),
        "select": SELECT,
        "per_page": PER_PAGE,
        "page": 1,
    }
    data = client.get(params)
    results = data["results"]
    pages = math.ceil(data["meta"]["count"] / PER_PAGE)
    for page in range(2, pages + 1):
        results += client.get({**params, "page": page})["results"]
    return results


def write_batch(path: Path, authors: list[dict], orcids: list[str]) -> None:
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        for a in authors:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")
    tmp.replace(path)
    # Which ORCIDs were asked for, so unmatched ones can be counted later.
    path.with_name(path.name.replace(".jsonl.gz", ".orcids.txt")).write_text("\n".join(orcids), encoding="utf-8")


def setup(args: argparse.Namespace) -> tuple[list[list[str]], Path]:
    tsv = latest_wikidata_tsv()
    date = tsv.stem.rsplit("_", 1)[-1]
    out_dir = OPENALEX_RAW / f"authors_{date}"
    orcids = load_orcids(tsv)
    batches = [orcids[i : i + BATCH_SIZE] for i in range(0, len(orcids), BATCH_SIZE)]
    print(f"Source: {tsv.relative_to(ROOT)}  ->  {out_dir.relative_to(ROOT)}")
    print(f"ORCIDs: {len(orcids):,} in {len(batches):,} batches of {BATCH_SIZE}")
    return batches, out_dir


def batch_path(out_dir: Path, i: int) -> Path:
    return out_dir / f"batch_{i:05d}.jsonl.gz"


def cmd_plan(args: argparse.Namespace) -> None:
    batches, out_dir = setup(args)
    done = sum(batch_path(out_dir, i).exists() for i in range(len(batches)))
    todo = len(batches) - done
    budget = 1.0 if os.getenv("OPENALEX_API_KEY") else 0.10
    print(f"Done: {done:,}  To do: {todo:,}")
    # Requests are sequential: ~0.9 s each was measured on 10 Dec 2026, so the
    # response time, not --rate, usually sets the pace.
    seconds = todo * max(0.9, 1 / args.rate)
    print(
        f"Estimated cost: ~${todo * COST_PER_REQUEST:.2f} (+ a few extra pages), "
        f"~{seconds / 3600:.1f} h of fetching (~0.9 s per request)"
    )
    print(f"Daily budget: ${budget:.2f} ({'API key found' if budget == 1.0 else 'NO API key'}) "
          f"-> about {math.ceil(todo * COST_PER_REQUEST / (budget - args.reserve_usd))} day(s)")


def cmd_fetch(args: argparse.Namespace) -> None:
    api_key = os.getenv("OPENALEX_API_KEY")
    if not api_key and not args.no_key:
        sys.exit(
            "OPENALEX_API_KEY is not set in .env. Get a free key at https://openalex.org/settings/api,\n"
            "or pass --no-key to use the shared $0.10/day budget (only for small tests)."
        )
    batches, out_dir = setup(args)
    out_dir.mkdir(parents=True, exist_ok=True)
    client = Client(api_key, args.rate, args.reserve_usd, args.max_requests)

    todo = [i for i in range(len(batches)) if not batch_path(out_dir, i).exists()]
    print(f"Batches left: {len(todo):,}")
    start = time.monotonic()
    n_done = n_authors = 0
    try:
        for i in todo:
            authors = fetch_batch(client, batches[i])
            write_batch(batch_path(out_dir, i), authors, batches[i])
            n_done += 1
            n_authors += len(authors)
            if n_done % 100 == 0 or n_done == len(todo):
                budget = f"${client.remaining_usd:.3f}" if client.remaining_usd is not None else "?"
                rate = n_done / (time.monotonic() - start)
                print(
                    f"  {n_done:,}/{len(todo):,} batches, {n_authors:,} profiles, "
                    f"{client.n_requests:,} requests, budget left {budget}, "
                    f"~{(len(todo) - n_done) / rate / 60:.0f} min to go"
                )
    except BudgetExhausted as exc:
        print(f"\nStopped: {exc}.")
        reset = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0) + dt.timedelta(days=1)
        print(f"Budget resets at midnight UTC ({reset.astimezone():%d %b %H:%M} local). Rerun to resume.")
    except RequestCapReached as exc:
        print(f"\nStopped: {exc}.")
    except RuntimeError as exc:
        # e.g. network gone for several minutes (laptop asleep, Wi-Fi dropped)
        print(f"\nStopped: {exc}. Finished batches are saved; rerun to resume.")
    except KeyboardInterrupt:
        print("\nInterrupted. Finished batches are saved; rerun to resume.")

    left = sum(not batch_path(out_dir, i).exists() for i in range(len(batches)))
    print(f"\nThis run: {n_done:,} batches, {n_authors:,} author profiles, {client.n_requests:,} requests.")
    print(f"Overall: {len(batches) - left:,}/{len(batches):,} batches done.")
    log = OPENALEX_RAW / "fetch_log.jsonl"
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "finished_at": dt.datetime.now().isoformat(timespec="seconds"),
            "out_dir": str(out_dir.relative_to(ROOT)),
            "batches_this_run": n_done,
            "profiles_this_run": n_authors,
            "requests": client.n_requests,
            "batches_left": left,
            "budget_left_usd": client.remaining_usd,
        }) + "\n")


def main() -> None:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rate", type=float, default=5.0, help="max requests per second (default 5)")
    parser.add_argument("--reserve-usd", type=float, default=0.01, help="stop when this much daily budget is left")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan", help="show requests, cost and budget without fetching").set_defaults(func=cmd_plan)
    f = sub.add_parser("fetch", help="fetch author records (resumable)")
    f.add_argument("--max-requests", type=int, default=None, help="stop after this many requests (for tests)")
    f.add_argument("--no-key", action="store_true", help="allow running without an API key")
    f.set_defaults(func=cmd_fetch)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
