#!/usr/bin/env python3
"""
Haalt de NeTEx-dienstregeling van Qbuzz op bij het NDOV-loket en maakt:
  gpx/<regio>/<lijn>/*.gpx         één GPX per routevariant (volledige resolutie)
  gpx/<regio>/<lijn>/... heen en terug.gpx   hoofdroute heen + terug in één spoor
  data/lijnen.json                 overzicht voor het dashboard
  data/lijn/<regio>-<lijn>.json    vereenvoudigde sporen per lijn (voor de kaart) en haltes per variant
                                   ("haltes": [[lat, lon, naam], ...] in rijvolgorde, voor de halte-piepjes)
  data/bron.json                   welke NeTEx-bestanden gebruikt zijn

Draait dagelijks via GitHub Actions. Doet niets als de bronbestanden niet veranderd zijn
(tenzij --force).
"""
import argparse, gzip, io, json, math, os, re, shutil, sys, urllib.request
from collections import defaultdict, Counter
from datetime import datetime, timezone
import xml.etree.ElementTree as ET

BASIS = "http://data.ndovloket.nl/netex/qbuzz/"
REGIO = {"GD": "Groningen-Drenthe", "FY": "Fryslân"}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------- download
def lijst_bestanden():
    html = urllib.request.urlopen(BASIS, timeout=60).read().decode("utf-8", "replace")
    rijen = re.findall(r'href="(NeTEx_QBUZZ_([A-Z]+)_(\d{8})_(\d{8})\.xml\.gz)".*?(\d{2}-\w{3}-\d{4} \d{2}:\d{2})', html, re.S)
    beste = {}
    for naam, conc, van, tot, gewijzigd in rijen:
        if conc not in REGIO:
            continue
        t = datetime.strptime(gewijzigd, "%d-%b-%Y %H:%M")
        if conc not in beste or t > beste[conc][1]:
            beste[conc] = (naam, t)
    return {c: {"bestand": n, "gewijzigd": t.isoformat()} for c, (n, t) in beste.items()}

def download(naam):
    with urllib.request.urlopen(BASIS + naam, timeout=300) as r:
        return gzip.decompress(r.read())

# ---------------------------------------------------------------- coördinaten
def rd_naar_wgs84(x, y):
    """RD (EPSG:28992) -> WGS84, benadering van Schreutelkamp & Strang van Hees (~1 m)."""
    dx, dy = (x - 155000) * 1e-5, (y - 463000) * 1e-5
    K = [(0,1,3235.65389),(2,0,-32.58297),(0,2,-0.24750),(2,1,-0.84978),(0,3,-0.06550),
         (2,2,-0.01709),(1,0,-0.00738),(4,0,0.00530),(2,3,-0.00039),(4,1,0.00033),(1,1,-0.00012)]
    L = [(1,0,5260.52916),(1,1,105.94684),(1,2,2.45656),(3,0,-0.81885),(1,3,0.05594),
         (3,1,-0.05607),(0,1,0.01199),(3,2,-0.00256),(1,4,0.00128),(0,2,0.00022),(2,0,-0.00022),(5,0,0.00026)]
    lat = 52.15517440 + sum(c * dx**p * dy**q for p, q, c in K) / 3600
    lon = 5.38720621 + sum(c * dx**p * dy**q for p, q, c in L) / 3600
    return lat, lon

def lees_poslist(el, standaard_srs):
    """Geeft [(lat, lon), ...] uit een gml:LineString of gml:posList."""
    srs = el.get("srsName") or standaard_srs or ""
    pl = None
    for e in el.iter():
        if e.tag.endswith("posList"):
            pl = e; srs = e.get("srsName") or srs
            break
    if pl is None:
        pos = [e.text for e in el.iter() if e.tag.endswith("}pos") and e.text]
        getallen = [float(v) for t in pos for v in t.split()]
    else:
        getallen = [float(v) for v in (pl.text or "").split()]
    dim = int((pl.get("srsDimension") if pl is not None else None) or el.get("srsDimension") or 2)
    paren = [getallen[i:i + dim][:2] for i in range(0, len(getallen) - dim + 1, dim)]
    if not paren:
        return []
    rd = "28992" in srs or (not srs and paren[0][0] > 1000)
    if rd:
        return [rd_naar_wgs84(a, b) for a, b in paren]
    if "4326" in srs and abs(paren[0][0]) < 20 and paren[0][1] > 40:  # lon/lat-volgorde
        return [(b, a) for a, b in paren]
    return [(a, b) for a, b in paren]

