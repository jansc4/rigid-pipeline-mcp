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
from pathlib import Path

from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call, new_method_return
from jeepney.io.blocking import open_dbus_connection
from jeepney.wrappers import unwrap_msg

_REPLY = "rigid.Reply"
_SCRIPT = """
var list = workspace.stackingOrder || workspace.clientList();
var pos = workspace.cursorPos, active = workspace.activeWindow || workspace.activeClient || null, under = "";
function root(w) { while (w && w.transientFor) w = w.transientFor; return w; }
function id(w) { return w ? String(w.internalId) : ""; }
for (var i = list.length - 1; i >= 0 && !under; i--) {
    var w = list[i], g = w.frameGeometry;
    if (w.minimized || w.desktopWindow || w.dock || w.notification || w.onScreenDisplay || w.skipTaskbar && !w.transientFor) continue;
    if (pos.x >= g.x && pos.x < g.x + g.width && pos.y >= g.y && pos.y < g.y + g.height) under = id(root(w));
}
callDBus("%s", "/", "%s", "say", JSON.stringify({x: pos.x, y: pos.y, under: under, active: id(root(active)), focus: id(active)}));
"""
_lock = threading.Lock()


def look() -> dict:
    """{x, y, under, active, focus}: under i active to id okien głównych, focus to dokładnie to, co ma klawiaturę."""
    name = f"rigid-{secrets.token_hex(4)}"
    with _lock, open_dbus_connection(bus="SESSION") as bus, tempfile.NamedTemporaryFile("w", suffix=".js") as script:
        script.write(_SCRIPT % (bus.unique_name, _REPLY))
        script.flush()

        def call(path: str, interface: str, method: str, signature: str = "", body: tuple = ()):
            address = DBusAddress(path, "org.kde.KWin", interface)
            return unwrap_msg(bus.send_and_get_reply(new_method_call(address, method, signature, body), timeout=3))

        number = call("/Scripting", "org.kde.kwin.Scripting", "loadScript", "ss", (script.name, name))[0]
        try:
            with bus.filter(_Say(), bufsize=1) as said:
                for path in (f"/Scripting/Script{number}", f"/{number}"):       # Plasma 6, Plasma 5
                    try:
                        call(path, "org.kde.kwin.Script", "run")
                        break
                    except Exception as problem:
                        failed = problem
                else:
                    raise ValueError(f"KWin did not run the script: {failed}")
                message = bus.recv_until_filtered(said, timeout=3)
                bus.send(new_method_return(message))
                return json.loads(message.body[0])
        finally:
            call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "s", (name,))


class _Say:
    """Filtr jeepney: tylko odpowiedź naszego skryptu."""

    def matches(self, message) -> bool:
        fields = message.header.fields
        return message.header.message_type is MessageType.method_call and fields.get(HeaderFields.interface) == _REPLY
