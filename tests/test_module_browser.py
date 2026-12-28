"""Klocki przeglądarki na prawdziwym Chrome bez okna; strony podaje mały serwer w teście."""

import os
import shutil
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
import pytest
import uvicorn

from engine.core import Engine
from engine.server import App
from modules import _chrome, browser
from modules import _extension as own

CHROME = next((c for c in (os.environ.get("DSH_CHROME_BIN"), "/opt/pw-browsers/chromium", *map(
    shutil.which, ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser"))) if c and Path(c).exists()), None)
pytestmark = pytest.mark.skipif(CHROME is None, reason="nie ma Chrome")


def picture(color, size=(300, 200)) -> bytes:
    return cv2.imencode(".png", np.full((size[1], size[0], 3), color, np.uint8))[1].tobytes()


PAGES = {
    "/form": """<title>Formularz</title><label for=n>Imię i nazwisko</label><input id=n><input placeholder="Miasto" value="Łódź">
        <label><input type=checkbox id=c> Zgadzam się</label><input type=password aria-label="Hasło"><textarea aria-label="Uwagi" maxlength=5></textarea>
        <select aria-label="Kraj"><option>Polska<option value=cz>Czechy</select><div contenteditable aria-label="Notatka">stare</div>
        <input type=date aria-label="Dzień">
        <button onclick="document.title='Wysłano '+n.value+' '+c.checked">Wyślij</button><button disabled id=d>Pobierz</button>
        <button>Usuń</button><button>Usuń</button><a href="/next" target=_blank>Nowa karta</a> <a href="/next">Dalej</a>
        <p>Koniec <b>strony</b></p><button onclick="setTimeout(()=>d.disabled=false,700)">Przygotuj</button>
        <button onclick="alert('Na pewno?')">Alarm</button><div id=h></div><script>h.attachShadow({mode:'open'}).innerHTML='<button onclick="document.title=1">W cieniu</button>'</script>
        <iframe srcdoc="<button onclick='parent.document.title=2'>W ramce</button>" style="margin-top:900px"></iframe>""",
    "/next": "<title>Następna</title><nav>menu</nav><article>Rozdział 1. " + "Był ciemny wieczór. " * 30 + "</article>",
    "/cover": "<title>Baner</title><button>Kup</button><div style='position:fixed;inset:0;background:#fff'>Ciasteczka</div>",
    "/own": "<title>Makra</title><div class='rpw-bar'><button>Zezwól</button></div>",
    **{f"/photo{i}": f"<title>Zdjęcie {i}</title><img src=/small.png><img src=/kot{i}.png alt='Kot {i}'>" for i in (1, 2, 3)},
}


@pytest.fixture(scope="module")
def site():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            image = self.path.endswith(".png")
            if image:
                body = picture((10, 20, 30), (20, 20)) if "small" in self.path else picture((0, 0, 50 * int(self.path[4])))
            else:
                body = PAGES.get(self.path, "<title>?</title>").encode()
            self.send_response(200)
            self.send_header("content-type", "image/png" if image else "text/html; charset=utf-8")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def chrome(tmp_path_factory):
    """Chrome uruchamia sam moduł, tak jak u człowieka, tylko bez okna. Ma też wtyczkę, więc ten sam gra obie przeglądarki."""
    folder = tmp_path_factory.mktemp("engine")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    own.LINK.secret = own.install(folder, sock.getsockname()[1], usual=False)
    server = uvicorn.Server(uvicorn.Config(App(Engine(folder), "t").asgi(), log_level="warning", ws_max_size=2**27, timeout_graceful_shutdown=1))
    threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True).start()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])
    profile = tmp_path_factory.mktemp("profile")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DSH_CHROME_PORT", port)
        patch.setenv("DSH_CHROME_PROFILE", str(profile))
        patch.setenv("DSH_CHROME_BIN", CHROME)
        patch.setattr(_chrome, "EXTRA_ARGS", ["--headless=new", "--no-sandbox", f"--load-extension={folder / 'browser-extension'}", "about:blank"])
        yield port
    subprocess.run(["pkill", "-f", f"user-data-dir={profile}"])
    server.should_exit = True


@pytest.fixture(params=["agent", "mine"])
def web(chrome, site, tmp_path, request, monkeypatch):
    """Te same klocki w Chrome agenta i przez wtyczkę w przeglądarce człowieka."""
    if request.param == "mine":
        with _chrome.Chrome(_chrome_context()):
            pass
        end = time.monotonic() + 10
        while not own.LINK.browser and time.monotonic() < end:
            time.sleep(0.1)
        assert own.LINK.browser == "chrom"
        monkeypatch.setattr(browser, "running", lambda: False)
    engine = Engine(tmp_path / "engine")
    engine.op_create("user", "w")

    def _web(block, by="user", **args):
        out = engine.do(by, "w", {"block": block, "args": args, "save_as": "x"})
        return engine.runs["w"]["values"].get("x") if out["ok"] else "błąd: " + out["error"]
    _web.engine, _web.site, _web.mine = engine, site, request.param == "mine"
    yield _web
    if _chrome._get("version"):
        with _chrome.Chrome(_chrome_context()) as c:            # następny test zaczyna od pustej przeglądarki
            for t in c.tabs():
                if t["url"] != "about:blank":
                    c.call("Target.closeTarget", targetId=t["id"])


def _chrome_context():
    from engine.blocks import Context
    return Context()


def test_fill_and_click(web):
    assert web("open_page", address=web.site + "/form") == "Formularz"
    web("page_fill", element="imię i nazwisko", content="Żółw 🐢")
    web("page_click", element="Zgadzam się")
    web("page_click", element="Wyślij")
    assert web("go_to_tab", tab="/form") == "Wysłano Żółw 🐢 true"
    web("page_fill", element="Zgadzam się", content="no")
    web("page_fill", element="Miasto", content=" i Kraków", replace=False)
    assert web("page_text", element="Miasto", what="value") == "Łódź i Kraków"
    assert web("page_text", element="Zgadzam się", what="value") == "no"
    web("page_fill", element="Kraj", content="czechy")
    assert web("page_text", element="Kraj", what="value") == "Czechy"
    web("page_fill", element="Notatka", content="nowe\nlinie")
    assert web("page_text", element="Notatka", what="value").split() == ["nowe", "linie"]
    web("page_fill", element="Dzień", content="2026-12-31")
    assert web("page_text", element="Dzień", what="value") == "2026-12-31"


def test_shadow_dom_and_frames(web):
    web("open_page", address=web.site + "/form")
    web("page_click", element="W cieniu")
    assert web("go_to_tab", tab="/form") == "1"
    web("page_click", element="W ramce")
    assert web("go_to_tab", tab="/form") == "2"


def test_problems_say_what_to_do(web):
    web("open_page", address=web.site + "/form")
    assert "2 elements fit 'Usuń'; give nth: 1) button" in web("page_click", element="Usuń", timeout=0.3)
    assert "błąd" not in str(web("page_click", element="Usuń", nth=2))
    missing = web("page_click", element="Kup teraz", timeout=0.3)
    assert "no 'Kup teraz' on the page" in missing and 'button "Wyślij"' in missing
    assert "password field" in web("page_fill", element="Hasło", content="x")
    assert "4 of 9 characters" in web("page_fill", element="Uwagi", content="za długie!")
    assert "it has: Polska, Czechy" in web("page_fill", element="Kraj", content="Peru")
    assert "greyed out" in web("page_click", element="Pobierz", timeout=0.3)
    assert "not a valid css selector" in web("page_click", element="css:##")
    if not web.mine:                                            # wtyczka nie widzi treści pytania i czeka 15 s
        assert "asks a question, only the user can answer it: Na pewno?" in web("page_click", element="Alarm")


def test_wait(web):
    web("open_page", address=web.site + "/form")
    assert "did not become active" in web("page_wait", element="Pobierz", until="enabled", timeout=0.3)
    web("page_click", element="Przygotuj")
    assert "błąd" not in str(web("page_wait", element="Pobierz", until="enabled", timeout=5))
    assert "still there" in web("page_wait", element="Koniec strony", until="gone", timeout=0.3)
    assert "did not appear" in web("page_wait", element="Gotowe", timeout=0.3)


def test_text_links_and_new_tab(web):
    web("open_page", address=web.site + "/form")
    assert web("page_text", element="Dalej", what="link") == web.site + "/next"
    web("page_click", element="Nowa karta")
    assert web("go_to_tab", tab="Następna") == "Następna"
    text = web("page_text")
    assert text.startswith("Rozdział 1.") and "menu" not in text
    web("go_to_tab", tab="Formularz")
    web("page_click", element="Dalej")
    assert len([t for t in web("browser_tabs", filter="/next")]) == 2


def test_covered_element(web):
    web("open_page", address=web.site + "/cover")
    assert 'covered by div "Ciasteczka"' in web("page_click", element="Kup", timeout=0.3)


def test_a_macro_can_not_press_its_own_allow_button(web):
    web("open_page", address=web.site + "/own")
    assert "macro window" in web("page_click", element="Zezwól")
    assert "macro window" in web("page_text")


def test_addresses(web):
    assert "only http and https" in web("open_page", address="file:///etc/passwd")
    assert "only http and https" in web("open_page", address="javascript:alert(1)")
    assert web("open_page", address=web.site.removeprefix("http://") + "/next") == "Następna"
    assert "can't open" in web("open_page", address="http://127.0.0.1:1/")


def test_next_and_previous_follow_the_tab_bar(web):
    for i in (1, 2, 3):
        web("open_page", address=f"{web.site}/photo{i}")
    assert web("go_to_tab", tab="Zdjęcie 1") == "Zdjęcie 1"
    assert [web("go_to_tab", to="next") for _ in range(2)] == ["Zdjęcie 2", "Zdjęcie 3"]
    assert web("go_to_tab", to="previous") == "Zdjęcie 2"
    assert "3 tabs fit" in web("go_to_tab", tab="Zdjęcie")
    assert "no tab 'Pies'" in web("go_to_tab", tab="Pies")


def test_a_tab_that_only_pretends_to_be_visible(web):
    """Tak robi agent z chrome-devtools-mcp na swojej karcie, także gdy leży w tle."""
    if web.mine:
        pytest.skip("dotyczy Chrome agenta")
    web("open_page", address=web.site + "/form")
    with _chrome.Chrome(_chrome_context()) as agent:
        agent.front().call("Emulation.setFocusEmulationEnabled", enabled=True)
        web("open_page", address=web.site + "/next")
        web.engine.runs["w"]["shared"].clear()
        assert web("page_text").startswith("Rozdział 1.")
        web("go_to_tab", tab="/form")
        web("page_click", element="Wyślij")
        assert agent.front().js("document.title").startswith("Wysłano")
        # nowa karta agenta w tle jest „nowsza” od tej, którą widać
        tab = agent.call("Target.createTarget", url=web.site + "/photo1", background=True)["targetId"]
        agent.page(tab).call("Emulation.setFocusEmulationEnabled", enabled=True)
        time.sleep(0.3)
        web("page_click", element="Wyślij")
        assert web("go_to_tab", to="next") == "Następna"


def test_picture_from_every_tab(web, tmp_path):
    """Przypadek Jana: zdjęcie z każdej karty do notatki, bez myszy i ze zgodą tylko raz."""
    for i in (1, 2, 3):
        web("open_page", address=f"{web.site}/photo{i}")
    vault, engine = tmp_path / "vault", web.engine
    vault.mkdir()
    mid = engine.op_create("user", "zdjęcia", steps=[
        {"block": "browser_tabs", "args": {"filter": "Zdjęcie"}, "save_as": "karty"},
        {"block": "each", "args": {"list": "{karty}"}, "steps": [
            {"block": "go_to_tab", "args": {"tab": "{item.id}"}},
            {"block": "page_image", "args": {"to": str(vault)}, "save_as": "obraz"},
            {"block": "write_file", "args": {"path": str(vault / "n.md"), "content": "![[{obraz.name}]]", "mode": "append"}}]}])["id"]
    assert not engine.view(engine._macro("zdjęcia"))["problems"]
    for _ in range(2):
        engine.op_run("user", "zdjęcia")
        assert engine.wait("zdjęcia", 30) and engine.runs[mid]["ask"]["consent"] == "browser"
        engine.op_allow("user", "zdjęcia")
        engine.wait("zdjęcia", 30)
        assert engine.runs[mid]["status"] == "done", engine.runs[mid]["error"]
    assert {p.name for p in vault.glob("*.png")} == {f"Kot {i}{again}.png" for i in (1, 2, 3) for again in ("", " 2")}
    assert (vault / "Kot 2.png").read_bytes() == picture((0, 0, 100))
    assert sorted((vault / "n.md").read_text().split("\n"))[-1] == "![[Kot 3.png]]"


def test_pictures_from_elsewhere(web, tmp_path):
    """Karta z samym obrazem (jak u Jana), obraz z innej strony, canvas i element bez pliku."""
    web("open_page", address=web.site + "/kot2.png")
    assert Path(web("page_image", to=str(tmp_path))["path"]).read_bytes() == picture((0, 0, 100))
    other = web.site.replace("127.0.0.1", "localhost")
    PAGES["/mixed"] = f"""<title>Różne</title><img src={other}/kot3.png alt=obcy>
        <canvas width=40 height=30 title=rysunek></canvas><svg aria-label=wykres width=50 height=40><rect width=50 height=40 fill=red /></svg>"""
    web("open_page", address=web.site + "/mixed")
    assert Path(web("page_image", element="obcy", to=str(tmp_path))["path"]).read_bytes() == picture((0, 0, 150))
    for name, size in (("rysunek", (30, 40)), ("wykres", (40, 50))):
        got = web("page_image", element=name, to=str(tmp_path))
        assert cv2.imread(got["path"]).shape[:2] == size and (got["height"], got["width"]) == size


def test_example_from_the_skill(macro, chrome, site, tmp_path):
    from engine import client
    from tests.test_skill_examples import calls
    (tmp_path / "vault").mkdir()
    with _chrome.Chrome(_chrome_context()) as c:
        for i in (1, 2):
            PAGES[f"/p{i}"] = f"<title>Photo {i}</title><img src=/kot{i}.png>"
            c.call("Target.createTarget", url=f"{site}/p{i}")
        time.sleep(0.5)
    for tool, args in calls("8", str(tmp_path)):
        text = macro(tool, **args)
        if tool in ("do", "run"):
            client.call("allow", by="user", macro="Photos")
            text = macro(tool, **args) if tool == "do" else macro("show", macro="Photos", wait_seconds=20)
    assert "status: done" in text, text
    assert sorted((tmp_path / "vault/photos.md").read_text().split("\n"))[-2:] == ["![[Photo 1.png]]", "![[Photo 2.png]]"]


def test_the_model_sees_elements_and_asks_once(web):
    engine = web.engine
    step = {"block": "open_page", "args": {"address": web.site + "/form"}}
    assert "has to allow this first" in engine.do("model", "w", step)["error"]
    engine.op_allow("user", "w")
    assert 'button "Wyślij"' in engine.do("model", "w", step)["text"]
    assert engine.do("model", "w", {"block": "page_click", "args": {"element": "Wyślij"}})["ok"]


def test_closed_tab_and_try_button(web):
    web("open_page", address=web.site + "/next")
    engine = web.engine
    engine.op_add("user", "w", {"block": "page_text", "args": {}})
    assert engine.try_step("w", len(engine.macros["w"]["steps"]))["output"].startswith("Rozdział 1.")
    with _chrome.Chrome(_chrome_context()) as c:
        c.call("Target.closeTarget", targetId=next(t["id"] for t in c.tabs() if t["url"].endswith("/next")))
    time.sleep(0.2)
    assert "was closed" in web("page_click", element="x")