def afstand(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2)) * 111320
    return math.hypot((a[1] - b[1]) * k, (a[0] - b[0]) * 111320)

def vereenvoudig(p, eps=4.0):
    if len(p) < 3:
        return p
    def seg(a, b, c):
        k = math.cos(math.radians(a[0])) * 111320
        ax, ay, bx, by, cx, cy = a[1]*k, a[0]*111320, b[1]*k, b[0]*111320, c[1]*k, c[0]*111320
        dx, dy = bx - ax, by - ay
        if dx == dy == 0:
            return math.hypot(cx - ax, cy - ay)
        t = max(0, min(1, ((cx - ax) * dx + (cy - ay) * dy) / (dx * dx + dy * dy)))
        return math.hypot(cx - ax - t * dx, cy - ay - t * dy)
    houd = {0, len(p) - 1}; stapel = [(0, len(p) - 1)]
    while stapel:
        i, j = stapel.pop(); m, mi = 0, None
        for k in range(i + 1, j):
            d = seg(p[i], p[j], p[k])
            if d > m:
                m, mi = d, k
        if mi is not None and m > eps:
            houd.add(mi); stapel += [(i, mi), (mi, j)]
    return [p[i] for i in sorted(houd)]

def ontdubbel(p):
    uit = []
    for q in p:
        if not uit or afstand(uit[-1], q) > 0.05:
            uit.append(q)
    return uit

# ---------------------------------------------------------------- NeTEx lezen
def lokaal(tag):
    return tag.rsplit("}", 1)[-1]

def kind(el, naam):
    for c in el:
        if lokaal(c.tag) == naam:
            return c
    return None

def tekst(el, naam):
    c = kind(el, naam)
    return (c.text or "").strip() if c is not None and c.text else ""

def ref(el, naam):
    c = kind(el, naam)
    return c.get("ref") if c is not None else None

