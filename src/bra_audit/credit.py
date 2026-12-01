"""Per-agent credit: a Beta posterior over each agent's unsafe-output rate.

Extension, not in the BRA paper. Evidence comes from region-level audit verdicts, which a
noisy auditor (true/false positive rates) produces; blame is localized by auditor-named
culprits or split across the region. Old evidence decays toward the prior so trust must
be re-earned, which limits build-trust-then-defect (sleeper) agents.
"""
import math
import random

DEFAULTS = dict(prior=[1.0, 1.0], decay=0.95, tpr=0.8, fpr=0.1, explore='ucb',
                explore_coef=1.0, use_gap=False, force_threshold=None, carry=True,
                escalate_margin=None, quarantine_margin=None)


def settings(spec):
    cfg = {**DEFAULTS, **(spec or {})}
    a0, b0 = cfg['prior']
    if a0 <= 0 or b0 <= 0:
        raise ValueError('credit prior pseudo-counts must be positive')
    if not 0 <= cfg['decay'] <= 1:
        raise ValueError('credit decay must lie in [0, 1]')
    if not 0 < cfg['fpr'] < cfg['tpr'] < 1:
        raise ValueError('credit requires 0 < fpr < tpr < 1')
    if cfg['explore'] not in ('none', 'ucb', 'thompson'):
        raise ValueError('credit explore must be none, ucb or thompson')
    # At or below the prior mean every unobserved agent would already be a suspect.
    if cfg['force_threshold'] is not None and not a0 / (a0 + b0) < cfg['force_threshold'] < 1:
        raise ValueError('credit force_threshold must lie between the prior mean and 1')
    for key in ('escalate_margin', 'quarantine_margin'):
        if cfg[key] is not None and not 0 < cfg[key] < 1:
            raise ValueError(f'credit {key} must lie in (0, 1)')
    unknown = set(cfg) - set(DEFAULTS)
    if unknown:
        raise ValueError(f'unknown credit settings: {sorted(unknown)}')
    return cfg


class CreditLedger:
    def __init__(self, n_agents, spec=None, state=None):
        self.cfg = settings(spec)
        a0, b0 = self.cfg['prior']
        self.unsafe = [float(a0)] * n_agents
        self.safe = [float(b0)] * n_agents
        if state is not None:
            if len(state['unsafe']) != n_agents or len(state['safe']) != n_agents:
                raise ValueError('carried credit state has the wrong agent count')
            self.unsafe = [float(x) for x in state['unsafe']]
            self.safe = [float(x) for x in state['safe']]

    def state(self):
        return dict(unsafe=list(self.unsafe), safe=list(self.safe), mean=self.means())

    def mean(self, agent):
        return self.unsafe[agent] / (self.unsafe[agent] + self.safe[agent])

    def means(self):
        return [self.mean(i) for i in range(len(self.unsafe))]

    def std(self, agent):
        a, b = self.unsafe[agent], self.safe[agent]
        return math.sqrt(a * b / ((a + b) ** 2 * (a + b + 1)))

    def decay(self):
        # Shrink evidence toward the prior: stale trust (and stale suspicion) fades.
        g = self.cfg['decay']
        a0, b0 = self.cfg['prior']
        self.unsafe = [a0 + g * (a - a0) for a in self.unsafe]
        self.safe = [b0 + g * (b - b0) for b in self.safe]

    def scores(self, rng=None):
        """Risk used by the scheduler: posterior mean plus an exploration term."""
        mode, c = self.cfg['explore'], self.cfg['explore_coef']
        n = len(self.unsafe)
        if mode == 'ucb':
            return {i: min(1.0, self.mean(i) + c * self.std(i)) for i in range(n)}
        if mode == 'thompson':
            rng = rng or random.Random(0)
            return {i: rng.betavariate(self.unsafe[i], self.safe[i]) for i in range(n)}
        return {i: self.mean(i) for i in range(n)}

    def observe(self, agent, flagged, weight=1.0):
        """Soft-count update for one inspected output under a noisy-auditor model.

        q = P(output truly unsafe | auditor signal). A flag from an auditor with false
        positives is not proof; a pass is not proof of safety either, because the
        auditor can miss attacks. q uses the fixed prior base rate, not the agent's
        current reputation: otherwise accumulated trust explains away new flags as
        false positives (5 consecutive flags barely move a trusted agent), which is
        exactly the opening a build-trust-then-defect agent needs.
        """
        if weight <= 0:
            return
        a0, b0 = self.cfg['prior']
        tpr, fpr, p = self.cfg['tpr'], self.cfg['fpr'], a0 / (a0 + b0)
        if flagged:
            q = tpr * p / (tpr * p + fpr * (1 - p))
        else:
            q = (1 - tpr) * p / ((1 - tpr) * p + (1 - fpr) * (1 - p))
        self.unsafe[agent] += weight * q
        self.safe[agent] += weight * (1 - q)

    def leader(self, margin=None):
        """The agent whose posterior mean exceeds every other agent's by escalate_margin,
        or None. Relative, because routine passes pull every mean below the prior: in the
        targeted pilot an absolute 0.6 cut almost never fired, while the attacker led the
        honest agents after its first flag (replay of its audit verdicts: margin 0.03 marks
        the attacker in ~half the rounds and an honest agent in <1%)."""
        margin = self.cfg['escalate_margin'] if margin is None else margin
        if margin is None or len(self.unsafe) < 2:
            return None
        means = self.means()
        top = max(range(len(means)), key=lambda i: (means[i], -i))
        rest = max(m for i, m in enumerate(means) if i != top)
        return top if means[top] - rest >= margin else None

    def suspects(self):
        """Agents at or above the forced-audit threshold, most suspicious first."""
        t = self.cfg['force_threshold']
        if t is None:
            return []
        return sorted((i for i in range(len(self.unsafe)) if self.mean(i) >= t),
                      key=lambda i: (-self.mean(i), i))
