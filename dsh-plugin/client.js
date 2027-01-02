// Plik składany przez build.py z engine/web/graph.js i window.js. Nie zmieniaj go ręcznie.
window.__ModuleLoader__.load({
  id: 'dsh-rigid-macros',
  factory(require) {
    const React = require('react');
/*
 * engine/web/graph.js — graficzny edytor makra: klocki, kropki, linie i ramki pętli.
 *
 * Kropki, typy i zasady łączenia liczy silnik (engine/ports.py, engine/graph.py), a ten plik
 * tylko je rysuje. Nowy klocek nie wymaga tu żadnej zmiany. Pola, nagrywanie i pasek
 * uruchamiania są wspólne ze zwykłym oknem i przychodzą w `kit` z window.js.
 */
function createGraphEditor(React, api, kit) {
  const h = React.createElement;
  const { useState, useEffect, useLayoutEffect, useRef, memo } = React;
  const { Icon, BlockIcon, Btn, Draft, FieldInput, RunBar, Outside, Ahead, Recorder, LiveRecorder, EngineImage, StepImage, Hints, TryLook, LOOKS, Help, NeedsExtension, useLast, polish, show, shorted, visible, isOn, each, nameOf, STATES } = kit;

  const CSS = `
.rpw-full { display: flex; flex-direction: column; overflow: hidden; position: relative; }
.rpw-full > .rpw-alert { position: absolute !important; left: 50%; top: 64px !important; transform: translateX(-50%); z-index: 20 !important; width: min(560px, calc(100% - 24px)); margin: 0 !important; box-shadow: 0 8px 30px #0005; }
.rpg { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 330px; --order: var(--ink);
  --t-text: light-dark(#1b7f3b, #62cf85); --t-number: light-dark(#2f5fe0, #7fa2ff); --t-yes_no: light-dark(#a85f00, #f0b04a); --t-file: light-dark(#00798a, #4fd0df);
  --t-image: light-dark(#b0287f, #ff8fd0); --t-pattern: light-dark(#6a48c8, #b49cff); --t-element: light-dark(#8a4b00, #e3b98a); --t-record: light-dark(#b23a16, #ff9b73); --t-any: light-dark(#6d7380, #a6acb8); }
.rpg.has-palette { grid-template-columns: 220px minmax(0, 1fr) 330px; }
.rpg.is-looking { grid-template-columns: minmax(0, 1fr) min(72%, 1500px); }
.rpg.is-looking .is-left { display: none; }
.rpg-side { overflow: auto; padding: 12px; display: flex; flex-direction: column; gap: 12px; background: var(--bg); min-width: 0; }
.rpg-side > * { flex: none; }
.rpg-side.is-right { border-left: 1px solid var(--line); }
.rpg-side.is-left { border-right: 1px solid var(--line); gap: 4px; }
.rpg-side .rpw-bar { padding: 0; position: static; }
.rpg-side h2 { font-size: 16px; }
.rpg-side h3 { font-size: 14px; font-weight: 600; margin: 0; }
.rpg-sep { border-top: 1px solid var(--line); padding-top: 12px; display: flex; flex-direction: column; gap: 10px; }
.rpg-pick { display: flex; align-items: center; }
.rpg-pick > button:first-child { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; text-align: left; border: 0; background: none; padding: 4px 6px; border-radius: 8px; min-height: 36px; }
.rpg-pick > button:first-child:hover { background: var(--hover); }
.rpg .rpg-q { flex: none; width: 26px; height: 26px; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--soft); font-weight: 600; }
.rpg .rpg-q:hover { background: var(--hover); color: var(--ink); }
.rpg-stage { position: relative; overflow: clip; touch-action: none; cursor: grab; outline: none; min-width: 0; min-height: 0;
  background: radial-gradient(color-mix(in srgb, var(--ink) 16%, transparent) 1.1px, transparent 1.2px) 0 0 / 22px 22px color-mix(in srgb, var(--ink) 4%, var(--bg)); }
.rpg-stage.is-pan { cursor: grabbing; }
.rpg-world { position: absolute; left: 0; top: 0; width: 0; height: 0; transform-origin: 0 0; }
.rpg-wires { position: absolute; left: 0; top: 0; width: 1px; height: 1px; overflow: visible; pointer-events: none; }
.rpg-wires path { fill: none; }
.rpg-wires .hit { stroke: transparent; stroke-width: 16; pointer-events: stroke; cursor: pointer; }
.rpg-wires .w { stroke: var(--c); stroke-width: 2; opacity: .85; }
.rpg-wires .o .w { stroke: var(--order); stroke-width: 3; opacity: .7; }
.rpg-wires .bad .w { stroke: var(--red); }
.rpg-wires .was .w { stroke: var(--green); opacity: 1; }
.rpg-wires .hot .w { stroke: var(--blue); opacity: 1; stroke-width: 4.5; stroke-dasharray: 10 8; animation: rpg-run .5s linear infinite; }
.rpg-wires g:hover .w, .rpg-wires .sel .w { stroke-width: 4.5; opacity: 1; }
.rpg-wires .sel .w { stroke: var(--blue); }
@keyframes rpg-run { to { stroke-dashoffset: -18; } }
@media (prefers-reduced-motion: reduce) { .rpg-wires .hot .w { animation: none; } }
.rpg-node { position: absolute; width: 225px; background: var(--card); border: 1.5px solid var(--line); border-radius: 12px; box-shadow: 0 2px 8px #0002; cursor: default; user-select: none; -webkit-user-select: none; font-size: 13px; }
.rpg-node.is-memory, .rpg-node.is-preview { width: 320px; }
.rpg-seen { margin: 2px 12px 8px; }
.rpg-seen img { display: block; max-width: 100%; max-height: 240px; margin: 0 auto; border-radius: 6px; }
.rpg-seen pre { margin: 0; max-height: 180px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; font-size: 14px; user-select: text; -webkit-user-select: text; cursor: text; }
.rpg-seen > span { display: block; font-size: 12px; margin-bottom: 2px; }
.rpg-hist img { max-height: 44px; max-width: 100%; border-radius: 4px; }
.rpg-node:focus-visible, .rpg-frame:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
.rpg-head { position: relative; display: flex; align-items: center; gap: 7px; min-height: 40px; padding: 5px 6px 5px 12px; cursor: move; border-bottom: 1px solid var(--line); border-radius: 10px 10px 0 0; background: color-mix(in srgb, var(--tone, var(--soft)) 13%, var(--card)); }
.rpg-head .rpw-icon { width: 24px; height: 24px; }
.rpg-head b { flex: 1; min-width: 0; font-weight: 600; font-size: 14px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rpg-head small { color: var(--soft); font-size: 12px; font-variant-numeric: tabular-nums; }
.rpg .is-sel { border-color: var(--ink); box-shadow: 0 0 0 2px color-mix(in srgb, var(--ink) 25%, transparent); }
.rpg .is-running { border-color: var(--blue); box-shadow: 0 0 0 4px color-mix(in srgb, var(--blue) 30%, transparent); }
.rpg .is-inside { border-color: var(--blue); }
.rpg .is-done { border-color: var(--green); }
.rpg .is-failed { border-color: var(--red); box-shadow: 0 0 0 4px color-mix(in srgb, var(--red) 25%, transparent); }
.rpg .is-waiting { border-color: var(--amber); box-shadow: 0 0 0 4px color-mix(in srgb, var(--amber) 28%, transparent); }
.rpg-body { padding: 6px 0; }
.rpg-row { position: relative; display: flex; align-items: center; gap: 6px; min-height: 26px; padding: 0 14px; }
.rpg-row.is-out { justify-content: flex-end; text-align: right; }
.rpg-row .lab { color: var(--soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 0 1 auto; }
.rpg-row .val { margin-left: auto; flex: 0 1 auto; max-width: 125px; min-width: 24px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rpg-row .val.is-miss { color: var(--amber); }
.rpg-row.is-tall { flex-direction: column; align-items: stretch; justify-content: center; gap: 0; padding-block: 3px; }
.rpg-row.is-tall > .lab, .rpg-row.is-tall > .val { flex: none; line-height: 18px; }
.rpg-row.is-tall .val { margin: 0; max-width: 100%; }
.rpg-row.is-tall .val.is-code { font: 11px/15px ui-monospace, monospace; white-space: pre; max-height: 90px; }
.rpg-row.is-shut { justify-content: space-between; border-top: 1px solid var(--line); }
.rpg-row.is-new { padding: 0 14px; color: var(--soft); border-top: 1px dashed var(--line); }
.rpg-row.is-new button:not(.rpg-port) { flex: 1; border: 0; background: none; color: inherit; font: inherit; text-align: left; padding: 4px 0; min-height: 26px; cursor: pointer; }
.rpg .rpg-row .rpw-anchor { display: block; min-height: 26px; max-height: 84px; max-width: 196px; object-fit: contain; border-radius: 6px; margin: 2px 0; }
.rpg .rpg-side .rpw-anchor { max-height: 150px; max-width: 100%; }
.rpg-pack { position: absolute; border: 1.5px dashed color-mix(in srgb, var(--blue) 60%, transparent); border-radius: 18px; background: color-mix(in srgb, var(--blue) 5%, transparent); pointer-events: none; font-size: 13px; user-select: none; -webkit-user-select: none; }
.rpg-pack > .rpg-head { pointer-events: auto; border: 0; border-radius: 16px 16px 0 0; --tone: var(--blue); }
.rpg-node.is-pack { box-shadow: 0 2px 8px #0002, 5px 5px 0 -1px var(--card), 5px 5px 0 0 var(--line); }
.rpg .rpg-open { flex: none; border: 1px solid var(--line); background: var(--card); border-radius: 8px; padding: 2px 8px; font-size: 12px; min-height: 26px; }
.rpg-note { padding: 2px 14px 6px; overflow-wrap: anywhere; }
.rpg .rpg-port { position: absolute; top: 50%; width: 26px; height: 26px; margin-top: -13px; padding: 0; border: 0; background: none; cursor: crosshair; display: grid; place-items: center; border-radius: 50%; }
.rpg-port::before { content: ""; width: 12px; height: 12px; border-radius: 50%; background: var(--c); border: 2px solid var(--card); box-shadow: 0 0 0 1px var(--c); }
.rpg-port.is-list::before { background: var(--card); border: 3px solid var(--c); box-shadow: 0 0 0 2px var(--card), 0 0 0 3.5px var(--c); }
.rpg-port.is-order::before { width: 14px; height: 14px; border: 0; border-radius: 0; box-shadow: none; background: var(--order); clip-path: polygon(0 0, 45% 0, 100% 50%, 45% 100%, 0 100%); }
.rpg-port.is-bad::before { background: var(--red); }
.rpg-port.is-in { left: -13px; } .rpg-port.is-out { right: -13px; }
.rpg-port:hover::before { transform: scale(1.3); }
.rpg-stage.is-wiring .rpg-port { opacity: .18; }
.rpg-stage.is-wiring .rpg-port.can, .rpg-stage.is-wiring .rpg-port.src { opacity: 1; }
.rpg-stage.is-wiring .rpg-port.can::before { transform: scale(1.45); }
.rpg-frame { position: absolute; border: 2px solid color-mix(in srgb, var(--violet) 55%, transparent); border-radius: 16px; background: color-mix(in srgb, var(--violet) 6%, transparent); user-select: none; -webkit-user-select: none; font-size: 13px; }
.rpg-frame.is-target { background: color-mix(in srgb, var(--blue) 14%, transparent); }
.rpg-frame > .rpg-head { border-radius: 13px 13px 0 0; border: 0; min-height: 46px; }
.rpg-gate { position: absolute; background: var(--card); border: 1px solid var(--line); padding: 3px 0; }
.rpg-gate.is-start { left: -1px; top: 76px; width: 92px; border-radius: 0 10px 10px 0; }
.rpg-gate.is-end { right: -1px; top: calc(50% - 30px); width: 92px; border-radius: 10px 0 0 10px; }
.rpg-gate.is-ins { left: -1px; bottom: 26px; width: 225px; border-radius: 0 10px 10px 0; }
.rpg-gate.is-outs { right: -1px; bottom: 26px; width: 104px; border-radius: 10px 0 0 10px; }
.rpg-grip { position: absolute; right: 0; bottom: 0; width: 24px; height: 24px; cursor: nwse-resize; background: linear-gradient(135deg, transparent 55%, var(--soft) 56%, transparent 62%, transparent 72%, var(--soft) 73%, transparent 79%); }
.rpg .rpg-mem { display: grid; grid-template-columns: minmax(0, 1fr) 72px minmax(0, 1fr); gap: 8px; align-items: center; width: 100%; min-height: 30px; padding: 0 16px; text-align: left; border: 0; background: none; }
.rpg-mem:hover { background: var(--hover); }
.rpg-mem > * { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rpg-hist { padding: 4px 16px 8px; background: var(--bg); max-height: 150px; overflow: auto; }
.rpg-hist div { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 8px; overflow-wrap: anywhere; }
.rpg-tools { position: absolute; left: 12px; right: 12px; top: 12px; display: flex; flex-wrap: wrap; gap: 8px; pointer-events: none; z-index: 5; }
.rpg-tools > * { pointer-events: auto; box-shadow: 0 2px 8px #0002; }
.rpg-zoom { position: absolute; right: 12px; bottom: 12px; display: flex; gap: 6px; z-index: 5; }
.rpg-pop { position: absolute; width: 250px; max-height: 320px; overflow: auto; background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 8px; z-index: 8; box-shadow: 0 8px 30px #0005; display: flex; flex-direction: column; gap: 4px; cursor: default; }
.rpg-pop > * { flex: none; }
.rpg-box { position: absolute; border: 1px dashed var(--blue); background: color-mix(in srgb, var(--blue) 12%, transparent); z-index: 4; pointer-events: none; }
.rpg-line { display: grid; grid-template-columns: minmax(0, 1fr) 36px; gap: 6px; align-items: end; }
.rpg-pip { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: var(--c); margin-right: 6px; }
.rpg select.is-line { font-size: 13px; min-height: 32px; padding: 4px 8px; color: var(--soft); }
.rpg-field { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.rpg-group { font-size: 13px; color: var(--soft); margin-top: 8px; }
.rpg.is-narrow, .rpg.is-narrow.has-palette { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) 42%; position: relative; }
.rpg.is-narrow .is-left { position: absolute; inset: 60px 0 42% 0; z-index: 9; border: 0; }
.rpg.is-narrow .is-right { border-left: 0; border-top: 1px solid var(--line); }
`;

  const TYPES = { text: 'tekst', number: 'liczba', yes_no: 'tak/nie', file: 'plik', image: 'obraz', element: 'element', pattern: 'wzorzec', record: 'dane', any: 'cokolwiek' };
  const TYPE_OPTIONS = Object.entries(TYPES).flatMap(([k, t]) => [[k, t], [k + '[]', t + ', lista']]);
  const typeName = (t) => (TYPES[t.replace('[]', '')] || t) + (t.endsWith('[]') ? ', lista' : '');
  const tint = (t) => ({ '--c': `var(--t-${t.replace('[]', '')})` });
  const FRAMES = ['repeat', 'each'];
  const FROM = { memory: 'z Pamięci', param: 'z parametru' };
  const WIDTH = 225;
  const key = (sid, side, id) => `${sid}|${side}|${id}`;
  const clean = (name) => name.trim().replace(/[^\p{L}\p{N}_]+/gu, '_').replace(/^_+|_+$/g, '');
  const free = (base, taken) => { let name = base; for (let n = 2; taken.includes(name); n++) name = base + n; return name; };
  const views = {};           // makro -> gdzie patrzyło okno
  const empty = (v) => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);

  // --- klocek na płótnie ----------------------------------------------------

  const Dot = ({ sid, port, wired }) => h('button', { type: 'button', tabIndex: -1, 'data-port': key(sid, port.side, port.id), 'aria-label': port.label,
    className: ['rpg-port', port.side === 'in' ? 'is-in' : 'is-out', !port.type && 'is-order', port.id === 'error' && 'is-bad', port.type.endsWith('[]') && 'is-list', wired && 'is-wired'].filter(Boolean).join(' '),
    style: port.type ? tint(port.type) : undefined, title: port.type ? `${port.label}: ${typeName(port.type)}` : `${port.label}: kolejność` });

  /* Wartość pola w jednym wierszu. */
  function Value({ field, value }) {
    const v = value === undefined ? field.default : value;
    if (['spot', 'patch'].includes(field.type) && v) {
      return h('span', { className: 'val' }, v.anchor ? h(EngineImage, { query: { anchor: v.anchor }, className: 'rpw-anchor', alt: field.label }) : v.place ? `${v.place.join(' × ')}%` : 'wskazany');
    }
    const choice = field.choices.find((c) => c.value === v);
    const text = field.type === 'flag' ? (isOn(v) ? 'tak' : 'nie') : choice ? choice.label : field.type === 'window' ? nameOf(v) : field.type === 'python' ? show(v) : show(v).replace(/\n/g, ', ');
    if (!text) return field.required ? h('span', { className: 'val is-miss' }, 'puste') : null;
    return h('span', { className: 'val' + (field.type === 'python' ? ' is-code' : ''), title: text }, text);
  }

  function rowsOf(step, block, ports, wired, remembers) {
    const at = (side, id) => ports.find((p) => p.side === side && p.id === id);
    const dot = (p) => h(Dot, { sid: step.id, port: p, wired: wired.has(key(step.id, p.side, p.id)) });
    const out = (p) => h('div', { key: 'o' + p.id, className: 'rpg-row is-out' }, h('span', { className: p.id === 'error' ? 'rpw-danger' : p.type ? 'lab' : '' }, p.label), dot(p));
    const input = (p, label, value) => h('div', { key: 'i' + p.id, className: 'rpg-row' }, dot(p), h('span', { className: 'lab' }, label), value);
    const typed = (v) => (empty(v) ? null : h('span', { className: 'val', title: show(v) }, show(v)));
    const linked = h('span', { className: 'val lab' }, 'z linii');
    const has = (p) => wired.has(key(step.id, 'in', p.id));
    const face = step.face || { params: [] };
    const fields = block.fields.filter((f) => !f.advanced && !['macro', 'values'].includes(f.type)).map((f) => {
      const p = at('in', 'field.' + f.name);
      const on = p && has(p);
      if (!on && !visible(f, step.args, block.fields)) return null;
      const long = !on && !empty(step.args[f.name]) && (['long', 'sql', 'bash', 'python'].includes(f.type) || (['spot', 'patch'].includes(f.type) && !!step.args[f.name].anchor));
      return h('div', { key: f.name, className: 'rpg-row' + (long ? ' is-tall' : '') }, p && dot(p), h('span', { className: 'lab', title: f.label }, f.label.replace(/ \(.*\)$/, '')), on ? linked : h(Value, { field: f, value: step.args[f.name] }));
    });
    return {
      dot, out,
      exits: ports.filter((p) => p.side === 'out' && !p.type && !p.inner && p.id !== 'error').map(out),
      error: ports.filter((p) => p.id === 'error').map(out),
      gives: ports.filter((p) => p.side === 'out' && p.type && !p.inner).map(out),
      takes: [...fields,
        ...(block.own_rows === 'questions' ? step.rows || [] : []).map((r) => h('div', { key: 'q' + r.name, className: 'rpg-row' }, h('span', { className: 'lab' }, r.name), h('span', { className: 'val', title: show(r.value) }, show(r.value) || r.name))),
        remembers && h('div', { key: 'remembers', className: 'rpg-row', title: `Gdy ${remembers} ma już wartość w Pamięci, makro o to nie pyta.` }, h('span', { className: 'lab' }, 'Pyta raz'), h('span', { className: 'val' }, remembers)),
        ...ports.filter((p) => p.side === 'in' && /^name\./.test(p.id)).map((p) => input(p, block.name === 'python' ? p.label : `{${p.label}}`, has(p) ? linked : p.source ? h('span', { className: 'val lab', title: `Wartość bierze się po nazwie. Możesz ją zastąpić linią.` }, FROM[p.source]) : h('span', { className: 'val is-miss' }, 'brak'))),
        ...ports.filter((p) => p.side === 'in' && /^row\./.test(p.id)).map((p) => input(p, p.label, has(p) ? linked : typed(((r) => (r.how === 'clear' ? 'wyczyść' : r.value))(step.rows.find((r) => r.name === p.label) || {})))),
        ...ports.filter((p) => p.side === 'in' && /^arg\./.test(p.id)).map((p) => { const typedIn = (step.args.values || {})[p.label]; const q = face.params.find((x) => x.name === p.label); return input(p, p.label, has(p) ? linked : typed(typedIn === undefined ? q && q.value : typedIn)); })],
    };
  }

  /* Co pokazuje klocek „Podgląd”: ostatnia wartość, a pod nią poprzednie z numerem obrotu. */
  function Seen({ macro, step, entries }) {
    const last = entries[entries.length - 1];
    if (!last) return h('p', { className: 'rpg-note rpw-soft' }, 'Wartość pojawi się po uruchomieniu.');
    const picture = (e) => (e.image ? h(EngineImage, { query: { macro, step, seen: e.n }, alt: e.text }) : e.anchor ? h(EngineImage, { query: { anchor: e.anchor }, alt: 'Zapamiętany wygląd' }) : null);
    return h(React.Fragment, null,
      h('div', { className: 'rpg-seen' }, last.round && h('span', { className: 'rpw-soft' }, `obrót ${last.round}`), picture(last), !last.anchor && h('pre', null, last.text || '(puste)')),
      entries.length > 1 && h('div', { className: 'rpg-hist' }, entries.slice(0, -1).reverse().map((e) => h('div', { key: e.n }, h('span', { className: 'rpw-soft' }, e.round ? `obrót ${e.round}` : ''), picture(e) || h('span', null, e.text || '(puste)')))));
  }

  const ALL = { has: () => true };      // kropka pokazana tylko dlatego, że ma linię

  const Block = memo(function Block({ step, block, ports, wired, n, state, frame, x, y, w, height, picked, target, memory, values, history, opened, remembers, seen, through, macro, act }) {
    const place = { left: x, top: y };
    const cls = [state && 'is-' + state.state, picked && 'is-sel', target && 'is-target'];
    const common = { 'data-node': step.id, tabIndex: 0, role: 'group', onFocus: (e) => { if (e.target === e.currentTarget && e.currentTarget.matches(':focus-visible')) act.current.select(step.id); } };
    if (!block) return h('div', { ...common, className: ['rpg-node', ...cls].filter(Boolean).join(' '), style: place }, h('div', { className: 'rpg-head', 'data-head': true }, h('b', null, step.block)), h('p', { className: 'rpg-note rpw-soft' }, 'Tego klocka nie ma już w modułach.'));
    const title = step.title || (block.name === 'macro' && step.face && step.face.name) || block.title;
    const rows = rowsOf(step, block, ports, wired, remembers);
    const enter = ports.find((p) => p.id === 'enter');
    const word = state && (state.state === 'running' ? state.progress || STATES.running[0] : (STATES[state.state] || [''])[0]);
    const head = h('div', { className: 'rpg-head', 'data-head': true, style: { '--tone': kit.tone(block) } }, enter && rows.dot(enter), h(BlockIcon, { block }), h('b', { title }, title),
      FRAMES.includes(block.name) && h('span', { className: 'rpw-soft' }, frame ? `${frame.i} z ${frame.n}` : ''),
      block.uses === 'mouse' && h('span', { title: 'Używa myszy lub okna', style: { color: 'var(--soft)', display: 'inline-flex' } }, h(Icon, { d: 'M4 2l8 6-4 .8L6 13z' })),
      h('small', null, n), FRAMES.includes(block.name) && !step.closed && h('button', { type: 'button', className: 'rpg-open', tabIndex: -1, onClick: () => act.current.collapse(step.id, true) }, 'Zwiń'),
      h('button', { type: 'button', className: 'rpg-q', tabIndex: -1, 'aria-label': `Pomoc: ${block.title}`, title: (block.help || '').split('\n')[0], onClick: () => act.current.help(block.name) }, '?'));
    if (FRAMES.includes(block.name) && step.closed) {
      const pass = (side) => through.dots.filter((d) => d.port.side === side).map(({ sid, port, label }) => h('div', { key: key(sid, side, port.id), className: 'rpg-row' + (side === 'out' ? ' is-out' : '') }, side === 'in' && h(Dot, { sid, port, wired: ALL }), h('span', { className: 'lab', title: label }, label), side === 'out' && h(Dot, { sid, port, wired: ALL })));
      return h('div', { ...common, 'aria-label': title, className: ['rpg-node is-pack', ...cls].filter(Boolean).join(' '), style: place, onDoubleClick: () => act.current.collapse(step.id, false) }, head,
        h('div', { className: 'rpg-body' }, rows.exits, pass('out'), rows.takes, pass('in'), rows.error,
          h('div', { className: 'rpg-row is-shut' }, h('span', { className: 'lab' }, `W środku: ${through.count} kl.`), h('button', { type: 'button', className: 'rpg-open', onClick: () => act.current.collapse(step.id, false) }, 'Rozwiń')),
          word && state.state !== 'done' && h('p', { className: 'rpg-note', style: { color: (STATES[state.state] || [])[1] } }, state.error ? polish(state.error).slice(0, 160) : word)));
    }
    if (FRAMES.includes(block.name)) {
      const inner = (side) => ports.filter((p) => p.inner && p.side === side);
      return h('div', { ...common, 'aria-label': title, className: ['rpg-frame', ...cls].filter(Boolean).join(' '), style: { ...place, width: w, height } }, head,
        h('div', { className: 'rpg-gate is-start' }, inner('out').map(rows.out)),
        h('div', { className: 'rpg-gate is-end' }, inner('in').map((p) => h('div', { key: p.id, className: 'rpg-row' }, rows.dot(p), p.label))),
        h('div', { className: 'rpg-gate is-ins' }, rows.takes), h('div', { className: 'rpg-gate is-outs' }, rows.exits), h('div', { className: 'rpg-grip', 'data-grip': step.id }));
    }
    if (block.name === 'memory') {
      const list = memory.filter((v) => ports.some((p) => p.id === 'var.' + v.name));
      return h('div', { ...common, 'aria-label': title, className: ['rpg-node is-memory', ...cls].filter(Boolean).join(' '), style: place }, head, h('div', { className: 'rpg-body' },
        list.map((v) => { const now = v.name in values ? values[v.name] : v.value; return h('div', { key: v.name }, h('div', { className: 'rpg-row', style: { padding: 0 } }, ports.filter((p) => p.id === 'var.' + v.name).map((p) => h(React.Fragment, { key: p.side }, rows.dot(p))),
          h('button', { type: 'button', className: 'rpg-mem', 'aria-expanded': opened.includes(v.name), onClick: () => act.current.open(v.name) }, h('b', null, v.name), h('span', { className: 'rpw-soft' }, v.keep === 'session' ? 'nietrwała' : typeName(v.type)),
            now && now.pattern ? h(EngineImage, { query: { anchor: now.pattern }, className: 'rpw-anchor', alt: 'Zapamiętany wygląd' }) : h('span', { title: show(now) }, empty(now) ? '–' : shorted(show(now))))),
        opened.includes(v.name) && h('div', { className: 'rpg-hist' }, (history[v.name] || []).length ? [...history[v.name]].reverse().map(([when, what], i) => h('div', { key: i }, h('span', { className: 'rpw-soft' }, when ? `obrót ${when}` : ''), h('span', null, what))) : h('span', { className: 'rpw-soft' }, 'Historia pojawi się po uruchomieniu.'))); }),
        memory.length > list.length && h('p', { className: 'rpg-note rpw-soft' }, `Ukryte tutaj: ${memory.filter((v) => !list.includes(v)).map((v) => v.name).join(', ')}`),
        h('div', { className: 'rpg-row is-new' }, ports.filter((p) => p.id === 'var.+').map((p) => h(React.Fragment, { key: p.id }, rows.dot(p))), h('button', { type: 'button', title: 'Upuść tu linię z wynikiem albo kliknij', onClick: () => act.current.newVariable(step.id) }, '+ nowa zmienna'))));
    }
    return h('div', { ...common, 'aria-label': title, className: ['rpg-node', seen && 'is-preview', ...cls].filter(Boolean).join(' '), style: place }, head,
      h('div', { className: 'rpg-body' }, rows.exits, rows.gives, rows.takes, rows.error, seen && h(Seen, { macro, step: step.id, entries: seen }),
        word && !['done', 'inside'].includes(state.state) && h('p', { className: 'rpg-note', style: { color: (STATES[state.state] || [])[1] } }, state.error ? polish(state.error).slice(0, 160) : word)));
  });

  /* Zamknięta grupa: jeden klocek, a na nim tylko te kropki środka, które łączą się z resztą albo na coś czekają. */
  function Pack({ group, at, dots, wired, state, word, picked, target, act }) {
    const row = ({ sid, port, label }) => h('div', { key: key(sid, port.side, port.id), className: 'rpg-row' + (port.side === 'out' ? ' is-out' : '') },
      port.side === 'in' && h(Dot, { sid, port, wired }), h('span', { className: port.id === 'error' ? 'rpw-danger' : port.type ? 'lab' : '', title: label, style: { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' } }, label), port.side === 'out' && h(Dot, { sid, port, wired }));
    return h('div', { 'data-group': group.id, tabIndex: 0, role: 'group', 'aria-label': `Grupa ${group.name}`, className: ['rpg-node is-pack', state && 'is-' + state, picked && 'is-sel', target && 'is-target'].filter(Boolean).join(' '), style: { left: at.x, top: at.y }, onDoubleClick: () => act.current.toggle(group), onFocus: (e) => { if (e.target === e.currentTarget && e.currentTarget.matches(':focus-visible')) act.current.group(group); } },
      h('div', { className: 'rpg-head', 'data-head': true, style: { '--tone': 'var(--blue)' } }, h('b', { title: group.name }, group.name), h('small', null, `${group.steps.length} kl.`), h('button', { type: 'button', className: 'rpg-open', tabIndex: -1, onClick: () => act.current.toggle(group) }, 'Rozwiń')),
      h('div', { className: 'rpg-body' }, [(p) => p.id === 'enter', (p) => p.side === 'out', (p) => p.side === 'in' && p.id !== 'enter'].map((which) => dots.filter((d) => which(d.port)).map(row)), word && h('p', { className: 'rpg-note', style: { color: (STATES[state] || [])[1] } }, word)));
  }

  // --- półka z kodem ------------------------------------------------------------

  const codeField = (block) => block && block.fields.find((f) => ['python', 'bash', 'sql'].includes(f.type));
  /** Kopia klocka z półki, gotowa do wstawienia. */
  const shelfStep = (x) => ({ block: x.block, args: x.args, title: x.name });

  /* Zapisanie klocka na półkę. Ta sama nazwa zastępuje to, co już tam leży. */
  function ShelfSave({ macro, step, block, shelf }) {
    const first = step.title || '';
    const [open, setOpen] = useState(false);
    const [name, setName] = useState(first);
    const known = shelf.find((x) => !x.ready && x.name.toLowerCase() === name.trim().replace(/\s+/g, ' ').toLowerCase());
    const [desc, setDesc] = useState(null);
    const [said, setSaid] = useState(null);
    const text = desc === null ? (known ? known.desc : '') : desc;
    const save = (e) => { e.preventDefault(); api.call('shelf', { do: 'save', macro: macro.id, step: step.id, name, desc: text, replace: !!known }).then(() => { setOpen(false); setDesc(null); setSaid([`Na półce leży teraz „${name.trim()}”. Znajdziesz go na górze listy klocków, w każdym grafie.`]); }, (p) => setSaid([polish(p.message), true])); };
    return h('div', { className: 'rpg-sep' }, !open && h('div', { className: 'rpw-row' }, h(Btn, { disabled: empty(step.args[codeField(block).name]), onClick: () => { setName(first); setSaid(null); setOpen(true); } }, 'Zapisz na półkę')),
      open && h('form', { className: 'rpw-box', onSubmit: save }, h('strong', null, 'Zapisz na półkę'),
        h('label', null, 'Nazwa', h('input', { value: name, maxLength: 80, autoFocus: true, onChange: (e) => setName(e.target.value) })),
        h('label', null, 'Do czego służy', h('textarea', { rows: 2, value: text, onChange: (e) => setDesc(e.target.value) })),
        h('p', { className: 'rpw-soft' }, known ? 'Klocek o tej nazwie już tam leży i zostanie zastąpiony. Makra, w których jest wstawiony, się nie zmienią.' : 'Zapisze się kopia tego klocka z kodem i ustawieniami, bez linii.'),
        h('div', { className: 'rpw-row' }, h(Btn, { main: true, type: 'submit', disabled: !name.trim() }, known ? 'Zastąp zapisany' : 'Zapisz'), h(Btn, { onClick: () => { setOpen(false); setSaid(null); } }, 'Anuluj'))),
      said && h('p', { role: 'status', className: said[1] ? 'rpw-alert' : 'rpw-soft' }, said[0]));
  }

  /* Klocek z półki: opis, kod, a przy własnym także zmiana nazwy i usunięcie. */
  function ShelfCard({ item, block, onPick, onClose }) {
    const [sure, setSure] = useState(false);
    const [error, setError] = useState('');
    const act = (args) => api.call('shelf', { id: item.id, ...args }).then(() => { setError(''); return true; }, (p) => { setError(polish(p.message)); return false; });
    return h(React.Fragment, null,
      h('div', { className: 'rpw-row' }, h(BlockIcon, { block }), h('h2', { className: 'rpw-grow' }, item.name), h(Btn, { onClick: onClose }, 'Zamknij')),
      item.ready ? h('p', null, item.desc) : h(React.Fragment, null,
        h('label', null, 'Nazwa', h(Draft, { value: item.name, onSave: (v) => act({ do: 'change', name: v }) })),
        h('label', null, 'Do czego służy', h(Draft, { value: item.desc, multiline: true, onSave: (v) => act({ do: 'change', desc: v }) }))),
      h('pre', { className: 'rpw-out', style: { whiteSpace: 'pre', overflowX: 'auto' } }, show(item.args[codeField(block).name])),
      h('p', { className: 'rpw-soft' }, 'Wstawisz kopię: możesz ją dowolnie zmieniać, a półka zostanie bez zmian. Zgoda na kod nie przechodzi z półki: makro o nią zapyta, chyba że ma włączone „Zgody z góry”.'),
      error && h('p', { className: 'rpw-alert' }, error),
      h('div', { className: 'rpw-row' }, h(Btn, { main: true, onClick: onPick }, 'Wstaw do makra'),
        !item.ready && (sure ? h(React.Fragment, null, h('span', null, 'Usunąć z półki?'), h(Btn, { danger: true, onClick: () => act({ do: 'remove' }).then((ok) => ok && onClose()) }, 'Usuń'), h(Btn, { onClick: () => setSure(false) }, 'Zostaw')) : h(Btn, { danger: true, onClick: () => setSure(true) }, 'Usuń z półki'))));
  }

  // --- lista klocków ----------------------------------------------------------

  function Palette({ blocks, only, macros, shelf, onPick, onHelp, autoFocus }) {
    const [find, setFind] = useState('');
    const match = (t) => t.toLowerCase().includes(find.trim().toLowerCase());
    const list = blocks.filter((b) => !['input', 'break', 'macro'].includes(b.name) && (!only || only.includes(b.name)) && match(b.title + ' ' + b.group));
    const own = !only || only.includes('macro') ? macros.filter((x) => match(x.name + ' makro')) : [];
    const saved = shelf.filter((x) => (!only || only.includes(x.block)) && match(`${x.name} ${x.desc} kod półka`));
    const item = (id, block, name, hint, given, about = block.name) => h('div', { key: id, className: 'rpg-pick' },
      h('button', { type: 'button', title: hint, draggable: !only, onDragStart: (e) => { e.dataTransfer.setData('text/rpg', JSON.stringify(given)); e.dataTransfer.effectAllowed = 'copy'; }, onClick: () => onPick(given) }, h(BlockIcon, { block }), h('span', { style: { minWidth: 0, overflowWrap: 'anywhere' } }, name)),
      onHelp && h('button', { type: 'button', className: 'rpg-q', 'aria-label': `Pomoc: ${name}`, onClick: () => onHelp(about) }, '?'));
    const shelved = (title, ready) => { const some = saved.filter((x) => !!x.ready === ready); return some.length > 0 && h(React.Fragment, { key: title }, h('p', { className: 'rpg-group' }, title), some.map((x) => item('k' + x.id, blocks.find((b) => b.name === x.block), x.name, x.desc, shelfStep(x), 'shelf:' + x.id))); };
    const macroBlock = blocks.find((b) => b.name === 'macro');
    return h(React.Fragment, null, h('input', { type: 'search', placeholder: 'Szukaj klocka', 'aria-label': 'Szukaj klocka', value: find, autoFocus, onChange: (e) => setFind(e.target.value) }),
      shelved('Twoja półka z kodem', false),
      [...new Set(list.map((b) => b.group))].sort((a, b) => (b === 'Dane i drogi' || b === 'Logika') - (a === 'Dane i drogi' || a === 'Logika')).map((g) => h(React.Fragment, { key: g }, h('p', { className: 'rpg-group' }, g), list.filter((b) => b.group === g).map((b) => item(b.name, b, b.title, (b.help || '').split('\n')[0], { block: b.name, args: {} })))),
      macroBlock && own.length > 0 && h(React.Fragment, null, h('p', { className: 'rpg-group' }, 'Twoje makra jako klocki'), own.map((x) => item('m' + x.id, macroBlock, x.name, x.desc, { block: 'macro', args: { macro: x.id } }))),
      shelved('Gotowe przykłady kodu', true),
      !list.length && !own.length && !saved.length && h('p', { className: 'rpw-soft' }, only ? 'Żaden klocek nie pasuje do tej linii.' : 'Nie ma takiego klocka.'));
  }

  // --- panel po prawej ----------------------------------------------------------

  const Select = ({ label, value, options, onPick, className }) => h('select', { 'aria-label': label, className, value, onChange: (e) => onPick(e.target.value) }, options.map(([v, t]) => h('option', { key: v, value: v }, t)));

  /* Parametry makra: w środku kropki klocka „Wejście”, na zewnątrz pola klocka „Makro”. */
  function Params({ macro, edit }) {
    const list = macro.params;
    const save = (next, renamed) => edit('edit', { params: next, ...(renamed ? { renamed } : {}) });
    const set = (i, change) => save(list.map((p, j) => { const q = j === i ? { ...p, ...change } : p; const out = { ...q }; for (const k of ['type', 'choices', 'when']) if (empty(out[k]) || (k === 'when' && !Object.values(out.when).length)) delete out[k]; return out; }));
    const rename = (i, text) => {
      const name = clean(text); const old = list[i].name;
      if (!name || name === old) return false;
      return save(list.map((p, j) => ({ ...p, name: j === i ? name : p.name, ...(p.when ? { when: Object.fromEntries(Object.entries(p.when).map(([k, v]) => [k === old ? name : k, v])) } : {}) })), { [old]: name });
    };
    return h('div', { className: 'rpg-sep' }, h('h3', null, 'Parametry makra'),
      !list.length && h('p', { className: 'rpw-soft' }, 'Wartości, które podajesz przed uruchomieniem. Gdy makro będzie klockiem w innym makrze, staną się jego wejściami.'),
      list.map((p, i) => {
        const kind = p.choices ? 'choice' : p.type || '';
        const gates = list.filter((q) => q !== p && q.choices);
        const [gate] = Object.keys(p.when || {});
        return h('div', { key: i, className: 'rpw-box' },
          h('div', { className: 'rpg-line' }, h('label', null, 'Nazwa', h(Draft, { value: p.name, onSave: (v) => rename(i, v) })), h(Btn, { square: true, 'aria-label': `Usuń parametr ${p.name}`, onClick: () => save(list.filter((q) => q !== p).map(({ when, ...q }) => (when && !(p.name in when) ? { ...q, when } : q))) }, '×')),
          h('label', null, 'Rodzaj', h(Select, { label: `Rodzaj parametru ${p.name}`, value: kind, options: [['', 'zgadnij z wartości'], ['choice', 'lista do wyboru'], ...TYPE_OPTIONS],
            onPick: (v) => (v === 'choice' ? set(i, { type: 'text', choices: [show(p.value) || 'pierwsza'], value: show(p.value) || 'pierwsza' }) : set(i, { type: v, choices: null })) })),
          p.choices && h('label', null, 'Do wyboru, po jednej w wierszu', h(Draft, { multiline: true, rows: Math.max(3, p.choices.length), value: p.choices.join('\n'), onSave: (v) => { const next = [...new Set(v.split('\n').map((s) => s.trim()).filter(Boolean))]; return next.length ? set(i, { choices: next, value: next.includes(p.value) ? p.value : next[0] }) : false; } })),
          h('label', null, 'Wartość na start', p.choices ? h(Select, { label: `Wartość ${p.name}`, value: show(p.value), options: p.choices.map((c) => [c, c]), onPick: (v) => set(i, { value: v }) }) : h(Draft, { value: show(p.value), onSave: (v) => set(i, { value: v }) })),
          gates.length > 0 && h('label', null, 'Potrzebny', h(Select, { label: `Kiedy potrzebny ${p.name}`, value: gate || '', options: [['', 'zawsze'], ...gates.map((q) => [q.name, `tylko przy niektórych: ${q.name}`])], onPick: (v) => set(i, { when: v ? { [v]: [gates.find((q) => q.name === v).choices[0]] } : null }) })),
          gate && gates.find((q) => q.name === gate) && h('div', { role: 'group', 'aria-label': `Przy czym potrzebny ${p.name}` }, gates.find((q) => q.name === gate).choices.map((c) => h('label', { key: c, className: 'rpw-check' }, h('input', { type: 'checkbox', checked: p.when[gate].includes(c), onChange: (e) => set(i, { when: { [gate]: e.target.checked ? [...p.when[gate], c] : p.when[gate].filter((x) => x !== c) } }) }), c))));
      }),
      h(Btn, { className: 'rpw-add', onClick: () => save([...list, { name: free('parametr', [...list.map((p) => p.name), ...macro.memory.map((v) => v.name)]), value: '' }]) }, 'Dodaj parametr'));
  }

  /* Co jest teraz w zmiennej, która żyje dłużej niż jedno uruchomienie, i jak się tego pozbyć, np. po złym haśle. */
  function Held({ macro, name, edit }) {
    const now = ((macro.run && macro.run.values) || {})[name];
    if (empty(now)) return null;
    return h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-soft rpw-grow', style: { overflowWrap: 'anywhere' } }, `Teraz: ${shorted(show(now))}`), h(Btn, { onClick: () => edit('forget', { names: [name] }), 'aria-label': `Wyczyść teraz zmienną ${name}` }, 'Wyczyść teraz'));
  }

  const KEEP = [['run', 'tylko w jednym uruchomieniu'], ['session', 'do wyłączenia silnika, nigdy na dysku'], ['always', 'na stałe, zapisana na dysku']];
  const lasts = (v) => (v.keep === 'session' ? 'session' : v.keep ? 'always' : 'run');
  const NEW = '+';
  const AGAIN = '-';
  /* „Zapytaj” raz: odpowiedź idzie do zmiennej, a gdy ona już coś ma, pytania nie ma. */
  function Remember({ macro, step, field, edit }) {
    const set = step.args.remember || '';
    const line = !set && (macro.remembers[step.id] || {}).result;
    const name = set === AGAIN ? '' : set || line || '';
    const kind = step.args.answer || 'text';
    const pick = async (value) => {
      if (value !== NEW) return edit('change', { step: step.id, args: { remember: value } });
      const made = free({ password: 'haslo', path: 'sciezka' }[kind] || 'odpowiedz', [...macro.memory, ...macro.params].map((v) => v.name));
      const type = { number: 'number', path: 'file', yes_no: 'yes_no' }[kind] || 'text';
      if (await edit('memory', { variables: [...macro.memory, { name: made, type, keep: 'session' }] })) return edit('change', { step: step.id, args: { remember: made } });
      return false;
    };
    const v = macro.memory.find((q) => q.name === name);
    return h('div', { className: 'rpg-field' }, h('label', null, field.label, h('select', { value: set, onChange: (e) => pick(e.target.value) }, line && h('option', { value: '' }, `tak, linia prowadzi do ${line}`), h('option', { value: line || set === AGAIN ? AGAIN : '' }, 'nie, pytaj za każdym razem'),
      name && !v && h('option', { value: name }, name), macro.memory.map((q) => h('option', { key: q.name, value: q.name }, `${q.name} (${KEEP.find(([k]) => k === lasts(q))[1]})`)), h('option', { value: NEW }, 'nowa zmienna, do wyłączenia silnika'))),
    v && h('p', { className: 'rpw-soft' }, `W innych klockach wpisz {${name}}. Gdy odpowiedź okaże się zła, wyczyść ją tutaj albo w makrze klockiem „Zmień pamięć”.`), v && h(Held, { macro, name, edit }));
  }

  function MemoryFields({ macro, step, edit }) {
    const list = macro.memory;
    const save = (next, renamed) => edit('memory', { variables: next, ...(renamed ? { renamed } : {}) });
    const set = (i, change) => save(list.map((v, j) => (j === i ? { ...v, ...change } : v)));
    const names = list.map((v) => v.name);
    const shown = empty(step.args.show) ? names : step.args.show;
    const typedIn = (v, text) => (v.type === 'number' && text.trim() && Number.isFinite(Number(text.replace(',', '.'))) ? Number(text.replace(',', '.')) : v.type.endsWith('[]') ? text.split('\n').filter((l) => l.trim()) : text);
    return h('div', { className: 'rpg-sep' }, h('h3', null, 'Zmienne w Pamięci'), h('p', { className: 'rpw-soft' }, 'Wspólne dla wszystkich klocków „Pamięć” w tym makrze.'),
      list.map((v, i) => h('div', { key: i, className: 'rpw-box' },
        h('div', { className: 'rpg-line' }, h('label', null, 'Nazwa', h(Draft, { value: v.name, onSave: (t) => { const name = clean(t); return name && name !== v.name ? save(list.map((q, j) => (j === i ? { ...q, name } : q)), { [v.name]: name }) : false; } })), h(Btn, { square: true, 'aria-label': `Usuń zmienną ${v.name}`, onClick: () => save(list.filter((q) => q !== v)) }, '×')),
        h('label', null, 'Rodzaj', h(Select, { label: `Rodzaj zmiennej ${v.name}`, value: v.type, options: TYPE_OPTIONS, onPick: (type) => set(i, { type, mode: type.endsWith('[]') ? 'append' : 'set', value: '' }) })),
        v.keep !== 'session' && h('label', null, 'Wartość na start', h(Draft, { multiline: v.type.endsWith('[]'), rows: 2, placeholder: 'pusta', value: v.value === undefined ? '' : show(v.value), onSave: (t) => set(i, { value: typedIn(v, t) }) })),
        v.type.endsWith('[]') && h('label', null, 'Linia do zmiennej', h(Select, { label: `Co robi linia do ${v.name}`, value: v.mode, options: [['append', 'dopisuje do listy'], ['set', 'zastępuje listę']], onPick: (mode) => set(i, { mode }) })),
        h('label', null, 'Jak długo pamiętać', h(Select, { label: `Jak długo pamiętać ${v.name}`, value: lasts(v), options: KEEP, onPick: (k) => set(i, k === 'session' ? { keep: k, value: '' } : { keep: k === 'always' }) })),
        h(Held, { macro, name: v.name, edit }),
        h('label', { className: 'rpw-check' }, h('input', { type: 'checkbox', checked: shown.includes(v.name), onChange: (e) => { const next = names.filter((n) => (n === v.name ? e.target.checked : shown.includes(n))); if (next.length) edit('change', { step: step.id, args: { show: next.length === names.length ? '' : next } }); } }), 'pokaż w tym klocku'))),
      h(Btn, { className: 'rpw-add', onClick: () => save([...list, { name: free('zmienna', [...names, ...macro.params.map((p) => p.name)]), type: 'text' }]) }, 'Dodaj zmienną'));
  }

  const ROWS = { switch: ['Drogi', 'Dodaj drogę'], ask_way: ['Przyciski', 'Dodaj przycisk'], together: ['Drogi, które pracują naraz', 'Dodaj drogę'], result: ['Co makro oddaje', 'Dodaj wynik'], perceptron: ['Wejścia: na co patrzy', 'Dodaj wejście', 'wejscie'] };
  const ANSWERS = [['text', 'tekst'], ['number', 'liczba'], ['yes_no', 'tak albo nie'], ['path', 'ścieżka pliku albo folderu'], ['password', 'hasło (kropki)']];
  /* „Zapytaj”: kolejne pytania w tym samym okienku. */
  function Questions({ step, edit }) {
    const rows = step.rows || [];
    const names = rows.map((r) => r.name);
    const save = (next, renamed) => edit('place', { places: [{ step: step.id, rows: next, ...(renamed ? { renamed } : {}) }] });
    const set = (i, more, renamed) => save(rows.map((q, j) => (j === i ? { ...q, ...more } : q)), renamed);
    return h('div', { className: 'rpg-sep' }, h('h3', null, 'Więcej pytań naraz'), h('p', { className: 'rpw-soft' }, 'Wszystkie pojawią się w jednym okienku. Każde ma na klocku własną kropkę z odpowiedzią.'),
      rows.map((r, i) => h('div', { key: i, className: 'rpw-box' },
        h('div', { className: 'rpg-line' }, h('label', null, 'Nazwa', h(Draft, { value: r.name, onSave: (t) => { const name = clean(t); return name && !names.includes(name) ? set(i, { name }, { [r.name]: name }) : false; } })), h(Btn, { square: true, 'aria-label': `Usuń pytanie ${r.name}`, onClick: () => save(rows.filter((q) => q !== r)) }, '×')),
        h('label', null, 'Pytanie', h(Draft, { value: show(r.value), placeholder: r.name, onSave: (value) => set(i, { value }) })),
        h('label', null, 'Rodzaj odpowiedzi', h(Select, { label: `Rodzaj odpowiedzi ${r.name}`, value: r.answer || 'text', options: ANSWERS, onPick: (answer) => set(i, { answer }) })))),
      h(Btn, { className: 'rpw-add', onClick: () => save([...rows, { name: free('pytanie', names) }]) }, 'Dodaj pytanie'));
  }

  /* „Zmień pamięć”: kolejne zmienne w tym samym miejscu makra. */
  function Changes({ macro, step, block, wires, link, edit }) {
    const rows = step.rows || [];
    const save = (next, renamed) => edit('place', { places: [{ step: step.id, rows: next, ...(renamed ? { renamed } : {}) }] });
    const set = (i, more, renamed) => save(rows.map((q, j) => (j === i ? { ...q, ...more } : q)), renamed);
    const left = macro.memory.map((v) => v.name).filter((n) => n !== step.args.name && !rows.some((r) => r.name === n));
    const hows = block.fields.find((f) => f.name === 'how').choices.map((c) => [c.value, c.label]);
    return h('div', { className: 'rpg-sep' }, h('h3', null, 'Więcej zmiennych'),
      rows.map((r, i) => h('div', { key: r.name, className: 'rpw-box' },
        h('div', { className: 'rpg-line' }, h('label', null, 'Zmienna', h(Select, { label: `Zmienna ${i + 2}`, value: r.name, options: [r.name, ...left].map((n) => [n, n]), onPick: (name) => set(i, { name }, { [r.name]: name }) })), h(Btn, { square: true, 'aria-label': `Usuń zmianę ${r.name}`, onClick: () => save(rows.filter((q) => q !== r)) }, '×')),
        h('label', null, 'Co zrobić', h(Select, { label: `Co zrobić z ${r.name}`, value: r.how || 'set', options: hows, onPick: (how) => set(i, { how }) })),
        r.how !== 'clear' && h(React.Fragment, null, !wires.some((w) => w.to[0] === step.id && w.to[1] === 'row.' + r.name) && h('label', null, 'Wartość', h(Draft, { value: show(r.value), placeholder: 'linia albo {nazwa}', onSave: (value) => set(i, { value }) })), link('in', 'row.' + r.name, r.name)))),
      left.length > 0 ? h(Btn, { className: 'rpw-add', onClick: () => save([...rows, { name: left[0], how: step.args.how === 'clear' ? 'clear' : 'set' }]) }, 'Dodaj zmienną') : h('p', { className: 'rpw-soft' }, 'Wszystkie zmienne z Pamięci już tu są.'));
  }

  function RowFields({ macro, step, block, wires, edit }) {
    const rows = step.rows || [];
    const values = block.own_rows === 'values';
    const save = (next, renamed) => edit('place', { places: [{ step: step.id, rows: next, ...(renamed ? { renamed } : {}) }] });
    const [title, add, base] = ROWS[block.name] || ['Wiersze', 'Dodaj wiersz'];
    const names = rows.map((r) => r.name);
    // „Wybierz drogę” na parametrze z listą: drogi biorą się z tej listy
    const line = wires.find((w) => w.to[0] === step.id && w.to[1] === 'field.value');
    const source = line ? (/^param\.(.*)$/.exec(line.from[1]) || [])[1] : (/^\{(.+)\}$/.exec(show(step.args.value)) || [])[1];
    const choices = block.name === 'switch' && (macro.params.find((p) => p.name === source) || {}).choices;
    const missing = (choices || []).filter((c) => !names.includes(c));
    return h('div', { className: 'rpg-sep' }, h('h3', null, title),
      rows.map((r, i) => h('div', { key: i, className: 'rpg-field' }, h('div', { className: 'rpg-line' },
        h('label', null, values ? 'Nazwa' : `${i + 1}.`, h(Draft, { value: r.name, onSave: (t) => { const name = values ? clean(t) : t.trim(); return name && !names.includes(name) ? save(rows.map((q, j) => (j === i ? { ...q, name } : q)), { [r.name]: name }) : false; } })),
        h(Btn, { square: true, 'aria-label': `Usuń ${r.name}`, onClick: () => save(rows.filter((q) => q !== r)) }, '×')),
      values && !wires.some((w) => w.to[0] === step.id && w.to[1] === 'row.' + r.name) && h('label', null, 'Wartość', h(Draft, { value: show(r.value), placeholder: 'linia albo {nazwa}', onSave: (value) => save(rows.map((q, j) => (j === i ? { ...q, value } : q))) })))),
      missing.length > 0 && h(Btn, { onClick: () => save([...rows, ...missing.map((name) => ({ name }))]) }, `Dodaj z listy: ${missing.join(', ')}`),
      h(Btn, { className: 'rpw-add', onClick: () => save([...rows, { name: free(base || (values ? 'wynik' : 'nowa'), names) }]) }, add));
  }

  /* Klocek „Makro”: które makro i jego parametry, tylko te potrzebne do wybranej komendy. */
  function MacroFields({ step, macros, wired, link, edit, open }) {
    const params = (step.face || { params: [] }).params;
    const values = step.args.values || {};
    const now = (p) => (values[p.name] === undefined ? p.value : values[p.name]);
    const needed = (p) => Object.entries(p.when || {}).every(([k, list]) => { const gate = params.find((q) => q.name === k); const v = gate && now(gate); return !gate || wired('arg.' + k) || /\{/.test(show(v)) || list.includes(show(v)); });
    const set = (name, v) => edit('change', { step: step.id, args: { values: { ...values, [name]: v } } });
    return h(React.Fragment, null,
      h('label', null, 'Które makro', h('select', { value: step.args.macro || '', onChange: (e) => edit('change', { step: step.id, args: { macro: e.target.value, values: {} } }) }, h('option', { value: '' }, 'wybierz'), macros.map((x) => h('option', { key: x.id, value: x.id }, x.name)))),
      step.args.macro && h(Btn, { onClick: () => open(step.args.macro) }, 'Otwórz to makro'),
      params.filter(needed).map((p) => h('div', { key: p.name, className: 'rpg-field' }, !wired('arg.' + p.name) && h('label', null, p.name, p.choices && !/\{/.test(show(now(p)))
        ? h(Select, { label: p.name, value: show(now(p)), options: [...(p.choices.includes(show(now(p))) ? [] : [[show(now(p)), show(now(p)) || 'wybierz']]), ...p.choices.map((c) => [c, c])], onPick: (v) => set(p.name, v) })
        : h(Draft, { value: show(now(p)), multiline: true, onSave: (v) => set(p.name, v) })), link('in', 'arg.' + p.name, p.name))));
  }

  function BlockPanel({ ctx, step, block }) {
    const { macro, wires, edit, numbers, nameAt, targets, states } = ctx;
    const last = useLast();
    const ports = macro.ports[step.id] || [];
    const state = states[step.id] || {};
    const locked = state.state === 'running';
    const wired = (id) => wires.find((w) => w.to[0] === step.id && w.to[1] === id);
    const say = (end) => { const p = (macro.ports[end[0]] || []).find((q) => q.id === end[1]); return `${numbers[end[0]]}. ${nameAt(end[0])}` + (p && !['enter', 'next', 'break'].includes(p.id) ? `, ${p.label}` : p && p.id !== 'enter' ? `: ${p.label}` : ''); };
    const code = (end) => JSON.stringify(end);
    /* Ta sama linia, którą ciągnie się myszą, ale z listy. */
    const link = (side, id, label) => {
      const options = targets[`${side}:${id}`] || [];
      const mine = side === 'in' ? wired(id) : wires.find((w) => w.from[0] === step.id && w.from[1] === id);
      const other = mine && (side === 'in' ? mine.from : mine.to);
      if (!options.length && !mine) return null;
      const none = side === 'in' ? FROM[(ports.find((p) => p.side === 'in' && p.id === id) || {}).source] || 'wpisana wartość' : id === 'error' ? (ctx.catches(step.id) ? 'idź do „Gdy błąd”' : 'zatrzymaj makro') : ctx.parents[step.id] || id === 'each' ? 'koniec obrotu' : 'koniec makra';
      const all = other && !options.some((o) => code(o) === code(other)) ? [other, ...options] : options;
      return h('select', { className: 'is-line', 'aria-label': side === 'in' ? `Skąd wartość: ${label}` : `Co po: ${label}`, value: other ? code(other) : '',
        onChange: (e) => { if (!e.target.value) edit('unlink', { wire: mine.id }); else { const end = JSON.parse(e.target.value); edit('link', side === 'in' ? { start: end, end: [step.id, id] } : { start: [step.id, id], end }); } } },
      h('option', { value: '' }, none), all.map((o) => h('option', { key: code(o), value: code(o) }, (side === 'in' ? 'linia z: ' : '') + say(o))));
    };
    const save = (args) => edit('change', { step: step.id, args });
    const field = (f) => {
      if (block.name === 'ask' && f.name === 'remember') return h(Remember, { key: f.name, macro, step, field: f, edit });
      const id = 'field.' + f.name; const on = wired(id);
      if (!on && !visible(f, step.args, block.fields)) return null;
      const dot = ports.some((p) => p.side === 'in' && p.id === id);
      if (block.name === 'change' && f.name === 'name') return h('label', { key: f.name }, f.label, h('select', { value: step.args.name || '', onChange: (e) => save({ name: e.target.value }) }, h('option', { value: '' }, macro.memory.length ? 'wybierz' : 'najpierw dodaj zmienną w Pamięci'), macro.memory.map((v) => h('option', { key: v.name, value: v.name }, v.name))));
      return h('div', { key: f.name, className: 'rpg-field', 'data-field': f.name },
        on ? h('span', { className: 'rpw-soft' }, f.label) : h(FieldInput, { ctx: { macro: macro.id }, step: step.id, field: f, value: step.args[f.name], args: step.args, hints: ctx.hints(step.id), onSave: (v) => save({ [f.name]: v }) }), dot && link('in', id, f.label));
    };
    const own = block && ['macro', 'memory', 'input'].includes(block.name);
    const wrong = macro.problems.filter((p) => p.step === step.id);
    const exits = ports.filter((p) => p.side === 'out' && !p.type);
    return h('div', { className: 'rpg-side-block', style: { display: 'flex', flexDirection: 'column', gap: 12 }, onFocus: last.onFocus },
      ctx.pack && h('div', { className: 'rpw-row' }, h(Btn, { onClick: () => ctx.pickGroup(ctx.pack) }, `W grupie: ${ctx.pack.name}`), h(Btn, { onClick: () => edit('group', { group: ctx.pack.id, take: [step.id] }) }, 'Wyjmij')),
      h('div', { className: 'rpw-row' }, h(BlockIcon, { block }), h('h2', { className: 'rpw-grow' }, block ? block.title : step.block)),
      block && h(Help, { block }), h(NeedsExtension, { block }),
      wrong.map((p, i) => h('p', { key: i, className: 'rpw-warn' }, polish(p.text))),
      state.error && h('p', { className: 'rpw-alert' }, polish(state.error)),
      step.mark && h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-grow', style: { color: 'var(--violet)' } }, step.mark.kind === 'added' ? 'Dodał model' : 'Zmienił model'), h(Btn, { onClick: () => edit('accept', { step: step.id }) }, 'Zostaw'), h(Btn, { onClick: () => edit('reject', { step: step.id }), disabled: locked }, 'Cofnij')),
      locked ? h('p', { className: 'rpw-soft' }, 'Ten klocek właśnie działa, więc jest zablokowany. Pozostałe możesz zmieniać.') : block && h(React.Fragment, null,
        block.name === 'start' && h(Outside, { macro, edit, send: ctx.send, autostart: ctx.autostart }),
        block.name === 'allow_ahead' && h(Ahead, { macro, edit }),
        !own && block.fields.filter((f) => !f.advanced).map(field),
        block.name === 'macro' && h(MacroFields, { step, macros: ctx.macros, wired, link, edit, open: ctx.open }),
        ports.filter((p) => p.side === 'in' && (block.own_rows === 'changes' ? /^name\./ : /^(name|row)\./).test(p.id)).map((p) => h('div', { key: p.id, className: 'rpg-field' }, h('span', { className: 'rpw-soft' }, /^name/.test(p.id) ? (block.name === 'python' ? `${p.label} w kodzie` : `{${p.label}} w treści`) : p.label), link('in', p.id, p.label))),
        block.own_rows === 'questions' && h(Questions, { step, edit }), block.own_rows === 'changes' && h(Changes, { macro, step, block, wires, link, edit }),
        ['cases', 'values'].includes(block.own_rows) && h(RowFields, { macro, step, block, wires, edit }),
        block.name === 'input' && h(Params, { macro, edit }),
        block.name === 'memory' && h(MemoryFields, { macro, step, edit }),
        !own && block.fields.some((f) => f.advanced) && h('details', null, h('summary', null, 'Zaawansowane'), h('div', { className: 'rpg-field', style: { marginTop: 8, gap: 10 } }, block.fields.filter((f) => f.advanced).map(field))),
        !own && block.fields.length > 0 && h(Hints, { hints: ctx.hints(step.id), field: last, fields: block.fields, best: ctx.best }),
        exits.length > 0 && h('div', { className: 'rpg-sep' }, h('h3', null, 'Co potem'), exits.map((p) => h('label', { key: p.id }, p.id === 'each' ? 'początek obrotu' : p.label, link('out', p.id, p.label) || h('span', null, 'nie ma jeszcze dokąd')))),
        h('div', { className: 'rpg-sep' }, h('label', null, 'Własna nazwa', h(Draft, { value: step.title || '', placeholder: block.title, onSave: (v) => edit('change', { step: step.id, title: v }) }))),
        codeField(block) && h(ShelfSave, { macro, step, block, shelf: ctx.shelf }),
        block.name !== 'input' && h('div', { className: 'rpw-row' }, !['start', 'allow_ahead'].includes(block.name) && h(Btn, { onClick: ctx.duplicate }, 'Powiel'), !['memory', 'result', 'start', 'allow_ahead', 'on_error'].includes(block.name) && h(Btn, { onClick: ctx.fold }, 'Zrób z niego makro'), h(Btn, { danger: true, onClick: ctx.remove }, 'Usuń'))),
      !block && h(Btn, { danger: true, onClick: ctx.remove }, 'Usuń'),
      block && LOOKS.includes(block.name) && !locked && h(TryLook, { macro: macro.id, step }),
      (state.view || (!empty(state.output) && !state.output.pattern)) && h('div', { className: 'rpg-sep' }, h('h3', null, 'Ostatni wynik'), h('pre', { className: 'rpw-out' }, state.view || shorted(show(state.output)))),
      block && block.name === 'preview' && h('div', { className: 'rpg-sep' }, h(Seen, { macro: macro.id, step: step.id, entries: macro.seen[step.id] || [] })),
      state.output && state.output.pattern && h(EngineImage, { query: { anchor: state.output.pattern }, className: 'rpw-anchor', alt: 'Zapamiętany wygląd' }),
      state.shot && h(EngineImage, { query: { shot: state.shot }, alt: 'Zrzut z tego klocka' }),
      state.image && h(StepImage, { macro: macro.id, step: step.id, stamp: state.image + state.seconds }));
  }

  /* Zwijanie: nazwa nowego bloku. */
  function Fold({ count, onFold, onClose }) {
    const [name, setName] = useState('');
    return h('form', { className: 'rpw-box', onSubmit: (e) => { e.preventDefault(); if (name.trim()) onFold(name.trim()); } },
      h('strong', null, `Osobne makro z klocków: ${count}`),
      h('p', { className: 'rpw-soft' }, 'Powstanie osobne makro, a tutaj zostanie jeden klocek. Wstawisz go też w innych makrach.'),
      h('label', null, 'Nazwa bloku', h('input', { value: name, autoFocus: true, onChange: (e) => setName(e.target.value) })),
      h('div', { className: 'rpw-row' }, h(Btn, { main: true, type: 'submit', disabled: !name.trim() }, 'Zrób makro'), h(Btn, { onClick: onClose }, 'Anuluj')));
  }

  function GroupPanel({ group, macro, numbers, nameAt, edit, act, pickGroup, fold, duplicate, remove }) {
    return h(React.Fragment, null, h('h2', null, 'Grupa'),
      h('p', { className: 'rpw-soft' }, 'Służy tylko do porządku: schowane klocki działają tak samo.'),
      h('label', null, 'Nazwa', h(Draft, { value: group.name, onSave: (name) => (name.trim() ? edit('group', { group: group.id, name }) : false) })),
      h(Btn, { main: true, onClick: () => act.current.toggle(group) }, group.closed ? 'Rozwiń' : 'Zwiń'),
      h('div', { className: 'rpg-sep' }, h('h3', null, 'W środku'), group.steps.map((id) => h(Btn, { key: id, style: { justifyContent: 'flex-start', textAlign: 'left' }, onClick: () => act.current.select(id) }, `${numbers[id]}. ${nameAt(id)}`))),
      h('div', { className: 'rpg-sep' }, h('div', { className: 'rpw-row' }, h(Btn, { onClick: () => edit('ungroup', { group: group.id }).then((ok) => ok && pickGroup(null)) }, 'Rozgrupuj'), h(Btn, { onClick: duplicate }, 'Powiel'), h(Btn, { onClick: fold }, 'Zrób z niej makro'), h(Btn, { danger: true, onClick: remove }, 'Usuń z klockami'))));
  }

  // --- cały edytor ----------------------------------------------------------------

  return function GraphEditor({ data, edit, send, back, backTo, open, remove, wide }) {
    const macro = data.macro; const run = macro.run; const wires = macro.wires;
    const [view, setView] = useState(views[macro.id] || null);
    const [picked, setPicked] = useState([]);
    const [line, setLine] = useState(null);             // zaznaczona linia
    const [grp, setGrp] = useState(null);               // zaznaczona grupa
    const [, redraw] = useState(0);
    const [moved, setMoved] = useState({});             // miejsca, których silnik jeszcze nie odesłał
    const [drag, setDrag] = useState(null);             // {kind: move | size | pan | box | wire, …}
    const [pop, setPop] = useState(null);               // lista klocków w miejscu upuszczenia linii
    const [palette, setPalette] = useState(wide);
    const [help, setHelp] = useState(null);
    const [folding, setFolding] = useState(false);
    const [opened, setOpened] = useState([]);
    const [targets, setTargets] = useState({});
    const [quiet, setQuiet] = useState(false);          // linie danych tylko przy zaznaczonym
    const [recording, setRecording] = useState(null);
    const [sure, setSure] = useState(false);
    const stage = useRef(null); const world = useRef(null); const svg = useRef(null); const live = useRef({}); const act = useRef({});

    const byName = Object.fromEntries(data.blocks.map((b) => [b.name, b]));
    const steps = {}; const parents = {}; const numbers = {}; let count = 0;
    each(macro.steps, (s, parent) => { steps[s.id] = s; parents[s.id] = parent && parent.id; numbers[s.id] = ++count; });
    const inside = (id) => { const out = []; each(steps[id] ? [steps[id]] : [], (s) => out.push(s.id)); return out; };
    const sel = picked.filter((id) => steps[id]);
    const groups = macro.groups || [];
    const packOf = {};              // klocek najwyżej w grupie -> grupa
    const hidden = {};              // klocek niewidoczny -> zamknięta grupa albo id zwiniętej ramki, która go chowa (ta najbardziej zewnętrzna)
    groups.forEach((g) => g.steps.forEach((id) => { packOf[id] = g; }));
    const hide = (list, by) => list.forEach((s) => { const now = by || (packOf[s.id] && packOf[s.id].closed ? packOf[s.id] : null); if (now) hidden[s.id] = now; hide(s.steps || [], now || (s.closed ? s.id : null)); });
    hide(macro.steps, null);
    const isFrame = (s) => FRAMES.includes(s.block) && !s.closed;
    const tops = (ids) => ids.filter((id) => { for (let p = parents[id]; p; p = parents[p]) if (ids.includes(p)) return false; return true; });
    const states = run ? run.steps : {};
    const running = !!run && run.status === 'running';
    const v = view || { x: 40, y: 80, z: 0.8 };
    const nameAt = (id) => { const s = steps[id]; const b = s && byName[s.block]; return s ? s.title || (s.face && s.face.name) || (b ? b.title : s.block) : '?'; };

    useEffect(() => { views[macro.id] = view; }, [view]);
    useEffect(() => { setMoved({}); }, [macro.updated]);
    const alone = sel.length === 1 ? sel[0] : null;
    useEffect(() => {
      let alive = true; setFolding(false);
      if (!alone) { setTargets({}); return undefined; }
      api.call('targets', { macro: macro.id, step: alone }).then((r) => alive && setTargets(r.targets), () => {});
      return () => { alive = false; };
    }, [alone, macro.updated]);

    const dragging = drag && drag.kind === 'move' ? new Set(drag.all) : null;
    const spot = (s) => {
      const at = { x: s.x || 0, y: s.y || 0, w: s.w || 620, h: s.h || 320, ...moved[s.id] };
      if (dragging && dragging.has(s.id)) return { ...at, x: at.x + drag.dx, y: at.y + drag.dy };
      if (drag && drag.kind === 'size' && drag.id === s.id) return { ...at, w: Math.max(380, at.w + drag.dx), h: Math.max(230, at.h + drag.dy) };
      return at;
    };
    const corner = (g) => { const all = g.steps.map((id) => spot(steps[id])); return { x: Math.min(...all.map((b) => b.x)), y: Math.min(...all.map((b) => b.y)) }; };
    const packBox = (g) => { const e = world.current && world.current.querySelector(`[data-group="${g.id}"]`); return { ...corner(g), w: WIDTH, h: e ? e.offsetHeight : 120 }; };
    /** Ramka wokół otwartej grupy. */
    const around = (g) => { const all = g.steps.map(boxOf); const x = Math.min(...all.map((b) => b.x)) - 26; const y = Math.min(...all.map((b) => b.y)) - 62; return { x, y, w: Math.max(...all.map((b) => b.x + b.w)) + 26 - x, h: Math.max(...all.map((b) => b.y + b.h)) + 24 - y }; };
    const boxOf = (id) => { if (hidden[id]) return typeof hidden[id] === 'string' ? boxOf(hidden[id]) : packBox(hidden[id]); const at = spot(steps[id]); if (isFrame(steps[id])) return at; const e = world.current && world.current.querySelector(`[data-node="${id}"]`); return { ...at, w: e ? e.offsetWidth : WIDTH, h: e ? e.offsetHeight : 120 }; };
    /** Najgłębsza ramka pod tym punktem. */
    const frameAt = (x, y, without = []) => {
      let found = null;
      each(macro.steps, (s) => { if (isFrame(s) && !hidden[s.id] && !without.includes(s.id)) { const b = spot(s); if (x > b.x && x < b.x + b.w && y > b.y && y < b.y + b.h) found = s.id; } });
      return found;
    };
    const toWorld = (e) => { const r = stage.current.getBoundingClientRect(); return [(e.clientX - r.left - v.x) / v.z, (e.clientY - r.top - v.y) / v.z]; };
    const zoom = (by, cx, cy) => setView((old) => { const o = old || v; const z = Math.min(2, Math.max(0.15, o.z * by)); return { z, x: cx - (cx - o.x) * z / o.z, y: cy - (cy - o.y) * z / o.z }; });
    const fit = (start) => {
      const all = Object.keys(steps).map(boxOf); const r = stage.current.getBoundingClientRect();
      if (!all.length || !r.width) return;
      const left = Math.min(...all.map((b) => b.x)); const top = Math.min(...all.map((b) => b.y)); const w = Math.max(...all.map((b) => b.x + b.w)) - left; const height = Math.max(...all.map((b) => b.y + b.h)) - top;
      const z = Math.min(1, Math.max(start === true ? 0.6 : 0.15, Math.min((r.width - 60) / w, (r.height - 150) / height)));
      setView({ z, x: (start === true ? 40 : Math.max(30, (r.width - w * z) / 2)) - left * z, y: 76 + Math.max(0, (r.height - 150 - height * z) / 2) - top * z });
    };
    const reveal = (id) => { const b = boxOf(id); const r = stage.current.getBoundingClientRect(); const x = b.x * v.z + v.x; const y = b.y * v.z + v.y; if (x < 0 || y < 60 || x + b.w * v.z > r.width || y + 60 > r.height) setView({ ...v, x: r.width / 2 - (b.x + b.w / 2) * v.z, y: r.height / 2 - (b.y + Math.min(b.h, 200) / 2) * v.z }); };
    useLayoutEffect(() => { if (!view) fit(true); }, []);
    const stuck = run && ['failed', 'waiting'].includes(run.status) && run.step ? Object.keys(numbers).find((id) => numbers[id] === run.step) : null;
    useEffect(() => { if (stuck) { setPicked([stuck]); setLine(null); setHelp(null); reveal(stuck); } }, [stuck, run && run.status]);
    useEffect(() => {
      const wheel = (e) => { if (e.target.closest('.rpg-pop, .rpg-hist')) return; e.preventDefault(); const r = stage.current.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015)), e.clientX - r.left, e.clientY - r.top); };
      stage.current.addEventListener('wheel', wheel, { passive: false });
      return () => stage.current && stage.current.removeEventListener('wheel', wheel);
    }, []);

    // --- linie: końce mierzymy na gotowych kropkach ---
    const curve = ([x1, y1], [x2, y2]) => {
      if (x2 > x1 - 40) { const dx = Math.max(30, Math.min(160, (x2 - x1) / 2)); return `M${x1} ${y1}C${x1 + dx} ${y1} ${x2 - dx} ${y2} ${x2} ${y2}`; }
      // linia wstecz omija klocki: schodzi pasem między wierszami, żeby nie udawała połączenia z tym, co mija
      const lane = y2 - y1 > 90 || y1 - y2 > 260 ? (y1 + y2) / 2 : Math.max(y1, y2) + 190; const mid = (x1 + x2) / 2;
      return `M${x1} ${y1}C${x1 + 70} ${y1} ${x1 + 70} ${lane} ${x1} ${lane}L${mid} ${lane}L${x2} ${lane}C${x2 - 70} ${lane} ${x2 - 70} ${y2} ${x2} ${y2}`;
    };
    const lines = () => {
      if (!svg.current || !world.current) return;
      const o = world.current.getBoundingClientRect(); const at = {};
      world.current.querySelectorAll('[data-port]').forEach((e) => { const r = e.getBoundingClientRect(); at[e.dataset.port] = [(r.left + r.width / 2 - o.left) / v.z, (r.top + r.height / 2 - o.top) / v.z]; });
      svg.current.querySelectorAll('[data-from]').forEach((g) => {
        const a = g.dataset.from === 'mouse' ? drag && drag.to : at[g.dataset.from]; const b = g.dataset.to === 'mouse' ? drag && drag.to : at[g.dataset.to];
        for (const p of g.children) p.setAttribute('d', a && b ? curve(a, b) : '');
      });
    };
    useLayoutEffect(lines);
    useLayoutEffect(() => { if (groups.length || Object.keys(hidden).length) redraw((n) => n + 1); }, [macro.updated]);        // wysokość klocków znamy dopiero po narysowaniu

    // --- zmiany ---
    const place = (places, then) => {
      setMoved((old) => ({ ...old, ...Object.fromEntries(places.map((p) => [p.step, { ...old[p.step], ...Object.fromEntries(['x', 'y', 'w', 'h'].filter((k) => k in p).map((k) => [k, p[k]])) }])) }));
      return edit('place', { places }).then((ok) => { if (!ok) setMoved({}); else if (then) then(); });
    };
    const fresh = (r) => { if (!r) return []; const now = []; each(r.macro.steps, (s) => now.push(s)); return now.filter((s) => !live.current.known.includes(s.id)); };
    const chooseNew = (r) => { const list = fresh(r); if (list.length) { const ids = list.map((s) => s.id); setPicked(ids.filter((id) => !list.some((s) => (s.steps || []).some((q) => q.id === id)))); setLine(null); setHelp(null); } return r; };
    const add = (given, where) => send('add', { macro: macro.id, step: given, ...where }).then(chooseNew);
    const pickBlock = (given) => {
      if (alone && !['memory', 'result'].includes(steps[alone].block) && !byName[steps[alone].block].pure) return add(given, { after: alone });
      const r = stage.current.getBoundingClientRect(); const x = Math.round((r.width / 2 - v.x) / v.z - WIDTH / 2); const y = Math.round((r.height / 2 - v.y) / v.z - 60);
      return add({ ...given, x, y }, { inside: frameAt(x + WIDTH / 2, y + 60) || undefined });
    };
    const drop = (e) => { const raw = e.dataTransfer.getData('text/rpg'); if (!raw) return; e.preventDefault(); const [x, y] = toWorld(e); add({ ...JSON.parse(raw), x: Math.round(x - 60), y: Math.round(y - 20) }, { inside: frameAt(x, y) || undefined }); };
    const removeNow = () => {
      if (line) { edit('unlink', { wire: line }); setLine(null); return; }
      const ids = sel.filter((id) => steps[id].block !== 'input');
      if (ids.length) edit('remove', { step: ids }).then((ok) => { if (ok) { setPicked([]); stage.current.focus({ preventScroll: true }); } });
    };
    const duplicate = () => { if (sel.length) send('duplicate', { macro: macro.id, steps: sel }).then(chooseNew); };
    const fold = (name) => send('fold', { macro: macro.id, steps: sel, name }).then((r) => { const made = fresh(r).find((s) => s.block === 'macro'); if (made) { act.current.select(made.id); setFolding(false); } });
    live.current = { known: Object.keys(steps) };
    const pickGroup = (g) => { setGrp(g && g.id); setPicked(g ? g.steps : []); setLine(null); setHelp(null); };
    const toggle = (g) => { setMoved({}); edit('group', { group: g.id, closed: !g.closed }).then((ok) => ok && pickGroup(g)); };
    const collapse = (id, closed) => { setMoved({}); edit('collapse', { step: id, closed }).then((ok) => ok && act.current.select(id)); };
    const makeGroup = () => { const ids = tops(sel); if (!ids.length) return; const had = groups.map((g) => g.id); send('group', { macro: macro.id, steps: ids, name: ids.length > 1 ? `${nameAt(ids[0])} … ${nameAt(ids[ids.length - 1])}` : nameAt(ids[0]), closed: true }).then((r) => { const made = r && (r.macro.groups || []).find((g) => !had.includes(g.id)); if (made) pickGroup(made); }); };
    const newVariable = async (sid) => {
      const name = free('zmienna', [...macro.memory, ...macro.params].map((v) => v.name));
      const shown = steps[sid].args.show;
      if (await edit('memory', { variables: [...macro.memory, { name, type: 'text' }] }) && !empty(shown)) await edit('change', { step: sid, args: { show: [...shown, name] } });
      act.current.select(sid);
    };
    act.current = { toggle, collapse, newVariable, group: pickGroup, select: (id) => { setPicked([id]); setGrp(null); setLine(null); setHelp(null); }, help: setHelp, open: (name) => setOpened((old) => (old.includes(name) ? old.filter((n) => n !== name) : [...old, name])) };

    // --- mysz na płótnie ---
    const down = (e) => {
      if (e.target.closest('.rpg-tools, .rpg-zoom, .rpg-pop')) return;
      setPop(null);
      if (e.button > 1) return;
      const under = document.elementsFromPoint(e.clientX, e.clientY);
      const dot = under.map((x) => x.closest('[data-port]')).find((x) => x && stage.current.contains(x));
      const start = { px: e.clientX, py: e.clientY, dx: 0, dy: 0 };
      const hold = (next) => { stage.current.setPointerCapture(e.pointerId); stage.current.focus({ preventScroll: true }); setDrag({ ...start, ...next }); };
      if (dot && !e.button) {
        const [sid, side, id] = dot.dataset.port.split('|');
        const port = macro.ports[sid].find((p) => p.side === side && p.id === id);
        e.preventDefault(); hold({ kind: 'wire', sid, side, id, type: port.type, to: toWorld(e), can: null });
        api.call('targets', { macro: macro.id, step: sid, port: id }).then((r) => setDrag((d) => (d && d.kind === 'wire' && d.sid === sid ? { ...d, can: (r.targets[`${side}:${id}`] || []).map(([s, p]) => key(s, side === 'in' ? 'out' : 'in', p)), blocks: r.targets.blocks } : d)), () => {});
        return;
      }
      if (e.target.closest('button, input, select, textarea')) return;
      const grip = e.target.closest('[data-grip]');
      if (grip) { hold({ kind: 'size', id: grip.dataset.grip }); return; }
      const wire = e.target.closest('[data-wire]');
      if (wire) { setLine(wire.dataset.wire); setPicked([]); setHelp(null); stage.current.focus({ preventScroll: true }); return; }
      const pack = e.target.closest('[data-group]');
      if (pack && !e.button) {
        const g = groups.find((x) => x.id === pack.dataset.group);
        if (e.shiftKey) { setGrp(null); setPicked([...new Set([...sel, ...g.steps])]); return; }
        const more = g.steps.every((id) => sel.includes(id)) && sel.length > g.steps.length ? sel : g.steps;
        if (more === sel) { setLine(null); setHelp(null); } else pickGroup(g);
        hold({ kind: 'move', group: g.id, ids: tops(more), all: [...new Set(more.flatMap(inside))] });
        return;
      }
      const node = e.target.closest('[data-node]');
      if (node && !e.button && (node.classList.contains('rpg-node') || e.target.closest('[data-head]'))) {
        const id = node.dataset.node;
        const next = e.shiftKey ? (sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]) : sel.includes(id) ? sel : [id];
        setPicked(next); setGrp(null); setLine(null); setHelp(null);
        if (!e.shiftKey) hold({ kind: 'move', id, ids: tops(next), all: [...new Set(next.flatMap(inside))] });
        return;
      }
      e.preventDefault();
      hold(e.shiftKey && !e.button ? { kind: 'box', from: toWorld(e), to: toWorld(e) } : { kind: 'pan', view: v });
    };
    const move = (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.px; const dy = e.clientY - drag.py;
      if (drag.kind === 'pan') { setView({ ...drag.view, x: drag.view.x + dx, y: drag.view.y + dy }); if (Math.abs(dx) + Math.abs(dy) > 3) drag.far = true; }
      else if (drag.kind === 'wire' || drag.kind === 'box') setDrag({ ...drag, to: toWorld(e) });
      else { const far = drag.far || Math.abs(dx) + Math.abs(dy) > 3; const next = { ...drag, far, dx: far ? dx / v.z : 0, dy: far ? dy / v.z : 0 }; if (drag.kind === 'move') { const [x, y] = toWorld(e); next.over = frameAt(x, y, drag.all); } setDrag(next); }
    };
    const up = (e) => {
      if (!drag) return;
      const d = drag; setDrag(null);
      if (d.kind === 'pan' && !d.far) { setPicked([]); setLine(null); setHelp(null); }
      else if (d.kind === 'size' && d.far) { const b = spot(steps[d.id]); place([{ step: d.id, w: Math.round(b.w), h: Math.round(b.h) }]); }
      else if (d.kind === 'move' && !d.far) { if (d.group) pickGroup(groups.find((g) => g.id === d.group)); else setPicked((old) => (old.length > 1 ? [d.id] : old)); }
      else if (d.kind === 'move') {
        const [px, py] = toWorld(e);
        const over = frameAt(px, py, d.all);
        // klocek upuszczony na otwartą grupę wchodzi do niej
        const into = !d.group && groups.find((g) => { if (g.closed || d.ids.some((id) => g.steps.includes(id)) || (parents[g.steps[0]] || null) !== over) return false; const b = around(g); return px > b.x && px < b.x + b.w && py > b.y && py < b.y + b.h; });
        const joining = d.ids.filter((id) => !packOf[id]);
        place(d.all.map((id) => { const b = spot(steps[id]); return { step: id, x: Math.round(b.x), y: Math.round(b.y), ...(d.ids.includes(id) && !['input', 'start', 'allow_ahead'].includes(steps[id].block) ? { inside: over || '' } : {}) }; }), into && joining.length ? () => edit('group', { group: into.id, add: joining }) : undefined);
      } else if (d.kind === 'box') {
        const [x1, x2] = [d.from[0], d.to[0]].sort((a, b) => a - b); const [y1, y2] = [d.from[1], d.to[1]].sort((a, b) => a - b);
        const hit = Object.keys(steps).filter((id) => { const b = boxOf(id); return isFrame(steps[id]) ? b.x >= x1 && b.x + b.w <= x2 && b.y >= y1 && b.y + b.h <= y2 : b.x < x2 && b.x + b.w > x1 && b.y < y2 && b.y + b.h > y1; });
        setPicked([...new Set([...sel, ...tops(hit)])]); setLine(null); setHelp(null);
      } else if (d.kind === 'wire') {
        const target = document.elementsFromPoint(e.clientX, e.clientY).map((x) => x.closest('[data-port]')).find((x) => x && stage.current.contains(x));
        const from = [d.sid, d.id];
        if (target) {
          const [sid, side, id] = target.dataset.port.split('|');
          if (sid === d.sid && id === d.id) { const mine = wires.find((w) => (d.side === 'in' ? w.to : w.from).join() === from.join()); if (mine) { setLine(mine.id); setPicked([]); } else act.current.select(d.sid); return; }
          if (side === d.side) return;
          edit('link', d.side === 'out' ? { start: from, end: [sid, id] } : { start: [sid, id], end: from });
        } else if (Math.abs(e.clientX - d.px) + Math.abs(e.clientY - d.py) > 20 && d.blocks) {
          const r = stage.current.getBoundingClientRect(); const [x, y] = toWorld(e);
          setPop({ left: Math.max(8, Math.min(e.clientX - r.left, r.width - 262)), top: Math.max(8, Math.min(e.clientY - r.top, r.height - 330)), x, y, link: [d.sid, d.id, d.side], only: d.blocks });
        }
      }
    };
    const fromPop = (given) => {
      const x = Math.round(pop.link[2] === 'out' ? pop.x : pop.x - WIDTH); const y = Math.round(pop.y - 20);
      const p = macro.ports[pop.link[0]].find((q) => q.id === pop.link[1] && q.side === pop.link[2]);
      // linia kolejności nie przechodzi przez brzeg ramki, więc nowy klocek trafia tam, gdzie jej początek
      const home = p.type ? frameAt(x, y) : p.inner ? pop.link[0] : parents[pop.link[0]];
      setPop(null); add({ ...given, x, y }, { inside: home || undefined, link: pop.link });
    };
    const keys = (e) => {
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) { if (e.key === 'Escape' && pop) { e.preventDefault(); setPop(null); } return; }
      const mod = e.ctrlKey || e.metaKey; const k = e.key.toLowerCase();
      if (e.key === 'Delete' || e.key === 'Backspace') removeNow();
      else if (mod && k === 'z') edit('undo', {});
      else if (mod && k === 'd') duplicate();
      else if (mod && k === 'g') makeGroup();
      else if (mod && k === 'a') setPicked(tops(Object.keys(steps)));
      else if (e.key === 'Escape' && (pop || drag)) { setPop(null); setDrag(null); } else if (/^arrow/.test(k) && sel.length) {
        const d = { arrowleft: [-20, 0], arrowright: [20, 0], arrowup: [0, -20], arrowdown: [0, 20] }[k];
        place([...new Set(sel.flatMap(inside))].map((id) => { const b = spot(steps[id]); return { step: id, x: Math.round(b.x + d[0]), y: Math.round(b.y + d[1]) }; }));
      } else return;
      e.preventDefault();
    };

    // --- rysowanie ---
    const wired = new Set(wires.flatMap((w) => [key(w.from[0], 'out', w.from[1]), key(w.to[0], 'in', w.to[1])]));
    const wiredOf = (id) => [...wired].filter((k) => k.startsWith(id + '|')).join();
    const cache = useRef({}).current;       // te same obiekty między odświeżeniami, żeby nie rysować klocków bez zmian
    const same = (name, value) => { const text = JSON.stringify(value); if (!cache[name] || cache[name].text !== text) cache[name] = { text, value }; return cache[name].value; };
    const setOf = (id) => { const text = wiredOf(id); const name = 'w' + id; if (!cache[name] || cache[name].text !== text) cache[name] = { text, value: new Set(text ? text.split(',') : []) }; return cache[name].value; };
    /** Zwinięta ramka: dane, które przechodzą przez jej brzeg, i klocek ze środka, który stoi albo czeka. */
    const throughOf = (s) => {
      const ids = inside(s.id).filter((id) => id !== s.id); const mine = new Set(ids);
      const ends = new Set(wires.filter((w) => mine.has(w.from[0]) !== mine.has(w.to[0]) && ![w.from[0], w.to[0]].includes(s.id)).map((w) => (mine.has(w.from[0]) ? key(w.from[0], 'out', w.from[1]) : key(w.to[0], 'in', w.to[1]))));
      return { count: ids.length, dots: ids.flatMap((id) => (macro.ports[id] || []).filter((p) => ends.has(key(id, p.side, p.id))).map((port) => ({ sid: id, port, label: `${nameAt(id)}: ${port.label}` }))) };
    };
    const stateOf = (s) => {
      const id = s.closed && inside(s.id).find((x) => x !== s.id && states[x] && ['failed', 'waiting'].includes(states[x].state) && states[x].way !== 'error');
      return id ? { state: states[id].state, error: `${nameAt(id)}: ${states[id].error ? polish(states[id].error) : STATES[states[id].state][0]}` } : states[s.id] || null;
    };
    const node = (s) => { const at = spot(s); const memory = s.block === 'memory'; return h(Block, { key: s.id, step: same('s' + s.id, { ...s, steps: undefined, x: 0, y: 0 }), block: same('b' + s.block, byName[s.block] || null), ports: same('p' + s.id, macro.ports[s.id] || []), wired: setOf(s.id), n: numbers[s.id], state: same('t' + s.id, stateOf(s)), frame: same('f' + s.id, (run && run.frames[s.id]) || null),
      x: at.x, y: at.y, w: at.w, height: at.h, picked: sel.includes(s.id), target: !!drag && drag.over === s.id, through: s.closed ? same('h' + s.id, throughOf(s)) : null, remembers: Object.values(macro.remembers[s.id] || {}).join(', '), memory: memory ? same('memory', macro.memory) : null, values: memory ? same('values', (run && run.values) || {}) : null, history: memory ? same('history', macro.history) : null, opened: memory ? same('opened', opened) : null, seen: s.block === 'preview' ? same('v' + s.id, macro.seen[s.id] || []) : null, macro: macro.id, act }); };
    const frames = []; const nodes = [];
    each(macro.steps, (s) => { if (!hidden[s.id]) (isFrame(s) ? frames : nodes).push(s); });
    const shut = groups.filter((g) => hidden[g.steps[0]] === g); const spread = groups.filter((g) => !hidden[g.steps[0]]);
    const isPicked = (g) => g.steps.every((id) => sel.includes(id));
    const pack = (g) => {
      const ids = g.steps.flatMap(inside); const outside = (id) => hidden[id] !== g;
      const out = new Set(wires.filter((w) => outside(w.to[0]) !== outside(w.from[0])).map((w) => (outside(w.to[0]) ? key(w.from[0], 'out', w.from[1]) : key(w.to[0], 'in', w.to[1]))));
      const dots = ids.flatMap((id) => (macro.ports[id] || []).filter((p) => { const k = key(id, p.side, p.id); return out.has(k) || (g.steps.includes(id) && !p.type && !p.inner && p.id !== 'error' && !wired.has(k) && !(steps[id].block === 'on_error' && p.side === 'in')); }).map((port) => ({ sid: id, port, label: port.id === 'enter' ? nameAt(id) : port.id === 'ok' ? `${nameAt(id)}: dalej` : `${nameAt(id)}: ${port.label}` })));
      const of = (state) => ids.find((id) => states[id] && states[id].state === state && states[id].way !== 'error');
      const now = ['failed', 'waiting', 'running'].find(of); const at = now && of(now); const done = !now && ids.some((id) => states[id]);
      return h(Pack, { key: g.id, group: g, at: corner(g), dots, wired, state: now || (done ? 'done' : null), word: at && `${nameAt(at)}: ${states[at].error ? polish(states[at].error).slice(0, 120) : (STATES[now] || [''])[0]}`, picked: isPicked(g), act });
    };
    const ring = (g) => { const b = around(g); return h('div', { key: g.id, className: 'rpg-pack', style: { left: b.x, top: b.y, width: b.w, height: b.h } },
      h('div', { className: 'rpg-head', 'data-head': true, 'data-group': g.id }, h('b', null, g.name), h('button', { type: 'button', className: 'rpg-open', onClick: () => toggle(g) }, 'Zwiń'))); };
    const taken = macro.taken || []; const hot = running ? taken[taken.length - 1] : null;
    const near = (w) => sel.includes(w.from[0]) || sel.includes(w.to[0]) || line === w.id;
    const path = (w) => h('g', { key: w.id, 'data-wire': w.id, 'data-from': key(w.from[0], 'out', w.from[1]), 'data-to': key(w.to[0], 'in', w.to[1]), style: w.type ? tint(w.type) : undefined,
      className: [w.type ? 'd' : 'o', w.from[1] === 'error' && 'bad', line === w.id ? 'sel' : hot === w.id ? 'hot' : taken.includes(w.id) && 'was'].filter(Boolean).join(' ') }, h('path', { className: 'hit' }), h('path', { className: 'w' }));
    const can = drag && drag.kind === 'wire' && drag.can;
    useLayoutEffect(() => {
      world.current.querySelectorAll('.rpg-port.can, .rpg-port.src').forEach((e) => e.classList.remove('can', 'src'));
      if (drag && drag.kind === 'wire') world.current.querySelectorAll('[data-port]').forEach((e) => { if (e.dataset.port === key(drag.sid, drag.side, drag.id)) e.classList.add('src'); else if (can && can.includes(e.dataset.port)) e.classList.add('can'); });
    });

    // --- panel ---
    const hints = (id) => {
      const of = (name, x) => ({ name, kind: (x && x.kind) || 'any', outputs: (x && x.fields) || [] });
      const all = Object.entries(macro.names).map(([name, x]) => of(name, x)); const around = [];
      for (let p = parents[id]; p; p = parents[p]) around.push(steps[p].block);
      if (around.includes('each')) all.push(of('item'));
      if (around.length) all.push({ name: 'i', kind: 'number', outputs: [] });
      return all;
    };
    const macros = data.macros.filter((x) => x.id !== macro.id);
    const palettable = data.blocks.filter((b) => (b.name !== 'start' || !macro.start) && (b.name !== 'allow_ahead' || !macro.ahead));
    const shelf = data.shelf || [];
    const onShelf = help && shelf.find((x) => 'shelf:' + x.id === help);
    const ctx = { macro, wires, edit, send, autostart: data.autostart, shelf, numbers, parents, nameAt, targets, states, macros, hints, best: data.best, open, remove: removeNow, duplicate, fold: () => setFolding(true), pack: alone && packOf[alone], pickGroup,
      catches: (id) => { const homes = [null]; for (let p = parents[id]; p; p = parents[p]) homes.push(p); return Object.values(steps).some((s) => s.block === 'on_error' && (s.args.which || 'all') === 'all' && homes.includes(parents[s.id] || null)); } };
    const group = grp && groups.find((g) => g.id === grp);
    const chosenLine = line && wires.find((w) => w.id === line);
    const tail = () => {        // nagrane kroki dołączają się na końcu głównej drogi
      let at = (macro.steps.find((s) => s.block === 'input') || {}).id;
      for (let n = 0; at && n < count; n++) { const ways = (macro.ports[at] || []).filter((p) => p.side === 'out' && !p.type && !p.inner && p.id !== 'error'); const way = ways.find((p) => p.id === 'all') || ways[0]; const w = way && wires.find((q) => q.from[0] === at && q.from[1] === way.id); if (!w || w.to[1] !== 'enter') break; at = w.to[0]; }
      return at;
    };
    const recordAt = () => { const id = alone && !['memory', 'result', 'start', 'allow_ahead'].includes(steps[alone].block) ? alone : tail(); return id ? { after: id } : {}; };
    const goLive = (p) => edit('live', { on: true, back: document.title, ...p });
    const whereIs = (p) => (p.after ? `Nowe klocki trafią za ${numbers[p.after] || '…'}. ${steps[p.after] ? nameAt(p.after) : ''}.` : p.inside ? `Nowe klocki trafią do ramki ${numbers[p.inside] || ''}.` : '');
    const panel = onShelf ? h(ShelfCard, { key: onShelf.id, item: onShelf, block: byName[onShelf.block], onPick: () => pickBlock(shelfStep(onShelf)), onClose: () => setHelp(null) })
      : help && byName[help] ? h(React.Fragment, null, h('div', { className: 'rpw-row' }, h(BlockIcon, { block: byName[help] }), h('h2', { className: 'rpw-grow' }, byName[help].title), h(Btn, { onClick: () => setHelp(null) }, 'Zamknij')), h(Help, { block: byName[help], open: true }))
      : folding && sel.length ? h(Fold, { count: sel.length, onFold: fold, onClose: () => setFolding(false) })
        : chosenLine ? h(React.Fragment, null, h('h2', null, chosenLine.type ? 'Linia danych' : 'Linia kolejności'), h('p', null, `Z: ${numbers[chosenLine.from[0]]}. ${nameAt(chosenLine.from[0])}`), h('p', null, `Do: ${numbers[chosenLine.to[0]]}. ${nameAt(chosenLine.to[0])}`), chosenLine.type && h('p', { className: 'rpw-soft' }, `Rodzaj: ${typeName(chosenLine.type)}`), h(Btn, { danger: true, onClick: removeNow }, 'Usuń linię'))
          : group && isPicked(group) && sel.length === group.steps.length ? h(GroupPanel, { group, macro, numbers, nameAt, edit, act, pickGroup, fold: () => setFolding(true), duplicate, remove: removeNow })
          : alone ? h(BlockPanel, { key: alone, ctx, step: steps[alone], block: byName[steps[alone].block] })
            : sel.length ? h('div', { className: 'rpw-box' }, h('strong', { role: 'status' }, `Zaznaczone klocki: ${sel.length}`), h(Btn, { main: true, onClick: makeGroup }, 'Zwiń w grupę'), h('p', { className: 'rpw-soft' }, 'Schowa je tutaj pod jednym nagłówkiem, tylko dla czytelności.'), h(Btn, { onClick: () => setFolding(true) }, 'Zrób z nich osobne makro'), h('p', { className: 'rpw-soft' }, 'Wstawisz je potem też gdzie indziej.'), h(Btn, { onClick: duplicate }, 'Powiel'), h(Btn, { danger: true, onClick: removeNow }, 'Usuń'))
              : h(React.Fragment, null,
                h('div', null, h(Draft, { className: 'rpw-plain rpw-name', 'aria-label': 'Nazwa makra', value: macro.name, onSave: (t) => edit('edit', { name: t }) }),
                  h(Draft, { className: 'rpw-plain rpw-soft', 'aria-label': 'Opis makra', multiline: true, value: macro.desc, onSave: (t) => edit('edit', { desc: t }), placeholder: 'Dopisz jedno zdanie, po którym rozpoznasz to makro.' })),
                h(Params, { macro, edit }),
                h(Outside, { macro, edit, send, autostart: data.autostart }), h(Ahead, { macro, edit }),
                run && run.log.length > 0 && h('div', { className: 'rpg-sep' }, h('h3', null, 'Dziennik'), h('div', { className: 'rpw-out' }, run.log.map((l) => shorted(l.text)).join('\n'))),
                macro.result && h('div', { className: 'rpg-sep' }, h('h3', null, 'Wynik makra'), h('div', { className: 'rpw-out' }, Object.entries(macro.result).map(([k, x]) => `${k}: ${show(x)}`).join('\n'))),
                h('div', { className: 'rpg-sep rpw-soft' }, h('p', null, 'Przeciągnij linię z kropki na kropkę. Upuszczona w pustym miejscu pokaże pasujące klocki.'), h('p', null, 'Shift i przeciąganie zaznacza wiele klocków, Delete usuwa, Ctrl+D powiela, Ctrl+G zwija w grupę, Ctrl+Z cofa. Kółko myszy przybliża.')),
                h('details', { className: 'rpg-sep' }, h('summary', null, 'Co widzi model'), h('pre', { className: 'rpw-out rpw-model' }, data.text)),
                h('div', { className: 'rpw-row' }, sure ? h(React.Fragment, null, h('span', null, 'Usunąć całe makro?'), h(Btn, { danger: true, onClick: remove }, 'Usuń'), h(Btn, { onClick: () => setSure(false) }, 'Zostaw')) : h(Btn, { danger: true, onClick: () => setSure(true) }, 'Usuń makro')));
    const canRecord = byName.window && !recording && !macro.live && !running;
    const box = drag && drag.kind === 'box' && { left: Math.min(drag.from[0], drag.to[0]) * v.z + v.x, top: Math.min(drag.from[1], drag.to[1]) * v.z + v.y, width: Math.abs(drag.from[0] - drag.to[0]) * v.z, height: Math.abs(drag.from[1] - drag.to[1]) * v.z };
    const center = () => { const r = stage.current.getBoundingClientRect(); return [r.width / 2, r.height / 2]; };
    return h('div', { className: ['rpg', palette && 'has-palette', wide && recording && 'is-looking', !wide && 'is-narrow'].filter(Boolean).join(' ') }, h('style', null, CSS),
      palette && h('div', { className: 'rpg-side is-left', role: 'region', 'aria-label': 'Klocki' }, h(Palette, { blocks: palettable, macros, shelf, onPick: (g) => { pickBlock(g); if (!wide) setPalette(false); }, onHelp: setHelp })),
      h('div', { ref: stage, className: ['rpg-stage', drag && drag.kind === 'pan' && 'is-pan', drag && drag.kind === 'wire' && 'is-wiring'].filter(Boolean).join(' '), tabIndex: 0, role: 'application', 'aria-label': 'Graf makra', onPointerDown: down, onMouseDown: (e) => { if (!e.target.closest('button, input, select, textarea, .rpg-pop')) e.preventDefault(); }, onPointerMove: move, onPointerUp: up, onPointerCancel: () => setDrag(null), onKeyDown: keys, onDragOver: (e) => { if (e.dataTransfer.types.includes('text/rpg')) e.preventDefault(); }, onDrop: drop,
        style: { backgroundPosition: `${v.x}px ${v.y}px` } },
      h('div', { ref: world, className: 'rpg-world', style: { transform: `translate(${v.x}px, ${v.y}px) scale(${v.z})` } }, spread.filter((g) => !parents[g.steps[0]]).map(ring), frames.map(node), spread.filter((g) => parents[g.steps[0]]).map(ring),
        h('svg', { ref: svg, className: 'rpg-wires', 'aria-hidden': true }, wires.filter((w) => !w.type || !quiet || near(w)).map(path),
          drag && drag.kind === 'wire' && h('g', { className: drag.type ? 'd' : 'o', style: drag.type ? tint(drag.type) : undefined, 'data-from': drag.side === 'out' ? key(drag.sid, 'out', drag.id) : 'mouse', 'data-to': drag.side === 'out' ? 'mouse' : key(drag.sid, 'in', drag.id) }, h('path', { className: 'w' }))),
        nodes.map(node), shut.map(pack)),
      box && h('div', { className: 'rpg-box', style: box }),
      h('div', { className: 'rpg-tools' }, h(Btn, { onClick: back }, h(Icon, { d: 'M10 3L5 8l5 5' }), backTo || 'Biblioteka'), h(Btn, { 'aria-pressed': palette, onClick: () => setPalette(!palette) }, palette ? 'Ukryj klocki' : 'Klocki'),
        h(Btn, { disabled: !macro.can_undo, onClick: () => edit('undo', {}) }, 'Cofnij'),
        canRecord && h(Btn, { onClick: () => setRecording(recordAt()) }, 'Nagrywaj')),
      h('div', { className: 'rpg-zoom' }, h(Btn, { onClick: () => setQuiet(!quiet) }, quiet ? 'Linie danych: przy zaznaczonym' : 'Linie danych: wszystkie'), h(Btn, { square: true, 'aria-label': 'Pomniejsz', onClick: () => zoom(0.8, ...center()) }, '−'), h(Btn, { square: true, 'aria-label': 'Powiększ', onClick: () => zoom(1.25, ...center()) }, '+'), h(Btn, { onClick: () => fit() }, 'Całość')),
      pop && h('div', { className: 'rpg-pop', style: { left: pop.left, top: pop.top }, role: 'dialog', 'aria-label': 'Dodaj klocek do linii' }, h(Palette, { blocks: data.blocks, only: pop.only, macros, shelf, onPick: fromPop, autoFocus: true }))),
      h('div', { className: 'rpg-side is-right', role: 'region', 'aria-label': 'Ustawienia i przebieg' },
        h(RunBar, { macro, edit, blocks: data.blocks, numbers, onStep: (id) => { act.current.select(id); reveal(id); } }),
        macro.live ? h(LiveRecorder, { live: macro.live, extension: data.extension, where: whereIs(macro.live.place || {}), onStop: () => { setRecording(null); edit('live', { on: false }); } })
          : recording && h(Recorder, { macro: macro.id, place: recording, whereIs, onClose: () => setRecording(null), onLive: goLive }),
        panel));
  };
}
/*
 * engine/web/window.js — okno z klockami.
 *
 * Jeden plik dla dwóch miejsc: strony w przeglądarce (index.html) i wtyczki
 * do DeepSeek Harness (dsh-plugin/build.py wkleja go do client.js). Dlatego
 * bez JSX i bez importów: React i `api` dostaje z zewnątrz.
 *
 * api.state(query, signal) -> stan, api.call(op, args) -> odpowiedź,
 * api.image({macro, step} | {shot} | {anchor}) -> Blob. Błąd to wyjątek z treścią dla człowieka.
 */
function createMacroWindow(React, api) {
  const h = React.createElement;
  const { useState, useEffect, useRef, useCallback } = React;

  const CSS = `
.rpw { --ink: var(--dsw-alias-label-primary); --soft: var(--dsw-alias-label-tertiary); --bg: var(--dsw-alias-bg-base);
  --card: var(--dsw-alias-bg-layer-1); --line: var(--dsw-alias-border-l3); --hover: var(--dsw-alias-interactive-bg-hover);
  --blue: var(--dsw-alias-state-business-primary); --red: var(--dsw-alias-state-error-primary); --green: var(--dsw-alias-state-success-primary);
  --amber: var(--dsw-alias-state-warn-label); --violet: var(--dsw-alias-state-done-primary);
  box-sizing: border-box; height: 100%; overflow: auto; background: var(--bg); color: var(--ink); font-size: 14px; line-height: 1.45; text-align: left; }
.rpw *, .rpw *::before { box-sizing: border-box; }
.rpw h2, .rpw p, .rpw pre { margin: 0; }
.rpw h2 { font-size: 16px; font-weight: 600; }
.rpw-soft { color: var(--soft); font-size: 13px; }
.rpw-cols { display: grid; grid-template-columns: 280px minmax(0, 1fr); min-height: 100%; }
.rpw-side { border-right: 1px solid var(--line); }
.rpw-pane { padding: 16px; display: flex; flex-direction: column; gap: 14px; min-width: 0; }
.rpw-cols > .rpw-main { width: 100%; max-width: 820px; margin: 0 auto; padding: 24px; }
.rpw-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.rpw-grow { flex: 1 1 0; min-width: 0; }
:where(.rpw) button { font: inherit; color: inherit; cursor: pointer; }
.rpw-btn { min-height: 36px; padding: 0 12px; border: 1px solid var(--line); border-radius: 9px; background: var(--card); font-weight: 500;
  display: inline-flex; align-items: center; justify-content: center; gap: 6px; }
.rpw-btn:hover:not(:disabled) { background: linear-gradient(var(--hover), var(--hover)), var(--card); }
.rpw button:disabled { opacity: .45; cursor: default; }
.rpw-main-btn, .rpw-main-btn:hover:not(:disabled) { background: var(--ink); color: var(--bg); border-color: var(--ink); }
.rpw-danger { color: var(--red); }
.rpw-square { width: 36px; padding: 0; }
.rpw :is(button, input, textarea, select):focus-visible { outline: 2px solid var(--blue); outline-offset: 1px; }
:where(.rpw) :is(input, textarea, select) { font: inherit; color: var(--ink); background: var(--card); border: 1px solid var(--line); border-radius: 9px;
  min-height: 36px; padding: 7px 10px; width: 100%; min-width: 0; }
.rpw textarea { resize: vertical; display: block; }
.rpw-codebox { display: flex; flex-direction: column; gap: 4px; min-width: 0; font-size: 13px; }
.rpw-codebox.is-big { position: fixed; inset: 4vh 5vw; z-index: 60; padding: 14px; gap: 10px; border: 1px solid var(--line); border-radius: 14px; background: var(--bg); box-shadow: 0 12px 60px #0006; }
.rpw-codebox.is-big textarea { flex: 1; resize: none; }
.rpw textarea.rpw-code { font: 13px/1.5 ui-monospace, 'JetBrains Mono', Consolas, monospace; white-space: pre; overflow: auto; tab-size: 4; }
.rpw .rpw-plain { resize: none; border-color: transparent; background: transparent; padding: 2px 6px; margin: 0 -6px; width: calc(100% + 12px); min-height: 0; }
.rpw .rpw-plain:hover { border-color: var(--line); }
.rpw .rpw-name { font-size: 19px; font-weight: 600; }
.rpw label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--soft); min-width: 0; }
.rpw-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr)); gap: 10px; align-items: start; }
.rpw-item { width: 100%; text-align: left; padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--card); display: flex; flex-direction: column; gap: 3px; }
.rpw-item[aria-current=true] { border-color: var(--ink); }
.rpw-bar { position: sticky; top: 0; z-index: 2; padding: 10px 0; background: var(--bg); }
.rpw-status { border-radius: 11px; padding: 10px 12px; display: flex; flex-direction: column; gap: 10px; background: var(--hover); overflow-wrap: anywhere; }
.rpw-running { background: color-mix(in srgb, var(--blue) 14%, var(--bg)); }
.rpw-failed { background: color-mix(in srgb, var(--red) 13%, var(--bg)); }
.rpw-waiting, .rpw-stopped { background: color-mix(in srgb, var(--amber) 15%, var(--bg)); }
.rpw-done { background: color-mix(in srgb, var(--green) 14%, var(--bg)); }
.rpw-list { display: flex; flex-direction: column; gap: 7px; }
.rpw-inner { margin-left: 13px; padding-left: 13px; border-left: 2px solid color-mix(in srgb, var(--violet) 35%, transparent); }
.rpw-step { border: 1px solid var(--line); border-radius: 11px; background: var(--card); }
.rpw-step.is-open { border-color: var(--ink); }
.rpw-step.is-running { border-color: var(--blue); background: color-mix(in srgb, var(--blue) 8%, var(--card)); }
.rpw-step.is-failed { border-color: var(--red); }
.rpw-step.is-waiting { border-color: var(--amber); }
.rpw-step.is-over { box-shadow: 0 -3px 0 var(--blue); }
.rpw-step.is-under { box-shadow: 0 3px 0 var(--blue); }
.rpw-step.is-picked { border-color: var(--blue); background: color-mix(in srgb, var(--blue) 10%, var(--card)); }
.rpw-line { display: flex; align-items: stretch; }
.rpw .rpw-pick { flex: none; display: flex; flex-direction: row; align-items: center; gap: 8px; padding: 0 2px 0 12px; cursor: grab; user-select: none; }
.rpw-pick input { width: 16px; height: 16px; margin: 0; accent-color: var(--blue); cursor: pointer; }
.rpw-picked { position: sticky; top: 8px; z-index: 2; display: flex; flex-direction: column; gap: 8px; padding: 8px 12px; border: 1px solid var(--blue); border-radius: 11px; background: var(--card); }
.rpw-head { flex: 1; min-width: 0; min-height: 48px; border: 0; background: none; text-align: left; padding: 6px 12px 6px 6px; display: flex; align-items: center; gap: 10px; }
.rpw-no { flex: none; width: 20px; color: var(--soft); font-size: 13px; font-variant-numeric: tabular-nums; }
.rpw-icon { flex: none; width: 28px; height: 28px; border-radius: 8px; display: inline-flex; align-items: center; justify-content: center;
  color: var(--tone); background: color-mix(in srgb, var(--tone) 14%, transparent); }
.rpw-text { flex: 1 1 0; min-width: 0; }
.rpw-text > span { display: block; overflow-wrap: anywhere; }
.rpw-title { font-weight: 500; }
.rpw-state { flex: none; font-size: 13px; font-weight: 500; }
.rpw-edit { padding: 12px; border-top: 1px solid var(--line); display: flex; flex-direction: column; gap: 12px; }
.rpw-out { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 180px; overflow: auto; padding: 9px 11px; border-radius: 9px; background: var(--hover);
  font-family: ui-monospace, monospace; font-size: 12.5px; }
.rpw-model { max-height: none; line-height: 1.6; }
.rpw-mark { padding: 0 12px 10px; }
.rpw-mark > span { flex: 1 1 auto; color: var(--violet); font-size: 13px; font-weight: 500; }
.rpw-add { align-self: flex-start; border-style: dashed; color: var(--soft); min-height: 32px; font-size: 13px; }
.rpw-add.is-over { border-color: var(--blue); color: var(--blue); }
.rpw-box { border: 1px solid var(--line); border-radius: 11px; padding: 12px; display: flex; flex-direction: column; gap: 10px; background: var(--hover); }
.rpw-palette { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 7px; }
.rpw-palette .rpw-btn { justify-content: flex-start; padding: 6px 8px; min-height: 52px; line-height: 1.25; }
.rpw .rpw-check { flex-direction: row; align-items: center; gap: 8px; color: var(--ink); min-height: 36px; }
.rpw-check input { width: 17px; min-height: 17px; height: 17px; accent-color: var(--blue); }
.rpw-wide { grid-column: 1 / -1; }
.rpw-folders { max-height: 220px; overflow: auto; display: flex; flex-direction: column; }
.rpw-folders button { border: 0; background: none; text-align: left; padding: 7px 8px; border-radius: 7px; display: flex; gap: 8px; align-items: center; }
.rpw-folders button:hover { background: var(--hover); }
.rpw-plan { max-height: 260px; overflow: auto; margin-top: 6px; padding: 4px 10px; border-radius: 9px; background: var(--card); font-size: 13px; }
.rpw-plan > div { padding: 5px 0; display: flex; flex-direction: column; }
.rpw-chip { border: 1px solid var(--line); border-radius: 7px; background: var(--card); padding: 3px 8px; font-size: 13px; color: var(--ink); }
.rpw-chip:hover { border-color: var(--blue); }
.rpw-tabs { display: inline-flex; gap: 2px; padding: 3px; border-radius: 10px; background: var(--hover); }
.rpw-tabs button { border: 0; border-radius: 8px; padding: 5px 12px; background: none; }
.rpw-tabs button[aria-pressed=true] { background: var(--card); font-weight: 500; }
.rpw-alert { padding: 9px 12px; border-radius: 10px; background: color-mix(in srgb, var(--red) 13%, var(--bg)); overflow-wrap: anywhere; }
.rpw img { max-width: 100%; border-radius: 9px; border: 1px solid var(--line); display: block; }
.rpw-look { position: relative; display: block; width: 100%; padding: 0; border: 0; background: none; cursor: crosshair; }
.rpw-look[disabled] { cursor: progress; opacity: .55; }
.rpw .rpw-look img { width: 100%; border-radius: 6px; }
.rpw-big { position: fixed; inset: 0; z-index: 60; display: flex; flex-direction: column; gap: 10px; padding: 14px 18px; background: var(--bg); color: var(--ink); }
.rpw-big > .rpw-big-view { flex: 1; min-height: 0; overflow: auto; display: flex; }
.rpw .rpw-big .rpw-look { width: auto; flex: none; margin: auto; align-self: center; }
.rpw .rpw-big .rpw-look img { display: block; width: var(--w, auto); max-width: var(--mw, none); max-height: var(--mh, none); }
.rpw-look i { position: absolute; width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 50%; border: 2px solid var(--red); pointer-events: none; }
.rpw-frame { position: absolute; border: 2px solid var(--red); pointer-events: none; }
.rpw .rpw-anchor { max-height: 46px; max-width: 220px; width: auto; border-radius: 6px; }
.rpw-io { font-size: 13px; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 3px 10px; overflow-wrap: anywhere; }
.rpw-io dt { color: var(--soft); } .rpw-io dd { margin: 0; }
.rpw-field { display: contents; }
.rpw-warn { padding: 9px 12px; border-radius: 10px; background: color-mix(in srgb, var(--amber) 15%, var(--bg)); overflow-wrap: anywhere; }
.rpw-tool[aria-pressed=true] { border-color: var(--blue); color: var(--blue); }
.rpw summary { cursor: pointer; font-weight: 500; }
`;

  const ICONS = {
    python: 'M5 4L1 8l4 4M11 4l4 4-4 4M9 2L7 14',
    clipboard: 'M5 3H3v11h10V3h-2M5 2h6v3H5zM6 8h4M6 11h4',
    seen_before: 'M8 2a6 6 0 100 12A6 6 0 008 2zM5 8l2 2 4-4', mark_done: 'M2 8l4 4 8-8', edit_text: 'M2 3h8M6 3v8M9 12l5-5M9 7l5 5',
    preview: 'M1 8c3-6 11-6 14 0-3 6-11 6-14 0M8 6a2 2 0 100 4 2 2 0 000-4', sound: 'M2 6v4h3l4 3V3L5 6zM11 6c1 1 1 3 0 4M13 4c2 2 2 6 0 8',
    perceptron: 'M3 4h.01M3 8h.01M3 12h.01M4 4l6 4M4 8h6M4 12l6-4M10 8a2 2 0 104 0 2 2 0 00-4 0', teach: 'M1 6l7-3 7 3-7 3zM4 8v4c2 2 6 2 8 0V8',
    has_picture: 'M2 3h12v10H2zM2 11l4-4 3 3 2-2 3 3M10.5 6h.01', layout: 'M2 2h12v12H2zM2 6h12M6 6v8', teach_layout: 'M2 2h8v8H2zM2 5h8M5 5v5M12 9v6M9 12h6',
    start: 'M5 3l8 5-8 5z', allow_ahead: 'M8 2l5 2v4c0 3-2 5-5 6-3-1-5-3-5-6V4zM6 8l1.5 1.5L10.5 6.5',
    on_error: 'M8 2l6.5 12h-13zM8 6.5v3.5M8 12v.4', input: 'M2 8h8M7 5l3 3-3 3M10 2h4v12h-4', result: 'M6 2H2v12h4M6 8h8M11 5l3 3-3 3', memory: 'M3 4c0-3 10-3 10 0v8c0 3-10 3-10 0zM3 4c0 3 10 3 10 0M3 8c0 3 10 3 10 0', change: 'M3 13l1-4 6-6 3 3-6 6zM9 4l3 3',
    switch: 'M2 8h4M6 8l4-5h4M6 8h8M6 8l4 5h4', together: 'M2 8h3M5 3v10M5 3h9M5 8h9M5 13h9', macro: 'M8 2l6 3v6l-6 3-6-3V5zM2 5l6 3 6-3M8 8v6', compare: 'M3 6h10M3 10h10', calc: 'M8 3v10M3 8h10', compose: 'M3 3h10M8 3v10', from_list: 'M2 4h6M2 8h6M2 12h6M11 5l3 3-3 3',
    extension: 'M3 5h3a2 2 0 114 0h3v3a2 2 0 100 4v2H3z', my_exists: 'M3 5h3a2 2 0 114 0h3v3a2 2 0 100 4v2H3z', my_wait: 'M3 5h3a2 2 0 114 0h3v3a2 2 0 100 4v2H3z',
    browser: 'M8 2a6 6 0 100 12A6 6 0 008 2zM2 8h12M8 2c-4 4-4 8 0 12M8 2c4 4 4 8 0 12',
    repeat: 'M3 8a5 5 0 019-3l1 1M13 3v3h-3M13 8a5 5 0 01-9 3l-1-1M3 13v-3h3', each: 'M2 4h2M2 8h2M2 12h2M7 4h7M7 8h7M7 12h7',
    if: 'M8 2v4M8 6L3 10v4M8 6l5 4v4', break: 'M9 3h4v10H9M10 8H2M5 5L2 8l3 3', set: 'M4 2h8v12l-4-3-4 3z', log: 'M4 2h8v12H4zM6 5h4M6 8h4M6 11h2',
    wait: 'M8 4v4l3 2M8 2a6 6 0 100 12A6 6 0 008 2z', ask: 'M2 3h12v8H7l-3 3v-3H2zM6 7h4', files: 'M2 3h4l2 2h6v8H2z', screen: 'M4 2l8 6-4 .8L6 13z', window: 'M2 3h12v10H2zM2 6h12', note: 'M3 2h10v8l-3 4H3zM5.5 6h5M5.5 9h3', system: 'M2 3h12v10H2zM5 6l2 2-2 2M8.5 10H11', db: 'M3 4c0-2 10-2 10 0v8c0 2-10 2-10 0zM3 4c0 2 10 2 10 0M3 8c0 2 10 2 10 0', model: 'M8 2l1.6 4.4L14 8l-4.4 1.6L8 14l-1.6-4.4L2 8l4.4-1.6z', action: 'M3 2l4 11 2-4 4-2z',
  };
  const TONES = { logic: 'var(--violet)', wait: 'var(--soft)', ask: 'var(--amber)', action: 'var(--blue)', files: 'var(--green)', model: 'var(--amber)', db: 'var(--red)', system: 'var(--soft)', screen: 'var(--blue)' };
  const STATES = { running: ['działa', 'var(--blue)'], done: ['zrobione', 'var(--green)'], failed: ['błąd', 'var(--red)'],
    skipped: ['pominięty', 'var(--soft)'], waiting: ['czeka na odpowiedź', 'var(--amber)'], inside: ['w środku', 'var(--blue)'] };

  // Silnik pisze błędy po angielsku, bo czyta je też model. Najczęstsze tłumaczymy.
  const pythonError = (e) => e.replace(/^TypeError: the result is bytes;.*/s, 'wynik to bajty. Zamień je na tekst przez .decode() albo zapisz do pliku i oddaj ścieżkę.')
    .replace(/^TypeError: the result is (\w+), which other blocks.*/s, 'wynik to $1, a tego inne klocki nie przyjmą. Zamień go na tekst, liczbę, listę albo ścieżkę.')
    .replace(/^TypeError: the result is nested too deep.*/s, 'wynik jest zbyt głęboko zagnieżdżony albo zawiera sam siebie.');
  const ERRORS = [
    [/^another on_error block already catches.*/, () => 'Drugi klocek „Gdy błąd” w tym samym miejscu nic nie złapie. Zostaw jeden albo ustaw „tylko z podłączonych linii”.'],
    [/^only a block with code can be saved.*/, () => 'Na półkę trafiają tylko klocki z kodem.'],
    [/^there is no code to save yet/, () => 'Najpierw wpisz kod.'],
    [/^the shelf already has a block named '(.*)'/, (a) => `Na półce jest już klocek „${a}”. Wybierz inną nazwę.`],
    [/^a block on the shelf needs a name.*/, () => 'Klocek na półce potrzebuje nazwy, najwyżej 80 znaków.'],
    [/^this block is no longer on the shelf/, () => 'Tego klocka nie ma już na półce.'],
    [/^a group needs a name/, () => 'Grupa potrzebuje nazwy.'],
    [/^the perceptron needs at least 2 outputs/, () => 'Perceptron potrzebuje co najmniej dwóch wyjść.'],
    [/^the perceptron has no inputs/, () => 'Perceptron nie ma na co patrzeć. Dodaj mu wejście.'],
    [/^an output can't be named unsure/, () => 'Wyjście nie może nazywać się unsure, bo tak nazywa się „nie wiem”.'],
    [/^sure_from must be/, () => 'Próg pewności to liczba od 0 do 100.'],
    [/^the set of layouts needs a name/, () => 'Zestaw przykładów potrzebuje nazwy.'],
    [/^the layout needs a name/, () => 'Układ potrzebuje nazwy.'],
    [/^name at least one layout/, () => 'Podaj co najmniej jeden układ.'],
    [/^a layout can't be named unsure/, () => 'Układ nie może się nazywać „unsure”, bo to nazwa wyjścia „nie wiem”.'],
    [/^the layouts '(.*?)' have no examples yet.*/s, (a) => `Zestaw „${a}” nie ma jeszcze przykładów tych układów. Dodaj je w panelu klocka „Rozpoznaj układ”.`],
    [/^no block has looked at the layouts '(.*?)'.*/s, (a) => `Klocek „Rozpoznaj układ” nie patrzył jeszcze na zestaw „${a}” w tym uruchomieniu. Musi stać przed tym klockiem i mieć tę samą nazwę zestawu.`],
    [/^the file of the layouts '(.*?)' is damaged: (.*)/s, (a, b) => `Plik zestawu „${a}” jest uszkodzony: ${b}`],
    [/^smallest must be at least 40 pixels/, () => 'Najmniejszy obraz musi mieć co najmniej 40 pikseli.'],
    [/^the right answer is empty/, () => 'Brakuje dobrej odpowiedzi.'],
    [/^there is no training file '(.*?)'/s, (a) => (a ? `Nie ma pliku z przykładami: ${a}` : 'Wybierz plik CSV z przykładami.')],
    [/^the perceptron '(.*?)' is frozen, so/s, (a) => `Perceptron „${a}” jest zamrożony. Zmień mu „Uczenie” na czas nauki z pliku, a potem możesz go znowu zamrozić.`],
    [/^the training file is not a good CSV: (.*)/s, (a) => `Tego pliku nie da się odczytać jako CSV: ${a}`],
    [/^the training file is empty/, () => 'Plik z przykładami jest pusty.'],
    [/^the training file needs at least 2 columns/, () => 'Plik z przykładami musi mieć co najmniej dwie kolumny: wejście i dobrą odpowiedź. Kolumny oddziela przecinek, średnik albo tabulator.'],
    [/^the training file has no column '(.*?)'; it has: (.*)/s, (a, b) => `W pliku nie ma kolumny „${a}”. Są: ${b}.`],
    [/^no column of the training file is an input of the perceptron; columns: (.*); inputs: (.*)/s, (a, b) => `Żadna kolumna nie nazywa się tak jak wejście perceptronu. Kolumny: ${a}. Wejścia: ${b === 'none' ? 'brak, dodaj je w perceptronie' : b}.`],
    [/^the training file has answers that are not outputs of the perceptron: (.*)/s, (a) => `W pliku są odpowiedzi, których perceptron nie ma wśród wyjść: ${a}. Dodaj je do wyjść albo popraw plik.`],
    [/^the training file needs at least 10 examples and 2 different answers, it has (\d+) and (\d+)/, (a, b) => `Potrzeba co najmniej 10 przykładów i 2 różnych odpowiedzi. W pliku przykładów jest ${a}, a różnych odpowiedzi ${b}.`],
    [/^the training file has (\d+) examples, the most is (\d+)/, (a, b) => `W pliku jest ${a} przykładów, a może być najwyżej ${b}.`],
    [/^the network needs a name/, () => 'Sieć potrzebuje nazwy.'],
    [/^the perceptron '(.*?)' has not guessed/s, (a) => `Perceptron „${a}” nic jeszcze nie zgadywał od ostatniej nauki w tym uruchomieniu. Klocek „Naucz perceptron” musi stać za nim i mieć tę samą nazwę sieci.`],
    [/^the answer '(.*?)' is not one of the outputs: (.*)/s, (a, b) => `„${a}” nie jest żadnym z wyjść perceptronu. Są: ${b}.`],
    [/^the file of the network '(.*?)' is damaged: (.*)/s, (a, b) => `Plik sieci „${a}” jest uszkodzony: ${b}`],
    [/^nothing is saved as \{(.+?)\} \(known: (.*?)\).*/s, (a, b) => `Nic nie jest zapamiętane jako {${a}}. Dostępne: ${b === 'none yet' ? 'na razie nic' : b}. Zwykły nawias klamrowy zapisz jako {{.`],
    [/^nothing earlier in the macro gives \{(.*)\}/s, (a) => `Żaden wcześniejszy krok nie daje {${a}}.`],
    [/^\{(.*?)\} is given only later, in step (\d+)/s, (a, b) => `{${a}} powstaje dopiero w kroku ${b}.`],
    [/^\{(.*?)\} is (.*?), but this needs (.*)/s, (a, b, c) => `{${a}} to ${kindPl(b)}, a tu potrzebna jest ${kindPl(c)}.`],
    [/^\{(.*?)\} is a remembered look.*/s, (a) => `{${a}} to zapamiętany wygląd, więc ten warunek nigdy nie będzie prawdziwy. Porównaj wynik klocka „Rozpoznaj” ze słowem yes, na przykład {rozpoznane} inne niż yes.`],
    [/^the framed text is not in this place.*/s, () => 'W tym miejscu nie ma teraz zaznaczonego napisu, pewnie strona jest inaczej przewinięta. Zaznacz „Stały element obok”: coś, co na każdej stronie wygląda tak samo i przesuwa się razem z napisem.'],
    [/^similarity must be.*/s, () => 'Zgodność to liczba od 1 do 100.'],
    [/^\{(.*?)\} is (.*?), it has no fields/s, (a, b) => `{${a}} to ${kindPl(b)}, więc nie ma pól.`],
    [/^\{(.*?)\} is (.*?); use an each block.*/s, (a, b) => `{${a}} to ${kindPl(b)}. Użyj klocka „Dla każdego”, a w nim {item}.`],
    [/^\{(.*?)\} has no field '(.*?)'; it has: (.*)/s, (a, b, c) => `{${a}} nie ma pola „${b}”. Ma: ${c}.`],
    [/^can't find the element: (.*)/s, (a) => `Nie widzę tego elementu${/shade/.test(a) ? ' w takim samym kolorze, może jest wyszarzony' : /ambiguous/.test(a) ? ', bo dwa miejsca wyglądają tak samo' : ''}. Kliknij go na obrazie, a makro ruszy dalej.`],
    [/^beside needs an element.*/, () => 'Element obok musi być obrazem, a nie stałym miejscem.'],
    [/^the element beside is not on the picture.*/, () => 'Na obrazie z ramką nie ma elementu obok. Zaznacz oba na tym samym widoku strony.'],
    [/^the place to remember is outside.*/, () => 'Miejsce do zapamiętania jest poza oknem. Najpierw przewiń stronę.'],
    [/^there is nothing (in this frame|to remember).*/, () => 'W tym miejscu nic nie ma. Zaznacz ramką napis.'],
    [/^this frame is too small.*/, () => 'Ramka jest za mała. Przeciągnij ją wokół całego napisu.'],
    [/^the frame must be inside.*/, () => 'Ramka musi być wewnątrz okna.'],
    [/^\w+ must be the result of a pattern.*/, () => 'Wpisz tu wynik klocka „Wzorzec”, na przykład {wzorzec}.'],
    [/^wait_for needs an element.*/, () => 'Ten krok musi mieć element, który rozpozna, a nie stałe miejsce.'],
    [/^a fixed place must be inside.*/, () => 'Stałe miejsce musi być wewnątrz okna. Dla pozycji menu wskaż element.'],
    [/^there is no app window under the mouse/, () => 'Pod myszą nie ma okna programu.'],
    [/^this is the macro window; point.*/, () => 'To jest okno makr. Najedź na element w innym programie.'],
    [/^recording in the app needs KDE.*/, () => 'Nie mogę zająć klawiszy F5–F11, bo skróty globalne KDE nie działają.'],
    [/^start must be an earlier step.*/, () => 'Można zacząć tylko od wcześniejszego kroku z tej samej listy.'],
    [/^there is no window '(.*?)'; open windows: (.*)/s, (a, b) => `Nie ma okna „${a}”. Otwarte okna: ${b}.`],
    [/^(\d+) windows match '(.*?)': (.*)\. Give the whole.*/s, (n, a, b) => `Nie wiem, które okno wybrać, bo do „${a}” pasuje kilka (${n}): ${b}. Wskaż je na liście w kroku „Okno”.`],
    [/^the window '(.*?)' is gone/s, (a) => `Okno „${a}” zostało zamknięte.`],
    [/^nothing was copied within (.*?) s.*/s, (a) => `Przez ${a} s nic nie trafiło do schowka.`],
    [/^not everything was pasted: (\d+) of (\d+).*/s, (a, b) => `Wkleiło się tylko ${a} z ${b} znaków.`],
    [/^waited (.*?) s, but (.*)/s, (a, b) => `Minęło ${a} s, a ${{ 'the element did not appear': 'element się nie pojawił', 'the element is still there': 'element nie zniknął', 'the element did not become active': 'element się nie uaktywnił' }[b] || 'obraz dalej się zmienia'}.`],
    [/^this place looks the same.*/s, () => 'To miejsce wygląda tak samo jak inne. Kliknij coś bardziej charakterystycznego.'],
    [/^this picture is too old.*/s, () => 'Ten obraz jest już nieaktualny. Odśwież go.'],
    [/^another macro is using.*/s, () => 'Inne makro używa teraz myszy i klawiatury.'],
    [/^can't reach the KDE window manager.*/s, () => 'Nie mam połączenia z pulpitem KDE.'],
    [/^screen control was not allowed.*/s, () => 'System nie dostał zgody na sterowanie myszą i klawiaturą.'],
    [/^unknown key '(.*?)' in (.*)/s, (a) => `Nie znam klawisza „${a}”.`],
    [/^there is no '(.+?)' in (.*)/s, (a, b) => `Nie ma pola „${a}” w: ${b}`],
    [/^(\w+) must be a number, got (.*)/s, (a, b) => `Tu potrzebna jest liczba, a jest ${b}.`],
    [/^the file (.*) already exists;.*/s, (a) => `Plik ${a} już istnieje. Zmień nazwę albo wybierz tryb „dopisz” lub „nadpisz”.`],
    [/^path must be a full path.*/s, () => 'Podaj pełną ścieżkę, na przykład /home/… albo ~/…'],
    [/^(.*) is a folder, not a file/s, (a) => `${a} to folder, a nie plik.`],
    [/^the user did not allow this/, () => 'Brak Twojej zgody, więc krok nic nie zrobił.'],
    [/^already in (.*?): (.*?)(\. Nothing was changed.*)?$/s, (a, b) => `W folderze ${a} już jest: ${b.replace(/ and (\d+) more/, ' i jeszcze $1')}. Wybierz „dopisz numer” albo „nadpisz”.`],
    [/^two of the files are called (.*?);.*/s, (a) => `Dwa pliki mają tę samą nazwę ${a}. Wybierz „dopisz numer”.`],
    [/^new_name works only.*/s, () => 'Nowa nazwa działa tylko dla jednego pliku.'],
    [/^new_name is only a name.*/s, () => 'Podaj samą nazwę, bez folderu.'],
    [/^(.*) is already in this folder/s, (a) => `${a} już jest w tym folderze.`],
    [/^the folder (.*) can't go into itself/s, (a) => `Folderu ${a} nie można włożyć do niego samego.`],
    [/^(.*) can't replace itself/s, (a) => `${a} nie może zastąpić samego siebie.`],
    [/^(.*) holds your home folder.*/s, (a) => `W ${a} jest Twój katalog domowy, więc nie można tego usunąć.`],
    [/^could not move (.*) to the trash.*?: (.*)/s, (a, b) => `Nie udało się przenieść ${a} do kosza, więc zostało na miejscu: ${b}`],
    [/^chapters works only.*/s, () => 'Rozdziały można wybrać tylko w pliku epub. W innych plikach użyj linii.'],
    [/^chapters must look like.*/s, () => 'Rozdziały podaj jako numery, na przykład 1,3-5.'],
    [/^this book has chapters 1-(\d+), got (.*)/s, (a, b) => `Ta książka ma rozdziały od 1 do ${a}, a podano ${b}.`],
    [/^choose an epub file first/, () => 'Najpierw wybierz plik epub.'],
    [/^answer=\w+ needs options/, () => 'Wpisz możliwe odpowiedzi albo nazwy pól, po jednej w wierszu.'],
    [/^the model answered twice in a wrong form: (.*)/s, (a) => `Model dwa razy odpowiedział w złej postaci: ${a}`],
    [/^the model did not answer within (.*) s/, (a) => `Model nie odpowiedział w ciągu ${a} s.`],
    [/^nothing answers at (.*);.*/s, (a) => `Nic nie odpowiada pod adresem ${a}. Włącz serwer modelu albo zmień adres.`],
    [/^no local model server answers.*/, () => 'Nie widzę lokalnego modelu. Włącz llama-server, LM Studio albo Ollamę, albo wpisz adres serwera.'],
    [/^there is no model server at (.*)/s, (a) => `Pod adresem ${a} nie ma serwera modeli.`],
    [/^no model is loaded.*/, () => 'Serwer nie ma załadowanego modelu. Załaduj go albo wybierz model w tym klocku.'],
    [/^the list is empty.*/, () => 'Lista jest pusta, więc nie ma na czym próbować.'],
    [/^exit code (\d+): (.*)/s, (a, b) => `Komenda skończyła się błędem ${a}: ${b === 'the command wrote nothing' ? 'nic nie wypisała' : b.replace(/ characters left out/, ' znaków pominięto')}`],
    [/^the code failed in line (\d+) \((.*?)\): (.*)/s, (n, line, e) => `Błąd w wierszu ${n} (${line}): ${pythonError(e)}`],
    [/^the code failed: (.*)/s, (e) => `Kod się nie udał: ${pythonError(e)}`],
    [/^the code has a mistake in line (\d+): (.*)/s, (n, e) => `W kodzie jest błąd składni w wierszu ${n}: ${e.replace(/^name what you import from (.*) instead of \*$/, 'wypisz, co importujesz z $1, zamiast gwiazdki')}.`],
    [/^the code has a mistake: (.*)/s, (e) => `W kodzie jest błąd składni: ${e}`],
    [/^the code uses (\w+), but doesn't import it.*/, (n) => `Kod używa ${n}, ale go nie importuje. Dopisz na początku: import ${n}`],
    [/^the code uses (\w+), but there is no such node_input.*/, (n) => `Kod używa nazwy ${n}, a nie ma jej w node_input. Jeśli to tekst, daj go w cudzysłowie: "${n}". Jeśli wejście, dopisz na górze: node_input any ${n}`],
    [/^the code's declaration in line (\d+) should look like: node_input.*/, (n) => `Wiersz ${n} powinien wyglądać tak: node_input int nazwa`],
    [/^the code's declaration in line (\d+) should look like: node_output.*/, (n) => `Wiersz ${n} powinien wyglądać tak: node_output int nazwa albo node_output exit nazwa`],
    [/^the code's declaration in line (\d+) has an unknown type '(.*?)'; known: (.*)/, (n, t, all) => `W wierszu ${n} jest nieznany typ „${t}”. Możesz użyć: ${all}.`],
    [/^the code's declaration in line (\d+): (\w+) is declared twice/, (n, name) => `W wierszu ${n} nazwa ${name} jest wypisana drugi raz.`],
    [/^the code's declaration in line (\d+): (\w+) is a Python word.*/, (n, name) => `W wierszu ${n} nazwa ${name} to słowo Pythona, więc wybierz inną.`],
    [/^the code's declaration in line (\d+): node_input and.*/, (n) => `Wiersz ${n} przenieś na samą górę: node_input i node_output muszą stać przed resztą kodu.`],
    [/^(\w+) must be a whole number, got (.*)/s, (a, b) => `${a} ma być liczbą całkowitą, a jest ${b}.`],
    [/^(\w+) must be a dict, got (.*)/s, (a, b) => `${a} ma być słownikiem, a jest ${b}.`],
    [/^the code uses (\w+), but nothing gives it a value.*/s, (n) => `Kod używa nazwy ${n}, ale nic jej nie daje wartości. Poprowadź do niej linię, dodaj ją do Pamięci albo popraw nazwę.`],
    [/^the code did not finish within (.*?) s.*/s, (a) => `Kod nie skończył się w ${a} s, więc go zatrzymałem. Limit czasu zmienisz w „Zaawansowane”.`],
    [/^downloading packages did not finish.*/s, () => 'Pobieranie paczek trwało za długo, więc je zatrzymałem.'],
    [/^the code ended abruptly with exit code (-?\d+): (.*)/s, (n, e) => `Kod przerwał się nagle (kod wyjścia ${n}): ${e === 'it wrote nothing' ? 'nic nie wypisał' : e}`],
    [/^could not get the packages (.*?): (.*)/s, (names, e) => `Nie udało się pobrać paczek: ${names}. Jeśli paczka nazywa się inaczej niż w imporcie, wpisz w „Dodatkowe paczki” np. „bs4: beautifulsoup4”. Szczegóły: ${e}`],
    [/^there is no uv program.*/, () => 'Nie ma programu uv, który robi środowisko dla kodu.'],
    [/^the result has (\d+) MB; save it.*/, (n) => `Wynik ma ${n} MB. Zapisz go do pliku i oddaj jego ścieżkę.`],
    [/^'?(.*?)'? is not a package name$/, (n) => `„${n}” to nie jest nazwa paczki.`],
    [/^the command did not finish within (.*?) s.*/s, (a) => `Komenda nie skończyła się w ${a} s, więc ją zatrzymałem.`],
    [/^the command wrote (\d+) MB.*/s, (a) => `Komenda wypisała ${a} MB. Zapisz wynik do pliku przez >.`],
    [/^(sudo|su|pkexec|doas) is not available.*/s, (a) => `Klocek nie obsługuje ${a}, bo nie może podać hasła.`],
    [/^there is no folder (.*)/s, (a) => `Nie ma folderu ${a}.`],
    [/^this folder belongs to the macro engine.*/, () => 'W tym folderze silnik trzyma swoje dane. Wybierz inny.'],
    [/^\{(.+?)\} is too long for a command.*/s, (a) => `{${a}} jest za długie na część komendy. Wstaw je w pole „Co wpisać po starcie komendy”.`],
    [/^a heredoc can't hold.*/s, () => 'Zamiast << wstaw tekst w pole „Co wpisać po starcie komendy”.'],
    [/^there is no database (.*) yet.*/s, (a) => `Bazy ${a} jeszcze nie ma. Utworzy ją klocek „Zapisz do tabeli”.`],
    [/^there is no (table|column) '(.*?)'; there are: (.*)/s, (k, a, b) => `Nie ma ${k === 'table' ? 'tabeli' : 'kolumny'} „${a}”. Są: ${b === 'none' ? 'jeszcze żadne' : b}.`],
    [/^the list has no field '(.*?)'; it has: (.*)/s, (a, b) => `Lista nie ma pola „${a}”. Ma: ${b}.`],
    [/^a condition must look like.*/s, () => 'Uzupełnij warunek: kolumna, porównanie i wartość.'],
    [/^delete_rows needs a filter/, () => 'Podaj, które wiersze usunąć.'],
    [/^the rows changed in the meantime.*/, () => 'Wiersze zmieniły się w międzyczasie. Nic nie usunąłem, wznów, żeby spróbować ponownie.'],
    [/^database: (.*)/s, (a) => `Baza zgłosiła błąd: ${a}`],
    [/^there is no file (.*)/s, (a) => `Nie ma pliku ${a}`],
    [/^(.*) is not a text file.*/s, (a) => `${a} nie jest plikiem tekstowym albo nie jest zapisany w UTF-8.`],
    [/^there is no text in (.*?);.*/s, (a) => `W pliku ${a} nie ma tekstu. Może zawierać same obrazy albo skany.`],
    [/^the file has only (\d+) lines/, (a) => `Ten plik ma tylko tyle linii: ${a}.`],
    [/^lines must look like.*/s, () => 'Linie podaj jako zakres, na przykład 10-50.'],
    [/^there is no folder (.*)/s, (a) => `Nie ma folderu ${a}`],
    [/^no access to (.*)/s, (a) => `Brak dostępu do ${a}`],
    [/^(\w+) must be true or false.*/s, () => 'Tu potrzebna jest wartość true albo false.'],
    [/^(\w+) must be a list.*/s, () => 'Tu potrzebna jest lista.'],
    [/^\S+ needs (.*?);.*/s, () => 'Uzupełnij wymagane pola.'],
    [/^step (\d+) is working right now.*/s, (a) => `Krok ${a} właśnie działa, więc jest zablokowany. Zatrzymaj makro albo poczekaj.`],
    [/^the run stands in step (\d+).*/s, (a) => `Makro stoi w kroku ${a}. Najpierw wybierz „Od początku”, żeby go przenieść lub usunąć.`],
    [/^'(.*)' is reserved.*/s, (a) => `Nazwa „${a}” jest zajęta przez pętle.`],
    [/^'(.*)' can't be used as a name.*/s, (a) => `„${a}” nie może być nazwą. Użyj liter, cyfr i _, zaczynając od litery.`],
    [/^there already is a macro '(.*)'.*/s, (a) => `Makro „${a}” już istnieje.`],
    [/^parameter (.*) is given twice/, (a) => `Parametr „${a}” jest podany dwa razy.`],
    [/^break works only.*/, () => '„Przerwij pętlę” działa tylko wewnątrz pętli.'],
    [/^(greater|less) compares numbers, got (.*) and (.*)/s, (_, a, b) => `Większe i mniejsze porównuje liczby, a jest ${a} oraz ${b}.`],
    [/^times must be between.*got (.*)/, (a) => `Liczba powtórzeń musi być od 0 do 100000, a jest ${a}.`],
    [/^the macro is working.*/, () => 'Makro właśnie działa. Najpierw je zatrzymaj.'],
    [/^this macro is already working/, () => 'To makro już działa.'],
    [/^a step can't be moved into itself/, () => 'Nie można przenieść klocka do jego własnego wnętrza.'],
    [/^the engine was closed.*/, () => 'Silnik został zamknięty w trakcie tego kroku. Sprawdź, co krok zdążył zrobić, i wznów.'],
    [/^a macro needs a name/, () => 'Makro musi mieć nazwę.'],
    [/^there is no '(.*?)' on the page(?:.*?there is: (.*))?$/s, (e, near) => `Na stronie nie ma „${e}”.${near ? ` Jest: ${near}` : ''}`],
    [/^there is no picture on the page/, () => 'Na tej stronie nie ma obrazu.'],
    [/^(\d+) elements fit '(.*?)'; give nth: (.*)$/s, (n, e, near) => `Do „${e}” pasuje kilka elementów (${n}). Podaj w ustawieniach zaawansowanych, który z kolei: ${near}`],
    [/^(.*) is greyed out; page_wait.*/s, (e) => `${e} jest wyszarzone. Dodaj przed tym krokiem „Czekaj na stronie”.`],
    [/^(.*) is covered by (.*); close it first$/s, (e, by) => `${e} jest zasłonięte przez ${by}. Najpierw to zamknij.`],
    [/^there is no tab '(.*?)'; open tabs: (.*)$/s, (t, all) => `Nie ma karty „${t}”. Otwarte: ${all}`],
    [/^(\d+) tabs fit '(.*?)', give more of the title: (.*)$/s, (n, t, all) => `Do „${t}” pasuje kilka kart (${n}). Podaj dłuższy kawałek tytułu: ${all}`],
    [/^there is no (next|previous) tab in this window/, (to) => (to === 'next' ? 'Nie ma następnej karty w tym oknie.' : 'Nie ma poprzedniej karty w tym oknie.')],
    [/^the tab this macro worked in was closed/, () => 'Karta, w której pracowało makro, jest zamknięta.'],
    [/^this is the only tab in its window.*/, () => 'To jedyna karta w tym oknie, więc jej nie zamykam.'],
    [/^there is no page to go (back|forward) to$/, (to) => (to === 'back' ? 'Nie ma dokąd wrócić: to pierwsza strona w tej karcie.' : 'Nie ma następnej strony w tej karcie.')],
    [/^no web page is open.*/, () => 'W przeglądarce nie widać żadnej strony. Zacznij od „Otwórz stronę” albo „Przejdź do karty”.'],
    [/^the browser with the extension is not connected.*/s, () => 'Twoja przeglądarka nie jest połączona z makrami. Otwórz ją; wtyczka łączy się sama w ciągu pół minuty. Jeśli jej jeszcze nie ma, instrukcja jest w „Nagrywaj w programie”.'],
    [/^the extension has no access to this page.*/s, () => 'Wtyczka nie ma dostępu do tej strony. Otwórz zwykłą stronę internetową albo pozwól wtyczce na dostęp do niej w ustawieniach rozszerzeń.'],
    [/^the page does not answer.*/s, () => 'Strona nie odpowiada. Może pokazuje pytanie, które trzeba zamknąć ręcznie.'],
    [/^the browser can't open this page: (.*)$/s, (a) => `Przeglądarka nie może otworzyć strony ${a}.`],
    [/^the browser refused: (.*)$/s, (a) => `Przeglądarka odmówiła: ${a}`],
    [/^Chrome was closed during this step/, () => 'Chrome został zamknięty w trakcie tego kroku.'],
    [/^Chrome did not open its port (\d+).*/s, (n) => `Chrome nie otworzył portu ${n}. Jeśli jest już otwarty bez tego portu, zamknij go i spróbuj jeszcze raz.`],
    [/^the page asks a question.*?: (.*)$/s, (q) => `Strona o coś pyta, odpowiedz w Chrome: ${q}`],
    [/^the page does not answer.*/s, () => 'Strona nie odpowiada. Może pokazuje okienko, które trzeba zamknąć.'],
    [/^this is a password field.*/s, () => 'To pole na hasło. Zaloguj się ręcznie w tej samej przeglądarce, sesja zostanie zapamiętana.'],
    [/^this page shows the macro window.*/s, () => 'Na tej stronie jest okno makr, a makro nie może w nim pracować. Zacznij od „Otwórz stronę” albo „Przejdź do karty”.'],
    [/^the macro waits for an answer.*/s, () => 'Makro czeka na odpowiedź.'],
    [/^the answer must be a number.*/s, () => 'Odpowiedź musi być liczbą.'],
    [/^there is no file or folder '(.*)'; give a full path$/s, (p) => `Nie ma takiego pliku ani folderu: ${p}. Podaj pełną ścieżkę.`],
    [/^this was kept only until the engine was closed.*/s, () => 'Ta wartość była tylko do wyłączenia silnika i już jej nie ma. Uruchom makro od początku.'],
    [/^(\w+) lives only until the engine is closed.*/s, (a) => `Zmienna ${a} jest tylko do wyłączenia silnika, więc nie może mieć wartości na start, bo ta zapisuje się na dysku.`],
    [/^remember works only in a graph.*/s, () => 'Odpowiedź zapamiętuje w Pamięci tylko makro w postaci grafu.'],
    [/^the password is no longer in memory.*/s, () => 'Hasła nie ma już w pamięci. Uruchom makro od początku, a zapyta o nie jeszcze raz.'],
    [/^(\w+) can't take a password.*/s, () => 'Ten klocek nie przyjmuje hasła. Hasło można podać tylko klockom „Wklej tekst” i „Komenda bash”.'],
    [/^this block can't take a password.*/s, () => 'Ten klocek nie przyjmuje hasła, bo komenda zostaje na dysku. Wklej hasło w oknie programu.'],
    [/^a password question is only for the user.*/s, () => 'O hasło można zapytać tylko Ciebie. Ustaw „Kto odpowiada” na „Ja”.'],
    [/^give the program a name$/, () => 'Wpisz nazwę programu.'],
    [/^can't reach systemd.*?: (.*)$/s, (why) => `Nie mogę połączyć się z systemd, który uruchamia i zamyka programy: ${why}`],
    [/^could not start (.*?): (.*)$/s, (n, why) => `Nie udało się uruchomić „${n}”: ${why}`],
    [/^could not close (.*?): (.*)$/s, (n, why) => `Nie udało się zamknąć „${n}”: ${why}`],
    [/^(.*) closed at once with an error: (.*)$/s, (n, why) => `„${n}” od razu się zamknął z błędem: ${why === 'it wrote nothing' ? 'nic nie wypisał' : why}`],
    [/^answer yes or no$/, () => 'Odpowiedz „tak” albo „nie”.'],
    [/^answer with one of: (.*)$/s, (list) => `Wybierz jedną z odpowiedzi: ${list}.`],
    [/^this question has no possible answers.*/s, () => 'To pytanie nie ma możliwych odpowiedzi. Wpisz je w ustawieniach klocka.'],
    [/^the frame is outside the window.*/s, () => 'Okno jest teraz mniejsze i ramka się w nim nie mieści. Zaznacz ją jeszcze raz.'],
    [/^since=start needs a timeout.*/s, () => 'Wpisz, ile sekund czekać na zmianę. Żeby sprawdzić raz, porównuj z poprzednim sprawdzeniem albo z zaznaczonym obrazem.'],
    [/^change must be more than 0.*/s, () => 'Procent zmiany musi być większy niż 0 i najwyżej 100.'],
    [/^there is no number in the frame, only: (.*)$/s, (t) => (t === 'nothing' ? 'W ramce nie ma tekstu, więc nie ma też liczby.' : `W ramce nie ma liczby. Jest tam: ${t}`)],
    [/^could not download the text reader.*/s, () => 'Nie udało się pobrać czytania tekstu (27 MB, potrzebne raz). Sprawdź internet albo VPN i wznów makro.'],
    [/^the downloaded text reader is damaged.*/s, () => 'Pobrany plik jest uszkodzony. Wznów makro, a pobierze się jeszcze raz.'],
    [/^this macro already has a start block.*/s, () => 'To makro ma już klocek „Start”. Zmień tamten.'],
    [/^this macro already has a block with permissions.*/s, () => 'To makro ma już klocek „Zgody z góry”. Zmień tamten.'],
    [/^the block with permissions stays outside.*/s, () => 'Klocek „Zgody z góry” nie może być w środku innego klocka.'],
    [/^the start block stays outside.*/s, () => 'Klocek „Start” nie może być w środku innego klocka.'],
    [/^the allow_ahead block stays outside.*/s, () => 'Klocek „Zgody z góry” nie może być w pętli.'],
    [/^the shortcut '(.*?)' needs.*/s, (a) => `Skrót „${a}” zabrałby zwykły klawisz. Dodaj ctrl, alt albo meta, albo użyj klawisza od f1 do f12.`],
    [/^this shortcut is taken(?:: (.*))?$/s, (a) => (a ? `Ten skrót jest już zajęty (${a}). Wybierz inny.` : 'Ten skrót jest już zajęty. Wybierz inny.')],
    [/^keyboard shortcuts need KDE.*/s, () => 'Skróty globalne KDE nie odpowiadają.'],
    [/^no file in (.*) fits (.*)$/s, (a, b) => `W folderze ${a} nie ma pliku pasującego do ${b}.`],
    [/^there is no value to look for on the list$/, () => 'Nie ma czego sprawdzić na liście: wartość jest pusta.'],
    [/^write what text to look for$/, () => 'Wpisz szukany tekst.'],
    [/^write where the part to remove starts or ends$/, () => 'Wpisz, od czego albo do czego usunąć fragment.'],
    [/^no whole file came to (.*?) within (.*?) s; still being written: (.*)$/s, (a, s, n) => `Minęło ${s} s, a plik w ${a} dalej się zapisuje: ${n}`],
    [/^no whole file came to (.*?) within (.*?) s$/s, (a, s) => `Minęło ${s} s, a w ${a} nie pojawił się żaden pasujący plik.`],
    [/^the clipboard holds a password.*/s, () => 'W schowku jest hasło z menedżera haseł. Ten klocek go nie bierze.'],
    [/^this desktop doesn't say when the clipboard.*/, () => 'Ten pulpit nie mówi, kiedy schowek się zmienia, więc nie da się na to czekać.'],
    [/^(?:lost the clipboard|the program that owns the clipboard).*/s, () => 'Program, który trzyma schowek, nie odpowiada. Skopiuj jeszcze raz i wznów makro.'],
    [/^the clipboard is empty$/, () => 'Schowek jest pusty.'],
    [/^there is no picture in the clipboard$/, () => 'W schowku nie ma obrazu.'],
    [/^there is no text in the clipboard$/, () => 'W schowku nie ma tekstu.'],
    [/^nothing new was copied within (.*?) s$/, (s) => `Przez ${s} s nic nowego nie trafiło do schowka.`],
    [/^there is no sound .*/s, () => 'W systemie nie ma tego dźwięku. Wybierz inny albo użyj „Odtwórz plik”.'],
    [/^no sound player; install one of: (.*)$/s, (list) => `Nie ma czym zagrać dźwięku. Zainstaluj jeden z programów: ${list}.`],
    [/^could not play (.*?): (.*)$/s, (n, why) => `Nie udało się odtworzyć ${n}: ${why === 'the player gave no reason' ? 'odtwarzacz nie podał powodu' : why}`],
    [/^volume must be from 0 to 100$/, () => 'Głośność musi być od 0 do 100.'],
    [/^could not show the notification: (.*)$/s, (why) => `Nie udało się pokazać powiadomienia: ${why}`],
  ];
  // komunikaty grafu, patrz engine/graph.py
  ERRORS.unshift(
    [/^an order line and a data line.*/, () => 'Gruba linia kolejności i cienka linia danych nie łączą się ze sobą.'],
    [/^a block can't be joined with itself/, () => 'Klocek nie może łączyć się sam ze sobą.'],
    [/^an order line can't cross.*/, () => 'Linia kolejności nie przechodzi przez brzeg ramki. Użyj kropek na jej krawędzi.'],
    [/^this would run in circles.*/, () => 'To zrobiłoby pętlę bez końca. Do powtarzania służy ramka „Powtórz” albo „Dla każdego”. Wolno wrócić do klocka „Zapytaj”, bo on czeka na Ciebie.'],
    [/^a value leaves a loop.*/, () => 'Wartość z wnętrza pętli wychodzi na zewnątrz przez Pamięć, bo w każdym obrocie jest inna.'],
    [/^these calculations would need.*/, () => 'Te obliczenia czekałyby na siebie nawzajem.'],
    [/^a calculation has no moment.*/, () => 'Obliczenie nie ma własnej chwili w makrze, więc zapisz je klockiem „Zmień pamięć”.'],
    [/^(\S+) doesn't fit (\S+)$/, () => 'Te kropki mają różne rodzaje danych i nie pasują do siebie.'],
    [/^parallel ways can't meet.*/, () => 'Drogi klocka „Naraz” nie mogą się spotkać. Poprowadź linię z „wszystkie gotowe”, tam makro czeka na wszystkie.'],
    [/^one of the parallel ways can't end the round.*/, () => 'Jedna droga klocka „Naraz” nie może skończyć obrotu. Poprowadź linię z „wszystkie gotowe”.'],
    [/^one of the parallel ways can't end the macro.*/, () => 'Jedna droga klocka „Naraz” nie może skończyć makra. Wstaw „Wynik” za „wszystkie gotowe”.'],
    [/^a graph needs exactly one input.*/, () => 'Graf musi mieć dokładnie jeden klocek „Wejście”.'],
    [/^\{(.+?)\} is not in memory and has no line; did you mean \{(.+?)\}.*/, (a, b) => `{${a}} nie ma w Pamięci. Czy chodziło o {${b}}?`],
    [/^\{(.+?)\} is not in memory and has no line/, (a) => `{${a}} nie ma w Pamięci ani wśród parametrów i nie prowadzi do niego linia.`],
    [/^(\w+(?:, \w+)*) is empty$/, () => 'Wymagane pole jest puste. Wpisz wartość albo podłącz linię.'],
    [/^(\w+) in memory is still empty/, (a) => `Zmienna ${a} w Pamięci jest jeszcze pusta.`],
    [/^step (\d+) \((\w+)\) has not given its result yet/, (a) => `Klocek ${a} jeszcze nie pracował, więc nie ma jego wyniku.`],
    [/^two questions save their answers in (.+?), so.*/, (a) => `Dwa pytania zapisują odpowiedź w zmiennej ${a}, więc druga zastąpi pierwszą. Daj każdej własną zmienną: upuść linię na „nowa zmienna” w Pamięci.`],
    [/^the exit code is always 0 here.*/, () => 'Tutaj kod wyjścia to zawsze 0, bo inny kod wychodzi z komendy przez „błąd”. Poprowadź do tego klocka linię z „błąd”.'],
    [/^no answer yet: .*/, () => 'Odpowiedz na wszystkie pytania.'],
    [/^there is no '(.+?)' in memory.*/, (a) => `W Pamięci nie ma zmiennej „${a}”.`],
    [/^(.+?) must be one of (.*); got (.*)/s, (a, b) => `${a}: wybierz jedno z: ${b}.`],
    [/^every row needs its own name/, () => 'Każdy wiersz musi mieć własną nazwę.'],
    [/^this (?:question has no buttons|block has no ways yet)/, () => 'Dodaj temu klockowi co najmniej jeden przycisk albo drogę.'],
    [/^answer with one of: (.*)/, (a) => `Odpowiedz jednym z: ${a}.`],
    [/^the selected blocks start in more than one place.*/, () => 'Zaznaczone klocki zaczynają się w kilku miejscach. Zaznacz klocki, które idą jeden po drugim.'],
    [/^the selected blocks must be in the same loop.*/, () => 'Zaznacz klocki z tej samej ramki albo same klocki spoza ramek.'],
    [/^select (?:the blocks to fold first|at least one block).*/, () => 'Zaznacz klocki, które coś robią. „Wejście”, „Wynik” i „Pamięć” zostają na zewnątrz.'],
    [/^a macro can't be a block inside itself|^macro '.*' would run itself/, () => 'Makro nie może być klockiem w samym sobie.'],
    [/^this macro is a block in (.*); remove it there first/, (a) => `To makro jest klockiem w: ${a.replace(/'/g, '')}. Najpierw usuń je tam.`],
    [/^the run of '(.*)' stands in step (\d+).*/s, (a, b) => `Makro „${a}” stoi w kroku ${b} tego makra. Najpierw wybierz w nim „Od początku”.`],
    [/^the input block stays outside.*/, () => 'Klocek „Wejście” zostaje poza ramkami.'],
    [/^this block has no dot that fits.*/, () => 'Ten klocek nie ma kropki, która pasuje do tej linii.'],
    [/^in a graph run the macro again.*/, () => 'W grafie uruchom makro jeszcze raz od początku.'],
    [/^(.+) can depend only on another parameter.*/, (a) => `${a} może zależeć tylko od parametru z listą do wyboru.`],
    [/^nothing to undo/, () => 'Nie ma czego cofnąć.'],
  );
  const polish = (text) => {
    for (const [pattern, say] of ERRORS) { const m = pattern.exec(text); if (m) return say(...m.slice(1)); }
    return text;
  };

  // Zgody, o które może poprosić klocek (ctx.need_consent).
  // Rodzaje wyników i pól: klocek „daje”, pole „przyjmuje” (engine/flow.py).
  const KINDS = { text: 'tekst', number: 'liczba', file: 'ścieżka', files: 'lista ścieżek', list: 'lista', rows: 'lista wierszy', record: 'dane z polami', pattern: 'wzorzec wyglądu', yes_no: 'tak albo nie', any: 'cokolwiek' };
  const TAKES = { network: 'nazwa sieci', layouts: 'zestaw przykładów', number: 'liczba', list: 'lista', files: 'lista ścieżek', folder: 'folder', file: 'plik', new_file: 'plik', choice: 'wybór', flag: 'tak/nie', chapters: 'numery rozdziałów', model: 'model',
    database: 'plik bazy', table: 'tabela', new_table: 'tabela', filter: 'warunki', mapping: 'pary kolumna = pole', sql: 'SQL', bash: 'komenda', python: 'kod', spot: 'miejsce na obrazie', patch: 'ramka na obrazie', pattern: 'wzorzec wyglądu', window: 'tytuł okna' };
  const EN = { 'text': 'text', 'a number': 'number', 'a path': 'file', 'a list of paths': 'files', 'a list': 'list', 'a list of records': 'rows', 'a record': 'record', 'a pattern': 'pattern', 'yes or no': 'yes_no' };
  const kindPl = (en) => KINDS[EN[en]] || (en === 'chapter numbers' ? 'numery rozdziałów' : en);
  const CONSENTS = { screen: (name) => `Oddać makru mysz i klawiaturę${name ? ` do pracy w oknie „${name}”` : ''}? Będzie też robić zrzuty tego okna. Zatrzymasz je przyciskiem „Zatrzymaj”.`,
    browser: () => 'Oddać makru przeglądarkę: Twoją, gdy makro pracuje w jej oknie albo ma wybraną „moja, przez wtyczkę” albo klocki wtyczki, a w innym razie Chrome, którego używa agent? Będzie otwierać strony, klikać i wpisywać tekst, także na kontach, na które jesteś w niej zalogowany. Mysz zostaje u Ciebie.',
    clipboard: () => 'Pozwolić temu makru czytać schowek? Będzie to robić tylko w klocku „Odczytaj schowek”, a odczytany tekst zostanie w wynikach makra. Zgoda zostaje przy makrze.',
    overwrite: (path) => `Plik ${path} już istnieje. Nadpisać go? Zgoda obejmie też kolejne nadpisania w tym uruchomieniu.`,
    move: () => 'Przenieść te pliki?', copy: () => 'Skopiować te pliki? Część zastąpi istniejące, a stare trafią do kosza.', delete: () => 'Przenieść do kosza systemowego?',
    delete_rows: (about) => `Usunąć z bazy: ${about.replace(/^(\d+) rows from (.*)$/, 'wierszy $1, tabela $2')}? Najpierw zrobię kopię bazy.`, bash: (a) => `Uruchomić tę komendę w folderze ${a}? Zgoda zostaje przy makrze, dopóki komenda się nie zmieni.`,
    python: (a) => `Uruchomić ten kod Pythona w folderze ${a}? Będzie widział Twoje pliki i sieć, jak każdy program. Jeśli niżej są paczki do pobrania, sprawdź ich nazwy. Zgoda zostaje przy makrze, dopóki kod się nie zmieni.`,
    bash_values: (a) => `Uruchomić tę komendę w folderze ${a}? Wstawiona wartość może w niej działać jak kod, więc zapytam znowu, gdy będzie inna.`,
    sql: () => 'Wykonać tę zmianę w bazie? Najpierw zrobię kopię bazy.' };
  const size = (n) => { let i = 0; while (n >= 1000 && i < 4) { n /= 1000; i++; } return `${n.toLocaleString('pl', { maximumFractionDigits: i ? 1 : 0 })} ${['B', 'kB', 'MB', 'GB', 'TB'][i]}`; };
  const Plan = ({ plan }) => plan[0].text !== undefined ? h('div', { className: 'rpw-plan', tabIndex: 0, role: 'group', 'aria-label': 'Szczegóły' }, plan.map((x, i) => h('div', { key: i, style: { whiteSpace: 'pre-wrap' } }, x.text))) : h('div', null,
    h('strong', null, `Pozycji: ${plan.length}, razem ${size(plan.reduce((sum, x) => sum + x.size, 0))}`),
    h('div', { className: 'rpw-plan', tabIndex: 0, role: 'group', 'aria-label': 'Lista plików' }, plan.map((x) => h('div', { key: x.path },
      h('span', null, x.path, x.folder ? ' (cały folder)' : '', h('span', { className: 'rpw-soft' }, ' ' + size(x.size))),
      x.to && h('span', { className: 'rpw-soft' }, 'do: ' + x.to), x.replaces && h('strong', null, 'zastąpi istniejący, stary trafi do kosza')))));

  const Icon = ({ d }) => h('svg', { 'aria-hidden': true, width: 16, height: 16, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor',
    strokeWidth: 1.5, strokeLinecap: 'round', strokeLinejoin: 'round' }, h('path', { d }));
  const BlockIcon = ({ block }) => h('span', { className: 'rpw-icon', style: { '--tone': TONES[block && block.kind] || TONES.action } },
    h(Icon, { d: ICONS[block && block.name] || ICONS[block && block.kind] || ICONS.action }));
  const Btn = ({ main, danger, square, className, ...rest }) => h('button', { type: 'button',
    className: ['rpw-btn', main && 'rpw-main-btn', danger && 'rpw-danger', square && 'rpw-square', className].filter(Boolean).join(' '), ...rest });

  const show = (value) => {
    if (value === null || value === undefined) return '';
    if (Array.isArray(value) && value.every((x) => typeof x !== 'object')) return value.join('\n');
    return (typeof value === 'object' ? JSON.stringify(value) : String(value)).replace(/(••••••)‹[0-9a-f]{8}›/g, '$1');
  };
  const shorted = (text) => text.replace(/… \(the beginning only; (\d+) characters, (\d+) lines in total\)$/, '… (to tylko początek; całość: $1 znaków, linie: $2)').replace(/^(\d+) items: /, 'Pozycji: $1. ');
  const each = (steps, fn, parent) => (steps || []).forEach((s) => { fn(s, parent); each(s.steps, fn, s); each(s.else, fn, s); });

  /* Pole z kodem: Tab wstawia wcięcie, a Enter powtarza je z poprzedniego wiersza. Esc oddaje Tabowi zwykłą rolę. */
  const CODE = { className: 'rpw-code', spellCheck: false, autoCapitalize: 'off', autoCorrect: 'off', wrap: 'off', 'aria-description': 'Tab wstawia wcięcie. Żeby wyjść z pola klawiaturą, naciśnij Esc, a potem Tab.' };
  const codeRows = (text) => Math.min(24, Math.max(8, show(text).split('\n').length + 1));
  function codeKey(e) {
    const el = e.target; const plainKey = !e.ctrlKey && !e.metaKey && !e.altKey;
    if (e.key === 'Escape') { el.dataset.leave = '1'; return false; }
    if (plainKey && e.key === 'Tab' && !e.shiftKey && !el.dataset.leave) { e.preventDefault(); insertInto(el, '    '); return true; }
    if (e.key !== 'Tab' && e.key !== 'Shift') delete el.dataset.leave;
    if (plainKey && e.key === 'Enter') {
      const line = el.value.slice(0, el.selectionStart).split('\n').pop();
      e.preventDefault(); insertInto(el, '\n' + /^\s*/.exec(line)[0] + (/:\s*$/.test(line) ? '    ' : '')); return true;
    }
    return false;
  }
  function insertInto(el, text) {
    const at = [el.selectionStart, el.selectionEnd];
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement : HTMLInputElement;
    el.focus();
    Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, el.value.slice(0, at[0]) + text + el.value.slice(at[1]));
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.setSelectionRange(at[0] + text.length, at[0] + text.length);
  }

  /* Pole kodu, które można powiększyć na całe okno. */
  function CodeField({ label, children }) {
    const [big, setBig] = useState(false);
    return h('div', { className: big ? 'rpw-codebox is-big' : 'rpw-codebox', style: { gridColumn: '1 / -1' } },
      h('div', { className: 'rpw-row', style: { justifyContent: 'space-between' } }, h('span', { className: 'rpw-soft' }, label), h(Btn, { onClick: () => setBig(!big), 'aria-expanded': big }, big ? 'Zmniejsz' : 'Powiększ')), children);
  }

  /* Pole, które zapisuje się po wyjściu z niego. Zmiana z zewnątrz (od modelu)
     nie nadpisuje tego, co właśnie piszesz. */
  function Draft({ value, onSave, multiline, rows, code, ...rest }) {
    const [text, setText] = useState(value);
    const editing = useRef(false);
    useEffect(() => { if (!editing.current) setText(value); }, [value]);
    const save = () => {
      editing.current = false;
      if (text === value) return;
      Promise.resolve(onSave(text)).then((ok) => { if (ok === false && !editing.current) setText(value); });
    };
    return h(multiline ? 'textarea' : 'input', { ...rest, rows: multiline ? rows || Math.min(8, Math.max(1, text.split('\n').length)) : undefined, value: text,
      onFocus: () => { editing.current = true; }, onChange: (e) => { editing.current = true; setText(e.target.value); }, onBlur: save,
      onKeyDown: (e) => {
        if (code && codeKey(e)) return;
        if (e.key === 'Enter' && (!multiline || e.ctrlKey || e.metaKey)) e.target.blur();
      } });
  }

  /* Lista folderów z komputera, na którym działa silnik. */
  function FolderPicker({ files, saving, name, many, start, onPick, onClose }) {
    const [at, setAt] = useState(null);
    const [error, setError] = useState('');
    const go = (path) => api.call('folders', { path, files }).then((r) => { setAt(r); setError(''); }, (e) => setError(polish(e.message)));
    useEffect(() => { go(/[{}]/.test(start) ? '' : start); }, []);
    return h('div', { className: 'rpw-box', role: 'group', 'aria-label': files ? 'Wybór pliku' : 'Wybór folderu' },
      error && h('p', { className: 'rpw-alert' }, error),
      at && h(React.Fragment, null, h('strong', { style: { overflowWrap: 'anywhere' } }, at.path),
        h('div', { className: 'rpw-folders' },
          at.parent && h('button', { type: 'button', onClick: () => go(at.parent) }, h(Icon, { d: 'M8 13V3M4 7l4-4 4 4' }), 'Folder wyżej'),
          at.folders.map((n) => h('button', { key: n, type: 'button', onClick: () => go((at.path === '/' ? '' : at.path) + '/' + n) }, h(Icon, { d: ICONS.files }), n)),
          at.files.map((n) => h('button', { key: 'f' + n, type: 'button', onClick: () => { onPick((at.path === '/' ? '' : at.path) + '/' + n); onClose(); } }, h(Icon, { d: ICONS.log }), n)),
          at.folders.length + at.files.length === 0 && h('p', { className: 'rpw-soft' }, files ? 'Ten folder jest pusty.' : 'Nie ma tu podfolderów.'))),
      h('div', { className: 'rpw-row' }, (!files || saving || many) && h(Btn, { main: true, disabled: !at, onClick: () => { onPick(saving ? `${at.path === '/' ? '' : at.path}/${/[^/]+$/.test(start) ? start.split('/').pop() : name || 'nowy.txt'}` : at.path); onClose(); } }, 'Wybierz ten folder'), h(Btn, { onClick: onClose }, 'Anuluj')));
  }
  function FolderField({ files, saving, name, many, label, value, onPick, children }) {
    const [open, setOpen] = useState(false);
    return h('div', { className: 'rpw-wide', style: { display: 'flex', flexDirection: 'column', gap: 8 } },
      h('div', { className: 'rpw-row', style: { alignItems: 'flex-end', flexWrap: 'nowrap' } }, h('label', { className: 'rpw-grow' }, label, children),
        h(Btn, { onClick: () => setOpen(!open) }, 'Wybierz…')),
      open && h(FolderPicker, { files, saving, name, many, start: value, onPick, onClose: () => setOpen(false) }));
  }
  /* Zaznaczanie rozdziałów epuba; w polu zostają numery, np. 1,3-5. */
  const numbersOf = (text) => new Set(String(text).split(',').flatMap((p) => { const m = /^\s*(\d+)\s*(?:[-–]\s*(\d+))?\s*$/.exec(p); if (!m) return []; const out = []; for (let n = +m[1]; n <= Math.min(+(m[2] || m[1]), 5000); n++) out.push(n); return out; }));
  const rangesOf = (set) => { const out = []; for (const n of [...set].sort((a, b) => a - b)) { const last = out[out.length - 1]; if (last && last[1] === n - 1) last[1] = n; else out.push([n, n]); } return out.map(([a, b]) => (a === b ? a : `${a}-${b}`)).join(','); };
  function ChaptersField({ label, path, value, onPick, children }) {
    const [list, setList] = useState(null);
    const [error, setError] = useState('');
    const [picked, setPicked] = useState(new Set());
    const epub = /\.epub$/i.test(path) && !/[{}]/.test(path);
    useEffect(() => { setList(null); setError(''); }, [path]);
    const open = () => api.call('chapters', { path }).then((r) => { setList(r.chapters); setPicked(numbersOf(value)); setError(''); }, (e) => setError(polish(e.message)));
    const toggle = (n) => { const next = new Set(picked); if (!next.delete(n)) next.add(n); setPicked(next); };
    return h('div', { className: 'rpw-wide', style: { display: 'flex', flexDirection: 'column', gap: 8 } },
      h('div', { className: 'rpw-row', style: { alignItems: 'flex-end', flexWrap: 'nowrap' } }, h('label', { className: 'rpw-grow' }, label, children),
        epub && h(Btn, { onClick: () => (list ? setList(null) : open()) }, 'Wybierz…')),
      error && h('p', { className: 'rpw-alert' }, error),
      list && h('div', { className: 'rpw-box', role: 'group', 'aria-label': 'Wybór rozdziałów' },
        h('div', { className: 'rpw-folders' }, list.map((c, i) => h('label', { key: i, className: 'rpw-check', style: { flex: 'none' } },
          h('input', { type: 'checkbox', checked: picked.has(i + 1), onChange: () => toggle(i + 1) }), h('span', null, `${i + 1}. ${c.title} `, h('span', { className: 'rpw-soft' }, `${c.chars.toLocaleString('pl')} znaków`))))),
        h('div', { className: 'rpw-row' }, h(Btn, { main: true, disabled: !picked.size, onClick: () => { onPick(rangesOf(picked)); setList(null); } }, `Wybierz (${picked.size})`),
          h(Btn, { onClick: () => { onPick(''); setList(null); } }, 'Wszystkie'), h(Btn, { onClick: () => setList(null) }, 'Anuluj'))));
  }
  /* Tabele i kolumny bazy wybranej w tym kroku. */
  function useSchema(db) {
    const [found, setFound] = useState({ tables: {} });
    const fixed = /[{}]/.test(db) ? null : db;
    const load = () => { if (fixed !== null) api.call('schema', { db: fixed }).then(setFound, (e) => setFound({ tables: {}, error: polish(e.message) })); };
    useEffect(load, [fixed]);
    return [found, load];
  }
  let lists = 0;
  function Suggest({ options, onFocus, ...rest }) {
    const [id] = useState(() => `rpw-list-${++lists}`);
    return h(React.Fragment, null, h('input', { ...rest, list: id, onFocus }), h('datalist', { id }, options.map((o) => h('option', { key: o, value: o }))));
  }
  function DatabaseField({ label, value, onPick, children }) {
    const [found, load] = useSchema(value);
    const setDefault = () => api.call('default_db', { db: value }).then(() => { onPick(''); load(); });
    return h('div', { className: 'rpw-wide', style: { display: 'flex', flexDirection: 'column', gap: 6 } },
      h(FolderField, { files: true, saving: true, name: 'baza.db', label, value, onPick }, children),
      h('div', { className: 'rpw-row rpw-soft' }, value ? h(Btn, { onClick: setDefault, disabled: /[{}]/.test(value) }, 'Ustaw jako domyślną') : `Domyślna: ${found.default || '…'}`, found.error));
  }
  function TableField({ field, args, value, onPick }) {
    const [found, load] = useSchema(show(args.db));
    const [text, setText] = useState(value);
    useEffect(() => setText(value), [value]);
    return h('label', null, field.label + (field.type === 'new_table' ? ' (nową utworzę)' : ''), h(Suggest, { options: Object.keys(found.tables), value: text, onFocus: load,
      onChange: (e) => { setText(e.target.value); if (found.tables[e.target.value]) onPick(e.target.value); }, onBlur: () => text !== value && onPick(text) }));
  }
  const OPERATORS = { '=': 'jest równe', '!=': 'jest inne niż', contains: 'zawiera', '>': 'jest większe niż', '<': 'jest mniejsze niż', '>=': 'co najmniej', '<=': 'co najwyżej', empty: 'jest puste', 'not empty': 'nie jest puste' };
  const FORMS = {
    filter: { empty: ['', '=', ''], add: 'Dodaj warunek',
      parse: (line) => { const m = /^\s*(.+?)\s*(?:(>=|<=|!=|=|>|<)\s*([^]*)|\s(contains)\s+([^]*)|\s(not empty|empty)\s*)$/.exec(line); return m ? [m[1], m[2] || m[4] || m[6], m[3] || m[5] || ''] : [line, '=', '']; },
      build: ([c, op, v]) => (c.trim() ? `${c.trim()} ${op}${/empty/.test(op) ? '' : ' ' + v}` : '') },
    mapping: { empty: ['', '=', ''], add: 'Dodaj kolumnę',
      parse: (line) => { const i = line.indexOf('='); return i < 0 ? [line, '=', line] : [line.slice(0, i).trim(), '=', line.slice(i + 1).trim()]; },
      build: ([c, , v]) => (c.trim() ? `${c.trim()} = ${v.trim() || c.trim()}` : '') },
  };
  /* Warunki filtra albo pary kolumna = pole, po jednym w wierszu. */
  function RowsField({ field, args, value, onPick, fields }) {
    const form = FORMS[field.type];
    const [found, load] = useSchema(show(args.db));
    const lines = Array.isArray(value) ? value : show(value).split('\n').filter(Boolean);
    const [rows, setRows] = useState(() => lines.map(form.parse));
    const saved = JSON.stringify(lines);
    const sent = useRef(saved);
    useEffect(() => { if (saved !== sent.current) { sent.current = saved; setRows(lines.map(form.parse)); } }, [saved]);
    const commit = (next) => { const out = next.map(form.build).filter(Boolean); const text = JSON.stringify(out); if (text !== sent.current) { sent.current = text; onPick(out); } };
    const put = (i, j, v, now) => { const next = rows.map((r, k) => (k === i ? r.map((x, l) => (l === j ? v : x)) : r)); setRows(next); if (now) commit(next); };
    const columns = Object.entries(found.tables).filter(([t]) => t.toLowerCase() === show(args.table).trim().toLowerCase()).flatMap(([, c]) => c);
    const blur = () => commit(rows);
    return h('div', { className: 'rpw-wide', style: { display: 'flex', flexDirection: 'column', gap: 6 }, role: 'group', 'aria-label': field.label },
      h('span', { className: 'rpw-soft' }, field.label),
      rows.map((r, i) => h('div', { key: i, className: 'rpw-row', style: { flexWrap: 'nowrap' } },
        h(Suggest, { 'aria-label': 'Kolumna', placeholder: 'kolumna', options: columns, value: r[0], onFocus: load, onChange: (e) => put(i, 0, e.target.value), onBlur: blur }),
        field.type === 'filter' ? h('select', { 'aria-label': 'Warunek', value: r[1], onChange: (e) => put(i, 1, e.target.value, true) }, Object.entries(OPERATORS).map(([k, t]) => h('option', { key: k, value: k }, t))) : h('span', { className: 'rpw-soft' }, 'z pola'),
        !/empty/.test(r[1]) && h(Suggest, { 'aria-label': field.type === 'filter' ? 'Wartość' : 'Pole', placeholder: field.type === 'filter' ? 'wartość' : 'pole', options: field.type === 'mapping' ? fields || [] : [], value: r[2], onChange: (e) => put(i, 2, e.target.value), onBlur: blur }),
        h(Btn, { square: true, 'aria-label': 'Usuń wiersz', style: { flex: 'none' }, onClick: () => { const next = rows.filter((_, k) => k !== i); setRows(next); commit(next); } }, '×'))),
      h(Btn, { className: 'rpw-add', onClick: () => setRows([...rows, form.empty]) }, form.add));
  }
  /* Pola listy podanej jako {nazwa}: do podpowiedzi przy kolumnach. */
  const fieldsOf = (value, hints) => { const m = /^\{([^{}.]+)\}$/.exec(show(value).trim()); const x = m && (hints || []).find((y) => y.name === m[1]); return x ? x.outputs.map(([k]) => k) : []; };
  const DB_FIELDS = { filter: RowsField, mapping: RowsField, table: TableField, new_table: TableField };
  /* Sieć perceptronu: nazwa, trafność obok najprostszej reguły, kopia i wyczyszczenie. Odświeża się sama, bo uczy się w trakcie makra. */
  function NetworkField({ label, value, onPick }) {
    const [found, setFound] = useState({ names: [] });
    const [error, setError] = useState('');
    const [text, setText] = useState(value);
    const name = /[{}]/.test(value) ? '' : value.trim();
    useEffect(() => setText(value), [value]);
    useEffect(() => {
      let alive = true;
      const load = () => document.hidden || api.call('network', { name }).then((r) => alive && setFound(r), (e) => alive && setError(polish(e.message)));
      load();
      const timer = setInterval(load, 3000);
      return () => { alive = false; clearInterval(timer); };
    }, [name]);
    const act = (what) => api.call('network', { name, do: what }).then((r) => { setFound(r); setError(''); }, (e) => setError(polish(e.message)));
    const rule = (name) => (name === 'najczęstsza odpowiedź' ? 'zawsze najczęstsza odpowiedź' : name === 'ostatnia odpowiedź' ? 'to samo, co poprzednio' : `to, co ostatnio przy takim samym wejściu „${name}”`);
    const bar = (title, share) => h('div', { className: 'rpw-row', style: { gap: 8 } }, h('span', { className: 'rpw-grow' }, title), h('span', { 'aria-hidden': true, style: { width: 90, height: 8, borderRadius: 4, background: 'var(--line)', overflow: 'hidden' } },
      h('span', { style: { display: 'block', height: '100%', width: share + '%', background: 'var(--blue)' } })), h('strong', { style: { width: 44, textAlign: 'right' } }, `${share}%`));
    const score = (s) => h(React.Fragment, null, bar('sieć', s.net), bar('najlepsza prosta reguła', s.rule), h('span', { className: 'rpw-soft' }, `Ta reguła: ${rule(s.rule_name)}.`),
      s.sure > 0 && h('span', { className: 'rpw-soft' }, `Trafność tylko przy pewnych typach (${s.sure}): ${s.sure_right}%.`));
    return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 8 } },
      h('label', null, label, h(Suggest, { options: found.names || [], value: text, onChange: (e) => setText(e.target.value), onBlur: () => text !== value && onPick(text) })),
      name && !found.exists && h('span', { className: 'rpw-soft' }, 'Ta sieć jeszcze niczego się nie nauczyła.'),
      found.exists && h('div', { className: 'rpw-box', role: 'group', 'aria-label': 'Czego nauczyła się sieć' },
        found.file && h(React.Fragment, null, h('span', { style: { overflowWrap: 'anywhere' } }, `Z pliku ${found.file.name}, przykładów: ${found.file.rows}. Sprawdzian na nieznanych (${found.file.tested}):`), score(found.file)),
        found.checked > 0 ? h(React.Fragment, null, h('span', null, `Twoich odpowiedzi: ${found.taught}. Trafność na ostatnich ${found.checked}:`), score(found)) : h('span', { className: 'rpw-soft' }, 'Nie ma jeszcze odpowiedzi od Ciebie.'),
        found.checked > 0 && found.checked < 30 ? h('span', { className: 'rpw-soft' }, 'To jeszcze za mało odpowiedzi, żeby ufać tym liczbom.')
          : found.checked > 0 && found.rule >= found.net && h('span', { className: 'rpw-warn' }, 'Prosta reguła jest tu nie gorsza, więc sieć na razie nic nie dodaje.')),
      name && h('div', { className: 'rpw-row' }, found.exists && h(Btn, { onClick: () => act('copy') }, 'Zapisz kopię'),
        found.copy && h(Btn, { onClick: () => act('restore'), title: new Date(found.copy * 1000).toLocaleString('pl') }, 'Przywróć kopię'),
        found.exists && h(Btn, { danger: true, onClick: () => act('clear') }, 'Zapomnij wszystko'),
        found.undo && h(Btn, { onClick: () => act('undo') }, 'Cofnij')),
      error && h('p', { className: 'rpw-alert' }, error));
  }
  /* Przykłady układów: pod każdym układem miniatury okien i przycisk, który dodaje to, co teraz widać. */
  function LayoutsField({ label, value, options, ctx, step, onPick }) {
    const [found, setFound] = useState({ names: [], examples: [] });
    const [busy, setBusy] = useState('');
    const [error, setError] = useState('');
    const [text, setText] = useState(value);
    const name = /[{}]/.test(value) ? '' : value.trim();
    useEffect(() => setText(value), [value]);
    const call = (args) => api.call('layouts', { name, ...args }).then((r) => { setFound(r); setError(''); }, (e) => setError(polish(e.message)));
    useEffect(() => { call({}); }, [name]);
    const add = (layout) => {
      setBusy(layout); setError('');
      api.call('look', { macro: ctx.macro, step, back: title() }).then((r) => call({ do: 'add', layout, shot: r.shot }), (e) => setError(polish(e.message))).then(() => setBusy(''));
    };
    const same = (a, b) => a.toLowerCase() === b.toLowerCase();
    const wanted = (Array.isArray(options) ? options : show(options).split('\n')).map((o) => show(o).trim()).filter((o, i, all) => o && !/[{}]/.test(o) && all.findIndex((x) => same(x, o)) === i);
    const rest = [...new Set(found.examples.map((e) => e.layout))].filter((l) => !wanted.some((o) => same(o, l)));
    const row = (layout, known) => {
      const mine = found.examples.filter((e) => same(e.layout, layout));
      return h('div', { key: layout, role: 'group', 'aria-label': `Przykłady układu ${layout}`, style: { display: 'flex', flexDirection: 'column', gap: 6 } },
        h('div', { className: 'rpw-row' }, h('strong', { className: 'rpw-grow' }, layout), h('span', { className: 'rpw-soft' }, known ? `przykłady: ${mine.length}` : 'nie ma takiego wyjścia'),
          known && h(Btn, { onClick: () => add(layout), disabled: !!busy }, busy === layout ? 'Robię zrzut…' : 'Dodaj to, co widać')),
        mine.length > 0 && h('div', { className: 'rpw-row', style: { gap: 6 } }, mine.map((e, i) => h('span', { key: e.id, style: { position: 'relative', display: 'inline-flex' } },
          h(EngineImage, { query: { layouts: name, example: e.id }, alt: `Przykład ${i + 1} układu ${layout}`, title: new Date(e.t * 1000).toLocaleString('pl'), style: { width: 104, height: 66, objectFit: 'cover', objectPosition: 'top', borderRadius: 6, border: '1px solid var(--line)' } }),
          h(Btn, { square: true, 'aria-label': `Usuń przykład ${i + 1} układu ${layout}`, style: { position: 'absolute', top: 2, right: 2, minWidth: 0, width: 22, height: 22, minHeight: 0, padding: 0 }, onClick: () => call({ do: 'remove', example: e.id }) }, '×')))));
    };
    return h('div', { className: 'rpw-wide', style: { display: 'flex', flexDirection: 'column', gap: 8 } },
      h('label', null, label, h(Suggest, { options: found.names || [], value: text, onChange: (e) => setText(e.target.value), onBlur: () => text !== value && onPick(text) })),
      name && options !== undefined && h('div', { className: 'rpw-box', role: 'group', 'aria-label': 'Przykłady' },
        wanted.length ? h('span', { className: 'rpw-soft' }, 'Otwórz w oknie stronę z danym układem, przewiń na górę i dodaj. Najlepiej po 3 różne strony.') : h('span', { className: 'rpw-soft' }, 'Najpierw wpisz wyżej nazwy układów.'),
        wanted.map((l) => row(l, true)), rest.map((l) => row(l, false))),
      error && h('p', { className: 'rpw-alert' }, error));
  }
  function ModelField({ label, url, value, onPick }) {
    const [list, setList] = useState(null);
    const [error, setError] = useState('');
    const [where, setWhere] = useState({});
    const load = () => api.call('models', { url }).then((r) => { setList(r.models); setWhere(r); setError(''); }, (e) => { setList([]); setWhere({}); setError(polish(e.message)); });
    const setDefault = (address) => api.call('default_llm', { url: address }).then(load, (e) => setError(polish(e.message)));
    useEffect(() => { load(); }, [url]);
    const known = (list || []).some((m) => m.name === value);
    return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 } }, h('label', null, label,
      h('select', { value, onChange: (e) => onPick(e.target.value), onFocus: () => { if (error) load(); } },
        h('option', { value: '' }, list && list.some((m) => m.loaded) ? `załadowany: ${list.find((m) => m.loaded).title}` : list && list.length === 1 ? `załadowany: ${list[0].title}` : 'załadowany'),
        value && !known && h('option', { value }, value),
        (list || []).map((m) => h('option', { key: m.name, value: m.name }, m.title + (m.loaded ? ' (załadowany)' : ''))))),
    where.url && h('div', { className: 'rpw-row rpw-soft' }, `Serwer: ${where.url}`,
      where.url !== where.default && h(Btn, { onClick: () => setDefault(where.url) }, 'Ustaw jako domyślny'),
      where.default && !url && h(Btn, { onClick: () => setDefault('') }, 'Szukaj automatycznie')),
    error && h('p', { className: 'rpw-soft' }, error));
  }
  const visible = (field, args, fields) => !field.graph_only && (!field.when || Object.entries(field.when).every(([name, values]) => values.includes(args[name] === undefined ? fields.find((f) => f.name === name).default : args[name])));
  /* Próba kroku na jednym elemencie. */
  function TryStep({ macro, step }) {
    const [state, setState] = useState(null);
    const go = () => { setState({ busy: true }); api.call('try', { macro, step }).then((r) => setState(r), (e) => setState({ error: polish(e.message) })); };
    return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 8 } },
      h('div', { className: 'rpw-row' }, h(Btn, { onClick: go, disabled: !!(state && state.busy) }, state && state.busy ? 'Próbuję…' : 'Wypróbuj'), h('span', { className: 'rpw-soft' }, 'Bez uruchamiania makra. W pętli na pierwszym elemencie.')),
      state && state.error && h('p', { className: 'rpw-alert' }, state.error),
      state && !state.busy && !state.error && h('pre', { className: 'rpw-out', 'aria-label': 'Wynik próby' }, state.view || shorted(show(state.output))));
  }
  /* Klocek na tym, co teraz widać: wynik i ramka w znalezionym miejscu. */
  const LOOKS = ['recognize', 'layout', 'has_picture'];
  function TryLook({ macro, step }) {
    const [state, setState] = useState(null);
    const go = () => {
      setState({ busy: true });
      api.call('do', { macro, step: { block: step.block, args: step.args }, save: false, back: title() })
        .then((r) => setState(r.did.ok ? r.did : { error: polish(r.did.error) }), (e) => setState({ error: polish(e.message) }));
    };
    return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 8 } },
      h('div', { className: 'rpw-row' }, h(Btn, { onClick: go, disabled: !!(state && state.busy) }, state && state.busy ? 'Porównuję…' : 'Wypróbuj na oknie'), h('span', { className: 'rpw-soft' }, 'Porówna z tym, co teraz widać, bez uruchamiania makra.')),
      state && state.error && h('p', { className: 'rpw-alert' }, state.error),
      state && state.ok && h('div', { className: 'rpw-out', 'aria-label': 'Wynik próby' }, state.view),
      state && state.shot && h(EngineImage, { query: { shot: state.shot }, alt: 'Znalezione miejsce w zielonej ramce' }));
  }
  /* Nazwy do wstawienia w ostatnio używane pole. */
  const typed = (kind) => h('span', { className: 'rpw-soft' }, ' ' + (KINDS[kind] || kind));
  function Hints({ hints, field, fields, best }) {
    if (!hints.length) return null;
    const now = fields.find((f) => f.name === field.name);
    const wanted = (now && (now.type === 'long' && 'long' || now.type)) || '';
    const good = best[wanted] || [];
    const insert = (text) => {
      const el = field.current;
      if (el && el.isConnected) insertInto(el, text);
    };
    const inCode = !!now && now.type === 'python';      // w kodzie nazwa stoi bez klamer
    const nameIn = (name, key) => (inCode ? name + (key ? `["${key}"]` : '') : `{${name}${key ? '.' + key : ''}}`);
    const chip = (text, label) => h('button', { key: text, type: 'button', className: 'rpw-chip', title: 'Wstaw ' + text, disabled: now && ['spot', 'patch', 'choice', 'window'].includes(now.type), onMouseDown: (e) => e.preventDefault(), onClick: () => insert(text) }, label);
    return h('div', { className: 'rpw-soft', style: { display: 'flex', flexDirection: 'column', gap: 6 } }, now && good.length ? `Kliknij, żeby wstawić w pole „${now.label}” (★ pasuje najlepiej):` : 'Kliknij, żeby wstawić w pole:',
      h('div', { className: 'rpw-row', style: { gap: 5 } }, [...hints].sort((a, b) => good.includes(b.kind) - good.includes(a.kind)).map((x) => chip(nameIn(x.name), h(React.Fragment, null, good.includes(x.kind) ? '★ ' : '', nameIn(x.name), typed(x.kind))))),
      hints.filter((x) => x.outputs.length).map((x) => h('details', { key: x.name }, h('summary', null, `Pola z {${x.name}}`),
        h('div', { className: 'rpw-row', style: { gap: 5, marginTop: 6 } }, x.outputs.map(([key, label]) => chip(nameIn(x.name, key), label))))));
  }
  function useLast() {
    const ref = useRef(null); const [name, setName] = useState('');
    ref.name = name;
    ref.onFocus = (e) => { if (/^(TEXTAREA|INPUT)$/.test(e.target.tagName) && e.target.type !== 'checkbox') { ref.current = e.target; const at = e.target.closest('[data-field]'); setName(at ? at.dataset.field : ''); } };
    return ref;
  }
  const Field = ({ name, children }) => h('div', { className: 'rpw-field', 'data-field': name }, children);
  /* Co klocek dostaje i co daje. */
  function Io({ block, name }) {
    const g = block.gives; const fields = Object.entries(block.outputs);
    if (!g && !block.fields.length) return null;
    return h('dl', { className: 'rpw-io', style: { margin: 0 } }, block.fields.length > 0 && h('dt', null, 'Dostaje'), block.fields.length > 0 && h('dd', null, block.fields.filter((f) => !f.advanced).map((f) => `${f.label.replace(/ \(.*\)$/, '')} (${TAKES[f.type] || 'tekst'})`).join(', ')),
      h('dt', null, 'Daje'), h('dd', null, !g ? 'nic, tylko wykonuje' : h(React.Fragment, null, name ? h('strong', null, `{${name}}: `) : '', KINDS[g.kind], h('span', { className: 'rpw-soft' }, fields.length ? `, pola: ${fields.map(([, l]) => l).join(', ')}` : `, np. ${g.example}`))));
  }
  const isOn = (value) => value === true || /^(true|yes|tak|1)$/i.test(String(value));

  function FieldInput({ field, value, onSave, args, hints, ctx, step }) {
    if (field.type === 'spot' || field.type === 'patch') return h(SpotField, { field, value, ctx, step, onPick: onSave });
    if (field.type === 'window') return h(WindowField, { label: field.label, value, onPick: (v, typing) => typing || onSave(v) });
    const required = field.required ? '' : ' (można pominąć)';
    if (field.type === 'choice') {
      return h('label', null, field.label, h('select', { value: value === undefined ? field.default || '' : value, onChange: (e) => onSave(e.target.value) },
        field.choices.map((c) => h('option', { key: c.value, value: c.value }, c.label))));
    }
    if (field.type === 'flag' && !/\{/.test(String(value))) {
      return h('label', { className: 'rpw-check' }, h('input', { type: 'checkbox', checked: isOn(value === undefined ? field.default : value), onChange: (e) => onSave(e.target.checked) }), field.label);
    }
    if (DB_FIELDS[field.type]) return h(DB_FIELDS[field.type], { field, args, value: value === undefined ? '' : field.type === 'table' || field.type === 'new_table' ? show(value) : value, onPick: onSave, fields: fieldsOf(args.rows, hints) });
    if (field.type === 'database') return h(DatabaseField, { label: field.label + ' (puste = domyślna)', value: show(value), onPick: onSave }, h(Draft, { value: show(value), onSave }));
    if (field.type === 'model') return h(ModelField, { label: field.label, url: show(args.url), value: show(value), onPick: onSave });
    if (field.type === 'network') return h(NetworkField, { label: field.label, value: show(value), onPick: onSave });
    if (field.type === 'layouts') return h(LayoutsField, { label: field.label, value: show(value), options: field.blank ? undefined : args.options || '', ctx, step, onPick: onSave });
    if (field.type === 'chapters') {
      return h(ChaptersField, { label: field.label, path: show(args.path), value: show(value), onPick: onSave }, h(Draft, { value: show(value), onSave }));
    }
    if (field.type === 'files') {
      return h(FolderField, { files: true, many: true, label: field.label, value: '', onPick: (v) => onSave([show(value), v].filter(Boolean).join('\n')) },
        h(Draft, { value: show(value), onSave, multiline: true, rows: 3, placeholder: 'Jedna ścieżka w wierszu albo {pliki}' }));
    }
    if (['folder', 'file', 'new_file'].includes(field.type)) {
      return h(FolderField, { files: field.type !== 'folder', saving: field.type === 'new_file', label: field.label, value: show(value), onPick: onSave }, h(Draft, { value: show(value), onSave }));
    }
    if (PAGE_FIELDS.includes(field.type)) return h(PageElementField, { field, onPick: onSave }, h(Draft, { value: show(value === undefined ? field.default : value), onSave }));
    if (field.type === 'python') return h(CodeField, { label: field.label }, h(Draft, { ...CODE, 'aria-label': field.label, value: show(value), onSave, multiline: true, rows: codeRows(value), code: true }));
    return h('label', null, field.label + required, h(Draft, { value: show(value === undefined ? field.default : value), onSave,
      multiline: field.type !== 'number', rows: field.type === 'list' ? 4 : undefined,
      placeholder: field.type === 'list' ? 'Jedna pozycja w wierszu' : undefined }));
  }

  /* Dodawanie klocka: wybór z listy, a gdy potrzebuje danych, krótki formularz. */
  /* „Kliknij” w stałe miejsce okna: ten sam klocek, ale na liście osobno, żeby było go widać. */
  const AT_PLACE = 'Kliknij w miejsce';
  const atPlace = (name, args) => name === 'click' && !!args.at && !!(args.at.place || args.at.fixed);
  function AddBox({ blocks, hints, where, onAdd, onClose, ctx, at, place }) {
    const [block, setBlock] = useState(null);
    const [args, setArgs] = useState({});
    const [saveAs, setSaveAs] = useState('');
    const last = useLast();
    const pick = (b, given) => {
      if (given) setArgs(given);
      if (b.fields.some((f) => f.required) || b.name === 'set' || b.name === 'start') { setBlock(b); let name = b.gives && b.gives.auto ? b.gives.name : ''; for (let n = 2; name && ctx.names[name]; n++) name = b.gives.name + n; setSaveAs(name); }
      else onAdd({ block: b.name }).then((ok) => ok && onClose());
    };
    if (!block) {
      blocks = blocks.filter((b) => (b.name !== 'start' || !ctx.hasStart) && (b.name !== 'allow_ahead' || !ctx.hasAhead));
      return h('div', { className: 'rpw-box' },
        h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-grow rpw-soft' }, where), h(Btn, { onClick: onClose }, 'Zamknij')),
        ctx.record && h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-soft' }, 'Możesz też nagrać kroki w to miejsce:'), h(Btn, { onClick: () => { onClose(); ctx.record(place); } }, 'Nagraj na podglądzie'), h(Btn, { onClick: () => { onClose(); ctx.live(place); } }, 'Nagraj w programie')),
        [...new Set(blocks.map((b) => b.group))].map((group) => h(React.Fragment, { key: group }, h('strong', null, group),
          h('div', { className: 'rpw-palette' }, blocks.filter((b) => b.group === group).flatMap((b) => (b.name === 'click' ? [[b, b.title], [b, AT_PLACE, { at: { place: [50, 50] } }]] : [[b, b.title]])).map(([b, name, given]) => h(Btn, { key: name, 'aria-label': name, onClick: () => pick(b, given) }, h(BlockIcon, { block: b }), h('span', { style: { textAlign: 'left' } }, name, given && h('span', { className: 'rpw-soft', style: { fontSize: 12, display: 'block' } }, 'bez sprawdzania obrazu'), b.gives && h('span', { className: 'rpw-soft', style: { fontSize: 12, display: 'block' } }, KINDS[b.gives.kind]))))))));
    }
    const missing = block.fields.some((f) => f.required && !String(args[f.name] === undefined ? '' : args[f.name]).trim()) || (block.name === 'set' && !saveAs.trim());
    const submit = (e) => {
      e.preventDefault();
      if (!missing) onAdd({ block: block.name, args, save_as: saveAs.trim() }).then((ok) => ok && onClose());
    };
    return h('form', { className: 'rpw-box', onSubmit: submit, onFocus: last.onFocus },
      h('div', { className: 'rpw-row' }, h(BlockIcon, { block }), h('strong', { className: 'rpw-grow' }, atPlace(block.name, args) ? AT_PLACE : block.title)), h(Help, { block }), h(NeedsExtension, { block }), h(Io, { block, name: saveAs }),
      h('div', { className: 'rpw-fields' }, block.fields.filter((f) => !f.advanced && visible(f, args, block.fields)).map((f, i) => h(Field, { key: f.name, name: f.name }, ((() => {
        const set = (e) => setArgs({ ...args, [f.name]: e.target.value });
        const now = args[f.name] === undefined ? show(f.default) : args[f.name];
        if (f.type === 'spot' || f.type === 'patch') return h(SpotField, { key: f.name, field: f, value: args[f.name], ctx, step: at, onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) });
        if (f.type === 'window') return h(WindowField, { key: f.name, label: f.label, value: args[f.name] || '', onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) });
        if (f.type === 'flag') return h('label', { key: f.name, className: 'rpw-check' }, h('input', { type: 'checkbox', checked: isOn(args[f.name] === undefined ? f.default : args[f.name]), onChange: (e) => setArgs({ ...args, [f.name]: e.target.checked }) }), f.label);
        if (DB_FIELDS[f.type]) return h(DB_FIELDS[f.type], { key: f.name, field: f, args, value: args[f.name] === undefined ? '' : args[f.name], onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })), fields: fieldsOf(args.rows, hints) });
        if (f.type === 'database') return h(DatabaseField, { key: f.name, label: f.label + ' (puste = domyślna)', value: now, onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) }, h('input', { value: now, onChange: set }));
        if (f.type === 'model') return h(ModelField, { key: f.name, label: f.label, value: now, onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) });
        if (f.type === 'chapters') return h(ChaptersField, { key: f.name, label: f.label, path: args.path || '', value: now, onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) }, h('input', { value: now, onChange: set }));
        if (f.type === 'files') return h(FolderField, { key: f.name, files: true, many: true, label: f.label, value: '', onPick: (v) => setArgs({ ...args, [f.name]: [now, v].filter(Boolean).join('\n') }) },
          h('textarea', { rows: 3, value: now, onChange: set, autoFocus: i === 0, placeholder: 'Jedna ścieżka w wierszu albo {pliki}' }));
        if (['folder', 'file', 'new_file'].includes(f.type)) return h(FolderField, { files: f.type !== 'folder', saving: f.type === 'new_file', key: f.name, label: f.label, value: now, onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) }, h('input', { value: now, onChange: set, autoFocus: i === 0 }));
        if (PAGE_FIELDS.includes(f.type)) return h(PageElementField, { key: f.name, field: f, onPick: (v) => setArgs((old) => ({ ...old, [f.name]: v })) }, h('input', { value: now, onChange: set, autoFocus: i === 0 }));
        if (f.type === 'python') return h(CodeField, { key: f.name, label: f.label }, h('textarea', { ...CODE, 'aria-label': f.label, rows: codeRows(now), value: now, onChange: set, onKeyDown: codeKey, autoFocus: i === 0 }));
        return h('label', { key: f.name }, f.label, f.type === 'choice'
          ? h('select', { value: now, onChange: set }, f.choices.map((c) => h('option', { key: c.value, value: c.value }, c.label)))
          : ['list', 'long', 'sql', 'bash'].includes(f.type) ? h('textarea', { rows: 4, value: now, onChange: set, autoFocus: i === 0, placeholder: f.type === 'list' ? 'Jedna pozycja w wierszu' : undefined })
            : h('input', { value: now, onChange: set, autoFocus: i === 0 }));
      })()))), (block.gives || block.name === 'set') && h('label', null, block.name === 'set' ? 'Pod nazwą' : 'Zapamiętaj wynik jako', h('input', { placeholder: block.name === 'set' ? undefined : 'np. wynik', value: saveAs, onChange: (e) => setSaveAs(e.target.value) }))),
      block.fields.length > 0 && h(Hints, { hints, field: last, fields: block.fields, best: ctx.best }),
      h('div', { className: 'rpw-row' }, h(Btn, { main: true, type: 'submit', disabled: missing }, 'Dodaj'), h(Btn, { onClick: () => { setBlock(null); setArgs({}); } }, 'Wróć')));
  }

  /* Obraz z silnika jako <img>: zrzut albo wycinek elementu. */
  function EngineImage({ query, ...rest }) {
    const [url, setUrl] = useState(null);
    const key = JSON.stringify(query);
    useEffect(() => {
      let alive = true; let made = null;
      api.image(query).then((blob) => { if (alive) { made = URL.createObjectURL(blob); setUrl(made); } }, () => alive && setUrl(null));
      return () => { alive = false; if (made) URL.revokeObjectURL(made); };
    }, [key]);
    return url ? h('img', { src: url, draggable: false, ...rest }) : null;
  }
  /* Zrzut, na którym klikasz element. Klik oddaje punkt w pikselach zrzutu. */
  function Look({ shot, busy, label, onPoint, mark }) {
    const click = (e) => {
      const img = e.currentTarget.querySelector('img'); if (!img || !e.clientX) return;
      const r = img.getBoundingClientRect(); const x = (e.clientX - r.left) / r.width; const y = (e.clientY - r.top) / r.height;
      if (x >= 0 && x < 1 && y >= 0 && y < 1) onPoint({ shot, x: Math.round(x * img.naturalWidth), y: Math.round(y * img.naturalHeight) }, { x, y });
    };
    return h('button', { type: 'button', className: 'rpw-look', disabled: busy, 'aria-label': label, onClick: click }, h(EngineImage, { query: { shot }, alt: '' }),
      mark && h('i', { style: { left: mark.x * 100 + '%', top: mark.y * 100 + '%' } }));
  }
  /* Obraz na całe okno, bo w panelu małych elementów nie da się trafić. */
  function Big({ title, hint, onClose, children }) {
    const [zoom, setZoom] = useState(0);            // 0 = cały obraz widoczny
    const box = useRef(null);
    useEffect(() => { box.current.focus(); }, []);
    useEffect(() => { const img = box.current.querySelector('.rpw-look img'); if (img) img.parentElement.style.setProperty('--w', zoom ? `${img.naturalWidth * zoom}px` : 'auto'); }, [zoom]);
    return h('div', { ref: box, className: 'rpw-big', role: 'dialog', 'aria-modal': true, 'aria-label': title, tabIndex: -1, onKeyDown: (e) => { e.stopPropagation(); if (e.key === 'Escape') onClose(); },
      style: zoom ? {} : { '--mw': 'calc(100vw - 40px)', '--mh': 'calc(100vh - 100px)' } },
    h('div', { className: 'rpw-row' }, h('strong', null, title), h('span', { className: 'rpw-soft rpw-grow' }, hint), [[0, 'Całość'], [1, '100%'], [2, '200%'], [3, '300%']].map(([z, t]) => h(Btn, { key: z, 'aria-pressed': zoom === z, onClick: () => setZoom(z) }, t)), h(Btn, { onClick: onClose }, 'Zamknij')),
    h('div', { className: 'rpw-big-view' }, children));
  }
  /* Zrzut, na którym przeciągasz ramkę. */
  function Frame({ shot, label, onPoint }) {
    const [box, setBox] = useState(null);
    const from = useRef(null);
    const at = (e) => { const r = e.currentTarget.querySelector('img').getBoundingClientRect(); const cut = (v) => Math.min(1, Math.max(0, v)); return { x: cut((e.clientX - r.left) / r.width), y: cut((e.clientY - r.top) / r.height) }; };
    const span = (e) => { const a = from.current; const b = at(e); return { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y) }; };
    const percent = (v) => v * 100 + '%';
    return h('div', { className: 'rpw-look', role: 'group', 'aria-label': label, style: { touchAction: 'none', userSelect: 'none' },
      onPointerDown: (e) => { if (e.button || !e.currentTarget.querySelector('img')) return; from.current = at(e); e.currentTarget.setPointerCapture(e.pointerId); setBox(null); },
      onPointerMove: (e) => from.current && setBox(span(e)),
      onPointerUp: (e) => { if (!from.current) return; const b = span(e); const img = e.currentTarget.querySelector('img'); from.current = null; onPoint({ shot, x: Math.round(b.x * img.naturalWidth), y: Math.round(b.y * img.naturalHeight), w: Math.round(b.w * img.naturalWidth), h: Math.round(b.h * img.naturalHeight) }); } },
      h(EngineImage, { query: { shot }, alt: '' }),
      box && h('b', { className: 'rpw-frame', style: { left: percent(box.x), top: percent(box.y), width: percent(box.w), height: percent(box.h) } }));
  }
  const title = () => document.title;
  /* Pole „element”: miniatura wycinka i wskazywanie na świeżym zrzucie. */
  function SpotField({ field, value, ctx, step, onPick }) {
    const [shot, setShot] = useState(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const look = () => { setBusy(true); setError(''); api.call('look', { macro: ctx.macro, step, back: title() }).then((r) => { setShot(r.shot); setBusy(false); }, (e) => { setError(polish(e.message)); setBusy(false); }); };
    const [image, setImage] = useState(false);      // przełączono na „Ten obraz”, ale jeszcze nie wskazano
    const place = !image && !!value && !!(value.place || value.fixed);
    const frame = field.type === 'patch'; const canPlace = !field.when && !frame && field.name !== 'beside';            // „Czekaj na element” musi mieć co rozpoznać
    const point = (at) => Promise.resolve(onPick(place ? { ...at, fixed: true } : at)).then((ok) => { if (ok !== false) { setShot(null); setImage(false); } });
    return h('div', { className: 'rpw-wide', style: { display: 'flex', flexDirection: 'column', gap: 6 }, role: 'group', 'aria-label': field.label },
      h('span', { className: 'rpw-soft' }, field.label + (field.required ? '' : ' (można pominąć)')),
      canPlace && h('div', { className: 'rpw-tabs', style: { alignSelf: 'flex-start' } },
        h('button', { type: 'button', 'aria-pressed': !place, onClick: () => { if (place) { setImage(true); look(); } } }, 'Ten obraz'),
        h('button', { type: 'button', 'aria-pressed': !!place, onClick: () => { setImage(false); if (!place && !(value && (value.place || value.fixed))) onPick({ place: (value && value.was) || [50, 50] }); } }, 'Stałe miejsce w oknie')),
      place && h('span', { className: 'rpw-soft' }, 'Makro nie sprawdza, co tu jest. Dobre dla zdjęć, które na każdej karcie są inne.'),
      h('div', { className: 'rpw-row' }, place && value.place && h(PlaceField, { value, onPick }), value && value.near && h('span', { className: 'rpw-soft' }, 'Pole obok:'), value && value.anchor ? h(EngineImage, { query: { anchor: value.anchor }, className: 'rpw-anchor', alt: 'Wskazany element' }) : value && !value.place && !image ? h('span', null, value.fixed ? 'Miejsce wskazane na obrazie' : 'Wskazany') : null,
        h(Btn, { onClick: look, disabled: busy }, busy ? 'Robię zrzut…' : value && !place && !image ? 'Wskaż inny' : 'Wskaż na obrazie'),
        value && !field.required && h(Btn, { onClick: () => onPick('') }, 'Usuń wskazanie'), shot && h(Btn, { onClick: () => setShot(null) }, 'Zamknij obraz')),
      error && h('p', { className: 'rpw-alert' }, error), shot && h(Big, { title: field.label, hint: !frame ? 'Kliknij element na obrazie.' : field.blank ? 'Przeciągnij myszą ramkę wokół miejsca, na które makro ma patrzeć.' : 'Przeciągnij myszą ramkę wokół napisu. Nie musi być dokładna, ale bez sąsiednich słów.', onClose: () => setShot(null) },
        h(frame ? Frame : Look, { shot, label: frame ? 'Zaznacz ramką na obrazie' : 'Kliknij element na obrazie', onPoint: point })));
  }
  /* Zdjęcie na każdej karcie jest inne, więc zamiast obrazu można zapamiętać miejsce w oknie. */
  function PlaceField({ value, onPick }) {
    const [at, setAt] = useState(value.place.map(String));
    useEffect(() => setAt(value.place.map(String)), [value.place.join()]);
    const save = () => { const next = at.map((v) => Math.min(100, Math.max(0, parseFloat(v.replace(',', '.')) || 0))); if (next.join() !== value.place.join()) onPick({ place: next }); };
    return ['Od lewej (%)', 'Od góry (%)'].map((label, i) => h('label', { key: label }, label, h('input', { inputMode: 'decimal', value: at[i], style: { width: 90 }, onChange: (e) => setAt(at.map((v, j) => (j === i ? e.target.value : v))), onBlur: save, onKeyDown: (e) => e.key === 'Enter' && save() })));
  }
  const nameOf = (value) => (value && typeof value === 'object' && 'name' in value ? value.name : show(value));
  const plain = (t) => t.replace(/[{}]/g, '$&$&');      // w ustawieniach {x} to odwołanie do wyniku
  const picked = (w, name) => ({ name: name || plain(shortTitle(w.title)), id: w.id.replace(/[{}]/g, ''), title: plain(w.title), app: w.app });
  /* Z listy zapisujemy nazwę programu i samo okno: tytuł przeglądarki zmienia się z każdą kartą. */
  function WindowField({ label, value, onPick }) {
    const [list, setList] = useState([]);
    const saved = nameOf(value);
    const [text, setText] = useState(saved);
    useEffect(() => setText(saved), [saved]);
    const load = () => api.call('windows', {}).then((r) => setList(r.windows), () => {});
    useEffect(() => { load(); }, []);
    // poprawka nazwy nie gubi wskazanego okna, dopóki to nadal może być ono
    const typed = (t) => {
      const w = value && value.id && list.find((x) => x.id.replace(/[{}]/g, '') === value.id);
      return w && (w.title.toLowerCase().includes(t.trim().toLowerCase()) || w.app.toLowerCase() === t.trim().toLowerCase()) ? { ...value, name: t } : t;
    };
    const now = value && value.id && list.find((x) => x.id.replace(/[{}]/g, '') === value.id);
    return h('label', null, label, h(Suggest, { options: list.map((w) => w.title), value: text, onFocus: load, onChange: (e) => { const w = list.find((x) => x.title === e.target.value); setText(w ? nameOf(picked(w)) : e.target.value); onPick(w ? picked(w) : typed(e.target.value), !w); }, onBlur: () => text !== saved && onPick(typed(text)) }),
      h('span', { className: 'rpw-soft' }, value && value.id ? `Makro trzyma się wskazanego okna, także po zmianie karty. ${now ? `Teraz: ${now.title}` : `Ostatnio: ${value.title.replace(/([{}])\1/g, '$1')}`}` : 'Wybierz okno z listy, a makro znajdzie je także po zmianie karty.'));
  }

  /* Klikanie na podglądzie: każdy ruch dzieje się naprawdę i zapisuje się jako klocek. */
  const TOOLS = [['left', 'Kliknij'], ['double', 'Kliknij 2 razy'], ['right', 'Prawy przycisk'], ['paste', 'Wklej tekst'], ['copy', 'Kopiuj'], ['drag', 'Przeciągnij'], ['wait', 'Czekaj na element']];
  const TOOL_HELP = { left: 'Kliknij element na obrazie.', double: 'Kliknij element na obrazie.', right: 'Kliknij element na obrazie, a pokaże się jego menu.', paste: 'Wpisz tekst albo {nazwę wyniku}, a potem kliknij pole na obrazie.',
    copy: 'Kliknij na obrazie to, co kopiuje, na przykład przycisk „Kopiuj”, albo użyj Ctrl+C na zaznaczeniu.', drag: 'Kliknij początek, a potem koniec.', wait: 'Kliknij element, na który makro ma czekać.' };
  const shortTitle = (t) => { const parts = t.split(/ [-–—] /); return parts[parts.length - 1]; };
  const LIVE_KEYS = [['f8', 'kliknij'], ['f9', 'kliknij i zapamiętaj to, co się skopiuje'], ['f10', 'czekaj, aż ten element się pojawi'], ['f7', 'kliknij prawym przyciskiem'], ['f5', 'kliknij w to miejsce okna, cokolwiek tam będzie'], ['f6', 'kliknij prawym przyciskiem w to miejsce okna, nawet gdy będzie tam inne zdjęcie'], ['f11', 'cofnij ostatni nagrany krok (w programie nic się nie zmieni)']];
  /* Nagrywanie w samym programie: fokus zostaje na miejscu, więc nie zamykają się okienka rozszerzeń. */
  /* Nowo otwarte pole ma być widać, nawet gdy przycisk był daleko na dole. */
  function useShown() {
    const ref = useRef(null);
    useEffect(() => { if (ref.current) ref.current.scrollIntoView({ block: 'nearest' }); }, []);
    return ref;
  }
  const BROWSER_NAMES = { opera: 'Opera', edge: 'Edge', vivaldi: 'Vivaldi', chrom: 'Chrome' };
  /* Czy działa wtyczka z browser-extension/ i jak ją wczytać. */
  function ExtensionNote({ extension }) {
    if (!extension) return null;
    if (extension.browser) return h('p', { className: 'rpw-soft' }, `Wtyczka działa: ${BROWSER_NAMES[extension.browser] || extension.browser}. Niebieska ramka na stronie oznacza element strony. Wtedy F8 klika go bez myszy, F9 pobiera jego tekst albo obraz, a F10 na niego czeka.`);
    return h('details', { className: 'rpw-soft' }, h('summary', null, 'Nagrywaj elementy stron zamiast ich obrazów (wtyczka do Opery)'),
      h(LoadExtension, { folder: extension.folder }));
  }
  function LoadExtension({ folder }) {
    return h('ol', { style: { margin: '8px 0 0', paddingLeft: 20 } },
        h('li', null, 'Otwórz w Operze adres ', h('code', null, 'opera:extensions'), ' i włącz „Tryb dewelopera”.'),
        h('li', null, 'Kliknij „Wczytaj rozpakowane” i wybierz folder ', h('code', { style: { userSelect: 'all', overflowWrap: 'anywhere' } }, folder), '.'),
        h('li', null, 'Poczekaj chwilę, aż wtyczka się połączy. Nagrywanie w programie zacznij potem od nowa.'));
  }
  /* Klocki wtyczki bez wtyczki nic nie zrobią, więc mówimy to od razu przy klocku. */
  let extensionNow = null;
  const setExtension = (e) => { extensionNow = e; };
  function NeedsExtension({ block }) {
    if (!block || block.module !== 'my_browser' || !extensionNow) return null;
    const { browser, folder } = extensionNow;
    if (browser) return h('p', { className: 'rpw-soft' }, `Połączona przeglądarka: ${BROWSER_NAMES[browser] || browser}.`);
    return h('div', { className: 'rpw-warn' }, h('p', null, 'Wtyczka nie jest teraz połączona. Jeśli już ją masz, otwórz przeglądarkę, a połączy się w pół minuty.'),
      h('details', null, h('summary', null, 'Jak wczytać wtyczkę'), h(LoadExtension, { folder })));
  }
  /* Element strony: napis, selektor albo wskazanie w przeglądarce. */
  function PageElementField({ field, onPick, children }) {
    const [busy, setBusy] = useState(false);
    const [said, setSaid] = useState('');
    const alive = useRef(true);
    useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
    const go = () => {
      setBusy(true); setSaid('');
      api.call('pick', { which: field.type === 'read_element' ? 'read' : 'click' }).then((r) => {
        if (!alive.current) return;
        setBusy(false);
        if (r.picked) { onPick(r.picked.element); setSaid(r.picked.label ? `Wskazano: ${r.picked.label}` : 'Wskazano.'); } else setSaid('Nic nie wskazano.');
      }, (e) => { if (alive.current) { setBusy(false); setSaid(polish(e.message)); } });
    };
    return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0 } }, h('label', null, field.label, children),
      h('div', { className: 'rpw-row' }, h(Btn, { onClick: go, disabled: busy }, 'Wskaż na stronie'),
        h('span', { className: 'rpw-soft', role: 'status' }, busy ? 'Przejdź do przeglądarki i kliknij element. Esc rezygnuje.' : said)));
  }
  const PAGE_FIELDS = ['page_element', 'read_element'];
  function LiveRecorder({ live, extension, where, onStop }) {
    return h('div', { className: 'rpw-box', ref: useShown() },
      h('div', { className: 'rpw-row' }, h('strong', { className: 'rpw-grow' }, 'Nagrywanie w programie'), h(Btn, { onClick: onStop }, 'Zakończ')),
      h('p', { className: 'rpw-soft' }, 'Przejdź do programu, najedź myszą na element i naciśnij klawisz. Makro samo kliknie i zapisze klocek. Zielona ramka pokazuje element, który się zapisze, a pomarańczowa miejsce, w którym nie widać osobnego elementu. Pasek na ekranie przypomina klawisze i ostatni krok.'),
      h(ExtensionNote, { extension }),
      where && h('p', { className: 'rpw-soft' }, `${where} Zacznij od tego, jak program wygląda w tym miejscu makra, na przykład z otwartym menu.`),
      h('dl', { className: 'rpw-io' }, LIVE_KEYS.map(([k, what]) => h(React.Fragment, { key: k }, h('dt', null, h('strong', null, k.toUpperCase())), h('dd', null, live.taken.includes(k) ? `${what} (niedostępny, ten klawisz jest zajęty w KDE)` : what)))),
      live.busy && h('p', { className: 'rpw-soft', role: 'status' }, 'Zapisuję krok…'),
      live.error && h('p', { className: 'rpw-alert', role: 'alert' }, polish(live.error)));
  }
  function Recorder({ macro, place, whereIs, onClose, onLive }) {
    const [next, setNext] = useState(place);         // gdzie trafi następny klocek
    const [fixed, setFixed] = useState(false);
    const [windows, setWindows] = useState(null);
    const [shot, setShot] = useState(null);
    const [tool, setTool] = useState('left');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [text, setText] = useState('');
    const [keys, setKeys] = useState('');
    const [from, setFrom] = useState(null);
    const [mark, setMark] = useState(null);
    const list = () => api.call('windows', {}).then((r) => { setWindows(r.windows.filter((w) => !w.title.includes(title()))); setError(''); }, (e) => { setWindows([]); setError(polish(e.message)); });
    useEffect(() => {
      if (!Object.keys(place).length) { list(); return; }
      setBusy(true);
      api.call('here', { ref: macro, back: title(), ...place }).then((r) => { setBusy(false); if (r.shot) setShot(r.shot); else list(); }, (e) => { setBusy(false); list().then(() => setError(polish(e.message))); });
    }, []);
    const act = (block, args) => {
      setBusy(true); setError('');
      return api.call('do', { macro, step: { block, args }, back: title(), ...next }).then((r) => {
        setBusy(false); if (r.did.ok && Object.keys(next).length) setNext({ after: r.did.step }); setFrom(null); setMark(null);
        if (r.did.shot) setShot(r.did.shot);
        if (!r.did.ok) setError(/^can't find the element/.test(r.did.error) ? 'Nie widzę już tego elementu. Jeśli był w okienku, które się zamknęło, użyj „Nagrywaj w programie”.' : polish(r.did.error));
        return r.did.ok;
      }, (e) => { setBusy(false); setError(polish(e.message)); return false; });
    };
    const refresh = () => { setBusy(true); api.call('look', { macro, back: title() }).then((r) => { setBusy(false); setShot(r.shot); setError(''); }, (e) => { setBusy(false); setError(polish(e.message)); }); };
    const point = (at, where) => {
      setMark(where);
      if (tool === 'paste') { if (!text) { setError('Najpierw wpisz tekst do wklejenia.'); return; } act('paste', { content: text, at }); }
      else if (tool === 'copy') act('copy', { at });
      else if (tool === 'wait') act('wait_for', { at });
      else if (tool === 'drag') { if (from) act('drag', { start: from, end: at }); else setFrom(at); }
      else act('click', { at: fixed ? { ...at, fixed: true } : at, button: tool });
    };
    const start = (w) => act('window', { name: picked(w) });
    const choosing = windows !== null && !shot;
    return h('div', { className: 'rpw-box', ref: useShown() },
      h('div', { className: 'rpw-row' }, h('strong', { className: 'rpw-grow' }, 'Nagrywanie na podglądzie'),
        shot && h(Btn, { disabled: busy, onClick: () => { setShot(null); setError(''); list(); } }, 'Inne okno'), h(Btn, { onClick: onClose }, 'Zakończ')),
      whereIs(next) && h('p', { className: 'rpw-soft' }, `${whereIs(next)} Zacznij od tego, jak program wygląda w tym miejscu makra.`),
      h('p', { className: 'rpw-soft' }, choosing ? 'Wybierz okno programu. Wszystko, co klikniesz na jego obrazie, wydarzy się naprawdę i od razu zapisze się jako klocek.' : TOOL_HELP[tool]),
      choosing && h('div', { className: 'rpw-row' }, windows.map((w) => h(Btn, { key: w.id, disabled: busy, onClick: () => start(w) }, w.title)), windows.length === 0 && !error && h('span', { className: 'rpw-soft' }, 'Nie ma innych otwartych okien.'), h(Btn, { onClick: list, disabled: busy }, 'Odśwież listę')),
      h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-soft rpw-grow' }, 'Okienko rozszerzenia albo menu zamyka się, gdy klikasz tutaj? Nagrywaj wprost w programie, klawiszami.'), h(Btn, { onClick: () => onLive(next) }, 'Nagrywaj w programie')),
      shot && h('div', { className: 'rpw-row', role: 'group', 'aria-label': 'Co zrobić' }, TOOLS.map(([k, t]) => h(Btn, { key: k, className: 'rpw-tool', 'aria-pressed': tool === k, onClick: () => { setTool(k); setFrom(null); setMark(null); } }, t))),
      shot && ['left', 'double', 'right'].includes(tool) && h('label', { className: 'rpw-check' }, h('input', { type: 'checkbox', checked: fixed, onChange: (e) => setFixed(e.target.checked) }), 'W stałe miejsce okna, nawet gdy będzie tam inne zdjęcie'),
      shot && tool === 'paste' && h('label', null, 'Tekst do wklejenia', h('textarea', { rows: 2, value: text, onChange: (e) => setText(e.target.value) })),
      shot && tool === 'copy' && h('div', null, h(Btn, { disabled: busy, onClick: () => act('copy', {}) }, 'Ctrl+C na zaznaczeniu')),
      shot && h('form', { className: 'rpw-row', onSubmit: (e) => { e.preventDefault(); if (keys.trim()) act('key', { keys }).then((ok) => ok && setKeys('')); } },
        h(Btn, { disabled: busy, onClick: () => act('scroll', { direction: 'up' }) }, 'Przewiń w górę'), h(Btn, { disabled: busy, onClick: () => act('scroll', { direction: 'down' }) }, 'Przewiń w dół'),
        h('input', { 'aria-label': 'Klawisz albo skrót', placeholder: 'np. enter, ctrl+a', value: keys, onChange: (e) => setKeys(e.target.value), style: { width: 150 } }), h(Btn, { type: 'submit', disabled: busy || !keys.trim() }, 'Naciśnij'),
        h('span', { className: 'rpw-grow' }), h(Btn, { disabled: busy, onClick: refresh }, 'Odśwież obraz')),
      error && h('p', { className: 'rpw-alert', role: 'alert' }, error), busy && h('p', { className: 'rpw-soft', role: 'status' }, 'Wykonuję…'),
      shot && h(Look, { shot, busy, mark, label: 'Podgląd okna: kliknij, żeby wykonać', onPoint: point }));
  }

  /* Pomoc z configu klocka: pierwszy akapit od razu, reszta po rozwinięciu. */
  function Help({ block, open }) {
    if (!block || !block.help) return null;
    const [first, ...rest] = block.help.split('\n\n');
    return h('div', { style: { display: 'flex', flexDirection: 'column', gap: 6 } }, h('p', null, first),
      rest.length > 0 && h('details', { open: !!open }, h('summary', null, 'Więcej o tym klocku'), rest.map((t, i) => h('p', { key: i, style: { marginTop: 6 } }, t))));
  }
  function StepImage({ macro, step, stamp }) {
    const [url, setUrl] = useState(null);
    useEffect(() => {
      let alive = true; let made = null;
      api.image({ macro, step }).then((blob) => { if (alive) { made = URL.createObjectURL(blob); setUrl(made); } }, () => {});
      return () => { alive = false; if (made) URL.revokeObjectURL(made); };
    }, [macro, step, stamp]);
    return url ? h('img', { src: url, alt: 'Zrzut z tego kroku' }) : null;
  }

  function subtitle(step, block) {
    if (!block) return 'Tego klocka nie ma już w modułach';
    const a = step.args;
    const label = (f) => { const v = a[f.name] === undefined ? f.default : a[f.name]; const c = f.choices.find((x) => x.value === v); return f.type === 'spot' || f.type === 'patch' ? '' : f.type === 'flag' ? (isOn(v) ? 'tak' : 'nie') : c ? c.label : show(v).replace(/\n/g, ', '); };
    let text;
    if (step.block === 'start') text = startsBy({ keys: show(a.keys), folder: show(a.folder), pattern: show(a.pattern) }) || 'ustaw skrót albo folder';
    else if (step.block === 'allow_ahead') text = block.fields.filter((f) => isOn(a[f.name] === undefined ? f.default : a[f.name])).map((f) => AHEAD[f.name]).join(', ') || 'nic nie jest zaznaczone';
    else if (step.block === 'find_files') text = `${show(a.pattern === undefined ? '*' : a.pattern)} w ${show(a.folder)}${isOn(a.recursive === undefined ? true : a.recursive) ? ' i podfolderach' : ''}`;
    else if (step.block === 'bash') text = show(a.command);
    else if (step.block === 'python') text = show(a.code).split('\n').filter((line) => line.trim() && !/^(import |from |#|node_input|node_output)/.test(line)).slice(-1)[0] || '';
    else if (step.block === 'start_program') text = `${show(a.name)}: ${show(a.command)}`;
    else if (step.block === 'close_program') text = show(a.name);
    else if (block.module === 'db') text = step.block === 'sql' ? show(a.query) : show(a.table) + (a.filter && a.filter.length ? `: ${show(a.filter).replace(/\n/g, ', ')}` : '');
    else if (step.block === 'local_model' || step.block === 'ask_image') text = show(a.prompt).replace(/\n/g, ' ');
    else if (step.block === 'ask') text = show(a.question).replace(/\n/g, ' ') + (a.answer && a.answer !== 'text' ? ` (${a.answer === 'one_of' ? show(a.options).replace(/\n/g, ', ') : label(block.fields.find((f) => f.name === 'answer'))})` : '');
    else if (step.block === 'set_clipboard') text = show(a.content).replace(/\n/g, ' ');
    else if (step.block === 'wait_file') text = `${show(a.pattern === undefined ? '*' : a.pattern)} w ${show(a.folder)}`;
    else if (step.block === 'edit_text') text = label(block.fields.find((f) => f.name === 'do')) + (a.find ? `: ${show(a.find)}` : '');
    else if (step.block === 'seen_before' || step.block === 'mark_done') text = show(a.value) + (a.list ? `, lista ${show(a.list)}` : '');
    else if (step.block === 'ding') text = label(block.fields[0]);
    else if (step.block === 'play_file') text = show(a.path) + (isOn(a.wait === undefined ? true : a.wait) ? '' : ', w tle');
    else if (step.block === 'message') text = show(a.text).replace(/\n/g, ' ');
    else if (step.block === 'notify') text = [a.title, a.text].filter(Boolean).map(show).join(': ').replace(/\n/g, ' ');
    else if (step.block === 'watch') text = `względem ${label(block.fields.find((f) => f.name === 'since'))}, ${show(a.timeout === undefined ? 60 : a.timeout)} s`;
    else if (step.block === 'read_text') text = label(block.fields.find((f) => f.name === 'what'));
    else if (step.block === 'click') text = label(block.fields.find((f) => f.name === 'button'));
    else if (step.block === 'paste') text = show(a.content).replace(/\n/g, ' ');
    else if (step.block === 'copy') text = a.at ? '' : show(a.keys || 'ctrl+c');
    else if (step.block === 'key') text = show(a.keys) + (a.times > 1 ? `, ${a.times} razy` : '');
    else if (step.block === 'scroll') text = `${label(block.fields.find((f) => f.name === 'direction'))} o ${show(a.amount === undefined ? 5 : a.amount)}`;
    else if (step.block === 'drag') text = '';
    else if (step.block === 'pattern') text = label(block.fields.find((f) => f.name === 'source'));
    else if (step.block === 'recognize') text = show(a.pattern) + (a.similarity ? `, od ${a.similarity}%` : '') + (a.scroll > 0 ? `, przewiń najwyżej ${a.scroll} razy` : '');
    else if (step.block === 'wait_for') text = `${label(block.fields.find((f) => f.name === 'until'))}, najwyżej ${show(a.timeout === undefined ? 60 : a.timeout)} s`;
    else if (step.block === 'window') text = nameOf(a.name) + (a.name && a.name.title ? `, okno „${a.name.title.replace(/([{}])\1/g, '$1')}”` : '');
    else if (step.block === 'note') text = show(a.note) + (a.every > 1 ? `, co ${a.every} powtórzeń` : '');
    else if (step.block === 'analyze_folder') text = show(a.folder);
    else if (step.block === 'read_file') text = show(a.path) + (a.chapters ? `, rozdziały ${show(a.chapters)}` : '') + (a.lines ? `, linie ${show(a.lines)}` : '');
    else if (step.block === 'write_file') text = `${label(block.fields.find((f) => f.name === 'mode'))}: ${show(a.path)}`;
    else if (step.block === 'move_files' || step.block === 'copy_files') text = `${show(a.files).replace(/\n/g, ', ')} do ${show(a.to)}`;
    else if (step.block === 'if') {
      const [left, how, right] = block.fields.map(label);
      text = /empty/.test(a.is || '') ? `${left} ${how}` : `${left} ${how} ${right || '(puste)'}`;
    } else if (step.block === 'repeat') text = `${show(a.times === undefined ? 2 : a.times)} razy`;
    else if (step.block === 'wait') text = `${show(a.seconds === undefined ? 1 : a.seconds)} s`;
    else if (block.module === 'my_browser') text = block.fields.filter((f) => !f.advanced && f.type !== 'flag' && show(a[f.name] === undefined ? f.default : a[f.name]).trim()).map(label).join(', ');
    else text = block.fields.filter((f) => !f.graph_only).map((f) => (block.fields.length > 1 ? `${f.label}: ` : '') + label(f)).join(', ');
    if (text.length > 160) text = text.slice(0, 160) + '…';
    return text + (step.save_as ? (text ? ', ' : '') + `zapamiętaj jako {${step.save_as}}` : '');
  }

  function Steps({ steps, parent, branch, ctx }) {
    return h('div', { className: 'rpw-list' },
      steps.map((s, i) => h(Step, { key: s.id, step: s, prev: steps[i - 1], next: steps[i + 1], ctx })),
      h(AddHere, { parent, branch, ctx }));
  }

  function AddHere({ parent, branch, ctx }) {
    const [open, setOpen] = useState(false);
    const [over, setOver] = useState(false);
    const place = parent ? { inside: parent.id, branch } : {};
    if (open) return h(AddBox, { ctx, blocks: ctx.blocks, hints: ctx.hintsIn(parent), where: parent ? 'Nowy klocek trafi do środka tego klocka.' : 'Nowy klocek trafi na koniec makra.', place,
      onAdd: (step) => ctx.edit('add', { step, ...place }), onClose: () => setOpen(false) });
    return h(Btn, { className: 'rpw-add' + (over ? ' is-over' : ''), onClick: () => setOpen(true),
      onDragOver: (e) => { if (ctx.drag.current) { e.preventDefault(); setOver(true); } }, onDragLeave: () => setOver(false),
      onDrop: (e) => { e.preventDefault(); setOver(false); ctx.drop(place); } },
    parent ? 'Dodaj w środku' : 'Dodaj klocek');
  }

  function Step({ step, prev, next, ctx }) {
    const block = ctx.byName[step.block];
    const state = ctx.states[step.id] || {};
    const open = ctx.open === step.id;
    const locked = state.state === 'running';
    const [adding, setAdding] = useState(false);
    const [over, setOver] = useState('');
    const frame = ctx.frames[step.id];
    const [word, tone] = STATES[state.state] || [];
    const label = state.state === 'inside' && frame ? `${frame.i} z ${frame.n}` : state.state === 'running' && state.progress ? state.progress : word;
    const title = step.title || (atPlace(step.block, step.args) ? AT_PLACE : block ? block.title : step.block);
    const save = (args) => ctx.edit('change', { step: step.id, args });
    const input = (f) => h(Field, { key: f.name, name: f.name }, h(FieldInput, { ctx, step: step.id, field: f, value: step.args[f.name], args: step.args, hints: ctx.hintsIn(ctx.parents[step.id]), onSave: (v) => save({ [f.name]: v }) }));
    const last = useLast();
    const wrong = ctx.problems.filter((p) => p.step === step.id);
    const places = block ? block.fields.filter((f) => f.type === 'spot' && step.args[f.name] && step.args[f.name].place) : [];
    const spots = block ? block.fields.filter((f) => ['spot', 'patch'].includes(f.type) && step.args[f.name] && step.args[f.name].anchor) : [];
    const picked = ctx.picked.includes(step.id);
    const branch = block && block.branches[0];
    // górna połowa: przed klockiem, dolna: za nim, a w pętli i warunku do środka
    const half = (e) => { const r = e.currentTarget.getBoundingClientRect(); return !open && e.clientY > r.top + r.height / 2 ? 'after' : 'before'; };
    const place = (side) => (side === 'before' ? { before: step.id } : !branch ? { after: step.id } : (step[branch] || []).length ? { before: step[branch][0].id } : { inside: step.id, branch });
    const cls = ['rpw-step', open && 'is-open', state.state && 'is-' + state.state, over === 'before' && 'is-over', over === 'after' && 'is-under', picked && 'is-picked'].filter(Boolean).join(' ');
    return h('div', null,
      h('div', { className: cls, draggable: !locked && !open, onDragStart: (e) => { e.stopPropagation(); ctx.drag.current = picked ? ctx.picked : [step.id]; e.dataTransfer.setData('text/plain', title); },
        onDragEnd: () => { ctx.drag.current = null; }, onDragOver: (e) => { if (ctx.drag.current && !ctx.drag.current.includes(step.id)) { e.preventDefault(); setOver(half(e)); } },
        onDragLeave: () => setOver(''), onDrop: (e) => { e.preventDefault(); setOver(''); ctx.drop(place(half(e))); } },
      h('div', { className: 'rpw-line' }, h('label', { className: 'rpw-pick', title: 'Zaznacz. Z Shiftem zaznaczasz wszystko pomiędzy.' },
        h('input', { type: 'checkbox', 'aria-label': `Zaznacz krok ${ctx.numbers[step.id]}`, checked: picked, onChange: (e) => ctx.pick(step.id, e.target.checked, e.nativeEvent.shiftKey) }),
        h('span', { className: 'rpw-no' }, ctx.numbers[step.id])),
      h('button', { type: 'button', className: 'rpw-head', 'aria-expanded': open, onClick: () => ctx.setOpen(open ? null : step.id) },
        h(BlockIcon, { block }),
        h('span', { className: 'rpw-text' }, h('span', { className: 'rpw-title' }, title), h('span', { className: 'rpw-soft' }, subtitle(step, block))),
        state.output && state.output.pattern && h(EngineImage, { query: { anchor: state.output.pattern }, className: 'rpw-anchor', style: { maxHeight: 32, maxWidth: 130 }, title: 'Zapamiętane w ostatnim uruchomieniu', alt: 'Zapamiętane w ostatnim uruchomieniu' }),
        spots.map((f) => h(React.Fragment, { key: f.name }, step.args[f.name].near && h('span', { className: 'rpw-soft' }, 'obok'), h(EngineImage, { query: { anchor: step.args[f.name].anchor }, className: 'rpw-anchor', style: { maxHeight: 32, maxWidth: 130 }, alt: f.label }))),
        places.map((f) => h('span', { key: f.name, className: 'rpw-soft' }, `miejsce ${step.args[f.name].place.join(' × ')}%`)),
        label && h('span', { className: 'rpw-state', style: { color: tone } }, label))),
      step.mark && h('div', { className: 'rpw-row rpw-mark' },
        h('span', null, step.mark.kind === 'added' ? 'Dodał model' : 'Zmienił model'),
        h(Btn, { onClick: () => ctx.edit('accept', { step: step.id }) }, 'Zostaw'),
        h(Btn, { onClick: () => ctx.edit('reject', { step: step.id }), disabled: locked }, 'Cofnij')),
      wrong.length > 0 && !open && h('div', { className: 'rpw-row rpw-mark', style: { color: 'var(--amber)' } }, polish(wrong[0].text)),
      open && h('div', { className: 'rpw-edit', onFocus: last.onFocus },
        h(Help, { block }), h(NeedsExtension, { block }), wrong.map((p, i) => h('p', { key: i, className: 'rpw-warn' }, polish(p.text))), block && h(Io, { block, name: step.save_as }),
        state.error && h('p', { className: 'rpw-alert' }, polish(state.error)),
        locked ? h('p', { className: 'rpw-soft' }, 'Ten krok właśnie działa, więc jest zablokowany dla Ciebie i dla modelu. Pozostałe możesz zmieniać.')
          : h(React.Fragment, null,
            h('div', { className: 'rpw-fields' },
              block && block.fields.filter((f) => !f.advanced && visible(f, step.args, block.fields)).map(input),
              h('label', null, 'Własna nazwa kroku', h(Draft, { value: step.title || '', placeholder: block && block.title, onSave: (v) => ctx.edit('change', { step: step.id, title: v }) })),
              block && (block.gives || step.save_as) && h('label', null, 'Zapamiętaj wynik jako',
                h(Draft, { value: step.save_as || '', placeholder: 'np. wynik', onSave: (v) => ctx.edit('change', { step: step.id, save_as: v }) }))),
            block && block.fields.some((f) => f.advanced) && h('details', null, h('summary', null, 'Zaawansowane'), h('div', { className: 'rpw-fields', style: { marginTop: 8 } }, block.fields.filter((f) => f.advanced).map(input))),
            block && block.fields.length > 0 && h(Hints, { hints: ctx.hintsIn(ctx.parents[step.id]), field: last, fields: block.fields, best: ctx.best }),
            h('div', { className: 'rpw-row' },
              h(Btn, { square: true, 'aria-label': 'Przesuń wyżej', title: 'Przesuń wyżej', disabled: !prev, onClick: () => ctx.edit('move', { step: step.id, before: prev.id }) }, h(Icon, { d: 'M8 13V3M4 7l4-4 4 4' })),
              h(Btn, { square: true, 'aria-label': 'Przesuń niżej', title: 'Przesuń niżej', disabled: !next, onClick: () => ctx.edit('move', { step: step.id, after: next.id }) }, h(Icon, { d: 'M8 3v10M4 9l4 4 4-4' })),
              h(Btn, { onClick: () => setAdding(!adding) }, 'Dodaj następny'),
              h(Btn, { danger: true, onClick: () => ctx.edit('remove', { step: step.id }) }, 'Usuń'))),
        block && block.can_try && !locked && h(TryStep, { macro: ctx.macro, step: step.id }),
        LOOKS.includes(step.block) && !locked && h(TryLook, { macro: ctx.macro, step }),
        state.view ? h('pre', { className: 'rpw-out', style: { maxHeight: 320 } }, state.view) : state.output && state.output.pattern ? h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-soft' }, 'Zapamiętane:'), h(EngineImage, { query: { anchor: state.output.pattern }, className: 'rpw-anchor', alt: 'Zapamiętany wygląd' })) : state.output !== undefined && state.output !== null && h('div', { className: 'rpw-out' }, shorted(show(state.output))),
        state.shot && h(EngineImage, { query: { shot: state.shot }, alt: 'Zrzut z tego kroku' }),
        state.image && h(StepImage, { macro: ctx.macro, step: step.id, stamp: state.image + state.seconds }))),
      adding && h('div', { style: { marginTop: 7 } }, h(AddBox, { ctx, at: next && next.id, blocks: ctx.blocks, hints: ctx.hintsIn(ctx.parents[step.id]), where: 'Nowy klocek trafi zaraz za tym.', place: { after: step.id },
        onAdd: (s) => ctx.edit('add', { step: s, after: step.id }), onClose: () => setAdding(false) })),
      block && block.branches.map((b) => h('div', { key: b, style: { marginTop: 7 } },
        b === 'else' && h('p', { className: 'rpw-soft', style: { margin: '0 0 5px 13px' } }, 'W przeciwnym razie'),
        h('div', { className: 'rpw-inner' }, h(Steps, { steps: step[b] || [], parent: step, branch: b, ctx })))));
  }

  function Params({ macro, edit }) {
    const list = macro.params;
    const save = (next) => edit('edit', { params: next });
    const [name, setName] = useState('');
    const [adding, setAdding] = useState(false);
    return h('div', { className: 'rpw-row', style: { alignItems: 'flex-end' } },
      list.map((p, i) => h('div', { key: p.name, className: 'rpw-row', style: { gap: 3, alignItems: 'flex-end', flexWrap: 'nowrap' } },
        h('label', { style: { width: 130 } }, `{${p.name}}`, h(Draft, { value: show(p.value), onSave: (v) => save(list.map((q, j) => (j === i ? { ...q, value: v } : q))) })),
        h(Btn, { square: true, 'aria-label': `Usuń parametr ${p.name}`, title: 'Usuń parametr', style: { width: 28 }, onClick: () => save(list.filter((q) => q !== p)) }, '×'))),
      adding ? h('form', { className: 'rpw-row', style: { alignItems: 'flex-end' }, onSubmit: (e) => { e.preventDefault(); if (name.trim()) save([...list, { name, value: '' }]).then((ok) => { if (ok) { setName(''); setAdding(false); } }); } },
        h('label', { style: { width: 150 } }, 'Nazwa parametru', h('input', { value: name, autoFocus: true, onChange: (e) => setName(e.target.value) })),
        h(Btn, { type: 'submit' }, 'Dodaj'), h(Btn, { onClick: () => setAdding(false) }, 'Anuluj'))
        : h(Btn, { className: 'rpw-add', style: { alignSelf: 'flex-end' }, onClick: () => setAdding(true) }, 'Dodaj parametr'));
  }

  /* Wcześniejsze kroki tej samej listy: okienko, które się zamknęło, trzeba otworzyć od nowa. */
  const siblingsBefore = (steps, id) => {
    const i = steps.findIndex((s) => s.id === id);
    if (i >= 0) return steps.slice(0, i);
    for (const s of steps) for (const b of ['steps', 'else']) { const found = s[b] && siblingsBefore(s[b], id); if (found) return found; }
    return null;
  };
  /* Co poza tym oknem uruchamia makro. Skrótu i folderu pilnuje silnik (engine/starts.py). */
  const startsBy = (s) => [s.keys && `skrót ${s.keys}`, s.folder && `nowy plik w ${s.folder}${s.pattern && s.pattern !== '*' ? ` (${s.pattern})` : ''}`].filter(Boolean).join(' albo ');
  const Switch = ({ on, label, onChange }) => h('label', { className: 'rpw-check' }, h('input', { type: 'checkbox', role: 'switch', checked: on, onChange: (e) => onChange(e.target.checked) }), label);
  const quoted = (name) => (/^[\p{L}\d_-]+$/u.test(name) ? name : `'${name.replace(/'/g, "'\\''")}'`);
  function Outside({ macro, edit, autostart, send }) {
    const command = `makro uruchom ${quoted(macro.name)}`;
    const s = macro.start;
    const step = macro.steps.find((x) => x.block === 'start');
    const by = step ? startsBy(step.args) : '';
    if (!s) {
      return h('details', null, h('summary', null, 'Uruchamianie spoza okna'), h('div', { className: 'rpw-box', style: { marginTop: 8 } },
        h('span', null, 'W terminalu: ', h('code', null, command)),
        h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-soft rpw-grow' }, 'Skrót klawiszowy albo nowy plik w folderze ustawisz w klocku „Start”.'), h(Btn, { onClick: () => edit('add', { step: { block: 'start' } }) }, 'Dodaj „Start”'))));
    }
    return h('div', { className: 'rpw-box' },
      h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-grow' }, h('strong', null, 'Rusza samo: '), by || 'ustaw skrót albo folder w klocku „Start”'), by && h(Switch, { on: s.on, label: s.on ? 'Włączone' : 'Wyłączone', onChange: (on) => edit('start', { on }) })),
      by && !s.on && h('span', { className: 'rpw-soft' }, 'Wyłączone, więc makro rusza tylko z okna i z terminala. Gdy ustawienia zmieni model, trzeba je włączyć ponownie.'),
      s.problem && h('p', { className: 'rpw-warn' }, polish(s.problem)),
      s.held && h('div', { className: 'rpw-warn rpw-row' }, h('span', { className: 'rpw-grow' }, 'Makro ruszyło za dużo razy w ciągu godziny, więc kolejka stoi. Sprawdź, czy samo nie dodaje plików do tego folderu.'), h(Btn, { onClick: () => edit('start', { on: true }) }, 'Puść kolejkę')),
      s.count > 0 && h('span', { className: 'rpw-soft' }, `W kolejce (${s.count}): ${s.queue.slice(0, 5).join(', ')}${s.count > 5 ? '…' : ''}`),
      s.on && by && !autostart && h('div', { className: 'rpw-row' }, h('span', { className: 'rpw-soft rpw-grow' }, 'Silnik makr nie włącza się po zalogowaniu, więc po restarcie komputera makro ruszy samo dopiero, gdy otworzysz okno makr.'), h(Btn, { onClick: () => send('autostart', { on: true }) }, 'Włączaj po zalogowaniu')),
      h('span', { className: 'rpw-soft' }, 'W terminalu: ', h('code', null, command)));
  }

  /* Klocek „Zgody z góry”: włącza go człowiek, pilnuje engine/ahead.py. */
  const AHEAD = { screen: 'mysz, klawiatura i zrzuty', browser: 'przeglądarka', clipboard: 'czytanie schowka', bash: 'komendy bash', python: 'kod Pythona', files: 'przenoszenie i kopiowanie plików',
    overwrite: 'nadpisywanie plików', delete: 'przenoszenie do kosza', rows: 'zmiany w bazie', values: 'komendy, w których wartość może zadziałać jak kod' };
  function Ahead({ macro, edit }) {
    const a = macro.ahead;
    if (!a) return null;
    const where = (u) => [u.steps.length > 0 && `${u.steps.length > 1 ? 'kroki' : 'krok'} ${u.steps.slice(0, 8).join(', ')}${u.steps.length > 8 ? '…' : ''}`, u.macros.length > 0 && `w makrze ${u.macros.join(', ')}`].filter(Boolean).join(', ');
    const list = (ticked) => a.uses.filter((u) => u.ticked === ticked).map((u) => h('li', { key: u.kind }, `${AHEAD[u.kind]} (${where(u)})`, ticked && u.commands.map((c, i) => h('code', { key: i, style: { display: 'block', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' } }, c))));
    const yes = list(true), no = list(false);
    return h('div', { className: 'rpw-box' },
      h('div', { className: 'rpw-row' }, h('strong', { className: 'rpw-grow' }, 'Zgody z góry'), h(Switch, { on: a.on, label: a.on ? 'Włączone' : 'Wyłączone', onChange: (on) => edit('ahead', { on }) })),
      a.changed && h('p', { className: 'rpw-warn' }, 'Model zmienił to makro, więc zgody się wyłączyły. Przejrzyj zmiany i włącz je znowu.'),
      yes.length > 0 && h('div', null, a.on ? 'Nie zapyta o:' : 'Po włączeniu nie zapyta o:', h('ul', { style: { margin: '4px 0', paddingLeft: 20 } }, yes)),
      no.length > 0 && h('div', null, 'Zapyta, bo nie jest zaznaczone:', h('ul', { style: { margin: '4px 0', paddingLeft: 20 } }, no)),
      !a.uses.length && h('span', { className: 'rpw-soft' }, 'To makro na razie nie robi nic, o co trzeba pytać.'));
  }

  /* Kilka pytań z jednego klocka „Zapytaj”: jedno okienko, jedna odpowiedź. */
  function Form({ ask, reply }) {
    const [said, setSaid] = useState(() => Object.fromEntries(ask.fields.map((f) => [f.id, show(f.was)])));
    const [picking, setPicking] = useState('');
    const set = (id, v) => setSaid((old) => ({ ...old, [id]: v }));
    const ready = ask.fields.every((f) => (f.answer === 'password' ? said[f.id] : said[f.id].trim()));
    return h('form', { style: { display: 'flex', flexDirection: 'column', gap: 8 }, onSubmit: (e) => { e.preventDefault(); if (ready) reply(said); } },
      ask.fields.map((f, i) => h('div', { key: f.id, style: { display: 'flex', flexDirection: 'column', gap: 4 } }, h('label', null, f.question, f.buttons
        ? h('select', { value: said[f.id], onChange: (e) => set(f.id, e.target.value) }, h('option', { value: '' }, 'wybierz'), f.buttons.map((b) => h('option', { key: b, value: b }, b)))
        : h('input', { autoFocus: i === 0, type: f.answer === 'password' ? 'password' : 'text', autoComplete: f.answer === 'password' ? 'new-password' : 'off', inputMode: f.answer === 'number' ? 'decimal' : undefined, placeholder: { number: 'Liczba', path: 'Pełna ścieżka, np. /home/…' }[f.answer], value: said[f.id], onChange: (e) => set(f.id, e.target.value) })),
      f.answer === 'path' && h('div', { className: 'rpw-row' }, h(Btn, { onClick: () => setPicking(picking === f.id ? '' : f.id), 'aria-expanded': picking === f.id }, 'Wybierz…')),
      picking === f.id && h(FolderPicker, { files: true, many: true, start: said[f.id], onPick: (v) => set(f.id, v), onClose: () => setPicking('') }))),
      ask.fields.some((f) => f.answer === 'password') && h('span', { className: 'rpw-soft' }, `Hasło zostaje tylko w pamięci do ${ask.fields.filter((f) => f.answer === 'password').every((f) => f.session) ? 'wyłączenia silnika' : 'końca tego uruchomienia'}. Nie trafia na dysk, do schowka ani do modelu.`),
      h('div', { className: 'rpw-row' }, h(Btn, { main: true, type: 'submit', disabled: !ready }, 'Odpowiedz')));
  }

  function RunBar({ macro, edit: change, blocks, numbers, onStep }) {
    const run = macro.run;
    // gdy makro stoi w środku klocka „Makro”, poprawka kroku dotyczy tamtego makra
    const inner = run && run.inside && run.inside[run.inside.length - 1];
    const edit = (op, args) => change(op, inner && op === 'change' ? { ...args, macro: inner.macro } : args);
    const status = !run || (run.status === 'done' && !Object.keys(run.steps).length) ? 'idle' : run.status;      // kroki robione osobno to jeszcze nie uruchomienie
    const [answer, setAnswer] = useState('');
    const question = run && run.ask;
    const [picking, setPicking] = useState(false);
    const [start, setStart] = useState('');
    const [big, setBig] = useState(true);           // obraz do wskazania od razu na całe okno
    useEffect(() => { setAnswer((question && show(question.was)) || ''); setStart(''); setBig(true); setPicking(false); }, [question && question.step, question && question.shot, status]);
    const earlier = (run && run.at && !macro.wires && siblingsBefore(macro.steps, run.at)) || [];
    const from = start ? { start } : {};
    const nameOfStep = (s) => { const b = blocks.find((x) => x.name === s.block); return `${numbers[s.id]}. ${s.title || (b ? b.title : s.block)}`; };
    const reply = (text) => edit('resume', { answer: text });
    const point = (at) => { setBig(false); edit('change', { step: question.step, args: { [question.spot]: at } }).then((ok) => ok && edit('resume', from)); };
    const at = run && run.step ? `kroku ${run.step}` : 'następnego miejsca';
    const text = {
      idle: macro.steps.length ? 'Gotowe do uruchomienia.' : 'Dodaj pierwszy klocek.',
      running: `Działa: krok ${(run && run.step) || '…'}. Esc zatrzymuje makro.`,
      failed: `Zatrzymane na kroku ${run && run.step}. ${run && polish(run.error || '')} Popraw go i wznów, wcześniejsze kroki się nie powtórzą.`,
      stopped: `Wstrzymane. Wznowienie ruszy od ${at}.`,
      waiting: question && question.windows && question.none ? `Nie ma okna „${question.window}”. Które wybrać? Makro zapamięta to okno, także gdy zmienisz w nim kartę.` : question && question.windows ? `Do „${question.window}” pasuje kilka okien. Które wybrać? Makro zapamięta to okno, także gdy zmienisz w nim kartę.` : question && question.spot ? polish(question.question) : question && question.note ? `Notatka modelu do siebie${question.rounds.length ? ` (powtórzenie ${question.rounds.join(', ').replace(/ of /g, ' z ')})` : ''}: ${question.question}` : question && question.consent ? (CONSENTS[question.consent] || (() => question.question))(question.subject) : question && (question.who === 'model' ? 'Pytanie do modelu, ale możesz odpowiedzieć sam: ' : '') + (question.fields ? 'Makro ma do Ciebie pytania.' : question.question),
      done: 'Skończone.',
    }[status];
    const spot = status === 'waiting' && question.spot;
    const many = status === 'waiting' && question.windows;
    const asks = macro.request;
    const file = macro.start && macro.start.file.length > 0 && macro.start.file.join(', ');
    const paused = ['failed', 'stopped', 'waiting'].includes(status);
    return h('div', { className: 'rpw-bar' }, asks && h('div', { className: 'rpw-status rpw-waiting', role: 'status', style: { marginBottom: 8 } },
      h('span', null, 'Model pyta: ', (CONSENTS[asks.consent] || (() => asks.question))(asks.subject)), asks.plan.length > 0 && h(Plan, { plan: asks.plan }),
      h('div', { className: 'rpw-row' }, h(Btn, { main: true, onClick: () => edit('allow', { yes: true }) }, 'Zezwól'), h(Btn, { onClick: () => edit('allow', { yes: false }) }, 'Nie zezwalaj'))),
    h('div', { className: 'rpw-status rpw-' + status, role: 'status' },
      h('span', null, text), file && status !== 'done' && h('span', { className: 'rpw-soft' }, `Plik: ${file}`),
      ['idle', 'done'].includes(status) && macro.problems.length > 0 && h('div', { className: 'rpw-warn' }, h('strong', null, 'Zanim uruchomisz:'), macro.problems.map((p, i) => h('div', { key: i }, onStep && p.step ? h('button', { type: 'button', className: 'rpw-plain', style: { textAlign: 'left', textDecoration: 'underline', width: '100%' }, onClick: () => onStep(p.step) }, `krok ${p.n}: ${polish(p.text)}`) : `krok ${p.n}: ${polish(p.text)}`))),
      spot && (big ? h(Big, { title: 'Nie widzę tego elementu', hint: 'Kliknij go na obrazie, a makro ruszy dalej. Gdy go tu nie ma, zamknij obraz.', onClose: () => setBig(false) }, h(Look, { shot: question.shot, label: 'Kliknij szukany element na obrazie', onPoint: point }))
        : h(Btn, { main: true, onClick: () => setBig(true) }, 'Wskaż na obrazie')),
      ['waiting', 'failed', 'stopped'].includes(status) && earlier.length > 0 && !question?.consent && h('label', { style: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap' } }, 'Zacznij od kroku',
        h('select', { value: start, onChange: (e) => setStart(e.target.value) }, h('option', { value: '' }, 'tego samego'), earlier.map((s) => h('option', { key: s.id, value: s.id }, nameOfStep(s)))),
        spot && h('span', { className: 'rpw-soft' }, 'Jeśli element był w okienku, które się zamknęło, wybierz krok, który je otwiera.')),
      many && h('div', { className: 'rpw-row' }, question.windows.map((w) => h(Btn, { key: w.id, onClick: () => edit('change', { step: question.step, args: { name: picked(w, plain(question.window)) } }).then((ok) => ok && edit('resume', {})) }, w.title, w.monitor ? ` (monitor ${w.monitor})` : ''))),
      status === 'waiting' && question.plan && question.plan.length > 0 && h(Plan, { plan: question.plan }),
      status === 'waiting' && question.consent && h('div', { className: 'rpw-row' },
        h(Btn, { main: true, onClick: () => edit('allow', { yes: true }) }, 'Zezwól'), h(Btn, { onClick: () => edit('allow', { yes: false }) }, 'Nie zezwalaj')),
      status === 'waiting' && question.after && h('span', { className: 'rpw-alert' }, `Poprzednio: ${question.after}`),
      status === 'waiting' && question.fields && h(Form, { key: question.step + run.started + (question.after || ''), ask: question, reply }),
      status === 'waiting' && question.buttons && h('div', { className: 'rpw-row' }, question.buttons.map((b, i) => h(Btn, { key: b, main: i === 0, onClick: () => reply(b) }, b))),
      status === 'waiting' && !question.consent && !spot && !many && !question.buttons && !question.fields && h('form', { className: 'rpw-row', onSubmit: (e) => { e.preventDefault(); if (question.answer === 'password' ? answer : answer.trim()) reply(answer); } },
        h('input', { className: 'rpw-grow', 'aria-label': 'Odpowiedź', type: question.answer === 'password' ? 'password' : 'text', autoComplete: question.answer === 'password' ? 'new-password' : 'off',
          placeholder: { number: 'Liczba', path: 'Pełna ścieżka, np. /home/…', password: 'Hasło' }[question.answer] || 'Odpowiedź', inputMode: question.answer === 'number' ? 'decimal' : undefined, value: answer, onChange: (e) => setAnswer(e.target.value), style: { minWidth: 140 } }),
        question.answer === 'path' && h(Btn, { onClick: () => setPicking(!picking), 'aria-expanded': picking }, 'Wybierz…'),
        h(Btn, { main: true, type: 'submit', disabled: question.answer === 'password' ? !answer : !answer.trim() }, 'Odpowiedz'), ['text', undefined].includes(question.answer) && h(React.Fragment, null, h(Btn, { onClick: () => reply('tak') }, 'Tak'), h(Btn, { onClick: () => reply('nie') }, 'Nie'))),
      status === 'waiting' && question.answer === 'path' && picking && h(FolderPicker, { files: true, many: true, start: answer, onPick: setAnswer, onClose: () => setPicking(false) }),
      status === 'waiting' && question.answer === 'password' && h('span', { className: 'rpw-soft' }, `Hasło zostaje tylko w pamięci do ${question.session ? 'wyłączenia silnika' : 'końca tego uruchomienia'}. Nie trafia na dysk, do schowka ani do modelu.`),
      status === 'waiting' && question.allows && h('span', { className: 'rpw-soft' }, 'Twoja odpowiedź to też zgoda na mysz, klawiaturę i zrzuty okna do końca tego uruchomienia. Zatrzymasz je przyciskiem „Zatrzymaj” albo klawiszem Esc.'),
      h('div', { className: 'rpw-row' },
        status === 'running' && h(Btn, { onClick: () => edit('stop', {}) }, 'Zatrzymaj'),
        ['idle', 'done'].includes(status) && h(Btn, { main: true, disabled: !macro.steps.length, onClick: () => edit('run', {}) }, status === 'done' ? 'Uruchom ponownie' : 'Uruchom'),
        spot && h(Btn, { onClick: () => edit('resume', from) }, 'Poszukaj jeszcze raz'),
        ['failed', 'stopped'].includes(status) && h(Btn, { main: true, onClick: () => edit('resume', from) }, 'Wznów'),
        paused && run.at && h(Btn, { onClick: () => edit('resume', { skip: true }) }, 'Pomiń ten krok'),
        paused && h(Btn, { onClick: () => edit('reset', {}) }, 'Od początku'),
        paused && file && macro.start.on && h(Btn, { onClick: () => edit('reset', { skip_file: true }) }, 'Pomiń ten plik'),
        h('span', { className: 'rpw-grow' }),
        !macro.wires && h(Btn, { disabled: !macro.can_undo, onClick: () => edit('undo', {}) }, 'Cofnij zmianę'))));
  }

  /* Pasek zaznaczonych klocków: razem do pętli, do kosza albo myszą w inne miejsce. */
  function Picked({ ctx, clear }) {
    const [wrapping, setWrapping] = useState(false);
    const first = ctx.picked[0];
    const count = ctx.picked.length;
    if (wrapping) return h(AddBox, { ctx, blocks: ctx.blocks.filter((b) => b.branches.includes('steps')), hints: ctx.hintsIn(ctx.parents[first]), where: 'Zaznaczone klocki trafią do środka tego klocka.',
      onAdd: (step) => ctx.edit('wrap', { steps: ctx.picked, step }).then((ok) => { if (ok) clear(); return ok; }), onClose: () => setWrapping(false) });
    return h('div', { className: 'rpw-picked' }, h('div', { className: 'rpw-row' },
      h('strong', { role: 'status' }, `Zaznaczone: ${count}`), h('span', { className: 'rpw-soft rpw-grow' }, 'Przeciągnij dowolny z nich, żeby przenieść wszystkie.'),
      h(Btn, { main: true, onClick: () => setWrapping(true) }, 'Włóż do pętli lub warunku'),
      h(Btn, { danger: true, onClick: () => ctx.edit('remove', { step: ctx.picked }).then((ok) => ok && clear()) }, 'Usuń'),
      h(Btn, { onClick: clear }, 'Odznacz')));
  }

  function Editor({ data, edit, send, back, backTo, remove, toGraph }) {
    const macro = data.macro;
    const run = macro.run;
    const [tab, setTab] = useState('blocks');
    const [open, setOpen] = useState(null);
    const [sure, setSure] = useState(false);
    const [recording, setRecording] = useState(null);        // miejsce, w które trafiają klocki; {}: na koniec
    const drag = useRef(null);
    const [marked, setMarked] = useState([]);
    const lastPick = useRef(null);
    const failedAt = run && run.status === 'failed' ? run.at : null;
    useEffect(() => { if (failedAt) { setOpen(failedAt); setTab('blocks'); } }, [failedAt]);
    const numbers = {}; const parents = {}; const names = macro.params.map((p) => p.name); let n = 0; let marks = 0;
    each(macro.steps, (s, parent) => { numbers[s.id] = ++n; parents[s.id] = parent; if (s.save_as && !names.includes(s.save_as)) names.push(s.save_as); if (s.mark) marks++; });
    const order = Object.keys(numbers);
    const picked = order.filter((id) => marked.includes(id));
    const pick = (id, on, range) => {
      const from = range && order.includes(lastPick.current) ? order.indexOf(lastPick.current) : order.indexOf(id);
      const ids = order.slice(Math.min(from, order.indexOf(id)), Math.max(from, order.indexOf(id)) + 1);
      lastPick.current = id;
      setMarked(on ? [...new Set([...picked, ...ids])] : picked.filter((x) => !ids.includes(x)));
    };
    const byName = Object.fromEntries(data.blocks.map((b) => [b.name, b]));
    const known = (name) => macro.names[name] || { kind: 'any', fields: [] };
    const hintsIn = (parent) => {       // {i} i {item} tylko wewnątrz pętli
      const of = (name, x) => ({ name, kind: x.kind, outputs: x.fields }); const all = names.map((name) => of(name, known(name))); const loops = []; let item = null;
      for (let p = parent; p; p = parents[p.id]) { loops.push(p.block); item = item || macro.items[p.id]; }
      if (loops.includes('each')) all.push(of('item', item || known('')));
      if (loops.includes('each') || loops.includes('repeat')) all.push({ name: 'i', kind: 'number', outputs: [] });
      return all;
    };
    const canRecord = byName.window && !recording && !macro.live && !(run && run.status === 'running');
    const goLive = (place) => edit('live', { on: true, back: document.title, ...place });
    const whereIs = (place) => (place.after ? `Nowe klocki trafią za krok ${numbers[place.after] || '…'}.` : place.inside ? `Nowe klocki trafią do środka kroku ${numbers[place.inside] || '…'}${place.branch === 'else' ? ', w część „w przeciwnym razie”' : ''}.` : '');
    const ctx = { macro: macro.id, hasStart: !!macro.start, hasAhead: !!macro.ahead, record: canRecord && setRecording, live: goLive, names: macro.names, problems: macro.problems, best: data.best, blocks: data.blocks, byName, numbers, parents, hintsIn, states: run ? run.steps : {}, frames: run ? run.frames : {}, open, setOpen, edit, drag, picked, pick,
      drop: (place) => { const step = drag.current; drag.current = null; if (step && !step.includes(place.before || place.after || place.inside)) edit('move', { step, ...place }); } };
    return h('div', { className: 'rpw-pane rpw-main' },
      back && h(Btn, { onClick: back, style: { alignSelf: 'flex-start' } }, h(Icon, { d: 'M10 3L5 8l5 5' }), backTo || 'Biblioteka'),
      h('div', null,
        h(Draft, { className: 'rpw-plain rpw-name', 'aria-label': 'Nazwa makra', value: macro.name, onSave: (v) => edit('edit', { name: v }) }),
        h(Draft, { className: 'rpw-plain rpw-soft', 'aria-label': 'Opis makra', multiline: true, value: macro.desc, onSave: (v) => edit('edit', { desc: v }),
          placeholder: 'Dopisz jedno zdanie, po którym Ty i model rozpoznacie to makro.' })),
      h(Params, { macro, edit }),
      h(RunBar, { macro, edit, blocks: data.blocks, numbers }),
      h(Outside, { macro, edit, send, autostart: data.autostart }), h(Ahead, { macro, edit }),
      h('div', { className: 'rpw-row' }, h('div', { className: 'rpw-tabs' },
        h('button', { type: 'button', 'aria-pressed': tab === 'blocks', onClick: () => setTab('blocks') }, 'Klocki'),
        h('button', { type: 'button', 'aria-pressed': tab === 'model', onClick: () => setTab('model') }, 'Co widzi model')),
      byName.window && !recording && !macro.live && h(Btn, { disabled: !!run && run.status === 'running', onClick: () => setRecording({}) }, 'Nagrywaj na podglądzie'),
      macro.steps.length > 0 && h(Btn, { onClick: toGraph, title: 'Zrobi kopię w edytorze z klockami i liniami. To makro zostanie bez zmian.' }, 'Otwórz jako graf'),
      marks > 1 && h(Btn, { onClick: () => edit('accept', {}) }, 'Zostaw wszystkie zmiany modelu')),
      macro.live ? h(LiveRecorder, { live: macro.live, extension: data.extension, where: whereIs(macro.live.place), onStop: () => { setRecording(null); edit('live', { on: false }); } })
        : recording && h(Recorder, { macro: macro.id, place: recording, whereIs, onClose: () => setRecording(null), onLive: goLive }),
      tab === 'blocks' && picked.length > 0 && h(Picked, { ctx, clear: () => setMarked([]) }),
      tab === 'model' ? h('pre', { className: 'rpw-out rpw-model' }, data.text) : h(Steps, { steps: macro.steps, ctx }),
      run && run.log.length > 0 && h('details', { open: true }, h('summary', null, 'Dziennik'),
        h('div', { className: 'rpw-out', style: { marginTop: 6 } }, run.log.map((l) => shorted(l.text)).join('\n'))),
      h('div', { className: 'rpw-row' }, sure
        ? h(React.Fragment, null, h('span', null, 'Usunąć całe makro?'), h(Btn, { danger: true, onClick: remove }, 'Usuń'), h(Btn, { onClick: () => setSure(false) }, 'Zostaw'))
        : h(Btn, { danger: true, onClick: () => setSure(true) }, 'Usuń makro')));
  }

  /* Makra, które ruszają same: bywa ich kilkanaście, więc włącznik i ostatni błąd widać bez otwierania. */
  function OnTheirOwn({ data, pick, send }) {
    const list = data.macros.filter((m) => m.start && (m.start.keys || m.start.folder));
    if (!list.length) return null;
    return h('section', { className: 'rpw-list', 'aria-label': 'Ruszają same' }, h('h2', null, 'Ruszają same'),
      list.map((m) => {
        const s = m.start;
        const trouble = s.error || s.problem || (s.held ? 'Kolejka wstrzymana, bo makro ruszyło za dużo razy.' : '');
        return h('div', { key: m.id, className: 'rpw-item' },
          h('div', { className: 'rpw-row', style: { flexWrap: 'nowrap' } }, h('button', { type: 'button', className: 'rpw-grow', style: { border: 0, background: 'none', textAlign: 'left', padding: 0, fontWeight: 600, overflowWrap: 'anywhere' }, onClick: () => pick(m.id) }, m.name),
            h('label', { className: 'rpw-check', style: { minHeight: 0 } }, h('input', { type: 'checkbox', role: 'switch', 'aria-label': `${m.name} rusza samo`, checked: s.on, onChange: (e) => send('start', { macro: m.id, on: e.target.checked }) }))),
          h('span', { className: 'rpw-soft' }, startsBy(s)),
          h('span', { className: 'rpw-soft' }, (s.last ? `Ostatnio: ${new Date(s.last * 1000).toLocaleString('pl', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}` : 'Jeszcze nie ruszyło') + (s.count ? `, w kolejce: ${s.count}` : '')),
          trouble && h('span', { style: { color: 'var(--red)', fontSize: 13, overflowWrap: 'anywhere' } }, polish(trouble).slice(0, 160)));
      }));
  }

  function Library({ data, cur, pick, create, createGraph, send }) {
    return h('div', { className: 'rpw-pane' },
      h('h2', null, 'Makra'), h('div', { className: 'rpw-row' }, h(Btn, { onClick: create }, 'Nowe makro'), h(Btn, { onClick: createGraph }, 'Nowy graf')),
      h(OnTheirOwn, { data, pick, send }),
      h('div', null, h(Switch, { on: data.autostart, label: 'Włączaj silnik makr po zalogowaniu', onChange: (on) => send('autostart', { on }) }),
        !data.autostart && h('span', { className: 'rpw-soft' }, 'Teraz po restarcie komputera skróty i foldery działają dopiero, gdy otworzysz to okno.')),
      data.macros.length === 0 && h('p', { className: 'rpw-soft' }, 'Nie ma jeszcze żadnego makra. Utwórz je tutaj albo poproś o to model.'),
      data.macros.map((m) => h('button', { key: m.id, type: 'button', className: 'rpw-item', 'aria-current': m.id === cur, onClick: () => pick(m.id) },
        h('strong', null, m.name), m.desc && h('span', { className: 'rpw-soft' }, m.desc),
        h('span', { className: 'rpw-soft' }, (m.graph ? `Graf, klocki: ${m.count}` : `Kroki: ${m.count}`) + ({ running: ', działa', failed: ', stoi na błędzie', waiting: ', czeka na odpowiedź', stopped: ', wstrzymane' }[m.status] || '')))));
  }

  const tone = (block) => TONES[block && block.kind] || TONES.action;
  const GraphEditor = createGraphEditor(React, api, { Icon, BlockIcon, Btn, Draft, FieldInput, RunBar, Outside, Ahead, Recorder, LiveRecorder, EngineImage, StepImage, Hints, TryLook, LOOKS, Help, NeedsExtension, useLast, polish, show, shorted, visible, isOn, each, nameOf, tone, STATES });

  return function MacroWindow() {
    const [cur, setCur] = useState(null);
    const [trail, setTrail] = useState([]);         // z których makr weszło się tu przez klocek „Makro”
    const [data, setData] = useState(null);
    const [error, setError] = useState('');
    const [offline, setOffline] = useState('');
    const [wide, setWide] = useState(false);
    const root = useRef(null);
    const queue = useRef(Promise.resolve());

    useEffect(() => {
      const watch = new ResizeObserver(([e]) => setWide(e.contentRect.width >= 860));
      watch.observe(root.current);
      return () => watch.disconnect();
    }, []);

    // jedno długie zapytanie naraz: silnik odpowiada, gdy coś się zmieni
    useEffect(() => {
      const abort = new AbortController();
      let rev = null;
      (async () => {
        while (!abort.signal.aborted) {
          try {
            const next = await api.state({ ...(cur ? { macro: cur } : {}), title: document.title, ...(rev === null ? {} : { since: rev }) }, abort.signal);
            if (abort.signal.aborted) return;
            rev = next.rev;
            setOffline('');
            setExtension(next.extension); setData(next);
            if (cur && !next.macro) setCur(null);
          } catch (e) {
            if (abort.signal.aborted) return;
            rev = null;
            setOffline(e.message);
            await new Promise((r) => setTimeout(r, 1500));
          }
        }
      })();
      return () => abort.abort();
    }, [cur]);

    // zmiany idą po kolei: najpierw zapis pola, potem np. uruchomienie
    const send = useCallback((op, args) => {
      const job = queue.current.then(() => api.call(op, args)).then((r) => { setError(''); return r; }, (e) => { setError(polish(e.message)); return false; });
      queue.current = job;
      return job;
    }, []);
    const edit = useCallback((op, args) => send(op, { macro: cur, ...args }).then((r) => r !== false), [send, cur]);
    // silnik łapie Esc w innych oknach, gdy makro ma mysz; tu działa zawsze
    const working = !!(data && data.macro && data.macro.id === cur && data.macro.run && data.macro.run.status === 'running');
    useEffect(() => {
      if (!working) return undefined;
      const stop = (e) => { if (e.key === 'Escape' && !e.defaultPrevented) edit('stop', {}); };
      document.addEventListener('keydown', stop);
      return () => document.removeEventListener('keydown', stop);
    }, [working, edit]);
    const freeName = (base) => { const used = data.macros.map((m) => m.name.toLowerCase()); let name = base; for (let n = 2; used.includes(name.toLowerCase()); n++) name = `${base} ${n}`; return name; };
    const create = () => send('create', { name: freeName('Nowe makro') }).then((r) => r && setCur(r.id));

    const chosen = data && data.macro && data.macro.id === cur;
    const library = data && h(Library, { data, cur, pick: (id) => { setError(''); setTrail([]); setCur(id); }, create, createGraph: () => send('graph', { name: freeName('Nowy graf') }).then((r) => r && setCur(r.id)), send });
    const isGraph = chosen && !!data.macro.wires;
    const last = trail.length ? data && data.macros.find((m) => m.id === trail[trail.length - 1]) : null;
    const back = () => { setError(''); setTrail(trail.slice(0, -1)); setCur(last ? last.id : null); };
    const remove = () => edit('delete', {}).then((ok) => ok && back());
    const editor = chosen && (isGraph ? h(GraphEditor, { key: cur, data, edit, send, wide, back, backTo: last && `Wróć: ${last.name}`, remove, open: (id) => { setError(''); setTrail([...trail, cur]); setCur(id); } })
      : h(Editor, { key: cur, data, edit, send, back: wide && !last ? null : back, backTo: last && `Wróć: ${last.name}`, remove, toGraph: () => send('graph', { macro: cur }).then((r) => { if (r) { setTrail([]); setCur(r.id); } }) }));
    return h('div', { className: 'rpw' + (isGraph ? ' rpw-full' : ''), ref: root }, h('style', null, CSS),
      offline && h('p', { className: 'rpw-alert', role: 'alert', style: { margin: 16 } }, offline),
      error && h('div', { className: 'rpw-alert rpw-row', role: 'alert', style: { margin: 16, position: 'sticky', top: 8, zIndex: 3 } }, h('span', { className: 'rpw-grow' }, error), h(Btn, { onClick: () => setError('') }, 'Zamknij')),
      !data ? !offline && h('p', { className: 'rpw-pane rpw-soft' }, 'Łączę z silnikiem…')
        : wide && !isGraph ? h('div', { className: 'rpw-cols' }, h('div', { className: 'rpw-side' }, library),
          editor || h('div', { className: 'rpw-pane rpw-main rpw-soft' }, cur ? 'Otwieram…' : 'Wybierz makro z listy albo utwórz nowe.'))
          : editor || (cur ? h('p', { className: 'rpw-pane rpw-soft' }, 'Otwieram…') : library));
  };
}

    const TAB = 'rigid-macros';
    async function ask(path, options = {}) {
      const answer = await fetch('/rigid-macros/api/' + path, { ...options, headers: { 'x-rigid-macros': '1' } });
      if (!answer.ok) throw new Error((await answer.json().catch(() => ({}))).error || 'Harness zwrócił błąd ' + answer.status);
      return answer;
    }
    const MacroWindow = createMacroWindow(React, {
      state: async (query, signal) => (await ask('state?' + new URLSearchParams(query), { signal })).json(),
      call: async (op, args) => (await ask('call', { method: 'POST', body: JSON.stringify({ op, args, by: 'user' }) })).json(),
      image: async (query) => (await ask('image?' + new URLSearchParams(query))).blob(),
    });
    return {
      inject: ['slots', 'sidebarRight'],
      apply(ctx) {
        ctx.inject(['sidebarRightTabs'], (scope) => {
          scope.effect(() => scope.sidebarRightTabs.register({
            id: TAB, kind: TAB, keepMounted: true, title: () => 'Makra',
            guide: [{ id: TAB, order: 100, title: () => 'Makra', description: () => 'Klocki, które zmieniasz razem z modelem' }],
          }), 'dsh-rigid-macros: tab');
          scope.effect(() => scope.slots.inject('sidebar.right.pane.tab', () => scope.slots.register(
            { name: 'sidebar.right.pane.tab', key: TAB }, () => React.createElement(MacroWindow))), 'dsh-rigid-macros: tab body');
        });
      },
    };
  },
});
