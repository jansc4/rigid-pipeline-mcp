# Wirtualny pulpit do testów makr

Osobny KWin (Wayland) bez okna, z własnym dbus, HOME i portalem. Makra
klikają w nim naprawdę, a mysz i ekran użytkownika zostają nietknięte.

```bash
tools/virtual-desktop/run.sh bash -c '
  /usr/bin/python3 "$0/fake_kokoro.py" "$N/out.txt" 12 & sleep 2
  spectacle -b -n -f -o "$N/screen.png"' "$PWD/tools/virtual-desktop"
```

- `NAME=b` osobny pulpit (kilka naraz), `T=90` limit sekund,
  `SIZE=1280x800`, `VD_DIR` katalog roboczy (domyślnie `/tmp/rigid-vd`).
  Polecenie startuje w `$N`, więc ścieżki podawaj bezwzględne.
- Start trwa ok. 7 s. Szum usług jest w `$N/services.log`, kod wyjścia
  polecenia wraca na zewnątrz.
- Kod używający `blocks/` uruchamiaj przez `.venv/bin/python`, a atrapy
  przez `/usr/bin/python3` (systemowe PyQt6).
- Zgoda portalu jest wpisana tylko do magazynu tego pulpitu. Prawdziwej
  nie wpisujemy: klika ją użytkownik.
- Wymaga: `kwin_wayland`, `xdg-desktop-portal(-kde)`, `pipewire`,
  `spectacle`, `wl-clipboard`, `python3-pyqt6`. W kontenerze w chmurze
  niesprawdzone.

Pułapki: portal trzeba uruchomić z `--replace`, bo KWin budzi go, zanim
wstanie backend KDE (objaw: `UnknownMethod`). Wireplumber celowo nie
startuje. `XDG_RUNTIME_DIR` musi być krótki.

## Atrapy

- `fake_kokoro.py WYNIK.txt SEKUNDY`: „Wybierz 10 rozdziałów” odblokowuje
  „Kopiuj do schowka” (50 769 znaków), potem pole tekstowe i GENERATE.
  W trakcie przycisk jest wyszarzony i widać „Generating…”, na końcu
  „DONE ✔ audio.wav”. Do pliku trafia `ok=… n=… of=…`, czyli czy wkleił
  się cały tekst.
- `fake_form.py WYNIK.txt`: pole „Imię”, „Dodaj”, „Wyczyść”, lista.

Działające makro dla Kokoro: klik „Wybierz”, klik „Kopiuj”,
`wait_clipboard`, klik w pole, `ctrl+a`, `ctrl+v`, `wait_stable`, klik
GENERATE, odsunięcie myszy, `wait_for` GENERATE `gone`, potem `wait_for`
GENERATE z długim `timeout`. Odsunięcie myszy jest ważne: podświetlony
przycisk wygląda inaczej niż kotwica.
