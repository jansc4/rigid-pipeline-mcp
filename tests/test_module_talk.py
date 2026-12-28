"""Pytania, komunikaty i powiadomienia. Serwer powiadomień jest sztuczny, na osobnym dbus."""

import json
import shutil
import subprocess
import sys
import threading
import time
from collections import deque

import pytest
from jeepney import DBusAddress, HeaderFields, MessageType, message_bus, new_method_return, new_signal
from jeepney.io.blocking import open_dbus_connection

from engine.core import Engine
from engine.macros import MacroError
from modules import _form as forms
from modules import _popup as popup
from test_graph import Draw

NAME = "org.freedesktop.Notifications"


class Server:
    """Pamięta powiadomienia i klika w nie jak człowiek."""

    def __init__(self):
        self.shown, self.closed, self.acts = [], [], deque()
        self.bus = open_dbus_connection()
        self.bus.send_and_get_reply(message_bus.RequestName(NAME))
        self.working = True
        self.thread = threading.Thread(target=self.serve)
        self.thread.start()

    def serve(self):
        while self.working:
            while self.acts:
                member, signature, body = self.acts.popleft()
                self.bus.send(new_signal(DBusAddress("/org/freedesktop/Notifications", interface=NAME), member, signature, body))
            try:
                msg = self.bus.receive(timeout=0.05)
            except TimeoutError:
                continue
            if msg.header.message_type != MessageType.method_call:
                continue
            what = msg.header.fields[HeaderFields.member]
            if what == "GetCapabilities":
                self.bus.send(new_method_return(msg, "as", (["actions", "body", "body-markup", "inline-reply"],)))
            elif what == "Notify":
                self.shown.append({"title": msg.body[3], "text": msg.body[4], "actions": msg.body[5], "expires": msg.body[7]})
                self.bus.send(new_method_return(msg, "u", (len(self.shown),)))
            elif what == "CloseNotification":
                self.closed.append(msg.body[0])
                self.bus.send(new_method_return(msg))

    def stop(self):
        self.working = False
        self.thread.join()
        self.bus.close()


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while not (found := check()):
        assert time.monotonic() < end, "nic się nie stało"
        time.sleep(0.02)
    return found


@pytest.fixture
def server(monkeypatch):
    if not shutil.which("dbus-daemon"):
        pytest.skip("dbus-daemon is not installed")
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE, text=True)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", daemon.stdout.readline().strip())
    fake = Server()
    yield fake
    fake.stop()
    daemon.kill()
    daemon.wait()


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path / "engine")


def start(engine, *steps):
    engine.op_create("user", "w", steps=[*steps, {"block": "log", "args": {"text": "dalej {answer}" if steps[0]["block"] == "ask" else "dalej"}}])
    engine.op_run("user", "w")
    engine.wait("w", 5)
    return engine.runs["w"]


def ended(engine):
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "done"
    return [line["text"] for line in engine.runs["w"]["log"]]


def ask(**args):
    return {"block": "ask", "args": {"question": "Ile < 5?", **args}}


@pytest.mark.parametrize("args, wrong, given, kept", [
    ({"answer": "yes_no"}, "może", "Tak", "yes"), ({"answer": "number"}, "dużo", "2,50", 2.5), ({"answer": "number"}, "nan", "10", 10),
    ({"answer": "one_of", "options": "Mały\nDuży"}, "średni", "duży", "Duży"), ({}, "", "cokolwiek", "cokolwiek")])
def test_an_answer_has_the_wanted_form(engine, args, wrong, given, kept):
    run = start(engine, ask(**args))
    assert run["status"] == "waiting"
    with pytest.raises(MacroError):
        engine.op_resume("user", "w", answer=wrong)
    assert run["status"] == "waiting"
    engine.op_resume("user", "w", answer=given)
    assert ended(engine) == [f"dalej {kept}"]
    assert run["values"]["answer"] == kept


def test_a_list_question_needs_options_and_the_model_sees_them(engine):
    assert "fill in options" in start(engine, ask(answer="one_of"))["error"]
    engine.op_change("user", "w", 1, {"options": ["A", "B"]})
    engine.op_resume("user", "w")
    engine.wait("w", 5)
    assert "one of: A, B" in engine.text(engine.macros["w"])["question"]


def test_message_waits_for_its_button(engine):
    run = start(engine, {"block": "message", "args": {"text": "Zaloguj się", "button": "Gotowe"}})
    assert run["ask"]["buttons"] == ["Gotowe"]
    engine.op_resume("user", "w", answer="Gotowe")
    assert ended(engine) == ["dalej"] and "answer" not in run["values"]


