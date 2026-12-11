"""Gemeinsame Funktionen aller Werkzeuge: Projekt finden und laden, Kapitel und Fakten lesen, Programme starten.

Ein Projekt ist ein Ordner mit projekt.toml. Darin stehen Titel, Reihenfolge der Kapitel und Einstellungen.
Ein Kapitel ist ein Ordner unter kapitel/ mit kapitel.toml (Sprechertext, Satz für Satz) und grafik.html
(animierte Grafik). So lässt sich jedes Kapitel einzeln austauschen und neu bauen.

Welches Projekt gemeint ist, bestimmt (in dieser Reihenfolge): --projekt <ordner>, die Umgebungsvariable
VIDEOSEITE_PROJEKT oder der nächste Ordner mit projekt.toml ab dem aktuellen Verzeichnis aufwärts.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tomllib
import unicodedata
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent   # repository root = skill folder (SKILL.md)
WERKZEUGE = SKILL / "werkzeuge"
VENV_PYTHON = SKILL / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
STIMMEN = SKILL / ".cache" / "stimmen"

# Fixed values on purpose, not settings: they work for every topic so far.
PAUSE_ZWISCHEN_SAETZEN = 0.35  # seconds of silence between two sentences
VORLAUF = 0.6                  # seconds of picture before the first sentence of a chapter
NACHLAUF = 1.0                 # at least this much picture after the last sentence of a chapter
RASTER = 0.2                   # chapter length is rounded up to this: a whole number of frames at 25, 30, 50, 60 fps
WOERTER_PRO_SEKUNDE = 2.3      # estimate for sentences that have no sound yet
ABTASTRATE = 48000             # every sentence ends up as 48 kHz, mono, 16 bit
LAUTHEIT = "I=-16:TP=-1.5:LRA=11"  # EBU R128 target for every sentence (−16 LUFS, as podcasts and web video)

STATUS_WERTE = ("belegt", "eigen", "teilweise", "geplant", "annahme")
# A sentence that uses a fact with status "geplant" or "annahme" must say so in its own words.
KENNWOERTER = {
    "geplant": ("geplant", "soll ", "sollen", "künftig", "später", "demnächst", "vorgesehen", "noch nicht", "in arbeit",
                "nächste", "plan", "will ", "wollen"),
    "annahme": ("annahme", "angenommen", "schätz", "etwa", "rund ", "ungefähr", "vermutlich", "voraussichtlich", "ca.",
                "grob", "knapp", "erwartet", "dürfte"),
}

OHNE_FENSTER = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------------------------------- programs

def fensterlos(erfasst: bool) -> int:
    """Creation flags so that no console window pops up on Windows. With captured output the child never needs a
    console; with inherited output only when we have no console ourselves (e.g. started from a GUI or a server)."""
    if os.name != "nt":
        return 0
    if erfasst:
        return OHNE_FENSTER
    import ctypes
    return 0 if ctypes.windll.kernel32.GetConsoleWindow() else OHNE_FENSTER


def erbe_ausgabe(weiter: dict) -> dict:
    """Pass our own stdout/stderr on explicitly. Needed with CREATE_NO_WINDOW: a child without explicit handles
    would write into its own hidden console and its output would be lost."""
    for name, strom in (("stdout", sys.stdout), ("stderr", sys.stderr)):
        if name not in weiter and strom is not None:
            try:
                strom.flush()
                weiter[name] = strom.fileno()
            except (OSError, ValueError, AttributeError):
                pass
    return weiter


def lauf(*befehl: str | Path, erfassen: bool = False, pruefen: bool = True, **weiter) -> subprocess.CompletedProcess:
    argumente = [str(teil) for teil in befehl]
    if erfassen:
        weiter.update(capture_output=True, text=True, encoding="utf-8", errors="replace")
    elif fensterlos(False):
        erbe_ausgabe(weiter)
        weiter.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(argumente, check=pruefen, creationflags=fensterlos(erfassen), **weiter)


def ffmpeg(*argumente: str | Path) -> subprocess.CompletedProcess:
    """ffmpeg with captured output; raises with ffmpeg's own error text if it fails."""
    try:
        return lauf("ffmpeg", "-hide_banner", "-nostdin", *argumente, erfassen=True)
    except FileNotFoundError:
        raise SystemExit("ffmpeg fehlt (https://ffmpeg.org, unter Windows z. B. winget install Gyan.FFmpeg)") from None
    except subprocess.CalledProcessError as fehler:
        raise RuntimeError(f"ffmpeg: {(fehler.stderr or '').strip()[-800:]}") from None


