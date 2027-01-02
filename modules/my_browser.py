"""
modules/my_browser.py — klocki „Wtyczka”: strony w przeglądarce człowieka (Opera i inne z Chromium).

Działają zawsze przez wtyczkę z browser-extension/, bez myszy i bez portu debugowania.
To, co umieją też klocki z browser.py, robi ten sam kod; tu dochodzi to, co daje wtyczka:
przewijanie z doczytywaniem, klawisze, zamykanie kart, zbieranie linków i obrazów.
"""

import time

from engine.blocks import Gives, Module, choice, flag, folder, long_text, number, page_element, text
from modules import browser as web
from modules._chrome import Lost
from modules._extension import Own

MODULE = Module("my_browser", "Wtyczka (Opera i inne z Chromium)", uses="browser")
MINE = "in the user's own browser, through its extension"
ELEMENT = "Element: napis na nim albo css:selektor"
KEYS = {"enter": ("Enter", "Enter", 13, "\r"), "escape": ("Escape", "Escape", 27, ""), "tab": ("Tab", "Tab", 9, ""), "space": (" ", "Space", 32, " "),
        "left": ("ArrowLeft", "ArrowLeft", 37, ""), "up": ("ArrowUp", "ArrowUp", 38, ""), "right": ("ArrowRight", "ArrowRight", 39, ""),
        "down": ("ArrowDown", "ArrowDown", 40, ""), "pageup": ("PageUp", "PageUp", 33, ""), "pagedown": ("PageDown", "PageDown", 34, ""),
        "home": ("Home", "Home", 36, ""), "end": ("End", "End", 35, ""), "delete": ("Delete", "Delete", 46, ""), "backspace": ("Backspace", "Backspace", 8, ""),
        **{f"f{n}": (f"F{n}", f"F{n}", 111 + n, "") for n in range(1, 13)}}
OTHER = {"esc": "escape", "return": "enter", "pgup": "pageup", "pgdn": "pagedown", "del": "delete"}


def _here(ctx, chrome) -> web.Page:
    """Karta makra; na stronie z oknem makr odmawia."""
    page = web._page(ctx, chrome)
    page.find(do="list", limit=0)
    return page


def _mine(ctx) -> Own:
    web._ask(ctx)
    return web._browser(ctx, "mine")


# --- karty ----------------------------------------------------------------

@MODULE.block("my_open", "Otwórz stronę (wtyczka)", f"Opens a web page {MINE}. The my_* blocks after it work in this tab. where=back: a new tab that stays in the background.",
              help="Otwiera stronę w Twojej przeglądarce i czeka, aż się wczyta. Następne klocki wtyczki pracują w tej karcie.\n\n"
                   "Karta w tle nie zasłania tego, co właśnie oglądasz, a klocki i tak w niej działają. Makro, które ma pracować na karcie już "
                   "otwartej, nie potrzebuje tego klocka: bierze tę, którą widać.\n\n"
                   "Przykład: „Zbierz linki (wtyczka)” daje listę linków, a ten klocek w ramce „Dla każdego” otwiera w tle każdy z nich: {item.url}.",
              gives=Gives("strona", "text", "Rozdział 1 - Moja powieść", auto=False), kind="extension",
              address=text("Adres strony"),
              where=choice("Gdzie", {"new": "w nowej karcie", "back": "w nowej karcie w tle", "same": "w tej samej karcie"}, "new"),
              timeout=number("Ile sekund czekać na stronę", 30, advanced=True))
def my_open(ctx, address, where, timeout):
    url = web._address(str(address))
    with _mine(ctx) as chrome:
        page = chrome.open(url, _here(ctx, chrome) if where == "same" else None, timeout, active=where != "back")
        ctx.shared["tab"] = page.id
        page.loaded(timeout)
        return web._finish(ctx, page)


