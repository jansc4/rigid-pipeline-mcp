"""Próba klocka „Start” na wirtualnym pulpicie: prawdziwy skrót KDE i nowy plik.
KWIN_WAYLAND_NO_PERMISSION_CHECKS=1 T=70 tools/virtual-desktop/run.sh .venv/bin/python "$PWD/tools/virtual-desktop/try_start.py" "$PWD" """
import os, sys, time, subprocess, pathlib
root=sys.argv[1]; sys.path.insert(0, root); os.chdir(root)
d=pathlib.Path(os.environ["N"])/f"proba{os.getpid()}"; d.mkdir()
os.environ.update(RIGID_ENGINE_HOME=str(d/"e"), RIGID_ENGINE_PORT="0")
from engine import client
from modules._portal import PortalInput
u=lambda op,**a: client.call(op,by="user",**a)
mu=d/"Muzyka"; mu.mkdir(); (mu/"stara.mp3").write_text("x")
u("create",name="skrot"); u("add",macro="skrot",step={"block":"start","args":{"keys":"ctrl+alt+m"}}); u("add",macro="skrot",step={"block":"log","args":{"text":"od {start.how}"}})
u("create",name="drugi"); u("add",macro="drugi",step={"block":"start","args":{"keys":"ctrl+alt+m"}})
u("create",name="plik"); u("add",macro="plik",step={"block":"start","args":{"folder":str(mu),"pattern":"*.mp3"}}); u("add",macro="plik",step={"block":"log","args":{"text":"{start.name} {start.how}"}})
time.sleep(4)
show=lambda n: u("show",macro=n)["macro"]
for n in ("skrot","drugi","plik"): print(n, show(n)["start"])
with PortalInput(10) as p:
    p.key("ctrl+alt+m"); time.sleep(3)
print("po skrocie", (show("skrot")["run"] or {}).get("log"))
with open(mu/"nowa.mp3","w") as f:
    f.write("a"); f.flush(); time.sleep(6); print("w trakcie kopiowania", show("plik")["run"])
time.sleep(5); print("po kopiowaniu", (show("plik")["run"] or {}).get("log"))
r=subprocess.run([root+"/makro","uruchom","skrot"],capture_output=True,text=True,stdin=subprocess.DEVNULL); print("makro:", r.returncode, r.stdout, r.stderr)
u("start",macro="skrot",on=False); time.sleep(2.5); print("drugi po zwolnieniu", show("drugi")["start"]["problem"])
client.stop()
