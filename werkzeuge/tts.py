"""Tonspur der Kapitel: jeden Satz vertonen, bearbeiten, zusammensetzen, Zeitmarken für die Grafik schreiben.

    python werkzeuge/tts.py [--projekt <ordner>] [kapitel …]

baue.py ruft das selbst auf (mit der Python-Umgebung .venv im Skill-Ordner, falls Piper dort installiert ist).
Ergebnis je Kapitel in ausgabe/kapitel/<name>/: ton.wav (48 kHz, mono) und zeiten.json (Start und Ende jedes
Satzes in Sekunden, Gesamtdauer). Die Grafik richtet sich nur nach zeiten.json. Wechselt die Stimme oder das
Sprechtempo, passt sich das Bild deshalb von selbst an („Timing folgt der Stimme“).

Stimmen (projekt.toml, [stimme] art = …):
- auto:       Piper, wenn installiert, sonst der synthetische Platzhalterton.
- piper:      offline und kostenlos (Stimme in [stimme] piper, Modell unter .cache/stimmen/ im Skill-Ordner).
- elevenlabs: Umgebungsvariablen ELEVENLABS_API_KEY und ELEVENLABS_VOICE_ID; nur geänderte Sätze kosten Zeichen.
- eigene:     eigene Aufnahmen aus aufnahmen/<hash>.wav (Teleprompter werkzeuge/aufnahme/server.py). Fehlende
              Sätze spricht Piper bzw. der Platzhalterton; die Liste steht am Ende der Ausgabe.
- ton:        synthetischer Platzhalterton (Summen im Sprechrhythmus), läuft überall ohne Zusatzdienste.

Jeder Satz wird auf 48 kHz gebracht und auf −16 LUFS normalisiert (zwei Durchgänge, damit kurze Sätze nicht
pumpen). Eigene Aufnahmen bekommen zusätzlich einen Hochpass gegen Rumpeln, Stille an den Rändern wird
entfernt und das Ende klingt weich aus statt hart abgeschnitten zu werden. Eine Rauschminderung ist bewusst
aus: Sie lässt Stimmen schnell blechern klingen (einschalten nur sanft, [stimme] rauschminderung = 6).
Alles landet in ausgabe/ton-cache/; nur geänderte Sätze werden neu vertont.
"""
from __future__ import annotations

import array
import json
import math
import os
import sys
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402
from gemeinsam import ABTASTRATE, LAUTHEIT  # noqa: E402

ELEVENLABS_MODELL = "eleven_multilingual_v2"
ELEVENLABS_RATE = 22050
VERARBEITUNG = 2  # bump when the processing below changes, so cached sentences are redone


def eigene_filter(rauschminderung: float = 0) -> str:
    """Cleanup of own takes: rumble filter, optional gentle denoise, trim silence at both ends. The end is trimmed
    gently (low threshold, 0.4 s of the decay kept, 0.25 s fade-out), so the last syllable rings out instead of
    being cut – loudness normalisation raises the level afterwards, which would make a hard cut audible."""
    teile = ["highpass=f=80"]
    if rauschminderung:
        teile.append(f"afftdn=nr={float(rauschminderung):g}:nf=-50")
    teile += ["silenceremove=start_periods=1:start_silence=0.12:start_threshold=-55dB",
              "afade=t=in:st=0:d=0.02", "areverse",
              "silenceremove=start_periods=1:start_silence=0.4:start_threshold=-60dB",
              "afade=t=in:st=0:d=0.25", "areverse"]
    return ",".join(teile)


def sprechtext(projekt: gemeinsam.Projekt, text: str, stimme: str) -> str:
    for alt, neu in projekt.aussprache(stimme):
        text = text.replace(alt, neu)
    return text


