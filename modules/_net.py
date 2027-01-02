"""
modules/_net.py — mała sieć, która uczy się po jednym przykładzie.

Wejścia to słownik {cecha: wartość od -1 do 1}, więc nowe cechy (słowo w nazwie, rozszerzenie)
dochodzą same. Bez neuronów pośrednich każda cecha ma wagę do każdego wyjścia; z neuronami
cechy idą do nich, a one do wyjść. Po każdej odpowiedzi sieć uczy się jej i kilkunastu dawnych
przykładów z pudełka, częściej świeżych, żeby nie zapominać i nadążać za zmianą nawyków.

Obok liczy się najprostsza reguła („ostatnio przy tym samym było X”). Sieć, która z nią
przegrywa, jest niepotrzebna, więc okno pokazuje obie trafności.
"""

import hashlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from engine.macros import write_json

BOX = 300                   # tyle przykładów pamięta pudełko
STEPS = 30_000              # tyle kroków nauki z pliku najwyżej, czyli kilka sekund
BASE = 1000                 # tyle przykładów z pliku zostaje do powtarzania
FEATURES = 3000             # tyle cech najwyżej; ponad to odpadają te z najmniejszymi wagami
SCORES = 200                # tyle ostatnich sprawdzonych odpowiedzi liczy się do trafności
DOUBT = 10                  # po tylu odpowiedziach sieć wierzy sobie w połowie; bez tego byłaby pewna po dwóch przykładach
PACE = {"slow": 0.03, "normal": 0.1, "fast": 0.3}
TRACES = {"3 s": 3, "40 s": 40, "10 min": 600, "dzień": 86400, "2 tygodnie": 14 * 86400}
LAST = "ostatnia odpowiedź"
MISSING, AGE = ": nie ma na dysku", ", wiek"
COMMON = "najczęstsza odpowiedź"
lock = threading.RLock()    # jeden proces silnika, ale kilka makr naraz


# --- wejścia ----------------------------------------------------------------

def see(rows: dict[str, Any], now: float, clock: bool = True, app: str = "", past: bool = False) -> dict:
    """{f: cechy, n: liczby do przeskalowania, k: wartość każdego wejścia dla prostej reguły}
    past: przykład z pliku treningowego, więc dzisiejszy wiek pliku ani jego brak na dysku nic nie znaczą."""
    f, n, k = {}, {}, {}
    for name, value in rows.items():
        _one(name, value, now, f, n, k)
    if past:
        f = {name: v for name, v in f.items() if not name.endswith(MISSING)}
        n = {name: v for name, v in n.items() if not name.endswith(AGE)}
    if app:
        f[f"program: {app}"] = 1.0
        k["program"] = app
    if clock:
        t = time.localtime(now)
        hour = t.tm_hour + t.tm_min / 60
        f["godzina (sin)"], f["godzina (cos)"] = math.sin(hour * math.pi / 12), math.cos(hour * math.pi / 12)
        f[f"pora: {t.tm_hour // 3 * 3}–{t.tm_hour // 3 * 3 + 3}"] = 1.0
        f[f"dzień: {('pn', 'wt', 'śr', 'cz', 'pt', 'sb', 'nd')[t.tm_wday]}"] = 1.0
        if t.tm_wday > 4:
            f["weekend"] = 1.0
    return {"f": f, "n": n, "k": k, "t": now}


def _one(name: str, value: Any, now: float, f: dict, n: dict, k: dict) -> None:
    if value is None or value == "" or value == [] or value == {}:
        f[f"{name}: puste"] = 1.0
        k[name] = ""
    elif isinstance(value, bool) or str(value).strip().casefold() in ("yes", "no", "tak", "nie", "true", "false"):
        yes = str(value).strip().casefold() in ("yes", "tak", "true")
        f[f"{name}: {'tak' if yes else 'nie'}"] = 1.0
        k[name] = "tak" if yes else "nie"
    elif (number := _number(value)) is not None:
        n[name] = number
        k[name] = f"{number:g}"
    elif isinstance(value, dict):
        for key, inner in list(value.items())[:30]:
            _one(f"{name}.{key}", inner, now, f, n, k)
    elif isinstance(value, list):
        n[f"{name}: ile"] = float(len(value))
        for item in value[:30]:
            f[f"{name}: {_short(item)}"] = 1.0
        k[name] = f"{len(value)}"
    elif re.match(r"(~|/)[^\n]*$", str(value)):
        _file(name, Path(str(value)).expanduser(), now, f, n, k)
    else:
        text = str(value).strip().casefold()
        if len(text) <= 60:
            f[f"{name}: {text}"] = 1.0
        _words(name, text, f)
        k[name] = text[:60]


