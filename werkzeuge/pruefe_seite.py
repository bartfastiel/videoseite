"""Prüft die gebaute Webseite im echten Browser (Chrome/Edge headless) hinter dem lokalen Server mit Basic Auth:
Ohne Anmeldung muss alles gesperrt sein (auch CSS und Video), mit Anmeldung lädt die Seite ohne Fehler und ohne
CSP-Verstöße, Kapitel und Doku-Einträge stehen in der Navigation, das Video spielt, Quellen und Doku-Links erscheinen
zur richtigen Zeit über dem Video und öffnen in neuem Tab, Untertitel folgen der Sprache, Sprunglinks (#t=…) wirken,
die Messung kommt im Log an. Dazu Screenshots für Desktop und Telefon, Deutsch und Englisch.

    python werkzeuge/pruefe_seite.py [--projekt <ordner>] [--vorschau]

Screenshots: <projekt>/ausgabe/pruefung-seite/. Rückgabewert 1, wenn etwas fehlschlägt.
"""
from __future__ import annotations

import base64
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cdp  # noqa: E402
import gemeinsam  # noqa: E402
import seite_lokal  # noqa: E402

GERAETE = {"desktop": (1600, 900, 1, False), "telefon": (390, 844, 3, True)}


class Pruefung:
    def __init__(self) -> None:
        self.fehler: list[str] = []

    def ok(self, bedingung: bool, text: str, zusatz: str = "") -> bool:
        print(f"  {'✓' if bedingung else '✗'} {text}" + (f" – {zusatz}" if zusatz and not bedingung else ""), flush=True)
        if not bedingung:
            self.fehler.append(text + (f" ({zusatz})" if zusatz else ""))
        return bedingung


def warte(seite: cdp.Seite, ausdruck: str, zeitlimit: float = 15):
    ende = time.monotonic() + zeitlimit
    while time.monotonic() < ende:
        wert = seite.auswerten(ausdruck)
        if wert:
            return wert
        time.sleep(0.1)
    return None


def ohne_anmeldung(basis: str, pfade: list[str]) -> dict[str, int]:
    ergebnis = {}
    for pfad in pfade:
        try:
            with urllib.request.urlopen(basis + pfad, timeout=10) as antwort:
                ergebnis[pfad] = antwort.status
        except urllib.error.HTTPError as e:
            ergebnis[pfad] = e.code
    return ergebnis


