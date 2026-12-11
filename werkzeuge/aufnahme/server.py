"""Teleprompter zum Selbst-Einsprechen: kleiner lokaler Server plus Aufnahmeseite im Browser.

    python werkzeuge/aufnahme/server.py [--projekt <ordner>] [--port 8765] [--ohne-browser]

Öffnet http://localhost:8765 im Browser. Die Seite zeigt Satz für Satz den Sprechertext aus kapitel/*/kapitel.toml
und nimmt jeden Satz einzeln als WAV auf (48 kHz, mono, unkomprimiert). Gespeichert wird unter
<projekt>/aufnahmen/<hash>.wav; der Hash hängt nur am Satztext (tts.aufnahme_schluessel). Wird ein Satz neu
aufgenommen, wandert die alte Aufnahme nach aufnahmen/alt/. aufnahmen/ gehört nicht ins Git.

„Original“ ist die Ersatzstimme (Piper, sonst ElevenLabs aus dem Cache, sonst der Platzhalterton): Sie gibt das
Lesetempo für die Karaoke-Markierung vor und ist der Maßstab für den Längenvergleich. Textänderungen in der Oberfläche
schreiben kapitel.toml (mit en_pruefen = true, damit Übersetzung und Zwischenüberschrift nachgezogen werden) und
protokollieren alt/neu in text-aenderungen.md; Anmerkungen landen in text-anmerkungen.md.

Läuft mit jedem Python 3.11+, nur Standardbibliothek. Für „Wie im Video“ und „Kapitel anhören“ wird ffmpeg gebraucht.
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import threading
import time
import tomllib
import wave
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER.parent))
import gemeinsam  # noqa: E402
import tts  # noqa: E402

PROJEKT = gemeinsam.projekt()
AENDERUNGEN = PROJEKT.ordner / "text-aenderungen.md"   # log of text edits made in the teleprompter
ANMERKUNGEN = PROJEKT.ordner / "text-anmerkungen.md"   # notes for Claude to work in
TEXT_FELD = re.compile(r'^text\s*=\s*(?:"""(.*?)"""|"((?:[^"\\]|\\.)*)")', re.S | re.M)
SCHLUESSEL = re.compile(r"[0-9a-f]{20}")
GROESSTE_AUFNAHME = 64 * 1024 * 1024  # 64 MB = about 11 minutes at 48 kHz, far more than one sentence

baut: set[str] = set()   # chapters currently being rebuilt after a text edit, or "gesamt"
baut_sperre = threading.Lock()
gesamt_fehler: str | None = None
laufend: dict[str, subprocess.Popen] = {}   # build processes started by this server, so they can be cancelled
abgebrochen: set[str] = set()


def fuehre_aus(name: str, befehl: list[str], timeout: int) -> subprocess.CompletedProcess:
    """Runs a build step without a console window so that "Abbrechen" can stop it (and everything it started)."""
    proc = subprocess.Popen(befehl, cwd=PROJEKT.ordner, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                            creationflags=gemeinsam.fensterlos(True))
    laufend[name] = proc
    try:
        ausgabe, fehler = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        gemeinsam.beende_baum(proc)
        ausgabe, fehler = proc.communicate()
    finally:
        laufend.pop(name, None)
    return subprocess.CompletedProcess(befehl, proc.returncode, ausgabe, fehler)


def breche_ab() -> int:
    """Stops the builds of this server – only the processes it started itself (by PID), with their children."""
    anzahl = 0
    for name, proc in list(laufend.items()):
        abgebrochen.add(name)
        gemeinsam.beende_baum(proc)
        anzahl += 1
    return anzahl


def original_pfad(text: str) -> Path | None:
    """Cached rendering of the sentence by a generated voice (pace reference); None if there is none yet."""
    for stimme in (tts.Piper(PROJEKT), tts.ElevenLabs(PROJEKT, pruefen=False), tts.Ton(PROJEKT)):
        pfad = stimme.cache_pfad(text)
        if pfad.exists():
            return pfad
    return None


def wav_dauer(pfad: Path | None) -> float | None:
    if not pfad:
        return None
    try:
        with wave.open(str(pfad), "rb") as datei:
            return datei.getnframes() / datei.getframerate()
    except (OSError, wave.Error, EOFError):
        return None


def eigene_dauer(schluessel: str) -> float | None:
    """Length of the take as it goes into the video (cleaned up, silence trimmed); raw length until processed."""
    roh = PROJEKT.aufnahmen / f"{schluessel}.wav"
    if not roh.exists():
        return None
    bearbeitet = tts.bearbeitet_pfad(PROJEKT, roh)
    return wav_dauer(bearbeitet if bearbeitet.exists() else roh)


def video_pfad(name: str) -> Path:
    return PROJEKT.ausgabe / "vorschau" / f"{name}.mp4"


def kapitel_liste() -> dict:
    """All active sentences, read fresh on every request because the texts are still being rewritten."""
    kapitel = []
    for k in PROJEKT.alle_kapitel():
        zeiten_datei = k.arbeit / "zeiten.json"
        zeiten = {}
        if zeiten_datei.exists():
            zeiten = {z["text"]: z for z in json.loads(zeiten_datei.read_text(encoding="utf-8"))["saetze"]}
        saetze = []
        for satz in k.aktive_saetze():
            schluessel = tts.aufnahme_schluessel(satz.text)
            zeit = zeiten.get(satz.text)
            saetze.append({"text": satz.text, "bild": satz.bild, "pause_danach": satz.pause_danach,
                           "schluessel": schluessel,
                           "aufgenommen": (PROJEKT.aufnahmen / f"{schluessel}.wav").exists(),
                           "eigene_dauer": eigene_dauer(schluessel),
                           # pace reference for the karaoke highlight: duration of the generated original
                           "original_dauer": wav_dauer(original_pfad(satz.text)),
                           # where this sentence starts in the chapter preview video (None if the text changed since)
                           "video_start": zeit["start"] if zeit else None,
                           "video_ende": zeit["ende"] if zeit else None})
        kapitel.append({"name": k.name, "titel": k.titel, "saetze": saetze, "baut": k.name in baut,
                        "dauer_original": gemeinsam.VORLAUF + gemeinsam.NACHLAUF + sum(
                            (x["original_dauer"] or 0) + gemeinsam.PAUSE_ZWISCHEN_SAETZEN + x["pause_danach"] for x in saetze),
                        "video": f"/video/{k.name}.mp4" if video_pfad(k.name).exists() else None})
    gesamt = video_pfad("gesamt")
    return {"titel": PROJEKT.einstellungen().get("titel", ""), "kapitel": kapitel,
            "pause_zwischen_saetzen": gemeinsam.PAUSE_ZWISCHEN_SAETZEN,
            "gesamt": {"baut": "gesamt" in baut, "fehler": gesamt_fehler,
                       "fertig": time.strftime("%H:%M", time.localtime(gesamt.stat().st_mtime)) if gesamt.exists() else None}}


def pruefe_wav(inhalt: bytes) -> float:
    """Accepts only mono 16-bit PCM WAV; returns the duration in seconds."""
    with wave.open(io.BytesIO(inhalt), "rb") as datei:
        if datei.getnchannels() != 1 or datei.getsampwidth() != 2:
            raise ValueError("erwartet WAV mono, 16 Bit")
        return datei.getnframes() / datei.getframerate()


def speichere(schluessel: str, inhalt: bytes, text: str) -> None:
    """Stores a take; an existing take of the same sentence is kept in alt/ as a backup."""
    PROJEKT.aufnahmen.mkdir(parents=True, exist_ok=True)
    ziel = PROJEKT.aufnahmen / f"{schluessel}.wav"
    if ziel.exists():
        alt = PROJEKT.aufnahmen / "alt"
        alt.mkdir(exist_ok=True)
        ziel.replace(alt / f"{schluessel}-{time.strftime('%Y%m%d-%H%M%S')}.wav")
    zwischendatei = ziel.with_suffix(".teil")
    zwischendatei.write_bytes(inhalt)
    zwischendatei.replace(ziel)
    # human-readable index: which file belongs to which sentence (also for takes of sentences that changed later)
    verzeichnis = PROJEKT.aufnahmen / "texte.json"
    texte = json.loads(verzeichnis.read_text(encoding="utf-8")) if verzeichnis.exists() else {}
    texte[schluessel] = {"text": text, "aufgenommen": time.strftime("%Y-%m-%d %H:%M:%S")}
    verzeichnis.write_text(json.dumps(texte, ensure_ascii=False, indent=1), encoding="utf-8")


def finde_satz(schluessel: str) -> tuple[dict, dict] | None:
    for kap in kapitel_liste()["kapitel"]:
        for satz in kap["saetze"]:
            if satz["schluessel"] == schluessel:
                return kap, satz
    return None


def toml_text(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def aendere_text(kapitel_name: str, alt: str, neu: str) -> None:
    """Replaces the text of one sentence in kapitel.toml and marks it with en_pruefen = true (translation and short
    title must follow). Comments and all other lines stay as they are."""
    datei = PROJEKT.finde_kapitel(kapitel_name).ordner / "kapitel.toml"
    inhalt = datei.read_text(encoding="utf-8")
    vorher = len(tomllib.loads(inhalt).get("satz", []))
    for treffer in TEXT_FELD.finditer(inhalt):
        roh = treffer[1] if treffer[1] is not None else treffer[2].replace('\\"', '"').replace("\\\\", "\\")
        if gemeinsam.normal(roh) != alt:
            continue
        blockende = inhalt.find("[[satz]]", treffer.end())
        block = inhalt[treffer.end():blockende if blockende >= 0 else len(inhalt)]
        marke = "" if re.search(r"^en_pruefen\s*=", block, re.M) else "\nen_pruefen = true"
        inhalt = inhalt[:treffer.start()] + "text = " + toml_text(neu) + marke + inhalt[treffer.end():]
        daten = tomllib.loads(inhalt)  # never write a file that no longer parses
        if len(daten.get("satz", [])) != vorher:
            raise ValueError("kapitel.toml wäre nach der Änderung nicht mehr stimmig")
        zwischendatei = datei.with_suffix(".teil")
        zwischendatei.write_text(inhalt, encoding="utf-8", newline="")
        zwischendatei.replace(datei)
        with AENDERUNGEN.open("a", encoding="utf-8") as log:
            log.write(f"\n## {time.strftime('%Y-%m-%d %H:%M')} · {kapitel_name}\n\n- alt: {alt}\n- neu: {neu}\n")
        return
    raise ValueError("Satz in kapitel.toml nicht gefunden")


def baue_neu(kapitel_name: str, neuer_text: str) -> None:
    """Background: generated original of the new text (pace reference), then the chapter preview."""
    with baut_sperre:
        baut.add(kapitel_name)
    try:
        if tts.piper_verfuegbar(PROJEKT):
            fuehre_aus(kapitel_name, [str(gemeinsam.tts_python()), "-c",
                                      "import sys; sys.path.insert(0, sys.argv[1]); import gemeinsam, tts; "
                                      "tts.Piper(gemeinsam.Projekt(gemeinsam.Path(sys.argv[2]))).satz_ton(sys.argv[3])",
                                      str(gemeinsam.WERKZEUGE), str(PROJEKT.ordner), neuer_text], 600)
        if kapitel_name not in abgebrochen:
            fuehre_aus(kapitel_name, [sys.executable, str(gemeinsam.WERKZEUGE / "baue.py"), "--projekt", str(PROJEKT.ordner),
                                      "--stimme", "eigene", kapitel_name], 1800)
    finally:
        with baut_sperre:
            baut.discard(kapitel_name)
            abgebrochen.discard(kapitel_name)


def baue_gesamt() -> None:
    """Background: whole preview with the own takes where they exist, the generated voice for the rest."""
    global gesamt_fehler
    with baut_sperre:
        if "gesamt" in baut:
            return
        baut.add("gesamt")
    gesamt_fehler = None
    try:
        ergebnis = fuehre_aus("gesamt", [sys.executable, str(gemeinsam.WERKZEUGE / "baue.py"), "--projekt", str(PROJEKT.ordner),
                                         "--stimme", "eigene"], 3600)
        if "gesamt" in abgebrochen:
            gesamt_fehler = "abgebrochen"
        elif ergebnis.returncode:
            zeilen = (ergebnis.stderr or ergebnis.stdout).strip().splitlines() or ["unbekannter Fehler"]
            gesamt_fehler = zeilen[-1][:300]
    finally:
        with baut_sperre:
            baut.discard("gesamt")
            abgebrochen.discard("gesamt")


class Anfrage(BaseHTTPRequestHandler):
    server_version = "Aufnahme/1"

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        if str(getattr(code, "value", code))[:1] in "45":
            super().log_request(code, size)  # quiet console: only failed requests

    def antworte(self, status: int, inhalt: bytes, typ: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(inhalt)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(inhalt)

    def json(self, daten: object, status: int = HTTPStatus.OK) -> None:
        self.antworte(status, json.dumps(daten, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def fehler(self, status: int, meldung: str) -> None:
        self.json({"fehler": meldung}, status)

    def schluessel(self, praefix: str) -> str | None:
        teil = self.path.split("?")[0].removeprefix(praefix).removesuffix(".wav")
        return teil if SCHLUESSEL.fullmatch(teil) else None

    def do_GET(self) -> None:  # noqa: N802
        pfad = self.path.split("?")[0]
        if pfad == "/":
            self.antworte(HTTPStatus.OK, (HIER / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif pfad == "/api/kapitel":
            self.json(kapitel_liste())
        elif pfad.startswith("/aufnahme/") and (schluessel := self.schluessel("/aufnahme/")):
            datei = PROJEKT.aufnahmen / f"{schluessel}.wav"
            if not datei.exists():
                return self.fehler(HTTPStatus.NOT_FOUND, "keine Aufnahme")
            self.antworte(HTTPStatus.OK, datei.read_bytes(), "audio/wav")
        elif pfad.startswith("/bearbeitet/") and (schluessel := self.schluessel("/bearbeitet/")):
            # the take as it will sound in the video (same ffmpeg processing as tts.py)
            datei = PROJEKT.aufnahmen / f"{schluessel}.wav"
            if not datei.exists():
                return self.fehler(HTTPStatus.NOT_FOUND, "keine Aufnahme")
            try:
                fertig = tts.bearbeite_aufnahme(PROJEKT, datei)
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as fehler:
                return self.fehler(HTTPStatus.INTERNAL_SERVER_ERROR, f"ffmpeg: {fehler}")
            self.antworte(HTTPStatus.OK, fertig.read_bytes(), "audio/wav")
        elif pfad.startswith("/original/") and (schluessel := self.schluessel("/original/")):
            texte = {s["schluessel"]: s["text"] for k in kapitel_liste()["kapitel"] for s in k["saetze"]}
            datei = original_pfad(texte[schluessel]) if schluessel in texte else None
            if not datei:
                return self.fehler(HTTPStatus.NOT_FOUND, "kein Original (erst python werkzeuge/baue.py laufen lassen)")
            self.antworte(HTTPStatus.OK, datei.read_bytes(), "audio/wav")
        elif pfad.startswith("/video/") and pfad.endswith(".mp4"):
            name = pfad.removeprefix("/video/").removesuffix(".mp4")
            if not re.fullmatch(r"[0-9a-z-]+", name) or not video_pfad(name).exists():
                return self.fehler(HTTPStatus.NOT_FOUND, "kein Video")
            self.sende_mit_bereich(video_pfad(name), "video/mp4")
        else:
            self.fehler(HTTPStatus.NOT_FOUND, "unbekannt")

    def sende_mit_bereich(self, datei: Path, typ: str) -> None:
        """Serves a file with HTTP Range support, which the browser needs to seek in a video."""
        inhalt = datei.read_bytes()
        bereich = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if not bereich:
            self.send_response(HTTPStatus.OK)
            self.send_header("Accept-Ranges", "bytes")
            teil = inhalt
        else:
            anfang = int(bereich[1]) if bereich[1] else max(0, len(inhalt) - int(bereich[2] or 0))
            ende = min(int(bereich[2]), len(inhalt) - 1) if bereich[1] and bereich[2] else len(inhalt) - 1
            teil = inhalt[anfang:ende + 1]
            self.send_response(HTTPStatus.PARTIAL_CONTENT)
            self.send_header("Content-Range", f"bytes {anfang}-{ende}/{len(inhalt)}")
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(teil)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(teil)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass  # the browser cancels range requests while seeking

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/alles-loeschen":
            # not really deleted: all takes move to a dated folder, so an accidental click can be undone
            ziel = PROJEKT.aufnahmen / "geloescht" / time.strftime("%Y%m%d-%H%M%S")
            dateien = list(PROJEKT.aufnahmen.glob("*.wav"))
            ziel.mkdir(parents=True, exist_ok=True)
            for datei in dateien + [PROJEKT.aufnahmen / "texte.json"]:
                if datei.exists():
                    datei.replace(ziel / datei.name)
            return self.json({"verschoben": len(dateien), "ordner": str(ziel.relative_to(PROJEKT.ordner))})
        if self.path == "/api/abbrechen":
            return self.json({"abgebrochen": breche_ab()})
        if self.path == "/api/gesamt":
            threading.Thread(target=baue_gesamt, daemon=True).start()
            return self.json({"gestartet": True})
        laenge = int(self.headers.get("Content-Length") or 0)
        if not 0 < laenge <= 64 * 1024:
            return self.fehler(HTTPStatus.BAD_REQUEST, "leer oder zu groß")
        try:
            daten = json.loads(self.rfile.read(laenge))
        except ValueError:
            return self.fehler(HTTPStatus.BAD_REQUEST, "kein JSON")
        gefunden = finde_satz(str(daten.get("schluessel", "")))
        if not gefunden:
            return self.fehler(HTTPStatus.CONFLICT, "Satz gibt es nicht mehr")
        kap, satz = gefunden
        if self.path == "/api/text":
            neu = gemeinsam.normal(str(daten.get("text", "")))
            if not neu:
                return self.fehler(HTTPStatus.BAD_REQUEST, "Text leer")
            if neu == satz["text"]:
                return self.json({"unveraendert": True})
            try:
                aendere_text(kap["name"], satz["text"], neu)
            except (ValueError, OSError, tomllib.TOMLDecodeError) as fehler:
                return self.fehler(HTTPStatus.CONFLICT, str(fehler))
            threading.Thread(target=baue_neu, args=(kap["name"], neu), daemon=True).start()
            return self.json({"gespeichert": tts.aufnahme_schluessel(neu)})
        if self.path == "/api/anmerkung":
            notiz = str(daten.get("notiz", "")).strip()
            if not notiz:
                return self.fehler(HTTPStatus.BAD_REQUEST, "Anmerkung leer")
            with ANMERKUNGEN.open("a", encoding="utf-8") as datei:
                datei.write(f"\n## {time.strftime('%Y-%m-%d %H:%M')} · {kap['name']} · Satz "
                            f"{kap['saetze'].index(satz) + 1}\n\n> {satz['text']}\n\n{notiz}\n")
            return self.json({"gespeichert": True})
        self.fehler(HTTPStatus.NOT_FOUND, "unbekannt")

    def do_PUT(self) -> None:  # noqa: N802
        schluessel = self.schluessel("/aufnahme/") if self.path.startswith("/aufnahme/") else None
        if not schluessel:
            return self.fehler(HTTPStatus.NOT_FOUND, "unbekannt")
        laenge = int(self.headers.get("Content-Length") or 0)
        if not 0 < laenge <= GROESSTE_AUFNAHME:
            return self.fehler(HTTPStatus.BAD_REQUEST, "Aufnahme leer oder zu groß")
        inhalt = self.rfile.read(laenge)
        # only sentences that exist right now may be recorded; this also yields the text for texte.json
        texte = {s["schluessel"]: s["text"] for k in kapitel_liste()["kapitel"] for s in k["saetze"]}
        if schluessel not in texte:
            return self.fehler(HTTPStatus.CONFLICT, "Satz gibt es nicht mehr (Text geändert?)")
        try:
            dauer = pruefe_wav(inhalt)
        except (wave.Error, ValueError, EOFError) as fehler:
            return self.fehler(HTTPStatus.BAD_REQUEST, f"keine gültige WAV: {fehler}")
        speichere(schluessel, inhalt, texte[schluessel])
        try:  # process right away, so the length shown is the one the video will get
            dauer = wav_dauer(tts.bearbeite_aufnahme(PROJEKT, PROJEKT.aufnahmen / f"{schluessel}.wav")) or dauer
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError):
            pass
        self.json({"gespeichert": schluessel, "dauer": round(dauer, 2)})


def main() -> None:
    gemeinsam.utf8_konsole()
    port = int(gemeinsam.option("port", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Anfrage)
    adresse = f"http://localhost:{port}"
    print(f"Teleprompter: {adresse}  (beenden mit Strg+C)")
    print(f"Projekt: {PROJEKT.ordner}")
    print(f"Aufnahmen: {PROJEKT.aufnahmen}")
    if not gemeinsam.schalter_gesetzt("ohne-browser"):
        webbrowser.open(adresse)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        breche_ab()


if __name__ == "__main__":
    main()
