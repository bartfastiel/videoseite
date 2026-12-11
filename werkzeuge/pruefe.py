"""Prüft ein Projekt vor dem Bauen und vor dem Ausrollen – und die Werkzeuge selbst.

    python werkzeuge/pruefe.py [--projekt <ordner>]            Projekt prüfen (Fehler brechen ab, Hinweise nicht)
    python werkzeuge/pruefe.py --final                         streng: fehlende Übersetzungen u. Ä. sind Fehler
    python werkzeuge/pruefe.py --netz                          zusätzlich alle Quellen-URLs abrufen
    python werkzeuge/pruefe.py --werkzeuge                     nur die Selbsttests der Werkzeuge

Projekt: projekt.toml und Kapitel vollständig; Faktentabelle (Status, Quelle, Prüfdatum, Fußnote); jeder Satz
verweist auf Fakten, die es gibt; Sätze zu „geplant“/„annahme“ sagen das auch; Szenen der Grafik passen zu den
Sätzen; data-fakt in der Grafik ist bekannt; Doku-Verweise und Anker gibt es (auch englisch); Übersetzungen und
Zwischenüberschriften; offene en_pruefen; verbotene Wörter aus [pruefung]; nichts, was wie ein Geheimnis aussieht;
Gesamtdauer im erlaubten Rahmen. Rückgabewert 1 bei Fehlern.
"""
from __future__ import annotations

import re
import sys
import unittest
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402

