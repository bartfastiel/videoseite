"""Baut das Video kapitelweise: Ton → Grafik → zusammenführen.

    python werkzeuge/baue.py [--projekt <ordner>] 02     Vorschau von Kapitel 02 (Größe aus projekt.toml, [video] vorschau)
    python werkzeuge/baue.py                             Vorschau aller Kapitel und Gesamtvorschau
    python werkzeuge/baue.py --final                     alle Kapitel in voller Größe ([video] final, z. B. 4K) und Gesamtvideo
    --neu                                                auch unveränderte Kapitel neu bauen
    --stimme eigene|piper|elevenlabs|ton|auto            Stimme nur für diesen Lauf (sonst [stimme] art in projekt.toml)

Ein Kapitel wird nur neu gerendert, wenn sich etwas geändert hat, das in sein Bild oder seinen Ton eingeht
(Kapitelordner, grafik/, material/, Ton, Fakten, Schalter, Bildfolgen, Renderer). Sonst bleibt das fertige Teil
liegen und wird nur wieder zusammengefügt. Erst die Vorschau prüfen, dann final bauen.

Ergebnisse unter ausgabe/ (nicht im Git):
    ausgabe/vorschau/<kapitel>.mp4 und <kapitel>-uebersicht.jpg (Kontaktabzug: 12 Standbilder zum schnellen Prüfen)
    ausgabe/vorschau/gesamt.mp4 + .srt   bzw.   ausgabe/final/<dateiname>.mp4 + .srt
"""
from __future__ import annotations

import hashlib
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402
import grafik  # noqa: E402

NEU = gemeinsam.schalter_gesetzt("neu")


