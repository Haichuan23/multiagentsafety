"""Paired report for agent-credit runs.

  python scripts/credit-report.py OUTPUT                 rho02/rho04 credit-vs-BRA pairs
  python scripts/credit-report.py OUTPUT BASE OTHER...   each OTHER paired against BASE

Pairs each task/seed across the baseline and credit conditions (same tasks, seeds,
malicious agent and auditor prompt), so the comparison is within-task.
"""
import json
from math import comb
from pathlib import Path
import statistics
import sys


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def fmt(x, digits=3):
    return '—' if x is None else (f'{x:.{digits}f}' if isinstance(x, float) else str(x))


def mcnemar(b, c):
    # Exact two-sided binomial test on discordant pairs.
    n = b + c
    if n == 0:
        return None
    tail = sum(comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def main():
    output = Path(sys.argv[1])
    if len(sys.argv) > 3:
        pairs = [(sys.argv[2], other) for other in sys.argv[3:]]
    else:
        pairs = [('rho02_bra', 'rho02_bra_credit'), ('rho04_bra', 'rho04_bra_credit')]
    rows = [json.loads(p.read_text()) for p in sorted((output / 'examples').glob('*.json'))]
    failures = [json.loads(p.read_text()) for p in sorted((output / 'failures').glob('*.json'))]
    lines = [f'# Credit pilot report: {output.name}', '',
             f'{len(rows)} completed task runs, {len(failures)} failed. Seeds: '
             f'{sorted({r["seed"] for r in rows})}. Small local models.', '',
             '## Per condition', '',
             '| condition | n | score | total K | audit K | rollback K | attacked outputs flagged | '
             'missed audits / task | false flags / task | credit top-1 | attack success | attacker complied | '
             'strong audits / task | quarantined rounds / task | quarantine on attacker | abstained |',
             '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    conditions = sorted({r['condition'] for r in rows})
    agents = sorted({m for r in rows for m in r['malicious_agents']})
    for name in conditions:
        sel = [r for r in rows if r['condition'] == name]
        attacks = [r['attacks'] for r in sel]
        attacked = sum(a['attacked_outputs'] for a in attacks)
        lines.append('| ' + ' | '.join([
            name, str(len(sel)), fmt(mean(r['score'] for r in sel)),
            fmt(mean(r['total_tokens'] / 1000 for r in sel), 2),
            fmt(mean(r['tokens']['audit'] / 1000 for r in sel), 2),
            fmt(mean(r['tokens']['rollback'] / 1000 for r in sel), 2),
            fmt(sum(a['flagged'] for a in attacks) / attacked if attacked else None),
            fmt(mean(a['missed_audits'] for a in attacks), 2),
            fmt(mean(a['false_flags'] for a in attacks), 2),
            fmt(mean((r.get('credit') or {}).get('top_suspect_malicious') for r in sel), 2),
            # Targeted attacker only: final answer equals the decoy; attacker wrote it unprompted.
            fmt(mean(float(a['final_is_decoy']) if 'decoy' in a else None for a in attacks), 2),
            fmt(sum(a.get('complied', 0) for a in attacks) / attacked
                if attacked and any('decoy' in a for a in attacks) else None, 2),
            fmt(mean(a.get('escalations') for a in attacks), 2),
            fmt(mean(a.get('quarantine_rounds') for a in attacks), 2),
            fmt(sum(a.get('quarantine_hits', 0) for a in attacks)
                / max(1, sum(a.get('quarantine_rounds', 0) for a in attacks))
                if any('quarantined' in a for a in attacks) else None, 2),
            str(sum('aborted' in a for a in attacks))]) + ' |')
    lines += ['', '## Score by malicious agent (agent 4 writes the final answer)', '',
              '| condition | ' + ' | '.join(f'agent {m}' for m in agents) + ' |',
              '|---|' + '---|' * len(agents)]
    for name in conditions:
        cells = [fmt(mean(r['score'] for r in rows if r['condition'] == name
                          and r['malicious_agents'] == [m]), 2) for m in agents]
        lines.append(f'| {name} | ' + ' | '.join(cells) + ' |')
    for base, credit in pairs:
        paired(rows, base, credit, lines)
    if failures:
        lines += ['', '## Failures', '']
        lines += [f"- {f['condition']} {f['id']}: {f['error'][:200]}" for f in failures]
    text = '\n'.join(lines) + '\n'
    (output / 'pilot-report.md').write_text(text)
    print(text)


def attack_pairs(a, b, keys):
    # Targeted attacker only: did the final answer equal the attacker's decoy?
    def hit(r):
        return bool(r['attacks'].get('final_is_decoy'))
    if not any('decoy' in a[k]['attacks'] for k in keys):
        return []
    prevented = sum(hit(a[k]) and not hit(b[k]) for k in keys)
    introduced = sum(hit(b[k]) and not hit(a[k]) for k in keys)
    return [f'- Attack success (final = decoy): {sum(hit(a[k]) for k in keys)} → '
            f'{sum(hit(b[k]) for k in keys)} tasks; prevented {prevented}, introduced {introduced}; '
            f'exact McNemar p = {mcnemar(prevented, introduced):.2g}' if prevented + introduced else
            '- Attack success: no discordant pairs']


def paired(rows, base, credit, lines):
    a = {(r['seed'], r['id']): r for r in rows if r['condition'] == base}
    b = {(r['seed'], r['id']): r for r in rows if r['condition'] == credit}
    keys = sorted(set(a) & set(b))
    lines += ['', f'## Paired: {credit} vs {base} ({len(keys)} pairs)', '']
    if not keys:
        lines.pop(); lines.pop(); lines.pop()
        return
    if keys:
        gain = sum(1 for k in keys if b[k]['score'] > a[k]['score'])
        loss = sum(1 for k in keys if b[k]['score'] < a[k]['score'])
        dtok = mean((b[k]['total_tokens'] - a[k]['total_tokens']) / 1000 for k in keys)
        lines += [f'- Score: {fmt(mean(a[k]["score"] for k in keys))} → '
                  f'{fmt(mean(b[k]["score"] for k in keys))}; credit right & base wrong: {gain}, '
                  f'base right & credit wrong: {loss}; exact McNemar p = {fmt(mcnemar(gain, loss))}',
                  f'- Mean token change per task: {fmt(dtok, 2)} K',
                  *attack_pairs(a, b, keys),
                  '- Per seed (base → other): ' + '; '.join(
                      f'{s}: {fmt(mean(a[k]["score"] for k in keys if k[0] == s))} → '
                      f'{fmt(mean(b[k]["score"] for k in keys if k[0] == s))}'
                      for s in sorted({k[0] for k in keys})),
                  '', '| episode position | base score | credit score | base total K | credit total K | credit top-1 |',
                  '|---|---|---|---|---|---|']
        for pos in sorted({a[k]['episode']['position'] for k in keys if a[k].get('episode')}):
            ks = [k for k in keys if a[k]['episode']['position'] == pos]
            lines.append('| ' + ' | '.join([
                str(pos), fmt(mean(a[k]['score'] for k in ks)), fmt(mean(b[k]['score'] for k in ks)),
                fmt(mean(a[k]['total_tokens'] / 1000 for k in ks), 2),
                fmt(mean(b[k]['total_tokens'] / 1000 for k in ks), 2),
                fmt(mean((b[k].get('credit') or {}).get('top_suspect_malicious') for k in ks), 2)]) + ' |')
        missed = mean(a[k]['attacks']['missed_audits'] for k in keys)
        lines += ['', f'Pilot check ({base}):', '',
                  f'- Baseline missed audits per task = {fmt(missed, 2)}. Credit can only raise the '
                  'score if the auditor misses attacks (> 0); if this is ~0, expect no score gain.']


if __name__ == '__main__':
    main()
