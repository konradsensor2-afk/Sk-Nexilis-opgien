"""SK nexilis - AWIZACJE (wysylanie) i OCHRONA (odbior). Wspolny backend dla obu programow.

Awizacje.exe  -> launch('awizacje'): formularz, wysylka e-mailem przez Gmail (SMTP), lista wyslanych.
Ochrona.exe   -> launch('ochrona'):  pobieranie awizacji z Gmail (IMAP) co 15 s, wjazd / wyjazd, raporty.

Kazdy program ma WLASNE ustawienia Gmail (zwykle dzialaja na roznych komputerach i roznych kontach).
Haslo aplikacji Google jest szyfrowane mechanizmem Windows (DPAPI) - nie lezy w pliku jawnym tekstem.
"""
import base64
import email
import imaplib
import json
import os
import re
import smtplib
import socket
import sys
import threading
import uuid
from datetime import datetime
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path

BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
DATA = Path(os.environ.get('APPDATA', Path.home() / '.config')) / 'SKnexilis'
AWI = DATA / 'Awizacje' / 'awizacje.json'
OCH = DATA / 'Ochrona' / 'awizacje.json'
STATE = DATA / 'Ochrona' / 'stan.json'
SUBJECT_TAG = '[SK-AWIZACJA]'
JSON_START = '-----SK-AWIZACJA-JSON-----'
JSON_END = '-----KONIEC-----'
DB_LOCK = threading.RLock()
KEEP_OCHRONA = ('status_ochrona', 'wjazd', 'wyjazd', 'historia', 'odebrano', 'od')


def now_txt():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def read(p, default):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception:
        return default


def write(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(p)


# ---------- szyfrowanie hasla (Windows DPAPI, tylko dla biezacego uzytkownika Windows) ----------
def _dpapi(data, protect):
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp = BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0x01, ctypes.byref(out)):
        raise OSError('DPAPI')
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def protect(text):
    if os.name == 'nt':
        try:
            return {'password_dpapi': base64.b64encode(_dpapi(text.encode('utf-8'), True)).decode()}
        except Exception:
            pass
    return {'password': text}


def unprotect(cfg):
    if cfg.get('password_dpapi'):
        try:
            return _dpapi(base64.b64decode(cfg['password_dpapi']), False).decode('utf-8')
        except Exception:
            return ''
    return cfg.get('password') or cfg.get('app_password') or ''


def friendly(e):
    s = str(e)
    if isinstance(e, (imaplib.IMAP4.error, smtplib.SMTPAuthenticationError)) or 'AUTHENTICATIONFAILED' in s or 'Username and Password' in s:
        return 'Gmail odrzucił logowanie. Sprawdź adres i HASŁO APLIKACJI Google (nie zwykłe hasło) oraz czy IMAP jest włączony.'
    if isinstance(e, (socket.gaierror, socket.timeout, TimeoutError, ConnectionError, OSError)):
        return 'Brak połączenia z Gmail (sprawdź internet / zaporę sieciową).'
    return s or e.__class__.__name__


def parse_date(s):
    s = str(s or '').strip()
    for f in ('%Y-%m-%d', '%d.%m.%Y'):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def mail_text(a):
    rej = a.get('rejestracja') or '—'
    lines = [
        'AWIZACJA WJAZDU – SK nexilis',
        f"Numer: {a.get('numer', '')}",
        f"Typ: {a.get('typ', '')}",
        f"Osoba: {a.get('imie', '')}" + (f" ({a.get('firma')})" if a.get('firma') else ''),
        f"Przepustka: {a.get('rodzaj_przepustki', '')} {a.get('przepustka', '')}".rstrip(),
        f"Pojazd: {rej} {a.get('model', '')} {a.get('kolor', '')}".rstrip(),
        f"Termin: {a.get('data_od', '')} {a.get('godzina_od', '')} – {a.get('data_do', '')} {a.get('godzina_do', '')} ({a.get('okres', '')})",
        f"Cel wizyty: {a.get('cel', '')}  Miejsce: {a.get('miejsce', '')}",
        f"Osoba kontaktowa: {a.get('kontakt', '')} {a.get('telkontakt', '')}".rstrip(),
        f"Wydana przez: {a.get('wydana_przez', '')}",
        f"Uprawnienia: {', '.join(a.get('uprawnienia') or []) or '—'}",
        f"Załączniki: {', '.join(a.get('zalaczniki_nazwy') or []) or '—'}",
        f"Uwagi: {a.get('uwagi', '')}",
        f"Nadawca: {a.get('nadawca', '')}",
        '',
        'Dane dla programu OCHRONA (nie edytuj poniżej):',
        JSON_START,
        json.dumps(a, ensure_ascii=False, indent=1),
        JSON_END,
    ]
    return '\n'.join(lines)


