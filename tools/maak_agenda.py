#!/usr/bin/env python3
"""Maakt agenda-bestanden (.ics) uit dashboard/diensten.json (rooster) en dashboard/stremmingen.json.
- dashboard/agenda/qbuzz.ics : abonnement met alle geroosterde diensten
- dashboard/agenda/YYYY-MM-DD.ics : één dienst, om los toe te voegen
Elke rit/pauze/laden is een losse afspraak met één melding 15 min vooraf."""
import json, os, re, sys
from datetime import datetime, timedelta, date, timezone
R = sys.argv[1] if len(sys.argv) > 1 else '.'
D = json.load(open(os.path.join(R, 'dashboard/diensten.json'), encoding='utf-8'))
try: S = json.load(open(os.path.join(R, 'dashboard/stremmingen.json'), encoding='utf-8')).get('stremmingen', [])
except FileNotFoundError: S = []
OUT = os.path.join(R, 'dashboard/agenda'); os.makedirs(OUT, exist_ok=True)

def mins(t):
    m = re.match(r'^(\d{1,2}):(\d{2})$', t or '');  return int(m[1]) * 60 + int(m[2]) if m else None
def dienst_voor(datum, nr):
    for x in D['diensten']:
        if x.get('datum') == datum and x['dienst']['nr'] == nr: return x
    wd = date.fromisoformat(datum).weekday()
    for x in D['diensten']:
        if x.get('datum') or x['dienst']['nr'] != nr: continue
        if x.get('vanaf') and datum < x['vanaf']: continue
        if x.get('tot') and datum > x['tot']: continue
        g = (x.get('dagen') or '').lower()
        if g == 'ma-vr' and wd > 4: continue
        if g == 'za' and wd != 5: continue
        if g == 'zo' and wd != 6: continue
        return x
def tijden(datum, regels):
    b = datetime.fromisoformat(datum); prev = None; dag = 0; out = []
    for r in regels:
        m = mins(r.get('t'))
        if m is None: out.append(None); continue
        if prev is not None and m < prev - 600: dag += 1
        prev = m; e = mins(r.get('aankomst')); ed = dag + (1 if e is not None and e < m - 600 else 0)
        st = b + timedelta(days=dag, minutes=m); en = b + timedelta(days=ed, minutes=e) if e is not None else None
        out.append((st, en))
    return out
def strm(r, t):
    if r.get('soort') != 'rit': return []
    res = []
    for x in S:
        v = datetime.fromisoformat(x['van']) if x.get('van') else None; e = datetime.fromisoformat(x['tot']) if x.get('tot') else None
        if (v and t < v) or (e and t > e): continue
        if str(r.get('k')) not in [str(l) for l in x.get('lijnen', [])]: continue
        if x.get('naar') and not re.search(x['naar'], r.get('naar') or '', re.I): continue
        if x.get('rit') and not re.search(x['rit'], ' '.join(str(r.get(k) or '') for k in ('van', 'naar', 'via')), re.I): continue
        res.append(x)
    return res
def items(x, datum):
    rs = x['dienst']['regels']; T = tijden(datum, rs); out = []; pend = []
    for i, r in enumerate(rs):
        tt = T[i]
        if not tt: continue
        s = r.get('soort'); k = r.get('k', ''); oms = []
        if k == 'Overnemen': pend.append('Overnemen ' + (r.get('extra') or 'bus') + (', omloop ' + r['omloop'] if r.get('omloop') else '')); continue
        if k == 'Van lader': pend.append('Van lader: ' + (r.get('extra') or 'bus') + (', omloop ' + r['omloop'] if r.get('omloop') else '')); continue
        if (re.search('overdragen', k) or k.startswith('Aan lader')) and out: out[-1]['oms'].append('Daarna ' + k.lower()); continue
        vn = ' → '.join(v for v in (r.get('van'), r.get('naar')) if v)
        if k == 'Opstap':
            titel = '🚌 Opstap' + (' · ' + vn if vn else ''); oms.append('Dienst ' + x['dienst']['nr'])
            if r.get('extra'): oms.append(r['extra'])
        elif s == 'afstap': titel = '🏁 Afstap' + (' · ' + vn if vn else '')
        elif s == 'pauze': titel = '🍴 Pauze'
        elif s == 'onbetaald': titel = '🍴 Onbetaalde pauze'
        elif s == 'laden': titel = '⚡ Laden'
        elif s == 'tussen': titel = '🚻 Tussentijd'
        elif s == 'mat': titel = ('🚗 ' if r.get('auto') else '') + 'MAT ' + vn + (f" (aflosauto {r['omloop']})" if r.get('auto') and r.get('omloop') else '')
        elif s == 'rit':
            vorige = rs[i - 1] if i else {}
            om = vorige.get('omloop') if vorige.get('k') in ('Overnemen', 'Van lader') else None
            titel = f"Lijn {k} · {vn}" + (f' ({om})' if om else '')
            if r.get('via'): oms.append('via ' + r['via'])
            for y in strm(r, tt[0]): titel = '⚠ ' + titel; oms.append(f"Stremming {y['nr']} {y['traject']}: {y['tekst']}")
        else: titel = k + (' ' + vn if vn else '')
        if r.get('letop'): titel = '⚠️ ' + titel; oms.insert(0, 'LET OP: ' + r['letop'])
        if pend: oms = pend + oms; pend = []
        en = tt[1] if tt[1] and tt[1] > tt[0] else tt[0] + timedelta(minutes=1)
        out.append({'titel': titel, 'oms': oms, 'st': tt[0], 'en': en})
    return out
