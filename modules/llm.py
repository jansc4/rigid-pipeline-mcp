"""
modules/llm.py — szybkie pytania do lokalnego modelu (llama.cpp, LM Studio, Ollama).

Pusty adres = serwer domyślny z okna, a bez niego pierwszy, który odpowiada.
W LM Studio używa natywnego API (/api/v1), bo tylko ono mówi, który model
jest załadowany. Inne serwery pyta przez /v1/chat/completions.
"""

import base64
import json
import os
import re
import threading
from pathlib import Path

import httpx

from engine.blocks import Gives, Module, choice, flag, items, long_text, model, number, text

MODULE = Module("llm", "Lokalny model")
# LM Studio, llama-server (8081 i domyślny 8080), Ollama
SERVERS = [f"http://127.0.0.1:{port}" for port in (1234, 8081, 8080, 11434)]
YES = {"yes", "tak", "true"}
NO = {"no", "nie", "false"}


ANSWERS = {"text": "tekst", "yes_no": "tak albo nie", "one_of": "jedna z listy", "fields": "konkretne pola"}


@MODULE.block("local_model", "Lokalny model", "Asks the small local model one short question and returns its answer. Put "
              "earlier results into the prompt, e.g. Summarize in one sentence: {text}. For many items put it inside an "
              "each block. answer: text; yes_no gives yes or no, ready for an if block; one_of picks from options; "
              "fields returns the fields named in options.",
              help="Zadaje lokalnemu modelowi jedno krótkie pytanie i daje jego odpowiedź.\n\n"
                   "Wybierz rodzaj odpowiedzi: przy „tak/nie” i „jedno z listy” klocek ma osobne wyjście na każdą odpowiedź. "
                   "Lepiej zadać kilka małych pytań niż jedno duże.\n\n"
                   "Przykład: „Czy ten tekst jest po polsku? {tekst}” z odpowiedzią tak/nie.",
              gives=Gives("odpowiedz", "text", "yes"),
              kind="model", can_try=True,
              prompt=long_text("Pytanie"),
              answer=choice("Rodzaj odpowiedzi", ANSWERS, "text"),
              options=items("Możliwe odpowiedzi albo nazwy pól", optional=True, when={"answer": ["one_of", "fields"]}),
              model=model("Model (puste = załadowany)"),
              thinking=flag("Pozwól modelowi najpierw pomyśleć (wolniej)", False),
              timeout=number("Limit czasu w sekundach", 120, advanced=True),
              url=text("Adres serwera (puste = znajdź sam)", "", advanced=True))
def local_model(ctx, prompt, answer, options, model, thinking, timeout, url):
    return question(ctx, prompt, answer, options, model, thinking, timeout, url)


def question(ctx, prompt, answer: str, options: list, model: str, thinking: bool, timeout: float, url: str,
             images: list[bytes] = ()):
    """Pytanie z odpowiedzią w zadanej postaci; zła postać: pyta jeszcze raz, potem błąd."""
    wanted = [str(o).strip() for o in options if str(o).strip()]
    if answer in ("one_of", "fields") and not wanted:
        raise ValueError(f"answer={answer} needs options")
    server = connect(ctx, url, timeout)
    name = server.pick(model)
    if images and server.sees(name) is False:
        raise ValueError(f"the model {name} can't look at pictures; load one that can or choose it in this block")
    asked = prompt if isinstance(prompt, str) else json.dumps(prompt, ensure_ascii=False)
    rule = {"text": "", "yes_no": "Answer with one word only: yes or no.",
            "one_of": "Answer with exactly one of these and nothing else:\n" + "\n".join(wanted),
            "fields": "Answer with only a JSON object that has exactly these fields: " + ", ".join(wanted)}[answer]
    full = f"{asked}\n\n{rule}" if rule else asked
    said = server.ask(name, full, thinking, images)
    result = _read(answer, said, wanted)
    if result is None:
        said = server.ask(name, f"{full}\n\nYour previous answer was not in this form: {said[:300]}", thinking, images)
        result = _read(answer, said, wanted)
    if result is None:
        raise ValueError(f"the model answered twice in a wrong form: {said[:200]!r}")
    return result


def _read(kind: str, said: str, wanted: list[str]):
    """Odpowiedź we właściwej postaci albo None."""
    if kind == "text":
        return said or None
    if kind == "fields":
        found = re.search(r"\{.*\}", said, re.S)
        try:
            data = json.loads(found[0]) if found else None
        except ValueError:
            return None
        return {f: data[f] for f in wanted} if isinstance(data, dict) and all(f in data for f in wanted) else None
    plain = said.strip().strip("\"'`*.! ").casefold()
    if kind == "yes_no":
        first = re.split(r"[\s,.:;!]", plain, maxsplit=1)[0] if re.match(r"\w+([,.:;!\n]|$)", plain) else ""
        return "yes" if first in YES else "no" if first in NO else None
    return next((o for o in wanted if o.casefold() == plain), None)


def connect(ctx, url: str = "", timeout: float = 120) -> "Server":
    """Serwer pod podanym adresem, domyślny z ustawień albo pierwszy z modelem gotowym do pracy."""
    if chosen := str(url or "").strip() or ctx.settings.get("llm") or os.environ.get("LOCAL_MODEL_URL"):
        return Server(ctx, chosen, timeout)
    idle = None
    for address in SERVERS:
        server = Server(ctx, address, timeout)
        try:
            listed = server.models(wait=5)
        except ValueError:      # nic tam nie ma albo to nie serwer modeli
            continue
        if any(m["loaded"] is not False for m in listed):
            return server
        idle = idle or server
    if idle is None:
        raise ValueError("no local model server answers; start llama-server, LM Studio or Ollama, or set url")
    return idle


