"""Przykłady ze skilla macros: test wywołuje je dokładnie tak, jak są tam zapisane."""

import ast
import os
import re
import sqlite3
from pathlib import Path

import pytest

from engine.blocks import load_modules

SKILL = (Path(__file__).parent.parent / ".claude/skills/macros/SKILL.md").read_text("utf-8")
EXAMPLES = {title[0]: re.search(r"```python\n(.*?)```", body, re.S)[1] for title, body in
            re.findall(r"^## (\d\. [^\n]+)\n(.*?)(?=^## |\Z)", SKILL, re.S | re.M)}


def calls(number: str, home: str = "/home/jan"):
    for node in ast.parse(EXAMPLES[number].replace("/home/jan", home)).body:
        yield node.value.func.id.removeprefix("macro_"), {k.arg: ast.literal_eval(k.value) for k in node.value.keywords}


@pytest.fixture
def play(monkeypatch, tmp_path, studio, request):
    """Pliki do przykładów, sztuczne ffprobe i wywołania narzędzi; zwraca odpowiedzi po kolei."""
    (tmp_path / "texts").mkdir()
    (tmp_path / "texts/notes.txt").write_text("a soup recipe")
    (tmp_path / "texts/other.txt").write_text("a car")
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio/one.mp3").write_text("")
    probe = tmp_path / "bin/ffprobe"
    probe.parent.mkdir()
    probe.write_text("#!/bin/sh\necho 12.5\n")
    probe.chmod(0o755)
    monkeypatch.setenv("PATH", f"{probe.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("LOCAL_MODEL_URL", studio.url)
    macro = request.getfixturevalue("macro")      # silnik startuje dopiero z gotowym środowiskiem

    def allow():
        """To, co robi człowiek przyciskiem „Zezwól”."""
        from engine import client
        name = client.call("list")["macros"][0]["name"]
        for _ in range(5):
            if "Only the user can allow this" not in (text := macro("show", macro=name, wait_seconds=5)):
                return text
            client.call("allow", by="user", macro=name)

    def _play(number: str) -> list[str]:
        out = []
        for tool, args in calls(number, str(tmp_path)):
            text = macro(tool, **args)
            out.append(allow() if tool == "run" else text)
        return out
    return _play


def test_every_example_uses_real_blocks_and_settings():
    blocks = load_modules()
    assert sorted(EXAMPLES) == list("12345678")
    for number in EXAMPLES:
        for tool, args in calls(number):
            if "block" in args:
                assert set(args.get("args", {})) <= set(blocks[args["block"]].fields), args


def test_1_summaries(play, studio, tmp_path):
    studio.answers = ["O zupie.", "O aucie."]
    assert "status: done" in play("1")[-1]
    assert (tmp_path / "summaries.txt").read_text().splitlines()[0].endswith("notes.txt: O zupie.")


def test_3_yes_or_no(play, studio, tmp_path):
    studio.answers = ["yes", "no"]
    out = play("3")[-1]
    assert "status: done" in out and "left out:" in out and (tmp_path / "cooking/notes.txt").is_file()


def test_4_fix_and_continue(play, tmp_path):
    out = play("4")
    assert "status: failed" in out[3] and "there is no file" in out[3] and "status: done" in out[-1]
    assert (tmp_path / "report.txt").read_text() == "a soup recipe"


def test_5_note(play):
    out = play("5")
    assert "progress: round 5 of 10" in out[4] and "goal: Writes 10" in out[4] and "line 5" in out[5]
    assert "round 10 of 10" in out[6] and "status: done" in out[7]


def test_6_check(play, tmp_path):
    assert "status: done" in play("6")[-1] and (tmp_path / "copy.tgz").is_file()


def test_7_database_and_command(play, tmp_path):
    assert "status: done" in play("7")[-1]
    rows = sqlite3.connect(tmp_path / "engine/data.db").execute("SELECT * FROM recordings").fetchall()
    assert rows == [(str(tmp_path / "audio/one.mp3"), "12.5")]
