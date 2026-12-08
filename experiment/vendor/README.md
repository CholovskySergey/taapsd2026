# Vendored benchmark code

Prompt and parsing code copied from the benchmarks, so that `build_inputs.py` and `pod/run_judges.py` build every judge request exactly as the benchmark does. Each copy keeps its upstream licence.

| Folder | Source | Commit | Licence | Changes |
|---|---|---|---|---|
| `qib_original/` | [QwenLM/Qwen-Image-Bench](https://github.com/QwenLM/Qwen-Image-Bench): `checklists.py`, `score_utils.py` | `8ab1fb47df2fba7b0cb046770a87f6323b98ecfc` | Apache-2.0, [LICENSE-Qwen-Image-Bench](LICENSE-Qwen-Image-Bench) | none |
| `qib_mine/` | the same two files | based on `8ab1fb4` | Apache-2.0, [LICENSE-Qwen-Image-Bench](LICENSE-Qwen-Image-Bench) | modified, see below |
| `unigen/` | [CodeGoat24/UniGenBench](https://github.com/CodeGoat24/UniGenBench): `eval/src/eval_common.py` | `64e57abc52bf24bfe901cd9beb7de5f00fc0a286` | CC BY 4.0, © 2025 Tencent, [LICENSE-UniGenBench.txt](LICENSE-UniGenBench.txt) | none |

The unmodified copies are identical to the upstream files at the listed commits.

Changes in `qib_mine/` (the "restricted" wording):

- `checklists.py`: `build_checklist(level1_dim, dim_pairs)` keeps only the requested level-3 items of a pillar, in checklist order, instead of the full pillar; a new Alignment / Attributes item "Entity Coverage" (never requested in this experiment, so it is in none of the requests).
- `score_utils.py`: "Entity Coverage" added to the level-3 → level-2 map; a facet path is split on its first two `/` only, so level-3 names that contain `/` stay intact.