def test_graph_ways_follow_the_answer_and_a_number_is_a_number(engine):
    engine.op_graph("user", name="g")
    first = engine.macros["g"]["steps"][0]["id"]
    engine.op_add("user", "g", {"block": "ask", "args": {"question": "Dalej?", "answer": "yes_no"}}, after=first)
    engine.op_add("user", "g", {"block": "message", "args": {"text": "nie to nie"}})
    x = engine.macros["g"]
    asked, told = x["steps"][1]["id"], x["steps"][2]["id"]
    engine.op_link("user", "g", [asked, "no"], [told, "enter"])
    engine.op_run("user", "g")
    engine.wait("g", 5)
    engine.op_resume("user", "g", answer="Nie")
    engine.wait("g", 5)
    assert engine.runs["g"]["ask"]["question"] == "nie to nie"
    engine.op_resume("user", "g", answer="OK")
    engine.wait("g", 5)
    assert engine.runs["g"]["status"] == "done"
    engine.op_change("user", "g", asked, {"answer": "number"})
    assert next(p for p in engine.view(x)["ports"][asked] if p["id"] == "result")["type"] == "number"


def test_notify(engine, server):
    start(engine, {"block": "notify", "args": {"title": "Kokoro", "text": "a < b", "stay": True}})
    assert ended(engine) == ["dalej"]
    assert server.shown == [{"title": "Kokoro", "text": "a &lt; b", "actions": [], "expires": 0}]


def test_no_notifications_stops_only_notify(engine):
    assert "could not show the notification" in start(engine, {"block": "notify", "args": {}})["error"]
    engine.op_delete("user", "w")
    assert start(engine, ask())["status"] == "waiting"


def test_a_button_in_the_notification_answers(engine, server):
    start(engine, ask(answer="yes_no"))
    until(lambda: server.shown)
    assert server.shown[0]["title"] == "w" and server.shown[0]["actions"] == ["b0", "Tak", "b1", "Nie"]
    server.acts.append(("ActionInvoked", "us", (99, "b0")))         # cudze powiadomienie
    server.acts.append(("ActionInvoked", "us", (1, "b1")))
    until(lambda: engine.runs["w"]["status"] == "done")
    assert ended(engine) == ["dalej no"]


def test_a_number_can_be_typed_in_the_notification(engine, server):
    start(engine, ask(answer="number"))
    until(lambda: server.shown)
    assert server.shown[0]["actions"] == [popup.REPLY, "Odpowiedz"]
    server.acts.append(("NotificationReplied", "us", (1, "dużo")))
    until(lambda: len(server.shown) == 2)
    assert "liczba" in server.shown[1]["text"]
    server.acts.append(("NotificationReplied", "us", (2, "7")))
    until(lambda: engine.runs["w"]["status"] == "done")
    assert ended(engine) == ["dalej 7"]


def test_the_notification_goes_away_after_an_answer_in_the_window(engine, server):
    start(engine, ask())
    until(lambda: server.shown)
    engine.op_resume("user", "w", answer="ok")
    until(lambda: server.closed == [1])
    engine.op_run("user", "w")
    until(lambda: len(server.shown) == 2)
    server.acts.append(("NotificationClosed", "uu", (2, 2)))        # zamknięcie nie odpowiada za człowieka
    time.sleep(0.8)
    assert engine.runs["w"]["status"] == "waiting" and server.closed == [1]


def test_popup_can_be_switched_off(engine, server):
    start(engine, ask(popup=False))
    engine.op_resume("user", "w", answer="ok")
    engine.op_change("user", "w", 1, {"popup": True, "who": "model"})
    engine.wait("w", 5)
    engine.op_run("user", "w")
    engine.wait("w", 5)
    time.sleep(0.3)
    assert engine.runs["w"]["status"] == "waiting" and server.shown == []


# --- ścieżka, hasło i zgoda w odpowiedzi --------------------------------------

def test_a_path_must_exist(engine, tmp_path):
    run = start(engine, ask(answer="path"))
    for wrong in ("nie/pelna", str(tmp_path / "brak")):
        with pytest.raises(MacroError, match="no file or folder"):
            engine.op_resume("user", "w", answer=wrong)
    engine.op_resume("user", "w", answer=f" {tmp_path} ")
    ended(engine)
    assert run["values"]["answer"] == str(tmp_path)


def on_disk(folder, text):
    return [p for p in folder.rglob("*") if p.is_file() and text.encode() in p.read_bytes()]