class Server:
    def __init__(self, ctx, url: str, timeout: float = 120):
        self.ctx = ctx
        self.url = re.sub(r"/(api/)?v\d+/?$", "", str(url).strip().rstrip("/"))
        self.timeout = float(timeout)
        self.native = True
        token = os.environ.get("LM_API_TOKEN")
        self.headers = {"authorization": f"Bearer {token}"} if token else {}
        self.known: dict[str, dict] = {}

    def _send(self, method: str, path: str, body: dict | None = None, wait: float = 0) -> httpx.Response:
        """Zapytanie w osobnym wątku, żeby „Zatrzymaj” działało od razu."""
        box: list = []
        # trust_env=False: adres lokalny nie idzie przez proxy
        http = httpx.Client(timeout=httpx.Timeout(wait or self.timeout, connect=5), headers=self.headers, trust_env=False)

        def work() -> None:
            try:
                box.append(http.request(method, self.url + path, json=body))
            except Exception as e:
                box.append(e)

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        try:
            while thread.is_alive():
                self.ctx.check_stop()
                thread.join(0.05)
        finally:
            http.close()
        answer = box[0]
        if isinstance(answer, httpx.TimeoutException) and not isinstance(answer, httpx.ConnectTimeout):
            raise ValueError(f"the model did not answer within {wait or self.timeout:g} s")
        if isinstance(answer, httpx.HTTPError):
            raise ValueError(f"nothing answers at {self.url}; start the model server or change url")
        if isinstance(answer, Exception):
            raise answer
        return answer

    def _list(self, path: str, key: str, wait: float) -> list[dict] | None:
        answer = self._send("GET", path, wait=wait)
        try:
            found = answer.json().get(key) if answer.status_code == 200 else None
        except (ValueError, AttributeError):
            return None
        return found if isinstance(found, list) else None

    def models(self, wait: float = 0) -> list[dict]:
        """[{name, title, loaded}], załadowane na początku; loaded=None: serwer tego nie mówi."""
        listed = self._list("/api/v1/models", "models", wait)
        if listed is None:
            self.native = False
            if (listed := self._list("/v1/models", "data", wait)) is None:
                raise ValueError(f"there is no model server at {self.url}")
            self.known = {m["id"]: m for m in listed}
            return [{"name": m["id"], "title": Path(m["id"]).name, "loaded": None} for m in listed]
        found = []
        for m in listed:
            if m.get("type") != "llm":
                continue
            loaded = m.get("loaded_instances") or []
            name = loaded[0]["id"] if loaded else m["key"]
            self.known[name] = self.known[m["key"]] = m
            found.append({"name": name, "title": m.get("display_name") or m["key"], "loaded": bool(loaded)})
        return sorted(found, key=lambda m: not m["loaded"])

    def pick(self, name: str) -> str:
        listed = self.models()
        if name:
            return name
        if self.native:
            listed = [m for m in listed if m["loaded"]]
        if not listed:
            raise ValueError("no model is loaded; load one or choose a model in this block")
        return listed[0]["name"]

    def sees(self, name: str) -> bool | None:
        """Czy model ogląda obrazy; None = serwer tego nie mówi."""
        about = self.known.get(name, {})
        if takes := (about.get("architecture") or {}).get("input_modalities"):     # llama.cpp
            return "image" in takes
        about = about.get("capabilities")
        return about.get("vision") if isinstance(about, dict) else None

    def ask(self, name: str, prompt: str, thinking: bool, images: list[bytes] = ()) -> str:
        urls = ["data:image/png;base64," + base64.b64encode(png).decode() for png in images]
        if not self.native:
            body = {
                "model": name, "messages": [{"role": "user", "content": prompt if not urls else [
                    {"type": "text", "text": prompt}, *({"type": "image_url", "image_url": {"url": u}} for u in urls)]}], "temperature": 0}
            llama = self.known.get(name, {}).get("owned_by") == "llamacpp"
            switch = {"chat_template_kwargs": {"enable_thinking": thinking}} if llama else {} if thinking else {"reasoning_effort": "none"}
            answer = self._send("POST", "/v1/chat/completions", {**body, **switch})
            if answer.status_code == 400 and switch:        # serwer nie zna tego przełącznika
                answer = self._send("POST", "/v1/chat/completions", body)
        else:
            body = {"model": name, "input": prompt if not urls else [
                {"type": "text", "content": prompt}, *({"type": "image", "data_url": u} for u in urls)], "temperature": 0, "store": False}
            allowed = ((self.known.get(name, {}).get("capabilities") or {}).get("reasoning") or {}).get("allowed_options") or []
            if (setting := "on" if thinking else "off") in allowed:     # inaczej serwer zgłasza błąd
                body["reasoning"] = setting
            answer = self._send("POST", "/api/v1/chat", body)
        if answer.status_code != 200:
            raise ValueError(f"the model server refused the question ({answer.status_code}): {answer.text[:300]}")
        data = answer.json()
        if self.native:
            said = "".join(part.get("content", "") for part in data.get("output", []) if part.get("type") == "message")
        else:
            said = data["choices"][0]["message"].get("content") or ""
        return re.sub(r"<think>.*?</think>", "", said, flags=re.S).strip()
