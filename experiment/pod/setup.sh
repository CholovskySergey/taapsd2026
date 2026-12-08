#!/usr/bin/env bash
# One-time pod setup: venv with vLLM, the three judge models, the original TASTE images.
# Run from /root/ij/experiment/pod inside tmux:  bash setup.sh 2>&1 | tee ../logs/setup.log
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p ../logs /root/models

python3 -m pip install -q uv
[ -d /root/ij/.venv ] || uv venv --python 3.12 /root/ij/.venv
source /root/ij/.venv/bin/activate
uv pip install -q vllm aiohttp pandas tqdm pillow "huggingface_hub[hf_transfer]"
python -c "import vllm, torch; print('vllm', vllm.__version__, 'torch', torch.__version__, 'cuda', torch.cuda.is_available())"

export HF_HUB_ENABLE_HF_TRANSFER=1
download() { hf download "$1" --local-dir "/root/models/$2" > "../logs/download_$2.log" 2>&1 && echo "downloaded $1"; }
download autotrust/JEV-27B-VL JEV-27B-VL &
download CodeGoat24/UniGenBench-EvalModel-qwen3vl-32b-v1 unigen-32b &
download Qwen/Qwen-Image-Bench qjudger &

python fetch_orig.py ../inputs
wait
du -sh /root/models/*
echo SETUP_DONE
