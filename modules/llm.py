"""
modules/llm.py — szybkie pytania do lokalnego modelu w LM Studio.

Używa natywnego API (/api/v1), bo tylko ono pozwala wyłączyć myślenie i mówi,
który model jest załadowany. Gdy go nie ma (starsze LM Studio albo inny
serwer zgodny z OpenAI), przechodzi na /v1/chat/completions.
"""

import base64
import json
import os
import re
import threading

import httpx

from engine.blocks import Gives, Module, choice, flag, items, long_text, model, number, text

MODULE = Module("llm", "Lokalny model")
URL = os.environ.get("LM_STUDIO_URL", "http://localhost:1234")
YES = {"yes", "tak", "true"}
NO = {"no", "nie", "false"}


ANSWERS = {"text": "tekst", "yes_no": "tak albo nie", "one_of": "jedna z listy", "fields": "konkretne pola"}


@MODULE.block("local_model", "Lokalny model", "Asks the small local model one short question and returns its answer. Put "
              "earlier results into the prompt, e.g. Summarize in one sentence: {text}. For many items put it inside an "
              "each block. answer: text; yes_no gives yes or no, ready for an if block; one_of picks from options; "
              "fields returns the fields named in options.",
              gives=Gives("odpowiedz", "text", "yes"),
              kind="model", can_try=True,
              prompt=long_text("Pytanie"),
              answer=choice("Rodzaj odpowiedzi", ANSWERS, "text"),
              options=items("Możliwe odpowiedzi albo nazwy pól", optional=True, when={"answer": ["one_of", "fields"]}),
              model=model("Model (puste = załadowany w LM Studio)"),
              thinking=flag("Pozwól modelowi najpierw pomyśleć (wolniej)", False),
              timeout=number("Limit czasu w sekundach", 120, advanced=True),
              url=text("Adres serwera", URL, advanced=True))
def local_model(ctx, prompt, answer, options, model, thinking, timeout, url):
    return question(ctx, prompt, answer, options, model, thinking, timeout, url)


def question(ctx, prompt, answer: str, options: list, model: str, thinking: bool, timeout: float, url: str,
             images: list[bytes] = ()):
    """Pytanie z odpowiedzią w zadanej postaci; zła postać: pyta jeszcze raz, potem błąd."""
    wanted = [str(o).strip() for o in options if str(o).strip()]
    if answer in ("one_of", "fields") and not wanted:
        raise ValueError(f"answer={answer} needs options")
    server = Server(ctx, url, timeout)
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


class Server:
    def __init__(self, ctx, url: str, timeout: float = 120):
        self.ctx = ctx
        self.url = re.sub(r"/(api/)?v\d+/?$", "", str(url).strip().rstrip("/"))
        self.timeout = float(timeout)
        self.native = True
        token = os.environ.get("LM_API_TOKEN")
        self.headers = {"authorization": f"Bearer {token}"} if token else {}
        self.known: dict[str, dict] = {}

    def _send(self, method: str, path: str, body: dict | None = None) -> httpx.Response:
        """Zapytanie w osobnym wątku, żeby „Zatrzymaj” działało od razu."""
        box: list = []
        # trust_env=False: adres lokalny nie idzie przez proxy
        http = httpx.Client(timeout=httpx.Timeout(self.timeout, connect=5), headers=self.headers, trust_env=False)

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
            raise ValueError(f"the model did not answer within {self.timeout:g} s")
        if isinstance(answer, httpx.HTTPError):
            raise ValueError(f"nothing answers at {self.url}; start the server in LM Studio")
        if isinstance(answer, Exception):
            raise answer
        return answer

    def models(self) -> list[dict]:
        """[{name, title, loaded}], załadowane na początku."""
        answer = self._send("GET", "/api/v1/models")
        listed = answer.json().get("models") if answer.status_code == 200 else None
        if listed is None:
            self.native = False
            answer = self._send("GET", "/v1/models")
            if answer.status_code != 200:
                raise ValueError(f"the server refused to list models: {answer.status_code}")
            return [{"name": m["id"], "title": m["id"], "loaded": None} for m in answer.json().get("data", [])]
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
            raise ValueError("no model is loaded in LM Studio; load one or choose a model in this block")
        return listed[0]["name"]

    def sees(self, name: str) -> bool | None:
        """Czy model ogląda obrazy; None = serwer tego nie mówi."""
        return (self.known.get(name, {}).get("capabilities") or {}).get("vision")

    def ask(self, name: str, prompt: str, thinking: bool, images: list[bytes] = ()) -> str:
        urls = ["data:image/png;base64," + base64.b64encode(png).decode() for png in images]
        if not self.native:
            answer = self._send("POST", "/v1/chat/completions", {
                "model": name, "messages": [{"role": "user", "content": prompt if not urls else [
                    {"type": "text", "text": prompt}, *({"type": "image_url", "image_url": {"url": u}} for u in urls)]}], "temperature": 0})
        else:
            body = {"model": name, "input": prompt if not urls else [
                {"type": "text", "content": prompt}, *({"type": "image", "data_url": u} for u in urls)], "temperature": 0, "store": False}
            allowed = ((self.known.get(name, {}).get("capabilities") or {}).get("reasoning") or {}).get("allowed_options") or []
            if (setting := "on" if thinking else "off") in allowed:     # inaczej serwer zgłasza błąd
                body["reasoning"] = setting
            answer = self._send("POST", "/api/v1/chat", body)
        if answer.status_code != 200:
            raise ValueError(f"LM Studio refused the question ({answer.status_code}): {answer.text[:300]}")
        data = answer.json()
        if self.native:
            said = "".join(part.get("content", "") for part in data.get("output", []) if part.get("type") == "message")
        else:
            said = data["choices"][0]["message"].get("content") or ""
        return re.sub(r"<think>.*?</think>", "", said, flags=re.S).strip()
