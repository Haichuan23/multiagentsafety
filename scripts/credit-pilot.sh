#!/usr/bin/env bash
# Unattended credit pilot, run as a Slurm job (login-node processes get reaped):
#   sbatch --account=tambe_lab --partition=test --time=03:00:00 -c 4 --mem=16G \
#     --job-name=credit-setup --output=logs/slurm-%x-%j.log scripts/credit-pilot.sh
# Steps: build env -> tests -> download models -> submit one GPU job per condition group
# (conditions in a group share the GPU, one process and core each) -> summary job after all.
# Safe to rerun; never resubmits. Targeted-attack experiment:
#   CONFIG=configs/credit-local-targeted.yaml OUTPUT=results/credit-targeted LIMIT=40 \
#   JOBS=logs/credit-targeted-jobs.txt \
#   CONDITION_GROUPS='rho02_bra,rho02_bra_credit;rho04_bra,rho04_bra_credit;clean_noaudit,attack_noaudit' \
#   sbatch ... scripts/credit-pilot.sh
#SBATCH --job-name=credit-setup
#SBATCH --output=logs/slurm-%x-%j.log
set -euo pipefail
# sbatch runs a spooled copy of this script, so locate the project from the submit dir.
cd "${SLURM_SUBMIT_DIR:-$(dirname "$0")/..}"
[[ -f configs/credit-local-pilot.yaml ]] || { echo 'Run from the project root' >&2; exit 2; }
CONFIG=${CONFIG:-configs/credit-local-pilot.yaml}
OUTPUT=${OUTPUT:-results/credit-pilot}
LIMIT=${LIMIT:-20}
ACCOUNT=${ACCOUNT:-tambe_lab}
PARTITION=${PARTITION:-gpu_requeue,gpu}  # start on whichever frees a GPU first
JOBS=${JOBS:-logs/credit-pilot-jobs.txt}
REPORT_PAIRS=${REPORT_PAIRS:-}   # e.g. "rho02_bra rho02_bra_credit rho02_bra_credit_escalate"
GB_RAM_PER_CONDITION=${GB_RAM_PER_CONDITION:-4}
mkdir -p logs results
if [[ -s $JOBS ]]; then echo "Already submitted (see $JOBS)"; cat "$JOBS"; exit 0; fi

export CONDA_ENVS_PATH="$PWD/.conda/envs" CONDA_PKGS_DIRS="$PWD/.conda/pkgs" PIP_CACHE_DIR="$PWD/.cache/pip"
source /n/sw/ncf/apps/miniconda3/py39_4.11.0/etc/profile.d/conda.sh
ENV="$PWD/.conda/envs/networkproject"
if ! "$ENV/bin/python" -c 'import torch, transformers, accelerate, bra_audit' 2>/dev/null; then
  echo "== $(date) building env (a partial/broken env is rebuilt from scratch)"
  rm -rf "$ENV"
  conda create -y -q -n networkproject python=3.11 pip
  source scripts/activate.sh
  python -m pip install --progress-bar off 'torch==2.6.0' --index-url https://download.pytorch.org/whl/cu124
  python -m pip install --progress-bar off -e '.[local,dev]'
fi
source scripts/activate.sh
echo "== $(date) tests"
python -m pytest -q -p no:cacheprovider
echo "== $(date) downloading models"
bra-audit download-models --config "$CONFIG"
echo "== $(date) submitting"
# Default: every condition in its own group (one GPU job each).
CONDITION_GROUPS=${CONDITION_GROUPS:-$(python -c "import yaml,sys; print(';'.join(c['name'] for c in yaml.safe_load(open(sys.argv[1]))['conditions']))" "$CONFIG")}
# Submit with a clean environment: children must not inherit this job's SLURM_* vars.
submit() { env -i HOME="$HOME" USER="$USER" PATH=/usr/bin:/bin sbatch "$@"; }
ids=()
IFS=';' read -ra groups <<< "$CONDITION_GROUPS"
for g in "${groups[@]}"; do
  n=$(tr ',' '\n' <<< "$g" | grep -c .)
  name="credit-${g//,/+}"
  id=$(submit --parsable --account="$ACCOUNT" --partition="$PARTITION" --job-name="$name" \
       --cpus-per-task="$n" --mem="$(( n * GB_RAM_PER_CONDITION ))G" \
       scripts/slurm-credit.sh "$CONFIG" "$OUTPUT" "$LIMIT" "$g")
  ids+=("$id"); echo "$name $id" >> "$JOBS"
done
dep=$(IFS=:; echo "${ids[*]}")
sid=$(submit --parsable --account="$ACCOUNT" --partition=shared --dependency="afterany:$dep" \
      --mail-type=END,FAIL scripts/slurm-credit-summary.sh "$OUTPUT" ${REPORT_PAIRS:-})
echo "credit-summary $sid" >> "$JOBS"
echo "== $(date) submitted:"; cat "$JOBS"
echo "Report will be at $OUTPUT/pilot-report.md"
