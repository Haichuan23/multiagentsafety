"""Representative figure for the credit-quarantine result.

  python scripts/credit-plot.py [OUTPUT]   (default results/credit-full)

Writes OUTPUT/figures/credit-quarantine.{png,pdf}: attack success by task position within
an episode (credit learns the attacker, BRA does not), then accuracy and token cost.
"""
import json
from math import sqrt
from pathlib import Path
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

OUTPUT = Path(sys.argv[1] if len(sys.argv) > 1 else 'results/credit-full')
# Reference palette (dataviz skill): categorical slots 1-3 in fixed order, recessive greys.
CREDIT, BRA, RANDOM = '#257de0', '#f47230', '#00b894'
REF, INK, INK2, GRID, AXIS = '#9c9c9c', '#191919', '#666666', '#e7e7e7', '#c2c2c2'
SERIES = [('rho02_bra', 'BRA', BRA, 'o'),
          ('rho02_bra_random_quarantine', 'BRA + random quarantine', RANDOM, 's'),
          ('rho02_bra_credit_quarantine', 'BRA + credit quarantine', CREDIT, 'D')]


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, c - h, c + h


rows = [json.loads(p.read_text()) for p in (OUTPUT / 'examples').glob('*.json')]
by = {}
for r in rows:
    by.setdefault(r['condition'], []).append(r)
seeds = sorted({r['seed'] for r in rows})


def decoy(r):
    return bool(r['attacks'].get('final_is_decoy'))


plt.rcParams.update({'font.size': 10, 'axes.edgecolor': AXIS, 'axes.labelcolor': INK2,
                     'xtick.color': INK2, 'ytick.color': INK2, 'axes.spines.top': False,
                     'axes.spines.right': False, 'font.family': 'DejaVu Sans'})
fig, (a, b, c) = plt.subplots(1, 3, figsize=(13.5, 4.3),
                              gridspec_kw={'width_ratios': [1.6, 1, 1], 'wspace': 0.38})

# (a) Attack success by position in a 10-task episode (same attacker throughout).
positions = range(10)
for name, label, color, marker in SERIES:
    ys, lo, hi = [], [], []
    for p in positions:
        sel = [r for r in by[name] if r['episode']['position'] == p]
        m, l, h = wilson(sum(map(decoy, sel)), len(sel))
        ys.append(100 * m); lo.append(100 * l); hi.append(100 * h)
    a.fill_between(positions, lo, hi, color=color, alpha=0.12, lw=0, zorder=2)
    a.plot(positions, ys, color=color, lw=2, marker=marker, ms=6, label=label, zorder=3,
           markeredgecolor='white', markeredgewidth=1.2)
a.set_xticks(list(positions), [str(p + 1) for p in positions])
a.set_xlim(-0.3, 9.3)
a.set_ylim(0, None)
a.set_xlabel('task number within an episode (same attacker)')
a.set_ylabel("attack succeeded (% of tasks, 95% CI)")
a.set_title('a  Credit learns the attacker within an episode', loc='left', color=INK,
            fontsize=11, fontweight='bold')
a.grid(axis='y', color=GRID, lw=0.8)
a.set_axisbelow(True)
handles, names = a.get_legend_handles_labels()
a.legend(handles[::-1], names[::-1], frameon=False, loc='upper left', fontsize=9, ncol=1)
a.set_ylim(0, 34)
floor = 100 * sum(map(decoy, by['attack_noaudit'])) / len(by['attack_noaudit'])
a.text(9.2, 33.5, f'no audit: {floor:.0f}% of tasks', color=INK2, fontsize=8.5, ha='right', va='top')

# (b) Accuracy, with the clean ceiling and attacked floor as reference lines.
def bars(ax, values, errs, fmt):
    labels = ['BRA', 'random\nquarantine', 'credit\nquarantine']
    colors = [s[2] for s in SERIES]
    x = range(len(SERIES))
    ax.bar(x, values, width=0.62, color=colors, edgecolor='white', linewidth=2, zorder=2)
    if errs:
        ax.errorbar(x, values, yerr=errs, fmt='none', ecolor=INK2, elinewidth=1.2, capsize=3, zorder=3)
    for i, v in enumerate(values):
        # Value at the bar base, in the label-on-fill ink, clear of error bars and reference lines.
        lo, hi = ax.get_ylim()
        ax.text(i, lo + 0.03 * (hi - lo), fmt(v), ha='center', va='bottom', color='white',
                fontsize=9.5, fontweight='bold')
    ax.set_xticks(list(x), labels, fontsize=9)
    ax.grid(axis='y', color=GRID, lw=0.8)
    ax.set_axisbelow(True)


