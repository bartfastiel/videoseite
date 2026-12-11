"""Chrome/Edge ohne Fenster fernsteuern (Chrome DevTools Protocol), nur mit der Python-Standardbibliothek.

Gebraucht zum Bild-für-Bild-Rendern der Grafiken (grafik.py), für Aufnahmen von Web-Oberflächen
(ui_aufnahme.py) und für die Screenshot-Prüfung der Webseite (website/pruefe_seite.py).

    with Chrome(breite=1920, hoehe=1080) as chrome:
        seite = chrome.seite()
        seite.sende("Page.navigate", url="file:///…")
        seite.auswerten("document.title")
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import gemeinsam


class WebSocket:
    """Minimal WebSocket client (RFC 6455): text frames, fragmentation, ping/pong. Enough for DevTools."""

    def __init__(self, adresse: str, zeitlimit: float = 300) -> None:
        teile = urlsplit(adresse)
        self.sock = socket.create_connection((teile.hostname, teile.port or 80), timeout=zeitlimit)
        schluessel = base64.b64encode(os.urandom(16)).decode()
        pfad = teile.path + (f"?{teile.query}" if teile.query else "")
        self.sock.sendall((f"GET {pfad} HTTP/1.1\r\nHost: {teile.netloc}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {schluessel}\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        self.datei = self.sock.makefile("rb")
        status = self.datei.readline()
        if b" 101 " not in status:
            raise ConnectionError(f"WebSocket abgelehnt: {status!r}")
        while self.datei.readline() not in (b"\r\n", b""):
            pass

    @staticmethod
    def rahmen(daten: bytes, opcode: int = 0x1) -> bytes:
        """One masked client frame (clients must mask, RFC 6455 5.3)."""
        kopf = bytearray([0x80 | opcode])
        n = len(daten)
        if n < 126:
            kopf.append(0x80 | n)
        elif n < 65536:
            kopf.append(0x80 | 126)
            kopf += n.to_bytes(2, "big")
        else:
            kopf.append(0x80 | 127)
            kopf += n.to_bytes(8, "big")
        maske = os.urandom(4)
        maskiert = (int.from_bytes(daten, "big") ^ int.from_bytes((maske * (n // 4 + 1))[:n], "big")).to_bytes(n, "big") if n else b""
        return bytes(kopf) + maske + maskiert

    def senden(self, text: str) -> None:
        self.sock.sendall(self.rahmen(text.encode("utf-8")))

    def _lies(self, anzahl: int) -> bytes:
        daten = self.datei.read(anzahl)
        if len(daten) < anzahl:
            raise ConnectionError("WebSocket geschlossen")
        return daten

    def empfangen(self) -> str:
        teile = []
        while True:
            b0, b1 = self._lies(2)
            opcode, laenge = b0 & 0x0F, b1 & 0x7F
            if laenge == 126:
                laenge = int.from_bytes(self._lies(2), "big")
            elif laenge == 127:
                laenge = int.from_bytes(self._lies(8), "big")
            maske = self._lies(4) if b1 & 0x80 else None
            daten = self._lies(laenge)
            if maske:
                daten = bytes(b ^ maske[i % 4] for i, b in enumerate(daten))
            if opcode == 0x8:
                raise ConnectionError("WebSocket vom Browser geschlossen")
            if opcode == 0x9:
                self.sock.sendall(self.rahmen(daten, 0xA))
                continue
            if opcode == 0xA:
                continue
            teile.append(daten)
            if b0 & 0x80:
                return b"".join(teile).decode("utf-8")

    def schliessen(self) -> None:
        try:
            self.sock.sendall(self.rahmen(b"", 0x8))
        except OSError:
            pass
        self.sock.close()


class SeitenFehler(RuntimeError):
    pass


class Seite:
    """One page (target) with a DevTools connection. Events are collected in self.ereignisse."""

    def __init__(self, adresse: str, ziel_id: str = "") -> None:
        self.ws = WebSocket(adresse)
        self.ziel_id = ziel_id
        self.naechste = 1
        self.ereignisse: list[dict] = []
        self.fehler: list[str] = []   # uncaught exceptions and console.error of the page

    def _verarbeite(self, nachricht: dict) -> None:
        self.ereignisse.append(nachricht)
        if len(self.ereignisse) > 2000:
            del self.ereignisse[:1000]
        methode, p = nachricht.get("method"), nachricht.get("params", {})
        if methode == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails", {})
            self.fehler.append((d.get("exception") or {}).get("description") or d.get("text", "Fehler"))
        elif methode == "Runtime.consoleAPICalled" and p.get("type") == "error":
            self.fehler.append("console.error " + " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", [])))
        elif methode == "Log.entryAdded" and p.get("entry", {}).get("level") == "error":
            eintrag = p["entry"]
            self.fehler.append(f"{eintrag.get('text', '')} {eintrag.get('url', '')}".strip())

    def sende(self, methode: str, **parameter) -> dict:
        nummer = self.naechste
        self.naechste += 1
        self.ws.senden(json.dumps({"id": nummer, "method": methode, "params": parameter}))
        while True:
            nachricht = json.loads(self.ws.empfangen())
            if nachricht.get("id") == nummer:
                if "error" in nachricht:
                    raise SeitenFehler(f"{methode}: {nachricht['error'].get('message')}")
                return nachricht.get("result", {})
            if "method" in nachricht:
                self._verarbeite(nachricht)

    def warte_auf(self, methode: str, zeitlimit: float = 60) -> dict:
        for nachricht in self.ereignisse:
            if nachricht.get("method") == methode:
                self.ereignisse.remove(nachricht)
                return nachricht.get("params", {})
        ende = time.monotonic() + zeitlimit
        while time.monotonic() < ende:
            nachricht = json.loads(self.ws.empfangen())
            if nachricht.get("method") == methode:
                return nachricht.get("params", {})
            if "method" in nachricht:
                self._verarbeite(nachricht)
        raise TimeoutError(f"{methode} kam nicht innerhalb von {zeitlimit} s")

    def auswerten(self, ausdruck: str):
        ergebnis = self.sende("Runtime.evaluate", expression=ausdruck, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in ergebnis:
            d = ergebnis["exceptionDetails"]
            raise SeitenFehler((d.get("exception") or {}).get("description") or d.get("text", "Fehler in der Seite"))
        return ergebnis.get("result", {}).get("value")

    def laden(self, url: str, zeitlimit: float = 60) -> None:
        self.ereignisse = [e for e in self.ereignisse if e.get("method") != "Page.loadEventFired"]
        self.sende("Page.navigate", url=url)
        self.warte_auf("Page.loadEventFired", zeitlimit)

    def screenshot(self, format_: str = "png", qualitaet: int = 92) -> bytes:
        parameter = {"format": format_, "optimizeForSpeed": True}
        if format_ == "jpeg":
            parameter["quality"] = qualitaet
        return base64.b64decode(self.sende("Page.captureScreenshot", **parameter)["data"])

    def schliessen(self) -> None:
        self.ws.schliessen()


class Chrome:
    """Headless Chrome/Edge with its own temporary profile. Ends only the process it started."""

    def __init__(self, breite: int = 1920, hoehe: int = 1080, zusatz: tuple[str, ...] = ()) -> None:
        self.profil = tempfile.mkdtemp(prefix="videoseite-chrome-")
        befehl = [gemeinsam.chrome_pfad(), "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profil}",
                  "--hide-scrollbars", "--no-first-run", "--no-default-browser-check", "--mute-audio",
                  "--allow-file-access-from-files", "--disable-background-timer-throttling",
                  "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
                  "--run-all-compositor-stages-before-draw", "--font-render-hinting=none", "--force-color-profile=srgb",
                  f"--window-size={breite},{hoehe}", *zusatz, "about:blank"]
        self.proc = subprocess.Popen(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                     creationflags=gemeinsam.fensterlos(True))
        self.port = self._warte_auf_port()

    def _warte_auf_port(self) -> int:
        gefunden: list[str] = []
        bereit = threading.Event()

        def lies() -> None:  # keep draining stderr, otherwise Chrome may block on a full pipe
            for zeile in iter(self.proc.stderr.readline, b""):
                text = zeile.decode("utf-8", "replace")
                if "DevTools listening on" in text and not bereit.is_set():
                    gefunden.append(text.split("DevTools listening on", 1)[1].strip())
                    bereit.set()

        threading.Thread(target=lies, daemon=True).start()
        if not bereit.wait(30):
            self.beenden()
            raise RuntimeError("Chrome meldet keinen DevTools-Port (läuft Chrome/Edge? Pfad in CHROME setzen)")
        return urlsplit(gefunden[0]).port

    def _json(self, pfad: str, methode: str = "GET"):
        anfrage = urllib.request.Request(f"http://127.0.0.1:{self.port}{pfad}", method=methode)
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:
            return json.loads(antwort.read())

    def browser_info(self) -> dict:
        return self._json("/json/version")

    def seite(self) -> Seite:
        """The first page of the browser, with Page, Runtime and Log events switched on."""
        ziel = next(z for z in self._json("/json/list") if z["type"] == "page")
        return self._verbinde(ziel)

    def neue_seite(self) -> Seite:
        return self._verbinde(self._json("/json/new?about:blank", "PUT"))

    def _verbinde(self, ziel: dict) -> Seite:
        seite = Seite(ziel["webSocketDebuggerUrl"], ziel.get("id", ""))
        for bereich in ("Page", "Runtime", "Log"):
            seite.sende(f"{bereich}.enable")
        return seite

    def schliesse_seite(self, seite: Seite) -> None:
        seite.schliessen()
        try:  # answers with plain text ("Target is closing"), not JSON
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/close/{seite.ziel_id}", timeout=10).read()
        except OSError:
            pass

    def beenden(self) -> None:
        gemeinsam.beende_baum(self.proc)
        for _ in range(10):  # Chrome releases its profile files a moment after it ends
            shutil.rmtree(self.profil, ignore_errors=True)
            if not Path(self.profil).exists():
                break
            time.sleep(0.2)

    def __enter__(self) -> "Chrome":
        return self

    def __exit__(self, *_) -> None:
        self.beenden()