def beende_baum(proc: subprocess.Popen) -> None:
    """Stops a process this program started, together with its children – only by its own PID, never by name."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # the tree option also ends Chrome's helper processes or a build's ffmpeg
        subprocess.run(["task" + "kill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=OHNE_FENSTER)
    else:
        proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


def tts_python() -> Path:
    """Python with Piper (skill folder .venv) if it exists, otherwise this Python (then without Piper)."""
    return VENV_PYTHON if VENV_PYTHON.exists() else Path(sys.executable)


def kurzhash(inhalt: bytes | str) -> str:
    if isinstance(inhalt, str):
        inhalt = inhalt.encode("utf-8")
    return hashlib.sha256(inhalt).hexdigest()[:20]


def normal(text: str) -> str:
    """Sentence text as compared and hashed everywhere: NFC, single spaces."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def lies_toml(pfad: Path) -> dict:
    with open(pfad, "rb") as datei:
        return tomllib.load(datei)


def utf8_konsole() -> None:
    for strom in (sys.stdout, sys.stderr):
        if strom and hasattr(strom, "reconfigure"):
            strom.reconfigure(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------------------------------- arguments

# options that take a value (everything else starting with -- is a switch)
WERT_OPTIONEN = {"projekt", "port", "log", "tage", "benutzer", "stimme", "ziel", "aus"}


def argumente(argv: list[str] | None = None) -> list[str]:
    """Positional arguments: everything that is neither an option nor the value of an option from WERT_OPTIONEN."""
    argv = sys.argv[1:] if argv is None else argv
    ergebnis, ueberspringen = [], False
    for wert in argv:
        if ueberspringen:
            ueberspringen = False
        elif wert.startswith("--"):
            ueberspringen = wert[2:] in WERT_OPTIONEN
        else:
            ergebnis.append(wert)
    return ergebnis


def optionen(name: str, argv: list[str] | None = None) -> list[str]:
    """All values of a repeatable option: --name a --name b or --name=a."""
    argv = sys.argv[1:] if argv is None else argv
    werte = []
    for i, wert in enumerate(argv):
        if wert == f"--{name}" and i + 1 < len(argv):
            werte.append(argv[i + 1])
        elif wert.startswith(f"--{name}="):
            werte.append(wert.split("=", 1)[1])
    return werte


def option(name: str, standard: str | None = None, argv: list[str] | None = None) -> str | None:
    """Value of --name <wert> or --name=<wert> (the last one wins)."""
    werte = optionen(name, argv)
    return werte[-1] if werte else standard


def schalter_gesetzt(name: str, argv: list[str] | None = None) -> bool:
    return f"--{name}" in (sys.argv[1:] if argv is None else argv)


# ---------------------------------------------------------------------------------------------------- project

@dataclass
class Satz:
    text: str
    bild: str
    fakten: list[str] = field(default_factory=list)
    doku: list[str] = field(default_factory=list)
    nur_wenn: str | None = None
    pause_danach: float = 0.0
    en: str = ""
    kurz: str = ""
    kurz_en: str = ""
    en_pruefen: bool = False

    def aktiv(self, schalter: dict[str, str]) -> bool:
        if not self.nur_wenn:
            return True
        name, wert = self.nur_wenn.split("=", 1)
        return str(schalter.get(name.strip())) == wert.strip()


@dataclass
class Kapitel:
    ordner: Path
    titel: str
    titel_en: str
    saetze: list[Satz]
    projekt: "Projekt"

    @property
    def name(self) -> str:
        return self.ordner.name

    def aktive_saetze(self) -> list[Satz]:
        schalter = self.projekt.schalter()
        return [satz for satz in self.saetze if satz.aktiv(schalter)]

    @property
    def arbeit(self) -> Path:
        """Work folder of the chapter under ausgabe/kapitel/ (sound, timings, rendered picture)."""
        ordner = self.projekt.ausgabe / "kapitel" / self.name
        ordner.mkdir(parents=True, exist_ok=True)
        return ordner


class Projekt:
    def __init__(self, ordner: Path) -> None:
        self.ordner = ordner.resolve()
        if not (self.ordner / "projekt.toml").exists():
            raise SystemExit(f"{self.ordner}: keine projekt.toml (neues Projekt: python werkzeuge/neu.py <ordner>)")

    def __repr__(self) -> str:
        return f"Projekt({self.ordner})"

    @property
    def ausgabe(self) -> Path:
        return self.ordner / "ausgabe"

    @property
    def aufnahmen(self) -> Path:
        return self.ordner / "aufnahmen"

    # Read fresh every time: the teleprompter changes texts while the other tools run.
    def einstellungen(self) -> dict:
        return lies_toml(self.ordner / "projekt.toml")

    def abschnitt(self, name: str) -> dict:
        return self.einstellungen().get(name, {})

    def schalter(self) -> dict[str, str]:
        return {k: str(v) for k, v in self.abschnitt("schalter").items()}

    def stimme(self) -> dict:
        werte = {"art": "auto", "piper": "de_DE-thorsten-high", "tempo": 0.95, "rauschminderung": 0}
        werte.update(self.abschnitt("stimme"))
        return werte

    def video(self) -> dict:
        werte = {"vorschau": [960, 540, 25], "final": [3840, 2160, 30], "fussnoten_im_bild": False}
        werte.update(self.abschnitt("video"))
        return werte

    def fakten(self) -> dict[str, dict]:
        datei = self.ordner / "fakten.toml"
        return lies_toml(datei) if datei.exists() else {}

    def aussprache(self, stimme: str) -> list[tuple[str, str]]:
        """Replacements only for synthetic voices, e.g. "230 °C" → "zweihundertdreißig Grad". Longest first."""
        datei = self.ordner / "aussprache.toml"
        tabelle = lies_toml(datei) if datei.exists() else {}
        paare = {**tabelle.get("alle", {}), **tabelle.get(stimme, {})}
        return sorted(paare.items(), key=lambda paar: -len(paar[0]))

    def status(self, fakt: str) -> str:
        eintrag = self.fakten()[fakt]
        return self.schalter()[eintrag["schalter"]] if "schalter" in eintrag else eintrag.get("status", "")

    def lade_kapitel(self, ordner: Path) -> Kapitel:
        daten = lies_toml(ordner / "kapitel.toml")
        saetze = [
            Satz(text=normal(e["text"]), bild=e["bild"], fakten=list(e.get("fakten", [])), doku=list(e.get("doku", [])),
                 nur_wenn=e.get("nur_wenn"), pause_danach=float(e.get("pause_danach", 0.0)),
                 en=normal(e.get("en", "")), kurz=e.get("kurz", ""), kurz_en=e.get("kurz_en", ""),
                 en_pruefen=bool(e.get("en_pruefen", False)))
            for e in daten.get("satz", [])
        ]
        return Kapitel(ordner=ordner, titel=daten["titel"], titel_en=daten.get("titel_en", ""), saetze=saetze,
                       projekt=self)

    def alle_kapitel(self) -> list[Kapitel]:
        return [self.lade_kapitel(self.ordner / "kapitel" / name) for name in self.einstellungen()["kapitel"]]

    def finde_kapitel(self, kurz: str) -> Kapitel:
        """'02' or '02-gare' or 'gare' → chapter."""
        for kapitel in self.alle_kapitel():
            if kapitel.name == kurz or kapitel.name.startswith(kurz + "-") or kapitel.name.endswith("-" + kurz):
                return kapitel
        raise SystemExit(f"Kapitel {kurz!r} steht nicht in projekt.toml (kapitel = [...])")


def finde_projekt(argv: list[str] | None = None) -> Path:
    angabe = option("projekt", argv=argv) or os.environ.get("VIDEOSEITE_PROJEKT")
    if angabe:
        return Path(angabe).expanduser()
    for ordner in [Path.cwd(), *Path.cwd().parents]:
        if (ordner / "projekt.toml").exists():
            return ordner
    raise SystemExit("Kein Projekt gefunden: --projekt <ordner> angeben oder im Projektordner aufrufen "
                     "(neues Projekt: python werkzeuge/neu.py <ordner>)")


@cache
def projekt() -> Projekt:
    return Projekt(finde_projekt())


def chrome_pfad() -> str:
    """Chrome or Edge for headless rendering: $CHROME, the usual install places, or the PATH."""
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    kandidaten = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
    ]
    for pfad in kandidaten:
        if Path(pfad).is_file():
            return pfad
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge"):
        if gefunden := shutil.which(name):
            return gefunden
    raise SystemExit("Chrome oder Edge nicht gefunden – Pfad in der Umgebungsvariable CHROME angeben")
