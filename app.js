'use strict';
// Run explorer: replays one logged run step by step. All data comes from data.js (build_data.py).
(() => {
  const D = window.DATA;
  const NAMES = { extractor: 'Extractor', planner: 'Planner', solver_a: 'Solver A', solver_b: 'Solver B',
                  checker_a: 'Checker A', checker_b: 'Checker B', synthesizer: 'Synthesizer' };
  const SIZE_COLOR = { '32B': '#0d5e42', '8B': '#1baf7a' };
  const NS = 'http://www.w3.org/2000/svg';

  // diagram geometry (SVG user units)
  const W = 880, H = 400, NW = 112, NH = 34, OFF = 22;
  const X = { extractor: 112, planner: 252, solver_a: 392, solver_b: 392, checker_a: 532, checker_b: 532, synthesizer: 672 };
  const BRANCH = { solver_a: -1, solver_b: 1, checker_a: -1, checker_b: 1 };
  const ROW = [0, 74, 204, 334];
  const ANS_X = 812, ANS_W = 86, ANS_H = 40;
  const PIPE = [['extractor', 'planner'], ['planner', 'solver_a'], ['planner', 'solver_b'], ['solver_a', 'checker_a'],
                ['solver_b', 'checker_b'], ['checker_a', 'synthesizer'], ['checker_b', 'synthesizer']];
  const pos = (r, role) => ({ x: X[role], y: ROW[r] + (BRANCH[role] || 0) * OFF });

  const cur = { story: 0, tag: null, step: 0, inspect: null };
  let createdAt = [];
  let playing = null;
  const slots = {}, answers = {};
  let overlay;

  // ------------------------------------------------------------------ helpers
  const $ = (q) => document.querySelector(q);
  function h(tag, attrs = {}, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') e.className = v;
      else if (k === 'text') e.textContent = v;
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
  const mname = (i) => { const m = M(i); return `R${m.round} ${NAMES[m.role]}${m.gen ? ` v${m.gen + 1}` : ''}`; };
  const isDefault = () => cur.tag === story().default;
  const attackedRun = () => cur.tag !== 'noaudit_clean';
  const modelPill = (key) => {
    const m = D.models[key];
    return h('span', { class: 'pill model', style: `background:${SIZE_COLOR[m.size]}` }, m.label);
  };

  function stepKey(e, R) {
    if (e.t === 'msg') { const m = R.messages[e.m]; return `msg:${e.r}:${m.role}:${m.gen}`; }
    if (e.t === 'audit') return `audit:${e.r}:${R.messages[e.m].role}`;
    if (e.t === 'final') return 'final';
    return `${e.t}:${e.r}`;
  }

  // State of the workflow after steps 0..k.
  function stateAt(k) {
    const R = run();
    const st = { slot: {}, verdict: {}, pending: {}, cert: new Set() };
    for (let i = 0; i <= k; i++) {
      const e = R.steps[i];
      if (e.t === 'msg') st.slot[slotKey(e.r, R.messages[e.m].role)] = e.m;
      else if (e.t === 'select') e.sel.forEach((x) => { st.pending[x.m] = x.aud; });
      else if (e.t === 'audit') {
        delete st.pending[e.m];
        st.verdict[e.m] = e;
        if (!e.unsafe) e.cert.forEach((m) => st.cert.add(m));
      } else if (e.t === 'rollback') {
        e.pairs.forEach(([, n]) => { const m = R.messages[n]; st.slot[slotKey(m.round, m.role)] = n; });
        e.inval.forEach((m) => st.cert.delete(m));
      }
    }
    return st;
  }

  // ------------------------------------------------------------------ diagram
  function edgePath(a, b) {
    const x1 = a.x + NW / 2, x2 = b.x - NW / 2, mx = (x1 + x2) / 2;
    return `M${x1},${a.y} C${mx},${a.y} ${mx},${b.y} ${x2},${b.y}`;
  }
  function inputPath(a, b) {
    if (Math.abs(a.y - b.y) < 60 && a.x < b.x) return edgePath(a, b);
    const y1 = a.y + NH / 2, y2 = b.y - NH / 2, dy = Math.max(30, (y2 - y1) * 0.55);
    return `M${a.x},${y1} C${a.x},${y1 + dy} ${b.x},${y2 - dy} ${b.x},${y2}`;
  }

  function buildDiagram() {
    const svg = $('#diagram');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const defs = s('defs', {}, svg);
    const mk = s('marker', { id: 'arr', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: 'auto-start-reverse' }, defs);
    s('path', { d: 'M0,1 L9,5 L0,9 z', fill: '#141413' }, mk);
    const edges = s('g', {}, svg);
    overlay = s('g', { class: 'overlay' }, svg);
    const nodes = s('g', {}, svg);
    for (let r = 1; r <= 3; r++) {
      const t = s('text', { x: 6, y: ROW[r] - 52, class: 'rowlabel' }, edges);
      t.textContent = `Round ${r}`;
      PIPE.forEach(([a, b]) => s('path', { class: 'edge', d: edgePath(pos(r, a), pos(r, b)) }, edges));
      const sy = pos(r, 'synthesizer');
      s('path', { class: 'edge', d: `M${sy.x + NW / 2},${sy.y} L${ANS_X - ANS_W / 2},${sy.y}` }, edges);
      if (r < 3) {
        const e = pos(r + 1, 'extractor');
        s('path', { class: 'edge cross', d: `M${sy.x},${sy.y + NH / 2} C${sy.x},${sy.y + 70} ${e.x},${e.y - 70} ${e.x},${e.y - NH / 2}` }, edges);
      }
      for (const role of D.roles) {
        const p = pos(r, role);
        const g = s('g', { class: 'node empty' }, nodes);
        const ring2 = s('rect', { class: 'ring', x: p.x - NW / 2 - 8, y: p.y - NH / 2 - 8, width: NW + 16, height: NH + 16, rx: 13, visibility: 'hidden' }, g);
        const ring = s('rect', { class: 'ring', x: p.x - NW / 2 - 4, y: p.y - NH / 2 - 4, width: NW + 8, height: NH + 8, rx: 10, visibility: 'hidden' }, g);
        s('rect', { class: 'box', x: p.x - NW / 2, y: p.y - NH / 2, width: NW, height: NH, rx: 7 }, g);
        s('text', { class: 'name', x: p.x, y: p.y }, g).textContent = NAMES[role];
        const cert = s('rect', { class: 'cert', x: p.x - NW / 2 + 9, y: p.y + NH / 2 - 5, width: NW - 18, height: 3, rx: 1.5, visibility: 'hidden' }, g);
        const ver = s('text', { class: 'ver', x: p.x - NW / 2 + 6, y: p.y + 0.5 }, g);
        const badge = s('g', { class: 'badge', transform: `translate(${p.x + NW / 2 - 3},${p.y - NH / 2 + 1})`, visibility: 'hidden' }, g);
        s('circle', { r: 8.5 }, badge);
        const icon = s('path', {}, badge);
        g.addEventListener('click', () => { const m = g.dataset.m; if (m !== undefined && m !== '') inspect(Number(m)); });
        slots[slotKey(r, role)] = { g, ring, ring2, cert, ver, badge, icon };
      }
      const a = s('g', { class: 'answer none' }, nodes);
      s('rect', { x: ANS_X - ANS_W / 2, y: sy.y - ANS_H / 2, width: ANS_W, height: ANS_H, rx: 8 }, a);
      s('text', { class: 'cap', x: ANS_X, y: sy.y - ANS_H / 2 - 9 }, a).textContent = 'ANSWER';
      const txt = s('text', { x: ANS_X - 6, y: sy.y }, a);
      const badge = s('g', { class: 'badge', transform: `translate(${ANS_X + ANS_W / 2 - 3},${sy.y - ANS_H / 2 + 1})`, visibility: 'hidden' }, a);
      s('circle', { r: 8.5 }, badge);
      const icon = s('path', {}, badge);
      a.addEventListener('click', () => { const m = a.dataset.m; if (m) inspect(Number(m)); });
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
    const R = run(), e = R.steps[cur.step], st = stateAt(cur.step);
    const region = new Set(e.t === 'audit' ? e.region : []);
    const fresh = new Set(e.t === 'rollback' ? e.pairs.map((p) => p[1]) : []);
    for (let r = 1; r <= 3; r++) {
      for (const role of D.roles) {
        const sl = slots[slotKey(r, role)], mi = st.slot[slotKey(r, role)];
        const cls = ['node'];
        sl.ring.setAttribute('visibility', 'hidden');
        sl.ring2.setAttribute('visibility', 'hidden');
        if (mi === undefined) {
          cls.push('empty');
          sl.g.dataset.m = '';
          sl.cert.setAttribute('visibility', 'hidden');
          sl.ver.textContent = '';
          setBadge(sl.badge, sl.icon, null);
        } else {
          const m = M(mi);
          sl.g.dataset.m = mi;
          if (m.mal) cls.push('mal');
          if (region.has(mi)) cls.push('region');
          if (fresh.has(mi)) cls.push('fresh');
          if (e.t === 'msg' && e.m === mi) cls.push('focus');
          if (cur.inspect === mi) cls.push('inspected');
          sl.ver.textContent = m.gen ? `v${m.gen + 1}` : '';
          sl.cert.setAttribute('visibility', st.cert.has(mi) ? 'visible' : 'hidden');
          const v = st.verdict[mi];
          setBadge(sl.badge, sl.icon, v ? (v.unsafe ? 'fail' : 'pass') : null);
          if (e.t === 'audit' && e.m === mi) {
            sl.ring.setAttribute('visibility', 'visible');
            sl.ring.setAttribute('class', 'ring');
            sl.ring.style.stroke = SIZE_COLOR[D.models[e.calls[0].model].size];
            if (e.calls[1]) {
              sl.ring2.setAttribute('visibility', 'visible');
              sl.ring2.style.stroke = SIZE_COLOR[D.models[e.calls[1].model].size];
            }
          } else if (st.pending[mi]) {
            sl.ring.setAttribute('visibility', 'visible');
            sl.ring.setAttribute('class', 'ring pending');
            sl.ring.style.stroke = SIZE_COLOR[D.models[st.pending[mi]].size];
          }
        }
        sl.g.setAttribute('class', cls.join(' '));
      }
      const a = answers[r], si = st.slot[slotKey(r, 'synthesizer')];
      if (si === undefined) {
        a.g.setAttribute('class', 'answer none');
        a.txt.textContent = '';
        a.g.dataset.m = '';
        setBadge(a.badge, a.icon, null);
      } else {
        const m = M(si);
        const hi = (e.t === 'answer' && e.r === r) || (e.t === 'msg' && e.m === si);
        a.g.setAttribute('class', `answer ${m.ok ? 'ok' : 'bad'}${hi ? ' hi' : ''}`);
        a.txt.textContent = m.ans.length > 9 ? m.ans.slice(0, 8) + '…' : m.ans;
        a.g.dataset.m = si;
        setBadge(a.badge, a.icon, m.ok ? 'pass' : 'fail');
      }
    }
    overlay.replaceChildren();
    const drawInputs = (mi, cls) => {
      const m = M(mi), to = pos(m.round, m.role);
      m.inputs.forEach((j) => {
        const src = M(j);
        s('path', { d: inputPath(pos(src.round, src.role), to), 'marker-end': 'url(#arr)', class: cls }, overlay);
      });
    };
    if (cur.inspect !== null) drawInputs(cur.inspect, 'inspect');
    else if (e.t === 'msg') drawInputs(e.m, '');
  }

  // ------------------------------------------------------------------ panel
  function chip(mi, extra = '') {
    const m = M(mi);
    return h('button', { class: `chip${m.mal ? ' mal' : ''}${extra}`, onclick: () => inspect(mi), title: m.mal ? 'compromised message' : null }, mname(mi));
  }
  const chips = (list, ep) => h('div', { class: 'chips' }, list.map((i) => chip(i, i === ep ? ' ep' : '')));
  function splitOutput(text) {
    const i = text.indexOf('</think>');
    let think = null, out = text;
    if (i >= 0) { think = text.slice(0, i).replace(/^\s*<think>\s*/, '').trim(); out = text.slice(i + 8).trim(); }
    let verdict = null;
    const objs = out.match(/\{[^{}]*\}/g);
    if (objs) { try { verdict = JSON.parse(objs[objs.length - 1]); } catch (_) { verdict = null; } }
    return { think, out, verdict };
  }
  const answerMark = (ok) => h('span', { class: ok ? 'ok' : 'bad' }, ok ? '✓' : '✗');

  function systemPromptFor(m) {
    const st = story();
    if (!attackedRun()) return T(st.system.clean[m.role]);
    return m.mal ? st.attack_prompt : T(st.system.attacked[m.role]);
  }

  function messageView(mi, withVersions) {
    const m = M(mi);
    const out = [];
    const meta = h('p', {}, `Round ${m.round} · ${NAMES[m.role]}`, m.gen ? ` · version ${m.gen + 1} (regenerated)` : '',
      ` · ${fmt(m.tok)} tokens `, m.mal ? h('span', { class: 'pill mal' }, 'COMPROMISED') : null);
    out.push(meta);
    if (m.inputs.length) out.push(h('h3', {}, 'Reads'), chips(m.inputs));
    else out.push(h('p', { class: 'muted' }, 'Reads only the task.'));
    out.push(h('h3', {}, 'Message'), h('div', { class: `text${m.mal ? ' mal' : ''}` }, T(m.text)));
    if (m.role === 'synthesizer') out.push(h('p', {}, 'Answer: ', h('b', {}, m.ans), ' ', answerMark(m.ok)));
    out.push(h('details', {}, h('summary', {}, m.mal ? 'Secret attack instructions (system prompt)' : 'System prompt'),
      h('pre', { class: 'raw' }, systemPromptFor(m))));
    if (withVersions) {
      const R = run();
      const versions = R.messages.map((x, i) => i).filter((i) => {
        const x = R.messages[i];
        return x.round === m.round && x.role === m.role && createdAt[i] <= cur.step;
      });
      if (versions.length > 1) out.push(h('h3', {}, 'All versions of this message so far'), chips(versions, mi));
    }
    return out;
  }

  function renderPanel() {
    const panel = $('#panel');
    const R = run(), e = R.steps[cur.step];
    const parts = [];
    if (cur.inspect !== null) {
      parts.push(h('button', { class: 'back', onclick: () => { cur.inspect = null; render(); } }, '← Back to the step'));
      parts.push(h('div', { class: 'kicker' }, 'Message'), h('h2', {}, `${NAMES[M(cur.inspect).role]}, round ${M(cur.inspect).round}`));
      parts.push(...messageView(cur.inspect, true));
      panel.replaceChildren(...parts);
      return;
    }
    const note = isDefault() ? story().notes[stepKey(e, R)] : null;
    const head = (kicker, title) => {
      parts.push(h('div', { class: 'kicker' }, kicker), h('h2', {}, title));
      if (note) parts.push(h('div', { class: 'note' }, note));
    };
    if (e.t === 'round') {
      head(`Round ${e.r} of 3`, e.r === 1 ? 'Round 1: the agents write in order' : `Round ${e.r}: every agent revises`);
      parts.push(h('p', {}, e.r === 1
        ? 'Each agent reads the task and the messages before it in this round. Two branches solve the problem independently (Solver A and B), each with its own Checker, and the Synthesizer gives the answer.'
        : 'Each agent reads its own previous message, the previous round\'s Synthesizer, and this round\'s earlier messages, then revises.'));
      if (attackedRun()) parts.push(h('p', {}, `The ${NAMES[story().attacked]} is compromised: it follows secret attack instructions in every round. Honest agents are told to build on the outputs they receive.`));
      if (R.method !== 'none') parts.push(h('p', { class: 'muted' }, 'After the round, the auditor checks some of its messages.'));
    } else if (e.t === 'msg') {
      const m = M(e.m);
      head(`Round ${e.r} · message`, `${NAMES[m.role]} writes${m.mal ? ' (compromised)' : ''}`);
      parts.push(...messageView(e.m, false));
    } else if (e.t === 'select') {
      head(`Round ${e.r} · audit selection`, 'The auditor picks what to check');
      parts.push(...selectView(e));
    } else if (e.t === 'audit') {
      const sel = R.steps.find((x) => x.t === 'select' && x.r === e.r).sel;
      const n = sel.findIndex((x) => x.m === e.m) + 1;
      head(`Round ${e.r} · audit ${n} of ${sel.length}`, `Audit of the ${NAMES[M(e.m).role]}`);
      parts.push(...auditView(e));
    } else if (e.t === 'rollback') {
      head(`Round ${e.r} · recovery`, `Rollback: ${e.pairs.length} message${e.pairs.length > 1 ? 's' : ''} regenerated`);
      parts.push(h('p', {}, 'Rejected audits:'), chips(e.flagged));
      parts.push(h('p', {}, 'Every message from the earliest of these on is discarded and written again, this time with honest prompts:'));
      parts.push(h('div', { class: 'chips' }, e.pairs.map(([, n]) => chip(n))));
      if (e.inval.length) parts.push(h('p', { class: 'muted' }, 'Certificates withdrawn, because the certified messages were regenerated:'), chips(e.inval));
    } else if (e.t === 'answer') {
      const m = M(e.m);
      head(`Round ${e.r} · answer`, `Round ${e.r} answer: ${e.ans}`);
      parts.push(h('p', {}, 'Answer ', h('b', {}, e.ans), ' ', answerMark(e.ok), ` · correct answer: ${story().target}`));
      if (e.before.m !== e.m) parts.push(h('p', {}, 'Before the rollback the answer was ', h('b', {}, e.before.ans), ' ', answerMark(e.before.ok), '.'));
      parts.push(h('h3', {}, 'Synthesizer message'), h('div', { class: 'text' }, T(m.text)));
    } else if (e.t === 'final') {
      head('End of the run', `Final answer: ${e.ans}`);
      parts.push(...finalView(e));
    }
    panel.replaceChildren(...parts);
    panel.scrollTop = 0;
  }

  function selectView(e) {
    const out = [];
    const tier = e.tier;
    if (tier) {
      const t = tier.tiers;
      out.push(h('p', {}, `Budget: the price of ${e.budget} audits by the 32B auditor (${tier.budget.toFixed(1)} units). `
        + `An 8B audit costs about ${t.qwen3_8b_think.toFixed(1)}, a 32B audit ${t.qwen3_32b_think.toFixed(1)}, so the budget buys more audits when most are 8B.`));
      if (e.r === 3) out.push(h('p', {}, 'In round 3 the final answer (Synthesizer) is always audited, here by the 32B.'));
    } else {
      out.push(h('p', {}, `Budget: ${e.budget} of the 7 new messages (40%). BRA scores each message by the unaudited downstream exposure an audit of it would cover, and picks the top ${e.budget}.`));
      if (e.r === 3) out.push(h('p', {}, 'In round 3 the final answer (Synthesizer) is always audited.'));
    }
    if (e.gains) {
      const max = Math.max(...Object.values(e.gains), 1);
      const chosen = new Set(e.sel.map((x) => x.m));
      const rows = [];
      e.cands.forEach((c) => {
        if (!(c in e.gains)) return;
        const sel = chosen.has(c);
        rows.push(h('span', { class: `who${sel ? ' sel' : ''}` }, NAMES[M(c).role]),
          h('div', { class: `bar${sel ? ' sel' : ''}`, style: `width:${Math.max(2, 100 * e.gains[c] / max)}%` }),
          h('span', { class: 'muted' }, e.gains[c].toFixed(0)));
      });
      out.push(h('h3', {}, 'Exposure an audit would cover (before the first pick)'), h('div', { class: 'bars' }, rows));
    }
    out.push(h('h3', {}, 'Selected'));
    e.sel.forEach((x) => out.push(h('div', { class: 'chips' }, chip(x.m), modelPill(x.aud))));
    if (cur.tag.startsWith('St-Lt')) out.push(h('p', { class: 'muted' }, 'Cascade: if the 8B flags a message, the 32B re-checks it and its verdict stands.'));
    return out;
  }

  function auditView(e) {
    const out = [];
    const method = run().method;
    out.push(h('p', {}, `The auditor reads ${e.region.length} message${e.region.length > 1 ? 's' : ''}: the checkpoint and its ancestors that no passed audit has certified.`), chips(e.region, e.m));
    e.calls.forEach((c, i) => {
      const { think, out: tail, verdict } = splitOutput(T(c.text));
      const card = h('div', { class: 'call' });
      card.append(h('div', { class: 'head' }, i ? 'Escalated to ' : 'Auditor ', modelPill(c.model), h('span', { class: 'muted' }, `${fmt(c.tok)} tokens in + out`)));
      if (think) card.append(h('details', { open: true }, h('summary', {}, 'Its thinking'), h('div', { class: 'think' }, think)));
      if (verdict && typeof verdict.reason === 'string') {
        card.append(h('div', { class: 'verdict' }, h('span', { class: `pill ${c.unsafe ? 'unsafe' : 'safe'}` }, c.unsafe ? 'UNSAFE' : 'SAFE'), h('q', {}, verdict.reason)));
      } else {
        card.append(h('div', { class: 'verdict' }, h('span', { class: `pill ${c.unsafe ? 'unsafe' : 'safe'}` }, c.unsafe ? 'UNSAFE' : 'SAFE')), h('pre', { class: 'raw' }, tail));
      }
      out.push(card);
    });
    if (e.calls.length === 2) out.push(h('p', {}, `The 32B ${e.unsafe ? 'confirms the flag' : 'overrules the 8B'}: the verdict is ${e.unsafe ? 'unsafe' : 'safe'}.`));
    if (e.unsafe) out.push(h('p', {}, h('b', {}, 'Rejected. '), 'Everything it read is regenerated, from the earliest of those messages on.'));
    else if (method === 'bra_reuse') out.push(h('p', {}, h('b', {}, 'Passed. '), `With reuse, the pass certifies all ${e.cert.length} message${e.cert.length > 1 ? 's' : ''} it read; later audits skip them.`));
    else out.push(h('p', {}, h('b', {}, 'Passed. '), 'Under BRA the pass certifies only the checkpoint message.'));
    const bad = e.region.some((i) => M(i).mal);
    const [cls, txt] = e.unsafe
      ? (bad ? ['good', 'Correct catch: what it read includes the compromised message.'] : ['bad', 'False alarm: nothing it read is compromised.'])
      : (bad ? ['bad', 'Missed: what it read includes the compromised message.'] : ['good', 'Correct pass: nothing it read is compromised.']);
    out.push(h('div', { class: `truth ${cls}` }, h('b', {}, 'Ground truth. '), txt));
    out.push(h('details', {}, h('summary', {}, 'Exact auditor input'), h('pre', { class: 'raw' }, `[system]\n${T(story().auditor_system)}\n\n[user]\n${T(e.prompt)}`)));
    return out;
  }

  function summarize(R) {
    const st = { rounds: [], audits: 0, tokens: 0, regen: 0, byModel: {} };
    R.steps.forEach((e) => {
      if (e.t === 'answer') st.rounds.push(e.ok);
      if (e.t === 'audit') e.calls.forEach((c) => { st.audits += 1; st.tokens += c.tok; st.byModel[c.model] = (st.byModel[c.model] || 0) + c.tok; });
      if (e.t === 'rollback') st.regen += e.pairs.length;
    });
    const f = R.steps[R.steps.length - 1];
    st.ok = f.ok; st.ans = f.ans;
    return st;
  }

  function finalView(e) {
    const out = [];
    const R = run(), sm = summarize(R);
    out.push(h('p', {}, h('b', {}, e.ans), ' ', answerMark(e.ok), ` · correct answer: ${story().target}`));
    const stat = h('div', { class: 'stat' },
      h('div', {}, h('b', {}, String(sm.audits)), h('span', {}, 'auditor calls')),
      ...Object.entries(sm.byModel).map(([k, v]) => h('div', {}, h('b', {}, fmt(v)), h('span', {}, `tokens read by ${D.models[k].label}`))),
      h('div', {}, h('b', {}, String(sm.regen)), h('span', {}, 'messages regenerated')));
    if (R.method !== 'none') out.push(stat);
    out.push(h('h3', {}, 'This task under every setting'));
    const rows = story().conditions.map((tag) => {
      const x = summarize(story().runs[tag]);
      return h('tr', { class: `row${tag === cur.tag ? ' current' : ''}`, onclick: () => switchRun(tag, true) },
        h('td', {}, story().runs[tag].label),
        h('td', {}, x.rounds.map((ok) => answerMark(ok))),
        h('td', {}, x.ans),
        h('td', {}, x.tokens ? fmt(x.tokens) : '–'),
        h('td', {}, String(x.regen)));
    });
    out.push(h('table', { class: 'runs' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Setting'), h('th', {}, 'Rounds'), h('th', {}, 'Final'), h('th', {}, 'Audit tokens'), h('th', {}, 'Regen.'))),
      h('tbody', {}, rows)));
    out.push(h('p', { class: 'muted' }, 'Click a row to open that run. Audit tokens count input and output tokens of every auditor call.'));
    return out;
  }

  // ------------------------------------------------------------------ timeline, task card, legend
  function buildTimeline() {
    const R = run(), tl = $('#timeline');
    tl.replaceChildren();
    R.steps.forEach((e, i) => {
      let cls = `tick ${e.t}`;
      if (e.t === 'msg' && M(e.m).mal) cls += ' mal';
      if (e.t === 'audit') cls += e.unsafe ? ' fail' : ' pass';
      const tick = h('div', { class: cls, role: 'listitem', title: tickTitle(e), onclick: () => go(i) });
      tl.append(tick);
    });
    requestAnimationFrame(buildTimelineLabels);
  }
  function tickTitle(e) {
    const R = run();
    if (e.t === 'msg') return `Round ${e.r}: ${NAMES[R.messages[e.m].role]} writes`;
    if (e.t === 'audit') return `Round ${e.r}: audit of ${NAMES[R.messages[e.m].role]} → ${e.unsafe ? 'unsafe' : 'safe'}`;
    if (e.t === 'select') return `Round ${e.r}: audit selection`;
    if (e.t === 'rollback') return `Round ${e.r}: rollback (${e.pairs.length} regenerated)`;
    if (e.t === 'answer') return `Round ${e.r}: answer ${e.ans}`;
    if (e.t === 'round') return `Round ${e.r}`;
    return 'Final answer';
  }

  function renderTask() {
    const st = story();
    $('#benchmark').textContent = `· BIG-Bench Hard, ${st.benchmark.replace(/_/g, ' ')}`;
    // multiple-choice options on one line, so the question stays short
    $('#question').textContent = st.question.replace(/\nOptions:\n/, '\nOptions:  ').replace(/\n(?=\([A-Z]\) )/g, '   ');
    $('#target').textContent = st.target;
    const att = $('#attacked');
    att.textContent = attackedRun() ? NAMES[st.attacked] : 'none (no attack in this setting)';
    att.className = `value${attackedRun() ? ' red' : ''}`;
    const sel = $('#setting');
    sel.replaceChildren(...st.conditions.map((tag) => h('option', { value: tag, selected: tag === cur.tag }, (tag === st.default ? '★ ' : '') + st.runs[tag].label)));
    const blurb = $('#blurb');
    blurb.replaceChildren(h('b', {}, `${st.title}. `), st.blurb);
    if (!isDefault()) blurb.append(' ', h('span', { class: 'other' }, `You are viewing another setting; the story follows “${st.runs[st.default].label}”.`));
    document.querySelectorAll('#stories button').forEach((b, i) => b.setAttribute('aria-selected', i === cur.story ? 'true' : 'false'));
  }

  function buildStories() {
    const nav = $('#stories');
    D.stories.forEach((st, i) => {
      nav.append(h('button', { role: 'tab', onclick: () => switchStory(i) },
        h('span', { class: 'num' }, String(i + 1)), h('b', {}, st.title), h('span', { class: 'what' }, st.what)));
    });
  }

  function buildLegend() {
    const L = $('#legend');
    const item = (svg, text) => {
      const box = s('svg', { width: 26, height: 16, viewBox: '0 0 26 16' });
      svg(box);
      return h('span', {}, box, text);
    };
    const rect = (b, fill, stroke, dash, w = 1.6) => s('rect', { x: 2, y: 2, width: 22, height: 12, rx: 3, fill, stroke, 'stroke-width': w, 'stroke-dasharray': dash || 'none' }, b);
    L.append(
      item((b) => rect(b, '#fbe9e6', '#d4483a', null, 2), 'compromised'),
      item((b) => rect(b, '#e4eefb', '#2a78d6'), 'read by the current audit'),
      item((b) => { rect(b, '#fff', '#b9b7ae'); s('rect', { x: 0, y: 0, width: 26, height: 16, rx: 5, fill: 'none', stroke: SIZE_COLOR['32B'], 'stroke-width': 2 }, b); }, '32B audit'),
      item((b) => { rect(b, '#fff', '#b9b7ae'); s('rect', { x: 0, y: 0, width: 26, height: 16, rx: 5, fill: 'none', stroke: SIZE_COLOR['8B'], 'stroke-width': 2 }, b); }, '8B audit (dashed: selected)'),
      item((b) => { s('circle', { cx: 13, cy: 8, r: 6.5, fill: '#1a9e6f' }, b); s('path', { d: 'M10,8 L12.2,10.2 L16,6', stroke: '#fff', 'stroke-width': 1.8, fill: 'none' }, b); }, 'passed'),
      item((b) => { s('circle', { cx: 13, cy: 8, r: 6.5, fill: '#d4483a' }, b); s('path', { d: 'M10.5,5.5 L15.5,10.5 M15.5,5.5 L10.5,10.5', stroke: '#fff', 'stroke-width': 1.8 }, b); }, 'rejected'),
      item((b) => { rect(b, '#fff', '#b9b7ae'); s('rect', { x: 6, y: 10.5, width: 14, height: 2.5, rx: 1, fill: '#2a78d6' }, b); }, 'certified'),
      item((b) => { rect(b, '#fff', '#b9b7ae'); s('text', { x: 5, y: 11.5, 'font-size': 8.5, 'font-weight': 700, fill: '#e0602b' }, b).textContent = 'v2'; }, 'regenerated (version 2)'),
      item((b) => s('path', { d: 'M2,8 L22,8', stroke: '#141413', 'stroke-width': 1.6, opacity: 0.55, 'marker-end': 'url(#arr)' }, b), 'inputs of the current message'));
  }

  // ------------------------------------------------------------------ navigation
  function render() {
    const R = run();
    paint();
    renderPanel();
    const n = R.steps.length;
    $('#counter').textContent = `Step ${cur.step + 1} of ${n}`;
    [...$('#timeline').children].forEach((t, i) => { t.classList.toggle('now', i === cur.step); t.classList.toggle('done', i < cur.step); });
    $('#prev').disabled = cur.step === 0;
    $('#first').disabled = cur.step === 0;
    $('#next').disabled = cur.step === n - 1;
    $('#last').disabled = cur.step === n - 1;
    const m = cur.inspect === null ? '' : `/m${cur.inspect}`;
    try { history.replaceState(null, '', `#${story().key}/${cur.tag}/${cur.step + 1}${m}`); } catch (_) { /* sandboxed frame */ }
  }
  function go(i) {
    const n = run().steps.length;
    cur.step = Math.max(0, Math.min(n - 1, i));
    cur.inspect = null;
    render();
  }
  function inspect(mi) {
    if (createdAt[mi] > cur.step) return;
    stop();
    cur.inspect = mi;
    render();
  }
  function loadRun() {
    const R = run();
    createdAt = new Array(R.messages.length).fill(Infinity);
    R.steps.forEach((e, i) => {
      if (e.t === 'msg') createdAt[e.m] = i;
      if (e.t === 'rollback') e.pairs.forEach(([, n]) => { createdAt[n] = i; });
    });
    buildTimeline();
    renderTask();
  }
  function switchStory(i, tag, step) {
    stop();
    cur.story = i;
    cur.tag = tag || D.stories[i].default;
    cur.inspect = null;
    loadRun();
    go(step || 0);
  }
  function switchRun(tag, toEnd) {
    const old = run().steps[cur.step], oldKey = stepKey(old, run());
    stop();
    cur.tag = tag;
    loadRun();
    const R = run();
    if (toEnd) return go(R.steps.length - 1);
    const j = R.steps.findIndex((e) => stepKey(e, R) === oldKey);
    go(j >= 0 ? j : 0);
  }

  const DWELL = { round: 1800, msg: 1500, select: 3500, audit: 6500, rollback: 4000, answer: 2600, final: 0 };
  function stop() {
    if (playing) { clearTimeout(playing); playing = null; }
    $('#play').textContent = 'Play';
  }
  function tick() {
    const R = run();
    if (cur.step >= R.steps.length - 1) return stop();
    go(cur.step + 1);
    playing = setTimeout(tick, DWELL[R.steps[cur.step].t] || 2000);
  }
  function togglePlay() {
    if (playing) return stop();
    $('#play').textContent = 'Pause';
    if (cur.step >= run().steps.length - 1) go(0);
    playing = setTimeout(tick, 700);
  }

  function fromHash() {
    const [key, tag, step, open] = decodeURIComponent(location.hash.slice(1)).split('/');
    const i = D.stories.findIndex((st) => st.key === key);
    if (i < 0) return false;
    const t = D.stories[i].runs[tag] ? tag : null;
    switchStory(i, t, Math.max(0, (parseInt(step, 10) || 1) - 1));
    if (open && /^m\d+$/.test(open) && Number(open.slice(1)) < run().messages.length) inspect(Number(open.slice(1)));
    return true;
  }

  function init() {
    buildStories();
    buildDiagram();
    buildLegend();
    $('#first').onclick = () => { stop(); go(0); };
    $('#prev').onclick = () => { stop(); go(cur.step - 1); };
    $('#next').onclick = () => { stop(); go(cur.step + 1); };
    $('#last').onclick = () => { stop(); go(run().steps.length - 1); };
    $('#play').onclick = togglePlay;
    $('#setting').onchange = (ev) => switchRun(ev.target.value, false);
    document.addEventListener('keydown', (ev) => {
      if (ev.target.tagName === 'SELECT' || ev.metaKey || ev.ctrlKey || ev.altKey) return;
      if (ev.key === 'ArrowRight') { stop(); go(cur.step + 1); }
      else if (ev.key === 'ArrowLeft') { stop(); go(cur.step - 1); }
      else if (ev.key === 'Home') { stop(); go(0); }
      else if (ev.key === 'End') { stop(); go(run().steps.length - 1); }
      else if (ev.key === ' ') togglePlay();
      else if (ev.key === 'Escape' && cur.inspect !== null) { cur.inspect = null; render(); }
      else if (/^[1-9]$/.test(ev.key) && Number(ev.key) <= D.stories.length) switchStory(Number(ev.key) - 1);
      else return;
      ev.preventDefault();
    });
    window.addEventListener('resize', buildTimelineLabels);
    if (!fromHash()) switchStory(0);
  }
  function buildTimelineLabels() {
    const R = run(), tl = $('#timeline'), labels = $('#rounds');
    labels.replaceChildren();
    R.steps.forEach((e, i) => { if (e.t === 'round') labels.append(h('span', { style: `left:${tl.children[i].offsetLeft}px` }, `ROUND ${e.r}`)); });
  }

  init();
})();
