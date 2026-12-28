// Łączy przeglądarkę z silnikiem makr na tym komputerze (modules/_extension.py).
// Silnik przysyła {id, op, ...}, a wtyczka odpowiada {id, result} albo {id, error}.
// Obie strony najpierw udowadniają, że znają sekret z link.json, który silnik zapisuje w tym folderze.

let socket = null;
let recording = false;

const hex = (bytes) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, '0')).join('');
async function proof(secret, text) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return hex(await crypto.subtle.sign('HMAC', key, new TextEncoder().encode(text)));
}
const browserName = () => (/OPR\//.test(navigator.userAgent) ? 'opera' : /Edg\//.test(navigator.userAgent) ? 'edge' : /Vivaldi/.test(navigator.userAgent) ? 'vivaldi' : 'chrom');

function show(connected) {
  chrome.action.setBadgeText({ text: connected ? '' : 'x' });
  chrome.action.setTitle({ title: connected ? 'Makra: połączone z silnikiem' : 'Makra: nie ma połączenia z silnikiem. Otwórz okno makr, a połączę się w pół minuty.' });
}

async function connect() {
  if (socket) return;
  let link;
  const mine = socket = {};             // zajęte, zanim cokolwiek się otworzy
  try {
    link = await (await fetch(chrome.runtime.getURL('link.json'), { cache: 'no-store' })).json();
  } catch {
    socket = null;                      // silnik jeszcze nigdy tu nie działał
    show(false);
    return;
  }
  const ws = new WebSocket(`ws://127.0.0.1:${link.port}/extension`);
  const nonce = hex(crypto.getRandomValues(new Uint8Array(16)));
  let trusted = false, beat = 0;
  const say = (what) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify(what));
  ws.onopen = () => say({ nonce });
  ws.onclose = () => { clearInterval(beat); if (socket === mine) socket = null; watch(false); show(false); };
  ws.onerror = () => {};
  ws.onmessage = async ({ data }) => {
    const job = JSON.parse(data);
    if (!trusted) {
      if (job.proof !== await proof(link.secret, 'engine ' + nonce)) { ws.close(); return; }
      trusted = true;
      const { version } = chrome.runtime.getManifest();
      const { reloaded } = await chrome.storage.local.get('reloaded');
      if (job.version !== version && reloaded !== job.version) {    // nowsze pliki w folderze: wczytaj je, ale tylko raz
        await chrome.storage.local.set({ reloaded: job.version });
        chrome.runtime.reload();
        return;
      }
      say({ proof: await proof(link.secret, 'extension ' + job.nonce), browser: browserName() });
      beat = setInterval(() => say({ ping: true }), 20_000);        // bez tego przeglądarka usypia wtyczkę po 30 s
      show(true);
      return;
    }
    try {
      if (!OPS[job.op]) throw new Error(`unknown operation ${job.op}`);
      say({ id: job.id, result: (await OPS[job.op](job)) ?? null });
    } catch (e) {
      say({ id: job.id, error: String(e && e.message || e) });
    }
  };
}

// --- strona ---------------------------------------------------------------

async function inPage(tab, func, args = [], files = ['page.js']) {
  const target = { tabId: tab };
  if (files) await chrome.scripting.executeScript({ target, files });
  const [out] = await chrome.scripting.executeScript({ target, func, args });
  return out && out.result;
}
const find = (job) => __rigidFind({ ...job, keep: true });

/* Klik taki, jaki robi człowiek, tylko bez myszy: strona dostaje te same zdarzenia. */
function press(x, y) {
  const el = globalThis.__rigidLast;
  if (!el || !el.isConnected) return false;
  const r = el.getBoundingClientRect(), root = el.getRootNode(), view = el.ownerDocument.defaultView;
  const [cx, cy] = view === window ? [x, y] : [r.left + r.width / 2, r.top + r.height / 2];     // w ramce liczy się od jej rogu
  const deep = root.elementFromPoint(cx, cy), at = deep && el.contains(deep) ? deep : el;
  const init = { bubbles: true, cancelable: true, composed: true, view, clientX: cx, clientY: cy, button: 0, detail: 1 };
  const send = (Kind, type, more) => at.dispatchEvent(new Kind(type, { ...init, ...more }));
  send(PointerEvent, 'pointerover', { pointerType: 'mouse', isPrimary: true }); send(MouseEvent, 'mouseover'); send(MouseEvent, 'mousemove');
  send(PointerEvent, 'pointerdown', { pointerType: 'mouse', isPrimary: true, buttons: 1 });
  if (send(MouseEvent, 'mousedown', { buttons: 1 })) { const f = at.closest('a[href],button,input,textarea,select,[tabindex],[contenteditable]'); if (f) f.focus({ preventScroll: true }); }
  send(PointerEvent, 'pointerup', { pointerType: 'mouse', isPrimary: true }); send(MouseEvent, 'mouseup');
  let link = null;                      // nową kartę otwiera wtyczka, bo samej stronie przeglądarka by jej nie pozwoliła
  const catcher = (e) => {
    const a = e.composedPath().find((n) => n.tagName === 'A' && n.href);
    if (a && !e.defaultPrevented && /^https?:/.test(a.href) && a.target && !/^_(self|top|parent)$/.test(a.target)) { e.preventDefault(); link = a.href; }
  };
  window.addEventListener('click', catcher);
  try { send(MouseEvent, 'click'); } finally { window.removeEventListener('click', catcher); }
  return { opened: link };
}
function insert(text, enter) {
  const el = globalThis.__rigidLast, doc = el.ownerDocument;
  if (text !== null) {
    el.focus();
    if (text === '') doc.execCommand('delete');
    else doc.execCommand('insertText', false, text);
  }
  if (enter) {
    const key = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true, composed: true };
    const go = el.dispatchEvent(new KeyboardEvent('keydown', key)) && el.dispatchEvent(new KeyboardEvent('keypress', key));
    el.dispatchEvent(new KeyboardEvent('keyup', key));
    if (go && el.tagName === 'INPUT' && el.form) el.form.requestSubmit();
    else if (go && el.tagName !== 'INPUT') doc.execCommand(el.isContentEditable ? 'insertParagraph' : 'insertText', false, '\n');
  }
}
function track() {
  if (globalThis.__rigidMouse) return;
  globalThis.__rigidMouse = { x: -1, y: -1, t: -1e9 };
  addEventListener('mousemove', (e) => { if (e.isTrusted) globalThis.__rigidMouse = { x: e.clientX, y: e.clientY, t: performance.now() }; }, { capture: true, passive: true });
}
const state = () => ({ title: document.title, url: location.href, ready: document.readyState });

