"""Download the TASTE dataset (purvanshi/TASTE on Hugging Face, MIT) at the revision the experiment used.

python fetch_taste.py            # metadata parquet files + the 100 evaluated images  -> data/taste
python fetch_taste.py --all      # the whole snapshot (644 images), needed by the picker (webui/prepare.py)

The 100 images are checked against the sha256 sums in experiment/inputs/items.json and get the 400 px
thumbnails (data/taste/thumbs) the results viewer shows.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "webui"))
from prepare import make_thumb  # noqa: E402  (the picker's thumbnail function)
REPO = "purvanshi/TASTE"
REVISION = "731a7f588d433214c6d864d2e9f47978d91aed6b"  # snapshot downloaded on 2026-11-07


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "taste"))
    ap.add_argument("--all", action="store_true", help="download every TASTE image, not only the 100 evaluated ones")
    args = ap.parse_args()
    out = Path(args.out)

    items = json.loads((ROOT / "experiment" / "inputs" / "items.json").read_text(encoding="utf-8"))
    patterns = None if args.all else ["*.parquet", "README.md", "LICENSE"] + [it["taste_path"] for it in items]
    snapshot_download(REPO, repo_type="dataset", revision=REVISION, local_dir=out, allow_patterns=patterns)

    bad = [it["asset_id"] for it in items
           if hashlib.sha256((out / it["taste_path"]).read_bytes()).hexdigest() != it["sha256"]["orig"]]
    print(f"{len(items)} evaluated images checked, {len(bad)} sha256 mismatches {bad or ''}")
    (out / "thumbs").mkdir(exist_ok=True)
    for it in items:
        make_thumb(out / it["taste_path"], out / "thumbs" / f"{it['asset_id']}.jpg")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