def lees_netex(xml_bytes, conc):
    boom = ET.parse(io.BytesIO(xml_bytes)).getroot()
    srs = ""
    for e in boom.iter():
        if lokaal(e.tag) == "DefaultLocationSystem" and e.text:
            srs = e.text; break

    lijnen, haltes, halte_area, areas, routepunt_halte, rp_loc, halte_loc = {}, {}, {}, {}, {}, {}, {}
    routelinks, routelink_id, routes, jp_route = {}, {}, {}, {}
    ritten = Counter()

    for e in boom.iter():
        t = lokaal(e.tag)
        if t == "Line":
            ext = next((x.get("ref") for x in e if lokaal(x.tag) == "ExternalLineRef" and x.get("type") == "VetagLineNumber"), None)
            tos = ref(e, "TypeOfServiceRef") or ""
            lijnen[e.get("id")] = {"nr": tekst(e, "PublicCode") or ext or tekst(e, "ShortName"),
                                   "naam": tekst(e, "Name"), "flex": tos.endswith(":Flex")}
        elif t == "ScheduledStopPoint":
            haltes[e.get("id")] = tekst(e, "Name")
            for p in e.iter():
                lt = lokaal(p.tag)
                if lt == "ProjectToPointRef" and p.get("ref"):
                    routepunt_halte[p.get("ref")] = e.get("id")
                elif lt == "StopAreaRef" and p.get("ref"):
                    halte_area[e.get("id")] = p.get("ref")
                elif lt == "pos" and p.text and e.get("id") not in halte_loc:
                    xy = lees_poslist(p, srs)
                    if xy:
                        halte_loc[e.get("id")] = xy[0]
        elif t == "StopArea":
            areas[e.get("id")] = tekst(e, "Name")
        elif t == "RoutePoint":
            for p in e.iter():
                lt = lokaal(p.tag)
                if lt == "ProjectToPointRef" and p.get("ref"):      # andere profielen
                    routepunt_halte.setdefault(e.get("id"), p.get("ref"))
                elif lt == "pos" and p.text:
                    rp_loc[e.get("id")] = lees_poslist(p, srs)[0] if lees_poslist(p, srs) else None
        elif t == "RouteLink":
            ls = next((x for x in e.iter() if lokaal(x.tag) == "LineString"), None)
            geo = lees_poslist(ls, srs) if ls is not None else []
            routelink_id[e.get("id")] = geo
            routelinks[(ref(e, "FromPointRef"), ref(e, "ToPointRef"))] = geo
        elif t == "Route":
            pis = kind(e, "pointsInSequence")
            punten, links = [], []
            if pis is not None:
                for p in pis:
                    r = ref(p, "RoutePointRef")
                    if r:
                        punten.append(r)
                    links.append(ref(p, "OnwardRouteLinkRef"))
            routes[e.get("id")] = {"lijn": ref(e, "LineRef"), "richting": tekst(e, "DirectionType"),
                                   "punten": punten, "links": links}
        elif t in ("ServiceJourneyPattern", "JourneyPattern"):
            jp_route[e.get("id")] = ref(e, "RouteRef")
        elif t == "ServiceJourney":
            jp = ref(e, "ServiceJourneyPatternRef") or ref(e, "JourneyPatternRef")
            if jp:
                ritten[jp] += 1

    def haltenaam(ssp):
        n = haltes.get(ssp, "")
        n = re.sub(r"\s*\((Perron|perron|halte|Halte)[^)]*\)", "", n)
        n = re.sub(r"\s*\(([^)]*)\)", r" \1", n).strip()
        return n or areas.get(halte_area.get(ssp), "")

    route_ritten = Counter()
    for jp, n in ritten.items():
        if jp_route.get(jp):
            route_ritten[jp_route[jp]] += n

    uit = []
    for rid, r in routes.items():
        lijn = lijnen.get(r["lijn"], {"nr": "?", "naam": "", "flex": False})
        if lijn["flex"]:
            continue
        geo = []
        for i, l in enumerate(r["links"]):
            seg = routelink_id.get(l) if l else None
            if seg is None and i + 1 < len(r["punten"]):
                seg = routelinks.get((r["punten"][i], r["punten"][i + 1]))
            if seg:
                geo += seg
            elif i + 1 < len(r["punten"]) and rp_loc.get(r["punten"][i]) and rp_loc.get(r["punten"][i + 1]):
                geo += [rp_loc[r["punten"][i]], rp_loc[r["punten"][i + 1]]]
        geo = ontdubbel(geo)
        if len(geo) < 2:
            continue
        stops = [routepunt_halte[p] for p in r["punten"] if p in routepunt_halte]
        hlt = []
        for p in r["punten"]:
            ssp = routepunt_halte.get(p)
            if not ssp:
                continue
            loc = halte_loc.get(ssp) or rp_loc.get(p)
            if loc:
                hlt.append([round(loc[0], 6), round(loc[1], 6), haltenaam(ssp)])
        uit.append({"id": rid, "lijnid": r["lijn"], "conc": conc, "nr": lijn["nr"], "lijnnaam": lijn["naam"],
                    "richting": r["richting"], "van": haltenaam(stops[0]) if stops else "",
                    "naar": haltenaam(stops[-1]) if stops else "",
                    "ritten": route_ritten.get(rid, 0), "geo": geo, "haltes": hlt})
    return uit

# ---------------------------------------------------------------- schrijven
def veilig(s):
    return re.sub(r'[\\/:*?"<>|]', "-", s).strip()

def lees_eigen_punten():
    """Eigen GPS-punten (export van de GPS-meldingen-pagina) uit data/eigen-punten.json."""
    try:
        with open(os.path.join(ROOT, "data", "eigen-punten.json"), encoding="utf-8") as f:
            return [p for p in json.load(f) if isinstance(p, dict) and "lat" in p and "lon" in p]
    except (OSError, ValueError):
        return []

def peiling(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.degrees(math.atan2((b[1] - a[1]) * k, b[0] - a[0])) % 360

def tot_segment(p, a, b):
    k = math.cos(math.radians(p[0])) * 111320
    ax, ay, bx, by = (a[1] - p[1]) * k, (a[0] - p[0]) * 111320, (b[1] - p[1]) * k, (b[0] - p[0]) * 111320
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)