const base64 = async (blob) => {
  const bytes = new Uint8Array(await blob.arrayBuffer()), parts = [];
  for (let i = 0; i < bytes.length; i += 0x8000) parts.push(String.fromCharCode(...bytes.subarray(i, i + 0x8000)));
  return btoa(parts.join(''));
};
async function pagePicture(url) {
  const r = await fetch(url, { cache: 'force-cache' });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  const blob = await r.blob();
  return new Promise((done) => { const f = new FileReader(); f.onload = () => done(f.result.split(',')[1]); f.readAsDataURL(blob); });
}

// Na czas nagrywania każda strona zapamiętuje, kiedy mysz się po niej ruszała.
async function watch(on) {
  if (on === recording) return;
  recording = on;
  await chrome.scripting.unregisterContentScripts({ ids: ['mouse'] }).catch(() => {});
  if (!on) return;
  await chrome.scripting.registerContentScripts([{ id: 'mouse', matches: ['<all_urls>'], js: ['mouse.js'], runAt: 'document_start', persistAcrossSessions: false }]);
  for (const t of await chrome.tabs.query({ active: true })) await inPage(t.id, track, [], null).catch(() => {});
}

// --- karty ----------------------------------------------------------------

const brief = (t) => ({ id: t.id, title: t.title || '', url: t.url || t.pendingUrl || '', opener: t.openerTabId ?? null, index: t.index, window: t.windowId, active: t.active, loading: t.status !== 'complete' });

/* Karta, którą widać. title: tytuł okna wybranego w makrze, gdy okien jest kilka. */
async function front({ title }) {
  const windows = await chrome.windows.getAll({ populate: true, windowTypes: ['normal'] });
  const shown = windows.map((w) => ({ w, tab: w.tabs.find((t) => t.active) })).filter((x) => x.tab);
  const named = title ? shown.filter((x) => x.tab.title && title.startsWith(x.tab.title)) : [];
  const last = await chrome.windows.getLastFocused({ windowTypes: ['normal'] }).catch(() => null);
  const pick = named.length === 1 ? named[0] : shown.find((x) => last && x.w.id === last.id) || shown[0];
  return pick ? brief(pick.tab) : null;
}

const OPS = {
  front,
  tabs: async () => (await chrome.tabs.query({ windowType: 'normal' })).map(brief),
  tab: async ({ tab }) => brief(await chrome.tabs.get(tab)),
  open: async ({ url, tab }) => brief(tab ? await chrome.tabs.update(tab, { url }) : await chrome.tabs.create({ url })),
  activate: async ({ tab }) => { await chrome.tabs.update(tab, { active: true }); },
  state: ({ tab }) => inPage(tab, state, [], null),
  find: ({ tab, job }) => inPage(tab, find, [job]),
  text: ({ tab }) => inPage(tab, () => __rigidText()),
  async press({ tab, x, y }) {
    const out = await inPage(tab, press, [x, y], null);
    if (!out) throw new Error('the page changed before the click');
    if (out.opened) await chrome.tabs.create({ url: out.opened, openerTabId: tab });
  },
  insert: ({ tab, text, enter }) => inPage(tab, insert, [text ?? null, !!enter], null),
  async picture({ tab, url }) {
    if (/^https?:/.test(url)) {
      try {
        const r = await fetch(url, { credentials: 'include', cache: 'force-cache' });
        if (r.ok) return base64(await r.blob());
      } catch { /* spróbuje sama strona */ }
    }
    return inPage(tab, pagePicture, [url], null);
  },
  async shot({ tab }) {
    const { windowId } = await chrome.tabs.get(tab);
    return (await chrome.tabs.captureVisibleTab(windowId, { format: 'png' })).split(',')[1];
  },
  watch: ({ on }) => watch(!!on),
  async hover({ title }) {
    const tab = await front({ title });
    if (!tab) return null;
    await inPage(tab.id, track, [], null);
    return { tab: tab.id, ...(await inPage(tab.id, find, [{ do: 'hover' }])) };
  },
};

chrome.alarms.create('connect', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(connect);
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.tabs.onActivated.addListener(connect);
chrome.action.onClicked.addListener(connect);
connect();
