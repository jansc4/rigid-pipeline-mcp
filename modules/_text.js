// modules/_text.js: główna treść strony jako tekst, bez menu i stopki.
() => {
  const text = (e) => (e ? e.innerText || '' : '').trim(), whole = text(document.body);
  for (const s of ['article', 'main', '[role=main]']) {
    const found = document.querySelectorAll(s);
    if (found.length === 1 && text(found[0]).length > Math.max(200, whole.length / 3)) return text(found[0]);
  }
  return whole;
}
