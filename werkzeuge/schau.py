"""Schnellvorschau ohne Rendern: öffnet die Grafik eines Kapitels im Browser und spielt sie in Echtzeit zum Ton ab
(mit Schieberegler und Leertaste). Ideal, um an grafik.html zu arbeiten: speichern, im Browser neu laden (F5).

    python werkzeuge/schau.py [--projekt <ordner>] 02

Braucht den Ton des Kapitels (ausgabe/kapitel/<name>/ton.wav und zeiten.json); fehlt er oder hat sich der Text
geändert, wird er vorher vertont (schnell, ohne Grafik). Was die Vorschau zeigt, ist bis auf ruckelfreie
Wiedergabe genau das, was baue.py rendert – dieselben Zeiten, dieselben Daten.
"""
from __future__ import annotations

import json
import re
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baue  # noqa: E402
import gemeinsam  # noqa: E402


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    namen = gemeinsam.argumente()
    if len(namen) != 1:
        raise SystemExit("Ein Kapitel angeben, z. B.: python werkzeuge/schau.py 02")
    kapitel = projekt.finde_kapitel(namen[0])
    zeiten_datei = kapitel.arbeit / "zeiten.json"
    aktuell = False
    if zeiten_datei.exists():
        zeiten = json.loads(zeiten_datei.read_text(encoding="utf-8"))
        aktuell = [s["text"] for s in zeiten["saetze"]] == [s.text for s in kapitel.aktive_saetze()]
    if not aktuell:
        print(f"== Ton für {kapitel.name} …")
        stimme = ["--stimme", gemeinsam.option("stimme")] if gemeinsam.option("stimme") else []
        gemeinsam.lauf(gemeinsam.tts_python(), gemeinsam.WERKZEUGE / "tts.py", "--projekt", projekt.ordner, *stimme, kapitel.name)
    zeiten = json.loads(zeiten_datei.read_text(encoding="utf-8"))
    video = {**zeiten, **baue.grafik_daten(kapitel, final=False), "live": {"ton": (kapitel.arbeit / "ton.wav").as_uri()}}
    html = (kapitel.ordner / "grafik.html").read_text(encoding="utf-8")
    kopf = (f'<base href="{kapitel.ordner.as_uri()}/">\n'
            f"<script>window.VIDEO = {json.dumps(video, ensure_ascii=False)};</script>\n")
    html, anzahl = re.subn(r"(<head[^>]*>)", lambda m: m[1] + "\n" + kopf, html, count=1, flags=re.I)
    if not anzahl:
        raise SystemExit(f"{kapitel.ordner / 'grafik.html'}: kein <head> gefunden")
    ziel = kapitel.arbeit / "schau.html"
    ziel.write_text(html, encoding="utf-8")
    print(f"Vorschau: {ziel}\n  Leertaste: Wiedergabe · Regler: springen · nach Änderungen an grafik.html dieses Skript "
          f"erneut starten (Text) oder einfach F5 (nur Grafik)")
    webbrowser.open(ziel.as_uri())


if __name__ == "__main__":
    main()
