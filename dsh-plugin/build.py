"""Składa client.js z engine/web/graph.js i window.js: `uv run python dsh-plugin/build.py`."""

from pathlib import Path

HERE = Path(__file__).parent
HEAD = """\
// Plik składany przez build.py z engine/web/graph.js i window.js. Nie zmieniaj go ręcznie.
window.__ModuleLoader__.load({
  id: 'dsh-rigid-macros',
  factory(require) {
    const React = require('react');
"""
TAIL = """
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
"""


def client() -> str:
    source = "".join((HERE.parent / "engine" / "web" / name).read_text("utf-8") for name in ("graph.js", "window.js"))
    return HEAD + source + TAIL


if __name__ == "__main__":
    (HERE / "client.js").write_text(client(), "utf-8")
