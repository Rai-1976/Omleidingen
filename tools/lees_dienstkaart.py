#!/usr/bin/env python3
"""Leest een Qbuzz-dienstkaart-PDF (Mijn Planning, meerdere diensten) en geeft per dienst
de regels in het dashboard-formaat (soort: rit, mat, pauze, onbetaald, laden, tussen, actie, afstap).
Gebruik: python3 -I lees_dienstkaart.py kaart.pdf > diensten_ruw.json"""
import sys, json, re, pdfplumber

TIJD = re.compile(r'^(\d{1,2}):(\d{2})$')

def rijen(page):
    ws = sorted(page.extract_words(), key=lambda w: (w['top'], w['x0']))
    groepen = []
    for w in ws:
        if groepen and abs(w['top'] - groepen[-1][0]) <= 2.5:
            groepen[-1][1].append(w)
        else:
            groepen.append([w['top'], [w]])
    return [sorted(g[1], key=lambda w: w['x0']) for g in groepen]

def kol(rij):
    c = {'lijn': [], 'oms': [], 'om': [], 'vt': [], 'van': [], 'naar': [], 'aank': [], 'alles': []}
    for w in rij:
        x, t = w['x0'], w['text']
        c['alles'].append(t)
        m = re.match(r'^(.*?)(\d{1,2}:\d{2})$', t)
        if x >= 440 and x < 528 and m and m.group(1):
            c['naar'].append(m.group(1)); c['aank'].append(m.group(2)); continue
        if x < 80: c['lijn'].append(t)
        elif x < 190: c['oms'].append(t)
        elif x < 262: c['om'].append(t)
        elif x < 300 and TIJD.match(t): c['vt'].append(t)
        elif x < 440: c['van'].append(t)
        elif x < 528: c['naar'].append(t)
        elif TIJD.match(t): c['aank'].append(t)
        else: c['naar'].append(t)
    return c

def hm(t):
    if not t: return None
    h, m = map(int, t.split(':')); return h * 60 + m
def fmt(t):
    h, m = map(int, t.split(':')); return f'{h % 24}:{m:02d}' if h >= 24 else f'{h:02d}:{m:02d}'

def lees(pad):
    pdf = pdfplumber.open(pad)
    diensten = {}
    volgorde = []
    for p in pdf.pages:
        tekst = p.extract_text() or ''
        m = re.search(r'\b([A-Z])(\d{4})\s+Groningen', tekst)
        if not m: continue
        nr = f'{m.group(1)}-{m.group(2)}'
        if nr not in diensten:
            hd = re.search(r'(\d+u\d+)\s*(\d{1,2}:\d{2})\s*(\d{1,2}:\d{2})', tekst)
            dg = re.search(r'\b(Ma-Vr|Za|Zo|Ma-Za|Ma-Do|Vr)\b', tekst)
            diensten[nr] = {'nr': nr, 'lengte': hd.group(1) if hd else '', 'dagen': dg.group(1) if dg else '', 'ruw': []}
            volgorde.append(nr)
        for r in rijen(p):
            if r[0]['top'] < 105 or r[0]['top'] > 800: continue
            diensten[nr]['ruw'].append(kol(r))
    return [verwerk(diensten[n]) for n in volgorde]

