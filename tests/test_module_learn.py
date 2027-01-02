"""Perceptron: zgadywanie, nauka, zamrożenie, pudełko przykładów i praca w grafie."""

import random

import pytest

from engine.blocks import Context, load_modules
from engine.core import Engine
from engine.macros import MacroError
from engine.ports import exits
from modules import _net as net
from test_engine import until
from test_graph import Draw

FOLDERS = ["Faktury", "Muzyka", "Kosz"]
FILES = {"Faktury": ("faktura_{}.pdf", "rachunek_{}.pdf"), "Muzyka": ("utwor_{}.mp3", "album_{}.mp3"), "Kosz": ("mem_{}.jpg", "ulotka_{}.pdf")}
NOW = 1_800_000_000.0


@pytest.fixture
def blocks():
    return load_modules()


@pytest.fixture
def engine(tmp_path, blocks):
    return Engine(tmp_path, blocks)


@pytest.fixture
def play(tmp_path, blocks):
    """guess(plik, ...) i teach(odpowiedź) w jednym uruchomieniu makra."""
    class Play:
        shared: dict = {}

        def run(self, name, **args):
            self.ctx = Context(settings={"home": str(tmp_path)}, shared=self.shared)
            block = blocks[name]
            return block.run(self.ctx, **{**{n: f.default for n, f in block.fields.items()}, "network": "pobrane", **args})

        def guess(self, file, **args):
            return self.run("perceptron", **{"options": FOLDERS, "rows": {"plik": f"/dl/{file}"}, "clock": False, "check": 0, **args})

        def teach(self, answer, **args):
            return self.run("teach", **{"answer": answer, "source": "guess", **args})

        def lessons(self, count, seed=0, **args):
            chance, right = random.Random(seed), 0
            for n in range(count):
                folder = chance.choice(FOLDERS)
                self.guess(chance.choice(FILES[folder]).format(n), **args)
                right += self.teach(folder) == "yes"
            return right

        def saved(self):
            return net.file_of(str(tmp_path), "pobrane").read_text()
    p = Play()
    p.shared = {}
    return p


@pytest.mark.parametrize("hidden", ["0", "16"])
def test_it_learns_from_answers(play, hidden):
    first = play.guess("faktura_1.pdf", hidden=hidden)
    assert first["answer"] == "unsure" and "nie widziała" in play.ctx.window_text
    play.teach("faktury")
    play.lessons(60, hidden=hidden)
    said = play.guess("faktura_999.pdf", hidden=hidden)
    assert said["answer"] == said["best"] == "Faktury" and said["confidence"] >= 60
    assert "Przemawia za tym" in play.ctx.window_text and "faktura" in play.ctx.window_text
    # ulotka i faktura mają to samo rozszerzenie, więc prosta reguła nie wystarcza
    report = net.manage(play.ctx.settings["home"], "Pobrane")
    assert report["net"] > report["rule"] and report["taught"] == 61


def test_frozen_is_graded_but_does_not_change(play):
    play.lessons(40)
    before = net.Net.load(net.json.loads(play.saved())["net"])
    play.lessons(20, seed=1, learning="frozen")
    after = net.Net.load(net.json.loads(play.saved())["net"])
    assert (after.weights["in"] == before.weights["in"]).all() and len(after.box) == len(before.box)
    assert after.taught == 60 and len(after.scores) == 60


def test_it_follows_a_changed_habit(play):
    play.lessons(80)
    assert play.guess("album_5.mp3")["answer"] == "Muzyka"
    for n in range(25):
        play.guess(f"album_{n}.mp3")
        play.teach("Kosz")
    assert play.guess("album_99.mp3")["answer"] == "Kosz"
    assert play.guess("faktura_99.pdf")["best"] == "Faktury"        # powtórki pilnują reszty


def test_teaching_needs_a_guess_and_a_known_answer(play):
    with pytest.raises(ValueError, match="has not guessed"):
        play.teach("Kosz")
    play.guess("a.pdf")
    with pytest.raises(ValueError, match="not one of the outputs"):
        play.teach("Zdjęcia")
    play.teach("Kosz")
    with pytest.raises(ValueError, match="has not guessed"):         # ta sama odpowiedź nie liczy się dwa razy
        play.teach("Kosz")


