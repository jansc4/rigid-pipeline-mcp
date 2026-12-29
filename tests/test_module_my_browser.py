"""Klocki „Wtyczka”: prawdziwe Chromium z wtyczką, bez portu debugowania po stronie klocków."""

import threading
import time
from pathlib import Path

import pytest

from modules import _chrome, browser
from modules import _extension as own
from tests.test_module_browser import PAGES, _chrome_context, chrome, picture, pytestmark, site, web  # noqa: F401

PAGES |= {
    "/list": """<title>Spis</title><nav><a href=/next>Menu</a></nav><div id=toc><a href=/c1><img src=/kot1.png></a><a href=/c1>Rozdział 1</a>
        <a href=/c2>Rozdział 2</a><a href=/c3 style="display:none">Ukryty</a><a href="javascript:void 0">Nic</a></div><img src=/small.png><img src=/kot2.png alt="Kot 2">""",
    "/c1": "<title>Rozdział 1</title><article>Treść pierwsza</article>", "/c2": "<title>Rozdział 2</title><article>Treść druga</article>",
    "/keys": """<title>Galeria</title><input aria-label=Szukaj><script>let n=1;onkeydown=(e)=>{if(e.key==='ArrowRight')document.title='Zdjęcie '+(++n);
        if(e.key==='K'&&e.shiftKey)document.title='duże K'}</script>""",
    "/long": """<title>Długa</title><div id=d></div><p id=end>koniec</p><script>let n=0;const more=()=>{if(n++<4)d.insertAdjacentHTML('beforeend',`<p style="height:1500px">część ${n}</p>`)};more();
        let busy=0;onscroll=()=>{if(!busy&&innerHeight+scrollY>=document.body.scrollHeight-50){busy=1;setTimeout(()=>{more();busy=0},400)}}</script>""",
    "/pane": """<title>Panel</title><style>html,body{margin:0;height:100%;overflow:hidden}</style><div id=p style="height:100vh;overflow:auto" onscroll="document.title='przewinięte '+(p.scrollTop>0)">
        <div style="height:5000px">x</div></div>""",
}


@pytest.fixture
def mine(web):
    if not web.mine:
        pytest.skip("tylko przez wtyczkę")
    return web


def _agent(url, act):
    with _chrome.Chrome(_chrome_context()) as c:
        return act(c.page(next(t["id"] for t in c.tabs() if t["url"].endswith(url))))


def test_always_the_users_browser_even_next_to_the_agents_chrome(mine, monkeypatch):
    monkeypatch.setattr(browser, "running", lambda: True)          # Chrome agenta działa, a „auto” wybrałoby jego
    assert mine("my_open", address=mine.site + "/form") == "Formularz"
    tab = lambda: mine.engine.runs["w"]["shared"]["tab"]            # noqa: E731
    assert tab().startswith(own.MARK)
    mine("my_fill", element="Miasto", content="Gdynia")
    assert mine("my_text", element="Miasto", what="value") == "Gdynia"
    mine("my_click", element="Przygotuj")
    assert "błąd" not in str(mine("my_wait", element="Pobierz", until="enabled", timeout=5))
    assert "password field" in mine("my_fill", element="Hasło", content="x")
    assert mine("open_page", address=mine.site + "/next", browser="agent") == "Następna"
    assert not tab().startswith(own.MARK)
    mine("my_tab", to="named", tab="Formularz")
    assert tab().startswith(own.MARK) and mine("my_page")["url"].endswith("/form")


def test_background_tab_and_closing(mine):
    mine("my_open", address=mine.site + "/form")
    assert mine("my_open", address=mine.site + "/c1", where="back") == "Rozdział 1"
    assert own.LINK.call("front")["title"] == "Formularz"
    assert mine("my_text") == "Treść pierwsza"
    mine("my_close")
    assert mine("my_page")["title"] == "Formularz"
    assert [t["title"] for t in mine("my_tabs")] == ["Formularz"]
    mine("my_open", address=mine.site + "/form", where="back")
    mine("my_click", element="Zgadzam się")                         # klik w karcie, której nie widać
    assert mine("my_text", element="Zgadzam się", what="value") == "yes"