def _file(name: str, path: Path, now: float, f: dict, n: dict, k: dict) -> None:
    kind = path.suffix.casefold().lstrip(".") or ("folder" if path.is_dir() else "bez rozszerzenia")
    f[f"{name}, rodzaj: {kind}"] = 1.0
    f[f"{name}, folder: {path.parent.name.casefold()}"] = 1.0
    k[name] = kind
    _words(name, path.stem.casefold(), f)
    try:
        facts = path.stat()
    except OSError:
        f[name + MISSING] = 1.0
        return
    n[f"{name}, wielkość"] = math.log10(1 + facts.st_size)
    n[name + AGE] = math.log10(1 + max(0.0, now - facts.st_mtime))


def _words(name: str, text: str, f: dict) -> None:
    words = list(dict.fromkeys(re.findall(r"[^\W\d_]{3,}", text)))[:30]
    for w in words:
        f[f"{name}, słowo: {w[:30]}"] = 1 / math.sqrt(len(words))


def _short(value: Any) -> str:
    return str(value).strip().casefold()[:60]


def _number(value: Any) -> float | None:
    try:
        found = float(str(value).strip().replace(",", "."))
    except ValueError:
        return None
    return found if math.isfinite(found) else None


# --- sieć ---------------------------------------------------------------------

