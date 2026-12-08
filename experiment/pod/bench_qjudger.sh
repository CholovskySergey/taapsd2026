#!/usr/bin/env bash
# A/B the Q-Judger server: 64 greedy requests (16 images x 2 wordings x 2 pillars) without and with prompt-lookup
# speculative decoding. Prints wall time per variant and whether the greedy outputs are identical.
set -euo pipefail
cd "$(dirname "$0")"
source /root/ij/.venv/bin/activate
for spec in 0 1; do
  rm -rf "../bench_qj/spec$spec"
  QJ_SPEC=$spec bash serve.sh qjudger
  python run_judges.py --judge qjudger --inputs ../inputs --out "../bench_qj/spec$spec" --runs 1 --limit 64 \
    --concurrency 128 --server-flags "spec=$spec"
done
python - <<'EOF'
import json
from pathlib import Path
load = lambda s: {json.loads(l)["req_id"]: json.loads(l) for l in Path(f"../bench_qj/spec{s}/qjudger/orig/run_00.jsonl").read_text().splitlines()}
a, b = load(0), load(1)
same_text = sum(a[k]["raw_text"] == b[k]["raw_text"] for k in a if k in b)
same_marks = sum(a[k]["parsed"] == b[k]["parsed"] for k in a if k in b)
t = {s: json.loads(Path(f"../bench_qj/spec{s}/timing.jsonl").read_text().splitlines()[-1]) for s in (0, 1)}
print(f"no spec: {t[0]['wall_s']} s, {t[0]['completion_tokens']} out tokens | ngram spec: {t[1]['wall_s']} s")
print(f"identical raw text {same_text}/{len(a)}, identical parsed marks {same_marks}/{len(a)}")
EOF