def test_tabs_from_the_current_one(mine):
    for i in (1, 2, 3):
        mine("my_open", address=f"{mine.site}/photo{i}")
    mine("my_tab", to="named", tab="Zdjęcie 2")
    names = lambda **a: [t["title"] for t in mine("my_tabs", **a)]      # noqa: E731
    assert names() == ["Zdjęcie 1", "Zdjęcie 2", "Zdjęcie 3"]
    assert names(begin="here") == ["Zdjęcie 2", "Zdjęcie 3"]
    assert names(begin="after") == ["Zdjęcie 3"]
    assert names(begin="here", filter="zdjęcie 3") == ["Zdjęcie 3"]
    mine.engine.runs["w"]["shared"].clear()                         # makro dopiero rusza: liczy się karta, którą widać
    assert names(begin="here") == ["Zdjęcie 2", "Zdjęcie 3"]
    mine("my_tab", to="next")
    assert names(begin="after") == []


def test_the_only_tab_stays(mine):
    mine("my_open", address=mine.site + "/c1")
    kept = own.LINK.call("front")["id"]
    others = [t["id"] for t in own.LINK.call("tabs") if t["id"] != kept]
    own.LINK.call("open", url="about:blank")                        # sprzątanie po teście potrzebuje jakiejś karty
    assert len(others) >= 1
    real = own.LINK.call

    def alone(op, *a, **k):
        return [t for t in real(op, *a, **k) if t["id"] == kept] if op == "tabs" else real(op, *a, **k)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(own.LINK, "call", alone)
        assert "only tab" in mine("my_close")
    assert "Rozdział 1" in [t["title"] for t in own.LINK.call("tabs")]


def test_history(mine):
    mine("my_open", address=mine.site + "/list")
    assert "no page to go forward" in mine("my_history", to="forward")
    mine("my_click", element="Rozdział 2")
    assert mine("my_page")["title"] == "Rozdział 2"
    mine("my_history", to="back")
    assert mine("my_page")["title"] == "Spis"
    mine("my_history", to="reload")
    assert mine("my_page")["title"] == "Spis"


def test_collect(mine):
    mine("my_open", address=mine.site + "/list")
    at = mine.site
    assert mine("my_collect") == [{"text": "Menu", "url": at + "/next"}, {"text": "Rozdział 1", "url": at + "/c1"}, {"text": "Rozdział 2", "url": at + "/c2"}]
    assert [r["text"] for r in mine("my_collect", element="css:#toc", limit=1)] == ["Rozdział 1"]
    assert [r["text"] for r in mine("my_collect", filter="ROZDZIAŁ 2")] == ["Rozdział 2"]
    assert mine("my_collect", filter="nie ma", timeout=0) == []
    assert [(r["url"][-9:], r["width"]) for r in mine("my_collect", what="pictures")] == [("/kot1.png", 300), ("/kot2.png", 300)]
    assert "no 'css:#brak'" in mine("my_collect", element="css:#brak", timeout=0)
    assert "not a valid css" in mine("my_collect", element="css:##")


def test_chapters_from_a_list_of_links(mine, tmp_path):
    """Przypadek Jana: rozdziały ze spisu po kolei do jednego pliku, w kartach w tle, ze zgodą tylko raz."""
    mine("my_open", address=mine.site + "/list")
    engine, out = mine.engine, tmp_path / "ksiazka.txt"
    mid = engine.op_create("user", "rozdziały", steps=[
        {"block": "my_collect", "args": {"filter": "rozdział"}, "save_as": "linki"},
        {"block": "each", "args": {"list": "{linki}"}, "steps": [
            {"block": "my_open", "args": {"address": "{item.url}", "where": "back"}},
            {"block": "my_text", "args": {}, "save_as": "tekst"},
            {"block": "my_close", "args": {}},
            {"block": "write_file", "args": {"path": str(out), "content": "{tekst}\n", "mode": "append"}}]}])["id"]
    assert not engine.view(engine._macro("rozdziały"))["problems"]
    engine.op_run("user", "rozdziały")
    assert engine.wait("rozdziały", 30) and engine.runs[mid]["ask"]["consent"] == "browser"
    engine.op_allow("user", "rozdziały")
    engine.wait("rozdziały", 30)
    assert engine.runs[mid]["status"] == "done", engine.runs[mid]["error"]
    assert out.read_text().split() == "Treść pierwsza Treść druga".split()
    assert own.LINK.call("front")["title"] == "Spis"


def test_keys(mine):
    mine("my_open", address=mine.site + "/keys")
    mine("my_key", keys="right", times=2)
    assert mine("my_page")["title"] == "Zdjęcie 3"
    mine("my_key", keys="shift+k")
    assert mine("my_page")["title"] == "duże K"
    mine("my_fill", element="Szukaj", content="ab")
    mine("my_key", keys="c")
    assert mine("my_text", element="Szukaj", what="value") == "abc"
    assert "unknown key 'wielki'" in mine("my_key", keys="wielki")
    assert "unknown key 'hiper'" in mine("my_key", keys="hiper+k")


