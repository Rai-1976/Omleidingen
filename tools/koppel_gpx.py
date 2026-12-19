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
        'AnnenRot': 'Annen, Zuid'}  # alleen als reserve: de officiële lijst staat in data/afkortingen.json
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
AFK = json.load(open('data/afkortingen.json')) if os.path.exists('data/afkortingen.json') else {}
from difflib import SequenceMatcher
def basis_van(ab):
    ab = ab.strip()
    if ab in AFK: return ab, False
    m = re.match(r'^(.*?)\s+(Uit|[A-Z]\d?)$', ab)
    if m: return m.group(1), m.group(2) == 'Uit'
    return ab, False
def officieel(ab):
    b, uit = basis_van(ab)
    n = AFK.get(b)
    return (re.sub(r'\s*\(Perron [^)]*\)', '', n).strip(), uit) if n else (None, uit)
def score_officieel(ab, halte):
    n, uit = officieel(ab)
    if not n: return None
    h, v = halte.lower(), n.lower()
    if h == v: return .9 if uit else 1.0
    if h.startswith(v + ' uitstaphalte'): return 1.0 if uit else .95
    if h.startswith(v) or v.startswith(h): return .97
    r = SequenceMatcher(None, h, v).ratio()
    return r * .95 if r >= .85 else 0.0
def score_oud(ab, halte):
    basis = re.sub(r'\s+([A-Z]\d?|Uit)$', lambda m: '' if m.group(1) != 'Uit' else ' Uit', ab.strip())
    if basis in VAST:
        v = VAST[basis].lower(); h = halte.lower()
        if h == v: return 1.0
        return .95 if h.startswith(v) else 0.0
    a = re.sub(r'[^a-z0-9+]', '', basis.lower()); h = re.sub(r'[^a-z0-9+]', '', halte.lower())
    if not a or not h: return 0.0
    s = subseq(a, h)
    if a[0] != h[0]: s -= .15
    return s
def score(ab, halte, oud=False):
    if not oud:
        s = score_officieel(ab, halte)
        if s is not None: return s
    return score_oud(ab, halte)
def dist(p, q):
    return math.hypot((p[0] - q[0]) * 111, (p[1] - q[1]) * 67)
def zoek(nr, van, naar, oud=False):
    best = None
    alle = [h[2] for L in bestanden(nr) for v in L['varianten'] for h in v['haltes']]
    # officiële naam gebruiken als die op deze lijn voorkomt, anders per halte terugvallen
    ov = oud or max((score(van, h) for h in alle), default=0) < .8
    on = oud or max((score(naar, h) for h in alle), default=0) < .8
    for L in bestanden(nr):
        for v in L['varianten']:
            hs = v['haltes']
            for i, hi in enumerate(hs):
                si = score(van, hi[2], ov)
                if si < .8: continue
                for j in range(i + 1, len(hs)):
                    sj = score(naar, hs[j][2], on)
                    if sj < .8: continue
                    key = (si + sj, -(len(hs) - (j - i)), -(j - i))
                    if not best or key > best[0]: best = (key, v, i, j)
    if not best and not oud: return zoek(nr, van, naar, True)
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
