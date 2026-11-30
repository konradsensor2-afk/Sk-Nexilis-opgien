# SK nexilis – AWIZACJE + OCHRONA (Windows, 32-bit)

Dwa osobne programy (Python + pywebview, interfejs HTML), budowane automatycznie na GitHub Actions:

- **Awizacje.exe** – dwa widoki: FORMULARZ AWIZACJI i PANEL ROZBUDOWANY (typ, dane osoby, okres, przepustka z uprawnieniami, załączniki PDF/JPG/PNG do 10 MB wysyłane w e-mailu, lista wysłanych). Formularz awizacji (osoba, przepustka, pojazd, termin), wysyłka e-mailem do ochrony przez Gmail, lista „Moje awizacje”, druk, „Użyj jako wzór”, ponowna wysyłka. Program podpowiada osoby, firmy i auta z wcześniejszych awizacji.
- **Ochrona.exe** – co 15 s sprawdza skrzynkę Gmail ochrony, sygnał dźwiękowy przy nowej awizacji, zakładki DZIŚ / DO 7 DNI / DŁUGOTERMINOWE / NA ZAKŁADZIE / WSZYSTKIE / ARCHIWUM, rejestracja WJAZDU i WYJAZDU, licznik aut i osób na zakładzie, raport dnia i eksport listy do PDF.

Podgląd: `docs/podglad_ochrona.png`, `docs/podglad_awizacje.png`, `docs/podglad_panel_rozbudowany.png`.

W obu programach:
- **Podgląd awizacji** – przycisk 👁 Podgląd albo podwójne kliknięcie w wiersz.
- **Wydruk / PDF awizacji** – karta z sekcjami: Dane kierowcy / osoby, Dane pojazdu, Szczegóły awizacji (w oknie drukowania wybierz „Microsoft Print to PDF”).
- **📅 Zapis dnia** – wszystkie awizacje z wybranego dnia jako PDF albo plik do Excela (`Dokumenty\SK nexilis - zapisy`).
- **Zaznaczanie** – pola wyboru przy wierszach (i „zaznacz wszystkie” w nagłówku) → **Usuń zaznaczone**.

## Budowanie EXE
1. Wgraj całą zawartość tego folderu do **głównego katalogu** repozytorium (foldery `.github`, `ui`, `assets` i pliki `.py` mają być na samej górze).
2. Zakładka **Actions** → **Build SK nexilis EXE (32-bit x86)** uruchamia się sama po każdym commicie (albo *Run workflow*).
3. Po zielonym ✔ pobierz artefakt **SK-nexilis-Windows-EXE-32bit** – w środku `Ochrona.exe` i `Awizacje.exe` z ikoną SK nexilis.

Na komputerach nie trzeba instalować Pythona. Potrzebny jest WebView2 (jest w aktualnym Windows 10/11).

## Pierwsze uruchomienie – kilka komputerów z Awizacjami + Ochrona
Wszystko idzie przez Gmail, więc komputery nie muszą być w jednej sieci.

**Każdy komputer z Awizacjami** (np. trzy) – okno Ustawienia otwiera się samo:
1. Twój e-mail (Gmail tego komputera),
2. e-mail ochrony,
3. hasło aplikacji Google do Twojego e-maila (bez niego Google nie pozwala programom wysyłać poczty),
4. opcjonalnie nazwa, np. „Logistyka”.

**Ochrona** – Ustawienia: e-mail ochrony, hasło aplikacji, a w liście **Komputery z programem Awizacje** dopisz e-maile wszystkich komputerów (z nazwą). Ochrona przyjmuje awizacje i czat tylko z tych adresów.

Hasło aplikacji: Konto Google → Bezpieczeństwo → Weryfikacja dwuetapowa → **Hasła aplikacji**. Włącz IMAP w Gmailu (Ustawienia → Przekazywanie i POP/IMAP). Hasło jest zapisywane zaszyfrowane (Windows DPAPI).

## Czat
- **Awizacje**: przycisk **💬 Czat z ochroną**; przy awizacji **💬 Zapytaj** – wiadomość z odnośnikiem do tej awizacji.
- **Ochrona**: przycisk **💬 Czat** – osobna rozmowa z każdym komputerem albo **📢 Do wszystkich**; w szczegółach awizacji **💬 Napisz do nadawcy**.
- Nowe wiadomości: sygnał dźwiękowy i czerwona liczba na przycisku. Programy sprawdzają pocztę co 15 s, więc wiadomość dochodzi w kilkanaście–kilkadziesiąt sekund.

## Dane
`%APPDATA%\SKnexilis\` – `Awizacje\awizacje.json`, `Awizacje\gmail.json`, `Ochrona\awizacje.json`, `Ochrona\gmail.json`, `Ochrona\stan.json`, `Ochrona\czat.json`, `Awizacje\czat.json`, `Awizacje\stan.json`.
