#!/bin/bash
# Submit an experiment:  scripts/slurm/submit.sh <partition> <gpus> <plan> <config> <output-name> [sbatch opts...] [-- run args...]
#   partitions: gpu_test (ydu_lab), gpu_requeue (ydu_lab), kempner_requeue (kempner_ydu_lab)
#   e.g. scripts/slurm/submit.sh gpu_test 1 smoke configs/tiers-smoke.yaml smoke -- --limit 2 --workers 16
set -euo pipefail
PART=${1:?partition}; NGPU=${2:?gpus}; PLAN=${3:?plan}; CONFIG=${4:?config}; NAME=${5:?name}; shift 5
SB=(); while [ $# -gt 0 ] && [ "$1" != "--" ]; do SB+=("$1"); shift; done; [ "${1:-}" = "--" ] && shift
case "$PART" in
  gpu_test)        ACCT=ydu_lab;         CONS=(--time=04:00:00 --cpus-per-task=$((NGPU * 7))) ;;   # < 8 cores per GPU
  gpu_requeue)     ACCT=ydu_lab;         CONS=(--time=24:00:00 --constraint="h100|h200|a100" --exclude=holygpu8a19102,holygpu7c2313) ;;
  kempner_requeue) ACCT=kempner_ydu_lab; CONS=(--time=24:00:00 --constraint="h100|h200|a100" --exclude=holygpu8a19102,holygpu7c2313) ;;
  *) echo "partition $PART not allowed (gpu_test, gpu_requeue, kempner_requeue)" >&2; exit 1 ;;
esac
CODE=/n/home08/alaprevotte/explore/multiagentsafety
mkdir -p /n/lab_storage/ydu_lab/alaprevo/multiagentsafety/logs
cd "$CODE"
sbatch --parsable -A "$ACCT" -p "$PART" --gpus-per-node="$NGPU" "${CONS[@]}" --job-name="bra-$NAME" \
  --export=ALL "${SB[@]}" scripts/slurm/job.sh "$PLAN" "$CONFIG" "$NAME" "$@"
