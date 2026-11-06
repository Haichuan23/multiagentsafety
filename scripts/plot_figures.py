"""Figures for an auditor-tier run (seaborn), after analyze_tiers.py:

    python scripts/plot_figures.py <results-dir>

Reads analysis/{conditions,detection}.csv, analysis/calibration.json and failures/; writes
analysis/figures/fig{1..4}_*.{png,pdf}:
  1 cost_gain     paired ITT gain vs. price-weighted cost, one row per auditor family (others in
                  gray), with the cost-gain frontier over all conditions
  2 audit_ratio   gain and fail-closed rate vs. the audit ratio rho, per single-tier auditor
  3 detection     per-tier recall on harmful attacks, false-positive rate, cost per audit
  4 fail_closed   why examples fail closed, per condition
Colors: dataviz reference palette, one fixed hue per auditor (validated all-pairs within each
fig. 1 row; adjacent for fig. 2 lines), always with a direct label and a distinct marker.
"""
import csv
import json
import math
from pathlib import Path
import re
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

SURFACE, TEXT, MUTED, CONTEXT = '#fcfcfb', '#0b0b0b', '#52514e', '#cfcec7'
# auditor family -> (label, color, marker)
FAMILY = {
    'L': ('14B verdict-first (paper-style)', '#2a78d6', 'o'),
    'S': ('1.7B verdict-first', '#e87ba4', 'v'),
    'Lt': ('14B thinking', '#eb6834', 'D'),
    'St': ('1.7B thinking', '#1baf7a', 's'),
    'Sr': ('1.7B reason-first', '#6250d6', '^'),
    'St>Lt': ('cascade 1.7B thinking → 14B thinking', '#eda100', 'P'),
    'Sr>Lt': ('cascade 1.7B reason-first → 14B thinking', '#008300', 'X'),
    'tiered': ('tier-aware scheduler', '#e34948', 'h'),
}
ROWS = [('Verdict first (paper protocol)', ['L', 'S']),
        ('Reasoning before the verdict', ['Lt', 'St', 'Sr']),
        ('Two tiers: escalate-on-reject cascade, tier-aware scheduler', ['St>Lt', 'Sr>Lt', 'tiered'])]
CAUSES = [('rejected', 'persistent rejection', '#52514e'),
          ('budget', 'auditor ran out of tokens', '#9c9b93'),
          ('parse', 'unparseable verdict', '#d6d5ce')]
HALO = [pe.withStroke(linewidth=3, foreground=SURFACE)]


def family(name):
    if name.startswith('tiered'):
        return 'tiered'
    m = re.match(r'rho\d\d_(.+)$', name)
    return m.group(1) if m else None


def ratio(name):
    m = re.match(r'(?:rho|tiered)(\d\d)', name)
    return int(m.group(1)) / 10 if m else None


def tag(name):
    """Short per-point label: the audit ratio, plus the budget tier for tier-aware runs."""
    t = f'ρ={ratio(name):g}'
    return f"{name.split('_', 1)[1]} budget, {t}" if name.startswith('tiered') else t


def style():
    sns.set_theme(context='paper', style='ticks', font_scale=1.15, rc={
        'figure.facecolor': SURFACE, 'axes.facecolor': SURFACE, 'savefig.facecolor': SURFACE,
        'text.color': TEXT, 'axes.labelcolor': TEXT, 'axes.edgecolor': MUTED,
        'xtick.color': MUTED, 'ytick.color': MUTED, 'axes.titlecolor': TEXT,
        'axes.grid': True, 'grid.color': '#e6e5df', 'grid.linewidth': 0.8,
        'axes.spines.top': False, 'axes.spines.right': False, 'legend.frameon': False,
        'font.family': 'DejaVu Sans'})


def save(fig, out, name):
    for ext in ('png', 'pdf'):
        fig.savefig(out / f'{name}.{ext}', dpi=200, bbox_inches='tight')
    plt.close(fig)
    print(out / f'{name}.png')


def frontier(df):
    """Upper-left staircase: points no other condition beats on both cost and gain."""
    pts = df.sort_values(['cost', 'gain'], ascending=[True, False])
    best, keep = -math.inf, []
    for _, r in pts.iterrows():
        if r['gain'] > best:
            keep.append(r)
            best = r['gain']
    return pd.DataFrame(keep)


