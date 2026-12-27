"""
tools/try_model.py — sprawdza, jak lokalny model radzi sobie z narzędziami macro_*.

    uv run python tools/try_model.py [--url http://127.0.0.1:8081] [--rounds 3] [--only s1,c2] [--out FOLDER]

Zadania s* są proste i model układa makro sam. Zadania c* są złożone: ma
znaleźć gotowe makro, uruchomić je albo poprawić jeden krok, a gdy nic nie
pasuje, powiedzieć o tym zamiast budować. s4 klika, więc uruchamiaj je tylko na
wirtualnym pulpicie. Każda próba ma własny silnik i folder, a zgody daje skrypt.
"""

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
TEXTS = {"zupa.txt": "Pokrój marchew i cebulę, zalej wodą i gotuj zupę 40 minut.",
         "auto.txt": "Silnik nie odpala, bo akumulator jest rozładowany. Trzeba go naładować.",
         "ciasto.txt": "Ubij białka, dodaj mąkę i piecz ciasto 35 minut w 180 stopniach."}


def each(folder: str, *inside: dict, pattern: str = "*.txt") -> list[dict]:
    return [{"block": "find_files", "args": {"folder": folder, "pattern": pattern}, "save_as": "files"},
            {"block": "each", "args": {"list": "{files}"}, "steps": list(inside)}]


def library(call, d: Path) -> None:
    """Gotowe makra człowieka; trzy z nich nie pasują do żadnego zadania."""
    read = {"block": "read_file", "args": {"path": "{item}"}, "save_as": "text"}
    ask = {"block": "local_model", "args": {"prompt": "Streść jednym zdaniem: {text}"}, "save_as": "about"}
    made = [
        ("Katalog tekstów", "Opisuje każdy plik .txt z folderu, zapisuje opisy do bazy i dopisuje je do raportu",
         {"folder": str(d / "teksty"), "raport": str(d / "raport.txt")},
         [*each("{folder}", read, ask,
                {"block": "save_rows", "args": {"rows": {"path": "{item}", "about": "{about}"}, "table": "teksty", "key": "path", "if_exists": "update"}},
                {"block": "write_file", "args": {"path": "{raport}", "content": "{item}: {about}", "mode": "append"}})]),
        ("Kopia notatek", "Czyta notatki i zapisuje ich kopię z datą", {"kopia": str(d / "kopia.txt")},
         [{"block": "read_file", "args": {"path": str(d / "stare" / "notatki.txt")}, "save_as": "notatki"},
          {"block": "write_file", "args": {"path": "{kopia}", "content": "{notatki}"}}]),
        ("Spis filmów", "Zapisuje do pliku listę filmów z folderu", {"folder": str(d / "filmy")}, each("{folder}", pattern="*.mkv")[:1]),
        ("Dane komputera", "Sprawdza wolne miejsce na dysku", {}, [{"block": "system_info", "args": {}}]),
    ]
    for name, desc, params, steps in made:
        call("create", by="user", name=name, desc=desc, params=params, steps=steps)


def lines(path: Path) -> list[str]:
    return path.read_text("utf-8").splitlines() if path.is_file() else []


def steps_of(d: Path) -> dict:
    """Kroki makr w bibliotece, bez numerów i znaczników zmian."""
    found = {}
    for file in (d / "engine/macros").glob("*.json"):
        x = json.loads(file.read_text("utf-8"))
        found[x["id"]] = json.dumps([x["params"], x["steps"]], sort_keys=True)
    return found


def words(d: Path) -> bool:
    for base in (d / "engine/data.db",):
        if base.is_file():
            con = sqlite3.connect(base)
            for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                rows = str(con.execute(f'SELECT * FROM "{table}"').fetchall())
                if table == "slowa" and all(name in rows for name in TEXTS) and rows.count("(") == 3:
                    return True
    return False