def test_scroll(mine):
    mine("my_open", address=mine.site + "/long")
    assert mine("my_exists", element="część 4") == "no"
    mine("my_scroll")
    assert mine("my_exists", element="część 4") == "yes"
    where = lambda: _agent("/long", lambda p: p.js("scrollY"))      # noqa: E731
    assert where() > 5000
    mine("my_scroll", to="top")
    assert where() == 0
    mine("my_scroll", to="down")
    assert where() > 100
    mine("my_scroll", to="element", element="koniec")
    assert where() > 5000
    mine("my_open", address=mine.site + "/pane")
    mine("my_scroll", to="down")
    assert mine("my_page")["title"] == "przewinięte true"


def test_exists_and_selected_text(mine):
    mine("my_open", address=mine.site + "/form")
    assert (mine("my_exists", element="Wyślij"), mine("my_exists", element="Kup teraz")) == ("yes", "no")
    assert mine("my_exists", element="Usuń") == "yes"               # dwa pasujące to też „jest”
    assert "not a valid css" in mine("my_exists", element="css:##")
    _agent("/form", lambda p: p.js("getSelection().selectAllChildren(document.querySelector('p'))"))
    assert mine("my_page") == {"title": "Formularz", "url": mine.site + "/form", "selected": "Koniec strony"}


def test_picture(mine, tmp_path):
    mine("my_open", address=mine.site + "/photo2", where="back")
    assert Path(mine("my_image", to=str(tmp_path))["path"]).read_bytes() == picture((0, 0, 100))


def test_never_in_the_macro_window(mine):
    mine("my_open", address=mine.site + "/own")
    for block, args in (("my_click", {"element": "Zezwól"}), ("my_key", {"keys": "enter"}), ("my_scroll", {}), ("my_page", {}), ("my_collect", {}),
                        ("my_history", {"to": "reload"}), ("my_close", {}), ("my_exists", {"element": "Zezwól"})):
        assert "macro window" in str(mine(block, **args)), block


def test_no_extension(mine, monkeypatch):
    monkeypatch.setattr(own.LINK, "_socket", None)
    assert "not connected" in mine("my_page")


def _pick(which, act):
    got = []
    t = threading.Thread(target=lambda: got.append(own.pick(which)))
    t.start()
    time.sleep(0.7)
    act()
    t.join(10)
    assert not t.is_alive()
    return got[0]


def _mouse(url, x, y):
    def act(page):
        page.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
        for kind in ("mousePressed", "mouseReleased"):
            page.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
    _agent(url, act)


def test_pointing_at_an_element(mine):
    PAGES["/point"] = """<title>Wskaż</title><style>*{margin:0}div{height:40px}</style><div><button onclick="document.title='kliknięto'">Pobierz</button></div>
        <div class=who><a class=user href=/next onclick="document.title='poszło'"><b>silver{wolf}</b></a></div>"""
    mine("my_open", address=mine.site + "/point")
    assert _pick("click", lambda: _mouse("/point", 20, 10)) == {"element": "Pobierz", "label": "Pobierz"}
    author = _pick("read", lambda: _mouse("/point", 20, 50))
    assert author["element"].startswith("css:") and mine("my_text", element=author["element"]) == "silver{wolf}"
    assert mine("my_page")["title"] == "Wskaż"                      # wskazanie niczego na stronie nie kliknęło
    _mouse("/point", 20, 10)
    assert mine("my_page")["title"] == "kliknięto"                  # a potem strona działa jak zwykle


def test_pointing_after_changing_the_tab_and_giving_up(mine):
    mine("my_open", address=mine.site + "/form")
    mine("my_open", address=mine.site + "/own")                     # zaczyna w oknie makr, tam nic nie wskazuje

    def there():
        tab = next(t["id"] for t in own.LINK.call("tabs") if t["title"] == "Formularz")
        own.LINK.call("activate", tab=tab)
        time.sleep(0.5)

    def escape():
        there()
        _agent("/form", lambda p: p.call("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27))
    assert _pick("click", escape) is None
    started = []
    first = threading.Thread(target=lambda: started.append(own.pick("click")))
    first.start()
    time.sleep(0.5)
    box = _agent("/form", lambda p: p.js("(()=>{const r=[...document.querySelectorAll('button')].find(b=>b.innerText==='Wyślij').getBoundingClientRect();return [r.x+5,r.y+5]})()"))
    assert _pick("click", lambda: _mouse("/form", *box))["element"] == "Wyślij"
    first.join(5)
    assert started == [None]                                        # nowe wskazywanie kończy poprzednie