def test_every_nth_sure_guess_is_checked(play):
    play.lessons(60)
    answers = [play.guess("utwor_1.mp3", check=3)["answer"] for _ in range(6)]
    assert answers == ["Muzyka", "Muzyka", "unsure"] * 2


def test_new_and_missing_outputs(play):
    play.lessons(40)
    assert play.guess("utwor_1.mp3", options=["Faktury", "Kosz"])["best"] in ("Faktury", "Kosz")
    play.guess("notatka_1.txt", options=[*FOLDERS, "Notatki"])
    play.teach("Notatki")
    for n in range(8):
        play.guess(f"notatka_{n}.txt", options=[*FOLDERS, "Notatki"])
        play.teach("Notatki")
    assert play.guess("notatka_77.txt", options=[*FOLDERS, "Notatki"])["answer"] == "Notatki"


def test_changing_the_middle_keeps_the_knowledge(play):
    play.lessons(60)
    assert play.guess("faktura_5.pdf", hidden="16")["best"] == "Faktury"
    assert net.manage(play.ctx.settings["home"], "pobrane")["hidden"] == 16


@pytest.mark.parametrize("args, why", [({"options": ["a"]}, "at least 2"), ({"options": ["a", "Unsure"]}, "can't be named"), ({"sure_from": 120}, "from 0 to 100"),
                                       ({"rows": {}}, "no inputs"), ({"network": " "}, "needs a name")])
def test_wrong_settings(play, args, why):
    with pytest.raises(ValueError, match=why):
        play.guess("a.pdf", **args)


def test_copy_clear_and_undo(play):
    play.lessons(10)
    home = play.ctx.settings["home"]
    do = lambda what: net.manage(home, "pobrane", what)     # noqa: E731
    do("copy")
    play.lessons(5)
    assert do("clear")["exists"] is False
    assert do("undo")["taught"] == 15
    assert do("restore")["taught"] == 10
    assert do("undo")["taught"] == 15 and do("undo")["taught"] == 10
    assert net.names(home) == ["pobrane"]
    with pytest.raises(ValueError, match="no saved copy"):
        net.manage(home, "inna", "restore")


def test_what_it_sees(tmp_path):
    file = tmp_path / "Faktura_maj-2026.PDF"
    file.write_bytes(b"x" * 999)
    seen = net.see({"plik": str(file), "tak": "yes", "ile": "12,5", "nic": "", "lista": ["a", "b"], "dane": {"autor": "Lem"}}, file.stat().st_mtime + 9, True, "opera")
    assert {"plik, rodzaj: pdf", "plik, słowo: faktura", "plik, słowo: maj", "tak: tak", "nic: puste", "lista: a", "dane.autor: lem", "program: opera"} <= set(seen["f"])
    assert seen["n"]["ile"] == 12.5 and seen["n"]["plik, wielkość"] == 3 and seen["n"]["plik, wiek"] == 1
    assert seen["k"]["plik"] == "pdf"


