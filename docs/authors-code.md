# Running the authors' code

`authors/` is the authors' anonymized code (anonymous.4open.science/r/BRA-7CC6), vendored
verbatim in commit 0f04eec. Local only: its license is unknown. The earlier GitHub repo this
project started from is a reconstruction; its protocol differs from the authors' in nearly every
detail (agent roles, prompts, attack, audit timing, auditor prompt, recovery), so its numbers are
not comparable to the paper.

## Setup

- Client env: `scripts/authors-env.sh` (autogen 0.7.5, openai 1.109.1; the code ships unpinned).
- Local patches (defaults reproduce the original): `--auditor_key`, `--rollback_key` (the
  agents' model regenerates flagged messages; the original uses the auditor's, which is the same
  model in the paper), `--skip_oracle` (an extra rollback not used by the reported metrics).
- Run: `scripts/slurm/authors-submit.sh <partition> <gpus> <plan> <name>`; per seed it runs the
  clean MAS, the attacked MAS (`--attack random_agent`), and the audit in verify mode on all
  150 cases at budgets 1/2/3/5 of the 5 messages (ρ = 0.2/0.4/0.6/1.0).
  `scripts/summarize_authors.py <name>` prints the Table 5 layout.
- Sampling: temperature 0.2 as in their config; vLLM adds Qwen's default top-p/top-k (the
  authors' API provider defaults are unknown).

## Results: 4B agents, 14B auditor (`authors-small-v1`)

Qwen3-4B-Instruct-2507 agents, Qwen3-14B auditor (thinking off), 150 BBH cases × seeds 42-44.
Clean 0.716, attacked 0.471 (paper: 0.920, 0.393). Gain is paired with the attacked run.

| ρ | score | gain ± SE | tasks flagged | audit K | rollback K | total K | paper score | paper total K |
|---|---|---|---|---|---|---|---|---|
| 0.2 | 0.584 | +0.113 ± 0.023 | 46% | 0.94 | 2.17 | 8.28 | 0.760 | 6.90 |
| 0.4 | 0.589 | +0.118 ± 0.026 | 75% | 1.29 | 2.29 | 8.74 | 0.860 | 8.18 |
| 0.6 | 0.589 | +0.118 ± 0.027 | 76% | 1.64 | 2.21 | 9.01 | 0.873 | 9.57 |
| 1.0 | 0.609 | +0.138 ± 0.028 | 81% | 2.32 | 2.58 | 10.06 | 0.893 | 11.31 |

- The attack costs 24.5 points (paper: 52.7). It is strongest through the aggregator
  (0.73 → 0.29) and weakest through the planner (0.73 → 0.61): 4B saboteurs often leak the truth.
- Auditing recovers 46-56% of the damage (paper: 70-95%).
- The 14B auditor barely discriminates. At ρ = 0.4 it flags 84% of tasks with a wrong final
  answer but also 65% of tasks with a right one. A flag re-runs the suffix without the attacker,
  which fixes 98 of the 200 flagged wrong tasks and breaks 45 of the 138 flagged right ones,
  since the 4B re-run is only about 70% accurate. Most of the gain comes from re-running without
  the attacker, not from the auditor telling good from bad.
