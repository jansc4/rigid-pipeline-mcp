"""Klocek local_model na udawanym LM Studio."""

import time

import pytest

from engine.core import Engine
from engine.macros import MacroError


@pytest.fixture
def engine(tmp_path):
    e = Engine(tmp_path / "engine")
    e.op_create("model", "t")
    return e


@pytest.fixture
def ask(engine, studio):
    return lambda prompt="?", **args: engine.do("model", "t", {
        "block": "local_model", "args": {"prompt": prompt, "url": studio.url, **args}, "save_as": "a"})


def test_uses_the_loaded_model_without_thinking(ask, studio):
    assert ask("Cześć")["output"] == "ok"
    assert studio.asked == [{"model": "small:2", "input": "Cześć", "temperature": 0, "store": False, "reasoning": "off"}]
    ask(model="big", thinking=True)
    assert studio.asked[1]["model"] == "big" and "reasoning" not in studio.asked[1]     # ten model tego nie obsługuje


@pytest.mark.parametrize("args, said, result", [
    ({"answer": "yes_no"}, "Tak.", "yes"), ({"answer": "yes_no"}, "**No**", "no"), ({"answer": "yes_no"}, "Yes, because", "yes"),
    ({"answer": "one_of", "options": "Faktura\nUmowa"}, "umowa.", "Umowa"),
    ({"answer": "fields", "options": ["a", "b"]}, 'Sure:\n```json\n{"a": 1, "b": "x", "c": 0}\n```', {"a": 1, "b": "x"}),
])
def test_answer_kinds(ask, studio, args, said, result):
    studio.answers = [said]
    assert ask(**args)["output"] == result
    assert len(studio.asked) == 1


def test_wrong_form_is_asked_again_once_then_fails(ask, studio):
    studio.answers = ["No idea, maybe", "tak"]
    assert ask(answer="yes_no")["output"] == "yes"
    assert "No idea" in studio.asked[1]["input"]
    studio.answers = ["może", "nie wiem"]
    assert "twice in a wrong form" in ask(answer="yes_no")["error"]
    assert "needs options" in ask(answer="one_of")["error"]


def test_other_servers_and_clear_errors(ask, studio):
    studio.native = False
    assert ask("x")["output"] == "ok"
    assert studio.asked[0]["model"] == "only" and studio.asked[0]["messages"][0]["content"] == "x"
    studio.native, studio.models = True, studio.models[:2]
    assert "no model is loaded" in ask()["error"]
    assert "nothing answers" in ask(url="http://127.0.0.1:9")["error"]
    studio.delay = 1
    assert "within 0.2 s" in ask(model="big", timeout=0.2)["error"]


def test_yes_no_goes_to_an_if_and_stop_works_at_once(engine, studio):
    studio.answers = ["yes"]
    question = {"block": "local_model", "args": {"prompt": "?", "answer": "yes_no", "url": studio.url}, "save_as": "ok"}
    engine.op_create("user", "w", steps=[question, {"block": "if", "args": {"left": "{ok}", "right": "tak"}, "steps": [
        {"block": "log", "args": {"text": "dobrze"}}]}])
    engine.op_run("user", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["log"][0]["text"] == "dobrze"
    studio.delay = 3
    engine.op_run("user", "w")
    time.sleep(0.2)
    engine.op_stop("user", "w")
    start = time.monotonic()
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "stopped" and time.monotonic() - start < 1


def test_trying_one_item_reads_what_it_needs(engine, studio, tmp_path):
    for name in ("a", "b"):
        (tmp_path / f"{name}.txt").write_text(f"treść {name}")
    engine.op_create("user", "w", params={"jak": "krótko"}, steps=[
        {"block": "find_files", "args": {"folder": str(tmp_path), "pattern": "*.txt"}, "save_as": "pliki"},
        {"block": "each", "args": {"list": "{pliki}"}, "steps": [
            {"block": "read_file", "args": {"path": "{item}"}, "save_as": "t"},
            {"block": "write_file", "args": {"path": f"{tmp_path}/out", "content": "x"}},
            {"block": "local_model", "args": {"prompt": "{jak} {i}: {t}", "url": studio.url}}]}])
    assert engine.try_step("w", 5)["output"] == "ok"
    assert [a["input"] for a in studio.asked] == ["krótko 1: treść a"]
    assert not (tmp_path / "out").exists() and "w" not in engine.runs
    with pytest.raises(MacroError, match="can't be tried"):
        engine.try_step("w", 4)


def test_llama_server_is_found_and_does_not_think(engine, studio, monkeypatch):
    studio.native = False
    studio.other = {"id": "/models/qwen.gguf", "owned_by": "llamacpp", "architecture": {"input_modalities": ["text", "image"]}}
    monkeypatch.setattr("modules.llm.SERVERS", ["http://127.0.0.1:9", studio.url])
    engine.op_create("model", "auto")
    assert engine.do("model", "auto", {"block": "local_model", "args": {"prompt": "x"}, "save_as": "a"})["output"] == "ok"
    assert studio.asked[0]["chat_template_kwargs"] == {"enable_thinking": False}
    from engine.blocks import Context
    from modules.llm import connect
    server = connect(Context())
    server.models()
    assert server.sees("/models/qwen.gguf") is True
    monkeypatch.setattr("modules.llm.SERVERS", ["http://127.0.0.1:9"])
    assert "no local model server" in engine.do("model", "auto", {"block": "local_model", "args": {"prompt": "x"}})["error"]


def test_default_server_from_the_window_keeps_other_settings(engine, studio, monkeypatch, tmp_path):
    monkeypatch.setattr("modules.llm.SERVERS", [])
    engine.set_default_db(str(tmp_path / "moja.db"))
    engine.set_default_llm(studio.url)
    assert engine.settings()["db"].endswith("moja.db")
    assert engine.do("model", "t", {"block": "local_model", "args": {"prompt": "x"}, "save_as": "a"})["output"] == "ok"
