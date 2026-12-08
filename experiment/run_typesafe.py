"""Ask TypeSafe's hosted Jev the same decisions JEV-27B-VL got (inputs/requests/jev.jsonl), N repeats.

python run_typesafe.py --key-file <file> [--runs 10] [--sizes ts,448] [--model jev-1.14.0] [--concurrency 4]

One request per (image, wording) carries all of that wording's questions; TypeSafe answers each question by name.
Size "ts" is the original image capped at TypeSafe's 1568 px limit (only the 3072 px Seedream images shrink).
Output: results/typesafe/<size>/run_XX.jsonl (one line per decision, like the pod judges),
        results/typesafe/<size>/requests_run_XX.jsonl (full raw responses), results/timing.jsonl (one line per run).
"""
import argparse
import base64
import json
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

import requests

HERE = Path(__file__).resolve().parent
URL = "https://api.typesafe.ai/v1/systemone"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def question(d):
    if d["kind"] == "noul":
        return {"type": "noul", "instructions": d["question"]}
    return {"type": "choice", "instructions": d["question"], "criteria": {o: d["option_text"][o] for o in d["options"]}}


def call(session, key, body):
    """POST with exponential backoff on 429/529/5xx; returns (status, json, latency, attempts)."""
    for attempt in range(1, 7):
        t0 = time.perf_counter()
        r = session.post(URL, json=body, timeout=300, headers={
            "Authorization": f"Bearer {key}", "TypeSafe-Danger-Zone-Images": "true"})
        latency = time.perf_counter() - t0
        if r.status_code in (429, 529) or r.status_code >= 500:
            time.sleep(float(r.headers.get("retry-after", 2 ** attempt)))
            continue
        try:
            payload = r.json()
        except ValueError:
            payload = {"text": r.text[:2000]}
        return r.status_code, payload, latency, attempt
    return r.status_code, {"text": r.text[:2000]}, latency, attempt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--sizes", default="ts,448")
    ap.add_argument("--model", default="jev-1.14.0")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="only the first N requests (smoke test)")
    ap.add_argument("--out", default="results", help="output folder, relative to this script")
    args = ap.parse_args()

    key = Path(args.key_file).read_text().strip()
    inputs, out = HERE / "inputs", HERE / args.out
    items = {it["asset_id"]: it for it in json.loads((inputs / "items.json").read_text(encoding="utf-8"))}
    decisions = [json.loads(l) for l in (inputs / "requests" / "jev.jsonl").read_text(encoding="utf-8").splitlines()]
    groups = defaultdict(list)
    for d in decisions:
        groups[(d["asset_id"], d["wording"])].append(d)
    batches = list(groups.items())[: args.limit or None]
    session = requests.Session()

    for size in args.sizes.split(","):
        for run in range(args.runs):
            path = out / "typesafe" / size / f"run_{run:02d}.jsonl"
            raw_path = path.with_name(f"requests_run_{run:02d}.jsonl")
            path.parent.mkdir(parents=True, exist_ok=True)
            done = set()
            if path.exists():
                done = {json.loads(l)["req_id"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()}
            todo = [b for b in batches if not all(d["req_id"] in done for d in b[1])]
            if not todo:
                print(f"typesafe {size} run {run}: complete, skipped", flush=True)
                continue
            lock, stats = Lock(), defaultdict(float)

            def work(batch):
                (asset_id, wording), ds = batch
                it = items[asset_id]
                img = inputs / it["files"][size]
                ref = f"img-{uuid.uuid4()}"
                names = {f"q{i}": d for i, d in enumerate(ds)}
                body = {"model": args.model,
                        "state": [ds[0]["state_before"], ref, ds[0]["state_after"]],
                        "assets": {ref: {"type": "image", "format": img.suffix.lower().lstrip("."),
                                         "data_base64": base64.b64encode(img.read_bytes()).decode()}},
                        "questions": {n: question(d) for n, d in names.items()}}
                started = now()
                status, resp, latency, attempts = call(session, key, body)
                usage = resp.get("usage") or {}
                answers = resp.get("answers") or {}
                rows = []
                for n, d in names.items():
                    a = answers.get(n)
                    parsed = None
                    if a and a.get("type") == "noul":
                        parsed = {"choice": "true" if a["noul"] >= 0.5 else "false",
                                  "probabilities": {"false": 1 - a["noul"], "true": a["noul"]}}
                    elif a and a.get("type") == "choice":
                        parsed = {"choice": a["choice"], "probabilities": a["probabilities"], "confidence": a.get("confidence")}
                    rows.append({"req_id": d["req_id"], "judge": "typesafe", "wording": wording, "asset_id": asset_id,
                                 "size": size, "run": run, "sampled": False, "decoding": {"model": args.model},
                                 "unit": d["unit"], "criterion": d["criterion"], "raw_response": a,
                                 "raw_text": None, "parsed": parsed, "parse_ok": parsed is not None,
                                 "http_status": status, "latency_s": round(latency, 4), "attempts": attempts,
                                 "request_questions": len(names), "request_input_tokens": usage.get("input_tokens"),
                                 "response_model": resp.get("model"), "started": started, "finished": now()})
                with lock:
                    with open(path, "a", encoding="utf-8") as f:
                        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
                    with open(raw_path, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"asset_id": asset_id, "wording": wording, "status": status,
                                            "latency_s": latency, "response": resp, "started": started}) + "\n")
                    stats["requests"] += 1
                    stats["ok"] += status == 200
                    stats["decisions_ok"] += sum(r["parse_ok"] for r in rows)
                    stats["input_tokens"] += usage.get("input_tokens") or 0
                    stats["latency"] += latency
                if status != 200:
                    print(f"  {asset_id} {wording}: HTTP {status} {json.dumps(resp)[:300]}", flush=True)

            t0, started = time.perf_counter(), now()
            with ThreadPoolExecutor(args.concurrency) as pool:
                list(pool.map(work, todo))
            summary = {"judge": "typesafe", "model": args.model, "size": size, "run": run, "sampled": False,
                       "requests": int(stats["requests"]), "ok": int(stats["ok"]),
                       "decisions_ok": int(stats["decisions_ok"]), "wall_s": round(time.perf_counter() - t0, 2),
                       "concurrency": args.concurrency, "prompt_tokens": int(stats["input_tokens"]),
                       "mean_latency_s": round(stats["latency"] / max(stats["requests"], 1), 3),
                       "started": started, "finished": now()}
            with open(out / "timing.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(summary) + "\n")
            print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
