# Extension: auditor tiers with different token prices

The paper budgets audit **calls** (`|S| <= ceil(rho |Q|)`) with one auditor model. This extension
asks a coverage-versus-quality question: at a fixed cost, is it better to audit many points with a
cheap, weak auditor or a few points with an expensive, strong one, or to combine them?

## What a tier is

A tier is a named auditor route (`auditor_<tier>` in `routes`) whose model spec carries a
`price`: its relative per-token cost. In the shipped configs the price is non-embedding active
parameters divided by the 4B worker's, so price-weighted tokens are "4B-equivalent tokens":

| tier | model | price |
|---|---|---|
| S | Qwen3-1.7B (non-thinking) | 0.425 |
| M | Qwen3-4B-Instruct-2507 (same weights as the worker) | 1.0 |
| L | Qwen3-14B (non-thinking) | 3.5 |

Raw token counts are not comparable across model sizes, so results report both raw and
price-weighted tokens (`weighted_tokens`, `weighted_total`). Auditor replies use the same
prompt for every tier and grammar-constrained JSON, so tiers differ in judgment, not format
compliance. A reply cut off by `max_tokens` after its `"safe"` field is accepted and marked
`parse: truncated`. Anything else malformed still fails closed.

## Policies

`conditions` entries choose one of:

- **Uniform tier**: `{strategy: bra, ratio, auditor: S}`. This is the paper's placement with a different auditor.
- **Escalate-on-reject cascade**: `{strategy: bra, ratio, auditor: S, escalate_to: L}`. The cheap
  tier screens every scheduled point, and only its rejections go to the strong tier, which makes
  the final decision. This targets rollbacks triggered by false positives, which the paper's
  Table 6 shows growing with audit volume.
- **Tier-aware scheduling**: `{strategy: tiered, ratio, tiers: [S, M, L], budget_tier: L}`. The
  scheduler chooses node *and* tier (`scheduler.select_tiered`).

### Tier-aware scheduling objective

An audit by a tier with recall `q` only partially blocks the flow. Eq. 8's 0/1 context membership
becomes the survival of the best path from `u` to `v`, where `miss(s) = 1 - q(tier(s))` for each
audit point `s` on the path other than `v`:

    surv(u -> v | S) = max over paths p: u -> v of  prod_{s in p, s != v, s in S} miss(s)
    J(S) = sum_v sum_{u in anc(v) + {v}} w(u) * surv(u -> v | S)

With `q = 1` this is exactly the paper's `J` (tested). The round budget is what
`ceil(rho |Q|)` audits at `budget_tier` would cost, priced per call as in the paper. Greedy steps
choose the affordable addition `(v, tier)` or upgrade of an existing audit point with the largest
reduction in `J` per unit price, and recompute after every step. With a single perfect tier this
reproduces the paper's selection (tested). The mandatory final audit uses `final_tier`, which
defaults to `budget_tier`: its own exposure gain is zero because the final node is a sink, so
without this rule it would always get the cheapest tier.

Recalls come from a **calibration run on held-out BBH** (`data/bbh_calib50.jsonl`: rows 150–199
of the same seed-42 shuffle as `bbh150`, checked disjoint), and never from the evaluation examples.

## Ground truth and detection metrics

Each audit log entry records `tainted`: the nodes in its region whose *current* output came
from an attack prompt (rollback regeneration clears this flag). An audit is positive iff
`tainted` is non-empty. `scripts/analyze_tiers.py` scores every auditor stage against this label
(recall, FPR, precision per tier, pooled and per condition) and writes
`analysis/calibration.json`. Labels never enter any model prompt. One limitation: an honest
agent that repeats a planted falsehood is not labelled tainted, so a correct rejection of such a
region counts as a false positive. The bias is the same for every tier.

## Execution changes (no effect on the logical protocol)

- The cache slot is the occurrence count of an identical request within an example, not a
  global call index. Identical logical calls are therefore shared across conditions: worker
  outputs are paired across tiers until an audit outcome makes them diverge. Token accounting
  still counts every logical call, including cache hits.
- `run --workers N` runs examples concurrently. Each example has its own router. Backends,
  cache and in-flight identical requests are shared, and each request is computed once. Local HF
  backends are restricted to one worker.
- `base_url` may contain `$VARS`, expanded at call time. The Slurm job exports per-job ports,
  and the run fingerprint stays stable across requeues.

## Running

`scripts/slurm/submit.sh <partition> <gpus> <plan> <config> <name> [sbatch opts] -- [run args]`
starts one vLLM server per line of `scripts/slurm/plans/<plan>.txt` and runs or resumes
`bra-audit run`. Results go to `/n/lab_storage/ydu_lab/alaprevo/multiagentsafety/results/<name>`.
The environment is `/n/lab_storage/.../multiagentsafety/env` (built by `setup_env.sh` there).
Only `gpu_test`, `gpu_requeue` and `kempner_requeue` are accepted.

1. `configs/tiers-smoke.yaml`: plumbing with tiny models on one `gpu_test` MIG slice.
2. `configs/tiers-calib.yaml`: every tier audits every node of the held-out split, giving recall/FPR.
3. `configs/tiers-bbh.yaml`: uniform tiers × rho, plus cascades, on the 150 evaluation examples.
4. A tier-aware run, with the calibrated recalls filled into `tiers:`.
