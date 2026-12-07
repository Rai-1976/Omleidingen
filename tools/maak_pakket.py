#!/usr/bin/env python3
"""Maakt dashboard/diensten.json uit één of meer uitgelezen dienstkaarten (lees_dienstkaart.py).
Gebruik: maak_pakket.py REPO OUT.json --pakket ruw.json "naam" VANAF TOT [--pakket ...] [--los extra.json]
Elke dienst krijgt vanaf/tot/dagen; GPX-routes per lijn staan één keer in 'lijnen'."""
import argparse, json, os, re, sys
a = argparse.ArgumentParser(); a.add_argument('repo'); a.add_argument('out')
a.add_argument('--pakket', nargs=4, action='append', metavar=('RUW', 'NAAM', 'VANAF', 'TOT'), default=[])
a.add_argument('--los', action='append', default=[], help='losse dienst(en) met datum (json-lijst of object)')
a.add_argument('--regio', default='Groningen-Drenthe')
x = a.parse_args()
LD = os.path.join(x.repo, 'data', 'lijn')
VOORKEUR = ['Groningen', 'Hoofdstation', 'Leek', 'Roden', 'Reitdiep', 'Beijum', 'Lewenborg']
def lijnbestand(nr):
    f = os.path.join(LD, f'{x.regio}-{nr}.json')
    if os.path.exists(f): return f
    opties = sorted(n for n in os.listdir(LD) if n.startswith(f'{x.regio}-{nr} ('))
    opties.sort(key=lambda n: (('Stadsdienst' in n) or ('Muntendam' in n), n))
    return os.path.join(LD, opties[0]) if opties else None
AFK = {'gn': 'groningen ', 'hrn': 'haren ', 'zh': 'zuidhorn ', 'asn': 'assen ', 'dra': 'drachten ', 'emn': 'emmen ',
       'apg': 'appingedam ', 'sdb': 'siddeburen ', 'zkp': 'zoutkamp ', 'shv': 'stadskanaal ', 'lwo': 'lauwersoog ',
       'wsm': 'winsum ', 'dz': 'delfzijl ', 'skn': 'stadskanaal ', 'mds': 'middelstum ', 'wdd': 'woldendorp '}
VAST = {'gncs': 'groningen hoofdstation', 'p+r rdp': 'groningen p+r reitdiep', 'p+r mstd': 'groningen p+r meerstad',
        'p+r hkk': 'groningen p+r hoogkerk', 'hrnp+r': 'haren p+r haren', 'gnsteupa': 'groningen station europapark',
        'zhns': 'zuidhorn station', 'annenrot': 'annen', 'gnbey': 'groningen wibenaheerd', 'rodenkas': 'roden kastelenlaan',
        'tersluis': 'groningen tersluis', 'scharmer': 'scharmer', 'gnrsb': 'groningen ruischerbrug', 'leekbsml': 'tolbert bousemalaan', 'leekoidi': 'leek oostindie', 'emnns': 'emmen station', 'dzns': 'delfzijl station', 'shvtrnpl': 'surhuisterveen torenplein', 'wsmns': 'winsum station', 'gnznkno': 'groningen zernike noord', 'apgbus': 'appingedam busstation',
        'gnwkcpdp': "groningen winkelc p'poel", 'gnhoornm': 'groningen maartenshof', 'puntbst': 'de punt busstation'}
def norm(s): return re.sub(r'[^a-z0-9+]', '', s.lower())
def afk_naar(code):
    c = re.sub(r'\s+(uit|[a-f]\d?)$', '', (code or '').strip(), flags=re.I).lower()
    for k in sorted(VAST, key=len, reverse=True):
        if c.replace(' ', '') == k.replace(' ', ''): return VAST[k], True
    for k in sorted(AFK, key=len, reverse=True):
        if c.startswith(k): return AFK[k] + c[len(k):], False
    return c, False
def subseq(a, b):
    it = iter(b); return all(ch in it for ch in a)