@MODULE.block("my_tabs", "Lista kart (wtyczka)", f"Lists the open tabs {MINE}, in the order of the tab bar, as records with id, title and url. For an each loop with my_tab and {{item.id}}. "
              "begin=here: from the current tab to the end of its window's tab bar; after: the same without the current one.",
              help="Daje listę kart otwartych w Twojej przeglądarce, w kolejności z paska: id, tytuł i adres każdej.\n\n"
                   "Służy do pętli „Dla każdego”. Stron samej przeglądarki, np. ustawień, na liście nie ma. "
                   "„Od bieżącej” bierze kartę, w której pracuje makro, a na początku tę, którą widać, i wszystkie na prawo od niej w tym samym oknie.\n\n"
                   "Przykład: zbierz karty ze słowem „przepis” w tytule, a w ramce „Dla każdego” przechodź do nich klockiem „Przejdź do karty (wtyczka)” z {item.id}.",
              gives=Gives("karty", "rows", "id, title: Zdjęcie 1, url"), kind="extension", can_try=True,
              filter=text("Tylko karty, które mają w tytule albo adresie (puste = wszystkie)", ""),
              begin=choice("Od której karty", {"all": "wszystkie, ze wszystkich okien", "here": "od bieżącej do końca paska", "after": "od następnej do końca paska"}, "all"))
def my_tabs(ctx, filter, begin):
    if begin == "all":
        return web.browser_tabs(ctx, filter, "mine")
    wanted = str(filter).casefold().strip()
    with _mine(ctx) as chrome:
        here, tabs = _here(ctx, chrome).id, chrome.tabs()
    at = next((t for t in tabs if t["id"] == here), None)
    if at is None:
        raise ValueError("the tab this macro worked in was closed")
    row = [t for t in tabs if t["window"] == at["window"] and t["index"] >= at["index"] + (begin == "after")]
    found = [{k: t[k] for k in ("id", "title", "url")} for t in row if wanted in f"{t['title']} {t['url']}".casefold()]
    ctx.show("\n".join(f"{t['title']}\n  {t['url']}" for t in found) or "Nie ma takich kart.")
    return found


@MODULE.block("my_tab", "Przejdź do karty (wtyczka)", f"Moves to another open tab {MINE}. to=named: tab is a part of its title or address, or {{item.id}} from my_tabs. Returns its title.",
              help="Przechodzi do innej karty w Twojej przeglądarce: następnej, poprzedniej albo tej, której tytuł lub adres podasz.\n\n"
                   "Gdy następnej karty już nie ma, klocek kończy się błędem i nie wraca na początek paska. W grafie poprowadź wtedy „błąd” "
                   "do kropki „przerwij” na ramce.\n\n"
                   "Przykład: w ramce „Powtórz” zapisz obraz i przejdź do następnej karty.",
              gives=Gives("karta", "text", "Zdjęcie 2", auto=False), kind="extension",
              to=choice("Do której", {"next": "następna", "previous": "poprzednia", "named": "o tej nazwie"}, "next"),
              tab=text("Część tytułu albo adresu, albo {item.id}", ""))
def my_tab(ctx, to, tab):
    return web.go_to_tab(ctx, to, tab, "mine")


@MODULE.block("my_close", "Zamknij kartę (wtyczka)", f"Closes the tab this macro works in, {MINE}. After it the my_* blocks work in the tab that is visible.",
              help="Zamyka kartę, w której pracuje makro.\n\n"
                   "Następne klocki biorą potem kartę, którą widać. Jedynej karty w oknie nie zamyka, żeby nie zniknęło całe okno. "
                   "Zamkniętą kartę przywrócisz w przeglądarce skrótem ctrl+shift+t.\n\n"
                   "Przykład: otwórz rozdział w tle, pobierz tekst, zamknij kartę.",
              kind="extension")
def my_close(ctx):
    with _mine(ctx) as chrome:
        _here(ctx, chrome).close()
        ctx.shared.pop("tab", None)