class Net:
    def __init__(self, hidden: int = 0):
        self.hidden = hidden
        self.outputs: list[str] = []
        self.features: dict[str, int] = {}
        self.weights = _fresh(0, 0, hidden)
        self.slopes = {k: np.zeros_like(v) for k, v in self.weights.items()}      # Adagrad: suma kwadratów poprawek
        self.stats: dict[str, list[float]] = {}         # liczba -> [ile, średnia, suma kwadratów odchyleń]
        self.box: list[dict] = []
        self.base: list[dict] = []                      # przykłady z pliku treningowego
        self.file: dict = {}                            # co to był za plik i jak na nim poszło
        self.rules: dict[str, dict[str, str]] = {}      # wejście -> {wartość: ostatnia odpowiedź}
        self.counts: dict[str, int] = {}                # odpowiedź -> ile razy
        self.scores: list[dict] = []                    # {net, sure, rules: {wejście: trafione}}
        self.taught = self.unchecked = 0

    # --- liczenie

    def _vector(self, seen: dict) -> tuple[list[str], np.ndarray]:
        found = dict(seen["f"])
        for name, value in seen["n"].items():
            count, mean, spread = self.stats.get(name, (0, 0.0, 0.0))
            deviation = math.sqrt(spread / count) if count > 1 else 0
            if deviation > 1e-9:
                found[name] = max(-1.0, min(1.0, (value - mean) / deviation / 2))
        return list(found), np.fromiter(found.values(), float, len(found))

    def _forward(self, rows: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        w = self.weights
        if not self.hidden:
            return x @ w["in"][rows] + w["bias"], None
        middle = np.tanh(x @ w["in"][rows] + w["middle"])
        return middle @ w["out"] + w["bias"], middle

    def guess(self, seen: dict, options: list[str]) -> tuple[dict[str, float], list[str]]:
        """Prawdopodobieństwo każdego wyjścia i cechy, które najbardziej przemawiały za najlepszym."""
        names, x = self._vector(seen)
        known = [i for i, name in enumerate(names) if name in self.features]
        rows, x, names = np.array([self.features[names[i]] for i in known], int), x[known], [names[i] for i in known]
        score, _ = self._forward(rows, x)
        at = [self.outputs.index(o) if o in self.outputs else -1 for o in options]
        chosen = np.array([score[i] if i >= 0 else -3.0 for i in at])      # wyjście, którego sieć jeszcze nie widziała
        if not self.outputs:
            chosen[:] = 0
        known = self.experience
        chances = (known * _softmax(chosen) + DOUBT / len(options)) / (known + DOUBT)
        best = int(chances.argmax())
        why = []
        if at[best] >= 0:
            others = [i for i in at if i >= 0 and i != at[best]]
            lead = lambda s: s[at[best]] - (s[others].mean() if others else 0)    # noqa: E731
            whole = lead(score)
            gains = sorted(((whole - lead(self._forward(np.delete(rows, i), np.delete(x, i))[0]), names[i]) for i in range(len(names))), reverse=True)
            why = [name for gain, name in gains[:3] if gain > 0.1]
        return dict(zip(options, (float(c) for c in chances))), why

    @property
    def experience(self) -> int:
        return self.taught + self.file.get("rows", 0)

    def _step(self, example: dict, pace: float) -> None:
        names, x = self._vector(example)
        rows = np.array([self.features[n] for n in names], int)
        score, middle = self._forward(rows, x)
        wrong = _softmax(score)
        wrong[self.outputs.index(example["y"])] -= 1
        if self.hidden:
            back = (self.weights["out"] @ wrong) * (1 - middle ** 2)
            self._move("out", ..., np.outer(middle, wrong), pace)
            self._move("middle", ..., back, pace)
            self._move("in", rows, np.outer(x, back), pace)
        else:
            self._move("in", rows, np.outer(x, wrong), pace)
        self._move("bias", ..., wrong, pace)

    def _move(self, part: str, where, slope: np.ndarray, pace: float) -> None:
        w, g = self.weights[part], self.slopes[part]
        slope = slope + (1e-3 * w[where] if part != "bias" else 0)      # małe wagi, gdy nie ma powodu na duże
        g[where] += slope ** 2
        w[where] -= pace * slope / np.sqrt(g[where] + 1e-2)

    # --- nauka

    def grade(self, seen: dict, best: str, sure: bool, truth: str) -> None:
        """Trafność sieci i każdej prostej reguły, liczona zanim ktokolwiek pozna odpowiedź."""
        common = max(self.counts, key=self.counts.get) if self.counts else ""
        said = {name: self.rules.get(name, {}).get(value, common) for name, value in seen["k"].items()}
        said[COMMON] = common
        if LAST in self.rules:
            said[LAST] = self.rules[LAST].get("", "")
        self.scores.append({"net": best == truth, "sure": sure, "rules": {name: s == truth for name, s in said.items()}})
        del self.scores[:-SCORES]
        self.counts[truth] = self.counts.get(truth, 0) + 1
        self._remember(seen, truth)
        self.taught += 1

    def _remember(self, seen: dict, truth: str) -> None:
        for name, value in (*seen["k"].items(), (LAST, "")):
            table = self.rules.setdefault(name, {})
            table.pop(value, None)
            table[value] = truth
            if len(table) > 500:
                table.pop(next(iter(table)))

    def learn(self, seen: dict, truth: str, pace: float, replays: int) -> None:
        self._measure(seen)
        example = {**{k: seen[k] for k in ("f", "n", "t")}, "y": truth}
        self._grow([example])
        self.box.append(example)
        del self.box[:-BOX]
        chance = np.random.default_rng(self.taught)
        self._step(example, pace)
        for back in chance.exponential(BOX / 4, max(0, int(replays))):
            if self.base and chance.random() < 0.5:         # połowa powtórek pilnuje tego, co było w pliku
                self._step(self.base[chance.integers(len(self.base))], pace)
            else:
                self._step(self.box[-1 - int(back) % len(self.box)], pace)

    def _measure(self, seen: dict) -> None:
        for name, value in seen["n"].items():
            count, mean, spread = self.stats.get(name, (0, 0.0, 0.0))
            count += 1
            step = value - mean
            mean += step / count
            self.stats[name] = [count, mean, spread + step * (value - mean)]

    def _practise(self, examples: list[dict], pause=lambda done: None) -> None:
        """Wiele razy to samo, w losowej kolejności. pause: co kilkaset kroków, z postępem od 0 do 1."""
        steps = min(len(examples) * 10, max(len(examples), STEPS))
        chance, done = np.random.default_rng(0), 0
        while done < steps:
            for i in chance.permutation(len(examples))[:steps - done]:
                if done % 500 == 0:
                    pause(done / steps)
                self._step(examples[i], PACE["normal"])
                done += 1

    def _grow(self, examples: list[dict]) -> None:
        for e in examples:
            for name in (*e["f"], *e["n"]):
                self.features.setdefault(name, len(self.features))
            if e["y"] not in self.outputs:
                self.outputs.append(e["y"])
        fresh = _fresh(len(self.features), len(self.outputs), self.hidden)
        for part, new in fresh.items():
            old = self.weights[part]
            if old.shape != new.shape:
                corner = tuple(slice(0, s) for s in old.shape)
                slopes = np.zeros_like(new)
                new[corner], slopes[corner] = old, self.slopes[part]
                self.weights[part], self.slopes[part] = new, slopes
        if len(self.features) > FEATURES:
            keep = {n for e in (*examples, *self.box[-20:]) for n in (*e["f"], *e["n"])}
            strength = np.abs(self.weights["in"]).sum(axis=1)
            order = sorted(self.features, key=lambda n: (n not in keep, -strength[self.features[n]]))[:FEATURES * 4 // 5]
            rows = [self.features[n] for n in order]
            self.weights["in"], self.slopes["in"] = self.weights["in"][rows], self.slopes["in"][rows]
            self.features = {n: i for i, n in enumerate(order)}
            self.box, self.base = ([self._trimmed(e) for e in part] for part in (self.box, self.base))

    def _trimmed(self, e: dict) -> dict:
        return {**e, **{part: {k: v for k, v in e[part].items() if k in self.features} for part in ("f", "n")}}

    def rebuilt(self, hidden: int) -> "Net":
        """Ta sama wiedza w innej budowie: nowa sieć uczy się od zera na pudełku i przykładach z pliku."""
        new = Net(hidden)
        for name in ("stats", "box", "base", "file", "rules", "counts", "scores", "taught", "unchecked"):
            setattr(new, name, getattr(self, name))
        examples = [*new.base, *new.box]
        new._grow(examples)
        if examples:
            new._practise([new._trimmed(e) for e in examples])
        return new

    @classmethod
    def schooled(cls, hidden: int, lessons: list[tuple[dict, str]], pause=lambda done: None) -> "Net":
        """Nowa sieć nauczona na gotowych przykładach."""
        new = cls(hidden)
        new.file = {"rows": len(lessons)}
        often: dict[str, int] = {}
        for seen, truth in lessons:
            new._measure(seen)
            new._remember(seen, truth)
            new.counts[truth] = new.counts.get(truth, 0) + 1
            for name in (*seen["f"], *seen["n"]):
                often[name] = often.get(name, 0) + 1
        keep = set(sorted(often, key=often.get, reverse=True)[:FEATURES * 4 // 5])       # słowa z jednej nazwy niczego nie uczą
        examples = [{"t": s["t"], "y": y, **{part: {k: v for k, v in s[part].items() if k in keep} for part in ("f", "n")}} for s, y in lessons]
        new._grow(examples)
        new._practise(examples, pause)
        new.base = [examples[i] for i in np.random.default_rng(1).permutation(len(examples))[:BASE]]
        return new

    def sat_exam(self, lessons: list[tuple[dict, str]], options: list[str], sure_from: float) -> dict:
        """Trafność na przykładach, których sieć nie widziała. Niczego nie zmienia, najlepsza reguła też jej nie poznaje."""
        common, hits, right, sure = max(self.counts, key=self.counts.get), {}, 0, []
        for seen, truth in lessons:
            chances, _ = self.guess(seen, options)
            best = max(chances, key=chances.get)
            right += best == truth
            if 100 * chances[best] >= sure_from:
                sure.append(best == truth)
            for name, said in (*((k, self.rules.get(k, {}).get(v, common)) for k, v in seen["k"].items()), (COMMON, common)):
                hits[name] = hits.get(name, 0) + (said == truth)
        rule = max(sorted(hits), key=hits.get)
        return {"tested": len(lessons), "net": _share(right, len(lessons)), "rule": _share(hits[rule], len(lessons)), "rule_name": rule,
                "sure": len(sure), "sure_right": _share(sum(sure), len(sure)) if sure else None}

    def carry_on(self, old: "Net") -> None:
        """Dokłada to, czego nauczył człowiek: jego odpowiedzi są świeższe niż plik."""
        self.scores, self.taught, self.unchecked = old.scores, old.taught, old.unchecked
        self.box = [dict(e) for e in old.box]
        for name, table in old.rules.items():
            self.rules[name] = {**self.rules.get(name, {}), **table}
        for e in self.box:
            self._measure(e)
            self.counts[e["y"]] = self.counts.get(e["y"], 0) + 1
        if self.box:
            self._grow(self.box)
            self.box = [self._trimmed(e) for e in self.box]
            self._practise([*self.base, *self.box])

    # --- trafność

    def report(self) -> dict:
        """Trafność na sprawdzonych odpowiedziach, obok najlepszej prostej reguły."""
        s = self.scores
        out = {"taught": self.taught, "checked": len(s), "hidden": self.hidden, "outputs": dict(sorted(self.counts.items(), key=lambda c: -c[1])),
               "file": self.file or None}
        if s:
            rules = {name for one in s for name in one["rules"]}
            hits = {name: sum(bool(one["rules"].get(name)) for one in s) for name in sorted(rules)}
            rule = max(hits, key=hits.get)
            sure = [one for one in s if one["sure"]]
            out.update(net=_share(sum(one["net"] for one in s), len(s)), rule=_share(hits[rule], len(s)), rule_name=rule,
                       sure=len(sure), sure_right=_share(sum(one["net"] for one in sure), len(sure)) if sure else None)
        return out

    # --- zapis

    def dump(self) -> dict:
        numbers = lambda part: {k: [list(v.shape), [float(f"{x:.5g}") for x in v.ravel()]] for k, v in part.items()}  # noqa: E731
        return {**{k: getattr(self, k) for k in ("hidden", "outputs", "features", "stats", "box", "base", "file", "rules", "counts", "scores", "taught", "unchecked")},
                "weights": numbers(self.weights), "slopes": numbers(self.slopes)}

    @classmethod
    def load(cls, data: dict) -> "Net":
        net = cls(data["hidden"])
        for name, value in data.items():
            setattr(net, name, {k: np.array(x, float).reshape(shape) for k, (shape, x) in value.items()} if name in ("weights", "slopes") else value)
        return net


def _fresh(features: int, outputs: int, hidden: int) -> dict[str, np.ndarray]:
    if not hidden:
        return {"in": np.zeros((features, outputs)), "bias": np.zeros(outputs)}
    chance = np.random.default_rng(features * 31 + outputs)
    return {"in": chance.normal(0, 0.3, (features, hidden)), "middle": np.zeros(hidden),
            "out": chance.normal(0, 0.1, (hidden, outputs)), "bias": np.zeros(outputs)}


def _softmax(score: np.ndarray) -> np.ndarray:
    e = np.exp(score - score.max()) if len(score) else score
    return e / e.sum() if len(score) else e


def _share(right: int, of: int) -> int:
    return round(100 * right / of)


# --- pliki ----------------------------------------------------------------------

def file_of(home: str, name: str, which: str = "") -> Path:
    """which: "" (sieć), copy (kopia człowieka) albo undo (stan sprzed wyczyszczenia lub przywrócenia)."""
    name = str(name).strip()
    if not name:
        raise ValueError("the network needs a name")
    plain = re.sub(r"[^\w-]+", "-", name.casefold())[:40]
    return Path(home) / "networks" / f"{plain}-{hashlib.sha1(name.casefold().encode()).hexdigest()[:8]}{which and '.' + which}.json"


def read(home: str, name: str) -> Net | None:
    path = file_of(home, name)
    if not path.is_file():
        return None
    try:
        return Net.load(json.loads(path.read_text("utf-8"))["net"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError(f"the file of the network {name!r} is damaged: {path}") from None


def write(home: str, name: str, net: Net) -> None:
    write_json(file_of(home, name), {"name": str(name).strip(), "net": net.dump()})


def keep_undo(home: str, name: str) -> None:
    """Obecny stan będzie można cofnąć w oknie."""
    _copy(file_of(home, name), file_of(home, name, "undo"))


def names(home: str) -> list[str]:
    found = []
    for path in sorted((Path(home) / "networks").glob("*.json")):
        if path.stem.endswith((".copy", ".undo")):
            continue
        try:
            found.append(json.loads(path.read_text("utf-8"))["name"])
        except (OSError, ValueError, KeyError):
            continue
    return found


def manage(home: str, name: str, do: str = "") -> dict:
    """Stan sieci dla okna. do: copy, restore, clear albo undo; wyczyszczenie i przywrócenie da się cofnąć."""
    with lock:
        if not str(name).strip():
            return {"names": names(home)}
        now, copy, undo = (file_of(home, name, which) for which in ("", "copy", "undo"))
        if do in ("restore", "undo") and not (copy if do == "restore" else undo).is_file():
            raise ValueError("there is no saved copy of this network")
        if do in ("copy", "clear") and not now.is_file():
            raise ValueError("this network has not learned anything yet")
        if do == "copy":
            _copy(now, copy)
        elif do == "clear":
            os.replace(now, undo)
        elif do == "restore":
            if now.is_file():
                os.replace(now, undo)
            _copy(copy, now)
        elif do == "undo":
            aside = now.with_suffix(".tmp")
            if now.is_file():
                os.replace(now, aside)
            os.replace(undo, now)
            if aside.is_file():
                os.replace(aside, undo)
        elif do:
            raise ValueError(f"unknown action {do!r}")
        net = read(home, name)
        return {"names": names(home), "exists": net is not None, "copy": copy.stat().st_mtime if copy.is_file() else None,
                "undo": undo.is_file(), **(net.report() if net else {})}


def _copy(source: Path, target: Path) -> None:
    write_json(target, json.loads(source.read_text("utf-8")))
