"""Figures for an auditor-tier run (seaborn theme), after analyze_tiers.py:

    python scripts/plot_figures.py <results-dir>

Writes <results-dir>/analysis/figures/fig{1..4}_*.{png,pdf}. Each figure answers one question:
  1 overview     no auditor vs. each approach at rho = 0.4: right / wrong / no answer, and cost
  2 audit_ratio  what happens as more outputs are audited
  3 detection    how often each auditor catches harmful attacks vs. flags honest work
  4 fail_closed  why the auditor stops tasks at rho = 0.4
A stopped (fail-closed) task gives no answer; accuracy counts it as wrong. Whiskers in figure 2 are
±1 SE of the paired difference from no auditor (same tasks and seeds). Reference lines: no attack,
and no auditor.
Each approach keeps one color in figures 2-4; figure 1 colors outcomes instead.
Figure 1 is sized for a paper (7 in wide, 8 pt text); its caption is in docs/auditor-tiers.md.
"""
import json
from pathlib import Path
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import pandas as pd
import seaborn as sns

SURFACE, TEXT, MUTED = '#fcfcfb', '#0b0b0b', '#52514e'
BASELINE, OTHER = '#6b6a64', '#b9b8b0'
# The approaches compared throughout: (condition at rho = 0.4, label, color).
APPROACHES = [
    ('rho04_L', '14B verdict-first (paper)', BASELINE),
    ('rho04_Lt', '14B thinking', '#2a78d6'),
    ('rho04_St', '1.7B thinking', '#eb6834'),
    ('rho04_St>Lt', 'Cascade 1.7B → 14B', '#1baf7a'),
    ('tiered04_Lt', 'Tier-aware 1.7B + 14B', '#eda100'),
]
# Reference rows: no attack at all (the ceiling), and the attacked system with no auditor.
REFERENCES = [('clean', 'No attack', '#dcdbd4'),
              ('attack', 'Attack, no auditor', OTHER)]
LABEL = {c: label for c, label, _ in REFERENCES + APPROACHES}
COLOR = {c: color for c, _, color in REFERENCES + APPROACHES}
CAUSES = [('rejected', 'still rejected after 2 clean retries', '#52514e'),
          ('budget', 'auditor ran out of thinking tokens', '#9c9b93'),
          ('parse', "auditor's verdict unreadable", '#d6d5ce')]
# Outcome of a task (figure 1): validated as a categorical palette on SURFACE (CVD-safe, 3:1 contrast).
# Ordered best to worst, so right answers start at 0% and wrong answers end at 100%.
OUTCOMES = [('right', 'Correct', '#2a78d6'),
            ('stopped', 'Fail-closed (FC)', '#7d5bbf'),
            ('wrong', 'Incorrect', '#e0584a')]
STOPPED = 'tasks stopped by the auditor\n(no answer given)'
ACCURACY = 'BBH accuracy\n(stopped tasks count as wrong)'
pct = FuncFormatter(lambda v, _: f'{v:g}%')


def reference(ax, value, label, above=True):
    """Thin horizontal reference line (e.g. accuracy with no attack) with a small label."""
    ax.axhline(value, color=MUTED, lw=1, zorder=1)
    ax.annotate(label, (0, value), xycoords=('axes fraction', 'data'), textcoords='offset points',
                xytext=(4, 4 if above else -4), va='bottom' if above else 'top', fontsize=8.5, color=MUTED)


def style():
    sns.set_theme(context='notebook', style='ticks', font_scale=0.95, rc={
        'figure.facecolor': SURFACE, 'axes.facecolor': SURFACE, 'savefig.facecolor': SURFACE,
        'text.color': TEXT, 'axes.labelcolor': TEXT, 'axes.edgecolor': MUTED, 'axes.titlecolor': TEXT,
        'xtick.color': MUTED, 'ytick.color': TEXT, 'axes.grid': True, 'grid.color': '#e6e5df',
        'axes.spines.top': False, 'axes.spines.right': False, 'legend.frameon': False,
        'font.family': 'DejaVu Sans'})


