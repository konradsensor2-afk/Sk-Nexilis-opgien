'use strict';
/* Wspolne funkcje Awizacji i Ochrony: karta awizacji (podglad i PDF), zapis dnia (PDF + Excel), zapis plikow. */
const SK = (() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pad = n => String(n).padStart(2, '0');
  const iso = d => `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}`;
  function pd(s){ s = String(s||'').trim(); let m;
    if ((m = s.match(/^(\d{4})-(\d{2})-(\d{2})/))) return `${m[1]}-${m[2]}-${m[3]}`;
    if ((m = s.match(/^(\d{1,2})\.(\d{1,2})\.(\d{4})/))) return `${m[3]}-${pad(m[2])}-${pad(m[1])}`; return ''; }
  const plDate = s => { const d = pd(s); return d ? d.split('-').reverse().join('.') : ''; };
  const hm = s => { const m = String(s||'').slice(10).match(/(\d{1,2}:\d{2})/); return m ? m[1] : ''; };
  const dt = s => s ? (plDate(s) + ' ' + hm(s)).trim() : '';
  const from = a => pd(a.data_od) || pd(a.odebrano) || pd(a.utworzono);
  const to = a => { const t = pd(a.data_do); return t && t >= from(a) ? t : from(a); };
  const inDay = (a, d) => from(a) <= d && d <= to(a);

  function row(label, val, cls = ''){ return `<div class="awrow"><span class="l">${esc(label)}:</span><span class="v ${cls}">${esc(val || '—')}</span></div>`; }

  /* Karta awizacji - wyglad jak na wzorze: DANE KIEROWCY / OSOBY, DANE POJAZDU, SZCZEGOLY AWIZACJI */
  function card(a, extraHtml = ''){
    const upr = (a.uprawnienia || []).join(', '), zal = (a.zalaczniki_nazwy || []).join(', ');
    return `<div class="awcard">
      <div class="awhead"><img src="../assets/logo_header.png" alt="SK nexilis"><div><h2>AWIZACJA WJAZDU</h2>
        <div class="meta">Nr ${esc(a.numer || '—')} &nbsp;•&nbsp; ${esc(a.typ || '')} &nbsp;•&nbsp; ${esc(a.okres || '')}</div></div>
        <div class="right">${a.utworzono ? 'Wystawiono: ' + esc(dt(a.utworzono)) + '<br>' : ''}${a.nadawca ? 'Awizował: ' + esc(a.nadawca) : ''}</div></div>
      <div class="awsec"><h3>👤 Dane kierowcy / osoby</h3><div class="awbody"><div>
        ${row('Imię i nazwisko', a.imie)}${row('Firma', a.firma)}${row('Telefon', a.telefon)}${row('E-mail', a.email)}
        ${row('Nr przepustki', a.przepustka, 'pass')}${row('Rodzaj przepustki', a.rodzaj_przepustki)}
      </div><img class="awimg person" src="../assets/driver.svg" alt=""></div></div>
      <div class="awsec"><h3>☷ Dane pojazdu</h3><div class="awbody"><div>
        ${row('Typ awizacji', a.typ)}${row('Numer rejestracyjny', a.rejestracja)}${row('Marka / model', a.model)}${row('Kolor', a.kolor)}
      </div><img class="awimg" src="../assets/truck.png" alt=""></div></div>
      <div class="awsec"><h3>▦ Szczegóły awizacji</h3><div class="aw4">
        ${row('Cel wizyty', a.cel)}${row('Data przyjazdu', plDate(a.data_od))}
        ${row('Miejsce / dział', a.miejsce)}${row('Godzina przyjazdu', a.godzina_od)}
        ${row('Osoba kontaktowa', a.kontakt)}${row('Data wyjazdu', plDate(a.data_do || a.data_od))}
        ${row('Telefon kontaktowy', a.telkontakt)}${row('Godzina wyjazdu', a.godzina_do)}
        <div class="awfull">${row('Uwagi', a.uwagi)}</div>
        ${upr || a.wydana_przez ? `<div>${row('Wydana przez', a.wydana_przez)}</div><div>${row('Uprawnienia', upr)}</div>` : ''}
        ${zal ? `<div class="awfull">${row('Załączniki', zal)}</div>` : ''}
      </div></div>
      ${extraHtml}
      <div class="awfoot"><span>Podpis wystawiającego: ..............................</span><span>Podpis ochrony: ..............................</span></div>
    </div>`;
  }

  /* Tabela zapisu dnia; cols = [[naglowek, funkcja(a) -> tekst, klasa?], ...] */
  function dayTable(list, cols){
    return `<table class="daytbl"><tr><th>Lp.</th>${cols.map(c => `<th>${esc(c[0])}</th>`).join('')}</tr>${
      list.map((a, i) => `<tr><td>${i + 1}</td>${cols.map(c => `<td class="${c[2] || ''}">${esc(c[1](a))}</td>`).join('')}</tr>`).join('')
      || `<tr><td colspan="${cols.length + 1}">Brak awizacji w tym dniu.</td></tr>`}</table>`;
  }
  function dayHeader(title, d, info){
    return `<div class="awcard"><div class="awhead"><img src="../assets/logo_header.png" alt="SK nexilis"><div><h2>${esc(title)}</h2>
      <div class="meta">Dzień: <b>${esc(plDate(d))}</b> ${info ? '&nbsp;•&nbsp; ' + info : ''}</div></div>
      <div class="right">Wydrukowano: ${esc(new Date().toLocaleString('pl-PL'))}</div></div></div>`;
  }
  function csv(list, cols){
    const q = v => { v = String(v ?? '').replace(/\r?\n/g, ' '); return /[;"]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
    return ['Lp.;' + cols.map(c => q(c[0])).join(';'), ...list.map((a, i) => (i + 1) + ';' + cols.map(c => q(c[1](a))).join(';'))].join('\r\n');
  }
  /* Zapis pliku: w programie -> Dokumenty\SK nexilis - zapisy, w podgladzie -> pobranie z przegladarki */
  async function saveFile(name, text, toast){
    const A = window.pywebview && window.pywebview.api;
    if (A) { const r = await A.save_file(name, text);
      if (r.ok) { toast('Zapisano: ' + r.path, 'good'); return r; } toast('Nie zapisano: ' + r.error, 'bad'); return r; }
    const url = URL.createObjectURL(new Blob(['﻿' + text], {type: 'text/csv;charset=utf-8'}));
    const l = document.createElement('a'); l.href = url; l.download = name; l.click(); setTimeout(() => URL.revokeObjectURL(url), 2000); return {ok: true};
  }
  return {esc, pd, plDate, hm, dt, from, to, inDay, iso, card, dayTable, dayHeader, csv, saveFile};
})();

/* ---------- dzwiek powiadomienia ---------- */
SK.beep = (() => { let ctx = null;
  document.addEventListener('click', () => { try { ctx = ctx || new (window.AudioContext || window.webkitAudioContext)(); ctx.resume(); } catch(e) {} }, {once: true});
  return (tones = [880, 1175, 880]) => { try { ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
    tones.forEach((f, i) => { const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime + i * .22; o.frequency.value = f;
      o.connect(g); g.connect(ctx.destination); g.gain.setValueAtTime(.25, t); g.gain.exponentialRampToValueAtTime(.001, t + .2); o.start(t); o.stop(t + .21); }); } catch(e) {} };
})();

/* ---------- CZAT Awizacje <-> Ochrona (wiadomosci ida przez Gmail) ----------
   opts: {multi: true w Ochronie (wiele komputerow), contacts: () => [{email,nazwa}], badge: element, toast, title} */
const SKChat = (() => {
  const esc = SK.esc; let o = {}, rows = [], cur = null, ref = null;
  const api = () => window.pywebview && window.pywebview.api;
  const $c = id => document.getElementById(id);
  function init(opts){
    o = opts;
    const d = document.createElement('div'); d.className = 'chatdrawer' + (o.multi ? ' multi' : ''); d.id = 'chatDrawer';
    d.innerHTML = `<div class="chathead"><b>💬 CZAT</b><span id="chatWho"></span><button id="chatClose" title="Zamknij (Esc)">✕</button></div>
      <div class="chatmain"><div class="chatcontacts" id="chatContacts" ${o.multi ? '' : 'hidden'}></div>
      <div class="chatconv"><div class="chatthread" id="chatThread"></div>
        <div class="chatref" id="chatRef" hidden></div>
        <div class="chatinput"><textarea id="chatText" placeholder="Napisz wiadomość…  (Enter = wyślij, Shift+Enter = nowa linia)"></textarea><button class="btn red" id="chatSend">Wyślij</button></div></div></div>`;
    document.body.appendChild(d);
    $c('chatClose').onclick = () => toggle(false);
    $c('chatSend').onclick = send;
    $c('chatText').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } };
    $c('chatContacts').onclick = e => { const c = e.target.closest('.cc'); if (c) select(c.dataset.c); };
    $c('chatThread').onclick = e => { const r = e.target.closest('.ref'); if (r && o.onRef) o.onRef(r.dataset.numer); };
    document.addEventListener('keydown', e => { if (e.key === 'Escape') toggle(false); });
    if (!o.multi) cur = 'ochrona';
  }
  const isOpen = () => $c('chatDrawer').classList.contains('open');
  function toggle(show){ const s = show === undefined ? !isOpen() : show; $c('chatDrawer').classList.toggle('open', s); if (s) { render(); markRead(); setTimeout(() => $c('chatText').focus(), 200); } }
  const unread = c => rows.filter(r => r.kierunek === 'in' && !r.przeczytana && (!c || r.kontakt === c)).length;
  function contacts(){
    const m = new Map([['*', {email: '*', nazwa: '📢 Do wszystkich'}]]);
    (o.contacts ? o.contacts() : []).forEach(p => p.email && m.set(p.email.toLowerCase(), {email: p.email.toLowerCase(), nazwa: p.nazwa || ''}));
    rows.forEach(r => { if (r.kierunek === 'in' && !m.has(r.kontakt)) m.set(r.kontakt, {email: r.kontakt, nazwa: r.nazwa}); else if (r.kierunek === 'in' && m.get(r.kontakt) && !m.get(r.kontakt).nazwa) m.get(r.kontakt).nazwa = r.nazwa; });
    const last = c => Math.max(0, ...rows.filter(r => r.kontakt === c || (r.do || []).includes(c)).map(r => Date.parse(String(r.czas).replace(' ', 'T')) || 0));
    return [...m.values()].sort((a, b) => a.email === '*' ? -1 : b.email === '*' ? 1 : last(b.email) - last(a.email));
  }
  function thread(){ if (!o.multi) return rows;
    if (cur === '*') return rows.filter(r => r.kontakt === '*');
    return rows.filter(r => r.kontakt === cur || (r.kontakt === '*' && (r.do || []).includes(cur))); }
  function render(){
    const n = unread(); if (o.badge) { o.badge.textContent = n; o.badge.hidden = !n; }
    if (!$c('chatDrawer')) return;
    if (o.multi) {
      const cs = contacts(); if (!cur || !cs.some(c => c.email === cur)) cur = (cs[1] || cs[0]).email;
      $c('chatContacts').innerHTML = cs.map(c => `<div class="cc ${c.email === cur ? 'on' : ''}" data-c="${esc(c.email)}">${unread(c.email) ? `<span class="n">${unread(c.email)}</span>` : ''}<b>${esc(c.nazwa || c.email)}</b>${c.email !== '*' ? `<small>${esc(c.email)}</small>` : '<small>wszystkie komputery Awizacji</small>'}</div>`).join('');
      const c = cs.find(x => x.email === cur); $c('chatWho').textContent = c ? (c.email === '*' ? 'do wszystkich komputerów' : (c.nazwa || c.email)) : '';
    } else $c('chatWho').textContent = o.title || 'z ochroną';
    const t = thread();
    $c('chatThread').innerHTML = t.length ? t.map(r => `<div class="msg ${r.kierunek === 'out' ? 'out' : 'in'}">
      <div class="mwho"><b>${esc(r.kierunek === 'out' ? 'Ty' : (r.nazwa || r.kontakt))}</b> • ${esc(SK.dt(r.czas))}${r.kierunek === 'out' && r.kontakt === '*' ? ' • do wszystkich' : ''}</div>
      ${r.ref && r.ref.numer ? `<span class="ref" data-numer="${esc(r.ref.numer)}" title="Pokaż awizację">📄 ${esc(r.ref.numer)} ${esc(r.ref.imie || '')} ${esc(r.ref.rejestracja || '')}</span>` : ''}<div class="txt">${esc(r.tekst)}</div>
      ${r.blad ? `<div class="bad">✘ nie wysłano: ${esc(r.blad)}</div>` : ''}</div>`).join('')
      : `<div class="chatempty">${o.multi && cur === '*' ? 'Wiadomość trafi do wszystkich komputerów z listy uprawnionych.' : 'Brak wiadomości. Napisz pierwszą – dotrze przez Gmail w ciągu kilkunastu sekund.'}</div>`;
    $c('chatThread').scrollTop = 1e9;
    $c('chatRef').hidden = !ref; if (ref) $c('chatRef').innerHTML = `📄 Dotyczy awizacji: ${esc(ref.numer || '')} ${esc(ref.imie || '')} ${esc(ref.rejestracja || '')}<a title="Usuń powiązanie">✕</a>`;
    const x = $c('chatRef').querySelector('a'); if (x) x.onclick = () => { ref = null; render(); };
  }
  async function markRead(){ const A = api(); if (!A || !isOpen() || !unread(o.multi ? cur : '')) return;
    try { await A.mark_chat_read(o.multi ? (cur === '*' ? '' : cur) : ''); } catch(e) {} rows.forEach(r => { if (r.kierunek === 'in' && (!o.multi || r.kontakt === cur)) r.przeczytana = true; }); render(); }
  function select(c){ cur = c; render(); markRead(); $c('chatText').focus(); }
  async function reload(){ const A = api(); if (!A) return render(); try { rows = await A.list_chat() || []; } catch(e) {} render(); markRead(); }
  async function send(){ const txt = $c('chatText').value.trim(); if (!txt) return; const A = api();
    if (!A) { o.toast('Podgląd – czat działa w programie.'); return; }
    $c('chatSend').disabled = true;
    try { const r = await A.send_chat(o.multi ? (cur === '*' ? '*' : [cur]) : null, txt, ref);
      if (r.ok) { $c('chatText').value = ''; ref = null; } else o.toast('Nie wysłano: ' + r.error, 'bad');
    } catch(e) { o.toast('Błąd: ' + e, 'bad'); }
    finally { $c('chatSend').disabled = false; } await reload(); }
  function openWith(contact, refObj){ if (o.multi && contact) cur = contact.toLowerCase(); ref = refObj || null; toggle(true); }
  function incoming(n){ if (!n) return; SK.beep([660, 990]); o.toast(`💬 Nowe wiadomości na czacie: ${n}`, 'good'); reload(); }
  return {init, reload, toggle, open: openWith, incoming, render};
})();
