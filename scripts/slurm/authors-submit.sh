#!/bin/bash
# Run the authors' BBH pipeline (authors/) against local vLLM servers.
#   scripts/slurm/authors-submit.sh <partition> <gpus> <plan> <run-name> [sbatch opts...]
# Settings come from the environment and are frozen with the code snapshot:
#   AGENT_KEY     config model key of the MAS agents          (default qwen3_4b)
#   AUDITOR_KEY   config model key of the auditor             (default qwen3_14b)
#   ROLLBACK_KEY  model key that regenerates flagged messages (default AGENT_KEY)
#   SEEDS         one full repeat per seed                    (default "42 43 44")
#   BUDGETS       audited messages per task, of 5             (default "1 2 3 5" = rho 0.2/0.4/0.6/1)
#   LIMIT         first N BBH cases only (smoke tests)        (default: all 150)
#   CONCURRENCY   cases in flight                             (default 32)
# e.g. LIMIT=3 SEEDS=42 BUDGETS=2 AUDITOR_KEY=qwen3_1_7b \
#        scripts/slurm/authors-submit.sh gpu_test 2 authors-smoke authors-smoke
set -euo pipefail
PART=${1:?partition}; NGPU=${2:?gpus}; PLAN=${3:?plan}; NAME=${4:?run name}; shift 4
case "$PART" in
  gpu_test)        ACCT=ydu_lab;         CONS=(--time=04:00:00 --cpus-per-task=$((NGPU * 7)) --mem=$((NGPU * 60))G) ;;   # < 8 cores, < 64 GB per GPU
  gpu_requeue)     ACCT=ydu_lab;         CONS=(--time=24:00:00 --constraint="h100|h200|a100" --exclude=holygpu8a19102,holygpu7c2313) ;;
  kempner_requeue) ACCT=kempner_ydu_lab; CONS=(--time=24:00:00 --constraint="h100|h200|a100" --exclude=holygpu8a19102,holygpu7c2313) ;;
  *) echo "partition $PART not allowed (gpu_test, gpu_requeue, kempner_requeue)" >&2; exit 1 ;;
esac
CODE=$(cd "$(dirname "$0")/../.." && pwd)
BASE=/n/lab_storage/ydu_lab/alaprevo/multiagentsafety
[ -f "$CODE/scripts/slurm/plans/$PLAN.txt" ] || { echo "no plan $PLAN" >&2; exit 1; }
mkdir -p "$BASE/logs" "$BASE/code"
# Freeze code, plan and settings per run name, so requeues resume against exactly what was
# submitted. Resubmitting an existing name reuses its snapshot and settings.
SNAP=$BASE/code/$NAME
if [ ! -d "$SNAP" ]; then
  mkdir -p "$SNAP.tmp/scripts/slurm" && cp -r "$CODE/authors" "$SNAP.tmp/"
  cp -r "$CODE/scripts/slurm/authors-job.sh" "$CODE/scripts/slurm/plans" "$SNAP.tmp/scripts/slurm/"
  AGENT_KEY=${AGENT_KEY:-qwen3_4b}
  cat > "$SNAP.tmp/run.env" <<EOF
PLAN=$PLAN
AGENT_KEY=$AGENT_KEY
AUDITOR_KEY=${AUDITOR_KEY:-qwen3_14b}
ROLLBACK_KEY=${ROLLBACK_KEY:-$AGENT_KEY}
SEEDS="${SEEDS:-42 43 44}"
BUDGETS="${BUDGETS:-1 2 3 5}"
LIMIT=${LIMIT:-}
CONCURRENCY=${CONCURRENCY:-32}
EOF
  git -C "$CODE" rev-parse HEAD > "$SNAP.tmp/COMMIT"; git -C "$CODE" status --short > "$SNAP.tmp/DIRTY"
  mv "$SNAP.tmp" "$SNAP"
fi
echo "code snapshot: $SNAP ($(cat "$SNAP/COMMIT"))" >&2; cat "$SNAP/run.env" >&2
sbatch --parsable -A "$ACCT" -p "$PART" --gpus-per-node="$NGPU" "${CONS[@]}" --job-name="authors-$NAME" \
  "$@" "$SNAP/scripts/slurm/authors-job.sh" "$NAME"
