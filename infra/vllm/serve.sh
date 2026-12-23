#!/usr/bin/env bash
# Serves the open model at http://localhost:8000/v1, or the trained version if ADAPTER is set.
#   WEBPILOT_OPEN_KEY=... bash serve.sh
#   WEBPILOT_OPEN_KEY=... ADAPTER=/path/to/adapter bash serve.sh    (model name: webpilot)
set -euo pipefail
: "${WEBPILOT_OPEN_KEY:?choose a long random key first}"

export VLLM_API_KEY="$WEBPILOT_OPEN_KEY"  # not on the command line, where others could read it
options=()
if [[ -n "${ADAPTER:-}" ]]; then
  options+=(--enable-lora --max-lora-rank 16 --lora-modules "webpilot=$ADAPTER")
fi

# Reachable only from the computer itself. Connect through an SSH tunnel, see docs/open_model.md.
exec vllm serve "${MODEL:-Qwen/Qwen3-VL-8B-Instruct}" \
  --host "${HOST:-127.0.0.1}" --port 8000 \
  --dtype bfloat16 \
  --max-model-len 12288 \
  --max-num-seqs 2 \
  --gpu-memory-utilization 0.92 \
  --limit-mm-per-prompt '{"image": 1, "video": 0}' \
  "${options[@]}"
