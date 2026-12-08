"""Local web UI for picking the TASTE images to evaluate.

Usage: python server.py --data ../data/taste --selection ../selection [--port 8765]
Then open http://127.0.0.1:8765
"""
import argparse
import csv
import json
import mimetypes
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = 100


def safe_join(base, rel):
    path = (base / rel).resolve()
    return path if path.is_relative_to(base.resolve()) and path.is_file() else None


def write_selection(sel_dir, data, asset_ids):
    images, groups = data["images"], {g["id"]: g for g in data["groups"]}
    asset_ids = [a for a in dict.fromkeys(str(a) for a in asset_ids) if a in images]
    stamp = datetime.now().isoformat(timespec="seconds")
    (sel_dir / "selection.json").write_text(json.dumps(
        {"saved": stamp, "count": len(asset_ids), "target": TARGET, "asset_ids": [int(a) for a in asset_ids]},
        indent=1), encoding="utf-8")

    with open(sel_dir / "selection.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["asset_id", "model", "track", "group", "image_path", "width", "height",
                    "prompt_ids", "intent", "prompt_body"])
        for a in asset_ids:
            im = images[a]
            g = groups[im["group"]]
            w.writerow([a, im["model"], g["track"], g["id"], im["path"], im["w"], im["h"],
                        json.dumps(g["prompt_ids"]), g["intent"], g["body"]])
    return len(asset_ids), stamp


def make_handler(data_dir, sel_dir, data):
    static = HERE / "static"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, code, body, ctype="application/json", cache=False):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_file(self, path, cache=False):
            if path is None:
                return self.send(404, b'{"error":"not found"}')
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            self.send(200, path.read_bytes(), ctype, cache)

        def do_GET(self):
            route = self.path.split("?", 1)[0]
            if route in ("/", "/index.html"):
                return self.send_file(static / "index.html")
            if route.startswith("/static/"):
                return self.send_file(safe_join(static, route[len("/static/"):]))
            if route == "/data.json":
                return self.send_file(HERE / "data.json")
            if route.startswith("/images/") or route.startswith("/thumbs/"):
                return self.send_file(safe_join(data_dir, route.lstrip("/")), cache=True)
            if route == "/api/selection":
                f = sel_dir / "selection.json"
                return self.send(200, f.read_bytes() if f.exists() else b'{"asset_ids":[]}')
            self.send(404, b'{"error":"not found"}')

        def do_POST(self):
            if self.path != "/api/selection":
                return self.send(404, b'{"error":"not found"}')
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            count, stamp = write_selection(sel_dir, data, body.get("asset_ids", []))
            self.send(200, json.dumps({"ok": True, "count": count, "saved": stamp}).encode())

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="TASTE snapshot directory (with images/ and thumbs/)")
    ap.add_argument("--selection", required=True, help="directory for selection.json / selection.csv")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    data_dir, sel_dir = Path(args.data).resolve(), Path(args.selection).resolve()
    sel_dir.mkdir(parents=True, exist_ok=True)
    data = json.loads((HERE / "data.json").read_text(encoding="utf-8"))
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(data_dir, sel_dir, data))
    print(f"TASTE picker on http://127.0.0.1:{args.port}  (selection -> {sel_dir})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