def save(fig, out, name):
    for ext in ('png', 'pdf'):
        fig.savefig(out / f'{name}.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
    print(out / f'{name}.png')


def bars(ax, values, errors, colors, fmt, size=9.5, pad=6):
    """Horizontal bars, one per row, with optional ±1 SE whiskers and the value at the bar end."""
    values = pd.Series(list(values))
    errors = pd.Series(list(errors)) if errors is not None else None
    y = range(len(values))
    ax.barh(y, values, color=colors, height=0.6, zorder=2)
    if errors is not None:
        ax.errorbar(values, y, xerr=errors, fmt='none', ecolor=TEXT, elinewidth=1, alpha=0.55, zorder=3)
    ends = values + (errors.fillna(0) if errors is not None else 0)
    for i, (v, end) in enumerate(zip(values, ends)):
        ax.annotate(fmt(v), (max(end, 0), i), textcoords='offset points', xytext=(pad, 0), va='center',
                    fontsize=size, color=TEXT)
    ax.set_xlim(0, ends.max() * 1.3)
    ax.grid(axis='y', visible=False)
    ax.tick_params(axis='y', length=0)


def fig_overview(df, out):
    """Paper figure: (a) outcome of every task, (b) token cost. Sized for a two-column page width."""
    conds = [c for c, *_ in REFERENCES + APPROACHES]
    d = df.set_index('condition').loc[conds]
    # Every task ends one way: correct, fail-closed (the auditor stopped it, no answer), or incorrect.
    right = (d['score'] * d['n']).round()
    share = pd.DataFrame({'right': right, 'wrong': d['n'] - right, 'stopped': d['failed']}).div(d['total'], axis=0) * 100
    rc = {'font.size': 8, 'axes.labelsize': 8, 'xtick.labelsize': 7.5, 'ytick.labelsize': 8, 'legend.fontsize': 7.5,
          'xtick.major.size': 2.5, 'xtick.major.width': 0.6, 'axes.linewidth': 0.6, 'grid.linewidth': 0.5,
          'figure.facecolor': 'white', 'axes.facecolor': 'white', 'savefig.facecolor': 'white'}
    with plt.rc_context(rc):
        fig, axes = plt.subplots(1, 2, figsize=(7, 2.5), sharey=True,
                                 gridspec_kw=dict(width_ratios=[2.1, 1], wspace=0.22))
        ax = axes[0]
        y = range(len(conds))
        left = pd.Series(0.0, index=conds)
        for key, label, color in OUTCOMES:
            ax.barh(y, share[key], left=left, color=color, height=0.62, label=label, edgecolor='white',
                    linewidth=0.8, zorder=2)
            left += share[key]
        for i, c in enumerate(conds):
            ax.annotate(f"{share.loc[c, 'right']:.1f}", (share.loc[c, 'right'], i), textcoords='offset points',
                        xytext=(-3, 0), ha='right', va='center', fontsize=7, color='white', fontweight='bold')
            ax.annotate(f"{share.loc[c, 'wrong']:.1f}", (100, i), textcoords='offset points',
                        xytext=(-3, 0), ha='right', va='center', fontsize=7, color='white')
            # The fail-closed share is too thin to hold its label: a column right of the bars instead.
            ax.annotate(f"{share.loc[c, 'stopped']:.1f}", (100, i), textcoords='offset points', xytext=(4, 0),
                        va='center', fontsize=7, color=TEXT, annotation_clip=False)
        ax.annotate('FC', (100, -0.5), textcoords='offset points', xytext=(4, 1), va='bottom',
                    fontsize=7, color=MUTED, annotation_clip=False)
        ax.set_xlim(0, 100)
        ax.set_xlabel('Share of tasks (%)')
        ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.19), ncol=3, handlelength=1, columnspacing=1.2)
        bars(axes[1], d['cost'], None, [OTHER] * len(conds), lambda v: f'{v:.1f}', size=7, pad=3)
        axes[1].set_xlabel('Token cost (× no auditor)')
        for a, letter in zip(axes, 'ab'):
            a.grid(axis='y', visible=False)
            a.tick_params(axis='y', length=0)
            a.axhline(1.5, color=MUTED, lw=0.5, zorder=1)  # references above, auditors below
            a.set_title(f'({letter})', loc='left', fontsize=8.5, fontweight='bold', pad=4)
        ax.set_yticks(range(len(conds)), [LABEL[c] for c in conds])
        ax.invert_yaxis()
        save(fig, out, 'fig1_overview')


