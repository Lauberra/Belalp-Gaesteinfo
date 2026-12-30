#!/usr/bin/env python3
"""Erzeugt status.json für die Belalp Gästeinfo.

Quellen:
  - Pisten- und Anlagenstatus: https://www.belalp.ch/de/pisten-status (HTML)
  - Wetter 3914 Belalp:        MeteoSchweiz-App-API, plz=391401

Aufruf:
  python scripts/update_status.py            # schreibt status.json im Repo-Root
  python scripts/update_status.py --out x.json
  python scripts/update_status.py --html seite.html   # offline testen

Exit-Codes: 0 = geschrieben oder unverändert, 1 = Pistenseite nicht lesbar.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

PISTEN_URL = "https://www.belalp.ch/de/pisten-status"
WETTER_URL = "https://app-prod-ws.meteoswiss-app.ch/v1/plzDetail?plz=391401"
TZ = ZoneInfo("Europe/Zurich")
UA = "Mozilla/5.0 (compatible; BelalpGaesteinfo/1.0; +https://github.com/)"

MONATE = {m: i + 1 for i, m in enumerate(
    ["januar", "februar", "märz", "april", "mai", "juni", "juli",
     "august", "september", "oktober", "november", "dezember"])}

# Skipisten: data-type-id -> grad
GRAD_PISTE = {"13": "einfach", "14": "mittelschwer", "15": "schwer",
              "16": "skiroute", "17": "einfach"}  # 17 = «blau / rote Piste»

# Abschnitt auf belalp.ch -> Liste in status.json
SEKTIONEN = {
    "facilities": "anlagen",
    "slopes": "pisten",
    "hiking": "winterwandern",       # Schneeschuh wird per type-id abgetrennt
    "tobogganing": "schlitteln",
    "snowparks": "parks",
    "crossCountrySkiing": "langlauf",
    "miscellaneous": "weitere",
}
SCHNEESCHUH_TYPE_ID = "26"

NR_RE = re.compile(r"^(\d+[a-z]?|[A-Z])\s+(.+)$")


def txt(el):
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""


def swiss(s):
    return s.replace("ß", "ss")


def parse_km(s):
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*km", s or "")
    return round(float(m.group(1).replace(",", ".")), 2) if m else None


def parse_grad(raw, kategorie, type_id):
    if kategorie != "pisten":
        return raw or None
    if type_id in GRAD_PISTE:
        return GRAD_PISTE[type_id]
    r = raw.lower()
    if "skiroute" in r or "gelb" in r:
        return "skiroute"
    if "blau" in r or "einfach" in r:
        return "einfach"          # auch «blau / rote Piste»
    if "rot" in r or "mittel" in r:
        return "mittelschwer"
    if "schwarz" in r or "schwer" in r:
        return "schwer"
    return raw or None


def parse_update(s):
    # «Letztes Update: 30. Dezember 2026, 9.30 Uhr»
    m = re.search(r"(\d{1,2})\.\s*([A-Za-zäöüÄÖÜ]+)\s+(\d{4}),\s*(\d{1,2})[.:](\d{2})", s)
    if not m:
        raise ValueError(f"Zeitstempel nicht erkannt: {s!r}")
    d, mon, y, hh, mm = m.groups()
    dt = datetime(int(y), MONATE[mon.lower()], int(d), int(hh), int(mm), tzinfo=TZ)
    return dt.isoformat(timespec="seconds")


def parse_cm_paar(s):
    a = re.findall(r"(\d+)\s*cm", s)
    return (int(a[0]), int(a[1])) if len(a) >= 2 else (None, None)


def parse_tile(tile, kategorie):
    titel = txt(tile.select_one(".season-report__tile-title-text"))
    status = txt(tile.select_one(".season-report__tile-status-text"))
    detail = txt(tile.select_one(".report-status__detail"))
    laenge = txt(tile.select_one(".season-report__tile-meta-info-length"))
    grad_raw = txt(tile.select_one(".season-report__tile-meta-info-difficulty"))
    type_id = tile.get("data-type-id", "")

    eintrag = {}
    if kategorie == "anlagen":
        eintrag["name"] = titel           # exakt, inkl. Anlagennummer
    else:
        m = NR_RE.match(titel)
        if m:
            eintrag["nr"], eintrag["name"] = m.group(1), m.group(2)
        else:
            eintrag["name"] = titel
    km = parse_km(laenge)
    if km is not None:
        eintrag["km"] = km
    grad = parse_grad(grad_raw, kategorie, type_id)
    if grad:
        eintrag["grad"] = grad
    eintrag["betrieb"] = status
    eintrag["zustand"] = detail
    return eintrag, type_id


def parse_pistenseite(html):
    soup = BeautifulSoup(html, "html.parser")
    root = soup.select_one(".js-season-report")
    if root is None:
        raise ValueError("Block .js-season-report nicht gefunden – Seitenlayout geändert?")

    aktualisiert = parse_update(txt(root.select_one(".season-report__last-update")))

    schnee = {"ortCm": None, "bergCm": None, "neuOrtCm": None, "neuBergCm": None,
              "letzterSchneefall": None}
    for item in root.select(".season-report__stats-item"):
        label = txt(item.select_one(".season-report__stats-item-label")).lower()
        wert = txt(item.select_one(".season-report__stats-item-value"))
        if label.startswith("schneehöhe"):
            schnee["ortCm"], schnee["bergCm"] = parse_cm_paar(wert)
        elif label.startswith("neuschnee"):
            schnee["neuOrtCm"], schnee["neuBergCm"] = parse_cm_paar(wert)
        elif label.startswith("letzter schneefall"):
            m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", wert)
            if m:
                schnee["letzterSchneefall"] = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"

    lawinen = {"stufe": None, "text": ""}
    lw = root.select_one(".season-report__avalanche-danger-item")
    if lw:
        st = lw.select_one(".season-report__avalanche-danger-item-status")
        if st and txt(st).isdigit():
            lawinen["stufe"] = int(txt(st))
        rest = txt(lw).replace(txt(lw.select_one(".season-report__avalanche-danger-item-label")), "", 1)
        rest = rest.replace(txt(st), "", 1) if st else rest
        lawinen["text"] = swiss(rest.strip())

    km_total = None
    t = root.select_one('.season-report__status-tile[data-type="slope"] .season-report__status-tile-text')
    m = re.search(r"von\s+(\d+(?:[.,]\d+)?)\s*km", txt(t))
    if m:
        v = float(m.group(1).replace(",", "."))
        km_total = int(v) if v.is_integer() else v

    listen = {k: [] for k in ["anlagen", "pisten", "winterwandern", "schneeschuh",
                              "schlitteln", "parks", "langlauf", "weitere"]}
    for sektion, kategorie in SEKTIONEN.items():
        box = root.select_one(f".season-report__{sektion}")
        if not box:
            continue
        for tile in box.select(".season-report__tile"):
            eintrag, type_id = parse_tile(tile, kategorie)
            ziel = kategorie
            if sektion == "hiking" and type_id == SCHNEESCHUH_TYPE_ID:
                ziel = "schneeschuh"
            listen[ziel].append(eintrag)

    if not listen["anlagen"] and not listen["pisten"]:
        raise ValueError("Keine Anlagen und Pisten gefunden – Seitenlayout geändert?")

    return {"aktualisiert": aktualisiert, "schnee": schnee, "lawinen": lawinen,
            "pistenKmTotal": km_total, **listen}


def num(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def lade_wetter(alt):
    try:
        r = requests.get(WETTER_URL, headers={"User-Agent": UA, "Accept": "application/json"}, timeout=30)
        r.raise_for_status()
        j = r.json()
        cw = j["currentWeather"]
        stand = datetime.fromtimestamp(cw["time"] / 1000, timezone.utc).astimezone(TZ)
        heute = datetime.now(TZ).date().isoformat()
        tage = [{"datum": f["dayDate"], "icon": f["iconDay"],
                 "max": num(f["temperatureMax"]), "min": num(f["temperatureMin"]),
                 "niederschlagMm": float(f.get("precipitation") or 0.0)}
                for f in j.get("forecast", []) if f["dayDate"] >= heute]
        return {"ort": "3914 Belalp", "quelle": "MeteoSchweiz",
                "stand": stand.isoformat(timespec="seconds"),
                "aktuell": {"temp": cw["temperature"], "icon": cw["icon"]},
                "tage": tage}
    except Exception as e:  # Wetter ist optional: alten Stand behalten
        print(f"Warnung: Wetter nicht lesbar ({e}) – alter Stand bleibt.", file=sys.stderr)
        return alt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "status.json"))
    ap.add_argument("--html", help="Pistenseite aus Datei statt von belalp.ch lesen")
    ap.add_argument("--ohne-wetter", action="store_true")
    a = ap.parse_args()

    out = Path(a.out)
    alt = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}

    try:
        if a.html:
            html = Path(a.html).read_text(encoding="utf-8")
        else:
            r = requests.get(PISTEN_URL, headers={"User-Agent": UA, "Accept-Language": "de-CH,de"}, timeout=30)
            r.raise_for_status()
            html = r.text
        p = parse_pistenseite(html)
    except Exception as e:
        print(f"Fehler: Pistenseite nicht lesbar – nichts geschrieben. {e}", file=sys.stderr)
        return 1

    neu = {
        "quelle": PISTEN_URL,
        "aktualisiert": p["aktualisiert"],
        "saisonstart": alt.get("saisonstart", "2026-12-12"),
        "schnee": p["schnee"],
        "lawinen": p["lawinen"],
        "pistenKmTotal": p["pistenKmTotal"] or alt.get("pistenKmTotal"),
        **{k: p[k] for k in ["anlagen", "pisten", "winterwandern", "schneeschuh",
                             "schlitteln", "parks", "langlauf", "weitere"]},
        "wetter": alt.get("wetter") if a.ohne_wetter else lade_wetter(alt.get("wetter")),
    }

    if neu == alt:
        print("Keine Änderung.")
        return 0
    out.write_text(json.dumps(neu, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    offen = sum(1 for x in neu["anlagen"] if x["betrieb"].lower() == "offen")
    km = sum(x.get("km", 0) for x in neu["pisten"] if x["betrieb"].lower() == "offen")
    print(f"status.json geschrieben: Stand {neu['aktualisiert']}, Anlagen {offen}/{len(neu['anlagen'])}, "
          f"Pisten {km:.0f}/{neu['pistenKmTotal']} km, Lawinen {neu['lawinen']['stufe']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
