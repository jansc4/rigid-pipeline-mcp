"""Trwałe uruchomienia: stan, poprawka jednego kroku, wznowienie, stop."""

import json
import time

import pytest

from blocks import control, orchestrator


@pytest.fixture
def log(monkeypatch):
    """Klocki testowe: 'note' notuje wywołania, 'slow' czeka na zatrzymanie."""
    calls = []

    def note(value, fail=False):
        calls.append(value)
        return {"error": f"bad {value}"} if fail or value in note.broken else {"value": value}

    def slow(seconds=20):
        calls.append("slow")
        control.progress("working")
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            control.check_stop()
            time.sleep(0.01)
        return {"ok": True}

    note.broken = set()
    monkeypatch.setitem(orchestrator.REGISTRY, "note", note)
    monkeypatch.setitem(orchestrator.REGISTRY, "slow", slow)
    calls_and_broken = type("Log", (), {"calls": calls, "broken": note.broken})
    return calls_and_broken


def note(value, **kw):
    return {"block": "note", "args": {"value": value}, **kw}


def test_fix_one_step_and_resume_without_repeating(call, log):
    run = call("run_pipeline", goal="demo", steps=[
        note("a", save_as="first"), {"block": "note", "args": {"value": "b", "fail": True}},
        note("@first.value")])
    assert (run["status"], run["goal"]) == ("failed", "demo")
    assert [s["status"] for s in run["steps"]] == ["done", "failed", "pending"]
    assert "step 2" in run["next"]
    call("run_edit", run_id=run["run_id"], step=2, new=note("B"))
    assert log.calls == ["a", "b"]  # edycja niczego nie uruchamia
    assert call("run_resume", run_id=run["run_id"])["status"] == "done"
    assert log.calls == ["a", "b", "B", "a"]


def test_bad_plan_is_rejected_before_anything_runs(call, log):
    for bad, message in [({"block": "nope"}, "unknown block"), ({"block": "note"}, "missing ['value']"),
                         ({"block": "note", "args": {"value": 1, "x": 1}}, "no argument ['x']"),
                         ({"block": "checkpoint"}, "exactly one arg")]:
        result = call("run_pipeline", steps=[note("a"), bad])
        assert result["status"] == "invalid" and "step 2" in result["error"] and message in result["error"]
    assert log.calls == []


def test_checkpoint_asks_and_answer_feeds_later_steps(call, log):
    run = call("run_pipeline", steps=[
        note("a"), {"block": "checkpoint", "args": {"ask": "which one?"}, "save_as": "choice"}, note("@choice")])
    assert (run["status"], run["ask"]) == ("waiting", "which one?")
    assert "waits for an answer" in call("run_resume", run_id=run["run_id"])["error"]
    assert call("run_resume", run_id=run["run_id"], answer="that")["status"] == "done"
    assert log.calls == ["a", "that"]


def test_for_each_retries_only_failed_items(call, log):
    log.broken.add("2")
    run = call("run_pipeline", steps=[
        {"block": "build_prompts", "args": {"items": [1, 2, 3], "template": "{}"}, "save_as": "p"},
        {"block": "note", "for_each": "@p.prompts", "item_arg": "value"}])
    assert run["status"] == "failed" and log.calls == ["1", "2", "3"]
    log.broken.clear()
    done = call("run_resume", run_id=run["run_id"])
    assert done["status"] == "done" and log.calls == ["1", "2", "3", "2"]
    assert [o["value"] for o in done["steps"][1]["output"]] == ["1", "2", "3"]


def test_background_run_can_be_watched_and_stopped(call, log):
    started = time.monotonic()
    run = call("run_pipeline", steps=[{"block": "slow"}, note("after")], wait=0.2)
    assert run["status"] == "running" and time.monotonic() - started < 5
    status = call("run_status", run_id=run["run_id"])
    assert status["steps"][0]["progress"] == "working"
    assert "still working" in call("run_edit", run_id=run["run_id"], step=2, action="delete")["error"]
    stopped = call("run_stop", run_id=run["run_id"])
    assert (stopped["status"], stopped["steps"][0]["status"]) == ("stopped", "pending")
    call("run_edit", run_id=run["run_id"], step=1, new={"block": "slow", "args": {"seconds": 0}})
    assert call("run_resume", run_id=run["run_id"])["status"] == "done"
    assert log.calls == ["slow", "slow", "after"]


def test_insert_delete_and_rerun_warning(call, log):
    run = call("run_pipeline", steps=[note("a"), note("b")])
    rid = run["run_id"]
    assert "will_run_again" not in call("run_edit", run_id=rid, step=3, action="insert", new=note("c"))
    call("run_resume", run_id=rid)
    assert log.calls == ["a", "b", "c"]
    assert call("run_edit", run_id=rid, step=2, action="delete")["will_run_again"] == [3]
    assert [s["status"] for s in call("run_resume", run_id=rid)["steps"]] == ["done", "done"]
    assert log.calls == ["a", "b", "c", "c"]


def test_skip_and_long_output_is_shortened(call, log):
    run = call("run_pipeline", steps=[
        {"block": "note", "args": {"value": "x", "fail": True}}, note("y" * 5000)])
    done = call("run_resume", run_id=run["run_id"], skip=True)
    assert [s["status"] for s in done["steps"]] == ["skipped", "done"]
    assert done["steps"][1]["output"]["chars"] > 5000
    full = call("run_status", run_id=run["run_id"], step=2)
    assert full["output"]["value"] == "y" * 5000


def test_run_survives_a_dead_server(call, log):
    run = call("run_pipeline", goal="g", steps=[note("a"), note("b")])
    path = orchestrator._file(run["run_id"])
    state = json.loads(path.read_text())
    state["status"], state["process"], state["steps"][1]["status"] = "running", "gone", "running"
    path.write_text(json.dumps(state))
    listed = call("run_status")["runs"][0]
    assert (listed["goal"], listed["status"]) == ("g", "interrupted")
    assert call("run_resume", run_id=run["run_id"])["status"] == "done"
    assert log.calls == ["a", "b", "b"]
    assert "no run" in call("run_status", run_id="../../etc")["error"]
