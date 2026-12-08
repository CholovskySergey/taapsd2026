"""Download the 100 original TASTE images on the pod and verify them against items.json checksums.

python fetch_orig.py ../inputs
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

from huggingface_hub import hf_hub_download

inputs = Path(sys.argv[1])
items = json.loads((inputs / "items.json").read_text(encoding="utf-8"))
bad = 0
for it in items:
    dst = inputs / it["files"]["orig"]
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        src = hf_hub_download("purvanshi/TASTE", it["taste_path"], repo_type="dataset")
        shutil.copyfile(src, dst)
    for key, rel in it["files"].items():
        if key == "ts":  # TypeSafe copies stay on the laptop
            continue
        if hashlib.sha256((inputs / rel).read_bytes()).hexdigest() != it["sha256"][key]:
            print("CHECKSUM MISMATCH", it["asset_id"], key, rel)
            bad += 1
print(f"{len(items)} items checked, {bad} mismatches")
sys.exit(1 if bad else 0)
