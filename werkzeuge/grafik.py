"""Rendert die animierte Grafik eines Kapitels Bild für Bild aus headless Chrome in ein Video ohne Ton.

    python werkzeuge/grafik.py <grafik.html> <zeiten.json> <ziel.mp4> <breite> <höhe> <bilder_pro_sekunde> [daten.json]

baue.py ruft das selbst auf. Ablauf: Chrome startet ohne Fenster, lädt grafik.html mit window.VIDEO (Zeitmarken
der Sätze, Schalter, Fakten, Bildfolgen), ruft für jedes Bild window.zeige(t) auf und nimmt einen Screenshot.
Die Screenshots gehen per Pipe direkt in ffmpeg, es entstehen keine Einzeldateien.

Deterministisch statt Bildschirmaufnahme: Jedes Bild hängt nur von t ab, nicht von der Rechenlast. Keine
CSS-Übergänge, keine Uhr, kein Math.random ohne feste Saat – dann ist jeder Lauf bildgleich, und die 4K-Fassung
zeigt genau das, was die Vorschau gezeigt hat.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cdp  # noqa: E402
import gemeinsam  # noqa: E402


def rendern(html: Path, video: dict, ziel: Path, breite: int, hoehe: int, fps: int) -> int:
    """Renders all frames of window.VIDEO['dauer'] into ziel (H.264). Returns the number of frames."""
    video = {**video, "breite": breite, "hoehe": hoehe, "fps": fps}
    anzahl = round(video["dauer"] * fps)
    with cdp.Chrome(breite, hoehe) as chrome:
        seite = chrome.seite()
        seite.sende("Emulation.setDeviceMetricsOverride", width=breite, height=hoehe, deviceScaleFactor=1, mobile=False)
        seite.sende("Page.addScriptToEvaluateOnNewDocument", source=f"window.VIDEO = {json.dumps(video, ensure_ascii=False)};")
        seite.laden(html.resolve().as_uri())
        if not seite.auswerten("document.fonts.ready.then(() => typeof window.zeige === 'function')"):
            raise SystemExit(f"{html}: window.zeige(t) fehlt (grafik/basis.js eingebunden?)")
        if seite.fehler:
            raise SystemExit(f"Skriptfehler in {html.name}: {seite.fehler[0][:600]}")

        ziel.parent.mkdir(parents=True, exist_ok=True)
        zwischendatei = ziel.with_suffix(".teil.mp4")
        kodierer = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-",
             "-c:v", "libx264", "-preset", "medium", "-crf", "16" if fps >= 30 else "20", "-pix_fmt", "yuv420p",
             "-r", str(fps), str(zwischendatei)],
            stdin=subprocess.PIPE, creationflags=gemeinsam.fensterlos(False), **gemeinsam.erbe_ausgabe({}))
        beginn = time.monotonic()
        try:
            for bild in range(anzahl):
                t = bild / fps
                seite.auswerten(f"Promise.resolve(window.zeige({t:.6f})).then(() => true)")
                if seite.fehler:
                    raise SystemExit(f"Skriptfehler in {html.name} bei {t:.2f} s: {seite.fehler[0][:600]}")
                kodierer.stdin.write(seite.screenshot("jpeg", 93))
                if bild % (fps * 5) == 0:
                    print(f"   {t:5.0f} s / {video['dauer']:.0f} s", end="\r", flush=True)
        finally:
            kodierer.stdin.close()
            if kodierer.wait() != 0:
                raise SystemExit("ffmpeg konnte das Bild nicht kodieren")
        zwischendatei.replace(ziel)
        print(f"   {anzahl} Bilder {breite}×{hoehe} in {time.monotonic() - beginn:.0f} s → {ziel.name}      ")
    return anzahl


def main() -> None:
    gemeinsam.utf8_konsole()
    argumente = sys.argv[1:]
    if len(argumente) < 6:
        raise SystemExit(__doc__)
    html, zeiten, ziel = Path(argumente[0]), Path(argumente[1]), Path(argumente[2])
    breite, hoehe, fps = (int(x) for x in argumente[3:6])
    video = json.loads(zeiten.read_text(encoding="utf-8"))
    if len(argumente) > 6:
        video.update(json.loads(Path(argumente[6]).read_text(encoding="utf-8")))
    rendern(html, video, ziel, breite, hoehe, fps)


if __name__ == "__main__":
    main()
