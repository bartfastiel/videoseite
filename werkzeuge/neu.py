"""Legt ein neues Projekt als Kopie des Beispiels an – ohne Ausgaben, Aufnahmen und Protokolle.

    python werkzeuge/neu.py <ordner> ["Titel des Videos"]

Danach: projekt.toml, fakten.toml, kapitel/ und doku/ auf das eigene Thema umschreiben. Das Beispiel enthält zu
jedem Feld einen Kommentar. Alle Werkzeuge finden das Projekt über --projekt <ordner>, die Umgebungsvariable
VIDEOSEITE_PROJEKT oder die nächste projekt.toml oberhalb des aktuellen Ordners.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402

VORLAGE = gemeinsam.SKILL / "vorlage"
AUSLASSEN = {"ausgabe", "aufnahmen", "__pycache__", "text-aenderungen.md", "text-anmerkungen.md"}


def main() -> None:
    gemeinsam.utf8_konsole()
    argumente = gemeinsam.argumente()
    if not argumente:
        raise SystemExit(__doc__)
    ziel = Path(argumente[0]).resolve()
    if ziel.exists() and any(ziel.iterdir()):
        raise SystemExit(f"{ziel} ist nicht leer – nichts überschrieben.")
    shutil.copytree(VORLAGE, ziel, dirs_exist_ok=True, ignore=lambda _, namen: [n for n in namen if n in AUSLASSEN])
    if len(argumente) > 1:
        datei = ziel / "projekt.toml"
        text = datei.read_text(encoding="utf-8")
        titel = argumente[1].replace("\\", "\\\\").replace('"', '\\"')
        text = text.replace('titel = "Wie man Brot backt"', f'titel = "{titel}"', 1)
        datei.write_text(text, encoding="utf-8")
    (ziel / ".gitignore").write_text("ausgabe/\naufnahmen/\n.env\n", encoding="utf-8")
    print(f"Neues Projekt: {ziel}")
    print("Nächste Schritte: projekt.toml, fakten.toml, kapitel/, doku/ anpassen, dann")
    print(f"  python {gemeinsam.WERKZEUGE / 'pruefe.py'} --projekt \"{ziel}\"")
    print(f"  python {gemeinsam.WERKZEUGE / 'baue.py'} --projekt \"{ziel}\"")


if __name__ == "__main__":
    main()