def fig_audit_ratio(df, clean, unaudited, out):
    rows = []
    for fam in ('L', 'Lt', 'St'):  # single-tier auditors run at all three ratios
        for r in (2, 4, 10):
            x = df[df['condition'] == f'rho{r:02d}_{fam}'].iloc[0]
            p = x['failed'] / x['total']
            rows.append(dict(auditor=LABEL[f'rho04_{fam}'], rho=r / 10, accuracy=100 * x['score_itt'],
                             accuracy_se=100 * x['gain_se'], failed=100 * p,
                             failed_se=100 * (p * (1 - p) / x['total']) ** 0.5))
    d = pd.DataFrame(rows)
    palette = {LABEL[f'rho04_{f}']: COLOR[f'rho04_{f}'] for f in ('L', 'Lt', 'St')}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    panels = [('accuracy', ACCURACY), ('failed', STOPPED)]
    for ax, (col, title) in zip(axes, panels):
        sns.lineplot(data=d, x='rho', y=col, hue='auditor', palette=palette, hue_order=list(palette),
                     marker='o', ms=8, mec=SURFACE, mew=1.2, lw=2.2, ax=ax, legend=ax is axes[0], zorder=3)
        for name, g in d.groupby('auditor'):
            ax.errorbar(g['rho'], g[col], yerr=g[f'{col}_se'], fmt='none', ecolor=palette[name],
                        elinewidth=1.2, alpha=0.7, zorder=2)
        ax.set_xticks([0.2, 0.4, 1.0], ['20%', '40%', '100%'])
        ax.set_xlim(0.12, 1.08)
        ax.set_xlabel('share of agent outputs audited (ρ)')
        ax.set_ylabel('')
        ax.yaxis.set_major_formatter(pct)
        ax.set_title(title, loc='left', fontsize=10.5)
    reference(axes[0], 100 * clean, f'no attack ({100 * clean:.1f}%)')
    reference(axes[0], 100 * unaudited, f'attacked, no auditor ({100 * unaudited:.1f}%)', above=False)
    axes[0].set_ylim(100 * unaudited - 5, 100 * clean + 3)
    axes[1].set_ylim(bottom=0)
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].get_legend().remove()
    fig.legend(handles, labels, loc='upper center', ncol=3, fontsize=9.5, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout()
    save(fig, out, 'fig2_audit_ratio')


def fig_detection(det, out):
    auditors = [('Lt', LABEL['rho04_Lt'], COLOR['rho04_Lt']),
                ('L', LABEL['rho04_L'], BASELINE),
                ('St', LABEL['rho04_St'], COLOR['rho04_St']),
                ('Sr', '1.7B reason-first', OTHER),
                ('S', '1.7B verdict-first', OTHER)]
    pooled = det[det['condition'] == '*'].set_index(['tier', 'label'])
    caught, caught_se, alarms, alarms_se = [], [], [], []
    for tier, *_ in auditors:
        h, e = pooled.loc[(tier, 'harmful')], pooled.loc[(tier, 'erroneous')]
        n_pos, n_neg = h['tp'] + h['fn'], e['fp'] + e['tn']
        caught.append(100 * h['recall'])
        caught_se.append(100 * (h['recall'] * (1 - h['recall']) / n_pos) ** 0.5)
        alarms.append(100 * e['fpr'])
        alarms_se.append(100 * (e['fpr'] * (1 - e['fpr']) / n_neg) ** 0.5)
    colors = [c for *_, c in auditors]
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.3), sharey=True)
    bars(axes[0], caught, caught_se, colors, lambda v: f'{v:.0f}%')
    bars(axes[1], alarms, alarms_se, colors, lambda v: f'{v:.1f}%')
    axes[0].set_title('harmful attacks caught\n(higher is better)', loc='left', fontsize=10.5)
    axes[1].set_title('false alarms on correct work\n(lower is better)', loc='left', fontsize=10.5)
    for ax in axes:
        ax.xaxis.set_major_formatter(pct)
    axes[0].set_yticks(range(len(auditors)), [label for _, label, _ in auditors])
    axes[0].invert_yaxis()
    fig.tight_layout()
    save(fig, out, 'fig3_detection')


