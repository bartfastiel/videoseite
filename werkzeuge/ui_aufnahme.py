"""Nimmt Web-Oberflächen Bild für Bild mit virtueller Zeit auf – statt einer Bildschirmaufnahme. Jedes Bild entsteht
exakt zur gewünschten Zeit, unabhängig von der Auslastung des Rechners, und jeder Lauf liefert dieselben Bilder.
Das Ergebnis ist eine Bildfolge, die eine Kapitelgrafik mit B.folge() zeigt (baue.py reicht sie weiter).

    python werkzeuge/ui_aufnahme.py [--projekt <ordner>] [name …]           Vorschau-Größe
    python werkzeuge/ui_aufnahme.py [--projekt <ordner>] --final [name …]   Größe für den Final-Bau

Szenen stehen in projekt.toml:

    [[aufnahme]]
    name = "ofen-app"                  # → ausgabe/folgen/ofen-app/0001.jpg … (final: ofen-app-final/)
    seite = "material/ofen-app.html"   # Datei im Projekt oder http(s)-Adresse einer laufenden App
    anhang = "?demo#/start"            # optional: Query und Hash
    groesse = [800, 600]               # CSS-Pixel der Seite
    anzeige_breite = 640               # so breit erscheint die Folge in der 1920 px breiten Grafik
    vorlauf = 0.5                      # virtuelle Sekunden vor dem ersten Bild (nicht aufgenommen)
    dauer = 8                          # aufgenommene Sekunden
    fps = 30
    aktionen = [{ bei = 2.0, js = "document.querySelector('#start').click()" }]

Die Seite läuft mit werkzeuge/zeitmaschine.js: Date, Timer, requestAnimationFrame, Zufall und CSS-Animationen
folgen der virtuellen Uhr. Netzwerkanfragen laufen in Echtzeit – für Aufnahmen Daten lokal oder simuliert bereitstellen.
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cdp  # noqa: E402
import gemeinsam  # noqa: E402

ZEITMASCHINE = (gemeinsam.WERKZEUGE / "zeitmaschine.js").read_text(encoding="utf-8")


def aufnehmen(projekt: gemeinsam.Projekt, szene: dict, final: bool) -> None:
    name = szene["name"]
    css_breite, css_hoehe = szene.get("groesse", [1920, 1080])
    ausgabe_breite = projekt.video()["final" if final else "vorschau"][0]
    faktor = szene.get("anzeige_breite", 1920) / css_breite * ausgabe_breite / 1920
    fps = int(szene.get("fps", 30))
    ordner = projekt.ausgabe / "folgen" / (name + ("-final" if final else ""))
    shutil.rmtree(ordner, ignore_errors=True)
    ordner.mkdir(parents=True)
    seite_angabe = str(szene["seite"])
    if seite_angabe.startswith(("http://", "https://")):
        url = seite_angabe + szene.get("anhang", "")
    else:
        datei = (projekt.ordner / seite_angabe).resolve()
        if not datei.exists():
            raise SystemExit(f"[[aufnahme]] {name}: {datei} gibt es nicht")
        url = datei.as_uri() + szene.get("anhang", "")
    breite, hoehe = round(css_breite * faktor), round(css_hoehe * faktor)
    print(f"== {name}: {breite}×{hoehe} @ {fps}, {szene['dauer']} s", flush=True)
    with cdp.Chrome(css_breite, css_hoehe) as chrome:
        seite = chrome.seite()
        seite.sende("Emulation.setTimezoneOverride", timezoneId=szene.get("zeitzone", "Europe/Berlin"))
        seite.sende("Emulation.setLocaleOverride", locale=szene.get("locale", "de-DE"))
        seite.sende("Emulation.setDeviceMetricsOverride", width=css_breite, height=css_hoehe, deviceScaleFactor=faktor, mobile=False)
        seite.sende("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "no-preference"}])
        seite.sende("Page.addScriptToEvaluateOnNewDocument", source=ZEITMASCHINE)
        seite.laden(url)
        seite.auswerten("document.fonts.ready.then(() => true)")
        schritt = 1000 / fps
        # warm-up in frame steps as well, so animation-frame driven code behaves exactly as while recording
        vorlauf = round(float(szene.get("vorlauf", 0)) * fps)
        for i in range(1, vorlauf + 1):
            seite.auswerten(f"__zeit.advance({i * schritt})")
        anzahl = round(float(szene["dauer"]) * fps)
        aktionen = {round(float(a["bei"]) * fps): a["js"] for a in szene.get("aktionen", [])}
        beginn = time.monotonic()
        for bild in range(anzahl):
            if bild in aktionen:
                seite.auswerten(f"(() => {{ {aktionen[bild]}; return true; }})()")
            if seite.auswerten(f"__zeit.advance({(vorlauf + bild + 1) * schritt})"):
                raise SystemExit(f"{name}, Bild {bild + 1}: Skriptfehler in der Seite:\n{seite.auswerten('__zeit.errors.join(String.fromCharCode(10))')}")
            if seite.fehler:
                raise SystemExit(f"{name}, Bild {bild + 1}: {seite.fehler[0]}")
            (ordner / f"{bild + 1:04d}.jpg").write_bytes(seite.screenshot("jpeg", 94))
            if bild % fps == 0:
                print(f"   {bild / fps:.0f} s / {szene['dauer']} s", end="\r", flush=True)
    (ordner / "fertig").write_text(f"{fps}\n", encoding="utf-8")
    print(f"   {anzahl} Bilder in {time.monotonic() - beginn:.0f} s → {ordner}")


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    szenen = projekt.einstellungen().get("aufnahme", [])
    if not szenen:
        raise SystemExit("Keine [[aufnahme]] in projekt.toml.")
    namen = gemeinsam.argumente()
    unbekannt = set(namen) - {s["name"] for s in szenen}
    if unbekannt:
        raise SystemExit(f"Unbekannte Aufnahme: {', '.join(sorted(unbekannt))}")
    for szene in szenen:
        if not namen or szene["name"] in namen:
            aufnehmen(projekt, szene, gemeinsam.schalter_gesetzt("final"))


if __name__ == "__main__":
    main()
