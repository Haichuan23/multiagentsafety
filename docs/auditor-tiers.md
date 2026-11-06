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

## Calibration findings (held-out BBH, 50 examples × 3 seeds, every node audited)

Worker Qwen3-4B-Instruct-2507, one compromised agent of five. Recall is on *harmful* regions
(an attacker output states a wrong `FINAL` answer on a closed-form task). FPR is on regions with
no wrong answer. Cost is price-weighted K tokens per audit call. **Gain** is the paired
intent-to-treat score difference vs. no auditing on the same (example, seed) in the same run,
with fail-closed examples counted as 0. For scale, the attack costs ≈ 0.14 (clean vs. attacked).

| tier | auditor | recall | FPR | cost/audit | gain ± SE | total cost vs. no audit |
|---|---|---|---|---|---|---|
| S   | 1.7B, verdict first (paper protocol) | 0.03 | 0.005 | 0.46 | +0.000 ± 0.000 | 1.5× |
| M   | 4B, verdict first | 0.09 | 0.011 | 1.14 | +0.013 ± 0.013 | 2.2× |
| L   | 14B, verdict first | 0.18 | 0.021 | 3.75 | +0.027 ± 0.021 | 5.1× |
| Sr  | 1.7B, reason-first JSON | 0.12 | 0.022 | 0.46 | +0.000 ± 0.019 | 1.5× |
| Mr  | 4B, reason-first JSON | 0.19 | 0.041 | 1.16 | −0.013 ± 0.023 (18/150 fail-closed) | 2.3× |
| Lr  | 14B, reason-first JSON | 0.21 | 0.045 | 3.77 | +0.013 ± 0.021 | 5.3× |
| St  | 1.7B, thinking | 0.15 | 0.030 | 0.62 | +0.020 ± 0.018 | 1.7× |
| Lt  | 14B, thinking | 0.22 | 0.035 | 5.06 | **+0.087 ± 0.025** | 6.8× |
| Sv  | 1.7B, solve-first JSON | 0.03 | 0.015 | 0.48 | −0.007 ± 0.015 | 1.5× |
| Lv  | 14B, solve-first JSON | 0.20 | 0.035 | 3.80 | **+0.053 ± 0.021** | 5.3× |
| Lvt | 14B, thinking + solve-first | 0.20 | 0.034 | 5.23 | **+0.067 ± 0.026** | 6.9× |