TEXTDATEIEN = {".toml", ".md", ".html", ".js", ".css", ".txt", ".json", ".py"}
# patterns that look like credentials; a hit is an error in any project file
GEHEIMNISSE = [
    (re.compile(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}"), "bcrypt-Hash"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "privater Schlüssel"),
    (re.compile(r"\bsk_[0-9a-f]{40,}\b"), "API-Schlüssel (ElevenLabs?)"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "API-Schlüssel"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "GitHub-Token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS-Schlüssel"),
    (re.compile(r"(?i)\b(passwort|password|api_key|apikey|token|secret)\s*=\s*\"[^\"]{6,}\""), "Zugangsdaten in einer Datei"),
]


class Bericht:
    def __init__(self, streng: bool) -> None:
        self.streng = streng
        self.fehler: list[str] = []
        self.hinweise: list[str] = []

    def fehler_(self, text: str) -> None:
        self.fehler.append(text)

    def hinweis(self, text: str) -> None:
        self.hinweise.append(text)

    def streng_oder_hinweis(self, text: str) -> None:
        (self.fehler if self.streng else self.hinweise).append(text)


def szenen_der_grafik(html: str) -> list[str]:
    return re.findall(r'data-szene="([^"]+)"', html)


def pruefe_projekt(projekt: gemeinsam.Projekt, b: Bericht) -> None:
    e = projekt.einstellungen()
    for feld in ("titel", "kapitel"):
        if not e.get(feld):
            b.fehler_(f"projekt.toml: {feld} fehlt")
    if not e.get("titel_en"):
        b.streng_oder_hinweis("projekt.toml: titel_en fehlt (englische Oberfläche zeigt sonst den deutschen Titel)")
    for name in e.get("kapitel", []):
        ordner = projekt.ordner / "kapitel" / name
        for datei in ("kapitel.toml", "grafik.html"):
            if not (ordner / datei).exists():
                b.fehler_(f"kapitel/{name}/{datei} fehlt")
    if b.fehler:
        return

    # ---- facts
    fakten = projekt.fakten()
    schalter = projekt.schalter()
    heute = date.today()
    for name, f in fakten.items():
        ort = f"fakten.toml [{name}]"
        if not f.get("aussage"):
            b.fehler_(f"{ort}: aussage fehlt")
        if "schalter" in f:
            if f["schalter"] not in schalter:
                b.fehler_(f"{ort}: Schalter {f['schalter']!r} gibt es nicht in projekt.toml [schalter]")
            status = schalter.get(f["schalter"], "")
        else:
            status = f.get("status", "")
        if status not in gemeinsam.STATUS_WERTE:
            b.fehler_(f"{ort}: status {status!r} – erlaubt: {', '.join(gemeinsam.STATUS_WERTE)}")
            continue
        quellen = [str(q) for q in f.get("quelle", [])]
        urls = [q for q in quellen if q.startswith(("http://", "https://"))]
        if status in ("belegt", "eigen", "teilweise") and not quellen:
            b.fehler_(f"{ort}: Status {status} braucht eine quelle (URL oder interner Beleg)")
        if status == "belegt":
            if not urls:
                b.fehler_(f"{ort}: belegt heißt öffentliche Quelle – mindestens eine http(s)-URL in quelle")
            if not f.get("geprueft"):
                b.fehler_(f"{ort}: geprueft (Datum, an dem die Quelle gelesen wurde) fehlt")
            else:
                try:
                    alter = (heute - date.fromisoformat(str(f["geprueft"]))).days
                    if alter > 365:
                        b.hinweis(f"{ort}: Quelle zuletzt vor {alter} Tagen geprüft – erneut lesen")
                except ValueError:
                    b.fehler_(f"{ort}: geprueft muss ein Datum JJJJ-MM-TT sein")
        if urls and not f.get("fussnote"):
            b.fehler_(f"{ort}: fussnote fehlt (Name der Quelle, wie Zuschauer ihn sehen)")
        if urls and f.get("fussnote") and not f.get("fussnote_en"):
            b.streng_oder_hinweis(f"{ort}: fussnote_en fehlt")
        for q in quellen:
            if not q.startswith(("http://", "https://")):
                pfad = projekt.ordner / q.split("#")[0]
                if q.split("#")[0] and not pfad.exists() and "/" in q:
                    b.hinweis(f"{ort}: interner Beleg {q} nicht im Projekt gefunden (Pfad prüfen oder Text statt Pfad)")

    # ---- chapters, sentences, scenes
    dokus = doku_anker(projekt, b)
    verwendet: set[str] = set()
    for k in projekt.alle_kapitel():
        html = (k.ordner / "grafik.html").read_text(encoding="utf-8")
        szenen = szenen_der_grafik(html)
        if len(set(szenen)) != len(szenen):
            b.fehler_(f"{k.name}/grafik.html: Szene doppelt ({', '.join(sorted({s for s in szenen if szenen.count(s) > 1}))})")
        if not k.titel_en:
            b.streng_oder_hinweis(f"{k.name}: titel_en fehlt")
        reihe: list[str] = []
        for i, satz in enumerate(k.saetze, 1):
            ort = f"{k.name} Satz {i}"
            if not satz.text.strip():
                b.fehler_(f"{ort}: text leer")
            if satz.bild not in szenen:
                b.fehler_(f"{ort}: Szene {satz.bild!r} fehlt in grafik.html (data-szene)")
            if not satz.fakten:
                b.fehler_(f"{ort}: keine fakten – jede Aussage braucht einen Eintrag in fakten.toml")
            for fakt in satz.fakten:
                if fakt not in fakten:
                    b.fehler_(f"{ort}: Fakt {fakt!r} fehlt in fakten.toml")
                    continue
                verwendet.add(fakt)
                status = projekt.status(fakt)
                if status in gemeinsam.KENNWOERTER:
                    klein = satz.text.lower()
                    if not any(w in klein for w in gemeinsam.KENNWOERTER[status]):
                        b.fehler_(f"{ort}: stützt sich auf {fakt!r} ({status}), sagt das aber nicht – eines dieser Wörter "
                                  f"verwenden: {', '.join(gemeinsam.KENNWOERTER[status][:6])} …")
            if satz.nur_wenn:
                name, _, wert = satz.nur_wenn.partition("=")
                if name not in schalter:
                    b.fehler_(f"{ort}: nur_wenn nutzt Schalter {name!r}, den es nicht gibt")
            for verweis in satz.doku:
                datei, _, anker = verweis.partition("#")
                if datei not in dokus:
                    b.fehler_(f"{ort}: doku/{datei}.md fehlt")
                elif anker and anker not in dokus[datei]["de"]:
                    b.fehler_(f"{ort}: Anker #{anker} fehlt in doku/{datei}.md")
                elif anker and dokus[datei]["en"] is not None and anker not in dokus[datei]["en"]:
                    b.fehler_(f"{ort}: Anker #{anker} fehlt in doku/{datei}.en.md (feste Anker: ## Titel {{#{anker}}})")
            if not satz.en:
                b.streng_oder_hinweis(f"{ort}: englischer Untertitel (en) fehlt")
            if not satz.kurz or not satz.kurz_en:
                b.streng_oder_hinweis(f"{ort}: Zwischenüberschrift kurz/kurz_en fehlt")
            if satz.en_pruefen:
                b.streng_oder_hinweis(f"{ort}: Text wurde im Teleprompter geändert – en, kurz, kurz_en prüfen, dann "
                                      "en_pruefen entfernen")
        for satz in k.aktive_saetze():
            if not reihe or reihe[-1] != satz.bild:
                if satz.bild in reihe:
                    b.fehler_(f"{k.name}: Szene {satz.bild!r} kommt nicht am Stück (Sätze einer Szene müssen aufeinander folgen)")
                reihe.append(satz.bild)
        for szene in szenen:
            if szene not in reihe:
                b.fehler_(f"{k.name}/grafik.html: Szene {szene!r} hat keinen (aktiven) Satz in kapitel.toml")
        for fakt in re.findall(r'data-fakt="([^"]+)"', html):
            if fakt not in fakten:
                b.fehler_(f"{k.name}/grafik.html: data-fakt {fakt!r} fehlt in fakten.toml")
            verwendet.add(fakt)
    for fakt in sorted(set(fakten) - verwendet):
        b.hinweis(f"fakten.toml [{fakt}]: wird von keinem Satz verwendet")

    # ---- duration
    grenzen = projekt.abschnitt("pruefung").get("dauer")
    if grenzen:
        dauer, geschaetzt = 0.0, False
        for k in projekt.alle_kapitel():
            zeiten = k.arbeit / "zeiten.json"
            import json
            if zeiten.exists():
                daten = json.loads(zeiten.read_text(encoding="utf-8"))
                if [s["text"] for s in daten["saetze"]] == [s.text for s in k.aktive_saetze()]:
                    dauer += daten["dauer"]
                    continue
            geschaetzt = True
            dauer += gemeinsam.VORLAUF + gemeinsam.NACHLAUF + sum(
                len(s.text.split()) / gemeinsam.WOERTER_PRO_SEKUNDE + gemeinsam.PAUSE_ZWISCHEN_SAETZEN + s.pause_danach
                for s in k.aktive_saetze())
        if not grenzen[0] <= dauer <= grenzen[1]:
            b.fehler_(f"Gesamtdauer {dauer:.0f} s{' (geschätzt)' if geschaetzt else ''} liegt außerhalb von "
                      f"{grenzen[0]}–{grenzen[1]} s ([pruefung] dauer)")

    # ---- forbidden words and secrets in every text file of the project
    verboten = [w for w in projekt.abschnitt("pruefung").get("verboten", []) if w]
    for datei in sorted(projekt.ordner.rglob("*")):
        teile = datei.relative_to(projekt.ordner).parts
        if not datei.is_file() or datei.suffix not in TEXTDATEIEN or teile[0] in ("ausgabe", "aufnahmen"):
            continue
        text = datei.read_text(encoding="utf-8", errors="replace")
        rel = datei.relative_to(projekt.ordner).as_posix()
        for wort in verboten:
            if wort.lower() in text.lower():
                b.fehler_(f"{rel}: verbotenes Wort {wort!r}")
        for muster, art in GEHEIMNISSE:
            if muster.search(text):
                b.fehler_(f"{rel}: sieht nach {art} aus – Geheimnisse gehören in Umgebungsvariablen, nie ins Projekt")
    for name in ("aussprache.toml",):
        if (projekt.ordner / name).exists():
            gemeinsam.lies_toml(projekt.ordner / name)


def doku_anker(projekt: gemeinsam.Projekt, b: Bericht) -> dict[str, dict]:
    import markdown
    ergebnis = {}
    ordner = projekt.ordner / "doku"
    for datei in sorted(ordner.glob("*.md")) if ordner.exists() else []:
        if datei.name.endswith(".en.md"):
            continue
        de = markdown.umsetzen(datei.read_text(encoding="utf-8"))
        en_datei = datei.with_name(f"{datei.stem}.en.md")
        en = markdown.umsetzen(en_datei.read_text(encoding="utf-8")) if en_datei.exists() else None
        if not de.titel:
            b.hinweis(f"doku/{datei.name}: keine Überschrift # Titel")
        ergebnis[datei.stem] = {"de": set(de.anker), "en": set(en.anker) if en else None}
    return ergebnis


def pruefe_netz(projekt: gemeinsam.Projekt, b: Bericht) -> None:
    urls: dict[str, str] = {}
    for name, f in projekt.fakten().items():
        for q in f.get("quelle", []):
            if str(q).startswith(("http://", "https://")):
                urls.setdefault(str(q).split()[0], f"fakten.toml [{name}]")
    for datei in sorted((projekt.ordner / "doku").glob("*.md")) if (projekt.ordner / "doku").exists() else []:
        for url in re.findall(r"\]\((https?://[^)\s]+)\)", datei.read_text(encoding="utf-8")):
            urls.setdefault(url, f"doku/{datei.name}")
    print(f"Netz: {len(urls)} Adressen …")
    for url, ort in urls.items():
        anfrage = urllib.request.Request(url, headers={"User-Agent": "videoseite-linkpruefung/1"})
        try:
            with urllib.request.urlopen(anfrage, timeout=20) as antwort:
                status = antwort.status
        except urllib.error.HTTPError as fehler:
            status = fehler.code
        except (urllib.error.URLError, TimeoutError, OSError) as fehler:
            b.fehler_(f"{ort}: {url} nicht erreichbar ({fehler})")
            continue
        if status >= 400:
            b.fehler_(f"{ort}: {url} antwortet mit {status}")
        else:
            print(f"  ✓ {status} {url}")


# ------------------------------------------------------------------------------------------------ tool self-tests

class Werkzeuge(unittest.TestCase):
    def test_markdown_anker_und_tabelle(self):
        import markdown
        d = markdown.umsetzen("# Titel\n\n## Größe & Gewicht {#groesse}\n\n| a | b |\n|:--|--:|\n| 1 | 2 |\n\n## Größe\n")
        self.assertEqual(d.titel, "Titel")
        self.assertIn("groesse", d.anker)
        self.assertEqual(d.ueberschriften["groesse"], "Größe & Gewicht")
        self.assertIn('<div class="tabelle">', d.html)
        self.assertIn("&amp;", d.html)
        self.assertEqual(len(d.anker), len(set(d.anker)))  # duplicate headings get unique anchors

    def test_markdown_links(self):
        import markdown
        d = markdown.umsetzen("Siehe [Glossar](glossar.md#gare) und [Quelle](https://example.org).")
        self.assertIn('href="glossar.html#gare"', d.html)
        self.assertIn('target="_blank"', d.html)
        self.assertIn('rel="noopener noreferrer"', d.html)

    def test_untertitel_zerlegen(self):
        import baue_website
        text = ("Das ist ein recht langer Satz, der für eine Untertitelzeile zu lang ist, und deshalb geteilt wird, "
                "bevor er im Bild erscheint.")
        teile = baue_website.zerlegen(text)
        self.assertGreater(len(teile), 1)
        self.assertEqual(" ".join(teile), text)
        self.assertTrue(all(len(t) <= 84 for t in teile))
        self.assertLessEqual(max(len(z) for z in baue_website.zeilen(teile[0]).split("\n")), 42 + 10)
        self.assertEqual(baue_website.zeit_vtt(3661.5), "01:01:01.500")

    def test_argumente(self):
        argv = ["--projekt", "x", "--final", "01", "--stimme", "ton", "02", "--benutzer", "a:b", "--benutzer=c:d"]
        self.assertEqual(gemeinsam.argumente(argv), ["01", "02"])
        self.assertEqual(gemeinsam.optionen("benutzer", argv), ["a:b", "c:d"])
        self.assertEqual(gemeinsam.option("fehlt", "standard", argv), "standard")

    def test_ip_kuerzen(self):
        import seite_lokal
        self.assertEqual(seite_lokal.ip_kuerzen("203.0.113.77"), "203.0.113.0")
        self.assertEqual(seite_lokal.ip_kuerzen("2001:db8:1:2::5"), "2001:db8::")

    def test_berlin_sommerzeit(self):
        import auswertung
        from datetime import datetime, timezone
        sommer = datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc).timestamp()
        winter = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc).timestamp()
        self.assertEqual(auswertung.berlin(sommer).hour, 12)
        self.assertEqual(auswertung.berlin(winter).hour, 11)

    def test_geschaute_zeit(self):
        import auswertung
        zeilen = []
        for ts, e in [(0, "open"), (1, "play"), (16, "tick"), (31, "tick"), (200, "pause")]:
            zeilen.append('{"ts": %d, "user_id": "u", "status": 204, "request": {"client_ip": "1.2.3.0", '
                          '"uri": "/m?s=abc&e=%s&t=%d&k=1"}}' % (ts, e, ts))
        _, sitzungen = auswertung.log_lesen("\n".join(zeilen))
        ev = sorted(sitzungen[("u", "abc")], key=lambda x: x["ts"])
        geschaut = sum(min(b["ts"] - a["ts"], auswertung.LUECKE) for a, b in zip(ev, ev[1:]) if a["e"] in auswertung.LAUFEND)
        self.assertEqual(geschaut, 15 + 15 + 20)  # the long gap before "pause" counts at most 20 s

    def test_nachbearbeitung_schonend(self):
        import tts
        filter_ = tts.eigene_filter()
        self.assertIn("highpass", filter_)
        self.assertNotIn("afftdn", filter_)  # no noise reduction by default: it makes voices sound tinny
        self.assertIn("afade", filter_)      # fade out instead of a hard cut
        self.assertIn("afftdn", tts.eigene_filter(6))
        self.assertTrue(gemeinsam.LAUTHEIT.startswith("I=-16"))

    def test_aufnahme_schluessel(self):
        import tts
        self.assertEqual(tts.aufnahme_schluessel("Ein  Satz. "), tts.aufnahme_schluessel("Ein Satz."))
        self.assertRegex(tts.aufnahme_schluessel("Ein Satz."), r"^[0-9a-f]{20}$")

    def test_raster(self):
        for fps in (25, 30, 50, 60):
            self.assertAlmostEqual(gemeinsam.RASTER * fps, round(gemeinsam.RASTER * fps))


def main() -> None:
    gemeinsam.utf8_konsole()
    if not gemeinsam.schalter_gesetzt("werkzeuge"):
        projekt = gemeinsam.projekt()
        b = Bericht(streng=gemeinsam.schalter_gesetzt("final"))
        print(f"Projekt: {projekt.ordner}")
        pruefe_projekt(projekt, b)
        if gemeinsam.schalter_gesetzt("netz"):
            pruefe_netz(projekt, b)
        for h in b.hinweise:
            print(f"  Hinweis: {h}")
        for f in b.fehler:
            print(f"  FEHLER: {f}")
        print(f"Projekt: {len(b.fehler)} Fehler, {len(b.hinweise)} Hinweise")
        if b.fehler:
            sys.exit(1)
    print("Werkzeuge:")
    ergebnis = unittest.TextTestRunner(verbosity=1, stream=sys.stdout).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Werkzeuge))
    if not ergebnis.wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    main()