@MODULE.block("my_page", "Dane karty (wtyczka)", f"Tells the title, the address and the selected text of the current page {MINE}, as a record.",
              help="Oddaje tytuł i adres karty, w której pracuje makro, oraz tekst, który masz na niej zaznaczony.\n\n"
                   "Nic nie klika i nie zmienia schowka. Gdy nic nie zaznaczysz, zaznaczony tekst jest pusty.\n\n"
                   "Przykład: zaznacz fragment strony, a makro dopisze go razem z adresem do pliku z notatkami.",
              gives=Gives("dane", "record", "title: Zdjęcie 1, url: https://…"), kind="extension", can_try=True,
              outputs={"title": "tytuł", "url": "adres", "selected": "zaznaczony tekst"})
def my_page(ctx):
    with _mine(ctx) as chrome:
        page = _here(ctx, chrome)
        out = {"title": page.title(), "url": page.url(), "selected": page.selected().strip()}
    ctx.show("\n".join(filter(None, out.values())))
    return out


@MODULE.block("my_history", "Wstecz albo odśwież (wtyczka)", f"Goes back, forward or reloads the current page {MINE} and waits until it loads.",
              help="Wraca do poprzedniej strony, idzie dalej albo odświeża kartę, i czeka na wczytanie.\n\n"
                   "Działa jak strzałki obok paska adresu. Gdy nie ma dokąd wrócić, klocek kończy się błędem.\n\n"
                   "Przykład: kliknij zdjęcie na liście, zapisz obraz i wróć do listy.",
              kind="extension", to=choice("Co zrobić", {"back": "wstecz", "forward": "dalej", "reload": "odśwież"}, "back"))
def my_history(ctx, to):
    with _mine(ctx) as chrome:
        page = _here(ctx, chrome)
        if not page.move(to):
            raise ValueError(f"there is no page to go {to} to")
        ctx.sleep(0.4)
        page.loaded(30)
        web._finish(ctx, page)


# --- praca na stronie -----------------------------------------------------

@MODULE.block("my_click", "Kliknij (wtyczka)", f"Like page_click, always {MINE}. {web.HOW}",
              help="Klika przycisk, link albo inny element strony w Twojej przeglądarce. Myszy nie zajmuje, a karta może być w tle.\n\n"
                   "Najłatwiej ustawić go przyciskiem „Wskaż na stronie”. Klik robi program, a nie mysz, więc nieliczne strony mogą go odrzucić; "
                   "wtedy użyj „Kliknij” z części Ekran.\n\n"
                   "Przykład: element „Następny rozdział”.",
              kind="extension",
              element=page_element(ELEMENT), nth=number(web.NTH, 0, advanced=True), timeout=number(web.WAIT, 10, advanced=True))
def my_click(ctx, element, nth, timeout):
    web.page_click(ctx, element, nth, timeout, "mine")


@MODULE.block("my_fill", "Wypełnij pole (wtyczka)", f"Like page_fill, always {MINE}. Never fills passwords. {web.HOW}",
              help="Wpisuje cały tekst w pole na stronie. Na liście rozwijanej wybiera pozycję, a pole wyboru zaznacza (tak) lub odznacza (nie).\n\n"
                   "Haseł nie wpisuje, bo w swojej przeglądarce logujesz się sam. Po wpisaniu sprawdza, czy pole przyjęło cały tekst.\n\n"
                   "Przykład: pole „Szukaj”, treść {autor}, z naciśnięciem Enter na końcu.",
              kind="extension",
              element=page_element("Pole: jego nazwa albo css:selektor"), content=long_text("Treść"), replace=flag("Zastąp to, co jest w polu", True),
              enter=flag("Naciśnij potem Enter", False), nth=number(web.NTH, 0, advanced=True), timeout=number(web.WAIT, 10, advanced=True))
def my_fill(ctx, element, content, replace, enter, nth, timeout):
    web.page_fill(ctx, element, content, replace, enter, nth, timeout, "mine")


