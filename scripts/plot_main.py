"""Cost-effectiveness plot for an auditor-tier run: paired ITT gain vs. price-weighted cost.

    python scripts/plot_main.py <results-dir>     (after analyze_tiers.py; reads analysis/conditions.csv)

x: mean price-weighted tokens per example, as a multiple of the unaudited (`attack`) run.
y: paired intent-to-treat score gain over `attack` (±1 SE); dashed line = clean - attack, i.e.
full recovery. Uniform tiers are lines over the audit ratio; cascades and tier-aware runs are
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
OFFSETS = {'St': (-7, 6), 'Sr': (-7, -11), 'Sr>Lt': (7, -11), 'Lt': (7, -11)}  # avoid label collisions
FAMILIES = [  # fixed order -> fixed color slot
    ('L', '14B verdict-first (paper protocol)'), ('St', '1.7B thinking'), ('Lt', '14B thinking'),
    ('Sr', '1.7B reason-first'), ('S', '1.7B verdict-first'), ('St>Lt', 'cascade 1.7B thinking → 14B thinking'),
    ('Sr>Lt', 'cascade 1.7B reason-first → 14B thinking'), ('tiered', 'tier-aware scheduler')]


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
    fig, ax = plt.subplots(figsize=(8.2, 5.2), facecolor=SURFACE)
    ax.set_facecolor(SURFACE)
    if full is not None:
        ax.axhline(full, color=MUTED, lw=1, ls='--')
        ax.text(1.02, full, ' full recovery (clean − attack)', color=MUTED, fontsize=8, va='bottom')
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
        dx, dy = OFFSETS.get(fam, (6, 4))
        for xi, yi, r in zip(x, y, pts):  # selective direct labels: the audit ratio or budget
            if fam == 'S':
                continue  # single point; the legend names it
            m = re.match(r'(?:rho|tiered)(\d\d)(?:_(\w+))?', r['condition'])
            tag = f"ρ={int(m.group(1)) / 10:g}"
            if fam == 'tiered':
                tag += f", budget {m.group(2)}"
            ax.annotate(tag, (xi, yi), textcoords='offset points', xytext=(dx, dy), fontsize=7, color=MUTED,
                        ha='right' if dx < 0 else 'left')
    ax.set_xlabel('price-weighted tokens per example (× unaudited run)', color=TEXT)
    ax.set_ylabel('paired score gain over unaudited (ITT, ±1 SE)', color=TEXT)
    ax.tick_params(colors=MUTED)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    for side in ('left', 'bottom'):
        ax.spines[side].set_color(MUTED)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8, frameon=False, loc='upper left', bbox_to_anchor=(1.0, 1.0))
    fig.tight_layout()
    fig.savefig(out / 'analysis/cost_vs_gain.png', dpi=160, facecolor=SURFACE)
    print(out / 'analysis/cost_vs_gain.png')


if __name__ == '__main__':
    main(sys.argv[1])