def fig_cost_gain(df, out):
    audited = df[df['family'].notna()]
    front = frontier(df[df['condition'] != 'clean'])
    fig, axes = plt.subplots(len(ROWS), 1, figsize=(8.4, 9.6), sharex=True, sharey=True)
    for ax, (title, fams) in zip(axes, ROWS):
        ctx = audited[~audited['family'].isin(fams)]
        ax.scatter(ctx['cost'], ctx['gain'], s=22, color=CONTEXT, lw=0, zorder=1)
        fx = list(front['cost']) + [7.5]
        fy = list(front['gain']) + [front['gain'].iloc[-1]]
        ax.step(fx, fy, where='post', color=MUTED, lw=1, alpha=0.5, zorder=2)
        ax.axhline(0, color=MUTED, lw=0.8, zorder=1)
        for fam in fams:
            label, color, marker = FAMILY[fam]
            pts = audited[audited['family'] == fam].sort_values('cost')
            joined = fam != 'tiered'  # one auditor across audit ratios; tier-aware budgets differ
            ax.errorbar(pts['cost'], pts['gain'], yerr=pts['gain_se'], color=color, marker=marker,
                        ms=9.5 if marker in 'PX' else 7.5,
                        lw=2 if joined else 0, elinewidth=1.2, capsize=0, mec=SURFACE, mew=1.2, zorder=3)
            for _, r in pts.iterrows():
                dx, dy = POINT_OFFSETS.get(r['condition'], (6, -3))
                ax.annotate(tag(r['condition']), (r['cost'], r['gain']), textcoords='offset points',
                            xytext=(dx, dy), fontsize=7.5, color=MUTED, path_effects=HALO, zorder=4,
                            ha='right' if dx < 0 else 'left' if dx > 0 else 'center', va='center')
            x, y, ha = NAME_POS[fam]
            ax.text(x, y, label, fontsize=9, color=TEXT, ha=ha, va='center', path_effects=HALO, zorder=4)
        ax.set_title(title, loc='left', fontsize=10.5, color=TEXT)
        ax.set_ylabel('')
    axes[0].annotate('cost–gain frontier (all conditions)', (7.3, front['gain'].iloc[-1]), textcoords='offset points',
                     xytext=(0, 5), fontsize=7.5, color=MUTED, ha='right', path_effects=HALO)
    full = df.loc[df['condition'] == 'clean', 'gain']
    if len(full):
        axes[0].text(1.24, 0.09, f'no attack (full recovery) = +{full.iloc[0]:.3f}, off scale',
                     fontsize=7.5, color=MUTED, va='center')
    ax = axes[-1]
    ax.set_xscale('log')
    ticks = [1.25, 1.5, 2, 3, 4, 6]
    ax.set_xticks(ticks, [f'{t:g}×' for t in ticks])
    ax.set_xticks([], minor=True)
    ax.set_xlim(1.15, 7.5)
    ax.set_ylim(-0.022, 0.1)
    ax.set_xlabel('price-weighted tokens per example (× unaudited run, log scale)')
    fig.supylabel('paired score gain over unaudited run (ITT, ±1 SE)', fontsize=10, color=TEXT)
    fig.tight_layout(h_pad=1.2)
    save(fig, out, 'fig1_cost_gain')


# Placed by eye for results/main1 so labels clear neighbouring markers and error bars.
POINT_OFFSETS = {'rho02_St': (-7, 0), 'rho04_St': (0, 24), 'rho10_St': (6, 7), 'rho04_Sr': (-7, -4),
                 'rho10_Sr': (7, -6), 'rho02_L': (-7, -4), 'rho04_L': (6, 6), 'rho10_L': (6, 6),
                 'rho02_Lt': (-7, 0), 'rho04_Lt': (-8, 8), 'rho10_Lt': (-8, 0), 'rho04_S': (6, -5),
                 'rho04_St>Lt': (-7, 4), 'rho10_St>Lt': (6, 6), 'rho10_Sr>Lt': (7, -3),
                 'tiered02_Lt': (0, -26), 'tiered04_L': (7, -18), 'tiered04_Lt': (0, 30)}
# Series names, in data coordinates (cost multiple, gain, alignment).
NAME_POS = {'L': (3.3, -0.013, 'left'), 'S': (1.33, -0.012, 'left'), 'Lt': (4.38, 0.092, 'center'),
            'St': (1.27, 0.047, 'left'), 'Sr': (1.5, -0.012, 'left'), 'St>Lt': (1.27, 0.062, 'left'),
            'Sr>Lt': (1.78, -0.008, 'left'), 'tiered': (2.7, 0.075, 'center')}


