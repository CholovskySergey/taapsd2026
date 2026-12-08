"""Print Table 1 of the TAAPSD 2026 thesis from results/analysis.json (written by postprocess.py).

python table1.py [--results results]

Columns, per judge configuration (Jev rows at 448 px):
  designers %   share of designer-ordered image pairs (same prompt) that the judge orders the same way,
                marks averaged over the 10 runs (analysis.json: human_pair_acc), per criterion
  stable %      share of image marks whose 10 runs span at most 0.05 (identical_share), mean of the 3 criteria
  tau run 0     Kendall tau of each run's image ranking vs run 0 (rank_tau_vs_run0), mean of the 3 criteria
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CRITERIA = ["typography", "color", "spatial"]
ROWS = [  # (judge, wording, config key in analysis.json)
    ("Qwen-Image-Bench (Q-Judger)", "original", "qjudger|original|1024"),
    ("Qwen-Image-Bench (Q-Judger)", "restricted", "qjudger|mine|1024"),
    ("UniGenBench++", "test points", "unigen|unigen|orig"),
    ("JEV-27B-VL", "test points", "jev|unigen|448"),
    ("JEV-27B-VL", "QIB original", "jev|qib_original|448"),
    ("JEV-27B-VL", "QIB restricted", "jev|qib_mine|448"),
    ("TypeSafe Jev 1.14", "test points", "typesafe|unigen|448"),
    ("TypeSafe Jev 1.14", "QIB original", "typesafe|qib_original|448"),
    ("TypeSafe Jev 1.14", "QIB restricted", "typesafe|qib_mine|448"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(HERE / "results"))
    args = ap.parse_args()
    per_config = json.loads((Path(args.results) / "analysis.json").read_text(encoding="utf-8"))["per_config"]

    head = ["judge", "wording", "typography %", "color %", "spatial %", "stable %", "tau run 0"]
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for judge, wording, key in ROWS:
        pc = per_config[key]
        agree = [f"{100 * pc[c]['human_pair_acc']:.0f}" for c in CRITERIA]
        stable = 100 * sum(pc[c]["identical_share"] for c in CRITERIA) / len(CRITERIA)
        tau = sum(pc[c]["rank_tau_vs_run0"] for c in CRITERIA) / len(CRITERIA)
        print("| " + " | ".join([judge, wording, *agree, f"{stable:.0f}", f"{tau:.2f}"]) + " |")


if __name__ == "__main__":
    main()