def bearbeite(quelle: Path, ziel: Path, vorfilter: str = "") -> None:
    """quelle → ziel: optional cleanup, 48 kHz mono 16 bit, loudness −16 LUFS (two-pass loudnorm)."""
    messung = gemeinsam.ffmpeg("-i", quelle, "-af", ",".join(filter(None, [vorfilter, f"loudnorm={LAUTHEIT}:print_format=json"])),
                               "-f", "null", "-").stderr
    werte = json.loads(messung[messung.rindex("{"):messung.rindex("}") + 1])
    kette = [vorfilter] if vorfilter else []
    if "inf" not in werte["input_i"]:  # a silent take has no loudness to normalise
        kette.append(f"loudnorm={LAUTHEIT}:measured_I={werte['input_i']}:measured_TP={werte['input_tp']}"
                     f":measured_LRA={werte['input_lra']}:measured_thresh={werte['input_thresh']}"
                     f":offset={werte['target_offset']}:linear=true")
    zwischendatei = ziel.with_suffix(".teil")
    gemeinsam.ffmpeg("-y", "-loglevel", "error", "-i", quelle, *(["-af", ",".join(kette)] if kette else []),
                     "-ac", "1", "-ar", str(ABTASTRATE), "-c:a", "pcm_s16le", "-f", "wav", zwischendatei)
    zwischendatei.replace(ziel)


class Synthetisch:
    """Base of the generated voices: every text is rendered once, processed and cached by voice id + text."""
    name = ""

    def __init__(self, projekt: gemeinsam.Projekt) -> None:
        self.projekt = projekt

    @property
    def kennung(self) -> str:
        raise NotImplementedError

    def roh(self, text: str, ziel: Path) -> None:
        raise NotImplementedError

    def cache_pfad(self, text: str) -> Path:
        gesprochen = sprechtext(self.projekt, text, self.name)
        return (self.projekt.ausgabe / "ton-cache" / self.name /
                f"{gemeinsam.kurzhash(f'{self.kennung}|{VERARBEITUNG}|{LAUTHEIT}|{gesprochen}')}.wav")

    def satz_ton(self, text: str) -> Path:
        datei = self.cache_pfad(text)
        if not datei.exists():
            datei.parent.mkdir(parents=True, exist_ok=True)
            roh = datei.with_suffix(".roh.wav")
            self.roh(sprechtext(self.projekt, text, self.name), roh)
            try:
                bearbeite(roh, datei)
            finally:
                roh.unlink(missing_ok=True)
        return datei


def piper_kennung(projekt: gemeinsam.Projekt) -> str:
    s = projekt.stimme()
    return f"piper/{s['piper']}/{s['tempo']}"


def piper_modul():
    """Piper's module; since 1.9 it is called piper_tts (the old name still works, with a warning)."""
    try:
        import piper_tts as modul
    except ImportError:
        import piper as modul
    return modul


def piper_verfuegbar(projekt: gemeinsam.Projekt) -> bool:
    try:
        piper_modul()
    except ImportError:
        return False
    return (gemeinsam.STIMMEN / f"{projekt.stimme()['piper']}.onnx").exists()


class Piper(Synthetisch):
    name = "piper"

    def __init__(self, projekt: gemeinsam.Projekt) -> None:
        super().__init__(projekt)
        self._stimme = None

    @property
    def kennung(self) -> str:
        return piper_kennung(self.projekt)

    def roh(self, text: str, ziel: Path) -> None:
        if self._stimme is None:
            modul = piper_modul()  # only in the .venv of the skill folder
            modell = gemeinsam.STIMMEN / f"{self.projekt.stimme()['piper']}.onnx"
            if not modell.exists():
                raise SystemExit(f"Piper-Stimme fehlt: {modell} (README, Abschnitt Einrichten)")
            self._stimme = modul.PiperVoice.load(str(modell))
            self._konfiguration = modul.SynthesisConfig(length_scale=float(self.projekt.stimme()["tempo"]))
        with wave.open(str(ziel), "wb") as datei:
            self._stimme.synthesize_wav(text, datei, syn_config=self._konfiguration)


class ElevenLabs(Synthetisch):
    name = "elevenlabs"

    def __init__(self, projekt: gemeinsam.Projekt, pruefen: bool = True) -> None:
        super().__init__(projekt)
        self.schluessel = os.environ.get("ELEVENLABS_API_KEY", "")
        self.stimme = os.environ.get("ELEVENLABS_VOICE_ID", "")
        if pruefen and (not self.schluessel or not self.stimme):
            raise SystemExit("Für ElevenLabs die Umgebungsvariablen ELEVENLABS_API_KEY und ELEVENLABS_VOICE_ID setzen")

    @property
    def kennung(self) -> str:
        return f"elevenlabs/{self.stimme}/{ELEVENLABS_MODELL}"

    def anfrage(self, text: str) -> urllib.request.Request:
        adresse = f"https://api.elevenlabs.io/v1/text-to-speech/{self.stimme}?output_format=pcm_{ELEVENLABS_RATE}"
        inhalt = json.dumps({"text": text, "model_id": ELEVENLABS_MODELL,
                             "language_code": self.projekt.einstellungen().get("sprache", "de")}).encode()
        return urllib.request.Request(adresse, data=inhalt, method="POST", headers={
            "xi-api-key": self.schluessel, "Content-Type": "application/json", "Accept": "audio/pcm"})

    def roh(self, text: str, ziel: Path) -> None:
        with urllib.request.urlopen(self.anfrage(text), timeout=120) as antwort:
            pcm = antwort.read()
        with wave.open(str(ziel), "wb") as datei:
            datei.setnchannels(1)
            datei.setsampwidth(2)
            datei.setframerate(ELEVENLABS_RATE)
            datei.writeframes(pcm)


