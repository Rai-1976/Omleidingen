# Lijnen & omleidingen

Dashboard voor chauffeurs: alle Qbuzz-lijnen (Groningen-Drenthe en Fryslân) met hun route als GPX,
en de actieve omleidingen erachter. Navigeren kan in de browser of in OsmAnd.

- `index.html` – het dashboard (GitHub Pages)
- `data/lijnen.json`, `data/lijn/*.json` – routes per lijn (automatisch)
- `data/omleidingen.json` – omleidingen (bijgehouden door Claude)
- `gpx/` – GPX-bestanden per lijn en variant (automatisch)
- `scripts/netex2gpx.py` – zet de NeTEx van het NDOV-loket om naar GPX
- `.github/workflows/dienstregeling.yml` – draait elke nacht en werkt de routes bij als Qbuzz een nieuwe dienstregeling publiceert

Bron dienstregeling: NDOV-loket (open data, CC0).