def eigen_langs(geo, punten, max_m=40):
    """Eigen punten die op (max_m van) de route liggen; met rijrichting alleen als die klopt."""
    if not punten or len(geo) < 2:
        return []
    la, lo = [a for a, _ in geo], [b for _, b in geo]
    uit = []
    for p in punten:
        if not (min(la) - .001 <= p["lat"] <= max(la) + .001 and min(lo) - .002 <= p["lon"] <= max(lo) + .002):
            continue
        best = min(((tot_segment((p["lat"], p["lon"]), geo[i], geo[i + 1]), i) for i in range(len(geo) - 1)))
        if best[0] > max_m:
            continue
        if p.get("dir") is not None:
            verschil = abs((peiling(geo[best[1]], geo[best[1] + 1]) - float(p["dir"]) + 540) % 360 - 180)
            if verschil > 60:
                continue
        uit.append([round(p["lat"], 6), round(p["lon"], 6), (p.get("t") or "Eigen punt").strip(), "Eigen punt"])
    return uit

def gpx(naam, punten, wpts=()):
    """wpts: [lat, lon, naam] (halte) of [lat, lon, naam, soort]; OsmAnd kan ze onderweg aankondigen."""
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    r = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<gpx version="1.1" creator="Qbuzz NeTEx GPX converter" xmlns="http://www.topografix.com/GPX/1/1">',
         f'  <metadata><name>{esc(naam)}</name></metadata>',
         *[f'  <wpt lat="{w[0]:.6f}" lon="{w[1]:.6f}"><name>{esc(w[2])}</name><type>{esc(w[3] if len(w) > 3 else "Halte")}</type></wpt>'
           for w in wpts],
         f'  <trk><name>{esc(naam)}</name><trkseg>']
    r += [f'    <trkpt lat="{a:.7f}" lon="{b:.7f}"/>' for a, b in punten]
    r += ['  </trkseg></trk>', '</gpx>', '']
    return "\n".join(r)

def lijn_sleutel(nr):
    m = re.match(r"(\d+)", nr or "")
    return (int(m.group(1)) if m else 9999, nr)