@MODULE.block("my_key", "Klawisz na stronie (wtyczka)", f"Sends a key to the current page {MINE}: left, right, space, escape, enter, a letter, also with ctrl+, shift+ or alt+. "
              "Only the page gets it: shortcuts of the browser itself (ctrl+t) don't work.",
              help="Wysyła klawisz do strony, na przykład strzałkę w galerii zdjęć. Klawiatury nie zajmuje, a karta może być w tle.\n\n"
                   "Dostaje go tylko strona, więc skróty samej przeglądarki, jak ctrl+t, tak nie działają. Do kart i odświeżania są osobne klocki, "
                   "a do przewijania „Przewiń (wtyczka)”.\n\n"
                   "Przykład: klawisz right przechodzi do następnego zdjęcia w galerii, a escape zamyka powiększenie.",
              kind="extension", keys=text("Klawisz, np. right, escape, space, k"), times=number("Ile razy", 1))
def my_key(ctx, keys, times):
    key = _key(str(keys))
    with _mine(ctx) as chrome:
        page = _here(ctx, chrome)
        for n in range(max(0, int(times))):
            if n:
                ctx.sleep(0.15)
            page.key(**key)
        ctx.sleep(0.3)
        page.loaded(30)
        web._finish(ctx, page)


def _key(chord: str) -> dict:
    *held, last = [p.strip() for p in chord.strip().split("+")] if len(chord.strip()) > 1 else [chord.strip()]
    held, low = [h.casefold() for h in held], last.casefold()
    low = OTHER.get(low, low)
    if wrong := [h for h in held if h not in ("ctrl", "alt", "shift", "meta")] or ([last] if low not in KEYS and len(last) != 1 else []):
        raise ValueError(f"unknown key {wrong[0]!r} in {chord!r}")
    if low in KEYS:
        name, code, number_, said = KEYS[low]
    else:
        name = last.upper() if "shift" in held else last
        code = f"Key{last.upper()}" if last.isascii() and last.isalpha() else f"Digit{last}" if last.isdigit() else ""
        number_, said = ord(last.upper()) if last.isascii() and last.isalnum() else 0, name
    return {"name": name, "code": code, "number": number_, "text": said, **{k: k in held for k in ("ctrl", "alt", "shift", "meta")}}


@MODULE.block("my_scroll", "Przewiń (wtyczka)", f"Scrolls the current page {MINE}. to=bottom goes on until nothing more loads (or timeout), so a page that loads more while scrolling is complete; "
              "element: to that element.",
              help="Przewija stronę: o ekran, na górę, do wybranego elementu albo na sam dół.\n\n"
                   "„Na sam dół” czeka, aż strona doczyta kolejne części, i przewija dalej, dopóki coś przybywa albo minie podany czas. "
                   "Karta powinna być wtedy widoczna, bo w tle wiele stron niczego nie doczytuje.\n\n"
                   "Przykład: przewiń galerię na sam dół, a potem „Zbierz linki (wtyczka)”.",
              kind="extension",
              to=choice("Dokąd", {"bottom": "na sam dół, z doczytywaniem", "down": "o ekran w dół", "up": "o ekran w górę", "top": "na górę", "element": "do elementu"}, "bottom"),
              element=page_element("Do którego elementu (tylko przy „do elementu”)", ""),
              timeout=number("Najdłużej ile sekund", 60, advanced=True), nth=number(web.NTH, 0, advanced=True))
def my_scroll(ctx, to, element, timeout, nth):
    with _mine(ctx) as chrome:
        page = _here(ctx, chrome)
        if to == "element":
            web._find(ctx, page, timeout, do="read", element=element, what="text", nth=nth)
            page.scroll("element")
        elif to != "bottom":
            page.scroll(to)
        else:
            started = grown = time.monotonic()
            last = None
            while (now := time.monotonic()) - grown < 2 and now - started < timeout:
                height = page.scroll("bottom").get("height")
                if height != last:
                    last, grown = height, now
                ctx.progress(f"przewijam {now - started:.0f} s")
                ctx.sleep(0.3)
        ctx.sleep(0.3)