def esc(t): return str(t).replace('\\', '\\\\').replace(';', r'\;').replace(',', '\\,').replace('\n', '\\n')
def fold(l):
    b = l.encode('utf-8'); out = []
    while len(b) > 74:
        cut = 74
        while (b[cut] & 0xC0) == 0x80: cut -= 1
        out.append(b[:cut].decode()); b = b' ' + b[cut:]
    out.append(b.decode()); return '\r\n'.join(out)
VTZ = ['BEGIN:VTIMEZONE', 'TZID:Europe/Amsterdam', 'BEGIN:STANDARD', 'DTSTART:19701025T030000', 'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU',
       'TZOFFSETFROM:+0200', 'TZOFFSETTO:+0100', 'END:STANDARD', 'BEGIN:DAYLIGHT', 'DTSTART:19700329T020000', 'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU',
       'TZOFFSETFROM:+0100', 'TZOFFSETTO:+0200', 'END:DAYLIGHT', 'END:VTIMEZONE']
F = '%Y%m%dT%H%M%S'; NU = datetime.now(timezone.utc).strftime(F) + 'Z'
def events(datum, nr):
    x = dienst_voor(datum, nr)
    if not x: return []
    L = []
    for i, e in enumerate(items(x, datum)):
        L += ['BEGIN:VEVENT', f'UID:qbuzz-{datum.replace("-", "")}-{i}@rai-1976-focusdash', f'DTSTAMP:{NU}',
              f'DTSTART;TZID=Europe/Amsterdam:{e["st"].strftime(F)}', f'DTEND;TZID=Europe/Amsterdam:{e["en"].strftime(F)}',
              'SUMMARY:' + esc(e['titel'])] + (['DESCRIPTION:' + esc('\n'.join(e['oms']))] if e['oms'] else []) + \
             ['BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + esc(e['titel']), 'TRIGGER:-PT15M', 'END:VALARM', 'END:VEVENT']
    return L
def schrijf(pad, naam, ev, abonnement=False):
    L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Focusdash//Diensten//NL', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:' + naam,
         'X-WR-TIMEZONE:Europe/Amsterdam'] + (['REFRESH-INTERVAL;VALUE=DURATION:PT1H', 'X-PUBLISHED-TTL:PT1H'] if abonnement else []) + VTZ + ev + ['END:VCALENDAR']
    open(pad, 'w', encoding='utf-8', newline='').write('\r\n'.join(fold(l) for l in L) + '\r\n')
rooster = {d: n for d, n in (D.get('rooster') or {}).items() if n}
grens = (date.today() - timedelta(days=14)).isoformat()
alle = []
for f in os.listdir(OUT):
    if re.match(r'\d{4}-\d{2}-\d{2}\.ics$', f) and f[:10] not in rooster: os.remove(os.path.join(OUT, f))
for d, n in sorted(rooster.items()):
    ev = events(d, n)
    if not ev: continue
    schrijf(os.path.join(OUT, d + '.ics'), 'Qbuzz', ev)
    if d >= grens: alle += ev
schrijf(os.path.join(OUT, 'qbuzz.ics'), 'Qbuzz', alle, abonnement=True)
print(f'{len(rooster)} roosterdagen, {sum(1 for l in alle if l == "BEGIN:VEVENT")} afspraken in abonnement')
