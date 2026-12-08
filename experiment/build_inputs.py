"""Build every judge request for the experiment from one place.

Inputs : ../selection/selection.json, ../webui/data.json, ../data/taste/images,
         unigen_testpoints.json, vendor/ (benchmark prompt code, copied verbatim).
Outputs: inputs/items.json, inputs/images/{orig,448,qj1024,ts}/, inputs/requests/*.jsonl

Usage: python build_inputs.py
"""
import hashlib
import importlib.util
import json
import shutil
import sys
import types
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "inputs"

# Our three criteria and the benchmark units that measure them.
QIB_FACETS = {  # (level1, level2, level3) -> criterion
    ("Creative Generation", "Text Rendering", "Text Accuracy"): "typography",
    ("Creative Generation", "Text Rendering", "Text Layout"): "typography",
    ("Creative Generation", "Text Rendering", "Font"): "typography",
    ("Alignment", "Attributes", "Color"): "color",
    ("Alignment", "Layout", "2D Space"): "spatial",
    ("Alignment", "Layout", "3D Space"): "spatial",
}
UNIGEN_CRITERION = {
    "Text Generation": "typography",
    "Attribute - Color": "color",
    "Entity Layout - Two-Dimensional Space": "spatial",
    "Entity Layout - Three-Dimensional Space": "spatial",
}
QIB_OPTIONS = ["0 (Fail)", "1 (Pass)", "2 (Excel)", "N/A"]
QIB_OPTION_TEXT = {  # verbatim from the Qwen-Image-Bench scoring rules
    "0 (Fail)": "Clear defect present. Would noticeably reduce image quality.",
    "1 (Pass)": "No defect. Meets baseline expectations.",
    "2 (Excel)": "Exceptionally executed. Only when concrete excellence is observable.",
    "N/A": "This criterion does not apply to this image/prompt.",
}
SIZES = {"448": 448, "qj1024": 1024, "ts": 1568}


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def resized(src, dst, edge, square_like_qib=False):
    """Long edge -> `edge` (LANCZOS). qj1024 copies judge.py: any side > 1024 -> exactly 1024x1024."""
    with Image.open(src) as im:
        im = im.convert("RGB")
        if square_like_qib:
            if max(im.size) <= 1024:
                return None
            im = im.resize((1024, 1024), Image.LANCZOS)
        else:
            if max(im.size) <= edge:
                return None
            s = edge / max(im.size)
            im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
        im.save(dst, "PNG")
    return dst


def build_prompt(group):
    return f"User Intent: {group['intent']}\n\nDescription: {group['body']}"