@MODULE.block("my_text", "Pobierz tekst (wtyczka)", f"Like page_text, always {MINE}: the main content of the page, or one element. what=link: the address instead of the text. {web.HOW}",
              help="Pobiera tekst ze strony: główną treść albo wskazany element. Może też oddać adres linku, obrazu albo to, co jest wpisane w polu.\n\n"
                   "Schowka nie rusza. Element wskazany na jednej stronie zwykle pasuje też do innych stron zbudowanych tak samo, więc nadaje się do pętli po kartach.\n\n"
                   "Przykład: wskaż nazwisko autora, a wynik {autor} podaj dalej jako nazwę folderu.",
              gives=Gives("tekst", "text", "Rozdział 1. Był ciemny…"), kind="extension", can_try=True,
              element=page_element("Element: napis albo css:selektor (puste = cała treść)", "", reads=True),
              what=choice("Co pobrać", {"text": "tekst", "link": "adres linku albo obrazu", "value": "to, co wpisane w polu"}, "text"),
              all=flag("Wszystkie pasujące, jako lista", False), nth=number(web.NTH, 0, advanced=True), timeout=number(web.WAIT, 10, advanced=True))
def my_text(ctx, element, what, all, nth, timeout):
    return web.page_text(ctx, element, what, all, nth, timeout, "mine")


@MODULE.block("my_collect", "Zbierz linki (wtyczka)", f"Collects all links or pictures of the current page {MINE}, each address once, as records with text and url (pictures also width, height). "
              "element: only inside this part of the page. For an each loop with {item.url}.",
              help="Zbiera ze strony wszystkie linki albo obrazy jako listę: opis i adres każdego, bez powtórzeń.\n\n"
                   "Możesz ograniczyć go do części strony, na przykład do spisu treści, oraz do adresów i opisów z podanym słowem. Pomija ukryte linki "
                   "i obrazy mniejsze niż 100 pikseli. Jeśli strona doczytuje się przy przewijaniu, najpierw użyj „Przewiń (wtyczka)”.\n\n"
                   "Przykład: linki ze słowem „artykuł”, najwyżej 10, a potem „Dla każdego” otwiera {item.url} i pobiera tekst.",
              gives=Gives("linki", "rows", "text: Rozdział 1, url: https://…"), kind="extension", can_try=True,
              what=choice("Co zebrać", {"links": "linki", "pictures": "obrazy"}, "links"),
              filter=text("Tylko te, które mają w opisie albo adresie (puste = wszystkie)", ""),
              element=page_element("Tylko z tej części strony: css:selektor (puste = cała strona)", "", reads=True),
              limit=number("Najwyżej ile (0 = wszystkie)", 0), timeout=number(web.WAIT, 10, advanced=True))
def my_collect(ctx, what, filter, element, limit, timeout):
    wanted = str(filter).casefold().strip()
    with _mine(ctx) as chrome:
        page, started = _here(ctx, chrome), time.monotonic()
        while True:                     # strona mogła jeszcze nie skończyć się układać
            try:
                out = page.find(do="collect", what=what, element=str(element).strip())
            except Lost:
                out = {"state": "loading"}
            if out["state"] == "bad":
                raise ValueError(f"{element!r} is not a valid css selector")
            found = [r for r in out.get("rows", []) if wanted in f"{r['text']} {r['url']}".casefold()]
            if found:
                break
            if time.monotonic() - started > timeout:
                if out["state"] == "none":
                    raise ValueError(f"there is no {str(element).strip()!r} on the page; there is: {'; '.join(out['near'])}")
                if out["state"] == "loading":
                    raise ValueError("the page did not stop loading")
                break
            ctx.sleep(0.3)
    found = found[:int(limit)] if limit > 0 else found
    ctx.show("\n".join(f"{r['text'] or '(bez opisu)'}\n  {r['url']}" for r in found) or "Nic takiego tu nie ma.")
    return found