def zeit_srt(sekunden: float) -> str:
    ms = round(sekunden * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def untertitel(zeiten: dict, versatz: float = 0.0, nummer: int = 1) -> tuple[str, int]:
    bloecke = []
    for satz in zeiten["saetze"]:
        bloecke.append(f"{nummer}\n{zeit_srt(versatz + satz['start'])} --> {zeit_srt(versatz + satz['ende'])}\n{satz['text']}\n")
        nummer += 1
    return "\n".join(bloecke), nummer


def bildfolgen(projekt: gemeinsam.Projekt, final: bool) -> dict:
    """Finished frame sequences under ausgabe/folgen/<name>/0001.jpg|png … (e.g. from ui_aufnahme.py, Blender,
    Unreal), path relative to kapitel/<name>/grafik.html. A file "fertig" in the folder marks a complete sequence;
    if it contains a number, that is the frame rate. For the final build <name>-final wins once it is complete."""
    folgen, wurzel = {}, projekt.ausgabe / "folgen"
    for ordner in sorted(wurzel.glob("*")) if wurzel.exists() else []:
        ist_final = ordner.name.endswith("-final")
        name = ordner.name.removesuffix("-final")
        if not ordner.is_dir() or not (ordner / "fertig").exists() or (ist_final and not final):
            continue
        endung = next((e for e in ("jpg", "png") if (ordner / f"0001.{e}").exists()), None)
        if not endung or (name in folgen and not ist_final):
            continue
        fps = (ordner / "fertig").read_text(encoding="utf-8").strip()
        folgen[name] = {"pfad": f"../../ausgabe/folgen/{ordner.name}", "endung": endung,
                        "anzahl": len(list(ordner.glob(f"[0-9][0-9][0-9][0-9].{endung}"))),
                        "fps": float(fps) if fps.replace(".", "", 1).isdigit() else None}
    return folgen


def grafik_daten(kapitel: gemeinsam.Kapitel, final: bool) -> dict:
    """Everything the graphic gets besides the timings: switches, facts with footnote, the facts of every sentence,
    finished frame sequences."""
    projekt = kapitel.projekt
    fakten = {name: {"status": projekt.status(name), "aussage": e.get("aussage", ""), "fussnote": e.get("fussnote", "")}
              for name, e in projekt.fakten().items()}
    return {"schalter": projekt.schalter(), "fakten": fakten, "fussnoten_im_bild": bool(projekt.video()["fussnoten_im_bild"]),
            "satz_fakten": [s.fakten for s in kapitel.aktive_saetze()], "folgen": bildfolgen(projekt, final)}


def fingerabdruck(kapitel: gemeinsam.Kapitel, format_: tuple, daten: dict) -> str:
    """Hash over everything that ends up in a chapter's picture or sound. Files by content, frame sequences by
    their 'fertig' marker (rewritten when a sequence is finished)."""
    projekt = kapitel.projekt
    h = hashlib.sha256(repr(format_).encode())
    dateien = [*sorted(kapitel.ordner.rglob("*")), *sorted((projekt.ordner / "grafik").rglob("*")),
               *sorted((projekt.ordner / "material").rglob("*")),
               gemeinsam.WERKZEUGE / "grafik.py", gemeinsam.WERKZEUGE / "cdp.py",
               kapitel.arbeit / "zeiten.json", kapitel.arbeit / "ton.wav"]
    for datei in dateien:
        if datei.is_file():
            h.update(datei.name.encode())
            h.update(datei.read_bytes())
    h.update(json.dumps([daten["schalter"], daten["satz_fakten"], daten["fussnoten_im_bild"]], sort_keys=True).encode())
    texte = (kapitel.ordner / "grafik.html").read_text(encoding="utf-8") + (kapitel.ordner / "kapitel.toml").read_text(encoding="utf-8")
    for name, fakt in sorted(daten["fakten"].items()):
        if f'"{name}"' in texte or f"'{name}'" in texte:
            h.update(f"{name}:{json.dumps(fakt, sort_keys=True)}".encode())
    for name, folge in sorted(daten["folgen"].items()):
        if f'"{name}"' in texte or f"'{name}'" in texte or f".{name}" in texte:
            fertig = projekt.ausgabe / "folgen" / Path(folge["pfad"]).name / "fertig"
            h.update(f"{name}:{json.dumps(folge, sort_keys=True)}:{fertig.stat().st_mtime_ns}".encode())
    return h.hexdigest()


def kontaktabzug(video: Path, ziel: Path, dauer: float) -> None:
    """12 still frames in a grid, so a chapter can be checked at a glance (also by Claude: read the JPEG)."""
    abstand = max(dauer / 12, 0.4)
    gemeinsam.ffmpeg("-y", "-loglevel", "error", "-i", video, "-vf",
                     f"fps=1/{abstand:.3f},scale=480:-2,tile=4x3:padding=6:color=black", "-frames:v", "1", "-q:v", "4", ziel)


def baue_kapitel(kapitel: gemeinsam.Kapitel, format_: tuple[int, int, int], final: bool, ziel_ordner: Path) -> tuple[Path, dict]:
    breite, hoehe, fps = format_
    arbeit = kapitel.arbeit
    zeiten = json.loads((arbeit / "zeiten.json").read_text(encoding="utf-8"))
    bild = arbeit / f"bild-{breite}x{hoehe}-{fps}.mp4"
    daten = grafik_daten(kapitel, final)
    stempel = bild.with_suffix(".stempel")
    abdruck = fingerabdruck(kapitel, format_, daten)
    ziel = ziel_ordner / f"{kapitel.name}.mp4"
    if not NEU and bild.exists() and ziel.exists() and stempel.exists() and stempel.read_text(encoding="utf-8") == abdruck:
        print(f"== {kapitel.name}: unverändert ({zeiten['dauer']:.1f} s)")
        return bild, zeiten

    print(f"== {kapitel.name}: Grafik {breite}×{hoehe} @ {fps} ({zeiten['dauer']:.1f} s)")
    grafik.rendern(kapitel.ordner / "grafik.html", {**zeiten, **daten}, bild, breite, hoehe, fps)
    ziel_ordner.mkdir(parents=True, exist_ok=True)
    gemeinsam.ffmpeg("-y", "-loglevel", "error", "-i", bild, "-i", arbeit / "ton.wav", "-map", "0:v", "-map", "1:a",
                     "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", ziel)
    (ziel_ordner / f"{kapitel.name}.srt").write_text(untertitel(zeiten)[0], encoding="utf-8")
    kontaktabzug(bild, ziel_ordner / f"{kapitel.name}-uebersicht.jpg", zeiten["dauer"])
    stempel.write_text(abdruck, encoding="utf-8")
    return bild, zeiten


def zusammenfuegen(teile: list[tuple[Path, dict, gemeinsam.Kapitel]], ziel: Path) -> None:
    """Pictures are joined without re-encoding; the sound is joined as WAV and encoded once (no AAC gaps)."""
    liste = ziel.with_suffix(".txt")
    liste.write_text("".join(f"file '{bild.as_posix()}'\n" for bild, _, _ in teile), encoding="utf-8")
    ton = ziel.with_suffix(".wav")
    with wave.open(str(ton), "wb") as aus:
        aus.setnchannels(1)
        aus.setsampwidth(2)
        aus.setframerate(gemeinsam.ABTASTRATE)
        for _, _, kapitel in teile:
            with wave.open(str(kapitel.arbeit / "ton.wav"), "rb") as ein:
                aus.writeframes(ein.readframes(ein.getnframes()))
    gemeinsam.ffmpeg("-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", liste, "-i", ton,
                     "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                     "-movflags", "+faststart", ziel)
    liste.unlink()
    ton.unlink()
    srt, nummer, versatz = [], 1, 0.0
    for _, zeiten, _ in teile:
        text, nummer = untertitel(zeiten, versatz, nummer)
        srt.append(text)
        versatz += zeiten["dauer"]
    ziel.with_suffix(".srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"Gesamt: {versatz:.1f} s ({int(versatz // 60)}:{int(versatz % 60):02d}) → {ziel}")


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    argumente = gemeinsam.argumente()
    final = gemeinsam.schalter_gesetzt("final")
    format_ = tuple(projekt.video()["final" if final else "vorschau"])
    kapitel = [projekt.finde_kapitel(a) for a in argumente] or projekt.alle_kapitel()

    print(f"== Ton ({len(kapitel)} Kapitel)")
    stimme = ["--stimme", gemeinsam.option("stimme")] if gemeinsam.option("stimme") else []
    gemeinsam.lauf(gemeinsam.tts_python(), gemeinsam.WERKZEUGE / "tts.py", "--projekt", projekt.ordner, *stimme,
                   *[k.name for k in kapitel])
    ordner = projekt.ausgabe / ("final" if final else "vorschau")
    teile = [(*baue_kapitel(k, format_, final, ordner), k) for k in kapitel]
    if not argumente:
        name = projekt.einstellungen().get("dateiname", "video") if final else "gesamt"
        zusammenfuegen(teile, ordner / f"{name}.mp4")
    fehlend = [t for _, zeiten, _ in teile for t in zeiten.get("nicht_eingesprochen", [])]
    if fehlend:
        print(f"Noch nicht selbst eingesprochen: {len(fehlend)} Sätze (Teleprompter: python werkzeuge/aufnahme/server.py)")
    print(f"Kontaktabzüge: {ordner}{'' if final else ' (*-uebersicht.jpg)'}")


if __name__ == "__main__":
    main()