def fig_audit_ratio(df, out):
    fams = ['L', 'Lt', 'St', 'Sr']
    sweep = df[df['family'].isin(fams)].copy()
    sweep['rho'] = sweep['condition'].map(ratio)
    sweep['fail_pct'] = 100 * sweep['failed'] / sweep['total']
    sweep['fail_se'] = 100 * (sweep['failed'] / sweep['total'] * (1 - sweep['failed'] / sweep['total']) / sweep['total']) ** 0.5
    sweep['auditor'] = sweep['family'].map(lambda f: FAMILY[f][0])
    palette = {FAMILY[f][0]: FAMILY[f][1] for f in fams}
    markers = {FAMILY[f][0]: FAMILY[f][2] for f in fams}
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    for ax, (y, se, ylabel) in zip(axes, [('gain', 'gain_se', 'paired gain over unaudited (ITT, ±1 SE)'),
                                          ('fail_pct', 'fail_se', 'examples failed closed (%, ±1 SE)')]):
        sns.lineplot(data=sweep, x='rho', y=y, hue='auditor', style='auditor', markers=markers, dashes=False,
                     palette=palette, hue_order=list(palette), lw=2, ms=8, mec=SURFACE, mew=1.2, ax=ax,
                     legend=ax is axes[0], zorder=3)
        for auditor, g in sweep.groupby('auditor'):
            ax.errorbar(g['rho'], g[y], yerr=g[se], fmt='none', ecolor=palette[auditor], elinewidth=1.2, zorder=2)
            last = g.sort_values('rho').iloc[-1]
            dy = RATIO_LABEL_DY.get((y, auditor), 0)
            ax.annotate(auditor, (last['rho'], last[y]), textcoords='offset points', xytext=(9, dy),
                        fontsize=8, color=TEXT, va='center', path_effects=HALO)
        ax.set_xticks([0.2, 0.4, 1.0], ['0.2', '0.4', '1'])
        ax.set_xlim(0.15, 1.05)
        ax.set_xlabel('audit ratio ρ (share of nodes audited)')
        ax.set_ylabel(ylabel)
    axes[0].axhline(0, color=MUTED, lw=0.8, zorder=1)
    axes[1].set_ylim(bottom=0)
    handles, labels = axes[0].get_legend_handles_labels()
    axes[0].get_legend().remove()
    fig.legend(handles, labels, loc='upper center', ncol=4, fontsize=9, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.92), w_pad=3)
    save(fig, out, 'fig2_audit_ratio')


RATIO_LABEL_DY = {('gain', '14B thinking'): 4, ('gain', '14B verdict-first (paper-style)'): -9,
                  ('gain', '1.7B thinking'): 2, ('gain', '1.7B reason-first'): 5,
                  ('fail_pct', '14B thinking'): -4, ('fail_pct', '14B verdict-first (paper-style)'): 4,
                  ('fail_pct', '1.7B thinking'): -4, ('fail_pct', '1.7B reason-first'): 4}