@MODULE.block("my_image", "Zapisz obraz (wtyczka)", f"Like page_image, always {MINE}: saves the picture as a file in its original quality. Without element: the biggest picture on the page.",
              help="Zapisuje obraz ze strony do pliku w oryginalnej jakości i oddaje jego ścieżkę, nazwę oraz rozmiar.\n\n"
                   "Bez wskazania bierze największy obraz na stronie. Istniejącego pliku nigdy nie nadpisuje, tylko dopisuje numer. "
                   "Korzysta z Twojego zalogowania, więc działa też tam, gdzie obraz widać dopiero po zalogowaniu.\n\n"
                   "Przykład: na każdej karcie zapisz największy obraz do folderu ~/zdjecia.",
              gives=Gives("obraz", "record", "path: /home/jan/Obrazy/kot.jpg, width: 474"), kind="extension",
              element=page_element("Obraz: jego opis albo css:selektor (puste = największy)", "", reads=True),
              to=folder("Folder na obraz (puste = folder silnika)", ""), nth=number(web.NTH, 0, advanced=True),
              timeout=number(web.WAIT, 10, advanced=True),
              outputs={"path": ("ścieżka", "file"), "name": "nazwa pliku", "width": ("szerokość", "number"), "height": ("wysokość", "number")})
def my_image(ctx, element, to, nth, timeout):
    return web.page_image(ctx, element, to, nth, timeout, "mine")


@MODULE.block("my_exists", "Czy jest na stronie? (wtyczka)", f"Answers yes or no: is this element on the current page {MINE}? Doesn't wait unless timeout is given. {web.HOW}",
              help="Sprawdza, czy element jest teraz na stronie, i wychodzi przez „tak” albo „nie”.\n\n"
                   "Brak elementu to tutaj zwykła odpowiedź, a nie błąd. Domyślnie nie czeka; gdy strona pokazuje coś z opóźnieniem, wpisz, ile sekund dać jej na to.\n\n"
                   "Przykład: jeśli na stronie jest „Następny rozdział”, kliknij go, a jeśli nie, przerwij pętlę.",
              kind="logic", exits={"yes": "tak", "no": "nie"}, gives=Gives("jest", "yes_no", "yes"), can_try=True,
              element=page_element(ELEMENT), timeout=number("Ile sekund czekać, aż się pojawi", 0))
def my_exists(ctx, element, timeout):
    if not str(element).strip():
        raise ValueError("give element: what to look for")
    with _mine(ctx) as chrome:
        page, started = web._page(ctx, chrome), time.monotonic()
        while True:
            try:
                out = page.find(do="exists", element=str(element))
                if out["state"] == "bad":
                    raise ValueError(f"{element!r} is not a valid css selector")
                if out["found"]:
                    return "yes"
                loading = False
            except Lost:
                loading = True
            if time.monotonic() - started > max(timeout, 10 if loading else 0):
                return "no"
            ctx.sleep(0.3)


@MODULE.block("my_wait", "Czekaj na stronie (wtyczka)", f"Like page_wait, always {MINE}. until: appears; gone; enabled (a greyed-out button becomes active). {web.HOW}",
              help="Czeka, aż coś na stronie się pojawi, zniknie albo przestanie być wyszarzone.\n\n"
                   "Wstaw go po kliknięciu, które uruchamia dłuższą pracę strony. Na zwykłe wczytanie inne klocki czekają same.\n\n"
                   "Przykład: czekaj, aż przycisk „Pobierz” będzie aktywny.",
              kind="wait",
              until=choice("Aż", {"appears": "element się pojawi", "gone": "element zniknie", "enabled": "wyszarzony element się uaktywni"}, "appears"),
              element=page_element(ELEMENT), nth=number(web.NTH, 0, advanced=True), timeout=number("Najdłużej ile sekund", 60))
def my_wait(ctx, until, element, nth, timeout):
    web.page_wait(ctx, until, element, nth, timeout, "mine")
