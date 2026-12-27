import pytest


def write(path, content):
    return {"block": "write_file", "args": {"path": str(path), "content": content, "confirm": "EXECUTE"}}


def test_find_metadata_insert(pipeline, call, tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b.txt").write_text("xy")
    db = {"db_path": str(tmp_path / "x.db"), "confirm": "EXECUTE", "log_path": str(tmp_path / "x.log")}
    results = pipeline(
        {"block": "db_execute", "args": {**db, "sql": "CREATE TABLE f (path TEXT, size INTEGER)"}},
        {"block": "find_files", "args": {"folder": str(tmp_path), "pattern": "*.txt"}, "save_as": "found"},
        {"block": "get_metadata", "for_each": "@found.paths", "item_arg": "path", "save_as": "meta"},
        {"block": "db_execute", "for_each": "@meta", "item_arg": "params",
         "args": {**db, "sql": "INSERT INTO f VALUES (:path, :size)"}},
    )
    assert all(r["ok"] for r in results)
    assert call("db_query", db_path=db["db_path"], sql="SELECT sum(size) AS s FROM f")["rows"] == [{"s": 3}]


def test_returned_error_marks_step_failed_and_rest_continues(pipeline, tmp_path):
    results = pipeline(
        {"block": "read_file", "args": {"path": str(tmp_path / "missing")}},
        {"block": "write_file", "args": {"path": str(tmp_path / "a"), "content": "x", "confirm": "no"}},
        {"block": "no_such_block"},
        write(tmp_path / "b", "x"),
    )
    assert [r["ok"] for r in results] == [False, False, False, True]
    assert "does not exist" in results[0]["error"]


def test_for_each_with_partial_failure(pipeline, tmp_path):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.write_text("x")
    step = pipeline(
        {"block": "build_prompts", "args": {"items": [str(good), str(bad)], "template": "{}"}, "save_as": "p"},
        {"block": "read_file", "for_each": "@p.prompts", "item_arg": "path"},
    )[1]
    assert not step["ok"]
    assert step["error"].startswith("1 of 2 items failed")
    assert step["output"][0]["content"] == "x"
    assert "error" in step["output"][1]


def test_for_each_rejects_text(pipeline):
    result = pipeline({"block": "file_hash", "for_each": "found.paths", "item_arg": "path"})[0]
    assert not result["ok"] and "needs a list" in result["error"]


@pytest.mark.parametrize("given, written", [
    ("@media print {}", "@media print {}"),
    ("@pytest.fixture\ndef f(): ...", "@pytest.fixture\ndef f(): ..."),
    ("@@ -1,3 +1,3 @@", "@@ -1,3 +1,3 @@"),
    ("@", "@"),
    ("@@home", "@home"),
    ("@@@home", "@@home"),
    ("@@saved.content", "@saved.content"),
])
def test_literal_at_sign(pipeline, tmp_path, given, written):
    src, out = tmp_path / "src", tmp_path / "out"
    src.write_text("x")
    results = pipeline({"block": "read_file", "args": {"path": str(src)}, "save_as": "saved"}, write(out, given))
    assert results[1]["ok"], results[1]["error"]
    assert out.read_text() == written


def test_reference_copies_content_verbatim(pipeline, tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.write_text("@home")
    pipeline({"block": "read_file", "args": {"path": str(src)}, "save_as": "saved"}, write(out, "@saved.content"))
    assert out.read_text() == "@home"


def test_unknown_reference_is_an_error(pipeline, tmp_path):
    result = pipeline(write(tmp_path / "out", "@typo.content"))[0]
    assert not result["ok"] and "no saved result named 'typo'" in result["error"]
    assert not (tmp_path / "out").exists()
