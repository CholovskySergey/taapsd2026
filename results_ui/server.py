"""Local web UI for comparing the judge results.

Usage: python server.py [--experiment ../experiment] [--data ../data/taste] [--port 8770]
Run experiment/postprocess.py first (it writes results/marks.csv and results/analysis.json).
"""
import argparse
import csv
import json
import mimetypes
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
HUMAN_DIM = {"typography": "typography", "color": "color_accuracy", "spatial": "spatial_accuracy"}


def config_key(r):
    size = {"qjudger": "1024", "unigen": "orig"}.get(r["judge"], r["size"])
    return f"{r['judge']}|{r['wording']}|{size}"


def load(exp, data_dir, res=None):
    res = res or exp / "results"
    items = json.loads((exp / "inputs/items.json").read_text(encoding="utf-8"))
    taste = json.loads((exp.parent / "webui/data.json").read_text(encoding="utf-8"))
    tps = json.loads((exp / "unigen_testpoints.json").read_text(encoding="utf-8"))
    groups = {g["id"]: g for g in taste["groups"]}
    meta = {"items": [], "groups": {}, "testpoints": tps}
    for it in items:
        im = taste["images"][str(it["asset_id"])]
        meta["items"].append({
            "asset_id": it["asset_id"], "group": it["group"], "model": it["model"], "w": it["w"], "h": it["h"],
            "files": it["files"],
            "human": {c: {"mean_rank": im["mean_rank"][d], "ranks": im["ranks"][d]} for c, d in HUMAN_DIM.items()},
            "halluc": im["halluc"]})
        g = groups[it["group"]]
        meta["groups"][g["id"]] = {"intent": g["intent"], "body": g["body"],
                                   "agreement": {c: g["agreement"].get(d) for c, d in HUMAN_DIM.items()}}

    raw = defaultdict(list)  # (cfg, asset) -> records
    for f in sorted(res.glob("*/*/run_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if "error" not in r:
                    raw[(config_key(r), r["asset_id"])].append(r)

    marks = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    if (res / "marks.csv").exists():
        with open(res / "marks.csv", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                cfg = f"{row['judge']}|{row['wording']}|{row['size']}"
                marks[cfg][row["asset_id"]][row["criterion"]][row["run"]] = float(row["mark"]) if row["mark"] else None
    analysis = json.loads((res / "analysis.json").read_text(encoding="utf-8")) if (res / "analysis.json").exists() else {}
    timing = [json.loads(l) for l in (res / "timing.jsonl").read_text(encoding="utf-8").splitlines()] \
        if (res / "timing.jsonl").exists() else []
    return meta, raw, json.loads(json.dumps(marks)), analysis, timing


def make_handler(exp, data_dir, res=None):
    state = {}

    def reload():
        state["meta"], state["raw"], state["marks"], state["analysis"], state["timing"] = load(exp, data_dir, res)

    reload()
    static = HERE / "static"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, ctype="application/json", cache=False):
            if isinstance(body, (dict, list)):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def file(self, base, rel, cache=False):
            p = (base / rel).resolve()
            if not (p.is_relative_to(base.resolve()) and p.is_file()):
                return self.send(404, {"error": "not found"})
            self.send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream", cache)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path in ("/", "/index.html"):
                return self.file(static, "index.html")
            if u.path.startswith("/static/"):
                return self.file(static, u.path[len("/static/"):])
            if u.path.startswith("/img/"):
                return self.file(exp / "inputs", u.path[len("/img/"):], cache=True)
            if u.path.startswith("/thumb/"):
                return self.file(data_dir / "thumbs", u.path[len("/thumb/"):], cache=True)
            if u.path == "/api/all":
                return self.send(200, {"meta": state["meta"], "marks": state["marks"],
                                       "analysis": state["analysis"], "timing": state["timing"]})
            if u.path == "/api/raw":
                recs = sorted(state["raw"].get((q.get("cfg"), int(q.get("asset", -1))), []),
                              key=lambda r: (r["run"], r.get("unit") or ""))
                return self.send(200, recs)
            if u.path == "/api/reload":
                reload()
                return self.send(200, {"ok": True})
            self.send(404, {"error": "not found"})

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiment", default=str(HERE.parent / "experiment"))
    ap.add_argument("--data", default=str(HERE.parent / "data" / "taste"))
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--results", default=None, help="results folder (default: <experiment>/results)")
    args = ap.parse_args()
    res = Path(args.results) if args.results else None
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Path(args.experiment), Path(args.data), res))
    print(f"Judge results on http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