def main():
    data = json.loads((ROOT / "webui" / "data.json").read_text(encoding="utf-8"))
    sel = json.loads((ROOT / "selection" / "selection.json").read_text(encoding="utf-8"))
    testpoints = json.loads((HERE / "unigen_testpoints.json").read_text(encoding="utf-8"))
    groups = {g["id"]: g for g in data["groups"]}

    qib_orig = load_module("qib_original", HERE / "vendor/qib_original/checklists.py")
    qib_mine = load_module("qib_mine", HERE / "vendor/qib_mine/checklists.py")
    # eval_common imports pandas/tqdm at module level; only its prompt pieces are used here.
    for stub in ("tqdm",):
        if stub not in sys.modules:
            try:
                __import__(stub)
            except ImportError:
                sys.modules[stub] = types.SimpleNamespace(tqdm=lambda x, **k: x)
    unigen = load_module("unigen_eval_common", HERE / "vendor/unigen/eval_common.py")

    if OUT.exists():
        shutil.rmtree(OUT)
    for d in ("orig", "448", "qj1024", "ts", "../requests"):
        (OUT / "images" / d).mkdir(parents=True, exist_ok=True)

    items = []
    for a in sorted(sel["asset_ids"]):
        im = data["images"][str(a)]
        g = groups[im["group"]]
        src = ROOT / "data" / "taste" / im["path"]
        ext = src.suffix.lower()
        orig = OUT / "images" / "orig" / f"{a}{ext}"
        shutil.copyfile(src, orig)
        files = {"orig": f"images/orig/{a}{ext}"}
        for key, edge in SIZES.items():
            dst = OUT / "images" / key / f"{a}.png"
            made = resized(orig, dst, edge, square_like_qib=(key == "qj1024"))
            files[key] = f"images/{key}/{a}.png" if made else files["orig"]
        items.append({
            "asset_id": a, "group": g["id"], "model": im["model"], "w": im["w"], "h": im["h"],
            "taste_path": im["path"],
            "prompt": build_prompt(g), "files": files,
            "sha256": {k: sha256(OUT / v) for k, v in files.items()},
        })
    (OUT / "items.json").write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")

    req_dir = OUT / "requests"
    write = lambda name, rows: (req_dir / name).write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    # ---- Q-Judger: one request per (item, pillar); original = full pillar, mine = restricted checklist.
    qj = []
    by_pillar = {}
    for (l1, l2, l3) in QIB_FACETS:
        by_pillar.setdefault(l1, []).append((l2, l3))
    for it in items:
        for mode, mod in (("original", qib_orig), ("mine", qib_mine)):
            for l1, pairs in by_pillar.items():
                checklist = mod.DIM_TO_CHECKLIST[l1] if mode == "original" else mod.build_checklist(l1, pairs)
                user = mod.USER_PROMPT_TEMPLATE.format(prompt=it["prompt"], level1_dim=l1, format_checklist=checklist)
                before, after = user.split("<image>", 1)
                qj.append({"req_id": f"qj-{mode}-{it['asset_id']}-{l1.replace(' ', '_')}", "judge": "qjudger",
                           "wording": mode, "asset_id": it["asset_id"], "pillar": l1,
                           "facets": [p[1] for p in pairs], "image": it["files"]["qj1024"],
                           "system": mod.SYSTEM_PROMPT, "user_before_image": before, "user_after_image": after})
    write("qjudger.jsonl", qj)

    # ---- UniGen offline judge: one request per item with all its test points (UniGen's own prompt builder).
    ug = []
    for it in items:
        tp = testpoints[it["group"]]
        text = unigen.build_system_prompt(it["prompt"], tp["Testpoints"], tp["Testpoint Description"], "en")
        ug.append({"req_id": f"ug-{it['asset_id']}", "judge": "unigen", "wording": "unigen",
                   "asset_id": it["asset_id"], "testpoints": tp["Testpoints"],
                   "testpoint_descriptions": tp["Testpoint Description"], "image": it["files"]["orig"], "text": text})
    write("unigen.jsonl", ug)

    # ---- JEV (JEV-27B-VL and TypeSafe Jev): one decision per unit, three wordings.
    jev = []
    for it in items:
        tp = testpoints[it["group"]]
        for name, desc in zip(tp["Testpoints"], tp["Testpoint Description"]):
            jev.append({
                "req_id": f"jev-unigen-{it['asset_id']}-{name}", "wording": "unigen", "asset_id": it["asset_id"],
                "unit": name, "criterion": UNIGEN_CRITERION[name], "kind": "noul",
                "state_before": f"The prompt for the generated image is: 「{it['prompt']}」\n\nThe generated image:\n",
                "state_after": "",
                "question": (f"Checkpoint \"{name}\": {unigen.EXPLANATION_DICT_EN[name]}. "
                             f"Its description for this prompt: {desc}. Does the generated image satisfy this "
                             f"checkpoint in terms of its visual alignment with the prompt?"),
                "options": None})
        for mode, mod in (("qib_original", qib_orig), ("qib_mine", qib_mine)):
            for (l1, l2, l3), crit in QIB_FACETS.items():
                pairs = by_pillar[l1]
                checklist = mod.DIM_TO_CHECKLIST[l1] if mode == "qib_original" else mod.build_checklist(l1, pairs)
                user = mod.USER_PROMPT_TEMPLATE.format(prompt=it["prompt"], level1_dim=l1, format_checklist=checklist)
                user = user.split("# Output Format", 1)[0].rstrip()  # JEV answers through options, not JSON
                before, after = user.split("<image>", 1)
                line = next(l for l in checklist.splitlines() if l.startswith(f"- {l3}:"))
                jev.append({
                    "req_id": f"jev-{mode}-{it['asset_id']}-{l3.replace(' ', '_').replace('/', '_')}",
                    "wording": mode, "asset_id": it["asset_id"], "unit": f"{l1} / {l2} / {l3}", "criterion": crit,
                    "kind": "choice", "state_before": mod.SYSTEM_PROMPT + "\n\n" + before, "state_after": after,
                    "question": f"Which score does the checklist item \"{l3}\" receive? {line[2:]}",
                    "options": QIB_OPTIONS, "option_text": QIB_OPTION_TEXT})
    write("jev.jsonl", jev)

    print(f"{len(items)} items | qjudger {len(qj)} | unigen {len(ug)} | jev {len(jev)} decisions per size and run")


if __name__ == "__main__":
    main()
