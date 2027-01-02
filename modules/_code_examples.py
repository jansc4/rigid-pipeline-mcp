"""Gotowe przykłady do klocka „Kod Pythona”: (nazwa, opis, kod). Wstawia się je z listy klocków i zmienia po swojemu."""

EXAMPLES = [
    ("Co któryś obrót", "W pętli wychodzi przez „teraz” co piąty obrót, a w pozostałych przez „dalej”. Do kropki „numer” podłącz numer obrotu.", """\
node_input int numer
node_output exit teraz

co_ile = 5
teraz = numer % co_ile == 0"""),
    ("Liczba z tekstu", "Wyciąga pierwszą liczbę z napisu, np. 1299.5 z „Cena: 1 299,50 zł”. Gdy liczby nie ma, wychodzi przez „brak”.", """\
node_input text tekst
node_output float liczba
node_output exit brak

import re

znaleziona = re.search(r"-?\\d{1,3}(?:[ \\u00a0]\\d{3})+(?:[.,]\\d+)?|-?\\d+(?:[.,]\\d+)?", tekst)
brak = znaleziona is None
liczba = None if brak else float(re.sub(r"\\s", "", znaleziona[0]).replace(",", "."))"""),
    ("Bezpieczna nazwa pliku", "Usuwa z tekstu znaki, których nie może być w nazwie pliku, i skraca go do 120 znaków.", """\
node_input text tekst
node_output text nazwa

import re

nazwa = re.sub(r'[\\\\/:*?"<>|\\x00-\\x1f]+', " ", tekst)
nazwa = " ".join(nazwa.split())[:120].strip(". ") or "bez nazwy\""""),
    ("Dzisiejsza data", "Oddaje datę, godzinę i dzień tygodnia, np. do nazwy pliku. Niczego nie trzeba podłączać.", """\
node_output text data
node_output text godzina
node_output text dzien

from datetime import datetime

teraz = datetime.now()
data = teraz.strftime("%Y-%m-%d")
godzina = teraz.strftime("%H-%M")
dzien = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"][teraz.weekday()]"""),
    ("Lista bez powtórzeń", "Zostawia każdą pozycję listy tylko raz, w tej samej kolejności, i liczy, ile ich zostało.", """\
node_input list lista
node_output list bez_powtorzen
node_output int ile

bez_powtorzen = []
for pozycja in lista:
    if pozycja not in bez_powtorzen:
        bez_powtorzen.append(pozycja)
ile = len(bez_powtorzen)"""),
    ("Suma i średnia", "Liczy sumę, średnią oraz najmniejszą i największą liczbę z listy.", """\
node_input list liczby
node_output float suma
node_output float srednia
node_output float najmniejsza
node_output float najwieksza

wartosci = [float(str(x).replace(",", ".")) for x in liczby]
suma = sum(wartosci)
srednia = suma / len(wartosci) if wartosci else None
najmniejsza = min(wartosci, default=None)
najwieksza = max(wartosci, default=None)"""),
    ("Najnowszy plik z listy", "Z listy plików, np. z „Znajdź pliki”, wybiera ostatnio zmieniony. Pusta lista wychodzi przez „pusto”.", """\
node_input list pliki
node_output file najnowszy
node_output exit pusto

from pathlib import Path

istniejace = [p for p in pliki if Path(p).is_file()]
pusto = not istniejace
najnowszy = max(istniejace, key=lambda p: Path(p).stat().st_mtime, default=None)"""),
    ("Wartość z JSON", "Czyta z tekstu JSON jedno pole, także zagnieżdżone, np. zamowienie.cena. Gdy go nie ma, wychodzi przez „brak”.", """\
node_input text tekst
node_output any wartosc
node_output exit brak

import json

pole = "zamowienie.cena"
wartosc = json.loads(tekst)
for czesc in pole.split("."):
    if isinstance(wartosc, list) and czesc.isdigit() and int(czesc) < len(wartosc):
        wartosc = wartosc[int(czesc)]
    else:
        wartosc = wartosc.get(czesc) if isinstance(wartosc, dict) else None
brak = wartosc is None"""),
    ("Pomniejsz obraz", "Zapisuje obok obrazu kopię z dopiskiem „-maly”, najwyżej 1200 pikseli w dłuższym boku. Przy pierwszym użyciu pobiera bibliotekę pillow.", """\
node_input file obraz
node_output file maly

from pathlib import Path
from PIL import Image

bok = 1200
zrodlo = Path(obraz)
maly = str(zrodlo.with_name(zrodlo.stem + "-maly" + zrodlo.suffix))
with Image.open(zrodlo) as zdjecie:
    zdjecie.thumbnail((bok, bok))
    zdjecie.save(maly)"""),
]
