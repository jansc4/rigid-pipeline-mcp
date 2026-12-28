// Tylko w czasie nagrywania: pamięta, kiedy i gdzie mysz ostatnio ruszyła się na stronie.
globalThis.__rigidMouse || (globalThis.__rigidMouse = { x: -1, y: -1, t: -1e9 },
  addEventListener('mousemove', (e) => { if (e.isTrusted) globalThis.__rigidMouse = { x: e.clientX, y: e.clientY, t: performance.now() }; }, { capture: true, passive: true }));
