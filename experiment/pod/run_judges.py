"""Send the prepared requests to a running judge server, N repeats, and save raw output, parsed marks and timing.

python run_judges.py --judge jev|unigen|qjudger --inputs ../inputs --out ../results [--runs 10] [--sizes orig,448]
                     [--url http://127.0.0.1:8000] [--concurrency 8]

Run 0 uses each benchmark's own decoding; runs 1..N-1 sample at TEMPERATURE (JEV has no sampling: every run is the
same single forward pass). Output: <out>/<judge>/<size>/run_XX.jsonl (one line per request) and <out>/timing.jsonl
(one line per run). Finished requests are skipped on restart.
"""
import argparse
import asyncio
import base64
import functools
import importlib.util
import json
import mimetypes
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

HERE = Path(__file__).resolve().parent
VENDOR = HERE.parent / "vendor"
TEMPERATURE = 0.3


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@functools.lru_cache(maxsize=512)
def data_url(path, force_mime=None):
    mime = force_mime or mimetypes.guess_type(str(path))[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(Path(path).read_bytes()).decode()}"


# ------------------------------------------------------------------ decoding per judge and run
def sampling(judge, run):
    if judge == "qjudger":  # ms_swift_backend.py: --temperature 0 --top_k 1 --top_p 1 --repetition_penalty 1.05 --seed 42
        if run == 0:
            return dict(temperature=0.0, top_k=1, top_p=1.0, repetition_penalty=1.05, seed=42, max_tokens=4096)
        return dict(temperature=TEMPERATURE, top_k=20, top_p=0.95, repetition_penalty=1.05, seed=run, max_tokens=4096)
    if judge == "unigen":  # vllm_request.py: do_sample False, max_tokens 4096
        if run == 0:
            return dict(temperature=0.0, max_tokens=4096)
        return dict(temperature=TEMPERATURE, top_k=20, top_p=0.8, seed=run, max_tokens=4096)
    return {}


# ------------------------------------------------------------------ request builders and parsers
def build(judge, req, items, inputs, size, run):
    it = items[req["asset_id"]]
    if judge == "jev":
        img = inputs / it["files"][size]
        body = {"kind": req["kind"], "question": req["question"],
                "state": [req["state_before"], {"image": data_url(img)}, req["state_after"]]}
        if req["options"]:
            body["options"] = req["options"]
        return "/v1/decide", body
    if judge == "unigen":
        content = [{"type": "image_url", "image_url": {"url": data_url(inputs / req["image"], "image/jpeg")}},
                   {"type": "text", "text": req["text"]}]
        return "/v1/chat/completions", {"model": "QwenVL", "messages": [{"role": "user", "content": content}],
                                        **sampling(judge, run)}
    content = [{"type": "text", "text": req["user_before_image"]},
               {"type": "image_url", "image_url": {"url": data_url(inputs / req["image"])}},
               {"type": "text", "text": req["user_after_image"]}]
    return "/v1/chat/completions", {"model": "qjudger",
                                    "messages": [{"role": "system", "content": req["system"]},
                                                 {"role": "user", "content": content}],
                                    "chat_template_kwargs": {"enable_thinking": True}, **sampling(judge, run)}


def parse(judge, req, resp, mods):
    """Return (raw_text, parsed) where parsed holds the benchmark-native marks, or None when unparseable."""
    if judge == "jev":
        probs = dict(zip(resp["options"], resp["probabilities"]))
        return None, {"choice": resp["choice"], "probabilities": probs}
    text = resp["choices"][0]["message"].get("content") or ""
    reasoning = resp["choices"][0]["message"].get("reasoning_content") or resp["choices"][0]["message"].get("reasoning")
    full = (f"<think>{reasoning}</think>\n" if reasoning else "") + text
    if judge == "unigen":
        out = mods["unigen"].parse_evaluation_response(text, req["testpoints"])
        return full, (None if out is None else {"analysis": out[0], "score": dict(zip(req["testpoints"], out[1]))})
    su = mods["qib_mine" if req["wording"] == "mine" else "qib_original"]
    js = su.extract_json_from_response(full)
    if js is None:
        return full, None
    fixed = su.fix_score_json(js, req["pillar"])
    facets = {}
    for l2, l3s in fixed.items():
        if isinstance(l3s, dict):
            for l3, obj in l3s.items():
                raw = obj.get("score") if isinstance(obj, dict) else obj
                facets[l3] = {"raw": raw, "mapped": su.map_score(raw)}
    return full, {"facets": facets}


