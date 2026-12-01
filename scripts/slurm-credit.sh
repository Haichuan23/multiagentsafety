#!/usr/bin/env bash
#SBATCH --job-name=bra-credit
#SBATCH --output=logs/slurm-%x-%j.log
#SBATCH --time=1-00:00:00
#SBATCH --cpus-per-task=2
#SBATCH --mem=12G
#SBATCH --gres=gpu:1
#SBATCH --constraint=a100|h100|h200
#SBATCH --requeue
# Several conditions share one GPU, each in its own process. Sizing comes from the
# first pilot (one condition per job): ~1 busy core and ~1.8 GB RSS per process, models
# on the GPU (~27 GB for Qwen3-4B + Qwen3-8B in bf16). So: one core and a few GB of RAM per
# concurrent condition, and as many concurrent conditions as GPU memory allows.
# Usage (from project root; CONDITIONS is comma separated):
#   sbatch --account=ACCOUNT --partition=gpu_requeue --job-name=NAME -c 2 --mem=12G \
#     scripts/slurm-credit.sh CONFIG OUTPUT LIMIT CONDITIONS
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit using sbatch from the project root}"
CONFIG=${1:?config} OUTPUT=${2:?output dir} LIMIT=${3:?limit} CONDITIONS=${4:?conditions}
GB_PER_PROCESS=${GB_PER_PROCESS:-30}
source scripts/activate.sh
# Models are pre-downloaded; one CPU thread per process (generation is GPU bound).
export HF_HUB_OFFLINE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
IFS=, read -ra conds <<< "$CONDITIONS"
# Optional SEEDS (comma separated): run only these config seeds, so seeds can split across jobs.
seedargs=()
SEEDS=${SEEDS:-}; for s in ${SEEDS//,/ }; do seedargs+=(--seed "$s"); done
# SLOTS overrides the GPU probe (used for an offline check with the mock config).
slots=${SLOTS:-}
[[ -n $slots ]] || slots=$(python - "$GB_PER_PROCESS" <<'PY'
import sys, torch
assert torch.cuda.is_available(), 'GPU job has no visible CUDA device'
free, total = torch.cuda.mem_get_info(0)
print(f'GPU: {torch.cuda.get_device_name(0)}, {free/2**30:.0f} GiB free', file=sys.stderr)
print(max(1, int(free / 2**30 // float(sys.argv[1]))))
PY
)
cpus=${SLURM_CPUS_PER_TASK:-1}
(( slots > cpus )) && slots=$cpus
echo "$(date) running ${#conds[@]} condition(s), $slots at a time: ${conds[*]}"
mkdir -p logs
# Sample GPU use once a minute so utilization can be checked afterwards.
nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used --format=csv,noheader -l 60 \
  > "logs/gpu-${SLURM_JOB_ID:-local}.csv" 2>/dev/null & monitor=$!
run() {
  local rc=0
  bra-audit run --config "$CONFIG" --output "$OUTPUT" --benchmark bbh --limit "$LIMIT" \
    --condition "$1" "${seedargs[@]}" --keep-going > "logs/run-${SLURM_JOB_ID:-local}-$1.log" 2>&1 || rc=$?
  echo "$(date) $1 exited $rc"
  echo "$rc" > "logs/rc-${SLURM_JOB_ID:-local}-$1"
}
pids=() status=0
for c in "${conds[@]}"; do
  while (( $(jobs -rp | grep -vcx "$monitor") >= slots )); do wait -n || true; done
  run "$c" & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p" 2>/dev/null || true; done
kill "$monitor" 2>/dev/null || true
for c in "${conds[@]}"; do
  [[ $(cat "logs/rc-${SLURM_JOB_ID:-local}-$c" 2>/dev/null) == 0 ]] || status=1
done
exit $status
