#!/usr/bin/env bash
# Serves the open model at http://localhost:8000/v1, or the trained version if ADAPTER is set.
#   WEBPILOT_OPEN_KEY=... bash serve.sh
#   WEBPILOT_OPEN_KEY=... ADAPTER=/path/to/adapter bash serve.sh    (model name: webpilot)
#   ... TRAINING=1 ADAPTER=... bash serve.sh    during training/grpo.py on a GPU with 80 GB
set -euo pipefail
: "${WEBPILOT_OPEN_KEY:?choose a long random key first}"

export VLLM_API_KEY="$WEBPILOT_OPEN_KEY"  # not on the command line, where others could read it
options=()
if [[ -n "${ADAPTER:-}" ]]; then
  options+=(--enable-lora --max-lora-rank 16 --lora-modules "webpilot=$ADAPTER")
fi
seqs=2 memory=0.92
if [[ -n "${TRAINING:-}" ]]; then
  # Lets anyone with the key load files from this computer, so only for the training.
  export VLLM_ALLOW_RUNTIME_LORA_UPDATING=True
  seqs=8 memory=0.4  # the rest is for the training itself
fi

# Reachable only from the computer itself. Connect through an SSH tunnel, see docs/open_model.md.
exec vllm serve "${MODEL:-Qwen/Qwen3-VL-8B-Instruct}" \
  --host "${HOST:-127.0.0.1}" --port 8000 \
  --dtype bfloat16 \
  --max-model-len 12288 \
  --max-num-seqs "$seqs" \
  --gpu-memory-utilization "$memory" \
  --limit-mm-per-prompt '{"image": 1, "video": 0}' \
  "${options[@]}"
