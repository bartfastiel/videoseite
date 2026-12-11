"""Schreibt das Drehbuch als lesbares Markdown: je Kapitel die Sätze mit Szene, englischem Untertitel, Zeit (falls
schon vertont) und den Fakten dahinter – mit Status und Quelle. Zum Durchlesen und Freigeben, bevor gerendert wird,
und zum Weitergeben an jemanden, der die Aussagen prüfen soll.

    python werkzeuge/drehbuch.py [--projekt <ordner>] [--aus <datei.md>]

Standard-Ausgabe: <projekt>/ausgabe/drehbuch.md
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402

STATUS_ZEICHEN = {"belegt": "✓ belegt", "eigen": "● eigen", "teilweise": "◐ teilweise", "geplant": "○ geplant",
                  "annahme": "≈ Annahme"}


def zeit(s: float) -> str:
    return f"{int(s // 60)}:{s % 60:04.1f}"


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    e = projekt.einstellungen()
    fakten = projekt.fakten()
    zeilen = [f"# Drehbuch: {e.get('titel', '')}", ""]
    if e.get("titel_en"):
        zeilen += [f"*{e['titel_en']}*", ""]
    gesamt, benutzte = 0.0, []
    for nr, k in enumerate(projekt.alle_kapitel(), 1):
        zeiten = {}
        datei = k.arbeit / "zeiten.json"
        if datei.exists():
            daten = json.loads(datei.read_text(encoding="utf-8"))
            zeiten = {s["text"]: s for s in daten["saetze"]}
            if len(zeiten) == len(k.aktive_saetze()):
                gesamt += daten["dauer"]
        zeilen += [f"## {nr}. {k.titel}" + (f" · *{k.titel_en}*" if k.titel_en else ""), ""]
        for i, satz in enumerate(k.saetze, 1):
            z = zeiten.get(satz.text)
            kopf = f"**{i}.** `{satz.bild}`" + (f" · {zeit(z['start'])}–{zeit(z['ende'])}" if z else "")
            if satz.nur_wenn:
                kopf += f" · nur wenn {satz.nur_wenn}" + ("" if satz in k.aktive_saetze() else " (gerade aus)")
            zeilen += [kopf, "", f"> {satz.text}", ""]
            if satz.en:
                zeilen += [f"> *{satz.en}*", ""]
            for fakt in satz.fakten:
                if fakt not in fakten:
                    zeilen.append(f"- ⚠ `{fakt}` fehlt in fakten.toml")
                    continue
                if fakt not in benutzte:
                    benutzte.append(fakt)
                status = projekt.status(fakt)
                zeilen.append(f"- {STATUS_ZEICHEN.get(status, status)} [{fakt}](#fakt-{fakt}): {fakten[fakt].get('aussage', '')}")
            if satz.doku:
                zeilen.append("- Doku: " + ", ".join(f"`{d}`" for d in satz.doku))
            if satz.en_pruefen:
                zeilen.append("- ⚠ Text im Teleprompter geändert: Übersetzung und Zwischenüberschrift prüfen")
            zeilen.append("")
    zeilen += ["## Fakten", ""]
    for fakt in benutzte:
        f = fakten[fakt]
        zeilen += [f'<a id="fakt-{fakt}"></a>**{fakt}** · {STATUS_ZEICHEN.get(projekt.status(fakt), projekt.status(fakt))}', "",
                   f.get("aussage", ""), ""]
        for q in f.get("quelle", []):
            zeilen.append(f"- {q}")
        if f.get("geprueft"):
            zeilen.append(f"- geprüft am {f['geprueft']}")
        zeilen.append("")
    if gesamt:
        zeilen.insert(2, f"Dauer: {zeit(gesamt)} ({len(projekt.alle_kapitel())} Kapitel)\n")
    ziel = Path(gemeinsam.option("aus") or projekt.ausgabe / "drehbuch.md")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text("\n".join(zeilen), encoding="utf-8")
    print(f"Drehbuch: {ziel}")


if __name__ == "__main__":
    main()
