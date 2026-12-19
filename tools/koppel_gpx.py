#!/usr/bin/env python3
"""Koppel elke rit in dashboard/diensten.json aan precies het stuk route van de rit.
Zoekt per rit de variant van de lijn waarop van- en naar-halte in die volgorde liggen,
knipt het spoor tussen die twee haltes uit en schrijft het als GPX in dienstgpx/.
Gebruik: python3 tools/koppel_gpx.py <repo> [--toon]"""
import json, glob, os, re, sys, math
from xml.sax.saxutils import escape
ROOT = sys.argv[1] if len(sys.argv) > 1 else '.'
TOON = '--toon' in sys.argv
os.chdir(ROOT)
# Afkortingen die je niet uit de haltenaam kunt afleiden
VAST = {'GnCS': 'Groningen, Hoofdstation', 'GnCS Uit': 'Groningen, Hoofdstation uitstaphalte',
        'GnHoornM': 'Groningen, Maartenshof', 'GnBey': 'Groningen, Wibenaheerd',
        'HrnP+R': 'Haren, P+R Haren', 'LeekBsml': 'Tolbert, Bousemalaan', 'GnRsb': 'Groningen, Ruischerbrug',
        'DzNS': 'Delfzijl, Station', 'WsmNS': 'Winsum, Station', 'EmnNS': 'Emmen, Station', 'MdsDlw': 'Middelstum, Delleweg',
        'AnnenRot': 'Annen, Zuid', 'ZhNS': 'Zuidhorn, Station'}
lijnen = json.load(open('data/lijnen.json'))
cache = {}
def bestanden(nr, regio='Groningen-Drenthe'):
    ids = [l['id'] for l in lijnen if l['regio'] == regio and (l['nr'] == nr or l['nr'].startswith(nr + ' ('))]
    out = []
    for i in ids:
        if i not in cache:
            p = f'data/lijn/{i}.json'
            cache[i] = json.load(open(p)) if os.path.exists(p) else None
        if cache[i]: out.append(cache[i])
    return out
def subseq(a, b):
    """aandeel letters van a dat in volgorde in b voorkomt"""
    j = 0; n = 0
    for c in a:
        k = b.find(c, j)
        if k >= 0: n += 1; j = k + 1
    return n / max(1, len(a))
def score(ab, halte):
    basis = re.sub(r'\s+([A-Z]\d?|Uit)$', lambda m: '' if m.group(1) != 'Uit' else ' Uit', ab.strip())
    if basis in VAST:
        v = VAST[basis].lower(); h = halte.lower()
        if h == v: return 1.0
        return .95 if h.startswith(v) else 0.0  # bijv. Hoofdstation uitstaphalte ZZ
    a = re.sub(r'[^a-z0-9+]', '', basis.lower()); h = re.sub(r'[^a-z0-9+]', '', halte.lower())
    if not a or not h or a[0] != h[0] and a[0] not in h.split('+')[0][:1]: pass
    s = subseq(a, h)
    if a[0] != h[0]: s -= .15
    return s
def dist(p, q):
    return math.hypot((p[0] - q[0]) * 111, (p[1] - q[1]) * 67)
def zoek(nr, van, naar):
    best = None
    for L in bestanden(nr):
        for v in L['varianten']:
            hs = v['haltes']
            for i, hi in enumerate(hs):
                si = score(van, hi[2])
                if si < .8: continue
                for j in range(i + 1, len(hs)):
                    sj = score(naar, hs[j][2])
                    if sj < .8: continue
                    key = (si + sj, -(len(hs) - (j - i)), -(j - i))
                    if not best or key > best[0]: best = (key, v, i, j)
    return best
def knip(v, i, j):
    sp = v['spoor']; a = v['haltes'][i]; b = v['haltes'][j]
    ia = min(range(len(sp)), key=lambda k: dist(sp[k], a))
    ib = min(range(ia, len(sp)), key=lambda k: dist(sp[k], b))
    return sp[ia:ib + 1] or [a[:2], b[:2]]
def schrijf(nr, v, i, j):
    hs = v['haltes']; a, b = hs[i][2], hs[j][2]
    naam = f'Lijn {nr} - {a} naar {b}'
    pad = f"dienstgpx/{nr}/{re.sub(r'[^\w ,.+()-]', '', naam)}.gpx"
    os.makedirs(os.path.dirname(pad), exist_ok=True)
    w = ''.join(f'  <wpt lat="{h[0]:.6f}" lon="{h[1]:.6f}"><name>{escape(h[2])}</name><type>Halte</type></wpt>\n' for h in hs[i:j + 1])
    t = ''.join(f'      <trkpt lat="{p[0]:.6f}" lon="{p[1]:.6f}"/>\n' for p in knip(v, i, j))
    open(pad, 'w').write(f'<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="Qbuzz dienst-GPX" xmlns="http://www.topografix.com/GPX/1/1">\n  <metadata><name>{escape(naam)}</name></metadata>\n{w}  <trk><name>{escape(naam)}</name><trkseg>\n{t}    </trkseg></trk>\n</gpx>\n')
    return pad, f'{a} → {b}'
p = 'dashboard/diensten.json'; d = json.load(open(p)); mis = []; n = 0
for x in d['diensten']:
    for r in x['dienst']['regels']:
        if r.get('soort') != 'rit': continue
        b = zoek(str(r['k']), r['van'], r['naar'])
        if not b: mis.append((x['dienst']['nr'], r['k'], r['van'], r['naar'])); continue  # oude koppeling blijft staan
        r['gpx'], r['gpxnaam'] = schrijf(str(r['k']), b[1], b[2], b[3]); n += 1
        if TOON: print(f"{x['dienst']['nr']:8} {r['k']:>4} {r['van']:>11} → {r['naar']:<11} = {r['gpxnaam']}  ({b[0][0]:.2f})")
open(p, 'w').write(json.dumps(d, ensure_ascii=False, separators=(',', ':')))
print(f'{n} ritten gekoppeld, {len(mis)} niet gevonden')
for m in mis: print('  niet gevonden:', *m)
