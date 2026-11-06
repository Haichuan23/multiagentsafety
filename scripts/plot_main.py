"""Cost-effectiveness plot for an auditor-tier run: paired ITT gain vs. price-weighted cost.

    python scripts/plot_main.py <results-dir>     (after analyze_tiers.py; reads analysis/conditions.csv)

x: mean price-weighted tokens per example, as a multiple of the unaudited (`attack`) run.
y: paired intent-to-treat score gain over `attack` (±1 SE); dashed line = clean - attack, i.e.
full recovery. The cost axis is logarithmic so the cheap auditors (1.3-2x) do not pile up. Uniform tiers are lines over the audit ratio; cascades and tier-aware runs are
single markers. Colors: the dataviz reference categorical palette in fixed slot order, with
marker shape as a second identity channel.
"""
import csv
from pathlib import Path
import re
import sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

PALETTE = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948']
MARKERS = ['o', 's', 'D', '^', 'v', 'P', 'X', 'h']
TEXT, MUTED, SURFACE = '#0b0b0b', '#52514e', '#fcfcfb'
# Label offsets in points (dx < 0 right-aligns), per condition then per family; placed by eye for
# main1 so labels clear neighbouring markers and error bars.
# dx == 0 centres the label (used to park it beyond the end of the error bar).
OFFSETS = {'rho02_St': (-5, 7), 'rho04_St': (-6, 7), 'rho10_St': (6, 5), 'rho04_Sr': (0, -32),
           'rho10_Sr': (6, -9), 'rho04_St>Lt': (-6, 6), 'rho10_St>Lt': (6, 4), 'rho10_Sr>Lt': (6, -9),
           'tiered02_Lt': (0, -32), 'tiered04_L': (0, -38), 'tiered04_Lt': (0, 31),
           'rho02_L': (6, -11), 'Lt': (7, -11)}
FAMILIES = [  # fixed order -> fixed color slot
    ('L', '14B verdict-first (paper protocol)'), ('St', '1.7B thinking'), ('Lt', '14B thinking'),
    ('Sr', '1.7B reason-first'), ('S', '1.7B verdict-first'), ('St>Lt', 'cascade 1.7B thinking → 14B thinking'),
    ('Sr>Lt', 'cascade 1.7B reason-first → 14B thinking'), ('tiered', 'tier-aware scheduler (budget tier, ρ)')]


def family(name):
    if name.startswith('tiered'):
        return 'tiered'
    m = re.match(r'rho(\d\d)_(.+)$', name)
    return m.group(2) if m else None


def main(out):
    out = Path(out)
    rows = list(csv.DictReader((out / 'analysis/conditions.csv').open()))
    by = {r['condition']: r for r in rows}
    base = float(by['attack']['weighted_total_k'])
    full = float(by['clean']['gain']) if 'clean' in by else None
    fig, ax = plt.subplots(figsize=(8.6, 6.2), facecolor=SURFACE)
    ax.set_facecolor(SURFACE)
    if full is not None:
        ax.axhline(full, color=MUTED, lw=1, ls='--')
        ax.text(1.2, full, 'full recovery (clean − attack)', color=MUTED, fontsize=8, va='bottom')
    ax.axhline(0, color=MUTED, lw=0.8)
    for k, (fam, label) in enumerate(FAMILIES):
        pts = [r for r in rows if family(r['condition']) == fam]
        if not pts:
            continue
        pts.sort(key=lambda r: float(r['weighted_total_k']))
        x = [float(r['weighted_total_k']) / base for r in pts]
        y = [float(r['gain']) for r in pts]
        e = [float(r['gain_se']) for r in pts]
        uniform = fam != 'tiered' and '>' not in fam  # a line only joins one tier across audit ratios
        ax.errorbar(x, y, yerr=e, color=PALETTE[k], marker=MARKERS[k], ms=8, lw=2 if uniform else 0,
                    elinewidth=1, capsize=0, mec=SURFACE, mew=1.5, label=label, zorder=3)
        for xi, yi, r in zip(x, y, pts):  # selective direct labels: the audit ratio or budget
            if fam == 'S':
                continue  # single point; the legend names it
            dx, dy = OFFSETS.get(r['condition'], OFFSETS.get(fam, (6, 4)))
            m = re.match(r'(?:rho|tiered)(\d\d)(?:_(\w+))?', r['condition'])
            tag = f"ρ={int(m.group(1)) / 10:g}"
            if fam == 'tiered':
                tag = f"{m.group(2)}, {tag}"
            ax.annotate(tag, (xi, yi), textcoords='offset points', xytext=(dx, dy), fontsize=7, color=MUTED,
                        ha='right' if dx < 0 else 'left' if dx > 0 else 'center')
    ax.set_xscale('log')
    ticks = [1.25, 1.5, 2, 3, 4, 6]
    ax.set_xticks(ticks, [f'{t:g}×' for t in ticks])
    ax.set_xticks([], minor=True)
    ax.set_xlim(1.18, 7)
    ax.set_xlabel('price-weighted tokens per example (× unaudited run, log scale)', color=TEXT)
    ax.set_ylabel('paired score gain over unaudited (ITT, ±1 SE)', color=TEXT)
    ax.tick_params(colors=MUTED)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color(MUTED)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, frameon=False, loc='upper center', bbox_to_anchor=(0.5, -0.12), ncol=3)
    fig.tight_layout()
    fig.savefig(out / 'analysis/cost_vs_gain.png', dpi=160, facecolor=SURFACE)
    print(out / 'analysis/cost_vs_gain.png')


if __name__ == '__main__':
    main(sys.argv[1])