# ------------------------------------------------------------------ runner
async def one(session, sem, url, judge, req, items, inputs, size, run, mods, fout):
    async with sem:
        path, body = build(judge, req, items, inputs, size, run)  # built only once a slot is free
        for attempt in range(1, 4):
            t_start, started = time.perf_counter(), now()
            try:
                async with session.post(url + path, json=body) as r:
                    resp = await r.json(content_type=None)
                    status = r.status
                latency = time.perf_counter() - t_start
                if status != 200:
                    raise RuntimeError(f"HTTP {status}: {json.dumps(resp)[:300]}")
                break
            except Exception as e:  # noqa: BLE001 - logged and retried
                err = str(e)
                if attempt == 3:
                    fout.write(json.dumps({"req_id": req["req_id"], "run": run, "size": size, "error": err,
                                           "started": started}) + "\n")
                    fout.flush()
                    return None
                await asyncio.sleep(2 * attempt)
    raw_text, parsed = parse(judge, req, resp, mods)
    usage = resp.get("usage") or {}
    rec = {"req_id": req["req_id"], "judge": judge, "wording": req["wording"], "asset_id": req["asset_id"],
           "size": size, "run": run, "sampled": run > 0 and judge != "jev", "decoding": sampling(judge, run),
           "unit": req.get("unit") or req.get("pillar"), "criterion": req.get("criterion"),
           "raw_response": resp, "raw_text": raw_text, "parsed": parsed, "parse_ok": parsed is not None,
           "latency_s": round(latency, 4), "prompt_tokens": usage.get("prompt_tokens"),
           "completion_tokens": usage.get("completion_tokens"), "started": started, "finished": now()}
    fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
    fout.flush()
    return rec


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", required=True, choices=["jev", "unigen", "qjudger"])
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--sizes", default="orig")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="only the first N requests (smoke test)")
    ap.add_argument("--merge-sampled-runs", action="store_true", help="send runs 1..N-1 as one stream")
    ap.add_argument("--server-flags", default="", help="free text recorded in timing.jsonl (e.g. 'ngram-spec')")
    args = ap.parse_args()

    inputs, out = Path(args.inputs), Path(args.out)
    items = {it["asset_id"]: it for it in json.loads((inputs / "items.json").read_text(encoding="utf-8"))}
    reqs = [json.loads(l) for l in (inputs / "requests" / f"{args.judge}.jsonl").read_text(encoding="utf-8").splitlines()]
    if args.limit:
        reqs = reqs[: args.limit]
    mods = {"unigen": load_module("ug", VENDOR / "unigen/eval_common.py"),
            "qib_original": load_module("su_o", VENDOR / "qib_original/score_utils.py"),
            "qib_mine": load_module("su_m", VENDOR / "qib_mine/score_utils.py")}

    # Blocks of runs sent together: by default one run at a time; --merge-sampled-runs sends runs 1..N-1 as one
    # stream so the GPU never idles on a run's slowest requests (each request still goes to its own run file).
    blocks = [[r] for r in range(args.runs)]
    if args.merge_sampled_runs and args.runs > 1:
        blocks = [[0], list(range(1, args.runs))]

    timeout = aiohttp.ClientTimeout(total=3600)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for size in args.sizes.split(","):
            for block in blocks:
                todo, files = [], {}
                for run in block:
                    path = out / args.judge / size / f"run_{run:02d}.jsonl"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    done = set()
                    if path.exists():
                        done = {json.loads(l)["req_id"] for l in path.read_text(encoding="utf-8").splitlines()
                                if l.strip() and "error" not in json.loads(l)}
                    todo += [(run, r) for r in reqs if r["req_id"] not in done]
                    files[run] = open(path, "a", encoding="utf-8")
                if not todo:
                    print(f"{args.judge} {size} runs {block}: complete, skipped", flush=True)
                    for f in files.values():
                        f.close()
                    continue
                # interleave by image so requests sharing a cached prefix (same image) arrive together
                todo.sort(key=lambda x: (x[1]["asset_id"], x[0]))
                sem = asyncio.Semaphore(args.concurrency)
                t0, started = time.perf_counter(), now()
                res = await asyncio.gather(*(one(session, sem, args.url, args.judge, r, items, inputs, size, run,
                                                 mods, files[run]) for run, r in todo))
                wall = time.perf_counter() - t0
                for f in files.values():
                    f.close()
                ok = [r for r in res if r]
                summary = {"judge": args.judge, "size": size, "runs": block,
                           "sampled": block != [0] and args.judge != "jev",
                           "requests": len(todo), "ok": len(ok), "parse_ok": sum(r["parse_ok"] for r in ok),
                           "errors": len(todo) - len(ok), "wall_s": round(wall, 2),
                           "wall_s_per_run": round(wall / len(block), 2), "concurrency": args.concurrency,
                           "prompt_tokens": sum(r["prompt_tokens"] or 0 for r in ok),
                           "completion_tokens": sum(r["completion_tokens"] or 0 for r in ok),
                           "mean_latency_s": round(sum(r["latency_s"] for r in ok) / max(len(ok), 1), 3),
                           "server_flags": args.server_flags, "started": started, "finished": now()}
                with open(out / "timing.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(summary) + "\n")
                print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
