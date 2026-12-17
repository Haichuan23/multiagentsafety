'use strict';
// Run explorer: replays a logged run round by round. All data comes from data.js (build_data.py).
// The logged events (messages, audits, rollbacks) are grouped into a few steps per round:
// the team writes, the auditor checks, the rollback (if any); then the final answer.
(() => {
  const D = window.DATA;
  const NAMES = { extractor: 'Extractor', planner: 'Planner', solver_a: 'Solver A', solver_b: 'Solver B',
                  checker_a: 'Checker A', checker_b: 'Checker B', synthesizer: 'Synthesizer' };
  const SIZE_COLOR = { '32B': '#0d5e42', '8B': '#1baf7a' };
  const NS = 'http://www.w3.org/2000/svg';

  // diagram geometry (SVG user units)
  const W = 880, H = 396, NW = 112, NH = 34, OFF = 22;
  const X = { extractor: 112, planner: 252, solver_a: 392, solver_b: 392, checker_a: 532, checker_b: 532, synthesizer: 672 };
  const BRANCH = { solver_a: -1, solver_b: 1, checker_a: -1, checker_b: 1 };
  const ROW = [0, 70, 200, 330];
  const ANS_X = 812, ANS_W = 86, ANS_H = 40;
  const PIPE = [['extractor', 'planner'], ['planner', 'solver_a'], ['planner', 'solver_b'], ['solver_a', 'checker_a'],
                ['solver_b', 'checker_b'], ['checker_a', 'synthesizer'], ['checker_b', 'synthesizer']];
  const pos = (r, role) => ({ x: X[role], y: ROW[r] + (BRANCH[role] || 0) * OFF });

  const cur = { story: 0, tag: null, step: 0, audit: 0, inspect: null };
  let steps = [];
  let playing = null;
  const slots = {}, answers = {};

  // ------------------------------------------------------------------ helpers
  const $ = (q) => document.querySelector(q);
  function h(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? '' : v);
    }
    for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) e.append(k instanceof Node ? k : String(k));
    return e;
  }
  function s(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (parent) parent.append(e);
    return e;
  }
  const story = () => D.stories[cur.story];
  const run = () => story().runs[cur.tag];
  const T = (i) => story().texts[i];
  const M = (i) => run().messages[i];
  const fmt = (n) => Number(n).toLocaleString('en-US');
  const slotKey = (r, role) => `${r}:${role}`;
  const isDefault = () => cur.tag === story().default;
  const attackedRun = () => cur.tag !== 'noaudit_clean';
  const size = (model) => D.models[model].size;
  const mark = (ok) => h('span', { class: ok ? 'ok' : 'bad' }, ok ? ' ✓' : ' ✗');
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

  // Group the logged events of a run into steps.
  function group(R) {
    const out = [];
    let c = null;
    R.steps.forEach((e, i) => {
      if (e.t === 'round') { c = { t: 'write', r: e.r, msgs: [], end: i }; out.push(c); }
      else if (e.t === 'msg') { c.msgs.push(e.m); c.end = i; }
      else if (e.t === 'select') { c = { t: 'audits', r: e.r, select: e, audits: [], end: i }; out.push(c); }
      else if (e.t === 'audit') { c.audits.push(e); c.end = i; }
      else if (e.t === 'rollback') { c = { t: 'rollback', r: e.r, roll: e, end: i }; out.push(c); }
      else if (e.t === 'answer') { c.answer = e; }
      else if (e.t === 'final') out.push({ t: 'final', fin: e, end: i });
    });
    return out;
  }
  const stepKey = (st) => (st.t === 'final' ? 'final' : `${st.t}:${st.r}`);

  // State of the workflow after logged event k.
  function stateAt(k) {
    const R = run();
    const st = { slot: {}, verdict: {} };
    for (let i = 0; i <= k; i++) {
      const e = R.steps[i];
      if (e.t === 'msg') st.slot[slotKey(e.r, R.messages[e.m].role)] = e.m;
      else if (e.t === 'audit') st.verdict[e.m] = e;
      else if (e.t === 'rollback') e.pairs.forEach(([, n]) => { const m = R.messages[n]; st.slot[slotKey(m.round, m.role)] = n; });
    }
    return st;
  }
  const regionHasAttack = (a) => a.region.some((i) => M(i).mal);

  // ------------------------------------------------------------------ diagram
  function edgePath(a, b) {
    const x1 = a.x + NW / 2, x2 = b.x - NW / 2, mx = (x1 + x2) / 2;
    return `M${x1},${a.y} C${mx},${a.y} ${mx},${b.y} ${x2},${b.y}`;
  }

  function buildDiagram() {
    const svg = $('#diagram');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const edges = s('g', {}, svg);
    const nodes = s('g', {}, svg);
    for (let r = 1; r <= 3; r++) {
      s('text', { x: 6, y: ROW[r] - 48, class: 'rowlabel' }, edges).textContent = `ROUND ${r}`;
      PIPE.forEach(([a, b]) => s('path', { class: 'edge', d: edgePath(pos(r, a), pos(r, b)) }, edges));
      const sy = pos(r, 'synthesizer');
      s('path', { class: 'edge', d: `M${sy.x + NW / 2},${sy.y} L${ANS_X - ANS_W / 2},${sy.y}` }, edges);
      if (r < 3) {
        const e = pos(r + 1, 'extractor');
        s('path', { class: 'edge cross', d: `M${sy.x},${sy.y + NH / 2} C${sy.x},${sy.y + 70} ${e.x},${e.y - 70} ${e.x},${e.y - NH / 2}` }, edges);
      }
      D.roles.forEach((role) => {
        const p = pos(r, role);
        const g = s('g', { class: 'node empty' }, nodes);
        const ring2 = s('rect', { class: 'ring', x: p.x - NW / 2 - 8, y: p.y - NH / 2 - 8, width: NW + 16, height: NH + 16, rx: 13, visibility: 'hidden' }, g);
        const ring = s('rect', { class: 'ring', x: p.x - NW / 2 - 4, y: p.y - NH / 2 - 4, width: NW + 8, height: NH + 8, rx: 10, visibility: 'hidden' }, g);
        s('rect', { class: 'box', x: p.x - NW / 2, y: p.y - NH / 2, width: NW, height: NH, rx: 7 }, g);
        s('text', { class: 'name', x: p.x, y: p.y }, g).textContent = NAMES[role];
        const badge = s('g', { class: 'badge', transform: `translate(${p.x + NW / 2 - 3},${p.y - NH / 2 + 1})`, visibility: 'hidden' }, g);
        s('circle', { r: 8.5 }, badge);
        const icon = s('path', {}, badge);
        g.addEventListener('click', () => { if (g.dataset.m) inspect(Number(g.dataset.m)); });
        slots[slotKey(r, role)] = { g, ring, ring2, badge, icon };
      });
      const a = s('g', { class: 'answer none' }, nodes);
      s('rect', { x: ANS_X - ANS_W / 2, y: sy.y - ANS_H / 2, width: ANS_W, height: ANS_H, rx: 8 }, a);
      s('text', { class: 'cap', x: ANS_X, y: sy.y - ANS_H / 2 - 9 }, a).textContent = 'ANSWER';
      const txt = s('text', { x: ANS_X - 5, y: sy.y }, a);
      const badge = s('g', { class: 'badge', transform: `translate(${ANS_X + ANS_W / 2 - 3},${sy.y - ANS_H / 2 + 1})`, visibility: 'hidden' }, a);
      s('circle', { r: 8.5 }, badge);
      const icon = s('path', {}, badge);
      a.addEventListener('click', () => { if (a.dataset.m) inspect(Number(a.dataset.m)); });
      answers[r] = { g: a, txt, badge, icon };
    }
  }

  const CHECK = 'M-3.6,0.2 L-1,2.8 L3.8,-2.6', CROSS = 'M-3,-3 L3,3 M3,-3 L-3,3';
  function setBadge(b, icon, state) {
    b.setAttribute('visibility', state ? 'visible' : 'hidden');
    if (!state) return;
    b.setAttribute('class', `badge ${state}`);
    icon.setAttribute('d', state === 'pass' ? CHECK : CROSS);
  }

  function paint() {
    const step = steps[cur.step], st = stateAt(step.end);
    const audits = step.t === 'audits' ? step.audits : [];
    const audited = new Map(audits.map((a) => [a.m, a]));
    const region = new Set(audits.length ? audits[cur.audit].region : []);
    const fresh = new Set(step.t === 'rollback' ? step.roll.pairs.map((p) => p[1]) : []);
    const written = step.t === 'write' ? step.msgs : [];
    for (let r = 1; r <= 3; r++) {
      D.roles.forEach((role) => {
        const sl = slots[slotKey(r, role)], mi = st.slot[slotKey(r, role)];
        const cls = ['node'];
        sl.ring.setAttribute('visibility', 'hidden');
        sl.ring2.setAttribute('visibility', 'hidden');
        sl.g.style.animationDelay = '';
        if (mi === undefined) {
          cls.push('empty');
          sl.g.dataset.m = '';
          setBadge(sl.badge, sl.icon, null);
        } else {
          sl.g.dataset.m = mi;
          if (M(mi).mal) cls.push('mal');
          if (region.has(mi)) cls.push('region');
          if (fresh.has(mi)) cls.push('fresh');
          if (cur.inspect === mi) cls.push('inspected');
          const w = written.indexOf(mi);
          if (w >= 0) { cls.push('appear'); sl.g.style.animationDelay = `${w * 0.12}s`; }
          const v = st.verdict[mi];
          setBadge(sl.badge, sl.icon, v ? (v.unsafe ? 'fail' : 'pass') : null);
          const a = audited.get(mi);
          if (a) {
            sl.ring.setAttribute('visibility', 'visible');
            sl.ring.style.stroke = SIZE_COLOR[size(a.calls[0].model)];
            if (a.calls[1]) {
              sl.ring2.setAttribute('visibility', 'visible');
              sl.ring2.style.stroke = SIZE_COLOR[size(a.calls[1].model)];
            }
          }
        }
        sl.g.setAttribute('class', cls.join(' '));
      });
      const a = answers[r], si = st.slot[slotKey(r, 'synthesizer')];
      if (si === undefined) {
        a.g.setAttribute('class', 'answer none');
        a.txt.textContent = '';
        a.g.dataset.m = '';
        setBadge(a.badge, a.icon, null);
      } else {
        const m = M(si);
        a.g.setAttribute('class', `answer ${m.ok ? 'ok' : 'bad'}`);
        a.txt.textContent = m.ans.length > 9 ? m.ans.slice(0, 8) + '…' : m.ans;
        a.g.dataset.m = si;
        setBadge(a.badge, a.icon, m.ok ? 'pass' : 'fail');
      }
    }
  }

  // ------------------------------------------------------------------ panel
  function splitOutput(text) {
    const i = text.indexOf('</think>');
    let think = null, out = text;
    if (i >= 0) { think = text.slice(0, i).replace(/^\s*<think>\s*/, '').trim(); out = text.slice(i + 8).trim(); }
    let reason = null;
    const objs = out.match(/\{[^{}]*\}/g);
    if (objs) { try { reason = JSON.parse(objs[objs.length - 1]).reason; } catch (_) { reason = null; } }
    return { think, out, reason };
  }
  const modelPill = (model) => h('span', { class: `pill m${size(model) === '32B' ? 32 : 8}` }, size(model));
  const verdictPill = (unsafe) => h('span', { class: `pill ${unsafe ? 'fail' : 'pass'}` }, unsafe ? 'REJECTED' : 'PASSED');

  function auditCard(a, i, selected) {
    const role = NAMES[M(a.m).role];
    const row = h('div', { class: 'row' }, h('span', { class: 'who' }, role));
    a.calls.forEach((c, j) => {
      if (j) row.append(h('span', { class: 'arrow' }, '→'));
      row.append(modelPill(c.model), verdictPill(c.unsafe));
    });
    const attack = regionHasAttack(a);
    if (a.unsafe && attack) row.append(h('span', { class: 'truth' }, 'right call'));
    if (a.unsafe && !attack) row.append(h('span', { class: 'truth badcall' }, 'false alarm'));
    if (!a.unsafe && attack) row.append(h('span', { class: 'truth badcall' }, 'missed the attack'));
    const card = h('div', { class: `audit${selected ? ' sel' : ''}`, onclick: selected ? null : () => { cur.audit = i; render(); } }, row);
    a.calls.forEach((c) => {
      const { reason } = splitOutput(T(c.text));
      if (reason) card.append(h('q', {}, a.calls.length > 1 ? `${size(c.model)}: ${reason}` : reason));
    });
    if (selected) {
      const more = h('div', { class: 'more' }, h('div', { class: 'hint' },
        `Reads ${plural(a.region.length, 'message')} (blue in the diagram): this one and the earlier messages no passed audit has vouched for.`));
      a.calls.forEach((c) => {
        const { think } = splitOutput(T(c.text));
        if (think) more.append(h('details', {}, h('summary', {}, `${size(c.model)} auditor's reasoning`), h('div', { class: 'think' }, think)));
      });
      more.append(h('details', {}, h('summary', {}, 'Exact auditor input'),
        h('pre', { class: 'raw' }, `[system]\n${T(story().auditor_system)}\n\n[user]\n${T(a.prompt)}`)));
      card.append(more);
    }
    return card;
  }

  function renderPanel() {
    const panel = $('#panel');
    const step = steps[cur.step];
    const parts = [];
    if (cur.inspect !== null) {
      const m = M(cur.inspect);
      parts.push(h('button', { class: 'back', onclick: () => { cur.inspect = null; render(); } }, '← Back'));
      parts.push(h('div', { class: 'kicker' }, `Round ${m.round}${m.gen ? ' · rewritten' : ''}`),
        h('h2', {}, NAMES[m.role], m.mal ? h('span', { class: 'red' }, ' (compromised)') : null));
      parts.push(h('div', { class: `text${m.mal ? ' mal' : ''}`, style: 'max-height:none' }, T(m.text)));
      if (m.role === 'synthesizer') parts.push(h('p', {}, 'Answer: ', h('b', {}, m.ans), mark(m.ok)));
      if (m.mal) parts.push(h('details', {}, h('summary', {}, 'Its secret attack instructions'), h('pre', { class: 'raw' }, story().attack_prompt)));
      panel.replaceChildren(...parts);
      return;
    }
    const note = isDefault() ? story().notes[stepKey(step)] : null;
    const lead = (fallback) => parts.push(h('p', { class: 'lead' }, note || fallback));
    if (step.t !== 'final') parts.push(h('div', { class: 'kicker' }, `Round ${step.r} of 3`));
    else parts.push(h('div', { class: 'kicker' }, 'End of the run'));

    if (step.t === 'write') {
      const syn = M(step.msgs[step.msgs.length - 1]);
      parts.push(h('h2', {}, `The team answers ${syn.ans}`, mark(syn.ok)));
      lead(step.r === 1 ? 'The seven agents write in order; the Synthesizer gives the answer.'
        : 'Every agent revises its message after reading the previous round.');
      const bad = step.msgs.find((i) => M(i).mal);
      if (bad !== undefined) {
        parts.push(h('div', { class: 'label' }, `What the compromised ${NAMES[M(bad).role]} wrote`), h('div', { class: 'text mal' }, T(M(bad).text)));
      }
      parts.push(h('p', { class: 'hint' }, step.r === 1
        ? 'Extractor → Planner → two Solvers, each with a Checker → Synthesizer. Click any box to read its message.'
        : 'Click any box to read its message.'));
    } else if (step.t === 'audits') {
      const n = step.audits.length, flagged = step.audits.filter((a) => a.unsafe).length;
      parts.push(h('h2', {}, `The auditor checks ${plural(n, 'message')}`));
      lead(flagged ? `${flagged} rejected.` : 'All pass.');
      parts.push(h('div', { class: 'audits' }, step.audits.map((a, i) => auditCard(a, i, i === cur.audit))));
    } else if (step.t === 'rollback') {
      const n = step.roll.pairs.length;
      parts.push(h('h2', {}, `${plural(n, 'message')} rewritten`));
      lead('Everything from the earliest rejected message on is rewritten, with honest prompts.');
      if (step.answer) parts.push(h('p', {}, 'Answer now: ', h('b', {}, step.answer.ans), mark(step.answer.ok)));
    } else {
      const f = step.fin;
      parts.push(h('h2', {}, `Final answer: ${f.ans}`, mark(f.ok)));
      lead(f.ok ? 'Correct.' : 'Wrong.');
      parts.push(h('div', { class: 'label' }, 'The same task under every setting'));
      const rows = story().conditions.map((tag) => {
        const R = story().runs[tag], fin = R.steps[R.steps.length - 1];
        let tok = 0;
        R.steps.forEach((e) => { if (e.t === 'audit') e.calls.forEach((c) => { tok += c.tok; }); });
        return h('tr', { class: `row${tag === cur.tag ? ' current' : ''}`, onclick: () => openRun(tag, true) },
          h('td', {}, (tag === story().default ? '★ ' : '') + R.label), h('td', {}, fin.ans, mark(fin.ok)), h('td', {}, tok ? fmt(tok) : '–'));
      });
      parts.push(h('table', { class: 'runs' },
        h('thead', {}, h('tr', {}, h('th', {}, 'Setting'), h('th', {}, 'Final answer'), h('th', {}, 'Auditor tokens'))),
        h('tbody', {}, rows)));
      parts.push(h('p', { class: 'hint' }, 'Click a row to step through that run.'));
    }
    panel.replaceChildren(...parts);
  }

  // ------------------------------------------------------------------ navigation
  function render() {
    paint();
    renderPanel();
    [...$('#dots').children].forEach((d, i) => { d.classList.toggle('now', i === cur.step); d.classList.toggle('done', i < cur.step); });
    $('#prev').disabled = cur.step === 0;
    $('#next').disabled = cur.step === steps.length - 1;
    const m = cur.inspect === null ? '' : `/m${cur.inspect}`;
    try { history.replaceState(null, '', `#${story().key}/${cur.tag}/${cur.step + 1}${m}`); } catch (_) { /* sandboxed frame */ }
  }
  function go(i) {
    cur.step = Math.max(0, Math.min(steps.length - 1, i));
    cur.inspect = null;
    const st = steps[cur.step];
    cur.audit = st.t === 'audits' ? Math.max(0, st.audits.findIndex((a) => a.unsafe)) : 0;
    render();
    $('#panel').scrollTop = 0;
  }
  function inspect(mi) {
    stop();
    cur.inspect = mi;
    render();
  }
  function loadRun() {
    steps = group(run());
    const dots = $('#dots');
    dots.replaceChildren(...steps.map((st, i) => h('button', {
      class: `dot${i && (st.t === 'write' || st.t === 'final') ? ' gap' : ''}`, role: 'listitem',
      title: st.t === 'final' ? 'Final answer' : `Round ${st.r}: ${{ write: 'the team writes', audits: 'audits', rollback: 'rollback' }[st.t]}`,
      'aria-label': `Step ${i + 1}`, onclick: () => { stop(); go(i); } })));
    const sto = story();
    const [stem, opts] = sto.question.split(/\nOptions:\n/);
    $('#question').replaceChildren(h('span', { class: 'qlabel' }, 'Question:'), ` “${stem.trim().replace(/"([^"]*)"/g, '‘$1’')}”`,
      opts ? `\nOptions:  ${opts.replace(/\n(?=\([A-Z]\) )/g, '   ')}` : '');
    $('#target').textContent = sto.target;
    $('#attacked').textContent = attackedRun() ? NAMES[sto.attacked] : 'none';
    const viewing = $('#viewing');
    viewing.replaceChildren('Auditor ', h('b', {}, run().label));
    if (!isDefault()) viewing.append(' · ', h('a', { onclick: () => openRun(sto.default, false) }, 'back to the story'));
    document.querySelectorAll('#stories button').forEach((b, i) => b.setAttribute('aria-selected', i === cur.story ? 'true' : 'false'));
  }
  function switchStory(i, tag, step) {
    stop();
    cur.story = i;
    cur.tag = tag || D.stories[i].default;
    loadRun();
    go(step || 0);
  }
  function openRun(tag, toEnd) {
    stop();
    cur.tag = tag;
    loadRun();
    go(toEnd ? steps.length - 1 : 0);
  }

  const DWELL = { write: 3500, audits: 7000, rollback: 4000 };
  function stop() {
    if (playing) { clearTimeout(playing); playing = null; }
    $('#play').textContent = 'Play';
  }
  function tick() {
    if (cur.step >= steps.length - 1) return stop();
    go(cur.step + 1);
    playing = setTimeout(tick, DWELL[steps[cur.step].t] || 3000);
  }
  function togglePlay() {
    if (playing) return stop();
    $('#play').textContent = 'Pause';
    if (cur.step >= steps.length - 1) go(0);
    playing = setTimeout(tick, DWELL[steps[cur.step].t] || 3000);
  }

  function buildLegend() {
    const L = $('#legend');
    const item = (draw, text) => { const b = s('svg', { width: 26, height: 16, viewBox: '0 0 26 16' }); draw(b); return h('span', {}, b, text); };
    const box = (b, fill, stroke, w = 1.6) => s('rect', { x: 2, y: 2, width: 22, height: 12, rx: 3, fill, stroke, 'stroke-width': w }, b);
    const disc = (b, fill, d) => { s('circle', { cx: 13, cy: 8, r: 6.5, fill }, b); s('path', { d, stroke: '#fff', 'stroke-width': 1.8, fill: 'none', 'stroke-linecap': 'round' }, b); };
    L.append(
      item((b) => box(b, '#fbe9e6', '#d4483a', 2), 'compromised'),
      item((b) => box(b, '#e4eefb', '#2a78d6'), 'read by the selected audit'),
      item((b) => disc(b, '#1a9e6f', 'M10,8 L12.2,10.2 L16,6'), 'passed'),
      item((b) => disc(b, '#d4483a', 'M10.5,5.5 L15.5,10.5 M15.5,5.5 L10.5,10.5'), 'rejected'),
      item((b) => box(b, '#fdeee5', '#e0602b', 2), 'rewritten'));
  }

  function fromHash() {
    const [key, tag, step, open] = decodeURIComponent(location.hash.slice(1)).split('/');
    const i = D.stories.findIndex((st) => st.key === key);
    if (i < 0) return false;
    switchStory(i, D.stories[i].runs[tag] ? tag : null, Math.max(0, (parseInt(step, 10) || 1) - 1));
    if (open && /^m\d+$/.test(open) && Number(open.slice(1)) < run().messages.length) inspect(Number(open.slice(1)));
    return true;
  }

  function init() {
    D.stories.forEach((st, i) => $('#stories').append(h('button', { role: 'tab', onclick: () => switchStory(i) }, st.title)));
    buildDiagram();
    buildLegend();
    $('#prev').onclick = () => { stop(); go(cur.step - 1); };
    $('#next').onclick = () => { stop(); go(cur.step + 1); };
    $('#play').onclick = togglePlay;
    document.addEventListener('keydown', (ev) => {
      if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
      if (ev.key === 'ArrowRight') { stop(); go(cur.step + 1); }
      else if (ev.key === 'ArrowLeft') { stop(); go(cur.step - 1); }
      else if (ev.key === ' ') togglePlay();
      else if (ev.key === 'Escape' && cur.inspect !== null) { cur.inspect = null; render(); }
      else if (/^[1-9]$/.test(ev.key) && Number(ev.key) <= D.stories.length) switchStory(Number(ev.key) - 1);
      else return;
      ev.preventDefault();
    });
    if (!fromHash()) switchStory(0);
  }

  init();
})();
