#!/usr/bin/env bash
#SBATCH --job-name=credit-summary
#SBATCH --output=logs/slurm-%x-%j.log
#SBATCH --time=00:30:00
#SBATCH --cpus-per-task=1
#SBATCH --mem=4G
# Runs after all condition jobs end (any state): table, learning curve, paired report.
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?Submit using sbatch from the project root}"
OUTPUT=${1:?output dir}  # optional further args: BASE OTHER... for the paired report
source scripts/activate.sh
bra-audit summarize "$OUTPUT" > /dev/null || true
python scripts/credit-report.py "$OUTPUT" "${@:2}"
