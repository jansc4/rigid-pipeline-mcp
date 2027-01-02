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
