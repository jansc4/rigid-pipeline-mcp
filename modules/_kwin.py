"""
modules/_kwin.py — pyta KWin o to, czego nie podaje zwykłe D-Bus: gdzie jest mysz,
jakie okno jest pod nią i które jest aktywne.

Mały skrypt działa w KWin raz i odsyła odpowiedź na nasze połączenie D-Bus.
Na Waylandzie innej drogi do pozycji myszy nie ma.
"""

import json
import secrets
import tempfile
import threading
from contextlib import contextmanager

from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call, new_method_return
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

_REPLY = "rigid.Reply"
_SEE = """
function see() {
var list = workspace.stackingOrder || workspace.clientList();
var pos = workspace.cursorPos, active = workspace.activeWindow || workspace.activeClient || null, under = "";
function root(w) { while (w && w.transientFor) w = w.transientFor; return w; }
function id(w) { return w ? String(w.internalId) : ""; }
for (var i = list.length - 1; i >= 0 && !under; i--) {
    var w = list[i], g = w.frameGeometry;
    if (w.minimized || String(w.resourceClass) === "rigid-overlay" || w.desktopWindow || w.dock || w.notification || w.onScreenDisplay || w.skipTaskbar && !w.transientFor) continue;
    if (pos.x >= g.x && pos.x < g.x + g.width && pos.y >= g.y && pos.y < g.y + g.height) under = id(root(w));
}
var screens = [], all = workspace.screens || [];
for (var j = 0; j < all.length; j++) { var s = all[j].geometry; screens.push([s.x, s.y, s.width, s.height]); }
for (var k = 0; !all.length && k < workspace.numScreens; k++) { var a = workspace.clientArea(KWin.ScreenArea, k, 1); screens.push([a.x, a.y, a.width, a.height]); }
return {screens: screens, x: pos.x, y: pos.y, under: under, active: id(root(active)), focus: id(active)};
}
function say(what) { callDBus("%s", "/", "%s", "say", JSON.stringify(what)); }
"""
_LAYOUT = """
var list = workspace.stackingOrder || [], active = workspace.activeWindow || workspace.activeClient, order = [], screens = [], i;
if (active) order.push(String(active.internalId));      // Plasma 5 nie mówi, które okno było używane wcześniej
for (i = list.length - 1; i >= 0; i--) if (list[i].normalWindow) order.push(String(list[i].internalId));
if (workspace.screens) for (i = 0; i < workspace.screens.length; i++) screens.push(workspace.screens[i].geometry);
else for (i = 0; i < workspace.numScreens; i++) screens.push(workspace.clientArea(KWin.ScreenArea, i, workspace.currentDesktop));
callDBus("%s", "/", "%s", "say", JSON.stringify({order: order, screens: screens.map(function (g) { return [g.x, g.y, g.width, g.height]; })}));
"""
_ONCE = _SEE + "say(see());"
_WATCH = _SEE + """
var still = new QTimer(), resting = false;
still.singleShot = true;
still.interval = 200;
still.timeout.connect(function () { resting = true; say(see()); });
workspace.cursorPosChanged.connect(function () { if (resting) say(null); resting = false; still.start(); });
still.start();
"""
_lock = threading.Lock()


def look() -> dict:
    """{screens, x, y, under, active, focus}: screens to prostokąty monitorów, under i active to id okien głównych, focus to dokładnie to, co ma klawiaturę."""
    with _lock, _running(_ONCE) as hear:
        return hear(3)


def layout() -> dict:
    """{order: id okien od ostatnio używanego, screens: monitory [x, y, w, h] od lewej, a jeden nad drugim od góry}"""
    with _lock, _running(_LAYOUT) as hear:
        found = hear(3)
    return {"order": list(dict.fromkeys(found["order"])), "screens": sorted(found["screens"])}


def watch(tell, going) -> None:
    """Dopóki going(), woła tell z tym co look(), gdy mysz stanie, i tell(None), gdy znowu ruszy."""
    with _running(_WATCH) as hear:
        while going():
            try:
                said = hear(0.5)
            except TimeoutError:
                continue
            tell(said)


@contextmanager
def _running(text: str):
    """Skrypt działa w KWin do końca bloku; daje funkcję, która czeka na jego następne słowo."""
    name = f"rigid-{secrets.token_hex(4)}"
    with open_dbus_connection(bus="SESSION") as bus, tempfile.NamedTemporaryFile("w", suffix=".js") as script:
        script.write(text % (bus.unique_name, _REPLY))
        script.flush()

        def call(path: str, interface: str, method: str, signature: str = "", body: tuple = ()):
            address = DBusAddress(path, "org.kde.KWin", interface)
            return unwrap_msg(bus.send_and_get_reply(new_method_call(address, method, signature, body), timeout=3))

        number = call("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", (script.name, name))[0]
        try:
            with bus.filter(_Say(), bufsize=16) as said:
                for path in (f"/Scripting/Script{number}", f"/{number}"):       # Plasma 6, Plasma 5
                    try:
                        call(path, "org.kde.kwin.Script", "run")
                        break
                    except Exception as problem:
                        failed = problem
                else:
                    raise ValueError(f"KWin did not run the script: {failed}")

                def hear(seconds: float):
                    message = bus.recv_until_filtered(said, timeout=seconds)
                    bus.send(new_method_return(message))
                    return json.loads(message.body[0])
                yield hear
        finally:
            call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", (name,))


class _Say:
    """Filtr jeepney: tylko odpowiedź naszego skryptu."""

    def matches(self, message) -> bool:
        fields = message.header.fields
        return message.header.message_type is MessageType.method_call and fields.get(HeaderFields.interface) == _REPLY