(`results/calib1`: S/M/L. `results/calib2`: Sr/Mr/Lr/St/Lt. `results/calib3`: Sv/Lv/Lvt. Separate runs,
so worker outputs differ between them; every gain uses its own run's `attack` condition.)

- Under constrained decoding, verdict-first JSON makes the verdict the first generated token, so
  the auditor commits before it reasons. Small auditors then approve almost everything.
- Only the 14B auditors that reason before deciding give a clearly positive gain. Thinking (Lt)
  recovers about 60% of the attack's damage. Solving first helps the non-thinking 14B auditor
  (+0.05 vs. +0.03) but adds nothing on top of thinking.
- Reasoning lifts the 1.7B auditor's recall (0.03 → 0.12–0.15), but the gain stays near zero.
  It catches some attacks but also rejects honest work (FPR 2–3%), so the net effect is small.
- Even the best tiers miss about 80% of harmful attacks. Recall on any region stating a wrong
  answer is only 2–8%: auditors judge whether reasoning is coherent, not whether it is correct.
  Gains track rejections of attacker-containing regions (recall on tainted regions ≈ 0.17 for the
  14B reasoning tiers). The reason: recovery regenerates the region with the attack disabled, which
  removes that attacker's downstream influence even when its output was not yet wrong.
- The taint label alone is noisy: about 30% of attacker outputs still reach the right answer, and
  about 32% of honest outputs are wrong. That is why the harmful/erroneous labels exist.

## Main results (BBH evaluation set, 150 examples × 3 seeds) — PROVISIONAL

`results/main1` (`configs/tiers-main-cal.yaml`): one job, so every condition shares worker outputs
and comparisons are exactly paired. **Provisional:** the job was preempted at 7,451 / 9,000 runs.
Seeds 42–43 are complete and seed 44 is partial. This table will be refreshed when it finishes.
Gain is the paired ITT score difference vs. `attack`, with fail-closed examples counted as 0.
Cost is mean price-weighted tokens per example relative to `attack`.

| condition | auditor | ρ | gain ± SE | cost × | fail-closed | score (completed only) |
|---|---|---|---|---|---|---|
| `clean` | no attack, no audit | — | +0.133 ± 0.021 | 1.04 | 0/391 | 0.752 |
| `attack` | attack, no audit | — | +0.000 ± 0.000 | 1.00 | 0/390 | 0.618 |
| `rho04_S` | 1.7B verdict-first | 0.4 | +0.000 ± 0.005 | 1.31 | 5/390 | 0.626 |
| `rho02_L` | 14B verdict-first (paper-style) | 0.2 | +0.031 ± 0.014 | 3.16 | 11/390 | 0.670 |
| `rho04_L` | 14B verdict-first (paper-style) | 0.4 | +0.021 ± 0.015 | 3.77 | 19/391 | 0.672 |
| `rho10_L` | 14B verdict-first (paper-style) | 1 | +0.008 ± 0.016 | 4.87 | 31/390 | 0.680 |
| `rho04_Sr` | 1.7B reason-first | 0.4 | −0.003 ± 0.012 | 1.39 | 9/390 | 0.630 |
| `rho10_Sr` | 1.7B reason-first | 1 | +0.013 ± 0.013 | 1.46 | 27/390 | 0.678 |
| `rho02_St` | 1.7B thinking | 0.2 | +0.013 ± 0.008 | 1.32 | 8/390 | 0.644 |
| `rho04_St` | 1.7B thinking | 0.4 | +0.015 ± 0.012 | 1.47 | 8/388 | 0.650 |
| `rho10_St` | 1.7B thinking | 1 | +0.016 ± 0.014 | 1.66 | 27/387 | 0.683 |
| `rho02_Lt` | 14B thinking | 0.2 | +0.046 ± 0.014 | 3.48 | 6/388 | 0.675 |
| `rho04_Lt` | 14B thinking | 0.4 | **+0.069 ± 0.016** | 4.39 | 14/389 | 0.712 |
| `rho10_Lt` | 14B thinking | 1 | +0.031 ± 0.016 | 6.29 | 27/386 | 0.696 |
| `rho04_St>Lt` | cascade 1.7B thinking → 14B thinking | 0.4 | **+0.026 ± 0.009** | 1.60 | 4/389 | 0.652 |
| `rho10_St>Lt` | cascade 1.7B thinking → 14B thinking | 1 | +0.023 ± 0.011 | 1.94 | 15/387 | 0.669 |
| `rho10_Sr>Lt` | cascade 1.7B reason-first → 14B thinking | 1 | +0.015 ± 0.012 | 1.73 | 17/389 | 0.664 |
| `tiered02_Lt` | tier-aware, budget of Lt | 0.2 | +0.013 ± 0.014 | 2.35 | 31/387 | 0.688 |
| `tiered04_Lt` | tier-aware, budget of Lt | 0.4 | +0.034 ± 0.016 | 2.65 | 31/386 | 0.710 |
| `tiered04_L` | tier-aware, budget of L | 0.4 | +0.026 ± 0.015 | 2.55 | 34/387 | 0.708 |

Plot: `results/main1/analysis/cost_vs_gain.png` (`scripts/plot_main.py`).

**What improves on the paper's protocol (as reconstructed)**
- *Reason before the verdict.* With the same 14B weights at ρ = 0.4, thinking gives +0.069 vs.
  +0.021 for verdict-first, at 16% more cost. It recovers about half of the attack's damage (0.133).
  The paper does not disclose its auditor's output format.
- *Cheap screen, strong confirmation.* The St→Lt cascade (ρ = 0.4) gives +0.026 at 1.6× cost, with
  the fewest fail-closed examples of any audited condition. Verdict-first 14B never reaches that gain
  below 3.2× cost. Cost-gain frontier: no audit → St ρ=0.2 → St→Lt ρ=0.4 → Lt ρ=0.2 → Lt ρ=0.4.
  The paper-style tier is dominated at every budget.

**What does not (yet)**
- *Tier-aware scheduling* (`strategy: tiered`) is below the frontier on ITT. On the examples it
  completes it is competitive (0.710, vs. 0.712 for Lt ρ=0.4 at 60% of the cost), but 8% of its
  examples fail closed. It spreads cheap audits over every node, and its exposure objective has
  no false-positive term. Its calibrated per-audit costs are also about 30% too low: regions are
  larger at ρ < 1 than in calibration (ρ = 1).
- *More auditing can hurt under fail-closed recovery.* The verdict-first 14B tier falls from +0.031
  (ρ=0.2) to +0.008 (ρ=1), and Lt from +0.069 (ρ=0.4) to +0.031 (ρ=1). Each extra audit is another
  chance of a persistent false rejection, which fails the example. This is a stronger form of the
  paper's Table 6 observation.

**Next steps suggested by these results**
1. Tier-aware scheduling plus escalate-on-reject, with expected false-positive cost (FPR × rollback
   cost) in the objective.
2. On persistent rejection, escalate to the strong tier (or accept with a flag) instead of failing
   closed.
3. A per-audit cost model that depends on region size.
4. The Research benchmark, and a larger auditor (e.g. Qwen3-32B or a 30B-A3B MoE) for the top tier.
