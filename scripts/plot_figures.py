"""Figures for an auditor-tier run (seaborn theme), after analyze_tiers.py:

    python scripts/plot_figures.py <results-dir>

Writes <results-dir>/analysis/figures/fig{1..4}_*.{png,pdf}. Each figure answers one question:
  1 overview     no auditor vs. each approach at rho = 0.4: accuracy, cost, tasks stopped
  2 audit_ratio  what happens as more outputs are audited
  3 detection    how often each auditor catches harmful attacks vs. flags honest work
  4 fail_closed  why the auditor stops tasks at rho = 0.4
Accuracy is intent-to-treat (a stopped task counts as wrong); its whiskers are ±1 SE of the paired
difference from no auditor (same tasks and seeds). Reference lines: no attack, and no auditor.
A stopped (fail-closed) task gives no answer and scores 0; figure 1 splits stopped tasks by
whether the same task and seed was answered correctly with no auditor at all.
Each approach keeps one color in every figure; the paper-style auditor is the gray baseline.
"""
import json
from pathlib import Path
import re
import sys
import matplotlib
matplotlib.use('Agg')
from matplotlib.colors import to_rgba
from matplotlib.patches import Patch
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import pandas as pd
import seaborn as sns

SURFACE, TEXT, MUTED = '#fcfcfb', '#0b0b0b', '#52514e'
BASELINE, OTHER = '#6b6a64', '#b9b8b0'
# The approaches compared throughout: (condition at rho = 0.4, label, color).
APPROACHES = [
    ('rho04_L', 'Paper-style: 14B auditor, verdict first', BASELINE),
    ('rho04_Lt', '14B auditor, thinks first', '#2a78d6'),
    ('rho04_St', '1.7B auditor, thinks first', '#eb6834'),
    ('rho04_St>Lt', 'Cascade: 1.7B thinks, 14B confirms rejections', '#1baf7a'),
    ('tiered04_Lt', 'Tier-aware scheduler (mixes 1.7B and 14B)', '#eda100'),
]
# Reference rows: no attack at all (the ceiling), and the attacked system with no auditor.
REFERENCES = [('clean', 'No attack, no auditor (ceiling)', '#dcdbd4'),
              ('attack', 'Attacked, no auditor', OTHER)]
LABEL = {c: label for c, label, _ in REFERENCES + APPROACHES}
COLOR = {c: color for c, _, color in REFERENCES + APPROACHES}
CAUSES = [('rejected', 'still rejected after 2 clean retries', '#52514e'),
          ('budget', 'auditor ran out of thinking tokens', '#9c9b93'),
          ('parse', "auditor's verdict unreadable", '#d6d5ce')]
LIGHT = 0.35  # alpha of the "would have been wrong anyway" share of stopped tasks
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


def bars(ax, values, errors, colors, fmt):
    """Horizontal bars, one per row, with optional ±1 SE whiskers and the value at the bar end."""
    values = pd.Series(list(values))
    errors = pd.Series(list(errors)) if errors is not None else None
    y = range(len(values))
    ax.barh(y, values, color=colors, height=0.6, zorder=2)
    if errors is not None:
        ax.errorbar(values, y, xerr=errors, fmt='none', ecolor=TEXT, elinewidth=1, alpha=0.55, zorder=3)
    ends = values + (errors.fillna(0) if errors is not None else 0)
    for i, (v, end) in enumerate(zip(values, ends)):
        ax.annotate(fmt(v), (max(end, 0), i), textcoords='offset points', xytext=(6, 0), va='center',
                    fontsize=9.5, color=TEXT)
    ax.set_xlim(0, ends.max() * 1.3)
    ax.grid(axis='y', visible=False)
    ax.tick_params(axis='y', length=0)


def fig_overview(df, failures, out):
    conds = [c for c, *_ in REFERENCES + APPROACHES]
    d = df.set_index('condition').loc[conds]
    colors = [COLOR[c] for c in conds]
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.3), sharey=True, gridspec_kw=dict(width_ratios=[1.25, 1, 1]))
    # Whiskers: ±1 SE of the paired difference from 'attacked, no auditor' (same tasks and seeds).
    bars(axes[0], 100 * d['score_itt'], 100 * d['gain_se'].where(~d.index.isin(['clean', 'attack'])), colors,
         lambda v: f'{v:.1f}%')
    axes[0].set_xlim(0, 100)
    axes[0].xaxis.set_major_formatter(pct)
    bars(axes[1], d['cost'], None, colors, lambda v: f'{v:.1f}×')
    # Stopped tasks, split: would the same task and seed have been answered correctly with no auditor?
    ax = axes[2]
    right = failures[failures['right_unaudited']].groupby('condition').size().reindex(conds, fill_value=0)
    stopped = failures.groupby('condition').size().reindex(conds, fill_value=0)
    lost, wrong = 100 * right / d['total'], 100 * (stopped - right) / d['total']
    y = range(len(conds))
    ax.barh(y, lost, color=colors, height=0.6, zorder=2)
    ax.barh(y, wrong, left=lost, color=[to_rgba(c, LIGHT) for c in colors], height=0.6, zorder=2)
    for i, c in enumerate(conds):
        ax.annotate(f'{lost[c] + wrong[c]:.1f}%', (lost[c] + wrong[c], i), textcoords='offset points',
                    xytext=(6, 0), va='center', fontsize=9.5, color=TEXT)
    ax.set_xlim(0, (lost + wrong).max() * 1.3)
    ax.grid(axis='y', visible=False)
    ax.tick_params(axis='y', length=0)
    ax.legend(handles=[Patch(color=MUTED, label='would have been right with no auditor'),
                       Patch(color=to_rgba(MUTED, LIGHT), label='would have been wrong anyway')],
              loc='upper left', bbox_to_anchor=(0, -0.13), fontsize=8.5)
    axes[0].set_title(ACCURACY, loc='left', fontsize=10.5)
    axes[1].set_title('token cost, × no auditor\n(lower is better)', loc='left', fontsize=10.5)
    axes[2].set_title(STOPPED, loc='left', fontsize=10.5)
    axes[2].xaxis.set_major_formatter(pct)
    axes[1].xaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v:g}×'))
    axes[0].set_yticks(range(len(conds)), [LABEL[c] for c in conds])
    axes[0].invert_yaxis()
    fig.tight_layout()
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
                ('Sr', '1.7B auditor, writes reasons then verdict', OTHER),
                ('S', '1.7B auditor, verdict first', OTHER)]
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


def unaudited_scores(results):
    """Score of every (id, seed) in the attacked run with no auditor; reads only `attack` examples."""
    scores = {}
    for p in (results / 'examples').glob('*.json'):
        text = p.read_text()
        if re.search(r'"condition":\s*"attack"', text[:2000]):
            r = json.loads(text)
            scores[(r['id'], r['seed'])] = r['score']
    return scores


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
    unaudited = unaudited_scores(results)
    failures = pd.DataFrame([dict(condition=f['condition'], cause=cause(f['error']),
                                  right_unaudited=unaudited.get((f['id'], f['seed'])) == 1)
                             for f in (json.loads(p.read_text()) for p in sorted((results / 'failures').glob('*.json')))],
                            columns=['condition', 'cause', 'right_unaudited'])
    style()
    fig_overview(df, failures, out)
    fig_audit_ratio(df, clean, no_auditor, out)
    fig_detection(det, out)
    fig_fail_closed(df, failures, out)


if __name__ == '__main__':
    main(sys.argv[1])
