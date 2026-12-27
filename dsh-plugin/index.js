/**
 * Część wtyczki po stronie harnessa: przekazuje zapytania okna do silnika
 * makr na 127.0.0.1. Token silnika zostaje tutaj i nie trafia do strony,
 * a dostępu do samej trasy pilnuje logowanie harnessa.
 */
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const name = 'dsh-rigid-macros';
export const inject = ['webServer'];

const PREFIX = '/rigid-macros';
const ROUTES = { '/api/state': 'GET', '/api/image': 'GET', '/api/call': 'POST' };
const MAX_BODY = 5_000_000;

/** Uruchamia silnik, jeśli nie działa, i zwraca jego adres z tokenem. */
function startEngine(root) {
  const python = path.join(root, '.venv', 'bin', 'python');
  const [file, args] = existsSync(python) ? [python, []] : ['uv', ['run', 'python']];
  return new Promise((resolve, reject) => {
    execFile(file, [...args, '-m', 'engine', 'url'], { cwd: root, timeout: 60_000 }, (error, out, err) => {
      const found = /http:\/\/127\.0\.0\.1:(\d+)\/#token=(\S+)/.exec(out || '');
      if (found) resolve({ port: Number(found[1]), token: found[2] });
      else reject(new Error(`Nie udało się uruchomić silnika makr w ${root}: ${String(err || error || 'brak adresu').trim().slice(-300)}`));
    });
  });
}

function reply(res, status, error) {
  if (res.headersSent) return res.destroy();
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  res.end(JSON.stringify({ error }));
}

async function readBody(req) {
  const parts = [];
  let size = 0;
  for await (const part of req) {
    size += part.length;
    if (size > MAX_BODY) throw new Error('Za duże zapytanie');
    parts.push(part);
  }
  return Buffer.concat(parts);
}

function forward(engine, method, target, body, res) {
  return new Promise((resolve, reject) => {
    const out = http.request({ host: '127.0.0.1', port: engine.port, method, path: target,
      headers: { authorization: `Bearer ${engine.token}`, ...(body ? { 'content-length': body.length } : {}) } }, (answer) => {
      if (answer.statusCode === 401) { answer.resume(); return reject(new Error('token')); }
      res.writeHead(answer.statusCode, { 'content-type': answer.headers['content-type'] || 'application/json', 'cache-control': 'no-store' });
      answer.pipe(res);
      answer.on('end', resolve);
      answer.on('error', () => { res.destroy(); resolve(); });
    });
    res.on('close', () => out.destroy());
    out.on('error', (e) => (res.destroyed || res.headersSent ? resolve() : reject(e)));
    out.end(body);
  });
}

export function apply(ctx, config = {}) {
  const root = config.root || path.dirname(path.dirname(fileURLToPath(import.meta.url)));
  let engine = null;      // obietnica, żeby kilka okien nie uruchamiało silnika naraz
  const connect = () => {
    engine ??= startEngine(root).catch((e) => { engine = null; throw e; });
    return engine;
  };

  const handler = async (req, res) => {
    const url = new URL(req.url, 'http://x');
    const target = url.pathname.slice(PREFIX.length);
    if (ROUTES[target] !== req.method) return reply(res, 404, 'Nie ma takiego adresu');
    // własny nagłówek: obca strona nie wyśle go bez zgody przeglądarki
    if (req.headers['x-rigid-macros'] !== '1') return reply(res, 403, 'Brak nagłówka okna makr');
    try {
      const body = req.method === 'POST' ? await readBody(req) : null;
      const used = await connect();
      try {
        await forward(used, req.method, target + url.search, body, res);
      } catch (e) {
        // Silnik zmienił port albo nie działa. Powtarzamy tylko to, co na pewno nie dotarło.
        if (e.code !== 'ECONNREFUSED' && e.message !== 'token') throw e;
        engine = null;
        await forward(await connect(), req.method, target + url.search, body, res);
      }
    } catch (e) {
      reply(res, 502, e instanceof Error ? e.message : String(e));
    }
  };

  ctx.effect(() => ctx.webServer.register({ kind: 'prefix', path: PREFIX, handler }), 'dsh-rigid-macros: route');
}
