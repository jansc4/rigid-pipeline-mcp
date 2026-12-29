// Plik składany przez build.py z modules/_page.js i modules/_text.js. Nie zmieniaj go ręcznie.
globalThis.__rigidFind =
// modules/_page.js: szuka elementów na stronie. Silnik wkleja ten plik do strony i woła run(zadanie).
// Element wskazuje napis, który widzi człowiek (przycisk, etykieta pola, podpis obrazu), albo "css:selektor".
(job) => {
  const FIELDS = 'input:not([type=button]):not([type=submit]):not([type=reset]):not([type=image]):not([type=hidden]):not([type=file]),textarea,select,[contenteditable=""],[contenteditable=true],[contenteditable=plaintext-only],[role=textbox],[role=searchbox]';
  const ACTIVE = `a[href],button,input:not([type=hidden]),textarea,select,summary,label,[onclick],[contenteditable=""],[contenteditable=true],${
    ['button', 'link', 'tab', 'menuitem', 'menuitemcheckbox', 'menuitemradio', 'option', 'checkbox', 'radio', 'switch', 'combobox', 'textbox', 'searchbox'].map((r) => `[role=${r}]`).join(',')}`;
  const PICTURES = 'img,canvas,svg,video,input[type=image]';
  const flat = (s) => String(s || '').replace(/\s+/g, ' ').trim();
  const low = (s) => flat(s).toLowerCase();
  const short = (s, n = 70) => (s.length > n ? s.slice(0, n) + '…' : s);

  // Wszystkie elementy w kolejności dokumentu, razem z otwartym shadow DOM i ramkami z tej samej strony.
  const all = [];
  const collect = (root, dx, dy) => {
    for (const el of root.querySelectorAll('*')) {
      all.push({ el, dx, dy });
      if (el.shadowRoot) collect(el.shadowRoot, dx, dy);
      if (el.tagName === 'IFRAME' || el.tagName === 'FRAME') {
        let inner = null;
        try { inner = el.contentDocument; } catch { /* ramka z innej strony */ }
        if (inner) { const r = el.getBoundingClientRect(); collect(inner, dx + r.left + el.clientLeft, dy + r.top + el.clientTop); }
      }
    }
  };
  collect(document, 0, 0);
  // Okno makr ma przycisk „Zezwól”: makro nie może go sobie samo nacisnąć.
  if (all.some(({ el }) => /(^| )rpw-/.test(el.getAttribute('class') || ''))) return { state: 'own' };

  const visible = (el) => {
    const r = el.getBoundingClientRect(), s = (el.ownerDocument.defaultView || window).getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity !== 0;
  };
  const byIds = (el, attr) => (el.getAttribute(attr) || '').split(/\s+/).filter(Boolean).map((id) => { const x = el.getRootNode().getElementById?.(id); return x ? x.innerText || x.textContent : ''; }).join(' ');
  const names = (el) => {
    const button = el.matches('input[type=button],input[type=submit],input[type=reset]');
    const own = el.matches(FIELDS) ? '' : el.innerText;
    return [byIds(el, 'aria-labelledby'), el.getAttribute('aria-label'), ...[...(el.labels || [])].map((l) => l.innerText), button ? el.value : '', own,
      el.getAttribute('placeholder'), el.getAttribute('alt'), el.getAttribute('title'), el.getAttribute('name')].map(flat).filter(Boolean);
  };
  const kind = (el) => el.getAttribute('role') || ({ A: 'link', INPUT: el.type || 'input', IMG: 'image' }[el.tagName] || el.tagName.toLowerCase());
  const about = ({ el }) => `${kind(el)} "${short(names(el)[0] || el.id || '')}"`;
  const outer = (list) => list.filter((a) => !list.some((b) => b !== a && b.el.contains(a.el)));
  const inner = (list) => list.filter((a) => !list.some((b) => b !== a && a.el.contains(b.el)));

  const seen = all.filter(({ el }) => visible(el));
  const active = () => outer(seen.filter(({ el }) => el.matches(ACTIVE) && !(el.tagName === 'LABEL' && el.control)));
  const listed = () => (job.pool === 'field' ? seen.filter(({ el }) => el.matches(FIELDS)) : job.pool === 'image' ? seen.filter(({ el }) => el.matches(PICTURES)) : active())
    .filter((x) => names(x.el).length);

  if (job.do === 'list') {
    const lines = active().filter((x) => names(x.el).length).map(about);
    return { state: 'ok', lines: [...new Set(lines)].slice(0, job.limit), more: Math.max(0, new Set(lines).size - job.limit) };
  }

  const search = (element = job.element) => {
    const spec = flat(element);
    if (/^css:/i.test(spec)) {
      const selector = spec.slice(4).trim();
      try { document.querySelector(selector); } catch { return { bad: true }; }
      return { hits: seen.filter(({ el }) => el.matches(selector)) };
    }
    const wanted = spec.toLowerCase();
    const same = (x) => names(x.el).some((n) => low(n) === wanted);
    const has = (x) => names(x.el).some((n) => low(n).includes(wanted));
    if (job.pool === 'image') {
      const pictures = outer(seen.filter(({ el }) => el.matches(PICTURES)));
      if (!spec) {
        const size = ({ el }) => { const r = el.getBoundingClientRect(); return r.width * r.height; };
        return { hits: pictures.filter((x) => size(x) >= 1024).sort((a, b) => size(b) - size(a)).slice(0, 1) };
      }
      const exact = pictures.filter(same);
      return { hits: exact.length ? exact : pictures.filter(has) };
    }
    if (job.pool === 'field') {
      const fields = seen.filter(({ el }) => el.matches(FIELDS));
      const exact = fields.filter(same);
      return { hits: exact.length ? exact : fields.filter(has) };
    }
    const text = ({ el }) => el.innerText === undefined ? '' : low(el.innerText);
    for (const tier of [() => active().filter(same), () => inner(seen.filter((x) => text(x) === wanted)), () => active().filter(has), () => inner(seen.filter((x) => text(x).includes(wanted)))]) {
      const hits = tier();
      if (hits.length) return { hits };
    }
    return { hits: [] };
  };

  // Co jest pod myszą i jak to potem znaleźć, także na innej stronie zbudowanej tak samo. Używa tego nagrywanie.
  if (job.do === 'hover') {
    const m = globalThis.__rigidMouse, size = [innerWidth, innerHeight];
    const mouse = m ? { x: m.x, y: m.y, age: performance.now() - m.t } : null;
    let root = document, el = null;
    while (m) {
      const deep = root.elementFromPoint(m.x, m.y);
      if (!deep || deep === el) break;
      el = deep;
      if (!deep.shadowRoot) break;
      root = deep.shadowRoot;
    }
    if (!el || /^(HTML|BODY|IFRAME|FRAME|CANVAS|VIDEO|OBJECT|EMBED)$/.test(el.tagName)) return { state: 'none', mouse, size, dpr: devicePixelRatio };
    const one = (selector) => { const hits = seen.filter((x) => x.el.matches(selector)); return hits.length === 1 && hits[0].el; };
    const esc = CSS.escape;
    const dull = /^(active|hover|focus|focused|selected|open|current|visited|disabled|loaded|lazy.*|ng-.*|is-.*|js-.*)$/i;
    // Klasy i id wymyślone przez program budujący stronę zmieniają się z każdą jej wersją.
    const lasting = (s) => /^-?[a-z_][\w-]+$/i.test(s) && !/\d{3,}|^(css|sc|jsx|svelte|emotion|jss)-/i.test(s) && !/(?=[\w-]*\d)(?=[\w-]*[a-z])[\w]{6,}$/i.test(s.split(/[-_]+/).pop()) && !dull.test(s);
    const simple = (e) => {
      const tag = e.tagName.toLowerCase(), out = [];
      if (e.id && lasting(e.id)) out.push('#' + esc(e.id));
      for (const a of ['data-testid', 'data-test', 'data-qa', 'itemprop', 'rel', 'name', 'role']) {
        const v = e.getAttribute(a);
        if (v && v.length < 40 && !/\d{3,}/.test(v)) out.push(`${tag}[${a}="${v.replace(/["\\]/g, '\\$&')}"]`);
      }
      const classes = [...e.classList].filter(lasting);
      out.push(...classes.map((c) => `${tag}.${esc(c)}`));
      if (classes.length > 1) out.push(tag + classes.map((c) => '.' + esc(c)).join(''));
      return out;
    };
    const selector = (e) => {
      const tag = e.tagName.toLowerCase(), own = simple(e);
      for (const s of own) if (one(s) === e) return s;
      for (let up = e.parentElement, n = 0; up && n < 10; up = up.parentElement, n++) {
        for (const a of simple(up)) for (const s of [...own, tag]) {
          if (one(`${a} ${s}`) === e) return `${a} ${s}`;
          if (up === e.parentElement && one(`${a} > ${s}`) === e) return `${a} > ${s}`;
        }
      }
      let path = '';
      for (let at = e; at && at !== document.documentElement; at = at.parentElement) {
        const twins = at.parentElement ? [...at.parentElement.children].filter((x) => x.tagName === at.tagName) : [at];
        path = at.tagName.toLowerCase() + (twins.length > 1 ? `:nth-of-type(${twins.indexOf(at) + 1})` : '') + (path && ' > ' + path);
        if (one(path) === e) return path;
        for (const a of at.parentElement ? simple(at.parentElement) : []) if (one(`${a} > ${path}`) === e) return `${a} > ${path}`;
      }
      return null;
    };
    const describe = (e) => {
      const r = e.getBoundingClientRect(), text = flat(names(e)[0] || e.innerText || '');
      const button = e.matches('button,input[type=button],input[type=submit],summary,[role=button],[role=tab],[role=menuitem]');
      let spec = null;                  // napis przycisku jest czytelniejszy, a liczniki i nazwy w linkach się zmieniają
      if (button && text.length > 1 && text.length <= 40 && !/\d/.test(text) && !/^css:/i.test(text)) { const { hits } = search(text); if (hits.length === 1 && hits[0].el === e) spec = text; }
      if (!spec) { const css = selector(e); spec = css && 'css:' + css; }
      return { spec, label: short(text, 40), kind: e.matches(PICTURES) ? 'image' : button ? 'button' : e.matches(FIELDS) ? 'field' : e.matches('a[href]') ? 'link' : 'text', box: [r.left, r.top, r.width, r.height] };
    };
    let deep = el;
    if (deep.closest('svg')) deep = deep.closest('svg');
    const press = deep.closest(ACTIVE) || deep;
    return { state: 'ok', mouse, size, dpr: devicePixelRatio, click: describe(press), read: describe(deep.closest('button,[role=button]') || deep) };
  }

  // Linki albo obrazy z całej strony lub z jednej jej części, każdy adres raz.
  if (job.do === 'collect') {
    const area = flat(job.element) ? search() : null;
    if (area && area.bad) return { state: 'bad' };
    if (area && !area.hits.length) return { state: 'none', count: 0, near: [...new Set(listed().map(about))].slice(0, 25) };
    const rows = new Map();
    for (const { el } of seen) {
      if (area && !area.hits.some((x) => x.el.contains(el))) continue;
      if (job.what === 'pictures') {
        const url = el.tagName === 'IMG' && (el.currentSrc || el.src);
        if (url && Math.min(el.naturalWidth, el.naturalHeight) >= 100 && !rows.has(url)) rows.set(url, { text: flat(el.alt), url, width: el.naturalWidth, height: el.naturalHeight });
      } else if (el.matches('a[href]') && /^https?:/.test(el.href)) {
        const text = names(el)[0] || flat(el.querySelector('img[alt]')?.alt), old = rows.get(el.href);
        if (!old) rows.set(el.href, { text: text || '', url: el.href });
        else if (!old.text) old.text = text || '';          // najpierw miniatura, potem ten sam link z tytułem
      }
    }
    return { state: 'ok', rows: [...rows.values()] };
  }

  const { hits, bad } = search();
  if (bad) return { state: 'bad' };
  if (job.do === 'exists') return { state: 'ok', found: job.nth ? hits.length >= job.nth : hits.length > 0 };
  if (!hits.length || job.nth > hits.length) return { state: 'none', count: hits.length, near: [...new Set(listed().map(about))].slice(0, 25) };

  const read = ({ el }) => {
    if (job.what === 'link') { const a = el.closest('a[href]') || el.querySelector('a[href]'); return a ? a.href : el.currentSrc || el.src || ''; }
    if (job.what === 'value') return el.type === 'checkbox' || el.type === 'radio' ? (el.checked ? 'yes' : 'no') : el.tagName === 'SELECT' ? flat(el.selectedOptions[0]?.text) : 'value' in el ? String(el.value) : el.innerText;
    return (el.innerText ?? el.textContent ?? '').trim();
  };
  if (job.do === 'read' && job.all) return { state: 'ok', values: hits.map(read) };
  if (!job.nth && hits.length > 1) return { state: 'many', near: hits.slice(0, 15).map((x, i) => `${i + 1}) ${about(x)}`), count: hits.length };
  const hit = hits[(job.nth || 1) - 1], { el } = hit;
  if (job.keep) globalThis.__rigidLast = el;       // wtyczka kliknie w ten sam element
  if (job.do === 'read') return { state: 'ok', values: [read(hit)] };

  const place = () => { const r = el.getBoundingClientRect(); return { x: hit.dx + r.left, y: hit.dy + r.top, w: r.width, h: r.height }; };
  if (job.do === 'image') {
    el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
    let data = null;
    if (el.tagName === 'CANVAS') { try { data = el.toDataURL('image/png').split(',')[1]; } catch { /* obraz z innej strony: zostaje zrzut */ } }
    if (el.tagName === 'IMG' && !el.complete) return { state: 'loading' };
    return { state: 'ok', ...place(), sx: scrollX, sy: scrollY, dpr: devicePixelRatio, data, url: el.currentSrc || (el.tagName === 'VIDEO' ? '' : el.src) || '', name: flat(el.getAttribute('alt')),
      width: el.naturalWidth || el.width?.baseVal?.value || el.width || 0, height: el.naturalHeight || el.height?.baseVal?.value || el.height || 0 };
  }

  if (el.disabled || el.getAttribute('aria-disabled') === 'true' || el.closest('fieldset[disabled]')) return { state: 'disabled', about: about(hit) };
  el.scrollIntoView({ block: 'center', inline: 'center', behavior: 'instant' });
  if (job.do === 'fill') {
    if (el.type === 'password') return { state: 'password' };
    if (el.readOnly) return { state: 'disabled', about: about(hit) };
    if (el.tagName === 'SELECT') {
      const option = [...el.options].find((o) => low(o.text) === low(job.content) || o.value === job.content);
      if (!option) return { state: 'option', near: [...el.options].map((o) => short(flat(o.text))).slice(0, 40) };
      el.value = option.value;
      for (const type of ['input', 'change']) el.dispatchEvent(new Event(type, { bubbles: true }));
      return { state: 'ok', done: true };
    }
    if (el.type === 'checkbox' || el.type === 'radio') return { state: 'click' };
    if (['date', 'time', 'datetime-local', 'month', 'week', 'color', 'range'].includes(el.type)) {     // tu pisanie działa inaczej w każdym języku
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, job.content);
      for (const type of ['input', 'change']) el.dispatchEvent(new Event(type, { bubbles: true }));
      return { state: 'ok', done: el.value === job.content, wrong: el.value !== job.content };
    }
    el.focus();
    const doc = el.ownerDocument;
    if ('select' in el && 'value' in el) {
      if (job.replace) el.select();
      else try { el.setSelectionRange(el.value.length, el.value.length); } catch { /* np. type=email nie zna zaznaczania */ }
    } else {
      const range = doc.createRange(), picked = doc.getSelection();
      range.selectNodeContents(el);
      if (!job.replace) range.collapse(false);
      picked.removeAllRanges();
      picked.addRange(range);
    }
    return { state: 'ok', done: false };
  }

  const p = place(), root = el.getRootNode(), cx = p.x + p.w / 2, cy = p.y + p.h / 2;
  // Link złamany na dwie linie ma środek obok tekstu, więc celujemy w środek pierwszego kawałka.
  const pieces = [...el.getClientRects()].filter((r) => r.width > 1 && r.height > 1);
  const spots = [[cx, cy], ...pieces.map((r) => [hit.dx + r.left + r.width / 2, hit.dy + r.top + r.height / 2])];
  let over = null;
  for (const [x, y] of spots) {
    over = root.elementFromPoint(x - hit.dx, y - hit.dy);
    if (over && (el.contains(over) || over.contains(el) && over.closest('a,button,label') || over.shadowRoot && over.contains(el) || over.tagName === 'LABEL' && over.control === el)) return { state: 'ok', x, y, about: about(hit) };
  }
  return { state: 'covered', about: about(hit), by: over ? short(`${over.tagName.toLowerCase()} "${flat(over.innerText)}"`) : 'the edge of the window' };
};
globalThis.__rigidText =
// modules/_text.js: główna treść strony jako tekst, bez menu i stopki.
() => {
  const text = (e) => (e ? e.innerText || '' : '').trim(), whole = text(document.body);
  for (const s of ['article', 'main', '[role=main]']) {
    const found = document.querySelectorAll(s);
    if (found.length === 1 && text(found[0]).length > Math.max(200, whole.length / 3)) return text(found[0]);
  }
  return whole;
};
