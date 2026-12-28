"""
modules/_form.py — małe okienko z polami pytania, otwierane z powiadomienia.

To osobny proces, bo rysuje je Qt z systemowego Pythona (/usr/bin/python3, pakiet
python3-pyqt6), a nie z Pythona silnika. Rozmawiają przez rury, po jednym wierszu JSON:
  silnik → okienko: {"title", "text", "fields"}, potem {"problem"} po złej odpowiedzi
  okienko → silnik: {kropka: odpowiedź}
Hasło idzie tylko tą rurą: nie ma go w argumentach, środowisku ani na dysku.
Koniec rury od silnika zamyka okienko, więc znika ono także razem z silnikiem.
"""

import json
import os
import select
import subprocess
import sys
from functools import cache
from pathlib import Path
from typing import Callable

PYTHON = "/usr/bin/python3"
HINTS = {"number": "Liczba", "path": "Pełna ścieżka, np. /home/…"}


@cache
def available() -> bool:
    try:
        return subprocess.run([PYTHON, "-I", "-c", "from PyQt6 import QtWidgets"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def ask(title: str, text: str, fields: list[dict], reply: Callable[[dict], str | None], still: Callable[[], bool], token: str = "") -> None:
    """Wraca po przyjętej odpowiedzi, zamknięciu okienka albo gdy pytanie jest już nieaktualne."""
    env = {**os.environ, **({"XDG_ACTIVATION_TOKEN": token} if token else {})}      # bez niego KDE nie da okienku klawiatury
    process = subprocess.Popen([PYTHON, "-I", __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)

    def send(message: dict) -> None:
        process.stdin.write(json.dumps(message).encode() + b"\n")
        process.stdin.flush()
    try:
        send({"title": title, "text": text, "fields": fields})
        while still():
            if not select.select([process.stdout], [], [], 0.3)[0]:
                continue
            if not (line := process.stdout.readline()):
                return
            if not (problem := reply(json.loads(line))):
                return
            send({"problem": problem})
    except BrokenPipeError:         # okienko zamknięto w tej samej chwili
        pass
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()


def window() -> None:
    """Strona okienka."""
    from PyQt6.QtCore import QSocketNotifier, Qt
    from PyQt6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

    asked = json.loads(sys.stdin.buffer.readline())
    app = QApplication(["makra"])
    app.setDesktopFileName("makra")
    box = QDialog()
    box.setWindowTitle(asked["title"])
    box.setMinimumWidth(440)
    rows = QVBoxLayout(box)

    def label(text: str, wrap: bool = True) -> QLabel:
        made = QLabel(text)
        made.setTextFormat(Qt.TextFormat.PlainText)
        made.setWordWrap(wrap)
        return made
    if asked["text"]:
        rows.addWidget(label(asked["text"]))
    read = {}
    send = QPushButton("Odpowiedz")

    def pick(line: QLineEdit, folder: bool) -> None:
        start = line.text() or str(Path.home())
        found = QFileDialog.getExistingDirectory(box, "Wybierz folder", start) if folder else QFileDialog.getOpenFileName(box, "Wybierz plik", start)[0]
        if found:
            line.setText(found)

    def ready() -> bool:
        return all(get() if kind == "password" else get().strip() for get, kind in read.values())
    for field in asked["fields"]:
        name = label(field["question"])
        rows.addWidget(name)
        if field.get("buttons"):
            made = QComboBox()
            made.addItems(field["buttons"])
            made.setPlaceholderText("wybierz")
            made.setCurrentIndex(made.findText(str(field.get("was", ""))))
            made.currentIndexChanged.connect(lambda _: send.setEnabled(ready()))
            read[field["id"]] = made.currentText, field["answer"]
            rows.addWidget(made)
        else:
            made = QLineEdit(str(field.get("was", "")))
            made.setPlaceholderText(HINTS.get(field["answer"], ""))
            if field["answer"] == "password":
                made.setEchoMode(QLineEdit.EchoMode.Password)
            made.textChanged.connect(lambda _: send.setEnabled(ready()))
            read[field["id"]] = made.text, field["answer"]
            row = QHBoxLayout()
            row.addWidget(made)
            if field["answer"] == "path":
                for text, folder in (("Plik…", False), ("Folder…", True)):
                    button = QPushButton(text)
                    button.setAutoDefault(False)
                    button.clicked.connect(lambda _, line=made, folder=folder: pick(line, folder))
                    row.addWidget(button)
            rows.addLayout(row)
        name.setBuddy(made)
    if any(f["answer"] == "password" for f in asked["fields"]):
        rows.addWidget(label("Hasło zostaje tylko w pamięci. Nie trafia na dysk, do schowka ani do modelu."))
    problem = label("")
    problem.setStyleSheet("color: #d32f2f")
    problem.hide()
    rows.addWidget(problem)
    foot = QHBoxLayout()
    foot.addStretch()
    foot.addWidget(send)
    rows.addLayout(foot)
    send.setDefault(True)
    send.setEnabled(ready())

    def answer() -> None:
        if ready():
            box.hide()              # zanim makro ruszy, okienko nie może już mieć klawiatury
            app.processEvents()
            sys.stdout.write(json.dumps({key: get() for key, (get, _) in read.items()}) + "\n")
            sys.stdout.flush()

    def heard() -> None:
        line = sys.stdin.buffer.readline()
        if not line:
            app.exit()
            return
        problem.setText(json.loads(line)["problem"])
        problem.show()
        box.show()
    send.clicked.connect(answer)
    box.rejected.connect(app.quit)
    app.setQuitOnLastWindowClosed(False)
    notifier = QSocketNotifier(sys.stdin.fileno(), QSocketNotifier.Type.Read)
    notifier.activated.connect(heard)
    box.show()
    app.exec()
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    window()