def verwerk(d):
    regels = []; bus = None; aflos = False; via_noot = None
    laatst_eind = None  # einde van laatste regel (incl. lopen)
    def tussen_check(start):
        nonlocal laatst_eind
        if laatst_eind is not None and start is not None and start - laatst_eind >= 3 and regels and regels[-1]['soort'] not in ('pauze', 'onbetaald', 'laden'):
            t = laatst_eind
            regels.append({'t': f'{(t // 60) % 24:02d}:{t % 60:02d}', 'k': 'Tussentijd', 'soort': 'tussen', 'aankomst': f'{(start // 60) % 24:02d}:{start % 60:02d}'})
    wacht_laden = False
    for c in d['ruw']:
        tekst = ' '.join(c['alles'])
        vt = c['vt'][0] if c['vt'] else None
        aank = c['aank'][0] if c['aank'] else None
        van = ' '.join(c['van']); naar = ' '.join(c['naar'])
        if not vt:
            if tekst == 'Laden':
                wacht_laden = True; continue
            m = re.match(r'^Meenemen (.+)$', tekst)
            if m:
                if m.group(1) == 'Aflosauto': aflos = True
                else: bus = m.group(1)
                continue
            m = re.match(r'^(.+) (van|voor) dienst \d+$', tekst)
            if m:
                wat, richting = m.group(1), m.group(2)
                if wat == 'Aflosauto':
                    if richting == 'van': aflos = True
                    else:
                        regels.append({'t': regels[-1].get('aankomst') or regels[-1]['t'], 'k': 'Aflosauto overdragen', 'soort': 'actie'})
                else:
                    if richting == 'van': bus = wat
                    else:
                        t = regels[-1].get('aankomst') or regels[-1]['t']
                        if not (regels and regels[-1]['k'] in ('Bus overdragen', 'Aan lader')):
                            regels.append({'t': t, 'k': 'Bus overdragen', 'soort': 'actie'})
                continue
            if tekst.startswith('Onderstaande rit rijdt via'):
                via_noot = tekst.replace('Onderstaande rit rijdt ', ''); continue
            continue
        start = hm(vt); eind = hm(aank) if aank else None
        if 'Lopen' in c['oms']:
            if wacht_laden and laatst_eind is not None and start > laatst_eind:
                regels.append({'t': fmt_m(laatst_eind), 'k': 'Laden', 'soort': 'laden', 'aankomst': fmt_m(start)})
            wacht_laden = False
            laatst_eind = eind if eind is not None else start; continue
        if wacht_laden and laatst_eind is not None:
            if start > laatst_eind:
                regels.append({'t': fmt_m(laatst_eind), 'k': 'Laden', 'soort': 'laden', 'aankomst': fmt_m(start)})
                laatst_eind = start
            wacht_laden = False
        if 'Opstap' in tekst and not c['lijn']:
            r = {'t': fmt(vt), 'k': 'Opstap', 'soort': 'actie', 'aankomst': fmt(aank)}
            regels.append(r); laatst_eind = eind; continue
        if 'Afstap' in tekst and not c['lijn']:
            tussen_check(start)
            regels.append({'t': fmt(vt), 'k': 'Afstap', 'soort': 'afstap', 'aankomst': fmt(aank)}); laatst_eind = eind; continue
        if re.search(r'Netto Pauze|Onbet\. pauze', tekst):
            tussen_check(start)
            regels.append({'t': fmt(vt), 'k': 'Pauze', 'soort': 'onbetaald' if 'Onbet' in tekst else 'pauze', 'aankomst': fmt(aank)}); laatst_eind = eind; continue
        if 'Bus van lader' in tekst:
            tussen_check(start)
            regels.append({'t': fmt(vt), 'k': 'Van lader', 'soort': 'actie', 'aankomst': fmt(aank), 'extra': bus or ''}); bus = None; laatst_eind = eind; continue
        if 'Bus aan lader' in tekst:
            regels.append({'t': fmt(vt), 'k': 'Aan lader', 'soort': 'actie', 'aankomst': fmt(aank)}); laatst_eind = eind; continue
        if 'Rij mee' in tekst or (c['oms'] and c['oms'][0] == 'Rij'):
            tussen_check(start)
            lijn = ' '.join(x for x in c['lijn'] + c['oms'] if x not in ('Rij', 'mee'))
            regels.append({'t': fmt(vt), 'k': f'Meerijden lijn {lijn}'.strip(), 'soort': 'actie', 'van': van, 'naar': naar, 'aankomst': fmt(aank) if aank else ''}); laatst_eind = eind; continue
        lijn = c['lijn'][0] if c['lijn'] else ''
        om = ' '.join(c['om'])
        tussen_check(start)
        if lijn == 'MAT':
            r = {'t': fmt(vt), 'k': 'MAT', 'soort': 'mat', 'van': van, 'naar': naar, 'aankomst': fmt(aank) if aank else ''}
            if om:
                if om.split()[-1].startswith('00') or aflos:
                    r['omloop'] = om; r['auto'] = True; aflos = False
                elif regels and regels[-1]['k'] == 'Van lader' and not regels[-1].get('omloop'):
                    regels[-1]['omloop'] = om
                else:
                    regels.append({'t': fmt(vt), 'k': 'Overnemen', 'soort': 'actie', 'omloop': om, 'extra': bus or ''}); bus = None
            regels.append(r)
        else:
            if om:
                if regels and regels[-1]['k'] == 'Van lader' and not regels[-1].get('omloop'):
                    regels[-1]['omloop'] = om
                else:
                    regels.append({'t': fmt(vt), 'k': 'Overnemen', 'soort': 'actie', 'omloop': om, 'extra': bus or ''}); bus = None
            r = {'t': fmt(vt), 'k': lijn, 'soort': 'rit', 'van': van, 'naar': naar, 'aankomst': fmt(aank) if aank else ''}
            if via_noot: r['via'] = via_noot.replace('via ', ''); via_noot = None
            regels.append(r)
        laatst_eind = eind if eind is not None else start
    for r in regels:
        for k in list(r):
            if r[k] == '': del r[k]
    tijden = [r['t'] for r in regels]
    omlopen = []
    for r in regels:
        o = r.get('omloop')
        if o and not r.get('auto') and o.replace(' ', '') not in omlopen: omlopen.append(o.replace(' ', ''))
    return {'dienst': {'nr': d['nr'], 'regels': regels}, 'dagen': d['dagen'], 'lengte': d['lengte'],
            'start': tijden[0] if tijden else '', 'eind': regels[-1].get('aankomst', '') if regels else '', 'omlopen': omlopen}

def fmt_m(m): return f'{(m // 60) % 24:02d}:{m % 60:02d}'

if __name__ == '__main__':
    json.dump(lees(sys.argv[1]), sys.stdout, ensure_ascii=False, indent=1)
