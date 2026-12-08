"""Turn raw judge results into marks and comparison statistics.

python postprocess.py        (reads results/, inputs/, ../webui/data.json; writes results/marks.csv, results/analysis.json)

Mark = one number in [0, 1] per (judge config, run, image, criterion):
  qjudger            mean of the criterion's facets, Qwen-Image-Bench mapping 0/1/2 -> 0/0.6/1, N/A skipped
  unigen             mean of the criterion's test points (0/1)
  jev/typesafe UniGen wording   mean P(yes) of the criterion's test points
  jev/typesafe QIB wordings     per facet, probability-weighted 0/0.6/1 over the non-N/A options; N/A argmax skipped
"""
import csv
import json
import math
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import mean, pstdev

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
CRITERIA = ["typography", "color", "spatial"]
HUMAN_DIM = {"typography": "typography", "color": "color_accuracy", "spatial": "spatial_accuracy"}
QIB_FACET_CRIT = {"Text Accuracy": "typography", "Text Layout": "typography", "Font": "typography",
                  "Color": "color", "2D Space": "spatial", "3D Space": "spatial"}
QIB_VALUE = {"0 (Fail)": 0.0, "1 (Pass)": 0.6, "2 (Excel)": 1.0}
IDENTICAL_TOL = 0.05  # runs count as identical when an image's mark spans at most this much (max - min, scale 0-1)


def config_key(r):
    size = {"qjudger": "1024", "unigen": "orig"}.get(r["judge"], r["size"])
    return f"{r['judge']}|{r['wording']}|{size}"


def unit_values(r):
    """Yield (unit, criterion, value or None) for one result line."""
    p = r.get("parsed")
    if not p:
        return
    if r["judge"] == "qjudger":
        for facet, s in p["facets"].items():
            if facet in QIB_FACET_CRIT:
                yield facet, QIB_FACET_CRIT[facet], None if s["mapped"] is None else s["mapped"] / 100
    elif r["judge"] == "unigen":
        crit = {"Text Generation": "typography", "Attribute - Color": "color"}
        for tp, s in p["score"].items():
            yield tp, crit.get(tp, "spatial"), float(s)
    elif r["wording"] == "unigen":
        yield r["unit"], r["criterion"], float(p["probabilities"].get("true", 0.0))
    else:
        probs = p["probabilities"]
        if max(probs, key=probs.get) == "N/A":
            yield r["unit"], r["criterion"], None
        else:
            w = sum(probs.get(k, 0.0) for k in QIB_VALUE)
            yield r["unit"], r["criterion"], (sum(probs.get(k, 0.0) * v for k, v in QIB_VALUE.items()) / w) if w else None


def kendall_tau(x, y):
    """Kendall tau-b; None when either side is constant."""
    n_c = n_d = t_x = t_y = 0
    for i, j in combinations(range(len(x)), 2):
        dx, dy = x[i] - x[j], y[i] - y[j]
        if dx == 0 and dy == 0:
            continue
        if dx == 0:
            t_x += 1
        elif dy == 0:
            t_y += 1
        elif (dx > 0) == (dy > 0):
            n_c += 1
        else:
            n_d += 1
    denom = math.sqrt((n_c + n_d + t_x) * (n_c + n_d + t_y))
    return (n_c - n_d) / denom if denom else None


def mean_or_none(xs):
    xs = [x for x in xs if x is not None]
    return mean(xs) if xs else None