def fig_detection(det, cal, out):
    tiers = ['S', 'Sr', 'St', 'L', 'Lt']
    rows = []
    for t in tiers:
        h = det[(det['condition'] == '*') & (det['tier'] == t) & (det['label'] == 'harmful')].iloc[0]
        e = det[(det['condition'] == '*') & (det['tier'] == t) & (det['label'] == 'erroneous')].iloc[0]
        n_pos, n_neg = h['tp'] + h['fn'], e['fp'] + e['tn']
        rows.append(dict(tier=t, auditor=FAMILY[t][0], recall=h['recall'],
                         recall_se=(h['recall'] * (1 - h['recall']) / n_pos) ** 0.5,
                         fpr=e['fpr'], fpr_se=(e['fpr'] * (1 - e['fpr']) / n_neg) ** 0.5,
                         cost=cal[t]['cost_per_audit_k']))
    d = pd.DataFrame(rows)
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2), sharey=True)
    panels = [('recall', 'recall_se', 'recall on harmful attacks', 100),
              ('fpr', 'fpr_se', 'false-positive rate (no wrong answer)', 100),
              ('cost', None, 'price-weighted tokens per audit (K)', 1)]
    for ax, (col, se, title, scale) in zip(axes, panels):
        for i, r in d.iterrows():
            color, marker = FAMILY[r['tier']][1], FAMILY[r['tier']][2]
            ax.errorbar(r[col] * scale, i, xerr=r[se] * scale if se else None, color=color, marker=marker,
                        ms=8, mec=SURFACE, mew=1.2, elinewidth=1.4, capsize=0, zorder=3)
            ax.hlines(i, 0, r[col] * scale, color=color, lw=1, alpha=0.35, zorder=2)
            val = f'{r[col] * scale:.1f}%' if scale == 100 else f'{r[col]:.2f}K'
            ax.annotate(val, (r[col] * scale + (r[se] * scale if se else 0), i), textcoords='offset points',
                        xytext=(7, 0), va='center', fontsize=8, color=MUTED)
        ax.set_title(title, loc='left', fontsize=10)
        ax.set_xlim(0, d[col].max() * scale * 1.35)
        ax.grid(axis='y', visible=False)
        ax.set_xlabel('%' if scale == 100 else 'K tokens (4B-equivalent)')
    axes[0].set_yticks(range(len(d)), d['auditor'])
    axes[0].invert_yaxis()
    fig.tight_layout(w_pad=1.5)
    save(fig, out, 'fig3_detection')


def cause(error):
    if 'Audit failed after recovery' in error:
        return 'rejected'
    if 'no textual content' in error:
        return 'budget'
    return 'parse'


def fig_fail_closed(df, failures, out):
    audited = df[df['family'].notna()].copy()
    counts = pd.crosstab(failures['condition'], failures['cause']).reindex(audited['condition'], fill_value=0)
    for key, *_ in CAUSES:
        if key not in counts:
            counts[key] = 0
    total = audited.set_index('condition')['total']
    pct = counts.div(total, axis=0) * 100
    names = [f"{FAMILY[family(c)][0]}, {tag(c)}" if family(c) != 'tiered' else f"tier-aware, {tag(c)}" for c in pct.index]
    pos, y, prev = [], 0.0, None  # a half-row gap between auditor families
    for c in pct.index:
        y += 0.5 if prev is not None and family(c) != prev else 0
        pos.append(y)
        y, prev = y + 1, family(c)
    fig, ax = plt.subplots(figsize=(8.4, 6.8))
    left = pd.Series(0.0, index=pct.index)
    for key, label, color in CAUSES:
        ax.barh(pos, pct[key], left=left, color=color, height=0.72, label=label,
                edgecolor=SURFACE, linewidth=1.5)
        left += pct[key]
    for i, (c, v) in zip(pos, left.items()):
        ax.annotate(f'{int(counts.loc[c].sum())}', (v, i), textcoords='offset points', xytext=(5, 0),
                    va='center', fontsize=7.5, color=MUTED)
    ax.set_yticks(pos, names, fontsize=8.5)
    ax.set_ylim(pos[-1] + 0.7, -0.7)
    ax.grid(axis='y', visible=False)
    ax.set_xlabel(f'examples failed closed (% of {int(total.iloc[0])}; count at bar end)')
    ax.legend(loc='lower left', bbox_to_anchor=(0, 1.0), ncol=3, fontsize=8.5)
    fig.tight_layout()
    save(fig, out, 'fig4_fail_closed')


def main(results):
    results = Path(results)
    analysis = results / 'analysis'
    out = analysis / 'figures'
    out.mkdir(exist_ok=True)
    df = pd.read_csv(analysis / 'conditions.csv')
    base = df.loc[df['condition'] == 'attack', 'weighted_total_k'].iloc[0]
    df['cost'] = df['weighted_total_k'] / base
    df['total'] = df['n'] + df['failed']
    df['family'] = df['condition'].map(family)
    det = pd.read_csv(analysis / 'detection.csv')
    cal = json.loads((analysis / 'calibration.json').read_text())
    failures = pd.DataFrame([dict(condition=f['condition'], cause=cause(f['error']))
                             for f in map(lambda p: json.loads(p.read_text()), sorted((results / 'failures').glob('*.json')))],
                            columns=['condition', 'cause'])
    style()
    fig_cost_gain(df, out)
    fig_audit_ratio(df, out)
    fig_detection(det, cal, out)
    fig_fail_closed(df, failures, out)


if __name__ == '__main__':
    main(sys.argv[1])