def seite_vorbereiten(chrome: cdp.Chrome, geraet: str, sprache: str, anmeldung: str) -> cdp.Seite:
    breite, hoehe, dpr, mobil = GERAETE[geraet]
    seite = chrome.neue_seite()
    seite.sende("Network.enable")
    seite.sende("Network.setExtraHTTPHeaders", headers={"Authorization": f"Basic {anmeldung}"})
    seite.sende("Emulation.setDeviceMetricsOverride", width=breite, height=hoehe, deviceScaleFactor=dpr, mobile=mobil)
    if mobil:
        seite.sende("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
    locale = "de-DE" if sprache == "de" else "en-US"
    seite.sende("Emulation.setLocaleOverride", locale=locale)
    # navigator.language decides the interface language (website/sprache.js)
    seite.sende("Page.addScriptToEvaluateOnNewDocument", source=(
        f"Object.defineProperty(navigator, 'language', {{get: () => '{locale}'}});"
        f"Object.defineProperty(navigator, 'languages', {{get: () => ['{locale}']}});"))
    return seite


def bild(seite: cdp.Seite, ziel: Path) -> None:
    ziel.write_bytes(seite.screenshot("png"))


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    vorschau = gemeinsam.schalter_gesetzt("vorschau")
    wurzel = projekt.ausgabe / ("website-vorschau" if vorschau else "website")
    if not (wurzel / "daten.json").exists():
        raise SystemExit(f"{wurzel} fehlt – erst python werkzeuge/baue_website.py{' --vorschau' if vorschau else ''}")
    daten = json.loads((wurzel / "daten.json").read_text(encoding="utf-8"))
    bilder = projekt.ausgabe / "pruefung-seite"
    bilder.mkdir(parents=True, exist_ok=True)
    for alt in bilder.glob("*.png"):
        alt.unlink()
    log = bilder / "zugriffe.log"
    log.write_text("", encoding="utf-8")
    passwort = secrets.token_urlsafe(12)
    server = seite_lokal.server_starten(wurzel, {"pruefung": passwort}, log)
    basis = f"http://127.0.0.1:{server.server_port}/"
    anmeldung = base64.b64encode(f"pruefung:{passwort}".encode()).decode()
    p = Pruefung()

    print("Dateien")
    fehlend = [d for d in [f["datei"] for f in daten["fassungen"]] + [daten["poster"], *daten["untertitel"].values()]
               if not (wurzel / d).exists()]
    p.ok(not fehlend, "Videos, Poster und Untertitel aus daten.json liegen vor", ", ".join(fehlend))
    for d in daten["doku"]:
        for datei in set(d["datei"].values()):
            p.ok((wurzel / datei).exists(), f"Doku-Seite {datei}")

    print("Zugang")
    pfade = ["", "index.html", "stil.css", "player.js", "daten.json", daten["fassungen"][0]["datei"], daten["untertitel"]["de"], "m?e=test"]
    status = ohne_anmeldung(basis, pfade)
    p.ok(all(s == 401 for s in status.values()), "ohne Anmeldung ist alles gesperrt (401), auch CSS, Video und Messpunkt",
         ", ".join(f"/{k} → {v}" for k, v in status.items() if v != 401))

    k_mit_links = [(k, a) for k in daten["kapitel"] for a in k["abschnitte"] if a["links"]]
    with cdp.Chrome(1600, 900, zusatz=("--autoplay-policy=no-user-gesture-required",)) as chrome:
        for sprache in ("de", "en"):
            for geraet in GERAETE:
                print(f"Player {sprache} {geraet}")
                seite = seite_vorbereiten(chrome, geraet, sprache, anmeldung)
                seite.laden(basis)
                bereit = warte(seite, "document.querySelectorAll('#kapitelliste > li.kap').length")
                p.ok(bereit == len(daten["kapitel"]), f"{len(daten['kapitel'])} Kapitel in der Navigation", f"gefunden {bereit}")
                p.ok(seite.auswerten("document.documentElement.lang") == sprache, f"Oberfläche auf {sprache}")
                titel = seite.auswerten("document.querySelector('.kap .kap-titel').textContent")
                p.ok(titel == daten["kapitel"][0]["titel"][sprache], "Kapiteltitel in der Sprache der Oberfläche", titel)
                n_doku = seite.auswerten("document.querySelectorAll('#dokuliste a[target=_blank]').length")
                p.ok(n_doku == len(daten["doku"]), "Dokumentation als Zusatzkapitel (neuer Tab)", f"gefunden {n_doku}")
                p.ok(bool(warte(seite, "document.getElementById('video').readyState >= 1")), "Video-Metadaten geladen")
                if geraet == "desktop":
                    bild(seite, bilder / f"{sprache}-{geraet}-start.png")

                # playback
                gestartet = seite.auswerten("document.getElementById('video').play().then(() => true, e => String(e))")
                p.ok(gestartet is True, "Video startet", str(gestartet))
                t0 = seite.auswerten("document.getElementById('video').currentTime")
                time.sleep(1.5)
                t1 = seite.auswerten("document.getElementById('video').currentTime")
                p.ok(t1 - t0 > 0.8, "Video läuft (Wiedergabe über Range-Anfragen)", f"{t0:.2f} → {t1:.2f}")
                seite.auswerten("document.getElementById('video').pause(); true")
                # timed links over the video
                if k_mit_links:
                    k, a = k_mit_links[len(k_mit_links) // 2]
                    t = round((a["start"] + a["ende"]) / 2, 2)
                    seite.auswerten(f"(() => {{ const v = document.getElementById('video'); v.currentTime = {t}; "
                                    "return new Promise(r => v.addEventListener('seeked', () => r(true), {once: true})); })()")
                    n = warte(seite, "[...document.querySelectorAll('#einblendungen .einblendung:not(.weg)')]"
                                     ".filter(e => e.getBoundingClientRect().width > 0).length", 5)
                    p.ok(n == len(a["links"]), f"{len(a['links'])} Einblendung(en) sichtbar bei {t:.1f} s", f"gefunden {n}")
                    neu = seite.auswerten("[...document.querySelectorAll('#einblendungen a')].every(a => a.target === '_blank' "
                                          "&& a.rel.includes('noopener'))")
                    p.ok(bool(neu), "Einblendungen öffnen in neuem Tab (target=_blank, noopener)")
                    erwartet = [daten["links"][i]["titel"][sprache] for i in a["links"]]
                    gezeigt = seite.auswerten("[...document.querySelectorAll('#einblendungen .einblendung:not(.weg) .titel')]"
                                              ".map(e => e.textContent)")
                    p.ok(gezeigt == erwartet, "Beschriftung der Einblendungen in der Sprache der Oberfläche", str(gezeigt))
                    ut = seite.auswerten("document.querySelector('#untertitel span').textContent")
                    if sprache == daten["ton"]:
                        p.ok(not ut, "Untertitel aus, wenn die Oberfläche die Sprache des Tons hat", ut)
                    else:
                        p.ok(bool(ut), f"Untertitel ({sprache}) an, weil der Ton {daten['ton']} ist", "leer")
                    if geraet == "desktop" and sprache == "de":
                        # a click is measured; the external page itself is not opened (no network during the check)
                        seite.auswerten("document.addEventListener('click', e => { if (e.target.closest('#einblendungen a')) "
                                        "e.preventDefault(); }, true); document.querySelector('#einblendungen a').click(); true")
                    seite.auswerten("document.getElementById('hinweis-ok').click(); "
                                    "document.getElementById('player').classList.add('steuerung-sichtbar'); true")
                    time.sleep(0.6)
                    bild(seite, bilder / f"{sprache}-{geraet}-einblendung.png")

                if geraet == "telefon":
                    seite.auswerten("window.scrollTo(0, 420); true")
                    time.sleep(0.3)
                    bild(seite, bilder / f"{sprache}-{geraet}-navigation.png")
                p.ok(not seite.fehler, "keine Fehler in der Konsole (auch keine CSP-Verstöße)", " | ".join(seite.fehler[:3]))
                chrome.schliesse_seite(seite)

            print(f"Sprunglink und Unterseiten {sprache}")
            seite = seite_vorbereiten(chrome, "desktop", sprache, anmeldung)
            ziel = min(20, int(daten["dauer"] // 2))
            seite.laden(basis + f"#t={ziel}")
            warte(seite, "document.querySelectorAll('#kapitelliste > li.kap').length")
            t = warte(seite, "document.getElementById('video').currentTime || 0", 10) or 0
            p.ok(abs(t - ziel) < 1, f"#t={ziel} springt an die Stelle", f"{t:.1f} s")
            doku = next((link for link in daten["links"] if link["art"] == "doku"), None)
            if doku:
                url = doku["url"][sprache]
                seite.laden(basis + url)
                anker = url.split("#", 1)[1] if "#" in url else ""
                p.ok(not anker or bool(seite.auswerten(f"!!document.getElementById({json.dumps(anker)})")), f"Doku-Anker {url}")
                bild(seite, bilder / f"{sprache}-doku.png")
            for unterseite in ("quellen.html", "impressum.html", "datenschutz.html"):
                seite.laden(basis + unterseite)
                if unterseite == "quellen.html":
                    n = warte(seite, "document.querySelectorAll('#liste li').length", 5) or 0
                    erwartet = sum(len(k["quellen"]) for k in daten["kapitel"])
                    p.ok(n == erwartet, f"Quellenseite listet {erwartet} Quellen", f"gefunden {n}")
                sichtbar = seite.auswerten(f"[...document.querySelectorAll('main section[lang], main p[lang]')]"
                                           f".filter(e => e.offsetParent !== null).every(e => e.lang === '{sprache}')")
                p.ok(bool(sichtbar), f"{unterseite}: nur Text in {sprache} sichtbar")
                bild(seite, bilder / f"{sprache}-{unterseite.removesuffix('.html')}.png")
            p.ok(not seite.fehler, "Unterseiten ohne Konsolenfehler", " | ".join(seite.fehler[:3]))
            chrome.schliesse_seite(seite)

    time.sleep(0.3)
    server.shutdown()
    print("Messung")
    eintraege = [json.loads(z) for z in log.read_text(encoding="utf-8").splitlines() if z.strip()]
    uris = [e["request"]["uri"] for e in eintraege]
    p.ok(any(u == "/" for u in uris), "Aufruf der Startseite im Log")
    for ereignis in ("open", "play", "pause", "link"):
        p.ok(any(f"e={ereignis}" in u for u in uris), f"Ereignis „{ereignis}“ im Log")
    p.ok(all(e["user_id"] == "pruefung" for e in eintraege), "Benutzer aus Basic Auth im Log")
    p.ok(all(e["request"]["client_ip"].endswith(".0") or e["request"]["client_ip"].endswith("::") for e in eintraege),
         "IP-Adressen gekürzt")
    p.ok(not any(u.startswith(("/stil", "/video", "/player")) for u in uris), "nur Startseite und Messpunkt protokolliert")

    print(f"\nScreenshots: {bilder}")
    if p.fehler:
        print(f"{len(p.fehler)} Prüfung(en) fehlgeschlagen:\n- " + "\n- ".join(p.fehler))
        sys.exit(1)
    print("Alles in Ordnung.")


if __name__ == "__main__":
    main()