def geschaetzte_dauer(text: str) -> float:
    """Speaking time estimate: words at a calm pace plus a little for punctuation."""
    woerter = len(text.split())
    pausen = sum(text.count(z) for z in ",;:–") * 0.15 + sum(text.count(z) for z in ".!?") * 0.25
    return max(1.2, woerter / gemeinsam.WOERTER_PRO_SEKUNDE + pausen)


class Ton(Synthetisch):
    """Placeholder voice: a soft hum in speech rhythm, as long as the sentence would take to speak. Needs nothing
    but Python, so a project builds completely before any real voice exists."""
    name = "ton"
    kennung = "ton/1"

    def roh(self, text: str, ziel: Path) -> None:
        dauer = geschaetzte_dauer(text)
        n = int(dauer * ABTASTRATE)
        # quiet gaps where the punctuation is, so the rhythm resembles the sentence
        luecken, pos = [], 0
        for wort in text.split():
            pos += len(wort) + 1
            if wort[-1] in ",;:.!?–":
                luecken.append(pos / max(1, len(text)) * dauer)
        proben = array.array("h", bytes(2 * n))
        phase = 0.0
        for i in range(n):
            t = i / ABTASTRATE
            silbe = 0.5 - 0.5 * math.cos(2 * math.pi * 4.3 * t)          # about four syllables per second
            huelle = min(1.0, t / 0.05, (dauer - t) / 0.08)
            if any(abs(t - l) < 0.12 for l in luecken):
                huelle *= 0.1
            grund = 125 + 18 * math.sin(2 * math.pi * 0.6 * t) + 8 * math.sin(2 * math.pi * 2.3 * t)
            phase += 2 * math.pi * grund / ABTASTRATE
            klang = math.sin(phase) + 0.45 * math.sin(2 * phase) + 0.2 * math.sin(3 * phase)
            proben[i] = int(5000 * huelle * (0.25 + 0.75 * silbe) * klang)
        with wave.open(str(ziel), "wb") as datei:
            datei.setnchannels(1)
            datei.setsampwidth(2)
            datei.setframerate(ABTASTRATE)
            datei.writeframes(proben.tobytes())


def aufnahme_schluessel(text: str) -> str:
    """Key of an own recording: only the normalised sentence text (no voice id, no pronunciation fixes)."""
    return gemeinsam.kurzhash(gemeinsam.normal(text))


def aufnahme_pfad(projekt: gemeinsam.Projekt, text: str) -> Path:
    return projekt.aufnahmen / f"{aufnahme_schluessel(text)}.wav"


def bearbeitet_pfad(projekt: gemeinsam.Projekt, roh: Path) -> Path:
    filter_ = eigene_filter(projekt.stimme()["rauschminderung"])
    return (projekt.ausgabe / "ton-cache" / "eigene" /
            f"{gemeinsam.kurzhash(f'{filter_}|{LAUTHEIT}|{VERARBEITUNG}|'.encode() + roh.read_bytes())}.wav")


def bearbeite_aufnahme(projekt: gemeinsam.Projekt, roh: Path) -> Path:
    """Cleaned-up copy of a raw take (cached by content)."""
    ziel = bearbeitet_pfad(projekt, roh)
    if not ziel.exists():
        ziel.parent.mkdir(parents=True, exist_ok=True)
        bearbeite(roh, ziel, eigene_filter(projekt.stimme()["rauschminderung"]))
    return ziel


