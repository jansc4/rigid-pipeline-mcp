import asyncio
import hashlib
import json
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer

import docx
import pytest
from ebooklib import epub
from fastmcp import Client
from pypdf import PdfWriter

from gateway import mcp


def test_gateway_exposes_all_tools():
    async def names():
        async with Client(mcp) as client:
            return {t.name for t in await client.list_tools()}

    assert asyncio.run(names()) == {
        "files_file_hash", "files_find_files", "files_read_file", "files_write_file",
        "files_preview_op", "files_execute_op", "meta_get_metadata", "fs_analyze_folder",
        "llm_build_prompts", "llm_ask_llm", "db_schema", "db_query", "db_execute",
        "macro_list", "macro_create", "macro_show", "macro_do", "macro_add", "macro_change", "macro_move",
        "macro_remove", "macro_run", "macro_continue", "macro_stop", "macro_window",
        "screen_screenshot", "screen_check_screen", "screen_run_macro",
        "screen_make_anchor", "run_pipeline", "run_status", "run_edit", "run_resume", "run_stop",
    }


def test_write_append_read_hash(call, tmp_path):
    f = tmp_path / "new" / "a.txt"
    assert "error" in call("files_write_file", path=str(f), content="x", confirm="no")
    assert not f.exists()
    call("files_write_file", path=str(f), content="a\n", confirm="EXECUTE")
    call("files_write_file", path=str(f), content="b\n", confirm="EXECUTE", mode="append")
    window = call("files_read_file", path=str(f), start_line=2, max_lines=1)
    assert (window["content"], window["total_lines"]) == ("b\n", 2)
    assert call("files_file_hash", path=str(f))["hash"] == hashlib.sha1(b"a\nb\n").hexdigest()


def test_move_and_delete(call, tmp_path):
    src, dst, log = tmp_path / "a.txt", tmp_path / "sub" / "b.txt", tmp_path / "ops.log"
    src.write_text("x")
    assert call("files_preview_op", action="delete", src=str(src))["exists"]
    assert "error" in call("files_execute_op", action="delete", src=str(src), confirm="", log_path=str(log))
    assert src.exists()
    assert call("files_execute_op", action="move", src=str(src), dst=str(dst),
                confirm="EXECUTE", log_path=str(log))["ok"]
    assert dst.exists() and not src.exists()
    assert call("files_execute_op", action="delete", src=str(dst), confirm="EXECUTE", log_path=str(log))["ok"]
    assert not dst.exists()
    assert "MOVED" in log.read_text() and "DELETED" in log.read_text()


def test_analyze_folder_skips_dependency_dirs(call, tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "b.js").write_text("x")
    assert call("fs_analyze_folder", path=str(tmp_path))["total_files"] == 1


def test_document_metadata(call, tmp_path):
    d = docx.Document()
    d.core_properties.title = "Word title"
    d.save(tmp_path / "a.docx")
    pdf = PdfWriter()
    pdf.add_blank_page(100, 100)
    pdf.add_metadata({"/Title": "PDF title"})
    pdf.write(tmp_path / "a.pdf")
    book = epub.EpubBook()
    book.set_title("Epub title")
    book.set_language("pl")
    page = epub.EpubHtml(title="c", file_name="c.xhtml")
    page.content = "<p>x</p>"
    book.add_item(page)
    book.spine = [page]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    epub.write_epub(str(tmp_path / "a.epub"), book)

    titles = [call("meta_get_metadata", path=str(tmp_path / f"a.{e}"))["title"] for e in ("docx", "pdf", "epub")]
    assert titles == ["Word title", "PDF title", "Epub title"]


def test_untagged_audio_is_recognized(call, tmp_path):
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0" * 16000)
    meta = call("meta_get_metadata", path=str(tmp_path / "a.wav"))
    assert "error" not in meta
    assert meta["duration_sec"] == 1.0


def test_broken_audio_still_reports_error(call, tmp_path):
    (tmp_path / "a.mp3").write_text("not audio")
    assert "error" in call("meta_get_metadata", path=str(tmp_path / "a.mp3"))


def test_sql_roundtrip_and_guards(call, tmp_path):
    db, log = str(tmp_path / "x.db"), str(tmp_path / "x.log")
    write = dict(db_path=db, confirm="EXECUTE", log_path=log)
    call("db_execute", sql="CREATE TABLE t (a INTEGER)", **write)
    call("db_execute", sql="INSERT INTO t VALUES (?)", params=[7], **write)
    assert call("db_query", db_path=db, sql="SELECT a FROM t")["rows"] == [{"a": 7}]
    assert call("db_schema", db_path=db)["tables"][0]["name"] == "t"
    assert "error" in call("db_query", db_path=db, sql="DELETE FROM t")
    assert "error" in call("db_execute", **{**write, "sql": "DELETE FROM t", "confirm": ""})
    assert call("db_query", db_path=db, sql="SELECT a FROM t")["count"] == 1


@pytest.fixture
def llm_stub():
    """Atrapa LM Studio: odsyła prompt wielkimi literami."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, body):
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.reply({"data": [{"id": "stub"}]})

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.reply({"choices": [{"message": {"content": req["messages"][0]["content"].upper()}}]})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


def test_prompts_through_llm(pipeline, llm_stub):
    results = pipeline(
        {"block": "build_prompts", "args": {"items": ["a", "b"], "template": "say {}"}, "save_as": "p"},
        {"block": "ask_llm", "for_each": "@p.prompts", "item_arg": "prompt", "args": {"base_url": llm_stub}},
    )
    assert [o["answer"] for o in results[1]["output"]] == ["SAY A", "SAY B"]
    assert results[1]["output"][0]["model"] == "stub"