def test_a_password_is_used_but_kept_nowhere(engine, tmp_path):
    word = "Taj#ne hasło"
    engine.op_create("user", "w", steps=[ask(answer="password"), {"block": "log", "args": {"text": "mam {answer}"}},
                                         {"block": "bash", "args": {"command": "echo {answer}; printf %s {answer} | wc -m", "folder": str(tmp_path)}, "save_as": "x"},
                                         {"block": "message", "args": {"text": "{answer}"}}])
    engine.op_run("user", "w")
    engine.wait("w", 5)
    with pytest.raises(MacroError, match="only the user"):
        engine.op_resume("model", "w", answer=word)
    assert "Never ask for it" in engine.text(engine.macros["w"])["next"]
    engine.op_resume("user", "w", answer=word)
    engine.wait("w", 5)
    run = engine.runs["w"]
    assert run["ask"]["consent"] and "••••••" in str(run["ask"]["plan"])
    engine.op_allow("user", "w")
    engine.wait("w", 5)
    assert run["ask"]["buttons"] == ["OK"] and run["values"]["x"]["output"].endswith(f"\n{len(word)}")
    for seen in (run, engine.view(engine.macros["w"]), engine.text(engine.macros["w"])):
        assert word not in str(seen) and "••••••" in str(seen)
    assert on_disk(tmp_path, word) == [] and on_disk(tmp_path, "••••••")
    engine.op_resume("user", "w", answer="OK")
    ended(engine)
    assert engine.secrets._known == {}
    engine.op_run("user", "w")                      # ta sama komenda z nowym hasłem nie pyta drugi raz
    engine.wait("w", 5)
    engine.op_resume("user", "w", answer="inne hasło")
    engine.wait("w", 5)
    assert engine.runs["w"]["ask"]["buttons"] == ["OK"]


def test_a_password_and_a_changing_text_on_the_input_of_a_command(engine, tmp_path):
    engine.op_create("user", "w", params={"tekst": "pierwszy"}, steps=[ask(answer="password"), {"block": "bash", "save_as": "x", "args": {
        "command": "cat > dostal.txt", "folder": str(tmp_path), "input": "{answer}\n{tekst}"}}])
    for n, text in enumerate(("pierwszy", "drugi")):
        engine.op_run("user", "w", params={"tekst": text})
        engine.wait("w", 5)
        engine.op_resume("user", "w", answer="sekret1")
        engine.wait("w", 5)
        if n == 0:
            plan = str(engine.runs["w"]["ask"]["plan"])
            assert "po starcie wpisze: ••••••" in plan and "sekret1" not in plan and on_disk(tmp_path, "sekret1") == []
            engine.op_allow("user", "w")
        ended(engine)                               # za drugim razem bez pytania, choć tekst jest inny
        assert (tmp_path / "dostal.txt").read_text() == f"sekret1\n{text}"


def test_other_blocks_refuse_a_password_and_an_error_hides_it(engine, tmp_path):
    out = tmp_path / "plik.txt"
    engine.op_create("user", "w", steps=[ask(answer="password"), {"block": "write_file", "args": {"path": str(out), "content": "{answer}"}}])
    engine.op_run("user", "w")
    engine.wait("w", 5)
    engine.op_resume("user", "w", answer="sekret1")
    engine.wait("w", 5)
    assert "can't take a password" in engine.runs["w"]["error"] and not out.exists()
    engine.op_change("user", "w", 2, {"path": str(out), "content": "x"})
    engine.op_create("user", "z", steps=[ask(answer="password"), {"block": "bash", "args": {"command": "echo {answer} >&2; false", "folder": str(tmp_path)}}])
    engine.op_run("user", "z")
    engine.wait("z", 5)
    engine.op_resume("user", "z", answer="sekret2")
    engine.wait("z", 5)
    engine.op_allow("user", "z")
    engine.wait("z", 5)
    assert "exit code 1: ••••••" in engine.runs["z"]["error"]


def test_a_restarted_engine_does_not_know_the_password(engine, tmp_path):
    from engine.secret import Vault
    engine.op_create("user", "w", steps=[ask(answer="password"), {"block": "bash", "args": {"command": "echo {answer}", "folder": str(tmp_path)}}])
    engine.op_run("user", "w")
    engine.wait("w", 5)
    engine.op_resume("user", "w", answer="sekret1")
    engine.wait("w", 5)
    engine.secrets = Vault()
    engine.op_allow("user", "w")
    engine.wait("w", 5)
    assert "no longer in memory" in engine.runs["w"]["error"]


def test_only_the_users_own_answer_allows_the_mouse(engine):
    run = start(engine, ask(allows=True))
    engine.op_resume("model", "w", answer="ok")
    ended(engine)
    assert run["consents"] == []
    engine.op_run("user", "w")
    engine.wait("w", 5)
    engine.op_resume("user", "w", answer="ok")
    ended(engine)
    assert engine.runs["w"]["consents"] == ["screen"]
    engine.op_change("user", "w", 1, {"who": "model"})
    engine.op_run("user", "w")
    engine.wait("w", 5)
    assert not engine.runs["w"]["ask"]["allows"]


def test_a_password_question_has_no_field_in_the_notification(engine, server):
    start(engine, ask(answer="password"))
    until(lambda: server.shown)
    assert server.shown[0]["actions"] == [] and "w oknie makr" in server.shown[0]["text"]


