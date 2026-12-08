#!/usr/bin/env bash
# Start one judge server on :8000 and block until it answers.  bash serve.sh jev|unigen|qjudger
set -euo pipefail
source /root/ij/.venv/bin/activate
LOG=/root/ij/experiment/logs/server_$1.log
pkill -f "vllm|serve_decide" 2>/dev/null || true
sleep 5
case "$1" in
  jev)  # the model's own serve.sh: vLLM + LoRA decision head + POST /v1/decide, --max-num-seqs 8 required
    MODEL_DIR=/root/models/JEV-27B-VL MAX_MODEL_LEN=32768 PORT=8000 nohup bash /root/models/JEV-27B-VL/serve.sh > "$LOG" 2>&1 &
    HEALTH=http://127.0.0.1:8000/v1/decide/info ;;
  unigen)  # offline_eval_vllm_server.sh flags, one GPU instead of eight
    nohup vllm serve /root/models/unigen-32b --served-model-name QwenVL --trust-remote-code \
      --gpu-memory-utilization 0.92 --limit-mm-per-prompt.image 2 --max-model-len 20480 \
      --generation-config vllm --port 8000 > "$LOG" 2>&1 &
    HEALTH=http://127.0.0.1:8000/v1/models ;;
  qjudger)  # Q-Judger served by vLLM instead of ms-swift PtEngine (same weights, prompt and decoding parameters).
    # Prefix caching reuses system prompt + TASTE prompt + image across the 4 requests per image and across runs
    # (hybrid Qwen3.5 needs --mamba-cache-mode align for it); only 16 of 64 layers hold KV, so 128 sequences fit.
    # QJ_SPEC=1 adds prompt-lookup speculative decoding (identical greedy output; kept only if faster).
    SPEC=()
    [ "${QJ_SPEC:-0}" = 1 ] && SPEC=(--speculative-config '{"method": "ngram", "num_speculative_tokens": 4, "prompt_lookup_max": 4, "prompt_lookup_min": 2}')
    nohup vllm serve /root/models/qjudger --served-model-name qjudger \
      --gpu-memory-utilization 0.92 --limit-mm-per-prompt.image 1 --max-model-len 16384 \
      --enable-prefix-caching --mamba-cache-mode align --max-num-seqs 128 "${SPEC[@]}" \
      --generation-config vllm --port 8000 > "$LOG" 2>&1 &
    HEALTH=http://127.0.0.1:8000/v1/models ;;
  *) echo "unknown judge $1"; exit 1 ;;
esac
for i in $(seq 1 180); do
  curl -sf "$HEALTH" > /dev/null && { echo "$1 server ready after $((i * 10)) s"; exit 0; }
  sleep 10
done
echo "$1 server did not start; tail of $LOG:"; tail -40 "$LOG"; exit 1