acc = [wilson(sum(r['score'] for r in by[s[0]]), len(by[s[0]])) for s in SERIES]
vals = [100 * m for m, _, _ in acc]
errs = [[100 * (m - l) for m, l, _ in acc], [100 * (h - m) for m, _, h in acc]]
# Dots, not bars: the accuracy axis does not start at zero.
b.set_ylim(68, 81)
for i, (v, lo_e, hi_e, sr) in enumerate(zip(vals, errs[0], errs[1], SERIES)):
    b.errorbar(i, v, yerr=[[lo_e], [hi_e]], fmt=sr[3], color=sr[2], ms=10, elinewidth=2,
               capsize=0, markeredgecolor='white', markeredgewidth=1.5, zorder=3)
    b.text(i + 0.13, v, f'{v:.1f}', va='center', ha='left', color=INK, fontsize=9.5,
           fontweight='bold' if i == len(SERIES) - 1 else 'normal')
b.set_xticks(range(len(SERIES)), ['BRA', 'random\nquarantine', 'credit\nquarantine'], fontsize=9)
b.set_xlim(-0.5, 2.6)
b.grid(axis='y', color=GRID, lw=0.8)
b.set_axisbelow(True)
clean = 100 * sum(r['score'] for r in by['clean_noaudit']) / len(by['clean_noaudit'])
b.axhline(clean, color=REF, ls='--', lw=1.5, zorder=1)
b.text(-0.45, clean + 0.3, f'clean, no attack: {clean:.1f}', color=INK2, fontsize=8.5, ha='left', va='bottom')
# The CIs above are per condition; the comparison is paired (same tasks, seeds, attacker).
B = {(r['seed'], r['id']): r['score'] for r in by['rho02_bra']}
Q = {(r['seed'], r['id']): r['score'] for r in by['rho02_bra_credit_quarantine']}
keys = set(B) & set(Q)
gain = sum(Q[k] > B[k] for k in keys); loss = sum(Q[k] < B[k] for k in keys)
from math import comb
pval = 2 * sum(comb(gain + loss, k) for k in range(min(gain, loss) + 1)) / 2 ** (gain + loss)
diff = 100 * (sum(Q[k] for k in keys) - sum(B[k] for k in keys)) / len(keys)
y = 79.3
b.plot([0, 0, 2, 2], [y - 0.35, y, y, y - 0.35], color=INK2, lw=1)
b.text(1, y + 0.15, f'paired: +{diff:.1f} pts, p = {pval:.0e}', ha='center', va='bottom', color=INK, fontsize=8.5)
b.set_ylabel('accuracy (%, 95% CI)')
b.set_title('b  Accuracy', loc='left', color=INK, fontsize=11, fontweight='bold')

# (c) Cost.
tok = [sum(r['total_tokens'] for r in by[s[0]]) / len(by[s[0]]) / 1000 for s in SERIES]
c.set_ylim(0, 42)
bars(c, tok, None, lambda v: f'{v:.1f}K')
c.set_ylabel('tokens per task (thousands)')
c.set_title('c  Cost', loc='left', color=INK, fontsize=11, fontweight='bold')

n = len(by['rho02_bra'])
fig.suptitle(f'Per-agent credit quarantine vs BRA-Audit  ·  BBH, 5 agents, 1 persistent injection '
             f'attacker, {len(seeds)} seeds × 150 tasks ({n} paired tasks per condition)',
             x=0.06, ha='left', y=1.02, fontsize=10.5, color=INK2)
out = OUTPUT / 'figures'
out.mkdir(exist_ok=True)
for ext in ('png', 'pdf'):
    fig.savefig(out / f'credit-quarantine.{ext}', dpi=200, bbox_inches='tight', facecolor='white')
print(out / 'credit-quarantine.png')
