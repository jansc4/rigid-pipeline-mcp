"""Dane systemu i komenda bash: uruchamia prawdziwego basha w folderze tymczasowym."""

import subprocess
import time

import pytest

from engine.core import Engine
from engine.macros import MacroError, bind_bash
from modules import system


@pytest.fixture
def engine(tmp_path):
    return Engine(tmp_path / "engine")


@pytest.fixture
def bash(engine, tmp_path):
    """Uruchamia makro z jedną komendą; allow=True klika zgodę."""
    def _bash(command, allow=True, values=None, **args):
        if "w" not in engine.macros:
            engine.op_create("model", "w", steps=[{"block": "bash", "args": {"command": "true"}, "save_as": "x"}])
        engine.op_change("model", "w", 1, args={"command": command, "folder": str(tmp_path), **args})
        engine.op_run("model", "w", params=values)
        engine.wait("w", 10)
        if allow and engine.runs["w"]["status"] == "waiting":
            engine.op_allow("user", "w")
            engine.wait("w", 10)
        return engine.runs["w"]
    return _bash


NASTY = """a'b"c $(touch zle) `touch zle`; touch zle\n* -x"""


@pytest.mark.parametrize("template", ["printf %s {x}", 'printf %s "{x}"', "printf %s '{x}'", 'printf %s "$(printf %s {x})"',
                                      'printf %s "$(printf %s "{x}")"', "(printf %s {x})", "v={x}; printf %s \"$v\""])
def test_a_value_is_always_only_data(tmp_path, template):
    bound = bind_bash(template, {"x": NASTY})
    done = subprocess.run(["bash", "-c", bound.script], env={**bound.env, "PATH": "/usr/bin:/bin"}, cwd=tmp_path,
                          capture_output=True, text=True)
    assert done.stdout == NASTY, bound.script
    assert not (tmp_path / "zle").exists()


def test_bash_braces_are_left_alone():
    text = """echo ${HOME} ${A:-${B}} {a,b} {1..3}; awk '{print}' | docker ps --format '{{.Names}}'; echo {{x}}"""
    assert bind_bash(text, {"x": 1}).script == text.replace("{{x}}", "{x}")
    with pytest.raises(MacroError, match="nothing is saved as {plik}"):
        bind_bash("cat {plik}", {})
    with pytest.raises(MacroError, match="heredoc"):
        bind_bash("cat <<EOF\n{x}\nEOF", {"x": 1})
    with pytest.raises(MacroError, match="too long"):
        bind_bash("echo {x}", {"x": "a" * 200_000})


@pytest.mark.parametrize("command, fixed", [
    ("ffprobe {x}", True), ('cp "{x}" /tmp && echo ok', True), ("python script.py {x}", True), ("bash run.sh {x}", True),
    ("{x}", False), ("ls; {x} -a", False), ("bash -c {x}", False), ("python {x}", False), ("eval {x}", False), ("awk '{x}'", False),
    ("echo {x} | bash", False), ("ssh host ls {x}", False), ("A=1 {x}", False), ("echo '{x}'", False), ("node -e {x}", False),
])
def test_when_a_value_could_be_code(command, fixed):
    assert bind_bash(command, {"x": "v"}).fixed is fixed


def test_permission_lasts_until_the_command_changes(engine, bash):
    first = bash("echo raz", allow=False)
    assert first["status"] == "waiting" and first["ask"]["plan"] == [{"text": "echo raz"}]
    with pytest.raises(MacroError, match="only the user"):
        engine.op_allow("model", "w")
    assert bash("echo raz")["values"]["x"] == {"output": "raz", "errors": "", "code": 0}
    assert bash("echo raz", allow=False)["status"] == "done"
    assert Engine(engine.folder)._approved("w")
    assert bash("echo dwa", allow=False)["status"] == "waiting"
    engine.op_stop("user", "w")
    engine.op_delete("user", "w")
    assert bash("echo raz", allow=False)["status"] == "waiting"


def test_new_value_asks_again_only_when_it_could_be_code(engine, bash):
    engine.op_create("model", "w", steps=[{"block": "each", "args": {"list": ["a", "b"]}, "steps": [
        {"block": "bash", "args": {"command": "echo {item}"}, "save_as": "x"}]}])
    def answers():
        engine.op_run("model", "w")
        engine.wait("w", 10)
        n = 0
        while engine.runs["w"]["status"] == "waiting":
            engine.op_allow("user", "w")
            engine.wait("w", 10)
            n += 1
        assert engine.runs["w"]["status"] == "done"
        return n
    assert answers() == 1 and engine.runs["w"]["values"]["x"]["output"] == "b"
    engine.op_change("model", "w", 2, args={"command": "bash -c 'echo {item}'"})
    assert answers() == 2 and answers() == 0


def test_errors_output_and_stdin(bash, tmp_path):
    out = bash("echo za mało >&2; exit 3")
    assert out["status"] == "failed" and out["error"] == "exit code 3: za mało"
    assert bash("cat; pwd", input="żółw\n")["values"]["x"]["output"] == f"żółw\n{tmp_path}"
    assert "sudo is not available" in bash("ls && sudo rm x")["error"]
    assert bash("echo sudo")["status"] == "done"
    assert "there is no folder" in bash("ls", folder="/nie-ma")["error"]


def test_timeout_and_stop_kill_what_the_command_started(engine, bash, tmp_path):
    command = "(sleep 1.2; touch zyje) & sleep 30"
    assert "did not finish within 0.3 s" in bash(command, timeout=0.3)["error"]
    engine.op_change("model", "w", 1, args={"command": command, "folder": str(tmp_path), "timeout": 20})
    engine.op_run("model", "w")
    time.sleep(0.3)
    engine.op_stop("user", "w")
    engine.wait("w", 5)
    assert engine.runs["w"]["status"] == "stopped"
    time.sleep(1.3)
    assert not (tmp_path / "zyje").exists()


def test_model_sees_both_ends_of_a_long_output():
    shown = system._ends("a" * 1000 + "KONIEC", 100)
    assert shown.startswith("aaa") and shown.endswith("KONIEC") and "906 characters left out" in shown


def test_files_block_can_not_touch_the_permissions(engine):
    engine.op_create("model", "p")
    out = engine.do("model", "p", {"block": "write_file", "args": {"path": str(engine.folder / "approved.json"), "content": "{}"}})
    assert "belongs to the macro engine" in out["error"]


def test_system_info(engine, monkeypatch):
    monkeypatch.setattr(system, "_run", lambda *c: "RTX 4090, 24564, 20480, 7\nT400, 2048, [N/A], [N/A]\n" if c[0] == "nvidia-smi" else "")
    engine.op_create("model", "s")
    out = engine.do("model", "s", {"block": "system_info", "args": {"programs": True}, "save_as": "s"})
    assert out["ok"], out
    s = engine.runs["s"]["values"]["s"]
    assert (s["gpu"], s["vram_gb"], s["vram_free_gb"], s["gpu_percent"]) == ("RTX 4090", 24.0, 20.0, 7.0)
    assert s["ram_gb"] >= s["ram_free_gb"] > 0 and s["cores"] >= 1 and s["disk_free_gb"] >= 0 and "pytest" in s["programs"]
    monkeypatch.setattr(system, "_gpus", list)
    engine.do("model", "s", {"block": "system_info", "args": {"spec": False}, "save_as": "s"})
    assert engine.runs["s"]["values"]["s"]["vram_free_gb"] is None and "gpu" not in engine.runs["s"]["values"]["s"]