def past(code, halte):
    exp, vast = afk_naar(code); h = norm(halte.replace(' uitstaphalte ZZ', '').replace(' uitstaphalte NZ', '').replace(' uitstaphalte', ''))
    if vast: return 3 if norm(exp) == h else (2 if h.startswith(norm(exp)) else 0)
    parts = exp.split(' ', 1)
    if len(parts) == 2 and parts[1]:
        return 1 if h.startswith(norm(parts[0])) and subseq(norm(parts[1]), h[len(norm(parts[0])):]) else 0
    return 1 if subseq(norm(exp), h) else 0
lijnen = {}
def laad(nr):
    if nr in lijnen: return lijnen[nr]
    f = lijnbestand(nr)
    if not f: lijnen[nr] = None; return None
    d = json.load(open(f, encoding='utf-8')); g = []
    if d.get('heenTerug'): g.append({'naam': 'Heen en terug', 'pad': d['heenTerug']['gpx']})
    for v in d.get('varianten', []): g.append({'naam': f"{v.get('van','?')} → {v.get('naar','?')}", 'pad': v['gpx']})
    lijnen[nr] = {'nr': nr, 'naam': d.get('naam', ''), 'gpx': g}; return lijnen[nr]
mis = 0
def koppel(dienst):
    global mis
    for r in dienst['regels']:
        if r.get('soort') != 'rit' or r.get('gpx'): continue
        L = laad(r['k'])
        if not L: continue
        best = None
        for g in L['gpx']:
            if '→' not in g['naam']: continue
            a_, b_ = [s.strip() for s in g['naam'].split('→')]
            s1, s2 = past(r.get('van'), a_), past(r.get('naar'), b_)
            if s1 and s2:
                sc = s1 + s2 - (0.5 if 'variant' in g['pad'] else 0)
                if not best or sc > best[0]: best = (sc, g)
        if not best:
            for g in L['gpx']:
                if '→' not in g['naam']: continue
                a_, b_ = [s.strip() for s in g['naam'].split('→')]
                s2, s1 = past(r.get('naar'), b_), past(r.get('van'), a_)
                sc = (s2 * 2 if s2 else 0) + (s1 if s1 else 0) - (0.5 if 'variant' in g['pad'] else 0)
                # richting klopt als het eindpunt of beginpunt overeenkomt (rit is deel van deze route)
                if (s1 or s2) and not past(r.get('van'), b_) and not past(r.get('naar'), a_) and (not best or sc > best[0]): best = (sc, g)
        if best: r['gpx'] = best[1]['pad']; r['gpxnaam'] = best[1]['naam']
        else:
            mis += 1
            ht = [g for g in L['gpx'] if g['naam'] == 'Heen en terug']
            if ht: r['gpx'] = ht[0]['pad']; r['gpxnaam'] = 'Heen en terug (richting niet gevonden)'
uit = {'pakketten': [], 'diensten': []}
for ruw, naam, vanaf, tot in x.pakket:
    uit['pakketten'].append({'naam': naam, 'vanaf': vanaf, 'tot': tot})
    for d in json.load(open(ruw, encoding='utf-8')):
        koppel(d['dienst'])
        d.update({'pakket': naam, 'vanaf': vanaf, 'tot': tot}); uit['diensten'].append(d)
for f in x.los:
    v = json.load(open(f, encoding='utf-8')); v = v if isinstance(v, list) else [v]
    for d in v:
        koppel(d['dienst']); d.pop('lijnen', None); uit['diensten'].append(d)
uit['lijnen'] = {k: v for k, v in lijnen.items() if v}
uit['pakket'] = {'naam': 'Mijn diensten', 'tot': ''}
json.dump(uit, open(x.out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
ritten = sum(1 for d in uit['diensten'] for r in d['dienst']['regels'] if r.get('soort') == 'rit')
print(f'{len(uit["diensten"])} diensten, {ritten} ritten, {mis} zonder richting, lijnen zonder GPX: {[k for k,v in lijnen.items() if not v]}', file=sys.stderr)
