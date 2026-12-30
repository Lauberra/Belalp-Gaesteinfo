# Belalp Gästeinfo

Inoffizielle Gästeübersicht für Blatten-Belalp. Die Seite (`index.html`) liest den Live-Status aus `status.json`.
Ein GitHub-Workflow erzeugt diese Datei automatisch neu, ganz ohne Claude.

## Wie es funktioniert

- `scripts/update_status.py` liest
  - den Pisten- und Anlagenstatus von https://www.belalp.ch/de/pisten-status (die Seite wird serverseitig gerendert, das Skript liest die CSS-Klassen `season-report__…`),
  - das Wetter für 3914 Belalp von der MeteoSchweiz-App-API (`plz=391401`).
- `.github/workflows/update-status.yml` lässt das Skript zwischen 06 und 18 Uhr zweimal pro Stunde laufen und committet `status.json` nur, wenn sich etwas geändert hat.
- GitHub Pages veröffentlicht nach jedem Commit automatisch die neue Version.

## Einrichten (einmalig, ca. 5 Minuten)

1. Auf GitHub ein neues **öffentliches** Repository anlegen, z. B. `belalp-gaesteinfo`.
2. Den Inhalt dieses Ordners hochladen (inkl. des versteckten Ordners `.github`), zum Beispiel so:
   ```bash
   git init && git add . && git commit -m "Belalp Gästeinfo"
   git branch -M main
   git remote add origin https://github.com/<user>/belalp-gaesteinfo.git
   git push -u origin main
   ```
3. **Settings → Pages**: Source «Deploy from a branch», Branch `main`, Ordner `/ (root)`, speichern.
   Die Seite ist danach unter `https://<user>.github.io/belalp-gaesteinfo/` erreichbar.
4. **Settings → Actions → General → Workflow permissions**: «Read and write permissions» wählen, speichern.
5. **Actions → Status aktualisieren → Run workflow** einmal von Hand starten und prüfen, ob der Lauf grün ist.

## Lokal testen

```bash
pip install -r requirements.txt
python scripts/update_status.py                    # holt live und schreibt status.json
python scripts/update_status.py --html tests/fixture.html --out /tmp/test.json --ohne-wetter
python -m http.server 8000                         # dann http://localhost:8000 öffnen
```

## Wenn etwas nicht mehr stimmt

- **Workflow rot mit «Pistenseite nicht lesbar»**: belalp.ch hat das Layout geändert oder blockiert die Anfrage.
  `status.json` bleibt dann auf dem letzten Stand, die Seite zeigt weiter den alten Zeitstempel.
  Die Selektoren stehen oben in `update_status.py` (`SEKTIONEN`, `GRAD_PISTE`, `SCHNEESCHUH_TYPE_ID`).
- **Wetter fehlt**: Ist die MeteoSchweiz-API nicht erreichbar, bleibt das alte Wetter stehen (nur eine Warnung im Log).
- **Saisonstart** ändern: in `status.json` das Feld `saisonstart` von Hand anpassen. Das Skript übernimmt es bei jedem Lauf.
- **Zeitplan**: Die Cron-Zeiten im Workflow sind in UTC. Im Sommer (UTC+2) verschiebt sich das Fenster um eine Stunde.

## Hinweise

- Namen von Wanderwegen kommen jetzt exakt so, wie belalp.ch sie schreibt (z. B. «Wanderung von Bergstation Luftseilbahn - Bruchegg - Aletschbord»).
- Der Knopf «Jetzt abgleichen» in `index.html` erscheint nur innerhalb von claude.ai und ist auf GitHub Pages automatisch ausgeblendet.
- Inoffizielle Seite, kein Angebot der Belalp Bahnen AG. Daten ohne Gewähr.
