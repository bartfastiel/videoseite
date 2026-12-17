"""Montage: Takes des Kamera-Prompters freistellen (Greenscreen) und über einen Hintergrund legen, in voller Qualität.

    python <skill>/werkzeuge/kamera/montage.py --ziel <ordner> [--hintergrund <video|bild>] [--ab 0] [--alle]

Nimmt je Satz den neuesten Take (mit --alle: alle Takes in Reihenfolge), hängt sie aneinander, stellt sie mit den in
der Aufnahme gespeicherten Einstellungen frei (chromakey + despill) und legt sie an dieselbe Stelle wie in der
Vorschau. Ausgabe: <ziel>/montage.mp4 (H.264 CRF 16, AAC 192k) und <ziel>/montage.srt (Untertitel je Satz).
Ohne Hintergrund entsteht zusätzlich nichts anderes: Person vor dunklem Grund.
"""
import argparse, json, subprocess
from pathlib import Path


def zeit(s: float) -> str:
    ms = round(s * 1000); return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def dauer(p: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout.strip() or 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ziel", required=True, type=Path)
    ap.add_argument("--hintergrund", type=Path)
    ap.add_argument("--ab", type=float, default=0, help="Startzeit im Hintergrundvideo (s)")
    ap.add_argument("--alle", action="store_true")
    ap.add_argument("--gruenstich", type=float, help="0..1, überschreibt den Wert aus der Aufnahme")
    a = ap.parse_args()
    infos = [json.loads(p.read_text(encoding="utf-8")) | {"_p": p} for p in sorted((a.ziel / "takes").glob("*.json"))]
    if not a.alle:
        neu = {}
        for x in infos: neu[x["satz"]] = x          # sortiert nach Zeit -> der letzte gewinnt
        infos = [neu[k] for k in sorted(neu)]
    if not infos:
        raise SystemExit("Keine Takes gefunden.")
    k = infos[-1]                                   # Einstellungen des letzten Takes gelten für alle
    W, H = map(int, k["format"].split("x"))
    x, y, w, h = k["lage"]
    pw, ph = round(w * W / 2) * 2, round(h * H / 2) * 2

    cmd, f, srt, t = ["ffmpeg", "-y", "-v", "error", "-stats"], [], [], 0.0
    for n, info in enumerate(infos):
        datei = a.ziel / "takes" / info["datei"]
        cmd += ["-i", str(datei)]
        d = dauer(datei)
        srt.append(f"{n + 1}\n{zeit(t)} --> {zeit(t + d)}\n{info['text']}\n")
        t += d
        f.append(f"[{n}:v]fps=30,setpts=PTS-STARTPTS[v{n}];[{n}:a]aresample=48000,asetpts=PTS-STARTPTS[a{n}]")
    N = len(infos)
    f.append("".join(f"[v{n}][a{n}]" for n in range(N)) + f"concat=n={N}:v=1:a=1[cv][ca]")
    farbe = "0x" + k["farbe"].lstrip("#")
    g = a.gruenstich if a.gruenstich is not None else k.get("gruenstich", 0.85)
    spill = f"max(0,g(X,Y)-max(r(X,Y),b(X,Y)))*{g:.3f}"       # wie in der Vorschau: Grün über max(R,B) abziehen
    f.append(f"[cv]chromakey={farbe}:{k['toleranz'] / 2 ** .5:.4f}:{k['weichheit'] / 2 ** .5:.4f}"   # ffmpeg misst den Farbabstand /√2
             + (",hflip" if k.get("spiegeln") else "") + f",scale={pw}:{ph}:flags=lanczos,format=gbrap,"
             f"geq=r='min(255,r(X,Y)+0.15*{spill})':g='g(X,Y)-{spill}':b='min(255,b(X,Y)+0.15*{spill})':a='alpha(X,Y)',"
             "format=yuva420p[p]")
    if a.hintergrund:
        bild = a.hintergrund.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
        cmd += (["-loop", "1"] if bild else ["-stream_loop", "-1", "-ss", str(a.ab)]) + ["-i", str(a.hintergrund)]
        f.append(f"[{N}:v]fps=30,scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1[bg]")
    else:
        f.append(f"color=c=0x0a0f14:s={W}x{H}:r=30[bg]")
    f.append(f"[bg][p]overlay={round(x * W)}:{round(y * H)}:shortest=1,format=yuv420p[ov]")
    f.append("[ca]highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11[oa]")
    aus = a.ziel / "montage.mp4"
    cmd += ["-filter_complex", ";".join(f), "-map", "[ov]", "-map", "[oa]", "-t", f"{t:.3f}",
            "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(aus)]
    subprocess.run(cmd, check=True)
    (a.ziel / "montage.srt").write_text("\n".join(srt), encoding="utf-8")
    print(f"{aus}  ({t:.1f} s, {W}×{H}, {N} Takes)  + montage.srt")


if __name__ == "__main__":
    main()