def main():
    global RES
    if len(sys.argv) > 2 and sys.argv[1] == "--results":
        RES = Path(sys.argv[2])
    items = {it["asset_id"]: it for it in json.loads((HERE / "inputs/items.json").read_text(encoding="utf-8"))}
    data = json.loads((HERE.parent / "webui/data.json").read_text(encoding="utf-8"))
    groups = defaultdict(list)
    for a, it in items.items():
        groups[it["group"]].append(a)

    # human: mean designer rank (1 best .. 4 worst) and per-designer ranks
    human = {a: {c: data["images"][str(a)]["mean_rank"][HUMAN_DIM[c]] for c in CRITERIA} for a in items}
    designer = {a: {c: dict(data["images"][str(a)]["ranks"][HUMAN_DIM[c]]) for c in CRITERIA} for a in items}

    # ---- marks
    units = defaultdict(list)  # (cfg, run, asset, crit) -> values
    for f in sorted(RES.glob("*/*/run_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if "error" in r:
                continue
            for _, crit, v in unit_values(r):
                units[(config_key(r), r["run"], r["asset_id"], crit)].append(v)
    marks = {k: mean_or_none(v) for k, v in units.items()}
    with open(RES / "marks.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["judge", "wording", "size", "run", "asset_id", "group", "model", "criterion", "mark", "n_units",
                    "human_mean_rank"])
        for (cfg, run, a, crit), m in sorted(marks.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3])):
            j, wd, sz = cfg.split("|")
            w.writerow([j, wd, sz, run, a, items[a]["group"], items[a]["model"], crit,
                        "" if m is None else round(m, 4), len(units[(cfg, run, a, crit)]), human[a][crit]])

    configs = sorted({k[0] for k in marks})
    runs = {c: sorted({k[1] for k in marks if k[0] == c}) for c in configs}
    get = lambda c, run, a, crit: marks.get((c, run, a, crit))

    def avg_mark(c, a, crit, which="all"):
        rs = runs[c] if which == "all" else [0]
        return mean_or_none([get(c, r, a, crit) for r in rs])

    analysis = {"configs": configs, "criteria": CRITERIA, "runs": runs, "per_config": {}, "pairwise": {}}
    for c in configs:
        pc = {}
        for crit in CRITERIA:
            # robustness across runs
            stds, identical, flips, taus = [], 0, [], []
            for a in items:
                vals = [get(c, r, a, crit) for r in runs[c]]
                vals = [v for v in vals if v is not None]
                if len(vals) > 1:
                    stds.append(pstdev(vals))
                    identical += max(vals) - min(vals) <= IDENTICAL_TOL
            for g, assets in groups.items():
                base = [get(c, 0, a, crit) for a in assets]
                for r in runs[c][1:]:
                    other = [get(c, r, a, crit) for a in assets]
                    if None not in base and None not in other:
                        t = kendall_tau(base, other)
                        if t is not None:
                            taus.append(t)
            # agreement with designers, within each prompt (4 images)
            human_tau, pair_hits, pair_n = {"all": [], "run0": []}, {"all": 0.0, "run0": 0.0}, {"all": 0, "run0": 0}
            pair_ties = {"all": 0, "run0": 0}
            soft_hits, soft_tau = {"all": 0, "run0": 0}, {"all": [], "run0": []}
            for g, assets in groups.items():
                for which in ("all", "run0"):
                    jm = [avg_mark(c, a, crit, which) for a in assets]
                    if None in jm:
                        continue
                    t = kendall_tau(jm, [-human[a][crit] for a in assets])
                    if t is not None:
                        human_tau[which].append(t)
                    # soft (non-strict) tau: over pairs the designers' mean rank orders, the judge agrees when
                    # mark(better) >= mark(worse), i.e. a judge tie counts as agreement; (agree - disagree) / pairs
                    agree = disagree = 0
                    for i, k in combinations(range(len(assets)), 2):
                        hi, hk = human[assets[i]][crit], human[assets[k]][crit]
                        if hi == hk:
                            continue
                        b, w = (i, k) if hi < hk else (k, i)
                        if jm[b] >= jm[w]:
                            agree += 1
                        else:
                            disagree += 1
                    if agree + disagree:
                        soft_tau[which].append((agree - disagree) / (agree + disagree))
                    for i, k in combinations(range(len(assets)), 2):
                        ai, ak = assets[i], assets[k]
                        votes = sum(1 for ev, rk in designer[ai][crit].items() if rk < designer[ak][crit].get(ev, 9))
                        nd = len(designer[ai][crit])
                        if votes * 2 == nd:
                            continue
                        human_prefers_i = votes * 2 > nd
                        pair_n[which] += 1
                        if jm[i] == jm[k]:
                            pair_hits[which] += 0.5
                            pair_ties[which] += 1
                            soft_hits[which] += 1
                        elif (jm[i] > jm[k]) == human_prefers_i:
                            pair_hits[which] += 1
                            soft_hits[which] += 1
            pc[crit] = {
                "n_images": sum(1 for a in items if avg_mark(c, a, crit) is not None),
                "mean_mark": mean_or_none([avg_mark(c, a, crit) for a in items]),
                "run_std": mean(stds) if stds else None,
                "identical_share": identical / len(stds) if stds else None,
                "rank_tau_vs_run0": mean(taus) if taus else None,
                "human_tau": mean(human_tau["all"]) if human_tau["all"] else None,
                "human_tau_run0": mean(human_tau["run0"]) if human_tau["run0"] else None,
                "human_pair_acc": pair_hits["all"] / pair_n["all"] if pair_n["all"] else None,
                "human_pair_acc_run0": pair_hits["run0"] / pair_n["run0"] if pair_n["run0"] else None,
                "human_pairs": pair_n["all"],
                # tau-b is undefined when a judge gives a prompt's 4 images one mark; those prompts drop out
                "human_tau_n": len(human_tau["all"]),
                "human_tau_run0_n": len(human_tau["run0"]),
                # judge ties count as half a hit in human_pair_acc
                "human_pair_ties": pair_ties["all"] / pair_n["all"] if pair_n["all"] else None,
                "human_pair_ties_run0": pair_ties["run0"] / pair_n["run0"] if pair_n["run0"] else None,
                # soft inequality (>=): a judge tie counts as agreement instead of half
                "human_pair_acc_soft": soft_hits["all"] / pair_n["all"] if pair_n["all"] else None,
                "human_pair_acc_soft_run0": soft_hits["run0"] / pair_n["run0"] if pair_n["run0"] else None,
                "human_tau_soft": mean(soft_tau["all"]) if soft_tau["all"] else None,
                "human_tau_soft_run0": mean(soft_tau["run0"]) if soft_tau["run0"] else None,
                "human_tau_soft_n": len(soft_tau["all"]),
                "human_tau_soft_run0_n": len(soft_tau["run0"]),
            }
        analysis["per_config"][c] = pc

    for c1, c2 in combinations(configs, 2):
        pw = {}
        for crit in CRITERIA:
            within = []
            for g, assets in groups.items():
                x = [avg_mark(c1, a, crit) for a in assets]
                y = [avg_mark(c2, a, crit) for a in assets]
                if None not in x and None not in y:
                    t = kendall_tau(x, y)
                    if t is not None:
                        within.append(t)
            both = [a for a in items if avg_mark(c1, a, crit) is not None and avg_mark(c2, a, crit) is not None]
            pw[crit] = {"within_prompt_tau": mean(within) if within else None,
                        "within_n": len(within),
                        "global_tau": kendall_tau([avg_mark(c1, a, crit) for a in both],
                                                  [avg_mark(c2, a, crit) for a in both]) if len(both) > 2 else None,
                        "n": len(both)}
        analysis["pairwise"][f"{c1}||{c2}"] = pw

    timing = [json.loads(l) for l in (RES / "timing.jsonl").read_text(encoding="utf-8").splitlines()] \
        if (RES / "timing.jsonl").exists() else []
    analysis["timing"] = timing
    (RES / "analysis.json").write_text(json.dumps(analysis, indent=1), encoding="utf-8")
    print(f"{len(marks)} marks, {len(configs)} configs -> results/marks.csv, results/analysis.json")


if __name__ == "__main__":
    main()