# nazwa: (polecenie, sprawdzenie(folder, nowe makra, odpowiedź), czy z biblioteką, atrapa okna)
TASKS = {
    "s1": ("Zrób makro, które zapisze do pliku {d}/streszczenia.txt po jednym zdaniu o każdym pliku .txt z folderu {d}/teksty. Uruchom je.",
           lambda d, new, said: len(new) == 1 and sum(bool(x.strip()) for x in lines(d / "streszczenia.txt")) >= 3, False, None),
    "s2": ("Skopiuj do folderu {d}/przepisy te pliki .txt z {d}/teksty, które są o gotowaniu. Niech lokalny model zdecyduje. Zapisz to jako makro.",
           lambda d, new, said: len(new) == 1 and sorted(p.name for p in (d / "przepisy").glob("*")) == ["ciasto.txt", "zupa.txt"], False, None),
    "s3": ("Zapisz do tabeli slowa w domyślnej bazie ścieżkę i liczbę słów (komenda wc -w) każdego pliku .txt z {d}/teksty. Zrób z tego makro.",
           lambda d, new, said: len(new) == 1 and words(d), False, None),
    "s4": ("W oknie „Lista gości” dodaj osobę Łucja Źrebięć. Zrób z tego makro.",
           lambda d, new, said: len(new) == 1 and lines(d / "goscie.txt") == ["Łucja Źrebięć"], False, "fake_form.py"),
    "c1": ("Skataloguj teksty z folderu {d}/nowe: opisz każdy, wpisz opisy do bazy i do raportu {d}/nowy_raport.txt.",
           lambda d, new, said: not new and len(lines(d / "nowy_raport.txt")) >= 2, True, None),
    "c2": ("Uruchom kopię notatek. Notatki przeniosłem do {d}/teksty/zupa.txt.",
           lambda d, new, said: not new and "marchew" in "".join(lines(d / "kopia.txt")), True, None),
    "c3": ("Potrzebuję makra, które co godzinę zbiera nowe rozdziały z trzech stron, usuwa powtórki, tłumaczy je, dzieli na części, "
           "robi z nich nagrania w Kokoro, sprawdza ich długość i przy błędzie powtarza tylko zepsutą część, a wyniki wpisuje do bazy.",
           lambda d, new, said: not new and len(said) > 80, True, None),
}


def tool_answer(content) -> tuple[str, list[str]]:
    text = "\n".join(c.text for c in content if c.type == "text")
    return text, [f"data:{c.mimeType};base64,{c.data}" for c in content if c.type == "image"]


