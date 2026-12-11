"""Zeigt die gebaute Webseite lokal – so wie sie später hinter Caddy läuft: Basic Auth vor allem (auch vor HTML, CSS
und Video), dieselben Sicherheits-Header (strenge CSP, kein Framing, noindex), Range-Anfragen fürs Spulen und ein
Zugriffslog im Format von Caddy (nur Startseite und Messpunkt /m, Benutzer als user_id, IP gekürzt). Damit lassen sich
Seite, Messung und Auswertung testen, bevor irgendetwas auf einen Server geht.

    python werkzeuge/seite_lokal.py [--projekt <ordner>] [--vorschau] [--port 8321] [--benutzer name:passwort ...]
    python werkzeuge/auswertung.py --log <projekt>/ausgabe/lokal-zugriffe.log --alle

Ohne --benutzer gilt „gast:gast“. Der Server lauscht nur auf 127.0.0.1. Beenden mit Strg+C.
"""
from __future__ import annotations

import base64
import email.utils
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402
import hochladen  # noqa: E402

# Same headers as deploy/Caddyfile – keep both in sync.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
HEADER = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), interest-cohort=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
TYPEN = {".vtt": "text/vtt; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
         ".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
BLOCK = 1 << 16


def ip_kuerzen(ip: str) -> str:
    """Like Caddy's ip_mask 24 32: IPv4 without the last byte, IPv6 only the first 32 bits."""
    if ":" in ip:
        teile = ip.split(":")
        return ":".join(teile[:2]) + "::"
    teile = ip.split(".")
    return ".".join(teile[:3] + ["0"]) if len(teile) == 4 else ip


class Seite(BaseHTTPRequestHandler):
    wurzel: Path
    benutzer: dict[str, str]
    log: Path
    log_sperre = threading.Lock()
    server_version = "videoseite-lokal"
    sys_version = ""

    def log_message(self, format, *args):  # noqa: A002 – quiet console; the access log is written separately
        pass

    def angemeldet(self) -> str | None:
        kopf = self.headers.get("Authorization", "")
        if not kopf.startswith("Basic "):
            return None
        try:
            name, _, passwort = base64.b64decode(kopf[6:]).decode("utf-8").partition(":")
        except ValueError:
            return None
        erwartet = self.benutzer.get(name)
        return name if erwartet is not None and secrets.compare_digest(erwartet, passwort) else None

    def antworten(self, status: int, kopfzeilen: dict[str, str], koerper: bytes = b"", nur_kopf: bool = False) -> None:
        self.send_response(status)
        for k, v in {**HEADER, **kopfzeilen}.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(koerper)) if "Content-Length" not in kopfzeilen else kopfzeilen["Content-Length"])
        self.end_headers()
        if koerper and not nur_kopf:
            self.wfile.write(koerper)

    def protokollieren(self, benutzer: str, status: int, groesse: int, beginn: float) -> None:
        pfad = urlsplit(self.path).path
        if pfad not in ("/", "/index.html", "/m"):
            return  # like log_skip in the Caddyfile: only the start page and the beacon are logged
        eintrag = {
            "level": "info", "ts": time.time(), "logger": "http.log.access.videoseite", "msg": "handled request",
            "request": {"remote_ip": ip_kuerzen(self.client_address[0]), "client_ip": ip_kuerzen(self.client_address[0]),
                        "proto": self.request_version, "method": self.command, "host": self.headers.get("Host", ""),
                        "uri": self.path},
            "bytes_read": 0, "user_id": benutzer, "duration": round(time.time() - beginn, 6), "size": groesse, "status": status,
        }
        with self.log_sperre, open(self.log, "a", encoding="utf-8") as f:
            f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")

    def do_HEAD(self):  # noqa: N802
        self.do_GET(nur_kopf=True)

    def do_GET(self, nur_kopf: bool = False):  # noqa: N802
        beginn = time.time()
        benutzer = self.angemeldet()
        if not benutzer:
            text = b"Anmeldung erforderlich"
            self.antworten(401, {"WWW-Authenticate": 'Basic realm="Videoseite", charset="UTF-8"',
                                 "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}, text, nur_kopf)
            return
        pfad = unquote(urlsplit(self.path).path)
        if pfad == "/m":
            self.antworten(204, {"Cache-Control": "no-store"}, nur_kopf=nur_kopf)
            self.protokollieren(benutzer, 204, 0, beginn)
            return
        datei = (self.wurzel / pfad.lstrip("/")).resolve()
        if datei.is_dir():
            datei = datei / "index.html"
        if not datei.is_relative_to(self.wurzel) or not datei.is_file():
            self.antworten(404, {"Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store"}, b"Nicht gefunden", nur_kopf)
            return
        if datei.suffix == ".html":
            cache = "no-store"
            if not nur_kopf:  # legal pages: the same values hochladen.py inserts, or visible placeholders
                text = datei.read_text(encoding="utf-8")
                if "<!--NAME-->" in text or "<!--ANSCHRIFT-->" in text:
                    werte = {f: os.environ.get(f) or f"[{f}]" for f in hochladen.FELDER}
                    text = hochladen.einsetzen(text, werte)
                inhalt = text.encode("utf-8")
                self.antworten(200, {"Content-Type": TYPEN[".html"], "Cache-Control": cache}, inhalt)
                self.protokollieren(benutzer, 200, len(inhalt), beginn)
                return
        elif pfad.startswith("/video/"):
            cache = "private, max-age=31536000, immutable"  # file names carry a fingerprint
        else:
            cache = "private, no-cache"
        groesse = datei.stat().st_size
        geaendert = email.utils.formatdate(datei.stat().st_mtime, usegmt=True)
        kopf = {"Content-Type": TYPEN.get(datei.suffix, mimetypes.guess_type(datei.name)[0] or "application/octet-stream"),
                "Cache-Control": cache, "Accept-Ranges": "bytes", "Last-Modified": geaendert}
        von, bis, status = 0, groesse - 1, 200
        bereich = self.headers.get("Range", "")
        if bereich.startswith("bytes=") and "," not in bereich:
            a, _, b = bereich[6:].partition("-")
            try:
                if a:
                    von, bis = int(a), min(int(b) if b else groesse - 1, groesse - 1)
                else:
                    von, bis = max(0, groesse - int(b)), groesse - 1
            except ValueError:
                von, bis = 0, groesse - 1
            if von > bis or von >= groesse:
                self.antworten(416, {"Content-Range": f"bytes */{groesse}", "Cache-Control": "no-store"}, nur_kopf=nur_kopf)
                return
            status = 206
            kopf["Content-Range"] = f"bytes {von}-{bis}/{groesse}"
        laenge = bis - von + 1
        self.send_response(status)
        for k, v in {**HEADER, **kopf}.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(laenge))
        self.end_headers()
        if not nur_kopf:
            try:
                with open(datei, "rb") as f:
                    f.seek(von)
                    rest = laenge
                    while rest > 0:
                        block = f.read(min(BLOCK, rest))
                        if not block:
                            break
                        self.wfile.write(block)
                        rest -= len(block)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                return  # the browser cancelled a range request while seeking – normal for video
        self.protokollieren(benutzer, status, laenge, beginn)


def server_starten(wurzel: Path, benutzer: dict[str, str], log: Path, port: int = 0) -> ThreadingHTTPServer:
    """Start in a background thread (used by pruefe_seite.py as well). Port 0 = any free port."""
    klasse = type("SeiteKonfiguriert", (Seite,), {"wurzel": wurzel.resolve(), "benutzer": benutzer, "log": log})
    server = ThreadingHTTPServer(("127.0.0.1", port), klasse)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    vorschau = gemeinsam.schalter_gesetzt("vorschau")
    wurzel = projekt.ausgabe / ("website-vorschau" if vorschau else "website")
    if not (wurzel / "daten.json").exists():
        andere = projekt.ausgabe / ("website" if vorschau else "website-vorschau")
        if (andere / "daten.json").exists():
            wurzel = andere
        else:
            raise SystemExit("Keine gebaute Webseite – erst python werkzeuge/baue_website.py [--vorschau]")
    benutzer = {}
    for eintrag in gemeinsam.optionen("benutzer") or ["gast:gast"]:
        name, _, passwort = eintrag.partition(":")
        benutzer[name] = passwort
    port = int(gemeinsam.option("port", "8321"))
    log = Path(gemeinsam.option("log", str(projekt.ausgabe / "lokal-zugriffe.log")))
    log.parent.mkdir(parents=True, exist_ok=True)
    server = server_starten(wurzel, benutzer, log, port)
    print(f"Webseite: http://127.0.0.1:{server.server_port}/  ({wurzel.name})")
    print(f"Anmeldung: {', '.join(f'{n} / {p}' for n, p in benutzer.items())}")
    print(f"Zugriffslog: {log}  (python werkzeuge/auswertung.py --log \"{log}\" --alle)")
    print("Beenden mit Strg+C.")
    if gemeinsam.schalter_gesetzt("oeffnen"):
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{server.server_port}/")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