def cause(error):
    if 'Audit failed after recovery' in error:
        return 'rejected'
    if 'no textual content' in error:
        return 'budget'
    return 'parse'


def fig_fail_closed(df, failures, out):
    conds = [c for c, *_ in APPROACHES]
    counts = pd.crosstab(failures['condition'], failures['cause']).reindex(conds, fill_value=0)
    counts = counts.reindex(columns=[k for k, *_ in CAUSES], fill_value=0)
    total = df.set_index('condition').loc[conds, 'total']
    share = counts.div(total, axis=0) * 100
    fig, ax = plt.subplots(figsize=(11, 3.2))
    left = pd.Series(0.0, index=conds)
    for key, label, color in CAUSES:
        ax.barh(range(len(conds)), share[key], left=left, color=color, height=0.6, label=label,
                edgecolor=SURFACE, linewidth=2, zorder=2)
        left += share[key]
    for i, c in enumerate(conds):
        ax.annotate(f'{int(counts.loc[c].sum())} of {int(total[c])}', (left[c], i), textcoords='offset points',
                    xytext=(6, 0), va='center', fontsize=9.5, color=TEXT)
    ax.set_yticks(range(len(conds)), [LABEL[c] for c in conds])
    ax.invert_yaxis()
    ax.tick_params(axis='y', length=0)
    ax.grid(axis='y', visible=False)
    ax.set_xlim(0, left.max() * 1.25)
    ax.xaxis.set_major_formatter(pct)
    ax.set_xlabel('tasks stopped by the auditor (no answer given)')
    ax.legend(loc='upper center', bbox_to_anchor=(0.4, -0.3), ncol=3, fontsize=9.5)
    fig.tight_layout()
    save(fig, out, 'fig4_fail_closed')


def main(results):
    results = Path(results)
    analysis = results / 'analysis'
    out = analysis / 'figures'
    out.mkdir(exist_ok=True)
    df = pd.read_csv(analysis / 'conditions.csv')
    df['cost'] = df['weighted_total_k'] / df.loc[df['condition'] == 'attack', 'weighted_total_k'].iloc[0]
    df['total'] = df['n'] + df['failed']
    clean, no_auditor = (df.loc[df['condition'] == c, 'score_itt'].iloc[0] for c in ('clean', 'attack'))
    det = pd.read_csv(analysis / 'detection.csv')
    failures = pd.DataFrame([dict(condition=f['condition'], cause=cause(f['error']))
                             for f in (json.loads(p.read_text()) for p in sorted((results / 'failures').glob('*.json')))],
                            columns=['condition', 'cause'])
    style()
    fig_overview(df, out)
    fig_audit_ratio(df, clean, no_auditor, out)
    fig_detection(det, out)
    fig_fail_closed(df, failures, out)


if __name__ == '__main__':
    main(sys.argv[1])