def test_the_vocabulary_stays_small(monkeypatch):
    monkeypatch.setattr(net, "FEATURES", 100)
    brain = net.Net()
    for n in range(150):
        word = "".join(chr(97 + n // 26 ** i % 26) for i in range(4))
        brain.learn(net.see({"t": f"{word} stale"}, NOW, False), "ab"[n % 2], 0.1, 5)
    assert len(brain.features) <= 100 and brain.weights["in"].shape == (len(brain.features), 2)
    brain.guess(net.see({"t": "stale"}, NOW, False), ["a", "b"])


def test_a_damaged_file_says_so(play):
    play.lessons(1)
    net.file_of(play.ctx.settings["home"], "pobrane").write_text("{")
    with pytest.raises(ValueError, match="is damaged"):
        play.guess("a.pdf")


def test_exits_come_from_the_list(blocks):
    block = blocks["perceptron"]
    ways = lambda options: [p.id for p in exits(block, {"args": {"options": options}})]     # noqa: E731
    assert ways(["Faktury", " Kosz ", ""]) == ["case.Faktury", "case.Kosz", "unsure", "error"]
    assert ways(["{lista}"]) == ways([]) == ["ok", "unsure", "error"]


def test_whole_loop_in_a_graph(engine):
    """Plik -> perceptron -> (nie wiem -> pytanie -> nauka) albo gotowa droga."""
    g = Draw(engine, params={"plik": "/dl/faktura_1.pdf"})
    g.add("net", "perceptron", rows=[{"name": "plik", "value": "{plik}"}], network="pobrane", options=FOLDERS, clock=False, check=0)
    g.add("ask", "ask", question="Dokąd?", answer="one_of", options=FOLDERS, popup=False)
    g.add("teach", "teach", network="pobrane")
    g.add("bill", "log", text="faktura")
    g.link("start.start -> net.enter", "net.unsure -> ask.enter", "ask.case.Faktury -> teach.enter", "ask.result -> teach.field.answer", "net.case.Faktury -> bill.enter")
    for _ in range(12):
        run = g.run()
        if run["status"] == "done":
            break
        assert run["status"] == "waiting", run
        engine.op_resume("user", "g", "Faktury")
        run = until(engine, "g")
        assert run["status"] == "done", run
    assert [entry["text"] for entry in run["log"]] == ["faktura"]
    assert run["steps"][g.ids["net"]]["way"] == "case.Faktury"
    with pytest.raises(MacroError):
        engine.op_change("user", "g", g.ids["net"], {"learning": "sometimes"})


# --- nauka z pliku ------------------------------------------------------------

def rows_of(count, seed=3):
    chance = random.Random(seed)
    for n in range(count):
        folder = chance.choice(FOLDERS)
        yield f"/dl/{chance.choice(FILES[folder]).format(n)}", folder


def sheet(path, count=200, head="plik;folder", join=";", code="utf-8", seed=3):
    path.write_bytes("\r\n".join([head, *(join.join(r) for r in rows_of(count, seed))]).encode(code))
    return str(path)


@pytest.fixture
def school(play, tmp_path):
    """Jak play, ale „Naucz perceptron” widzi w makrze perceptron o tych ustawieniach."""
    play.pair = {"network": "Pobrane", "options": FOLDERS}
    play.inputs = ["plik"]

    def learn(file, column="", **args):
        ctx = Context(settings={"home": str(tmp_path)}, shared=play.shared,
                      steps=lambda: [{"id": "p", "block": "perceptron", "args": play.pair, "rows": [{"name": n} for n in play.inputs]}] if play.pair else [])
        play.ctx = ctx
        return load_modules()["teach"].run(ctx, network="pobrane", source="file", answer="", file=file, column=column, **args)
    play.learn = learn
    return play


@pytest.mark.parametrize("hidden", ["0", "16"])
def test_it_learns_from_a_file(school, tmp_path, hidden):
    school.pair["hidden"] = hidden
    said = school.learn(sheet(tmp_path / "a.csv"))
    report = net.manage(str(tmp_path), "pobrane")
    assert said == report["file"]["net"] > report["file"]["rule"] and said >= 90
    assert report["file"]["tested"] == 40 and report["file"]["rows"] == 200 and report["taught"] == 0
    assert "których nie widziała" in school.ctx.window_text
    assert school.guess("faktura_999.pdf", hidden=hidden)["answer"] == "Faktury"        # od razu pewna, bez pytania


def test_the_exam_is_honest(school, tmp_path):
    """Gdy odpowiedzi są losowe, sprawdzian nie może udawać wiedzy."""
    chance = random.Random(0)
    (tmp_path / "a.csv").write_text("plik,y\n" + "\n".join(f"/x/plik{'abcdefgh'[n % 8] * 3}{n}.pdf,{chance.choice(FOLDERS)}" for n in range(500)))
    assert school.learn(str(tmp_path / "a.csv")) < 50


def test_the_same_file_twice_changes_nothing_and_a_new_one_can_be_undone(school, tmp_path):
    file = sheet(tmp_path / "a.csv")
    school.learn(file)
    school.guess("album_1.mp3")
    school.teach("Muzyka", source="guess")
    before = school.saved()
    school.learn(file)
    assert school.saved() == before and "już z tego pliku" in school.ctx.window_text
    school.learn(sheet(tmp_path / "b.csv", 60, seed=5))
    now = net.manage(str(tmp_path), "pobrane")
    assert now["file"]["name"] == "b.csv" and now["taught"] == 1                # odpowiedź człowieka została
    assert net.manage(str(tmp_path), "pobrane", "undo")["file"]["name"] == "a.csv"


def test_answers_after_a_file_change_one_habit_and_keep_the_rest(school, tmp_path):
    school.learn(sheet(tmp_path / "a.csv"))
    for n in range(40):
        school.guess(f"album_{n}.mp3")
        school.teach("Kosz", source="guess")
    assert school.guess("album_99.mp3")["best"] == "Kosz"
    assert [school.guess(f)["best"] for f in ("faktura_1.pdf", "ulotka_1.pdf", "mem_1.jpg")] == ["Faktury", "Kosz", "Kosz"]


def test_columns_and_encodings(school, tmp_path):
    school.inputs = ["Plik", "dane", "nowe"]
    lines = [f"{y.upper()},{f},x,{n}" for n, (f, y) in enumerate(rows_of(50))]
    (tmp_path / "a.csv").write_text("Folder,PLIK,zbędna,dane.ile\n" + "\n".join([*lines, ",/x/a.pdf,,1"]), "utf-8-sig")
    school.learn(str(tmp_path / "a.csv"), "folder")
    text = school.ctx.window_text
    assert "Pominięte kolumny, bo nie ma takich wejść: zbędna." in text and "sieć nic o nich nie wie: nowe." in text and "bez odpowiedzi: 1." in text
    brain = net.read(str(tmp_path), "pobrane")
    assert set(brain.outputs) == set(FOLDERS) and "Plik, rodzaj: pdf" in brain.features and "dane.ile" in brain.features
    assert not any("nie ma na dysku" in f or "wiek" in f for f in brain.features)

    (tmp_path / "b.csv").write_bytes(("plik\tgdzie\n" + "\n".join(f"/x/żółw{n}.pdf\t{'Kosz' if n % 2 else 'Muzyka'}" for n in range(12))).encode("cp1250"))
    school.pair = None
    school.learn(str(tmp_path / "b.csv"))
    assert "muszą nazywać się: plik" in school.ctx.window_text
    assert "plik, słowo: żółw" in net.read(str(tmp_path), "pobrane").features


@pytest.mark.parametrize("text, column, why", [
    ("", "", "is empty"), ("plik\na", "", "at least 2 columns"), ("plik,y\na,b", "z", "no column 'z'"), ("inne,y\na,b", "", "no column of the training file is an input"),
    ("plik,y\na,Zdjęcia", "", r"not outputs of the perceptron: Zdjęcia \(1\)"), ("plik,y\na,Kosz\nb,Muzyka", "", "at least 10 examples")])
def test_bad_files(school, tmp_path, text, column, why):
    (tmp_path / "a.csv").write_text(text)
    with pytest.raises(ValueError, match=why):
        school.learn(str(tmp_path / "a.csv"), column)
    assert not net.names(str(tmp_path))


def test_no_file_and_a_frozen_network(school, tmp_path):
    with pytest.raises(ValueError, match="no training file"):
        school.learn("")
    school.pair["learning"] = "frozen"
    with pytest.raises(ValueError, match="is frozen"):
        school.learn(sheet(tmp_path / "a.csv"))


def test_changing_the_middle_keeps_what_was_in_the_file(school, tmp_path):
    school.learn(sheet(tmp_path / "a.csv"))
    assert school.guess("faktura_5.pdf", hidden="16")["answer"] == "Faktury"


def test_an_old_network_still_opens(play):
    play.lessons(10)
    path = net.file_of(play.ctx.settings["home"], "pobrane")
    data = net.json.loads(path.read_text())
    del data["net"]["base"], data["net"]["file"]
    path.write_text(net.json.dumps(data))
    assert play.guess("faktura_1.pdf")["best"] and net.manage(play.ctx.settings["home"], "pobrane")["file"] is None


def test_file_then_guess_in_a_graph(engine, tmp_path):
    g = Draw(engine, params={"plik": "/dl/faktura_1.pdf"})
    g.add("teach", "teach", network="pobrane", source="file", file=sheet(tmp_path / "a.csv"))
    g.add("net", "perceptron", rows=[{"name": "plik", "value": "{plik}"}], network="Pobrane", options=FOLDERS, clock=False, check=0)
    g.add("bill", "log", text="faktura")
    g.link("start.start -> teach.enter", "teach.ok -> net.enter", "net.case.Faktury -> bill.enter")
    run = g.run()
    assert run["status"] == "done" and [entry["text"] for entry in run["log"]] == ["faktura"], run
    assert run["steps"][g.ids["teach"]]["output"] >= 90