# --- okienko z polami ----------------------------------------------------------

FAKE_FORM = """
import json, os, sys, time
heard = open(os.environ["HEARD"], "a")
def note(**what):
    heard.write(json.dumps(what) + "\\n"); heard.flush()
note(asked=json.loads(sys.stdin.readline()), token=os.environ.get("XDG_ACTIVATION_TOKEN"))
for said in json.loads(os.environ["SAY"]):
    print(json.dumps(said), flush=True)
    note(problem=sys.stdin.readline())
if os.environ["SAY"] == "[]" and os.environ.get("STAY"):
    note(end=sys.stdin.readline())
"""


@pytest.fixture
def form(monkeypatch, tmp_path, server):
    """Zamiast Qt skrypt, który odpowiada tym, co wpisze test."""
    script, heard = tmp_path / "okienko.py", tmp_path / "slyszane.txt"
    script.write_text(FAKE_FORM)
    heard.touch()
    monkeypatch.setattr(forms, "available", lambda: True)
    monkeypatch.setattr(forms, "PYTHON", sys.executable)
    monkeypatch.setattr(forms, "__file__", str(script))
    monkeypatch.setenv("HEARD", str(heard))
    monkeypatch.setenv("SAY", "[]")
    return lambda: [json.loads(line) for line in heard.read_text().splitlines()]


def click(server, n):
    server.acts += [("ActivationToken", "us", (n, "przepustka")), ("ActionInvoked", "us", (n, "form"))]


def test_a_password_from_the_small_window(engine, server, form, monkeypatch, tmp_path):
    monkeypatch.setenv("SAY", '[{"result": "sekret1"}]')
    run = start(engine, ask(answer="password", question="Hasło?"))
    until(lambda: server.shown)
    assert server.shown[0]["actions"] == ["form", "Odpowiedz"] and "oknie makr" not in server.shown[0]["text"]
    click(server, 1)
    until(lambda: engine.runs["w"]["status"] == "done")
    first = until(form)[0]
    assert first["token"] == "przepustka" and first["asked"]["fields"] == [{"id": "result", "question": "Hasło?", "answer": "password"}]
    assert first["asked"]["title"].startswith("Makra (Rigid Pipeline)")      # makro nigdy nie wybierze go jako swojego okna
    assert on_disk(tmp_path, "sekret1") == [] and "sekret1" not in str(run)


def test_several_questions_in_the_small_window(engine, server, form, monkeypatch, tmp_path):
    good = {"result": str(tmp_path), "result.haslo": "sekret1", "result.ile": "3"}
    monkeypatch.setenv("SAY", json.dumps([{**good, "result": "/brak"}, {**good, "result.ile": "dużo"}, good]))
    g = Draw(engine)
    g.add("ask", "ask", question="Gdzie?", answer="path",
          rows=[{"name": "haslo", "value": "Hasło?", "answer": "password"}, {"name": "ile", "value": "Ile?", "answer": "number"}])
    g.link("start.start -> ask.enter")
    engine.op_run("user", "g")
    until(lambda: server.shown)
    click(server, 1)
    until(lambda: engine.runs["g"]["status"] == "done")
    until(lambda: len(form()) == 4)
    assert [f["answer"] for f in form()[0]["asked"]["fields"]] == ["path", "password", "number"]
    assert "Nie ma takiego pliku" in form()[1]["problem"] and "liczba" in json.loads(form()[2]["problem"])["problem"] and form()[3]["problem"] == ""
    assert '"result.ile": 3' in json.dumps(engine.runs["g"]["outs"])
    assert "sekret1" not in str(engine.runs["g"])


def test_the_small_window_closed_without_an_answer(engine, server, form):
    start(engine, ask(answer="path"))
    until(lambda: server.shown)
    click(server, 1)
    until(lambda: len(server.shown) == 2)           # powiadomienie wraca
    assert engine.runs["w"]["status"] == "waiting"


@pytest.mark.parametrize("how", ["answer", "stop"])
def test_the_small_window_closes_when_the_question_is_over(engine, server, form, monkeypatch, tmp_path, how):
    monkeypatch.setenv("STAY", "1")
    start(engine, ask(answer="path"))
    until(lambda: server.shown)
    click(server, 1)
    until(form)
    engine.op_resume("user", "w", answer=str(tmp_path)) if how == "answer" else engine.op_reset("user", "w")
    assert until(lambda: form()[1:]) == [{"end": ""}]
    time.sleep(0.3)
    assert len(server.shown) == 1


def test_without_qt_the_notification_points_to_the_macro_window(engine, server, monkeypatch):
    monkeypatch.setattr(forms, "available", lambda: False)
    start(engine, ask(answer="password"))
    until(lambda: server.shown)
    assert server.shown[0]["actions"] == [] and "oknie makr" in server.shown[0]["text"]