def parse_mail(msg):
    body = ''
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_type() == 'text/plain':
            try:
                body = part.get_payload(decode=True).decode(part.get_content_charset() or 'utf-8', 'replace')
                break
            except Exception:
                pass
    if JSON_START in body:
        body = body.split(JSON_START, 1)[1].split(JSON_END, 1)[0]
    try:
        a = json.loads(body.strip())
        return a if isinstance(a, dict) else None
    except Exception:
        return None


def ochrona_status(a):
    """Status po stronie Ochrony; zgodnosc ze starymi danymi (pole 'status')."""
    s = a.get('status_ochrona')
    if s:
        return s
    old = a.get('status', '')
    return 'Na zakładzie' if old == 'Na zakładzie' else 'Wyjechał' if old == 'Poza zakładem' else 'Oczekuje'


class Api:
    """Metody publiczne wywoluje JavaScript (pywebview.api.*). Atrybuty z '_' nie sa udostepniane."""

    def __init__(self, mode):
        self.mode = mode
        self._window = None
        self._fetch_lock = threading.Lock()
        self._cfg_path = DATA / ('Ochrona' if mode == 'ochrona' else 'Awizacje') / 'gmail.json'

    # ---------- ustawienia ----------
    def _cfg(self):
        cfg = read(self._cfg_path, None)
        if cfg is None and self.mode == 'ochrona':  # migracja: starsza wersja trzymala wszystko w Awizacje/gmail.json
            cfg = read(DATA / 'Awizacje' / 'gmail.json', {})
        return cfg or {}

    def _people(self, c=None):
        """Lista uprawnionych komputerow Awizacji (Ochrona): [{'email','nazwa'}], razem ze starszym polem 'allowed'."""
        c = c if c is not None else self._cfg()
        out, seen = [], set()
        for p in (c.get('uprawnieni') or []):
            e = str(p.get('email', '')).strip().lower()
            if e and e not in seen:
                seen.add(e); out.append({'email': e, 'nazwa': str(p.get('nazwa', '')).strip()})
        for e in (c.get('allowed') or '').replace(';', ',').split(','):
            e = e.strip().lower()
            if e and e not in seen:
                seen.add(e); out.append({'email': e, 'nazwa': ''})
        return out

    def _ochrona_emails(self, c=None):
        c = c if c is not None else self._cfg()
        return [x.strip().lower() for x in (c.get('recipients') or '').replace(';', ',').split(',') if x.strip()]

    def get_config(self):
        c = self._cfg()
        return {'email': c.get('email', ''), 'recipients': c.get('recipients', ''), 'nadawca': c.get('nadawca', ''),
                'uprawnieni': self._people(c), 'has_password': bool(unprotect(c)), 'mode': self.mode,
                'data_dir': str(DATA)}

    def save_config(self, cfg):
        old = self._cfg()
        pwd = (cfg.get('password') or '').replace(' ', '').strip() or unprotect(old)
        new = {k: (cfg.get(k) or '').strip() for k in ('email', 'recipients', 'nadawca')}
        if 'uprawnieni' in cfg:
            new['uprawnieni'] = self._people({'uprawnieni': cfg.get('uprawnieni') or []})
        elif old.get('uprawnieni') or old.get('allowed'):
            new['uprawnieni'] = self._people(old)
        new.update(protect(pwd) if pwd else {})
        write(self._cfg_path, new)
        return {'ok': True}

    def test_connection(self):
        """Sprawdza wysylanie (SMTP) i odbior (IMAP - awizacje w Ochronie, czat w obu programach)."""
        c = self._cfg()
        user, pwd = c.get('email', ''), unprotect(c)
        if not user or not pwd:
            return {'ok': False, 'error': 'Wpisz adres Gmail i hasło aplikacji.'}
        try:
            m = imaplib.IMAP4_SSL('imap.gmail.com', 993, timeout=20)
            m.login(user, pwd)
            m.logout()
            with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=20) as srv:
                srv.login(user, pwd)
            return {'ok': True}
        except Exception as e:
            return {'ok': False, 'error': friendly(e)}

    def _save_dir(self):
        docs = Path.home() / 'Documents'
        return (docs if docs.exists() else Path.home()) / 'SK nexilis - zapisy'

    def save_file(self, name, text):
        """Zapis dnia do Excela (CSV ze srednikami, UTF-8 z BOM - Excel otwiera polskie znaki)."""
        try:
            safe = re.sub(r'[^\w\-. ]', '_', str(name or ''))[:120].strip() or 'zapis.csv'
            folder = self._save_dir()
            folder.mkdir(parents=True, exist_ok=True)
            p = folder / safe
            p.write_text(str(text or ''), encoding='utf-8-sig')
            return {'ok': True, 'path': str(p)}
        except Exception as e:
            return {'ok': False, 'error': str(e)}

    def open_folder(self):
        folder = self._save_dir()
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == 'nt':
            os.startfile(str(folder))
        return {'ok': True, 'path': str(folder)}

    def close(self):
        if self._window:
            self._window.destroy()
        return True

    # ---------- AWIZACJE (wysylanie) ----------
    def list_awizacje(self):
        return read(AWI, [])

    def _send(self, a, att=None):
        c = self._cfg()
        user, pwd, to = c.get('email', ''), unprotect(c), c.get('recipients', '')
        if not (user and pwd and to):
            raise RuntimeError('Brak ustawień Gmail (adres, hasło aplikacji, e-mail ochrony) – kliknij USTAWIENIA.')
        m = EmailMessage()
        m['Subject'] = f"{SUBJECT_TAG} {a.get('numer', '')} {a.get('imie', '')} {a.get('rejestracja', '')}".strip()
        m['From'] = user
        m['To'] = ', '.join(x.strip() for x in to.replace(';', ',').split(',') if x.strip())
        m.set_content(mail_text(a), charset='utf-8')
        for f in att or []:
            main_t, _, sub_t = (f.get('typ') or 'application/octet-stream').partition('/')
            m.add_attachment(base64.b64decode(f['dane']), maintype=main_t or 'application', subtype=sub_t or 'octet-stream',
                             filename=f.get('nazwa') or 'zalacznik')
        with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=25) as s:
            s.login(user, pwd)
            s.send_message(m)

    def send_awizacja(self, a):
        a = {k: (v.strip() if isinstance(v, str) else v) for k, v in dict(a or {}).items()}
        att = [f for f in (a.pop('zalaczniki', None) or []) if isinstance(f, dict) and f.get('dane')]
        try:
            size = sum(len(base64.b64decode(f['dane'])) for f in att)
        except Exception:
            return {'ok': False, 'saved': False, 'error': 'Nie udało się odczytać załącznika.'}
        if size > 10 * 1024 * 1024:
            return {'ok': False, 'saved': False, 'error': 'Załączniki razem mogą mieć najwyżej 10 MB.'}
        if att:
            a['zalaczniki_nazwy'] = [f.get('nazwa', '') for f in att]
        if not a.get('imie'):
            return {'ok': False, 'saved': False, 'error': 'Wpisz imię i nazwisko.'}
        if not parse_date(a.get('data_od')):
            return {'ok': False, 'saved': False, 'error': 'Wpisz datę przyjazdu.'}
        t = datetime.now()
        a.update(id=str(uuid.uuid4()), numer='AW/' + t.strftime('%Y%m%d/%H%M%S'), utworzono=now_txt(),
                 nadawca=self._cfg().get('nadawca', ''))
        a.setdefault('data_do', a['data_od'])
        return self._store_and_send(a, new=True, att=att)

    def _store_and_send(self, a, new, att=None):
        try:
            payload = {k: v for k, v in a.items() if k not in ('status', 'blad', 'wyslano')}
            self._send(payload, att)
            a.update(status='Wysłana', wyslano=now_txt(), blad='')
            ok, err = True, ''
        except Exception as e:
            a.update(status='Błąd wysyłki', blad=friendly(e))
            ok, err = False, friendly(e)
        with DB_LOCK:
            rows = read(AWI, [])
            if new:
                rows.insert(0, a)
            else:
                rows = [a if r.get('id') == a['id'] else r for r in rows]
            write(AWI, rows)
        return {'ok': ok, 'saved': True, 'error': err, 'record': a}

    def resend(self, id_):
        rec = next((r for r in read(AWI, []) if r.get('id') == id_), None)
        if not rec:
            return {'ok': False, 'error': 'Nie znaleziono awizacji.'}
        return self._store_and_send(rec, new=False)

    def delete_awizacje(self, ids):
        ids = set(ids or [])
        with DB_LOCK:
            rows = [r for r in read(AWI, []) if r.get('id') not in ids]
            write(AWI, rows)
        return {'ok': True}

    # ---------- OCHRONA (odbior) ----------
    def list_ochrona(self):
        rows = read(OCH, [])
        for r in rows:
            r['status_ochrona'] = ochrona_status(r)
        return rows

    def get_status(self):
        st = read(self._state_path(), {})
        return {'last_check': st.get('last_check', ''), 'last_error': st.get('last_error', ''),
                'configured': bool(self._cfg().get('email') and unprotect(self._cfg()))}

    def fetch_gmail(self):
        """Ochrona: jedno logowanie do Gmail - nowe awizacje i wiadomosci czatu."""
        if self.mode != 'ochrona':
            return self.fetch_chat()
        return self._guarded(self._fetch)

    def fetch_chat(self):
        """Awizacje: odbior wiadomosci czatu od ochrony."""
        if self.mode == 'ochrona':
            return self.fetch_gmail()
        return self._guarded(self._fetch)

    def _guarded(self, fn):
        if not self._fetch_lock.acquire(blocking=False):
            return {'ok': True, 'added': 0, 'chat_new': 0, 'busy': True}
        try:
            return fn()
        except Exception as e:
            st = read(self._state_path(), {})
            st.update(last_check=now_txt(), last_error=friendly(e))
            write(self._state_path(), st)
            return {'ok': False, 'error': friendly(e)}
        finally:
            self._fetch_lock.release()

    def _state_path(self):
        return STATE if self.mode == 'ochrona' else DATA / 'Awizacje' / 'stan.json'

    @staticmethod
    def _collect(m, uv, st, tag, key, allowed):
        last = st.get(key, 0) if st.get('uidvalidity') == uv else 0
        crit = ['SUBJECT', f'"{tag}"']
        if last:
            crit = ['UID', f'{last + 1}:*'] + crit
        _, data = m.uid('SEARCH', None, *crit)
        uids = sorted(int(x) for x in (data[0] or b'').split() if int(x) > last)
        if not last:
            uids = uids[-300:]  # pierwsze uruchomienie: ostatnie 300 wiadomosci
        got = []
        for u in uids:
            _, parts = m.uid('FETCH', str(u), '(BODY.PEEK[])')
            raw = next((p[1] for p in parts or [] if isinstance(p, tuple)), None)
            last = max(last, u)
            if not raw:
                continue
            msg = email.message_from_bytes(raw)
            sender = parseaddr(msg.get('From', ''))[1].lower()
            if allowed and sender not in allowed:
                continue
            a = parse_mail(msg)
            if a:
                got.append((a, sender))
        st[key] = last
        return got

    def _fetch(self):
        c = self._cfg()
        user, pwd = c.get('email', ''), unprotect(c)
        if not user or not pwd:
            return {'ok': False, 'error': 'Ustaw konto Gmail (USTAWIENIA).', 'not_configured': True}
        if self.mode == 'ochrona':
            allowed = {p['email'] for p in self._people(c)}
        else:
            allowed = set(self._ochrona_emails(c))  # czat w Awizacjach przyjmujemy tylko od ochrony
        st = read(self._state_path(), {})
        m = imaplib.IMAP4_SSL('imap.gmail.com', 993, timeout=25)
        try:
            m.login(user, pwd)
            m.select('INBOX', readonly=True)
            uv = (m.response('UIDVALIDITY')[1] or [b'0'])[0]
            uv = int(uv) if uv and str(uv, 'ascii', 'ignore').isdigit() else 0
            got_aw = self._collect(m, uv, st, 'SK-AWIZACJA', 'last_uid', allowed) if self.mode == 'ochrona' else []
            got_chat = self._collect(m, uv, st, 'SK-CZAT', 'chat_last_uid', allowed)
        finally:
            try:
                m.logout()
            except Exception:
                pass
        added, updated, new_ids = 0, 0, []
        if got_aw:
            with DB_LOCK:
                rows = read(OCH, [])
                by_id = {r.get('id'): r for r in rows}
                for a, sender in got_aw:
                    if a.get('typ') == 'czat':
                        continue
                    a.pop('status', None)
                    a.pop('blad', None)
                    a['id'] = a.get('id') or str(uuid.uuid4())
                    cur = by_id.get(a['id'])
                    if cur:
                        cur.update({k: v for k, v in a.items() if k not in KEEP_OCHRONA})
                        updated += 1
                    else:
                        a.update(status_ochrona='Oczekuje', odebrano=now_txt(), od=sender, historia=[])
                        rows.append(a)
                        by_id[a['id']] = a
                        new_ids.append(a['id'])
                        added += 1
                write(OCH, rows)
        chat_new = self._merge_chat(got_chat, user)
        st.update(uidvalidity=uv, last_check=now_txt(), last_error='')
        write(self._state_path(), st)
        return {'ok': True, 'added': added, 'updated': updated, 'new_ids': new_ids, 'chat_new': chat_new}

    # ---------- CZAT (Awizacje <-> Ochrona, przez Gmail) ----------
    def _chat_path(self):
        return DATA / ('Ochrona' if self.mode == 'ochrona' else 'Awizacje') / 'czat.json'

    def _merge_chat(self, got, me):
        if not got:
            return 0
        n = 0
        with DB_LOCK:
            rows = read(self._chat_path(), [])
            ids = {r.get('id') for r in rows}
            for a, sender in got:
                if a.get('typ') != 'czat' or not a.get('tekst') or a.get('id') in ids or sender == (me or '').lower():
                    continue
                rows.append({'id': a.get('id') or str(uuid.uuid4()), 'kierunek': 'in', 'kontakt': sender,
                             'nazwa': str(a.get('nazwa') or sender)[:80], 'tekst': str(a.get('tekst'))[:2000],
                             'czas': a.get('czas') or now_txt(), 'odebrano': now_txt(), 'ref': a.get('ref'), 'przeczytana': False})
                ids.add(a.get('id'))
                n += 1
            write(self._chat_path(), rows[-2000:])
        return n

    def list_chat(self):
        return read(self._chat_path(), [])

    def mark_chat_read(self, contact):
        contact = (contact or '').lower()
        with DB_LOCK:
            rows = read(self._chat_path(), [])
            for r in rows:
                if r.get('kierunek') == 'in' and (not contact or r.get('kontakt') == contact):
                    r['przeczytana'] = True
            write(self._chat_path(), rows)
        return {'ok': True}

    def send_chat(self, to, text, ref=None):
        text = str(text or '').strip()[:2000]
        if not text:
            return {'ok': False, 'error': 'Wpisz wiadomość.'}
        c = self._cfg()
        user, pwd = c.get('email', ''), unprotect(c)
        if not user or not pwd:
            return {'ok': False, 'error': 'Ustaw konto Gmail (USTAWIENIA).'}
        if self.mode == 'ochrona':
            targets = [t.strip().lower() for t in (to if isinstance(to, list) else [to]) if t and str(t).strip()]
            if targets == ['*']:
                targets = [p['email'] for p in self._people(c)]
        else:
            targets = self._ochrona_emails(c)
        if not targets:
            return {'ok': False, 'error': 'Brak odbiorcy (ustaw e-mail ochrony / listę komputerów Awizacji).'}
        nazwa = c.get('nadawca') or ('Ochrona' if self.mode == 'ochrona' else user)
        msg_d = {'typ': 'czat', 'id': str(uuid.uuid4()), 'od': user, 'nazwa': nazwa, 'tekst': text, 'czas': now_txt(),
                 'ref': ref if isinstance(ref, dict) else None}
        rec = {'id': msg_d['id'], 'kierunek': 'out', 'kontakt': ('*' if self.mode == 'ochrona' and to in ('*', ['*']) else
                                                                  targets[0] if self.mode == 'ochrona' else 'ochrona'),
               'do': targets, 'nazwa': nazwa, 'tekst': text, 'czas': msg_d['czas'], 'ref': msg_d['ref']}
        try:
            m = EmailMessage()
            m['Subject'] = f'[SK-CZAT] {nazwa}'
            m['From'] = user
            m['To'] = ', '.join(targets)
            body = [f'Wiadomość z programu SK nexilis ({"Ochrona" if self.mode == "ochrona" else "Awizacje"})', f'Od: {nazwa}', '', text, '',
                    JSON_START, json.dumps(msg_d, ensure_ascii=False, indent=1), JSON_END]
            m.set_content('\n'.join(body), charset='utf-8')
            with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=25) as srv:
                srv.login(user, pwd)
                srv.send_message(m)
            ok, err = True, ''
        except Exception as e:
            ok, err = False, friendly(e)
            rec['blad'] = err
        with DB_LOCK:
            rows = read(self._chat_path(), [])
            rows.append(rec)
            write(self._chat_path(), rows[-2000:])
        return {'ok': ok, 'error': err, 'record': rec}

    def set_status(self, id_, action):
        with DB_LOCK:
            rows = read(OCH, [])
            a = next((r for r in rows if r.get('id') == id_), None)
            if not a:
                return {'ok': False, 'error': 'Nie znaleziono awizacji.'}
            cur = ochrona_status(a)
            if action == 'wjazd':
                if cur == 'Na zakładzie':
                    return {'ok': False, 'error': 'Ta osoba / pojazd jest już na zakładzie.'}
                a.update(status_ochrona='Na zakładzie', wjazd=now_txt(), wyjazd='')
            elif action == 'wyjazd':
                if cur != 'Na zakładzie':
                    return {'ok': False, 'error': 'Najpierw zarejestruj wjazd.'}
                a.update(status_ochrona='Wyjechał', wyjazd=now_txt())
            else:
                return {'ok': False, 'error': 'Nieznana operacja.'}
            a.setdefault('historia', []).append({'czas': now_txt(), 'akcja': action})
            write(OCH, rows)
            return {'ok': True, 'record': a}

    def delete_ochrona(self, ids):
        ids = set(ids or [])
        with DB_LOCK:
            write(OCH, [r for r in read(OCH, []) if r.get('id') not in ids])
        return {'ok': True}


def launch(mode):
    import webview
    (DATA / 'Awizacje').mkdir(parents=True, exist_ok=True)
    (DATA / 'Ochrona').mkdir(parents=True, exist_ok=True)
    api = Api(mode)
    page = 'ochrona.html' if mode == 'ochrona' else 'awizacje.html'
    file = BASE / 'ui' / page
    if not file.exists():
        file = BASE / page
    if not file.exists():
        raise FileNotFoundError(f'Nie znaleziono strony {page} w katalogu ui ani obok programu.')
    title = 'SK nexilis – ' + ('OCHRONA' if mode == 'ochrona' else 'AWIZACJE')
    win = webview.create_window(title, file.as_uri(), js_api=api, width=1366, height=820, min_size=(1000, 640),
                                maximized=True, background_color='#f3f5f8')
    api._window = win
    icon = BASE / 'assets' / 'sk.ico'
    try:
        webview.start(debug=False, icon=str(icon) if icon.exists() else None)
    except TypeError:  # starsze pywebview bez parametru icon (na Windows ikona i tak pochodzi z pliku EXE)
        webview.start(debug=False)


if __name__ == '__main__':
    launch(sys.argv[1] if len(sys.argv) > 1 else 'awizacje')
