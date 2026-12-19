# Werkafspraken voor deze opslagplaats

- Taal: Nederlands. Eigenaar: buschauffeur Qbuzz, Garage Koningsweg Groningen.
- `gpx/` en `data/lijnen.json`, `data/lijn/`, `data/bron.json` worden elke nacht door `.github/workflows/dienstregeling.yml` opnieuw gemaakt uit de NeTEx van het NDOV-loket. Niet met de hand wijzigen.
- Omleidingen staan in `data/omleidingen.json` (lijst objecten) en hun GPX-bestanden in `omleidingen/`.
  Object: `{id, nr, plaats, traject, lijnen:["76"], regio:"Groningen-Drenthe", van:"YYYY-MM-DDTHH:MM", tot:"...", reden, vervalt:[], tijdelijk:[], opmerking?, routes:[{naam, tekst, track:[[lat,lon]...], punten:[{p:[lat,lon], t:"afslag"}]}], gpx:[{lijn:"76", naam, pad:"omleidingen/....gpx"}]}`.
  Optioneel `lijnids:["Groningen-Drenthe-1 (P+R Reitdiep - Zernike - Hoofdstation)"]` als een lijnnummer dubbel voorkomt.
- Werkwijze voor een omleidings-PDF: volg de skill `omleiding-verwerken` (GPX per lijn en richting, Valhalla costing bus, waypoints per afslag).
- Verlopen omleidingen (tot > 2 dagen geleden) mogen weg, met hun GPX in `omleidingen/`.
- Site: GitHub Pages vanaf `main` (root). Dashboard: `index.html`.
- Commit-berichten in het Nederlands.
- Agenda: na elke wijziging van `dashboard/diensten.json` `python3 tools/maak_agenda.py .` draaien (abonnement `dashboard/agenda/qbuzz.ics`, agenda "Qbuzz", per afspraak alleen melding 15 min vooraf).
- Na elke wijziging van `dashboard/diensten.json` ook `python3 tools/koppel_gpx.py .` draaien: dat koppelt elke rit aan precies het stuk route van halte tot halte (GPX in `dienstgpx/`). Afkortingen komen uit `data/afkortingen.json` (officiële Qbuzz-lijst); alleen als een halte daar niet in staat of anders heet in de dienstregeling, valt het script terug op `VAST` en een vergelijking op letters.
