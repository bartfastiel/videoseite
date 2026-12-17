"""Kamera-Prompter: Teleprompter, der gleichzeitig Kamera (volle Auflösung) und Ton aufnimmt, mit Greenscreen-Vorschau.

    python <skill>/werkzeuge/kamera/server.py --skript <text.md|kapitel.toml> --ziel <ordner> [--hintergrund <video|bild>] [--port 8766]

Skript: eine .md/.txt-Datei (jede nicht leere Zeile = ein Satz, Zeilen mit # werden übersprungen) oder eine
videoseite-kapitel.toml ([[satz]] text = ...). Aufnahmen landen roh (unbearbeitet, wie die Kamera sie liefert) in
<ziel>/takes/NN-<zeit>.<webm|mp4>, dazu je eine .json mit Satz und Greenscreen-Einstellungen. Montage: montage.py.
"""
import argparse, json, mimetypes, re, time, tomllib, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

HIER = Path(__file__).parent


def lies_skript(pfad: Path) -> list[str]:
    if pfad.suffix == ".toml":
        daten = tomllib.loads(pfad.read_text(encoding="utf-8"))
        return [s["text"] for s in daten.get("satz", [])]
    return [z.strip() for z in pfad.read_text(encoding="utf-8").splitlines() if z.strip() and not z.lstrip().startswith("#")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skript", required=True, type=Path)
    ap.add_argument("--ziel", required=True, type=Path)
    ap.add_argument("--hintergrund", type=Path)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--ohne-browser", action="store_true")
    a = ap.parse_args()
    takes = a.ziel / "takes"
    takes.mkdir(parents=True, exist_ok=True)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x): pass

        def antworte(self, code, daten: bytes, typ="application/json"):
            self.send_response(code); self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(daten))); self.end_headers(); self.wfile.write(daten)

        def do_GET(self):
            if self.path == "/":
                return self.antworte(200, (HIER / "index.html").read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/skript":
                liste = sorted(p.name for p in takes.glob("*.json"))
                return self.antworte(200, json.dumps({"saetze": lies_skript(a.skript), "takes": liste,
                                                      "hintergrund": bool(a.hintergrund)}).encode())
            if self.path == "/hintergrund" and a.hintergrund:
                typ = mimetypes.guess_type(a.hintergrund.name)[0] or "application/octet-stream"
                return self.antworte(200, a.hintergrund.read_bytes(), typ)
            self.antworte(404, b"{}")

        def do_POST(self):
            m = re.fullmatch(r"/api/take\?satz=(\d+)&ext=(webm|mp4)", self.path)
            if not m:
                return self.antworte(404, b"{}")
            n = int(self.headers["Content-Length"])
            info = json.loads(self.headers.get("X-Info", "{}"))
            name = f"{int(m[1]) + 1:02d}-{time.strftime('%Y%m%d-%H%M%S')}"
            with open(takes / f"{name}.{m[2]}", "wb") as f:
                rest = n
                while rest:
                    stueck = self.rfile.read(min(rest, 1 << 20)); f.write(stueck); rest -= len(stueck)
            (takes / f"{name}.json").write_text(json.dumps({**info, "datei": f"{name}.{m[2]}"}, ensure_ascii=False, indent=1),
                                                encoding="utf-8")
            self.antworte(200, json.dumps({"name": name, "mb": round(n / 1e6, 1)}).encode())

    url = f"http://localhost:{a.port}"
    print(f"Kamera-Prompter: {url}  ->  {takes}")
    if not a.ohne_browser:
        webbrowser.open(url)
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()