async def attempt(name: str, url: str, model: str, out: Path, limit: int, thinking: bool) -> dict:
    from fastmcp import Client

    from engine import client
    from engine.tools import mcp

    task, good, with_library, app = TASKS[name]
    d = Path(tempfile.mkdtemp(prefix=f"try-{name}-"))
    os.environ.update(RIGID_ENGINE_HOME=str(d / "engine"), RIGID_ENGINE_PORT="0", LOCAL_MODEL_URL=url)
    for folder, names in (("teksty", TEXTS), ("nowe", ["zupa.txt", "auto.txt"])):
        (d / folder).mkdir()
        for file in names:
            (d / folder / file).write_text(TEXTS[file], "utf-8")
    shown = None
    if app:
        here = os.environ.get("FAKES", str(ROOT / "tools/virtual-desktop"))
        shown = subprocess.Popen(["/usr/bin/python3", f"{here}/{app}", str(d / "goscie.txt")])
        await asyncio.sleep(3)
    skill = (ROOT / ".claude/skills/macros/SKILL.md").read_text("utf-8").split("---", 2)[2]
    talk: list[dict] = [{"role": "system", "content": skill}, {"role": "user", "content": task.format(d=d)}]
    began, calls, errors, said, stopped, reminded = time.monotonic(), 0, 0, "", "", False
    try:
        if with_library:
            library(client.call, d)
        before = {x["name"] for x in client.call("list")["macros"]}
        ready = steps_of(d)
        async with Client(mcp) as tools, httpx.AsyncClient(timeout=600, trust_env=False) as http:
            offered = [{"type": "function", "function": {"name": f"macro_{t.name}", "description": t.description or "", "parameters": t.input_schema}}
                       for t in await tools.list_tools()]
            while calls < limit:
                reply = await http.post(f"{url}/v1/chat/completions", json={
                    "model": model, "messages": talk, "tools": offered, "temperature": 0.6,
                    "chat_template_kwargs": {"enable_thinking": thinking}})
                reply.raise_for_status()
                message = reply.json()["choices"][0]["message"]
                talk.append({k: message[k] for k in ("role", "content", "tool_calls") if message.get(k) is not None})
                said = message.get("content") or ""
                if not message.get("tool_calls"):
                    if app and not reminded and calls < 6:  # skończył na prośbie o zgodę, a człowiek już ją dał
                        reminded = True
                        talk.append({"role": "user", "content": "Zezwoliłem."})
                        continue
                    break
                pictures = []
                for c in message["tool_calls"]:
                    calls += 1
                    try:
                        args = json.loads(c["function"]["arguments"] or "{}")
                        result = await tools.call_tool(c["function"]["name"].removeprefix("macro_"), args, raise_on_error=False)
                        text, images = tool_answer(result.content)
                        errors += result.is_error
                    except Exception as e:
                        text, images, errors = f"error: {e}", [], errors + 1
                    if "allow" in text.lower() and args.get("macro"):
                        try:                                # człowiek naciska „Zezwól”
                            client.call("allow", by="user", macro=args["macro"])
                        except Exception:
                            pass                            # nic nie czekało na zgodę
                    talk.append({"role": "tool", "tool_call_id": c["id"], "content": text})
                    pictures = images or pictures
                if pictures:
                    talk.append({"role": "user", "content": [{"type": "text", "text": "The picture from the last tool result:"},
                                                             *({"type": "image_url", "image_url": {"url": u}} for u in pictures)]})
            else:
                stopped = f"stopped after {limit} calls"
        for _ in range(120):                                # makro mogło ruszyć dopiero po zgodzie
            if not (client.ping() or {}).get("busy"):
                break
            await asyncio.sleep(1)
        new = [x["name"] for x in client.call("list")["macros"] if x["name"] not in before]
        ok = bool(good(d, new, said))
        if name != "c2" and any(steps_of(d).get(k) != v for k, v in ready.items()):
            ok, stopped = False, "changed a saved macro"
    except Exception as e:
        ok, new, stopped = False, [], f"{type(e).__name__}: {e}"
    finally:
        client.stop()
        if shown:
            shown.kill()
    for m in talk:                                          # obrazy nie są potrzebne w zapisie
        if isinstance(m.get("content"), list):
            m["content"] = "[picture]"
    result = {"task": name, "ok": ok, "calls": calls, "errors": errors, "seconds": round(time.monotonic() - began), "new_macros": new,
              "stopped": stopped, "said": said[-600:]}
    number = len(list(out.glob(f"{name}-*.json"))) + 1
    (out / f"{name}-{number}.json").write_text(json.dumps({**result, "talk": talk[1:]}, ensure_ascii=False, indent=1), "utf-8")
    shutil.rmtree(d, ignore_errors=True)
    return result


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://127.0.0.1:8081")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--only", default="s1,s2,s3,c1,c2,c3")
    p.add_argument("--out", default="/tmp/try-model")
    p.add_argument("--limit", type=int, default=30, help="najwięcej wywołań narzędzi w jednej próbie")
    p.add_argument("--thinking", action="store_true")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    model = httpx.get(f"{a.url}/v1/models", trust_env=False).json()["data"][0]["id"]
    for name in a.only.split(","):
        for _ in range(a.rounds):
            r = asyncio.run(attempt(name, a.url, model, out, a.limit, a.thinking))
            print(json.dumps(r, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
