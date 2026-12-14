"""Download the World Gender Name Dictionary 2.0 (WGND) from Harvard Dataverse.

    .venv\\Scripts\\python.exe src\\ingest\\wgnd.py            # download what's missing
    .venv\\Scripts\\python.exe src\\ingest\\wgnd.py --refresh  # download again

Source: Raffo, J. (2021). WGND 2.0. Harvard Dataverse, https://doi.org/10.7910/DVN/MSEGSJ
(version 1, released 2023-03-21). Free, no key, no rate limit we can hit with two files.

Files (originals, CSV) saved to data/raw/wgnd/ with a .meta.json next to each:
    wgnd_2_0_name-gender-code.csv    name x ISO2 country -> gender, weight  (~91 MB)
    wgnd_2_0_name-gender_nocode.csv  name -> gender, weight, any country  (~46 MB)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
WGND_RAW = ROOT / "data" / "raw" / "wgnd"
DOI = "doi:10.7910/DVN/MSEGSJ"
DATAVERSE = "https://dataverse.harvard.edu/api"
HEADERS = {"User-Agent": "css-term-project/0.1 (academic research script; python-requests)"}

# Dataverse file ids for dataset version 1 (checked 2026-12-14 via the dataset API).
FILES = {
    "wgnd_2_0_name-gender-code.csv": 4750348,
    "wgnd_2_0_name-gender_nocode.csv": 4750351,
}


def download(name: str, file_id: int, refresh: bool) -> Path:
    out = WGND_RAW / name
    if out.exists() and not refresh:
        print(f"have  {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.0f} MB)")
        return out
    url = f"{DATAVERSE}/access/datafile/{file_id}?format=original"
    tmp = out.with_suffix(".part")
    with requests.get(url, headers=HEADERS, stream=True, timeout=60) as r:
        r.raise_for_status()
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                done += len(chunk)
                print(f"\rget   {name}: {done / 1e6:.0f} MB", end="", flush=True)
    print()
    tmp.replace(out)
    meta = {"source": f"https://doi.org/10.7910/DVN/MSEGSJ", "dataverse_file_id": file_id,
            "url": url, "fetched_at": datetime.now(timezone.utc).isoformat(), "bytes": out.stat().st_size}
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--refresh", action="store_true", help="download again even if present")
    args = parser.parse_args()
    WGND_RAW.mkdir(parents=True, exist_ok=True)
    for name, file_id in FILES.items():
        download(name, file_id, args.refresh)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