class Eigene:
    """Own takes from the teleprompter; sentences without a take fall back to Piper or the placeholder tone."""
    name = "eigene"
    kennung = "eigene/aufnahmen"

    def __init__(self, projekt: gemeinsam.Projekt) -> None:
        self.projekt = projekt
        self.ersatz = Piper(projekt) if piper_verfuegbar(projekt) else Ton(projekt)

    def satz_ton(self, text: str) -> Path:
        aufnahme = aufnahme_pfad(self.projekt, text)
        if aufnahme.exists():
            return bearbeite_aufnahme(self.projekt, aufnahme)
        return self.ersatz.satz_ton(text)


def stimme_laden(projekt: gemeinsam.Projekt, art: str | None = None):
    art = art or projekt.stimme()["art"]
    if art == "auto":
        if piper_verfuegbar(projekt):
            return Piper(projekt)
        print("   Hinweis: Piper ist nicht installiert – synthetischer Platzhalterton (README, Abschnitt Einrichten)")
        return Ton(projekt)
    arten = {"piper": Piper, "elevenlabs": ElevenLabs, "eigene": Eigene, "ton": Ton}
    if art not in arten:
        raise SystemExit(f"Unbekannte Stimme {art!r} in projekt.toml (auto, piper, elevenlabs, eigene, ton)")
    return arten[art](projekt)


def lies_wav(pfad: Path) -> bytes:
    with wave.open(str(pfad), "rb") as datei:
        if (datei.getnchannels(), datei.getsampwidth(), datei.getframerate()) != (1, 2, ABTASTRATE):
            raise SystemExit(f"{pfad}: erwartet Mono, 16 Bit, {ABTASTRATE} Hz")
        return datei.readframes(datei.getnframes())


def stille(sekunden: float) -> bytes:
    return b"\x00\x00" * round(sekunden * ABTASTRATE)


def vertone_kapitel(kapitel: gemeinsam.Kapitel, stimme) -> dict:
    teile, zeit, saetze, fehlend = [stille(gemeinsam.VORLAUF)], gemeinsam.VORLAUF, [], []
    for satz in kapitel.aktive_saetze():
        if stimme.name == "eigene" and not aufnahme_pfad(kapitel.projekt, satz.text).exists():
            fehlend.append(satz.text)
        ton = lies_wav(stimme.satz_ton(satz.text))
        dauer = len(ton) / 2 / ABTASTRATE
        saetze.append({"bild": satz.bild, "text": satz.text, "start": round(zeit, 3), "ende": round(zeit + dauer, 3)})
        pause = gemeinsam.PAUSE_ZWISCHEN_SAETZEN + satz.pause_danach
        teile += [ton, stille(pause)]
        zeit += dauer + pause
    # round the chapter up to a whole raster step, so it is a whole number of frames at every frame rate
    dauer = math.ceil((zeit + gemeinsam.NACHLAUF) / gemeinsam.RASTER - 1e-6) * gemeinsam.RASTER
    teile.append(stille(dauer - zeit))
    ton = b"".join(teile)
    ton = ton[:round(dauer * ABTASTRATE) * 2].ljust(round(dauer * ABTASTRATE) * 2, b"\x00")

    ziel = kapitel.arbeit
    with wave.open(str(ziel / "ton.wav"), "wb") as datei:
        datei.setnchannels(1)
        datei.setsampwidth(2)
        datei.setframerate(ABTASTRATE)
        datei.writeframes(ton)
    zeiten = {"kapitel": kapitel.name, "titel": kapitel.titel, "stimme": stimme.kennung, "dauer": round(dauer, 3),
              "saetze": saetze, "nicht_eingesprochen": fehlend}
    (ziel / "zeiten.json").write_text(json.dumps(zeiten, ensure_ascii=False, indent=1), encoding="utf-8")
    return zeiten


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    namen = gemeinsam.argumente() or [k.name for k in projekt.alle_kapitel()]
    stimme = stimme_laden(projekt, gemeinsam.option("stimme"))
    for name in namen:
        zeiten = vertone_kapitel(projekt.finde_kapitel(name), stimme)
        print(f"   {zeiten['kapitel']}: {zeiten['dauer']:.1f} s, {len(zeiten['saetze'])} Sätze ({stimme.kennung})")
        if zeiten["nicht_eingesprochen"]:
            print(f"   Noch nicht eingesprochen, Ersatzstimme springt ein ({len(zeiten['nicht_eingesprochen'])}):")
            for text in zeiten["nicht_eingesprochen"]:
                print(f"   - {text}")


if __name__ == "__main__":
    main()
