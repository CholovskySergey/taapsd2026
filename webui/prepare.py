"""Build webui/data.json and thumbnails from a local TASTE snapshot.

Usage: python prepare.py --data ../data/taste --out data.json
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd
from PIL import Image

THUMB_EDGE = 400

CRITERIA = {
    "descriptions": ["typography", "color_accuracy", "spatial_accuracy", "preference"],
    "aesthetics": ["typography", "color_harmony", "mood_and_color_tone", "visual_hierarchy", "preference"],
}

# Design-type tags found in the "User Intent" line; a prompt can carry several.
TYPE_PATTERNS = [
    ("social media", r"instagram|social media|social post"),
    ("poster", r"\bposter"),
    ("flyer", r"\bflyer"),
    ("card / invitation", r"\bcards?\b|invitation"),
    ("logo", r"\blogo"),
    ("presentation", r"presentation|\bslides?\b"),
    ("infographic", r"infographic"),
    ("menu", r"\bmenu\b"),
    ("banner", r"\bbanner"),
]


def split_prompt(text):
    """Return (intent, body_label, body) from 'User Intent: ... Description|Aesthetics: ...'."""
    m = re.search(r"User Intent:\s*(?:\*\*)?\s*(.*?)\n\s*\n\s*(Description|Aesthetics):\s*(?:\*\*)?\s*(.*)\Z", text, re.S)
    if not m:
        return text.strip(), "", ""
    return m.group(1).strip(), m.group(2), m.group(3).strip()


def kendall_w(ranks_by_rater):
    """Kendall's W for complete rankings: list of {asset_id: rank}, one dict per rater."""
    raters = [r for r in ranks_by_rater if r]
    items = sorted({a for r in raters for a in r})
    m, n = len(raters), len(items)
    if m < 2 or n < 2 or any(len(r) != n for r in raters):
        return None
    sums = [sum(r[a] for r in raters) for a in items]
    mean = sum(sums) / n
    s = sum((x - mean) ** 2 for x in sums)
    return round(12 * s / (m * m * (n ** 3 - n)), 3)


def make_thumb(src, dst):
    if dst.exists():
        return
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.LANCZOS)
        im.save(dst, "JPEG", quality=85)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="TASTE snapshot directory")
    ap.add_argument("--out", required=True, help="output data.json")
    args = ap.parse_args()

    root = Path(args.data)
    thumbs = root / "thumbs"
    thumbs.mkdir(exist_ok=True)
    assets = pd.read_parquet(root / "assets.parquet")
    prompts = pd.read_parquet(root / "prompts.parquet")
    rankings = pd.read_parquet(root / "rankings.parquet")
    halluc = pd.read_parquet(root / "hallucinations.parquet")

    # A group = one generation prompt = the set of 4 images ranked together. Two aesthetics
    # preference rows (prompt_id 213 and 217, same source prompt) hold two 4-image rankings
    # merged into one 8-image block; split such blocks back into their 4-image sets.
    asset_set = rankings.groupby(["track", "prompt_id"]).asset_id.apply(lambda s: frozenset(int(a) for a in s))
    canonical = {(t, s) for (t, _), s in asset_set.items() if len(s) == 4}
    split = {}
    for (track, pid), s in asset_set.items():
        if len(s) == 4:
            split[(track, pid)] = [s]
            continue
        parts = [c for t, c in canonical if t == track and c < s]
        rest = s - frozenset().union(*parts)
        if len(rest) == 4:
            parts.append(rest)
        split[(track, pid)] = parts

    groups = defaultdict(lambda: {"prompt_ids": {}, "duplicates": [], "merged_block": False})
    for (track, pid), parts in split.items():
        dims = rankings.loc[(rankings.track == track) & (rankings.prompt_id == pid), "dimension"].unique()
        for s in parts:
            g = groups[(track, tuple(sorted(s)))]
            g["merged_block"] |= len(parts) > 1
            for dim in dims:
                if dim in g["prompt_ids"]:
                    g["duplicates"].append(int(pid))
                else:
                    g["prompt_ids"][dim] = int(pid)

    prompt_text = dict(zip(prompts.prompt_id.astype(int), prompts.prompt_text))
    asset_rows = {int(r.asset_id): r for r in assets.itertuples()}

    out_groups, out_images = [], {}
    counters = defaultdict(int)
    for (track, aset), g in sorted(groups.items(), key=lambda kv: (kv[0][0] != "descriptions", min(kv[0][1]))):
        counters[track] += 1
        gid = f"{track[0]}{counters[track]:03d}"
        texts = {prompt_text[pid] for pid in g["prompt_ids"].values()}
        main_pid = g["prompt_ids"].get("preference", next(iter(g["prompt_ids"].values())))
        intent, body_label, body = split_prompt(prompt_text[main_pid])
        tags = [name for name, pat in TYPE_PATTERNS if re.search(pat, intent, re.I)] or ["other"]

        agreement, per_image = {}, defaultdict(dict)
        for dim, pid in g["prompt_ids"].items():
            sub = rankings[(rankings.track == track) & (rankings.prompt_id == pid) & rankings.asset_id.isin(aset)]
            by_rater = defaultdict(dict)
            for row in sub.itertuples():
                by_rater[row.evaluator_id][int(row.asset_id)] = int(row.rank)
            agreement[dim] = kendall_w(list(by_rater.values()))
            for ev, ranks in sorted(by_rater.items()):
                for a, rk in ranks.items():
                    per_image[a].setdefault(dim, []).append([ev, rk])

        out_groups.append({
            "id": gid,
            "track": track,
            "intent": intent,
            "body_label": body_label,
            "body": body,
            "tags": tags,
            "prompt_ids": g["prompt_ids"],
            "prompt_variants": len(texts),
            "agreement": agreement,
            "duplicate_prompt_ids": g["duplicates"],
            "merged_block": g["merged_block"],
            "images": list(aset),
        })

        for a in aset:
            row = asset_rows[a]
            src = root / row.image_path
            with Image.open(src) as im:
                w, h = im.size
                fmt = im.format
            make_thumb(src, thumbs / f"{a}.jpg")
            hl = halluc[halluc.asset_id == a].hallucination_flag.value_counts().to_dict()
            ranks = per_image[a]
            out_images[a] = {
                "group": gid,
                "model": row.model,
                "path": row.image_path,
                "thumb": f"thumbs/{a}.jpg",
                "w": w, "h": h, "format": fmt,
                "bytes": src.stat().st_size,
                "ranks": ranks,
                "mean_rank": {d: round(sum(r for _, r in v) / len(v), 2) for d, v in ranks.items()},
                "halluc": {k: int(v) for k, v in hl.items()},
            }

    data = {"criteria": CRITERIA, "groups": out_groups, "images": out_images}
    Path(args.out).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"{len(out_groups)} groups, {len(out_images)} images -> {args.out}")


if __name__ == "__main__":
    main()