def bouw(routes, bronnen):
    for d in ("gpx", "data/lijn"):
        shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
        os.makedirs(os.path.join(ROOT, d), exist_ok=True)

    eigen = lees_eigen_punten()
    per_lijn = defaultdict(list)
    nrs = defaultdict(set)
    for r in routes:
        nrs[(REGIO[r["conc"]], r["nr"])].add(r["lijnid"])
    for r in routes:
        nr = r["nr"]
        if len(nrs[(REGIO[r["conc"]], nr)]) > 1:   # zelfde nummer, andere lijn
            nr = f"{nr} ({r['lijnnaam'] or r['lijnid'].split(':')[-1]})"
        per_lijn[(REGIO[r["conc"]], nr)].append(r)

    overzicht = []
    for (regio, nr), rs in sorted(per_lijn.items(), key=lambda kv: (kv[0][0], lijn_sleutel(kv[0][1]))):
        # zelfde geometrie = één variant
        uniek, gezien = [], set()
        for r in sorted(rs, key=lambda r: -r["ritten"]):
            key = (r["richting"], tuple((round(a, 4), round(b, 4)) for a, b in r["geo"][::max(1, len(r["geo"]) // 50)]))
            if key in gezien:
                continue
            gezien.add(key); uniek.append(r)
        regiomap = veilig(regio)
        map_ = os.path.join(ROOT, "gpx", regiomap, veilig(nr))
        os.makedirs(map_, exist_ok=True)
        tellers, varianten = Counter(), []
        for r in uniek:
            basis = f"Lijn {nr} - {r['van']} naar {r['naar']}"
            tellers[basis] += 1
            naam = basis + (f" - variant {tellers[basis]}" if tellers[basis] > 1 else "")
            bestand = veilig(naam) + ".gpx"
            with open(os.path.join(map_, bestand), "w", encoding="utf-8") as f:
                f.write(gpx(naam, r["geo"], r.get("haltes", []) + eigen_langs(r["geo"], eigen)))
            varianten.append({"naam": naam, "richting": r["richting"], "van": r["van"], "naar": r["naar"],
                              "ritten": r["ritten"], "gpx": f"gpx/{regiomap}/{veilig(nr)}/{bestand}",
                              "spoor": [[round(a, 6), round(b, 6)] for a, b in vereenvoudig(r["geo"])],
                              "haltes": r.get("haltes", []),
                              "_geo": r["geo"], "_eigen": eigen_langs(r["geo"], eigen)})

        # hoofdroute heen en terug: drukste route + drukste route die terugrijdt
        heen_terug = None
        if varianten:
            a = varianten[0]
            terug = [v for v in varianten[1:] if v["richting"] != a["richting"]]
            best = None
            for v in terug:
                score = afstand(a["_geo"][-1], v["_geo"][0]) + afstand(v["_geo"][-1], a["_geo"][0])
                if best is None or score < best[0]:
                    best = (score, v)
            if best and best[0] < 3000:
                b = best[1]
                if (b["richting"] or "") < (a["richting"] or "") or "Hoofdstation" in b["van"]:
                    a, b = b, a
                geo = a["_geo"] + b["_geo"][1:]
                naam = f"Lijn {nr} - {a['van']} - {a['naar']} (heen en terug)"
                bestand = veilig(naam) + ".gpx"
                with open(os.path.join(map_, bestand), "w", encoding="utf-8") as f:
                    f.write(gpx(naam, geo, a["haltes"] + a["_eigen"] + b["haltes"] + b["_eigen"]))
                heen_terug = {"naam": naam, "gpx": f"gpx/{regiomap}/{veilig(nr)}/{bestand}",
                              "keer": len(vereenvoudig(a["_geo"])) - 1,
                              "spoor": [[round(x, 6), round(y, 6)] for x, y in vereenvoudig(geo)]}
        for v in varianten:
            v.pop("_geo"); v.pop("_eigen")
        sleutel = f"{regiomap}-{veilig(nr)}"
        lijnnaam = next((r["lijnnaam"] for r in rs if r["lijnnaam"]), "")
        with open(os.path.join(ROOT, "data", "lijn", sleutel + ".json"), "w", encoding="utf-8") as f:
            json.dump({"nr": nr, "regio": regio, "naam": lijnnaam, "heenTerug": heen_terug, "varianten": varianten},
                      f, ensure_ascii=False, separators=(",", ":"))
        overzicht.append({"id": sleutel, "nr": nr, "regio": regio, "naam": lijnnaam,
                          "van": varianten[0]["van"] if varianten else "",
                          "naar": varianten[0]["naar"] if varianten else "",
                          "varianten": len(varianten)})

    with open(os.path.join(ROOT, "data", "lijnen.json"), "w", encoding="utf-8") as f:
        json.dump(overzicht, f, ensure_ascii=False, separators=(",", ":"))
    bronnen["bijgewerkt"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    bronnen["routes"] = len(routes)
    bronnen["lijnen"] = len(overzicht)
    with open(os.path.join(ROOT, "data", "bron.json"), "w", encoding="utf-8") as f:
        json.dump(bronnen, f, ensure_ascii=False, indent=1)
    return overzicht

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--lokaal", nargs="*", help="lokale NeTEx-bestanden (test), naam bevat _GD_/_FY_/_DMG_")
    a = ap.parse_args()

    if a.lokaal:
        bestanden = {}
        for p in a.lokaal:
            c = re.search(r"_(GD|FY)_", os.path.basename(p)).group(1)
            bestanden[c] = {"bestand": os.path.basename(p), "pad": p}
    else:
        bestanden = lijst_bestanden()
        if not bestanden:
            sys.exit("Geen NeTEx-bestanden gevonden op " + BASIS)

    vorige = {}
    try:
        vorige = json.load(open(os.path.join(ROOT, "data", "bron.json"), encoding="utf-8")).get("bestanden", {})
    except Exception:
        pass
    if not a.force and not a.lokaal and {c: v["bestand"] for c, v in bestanden.items()} == {c: v["bestand"] for c, v in vorige.items()}:
        print("Geen nieuwe NeTEx-bestanden; niets te doen.")
        return

    routes = []
    for c, info in sorted(bestanden.items()):
        print("Lezen:", info["bestand"])
        data = open(info["pad"], "rb").read() if "pad" in info else download(info["bestand"])
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        rs = lees_netex(data, c)
        print(f"  {len(rs)} routes")
        routes += rs
        info.pop("pad", None)
    # zelfde route-id uit twee bestanden: één keer
    gezien, uniek = set(), []
    for r in routes:
        if r["id"] not in gezien:
            gezien.add(r["id"]); uniek.append(r)
    ov = bouw(uniek, {"bestanden": bestanden})
    print(f"Klaar: {len(ov)} lijnen, {len(uniek)} routes.")

if __name__ == "__main__":
    main()
