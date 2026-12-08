# TAAPSD 2026: repeatability of automatic image judges

Code, image IDs and evaluation results for the thesis «Порівняльний аналіз сучасних моделей оцінки якості зображень» (S. Cholovskyi), TAAPSD 2026.

## Summary

<!-- To be written by the authors. -->

## Conference

| | |
|---|---|
| Conference | 17th International Scientific Conference «Теоретичні та прикладні аспекти побудови програмних систем» (TAAPSD 2026) |
| Dates and place | 25–26 November 2026, National University of Kyiv-Mohyla Academy, Kyiv |
| Website | https://taapsd.ukma.edu.ua |
| Thesis | С. Чоловський (S. Cholovskyi), «Порівняльний аналіз сучасних моделей оцінки якості зображень», 2 pages, Ukrainian with an English abstract: [paper/TAAPSD2026_Cholovskyi_thesis.pdf](paper/TAAPSD2026_Cholovskyi_thesis.pdf) |
| Proceedings | electronic collection of the theses, to be published on the conference website by the end of 2026 |
| Citation | [CITATION.cff](CITATION.cff) |

The PDF is a rendering of the submitted .docx with the phone number removed from the contact line; nothing else is changed.

## What was run

100 images from [TASTE](https://huggingface.co/datasets/purvanshi/TASTE) (descriptions track, revision `731a7f5`): 25 prompts × 4 generators (FLUX.2 [max], GPT Image 1.5, Nano Banana 2, Seedream 5.0 Lite). For every prompt, 5 designers ranked its 4 images on typography, colour accuracy and spatial accuracy. Each judge scored every image on these three criteria 10 times.

| Judge | Model | Wordings | Image size | Records (10 runs) |
|---|---|---|---|---|
| Qwen-Image-Bench (Q-Judger) | [Qwen/Qwen-Image-Bench](https://github.com/QwenLM/Qwen-Image-Bench), vLLM instead of ms-swift (same weights, prompt and decoding) | original (full pillar checklist), restricted (requested items only) | long side > 1024 → 1024 × 1024, as in its `judge.py` | 4,000 requests, 17 unparsed |
| UniGenBench++ offline judge | CodeGoat24/UniGenBench-EvalModel-qwen3vl-32b-v1, vLLM | its test points ([experiment/unigen_testpoints.json](experiment/unigen_testpoints.json), written for these prompts) | original | 1,000 requests |
| JEV-27B-VL | [autotrust/JEV-27B-VL](https://huggingface.co/autotrust/JEV-27B-VL), its own `serve.sh` | UniGen test points (yes/no); Qwen-Image-Bench original and restricted items (0/1/2/N/A) | original and 448 px | 30,640 decisions |
| TypeSafe Jev | hosted API, model `jev-1.14.0` | same as JEV-27B-VL | original capped at 1568 px, and 448 px | 30,640 decisions |

Decoding: run 0 uses each benchmark's own decoding (greedy for Q-Judger and UniGen); runs 1–9 sample at temperature 0.3 with seed = run number. Jev has no sampling: every run is the same single forward pass. The thesis table reports Jev at 448 px.

The vLLM judges ran on one A100 SXM 80 GB (RunPod; vLLM 0.33.0, torch 2.14.0+cu130, Python 3.12) on 2026-11-07, TypeSafe from a laptop the same day. The 17 unparsed Q-Judger answers (restricted wording, reasoning cut at 4,096 tokens) are kept in the raw files and left out of the marks.

## Image IDs

| File | Content |
|---|---|
| [selection/selection.json](selection/selection.json) | the 100 TASTE `asset_id`s |
| [selection/selection.csv](selection/selection.csv) | per image: `asset_id`, generator, TASTE track and prompt group, image path in TASTE, size, TASTE prompt IDs per criterion, prompt |
| [experiment/inputs/items.json](experiment/inputs/items.json) | per image: the prompt as sent to the judges, input files per size and their sha256 |

## Layout

| Path | Content |
|---|---|
| `paper/` | the thesis as submitted to TAAPSD 2026 (PDF) |
| `fetch_taste.py` | downloads TASTE at the pinned revision, checks the 100 images against `items.json`, makes thumbnails |
| `webui/` | image picker: `prepare.py` builds `data.json` (TASTE prompts, designer rankings) from a TASTE snapshot; `server.py` serves the picker |
| `experiment/build_inputs.py` | builds every judge request (`inputs/requests/*.jsonl`) and the resized images |
| `experiment/vendor/` | prompt and parsing code copied from Qwen-Image-Bench and UniGenBench, with their licences ([vendor/README.md](experiment/vendor/README.md)) |
| `experiment/pod/` | pod setup, vLLM servers, judge runner |
| `experiment/run_typesafe.py` | TypeSafe API runner |
| `experiment/postprocess.py` | raw answers → `results/marks.csv` and `results/analysis.json` |
| `experiment/table1.py` | the thesis table from `results/analysis.json` |
| `experiment/results/` | all raw answers, marks, statistics and timing |
| `experiment/logs/` | pod setup, vLLM server and run logs |
| `results_ui/` | local viewer of the results: summary, judge vs judge, images, timing |

## Results files

| File | Content |
|---|---|
| `results/<judge>/<size>/run_XX.jsonl` | one line per request (Q-Judger, UniGen) or per decision (Jev): `req_id`, `wording`, `asset_id`, `run`, `decoding`, `unit`, `criterion`, raw response, `parsed`, `parse_ok`, latency, tokens, timestamps. Q-Judger's folder is named `orig`, its images are the 1024 px ones |
| `results/typesafe/<size>/requests_run_XX.jsonl` | raw TypeSafe responses, one per (image, wording) request |
| `results/marks.csv` | 44,964 marks in [0, 1], one per judge, wording, size, run, image and criterion, with the designers' mean rank; definitions in the docstring of `postprocess.py` |
| `results/analysis.json` | per configuration and criterion: mean mark, run SD, share of stable marks, Kendall τ vs run 0, agreement with designers; judge vs judge; timing |
| `results/timing.jsonl` | one line per batch: requests, wall time, tokens, concurrency |

## Reproducing

```
pip install -r requirements.txt
cd experiment
python table1.py         # the thesis table
python postprocess.py    # rebuilds results/marks.csv and results/analysis.json from the raw answers
```

Both outputs of `postprocess.py` come out identical to the committed ones, so `git status` stays clean.

Viewer (needs the images, about 230 MB):

```
python fetch_taste.py
python experiment/build_inputs.py    # resized judge inputs; rewrites experiment/inputs/, identical with Pillow 13.0.0
python results_ui/server.py          # http://127.0.0.1:8770
```

Running the judges again: build the inputs first (`fetch_taste.py`, `build_inputs.py`, locally or on the pod), then, with the repository at `/root/ij` on a GPU pod:

```
bash experiment/pod/setup.sh         # vLLM, the three models; fetch_orig.py checks the inputs' sha256
cd experiment/pod
bash serve.sh jev     && python run_judges.py --judge jev     --inputs ../inputs --out ../results --sizes orig,448 --concurrency 8   --merge-sampled-runs
bash serve.sh qjudger && python run_judges.py --judge qjudger --inputs ../inputs --out ../results --concurrency 128 --merge-sampled-runs
bash serve.sh unigen  && python run_judges.py --judge unigen  --inputs ../inputs --out ../results --concurrency 32  --merge-sampled-runs
cd ..
python run_typesafe.py --key-file <file with a TypeSafe API key> --sizes ts,448 --concurrency 4
```

TypeSafe's hosted Jev is not deterministic: its repeated runs differ slightly (probabilities are rounded to 2 decimals).

## Licences

Code and results: MIT ([LICENSE](LICENSE)). The thesis PDF in `paper/` is not covered by the MIT licence. `experiment/vendor/` keeps the upstream licences: Apache-2.0 (Qwen-Image-Bench) and CC BY 4.0 (UniGenBench, © 2025 Tencent). Prompts, designer rankings and image IDs come from TASTE (MIT, © 2026 Lica); the images themselves are not in this repository.
