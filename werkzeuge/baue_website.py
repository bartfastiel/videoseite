"""Baut die Webseite zum Video nach ausgabe/website/: Player-Seiten aus website/ im Skill-Ordner (überschreibbar
durch einen Ordner website/ im Projekt), Kapiteldaten (daten.json), Untertitel als WebVTT (Deutsch und Englisch aus
kapitel.toml), Quellen- und Doku-Links je Satz, Doku-Seiten aus doku/*.md und die Videofassungen (H.264, AAC, faststart).

    python werkzeuge/baue_website.py [--projekt <ordner>]             aus dem Final-Bau: 2160p, 1080p, 720p
    python werkzeuge/baue_website.py [--projekt <ordner>] --vorschau  aus der Vorschau: nur eine kleine Fassung

Kodiert wird nur, was es noch nicht gibt: Die Dateinamen enthalten einen Fingerabdruck der Quelle und der Einstellungen,
deshalb dürfen Browser die Videos für immer zwischenspeichern. Danach: python werkzeuge/seite_lokal.py (lokal ansehen)
und python werkzeuge/hochladen.py (ausrollen).
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402
import markdown  # noqa: E402

SEITE = gemeinsam.SKILL / "website"
# (height, fps cap, crf, maxrate, bufsize, preset, level) – maxrate keeps peaks streamable; 2 s GOP for quick seeking
FINAL = [
    (2160, 60, 20, "24M", "48M", "medium", "5.2"),
    (1080, 60, 20, "9M", "18M", "slow", "4.2"),
    (720, 30, 21, "3500k", "7M", "slow", "3.1"),
]
VORSCHAU = [(540, 30, 19, "4M", "8M", "slow", "3.1")]
SPRACHEN = ("de", "en")
TON_NAME = {"de": {"de": "Deutsch", "en": "German"}, "en": {"de": "Englisch", "en": "English"}}


class Fehlerliste(list):
    def melden(self, streng: bool, text: str) -> None:
        """Error in the final build, warning in the preview (so a preview works before all translations exist)."""
        if streng:
            self.append(text)
        else:
            print(f"   Hinweis: {text}")


def sonde(datei: Path) -> dict:
    info = json.loads(gemeinsam.lauf("ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", datei,
                                     erfassen=True).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    zaehler, nenner = v.get("avg_frame_rate", "25/1").split("/")
    return {"dauer": float(info["format"]["duration"]), "breite": v["width"], "hoehe": v["height"],
            "fps": round(float(zaehler) / float(nenner or 1)), "audio": a["codec_name"] if a else None}


def kurzfassung(text: str, woerter: int = 4) -> str:
    teile = re.sub(r"[.,:;!?–]", " ", text).split()
    return " ".join(teile[:woerter]) + (" …" if len(teile) > woerter else "")


# ------------------------------------------------------------------------------------------------ documentation

def doku_laden(projekt: gemeinsam.Projekt) -> dict[str, dict]:
    """doku/<name>.md (German) and optional doku/<name>.en.md. Returns name → {titel, dateien, dokumente}."""
    ordner = projekt.ordner / "doku"
    dokus = {}
    for datei in sorted(ordner.glob("*.md")) if ordner.exists() else []:
        if datei.name.endswith(".en.md"):
            continue
        name = datei.stem
        de = markdown.umsetzen(datei.read_text(encoding="utf-8"))
        en_datei = datei.with_name(f"{name}.en.md")
        en = markdown.umsetzen(en_datei.read_text(encoding="utf-8")) if en_datei.exists() else None
        dokus[name] = {"de": de, "en": en,
                       "titel": {"de": de.titel or name, "en": (en.titel if en else "") or de.titel or name},
                       "datei": {"de": f"doku/{name}.html", "en": f"doku/{name}.en.html" if en else f"doku/{name}.html"}}
    return dokus


def doku_seiten(projekt: gemeinsam.Projekt, dokus: dict, ziel: Path, titel: dict) -> None:
    """One static page per document and language, plus all other files of doku/ (images …)."""
    vorlage = (SEITE / "doku.html").read_text(encoding="utf-8")
    (ziel / "doku").mkdir(parents=True, exist_ok=True)
    for name, d in dokus.items():
        for sprache in SPRACHEN:
            dok = d[sprache] if sprache == "en" and d["en"] else d["de"]
            if sprache == "en" and not d["en"]:
                continue  # the English interface links to the German page
            nav = ""
            for n, x in dokus.items():
                aktuell = ' aria-current="page"' if n == name else ""
                nav += (f'<li><a href="{html.escape(Path(x["datei"][sprache]).name)}"{aktuell}>'
                        f'{html.escape(x["titel"][sprache])}</a></li>')
                if n == name and dok.gliederung:  # sections of the open document
                    nav += '<li><ul class="abschnitte-liste">' + "".join(
                        f'<li><a href="#{a}">{html.escape(dok.ueberschriften[a])}</a></li>' for _, a in dok.gliederung) + "</ul></li>"
            anders = ""
            if d["en"]:
                andere = "en" if sprache == "de" else "de"
                anders = (f'<a class="sprachwechsel" href="{Path(d["datei"][andere]).name}" hreflang="{andere}">'
                          f'{"English version" if andere == "en" else "Deutsche Fassung"}</a>')
            seite = (vorlage.replace("<!--SPRACHE-->", sprache)
                     .replace("<!--TITEL-->", html.escape(f"{dok.titel} · {titel[sprache]}"))
                     .replace("<!--NAV-->", nav).replace("<!--SPRACHWECHSEL-->", anders).replace("<!--INHALT-->", dok.html))
            (ziel / d["datei"][sprache]).write_text(seite, encoding="utf-8", newline="\n")
    quelle = projekt.ordner / "doku"
    for datei in quelle.rglob("*") if quelle.exists() else []:
        if datei.is_file() and datei.suffix != ".md":
            pfad = ziel / "doku" / datei.relative_to(quelle)
            pfad.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(datei, pfad)


# ------------------------------------------------------------------------------------------------ chapters and links

def kapitel_laden(projekt: gemeinsam.Projekt, dokus: dict, streng: bool) -> tuple[list[dict], list[dict]]:
    """Chapters with absolute sentence times (offsets add up chapter durations exactly as baue.py joins them) and the
    list of all links shown over the video: public sources of the facts and links into the documentation."""
    fakten = projekt.fakten()
    fehler, kapitel, links, link_nr, versatz = Fehlerliste(), [], [], {}, 0.0

    def link_fuer(schluessel: str, eintrag: dict) -> int:
        if schluessel not in link_nr:
            link_nr[schluessel] = len(links)
            links.append({"id": len(links), **eintrag})
        return link_nr[schluessel]

    for nr, k in enumerate(projekt.alle_kapitel(), 1):
        datei = k.arbeit / "zeiten.json"
        if not datei.exists():
            raise SystemExit(f"{k.name}: noch nicht gebaut (python werkzeuge/baue.py)")
        zeiten = json.loads(datei.read_text(encoding="utf-8"))
        saetze = k.aktive_saetze()
        if [s["text"] for s in zeiten["saetze"]] != [s.text for s in saetze]:
            raise SystemExit(f"{k.name}: Text geändert seit dem letzten Bau – erst neu bauen (python werkzeuge/baue.py)")
        if not k.titel_en:
            fehler.melden(streng, f"{k.name}: titel_en fehlt in kapitel.toml")
        abschnitte, quellen = [], {}
        for i, (satz, zeit) in enumerate(zip(saetze, zeiten["saetze"])):
            ort = f"{k.name} Satz {i + 1}"
            if not satz.en:
                fehler.melden(streng, f"{ort}: englische Übersetzung (en) fehlt")
            if satz.en_pruefen:
                fehler.melden(streng, f"{ort}: Text wurde im Teleprompter geändert – en, kurz und kurz_en prüfen, dann en_pruefen entfernen")
            if not satz.kurz:
                fehler.melden(streng, f"{ort}: Zwischenüberschrift (kurz) fehlt")
            ids = []
            for fakt in satz.fakten:
                e = fakten.get(fakt, {})
                urls = [q.split()[0] for q in e.get("quelle", []) if str(q).startswith(("http://", "https://"))]
                if not urls or not e.get("fussnote"):
                    continue  # internal evidence stays internal; only public sources with a name are shown
                if not e.get("fussnote_en"):
                    fehler.melden(streng, f"fakten.toml [{fakt}]: fussnote_en fehlt")
                nummer = link_fuer(f"fakt:{fakt}", {
                    "art": "quelle", "titel": {"de": e["fussnote"], "en": e.get("fussnote_en") or e["fussnote"]},
                    "url": urls[0], "weitere": [{"url": u, "text": urlsplit(u).hostname.removeprefix("www.")} for u in urls[1:]]})
                ids.append(nummer)
                quellen.setdefault(nummer, []).append(i)
            for verweis in satz.doku:
                name, _, anker = verweis.partition("#")
                if name not in dokus:
                    fehler.append(f"{ort}: doku/{name}.md fehlt")
                    continue
                d = dokus[name]
                if anker and anker not in d["de"].anker:
                    fehler.append(f"{ort}: Anker #{anker} fehlt in doku/{name}.md")
                    continue
                if anker and d["en"] and anker not in d["en"].anker:
                    fehler.melden(streng, f"{ort}: Anker #{anker} fehlt in doku/{name}.en.md")
                ueber = {s: (d[s] or d["de"]).ueberschriften.get(anker, "") if anker else "" for s in SPRACHEN}
                ids.append(link_fuer(f"doku:{verweis}", {
                    "art": "doku", "titel": {s: ueber[s] or d["titel"][s] for s in SPRACHEN},
                    "dokument": d["titel"], "url": {s: d["datei"][s] + (f"#{anker}" if anker else "") for s in SPRACHEN}}))
            abschnitte.append({"start": round(versatz + zeit["start"], 3), "ende": round(versatz + zeit["ende"], 3),
                               "de": satz.text, "en": satz.en or satz.text, "links": ids,
                               "kurz": {"de": satz.kurz or kurzfassung(satz.text),
                                        "en": satz.kurz_en or satz.kurz or kurzfassung(satz.en or satz.text)}})
        kapitel.append({"nr": nr, "name": k.name, "titel": {"de": k.titel, "en": k.titel_en or k.titel},
                        "start": round(versatz, 3), "ende": round(versatz + zeiten["dauer"], 3), "abschnitte": abschnitte,
                        "quellen": [{"link": n, "abschnitte": a} for n, a in quellen.items()]})
        versatz += zeiten["dauer"]
    if fehler:
        raise SystemExit("Webseite nicht gebaut:\n- " + "\n- ".join(fehler))
    return kapitel, links


# ------------------------------------------------------------------------------------------------ subtitles

def zeit_vtt(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def zerlegen(text: str, laenge: int = 84) -> list[str]:
    """Split a sentence into subtitle-sized pieces: at sentence ends first, then at the comma closest to the middle."""
    stuecke = []
    for teil in re.split(r"(?<=[.!?;:])\s+", text.strip()):
        if stuecke and len(stuecke[-1]) + 1 + len(teil) <= laenge:
            stuecke[-1] += " " + teil
        else:
            stuecke.append(teil)
    ergebnis = []
    while stuecke:
        s = stuecke.pop(0)
        if len(s) <= laenge or " " not in s:
            ergebnis.append(s)
            continue
        kommas = [m.end() for m in re.finditer(r"[,;]\s", s)] or [m.end() for m in re.finditer(r"\s", s)]
        mitte = min(kommas, key=lambda p: abs(p - len(s) / 2))
        stuecke[:0] = [s[:mitte].strip(), s[mitte:].strip()]
    return ergebnis


def zeilen(text: str, laenge: int = 42) -> str:
    """Two balanced lines for cues longer than one line."""
    if len(text) <= laenge or " " not in text:
        return text
    luecken = [m.start() for m in re.finditer(" ", text)]
    p = min(luecken, key=lambda i: abs(i - len(text) / 2))
    return text[:p] + "\n" + text[p + 1:]


def vtt(kapitel: list[dict], sprache: str) -> str:
    bloecke = ["WEBVTT\n"]
    for k in kapitel:
        for a in k["abschnitte"]:
            teile = zerlegen(a[sprache])
            gesamt = sum(len(t) for t in teile)
            t0 = a["start"]
            for t in teile:
                t1 = t0 + (a["ende"] - a["start"]) * len(t) / gesamt
                bloecke.append(f"{zeit_vtt(t0)} --> {zeit_vtt(t1)}\n{zeilen(t)}\n")
                t0 = t1
    return "\n".join(bloecke)


# ------------------------------------------------------------------------------------------------ video

def fingerabdruck(quelle: Path, *einstellungen) -> str:
    st = quelle.stat()
    return hashlib.sha256(f"{quelle.name}:{st.st_size}:{st.st_mtime_ns}:{einstellungen}".encode()).hexdigest()[:10]


def kodieren(quelle: Path, info: dict, fassung: tuple, ordner: Path, name: str) -> dict:
    hoehe, fps_grenze, crf, maxrate, bufsize, preset, level = fassung
    fps = min(fps_grenze, info["fps"])
    breite = round(hoehe * 16 / 9 / 2) * 2
    ziel = ordner / f"{name}-{hoehe}p-{fingerabdruck(quelle, fassung)}.mp4"
    if not ziel.exists():
        print(f"== Kodiere {ziel.name} ({breite}×{hoehe} @ {fps}) …", flush=True)
        teil = ziel.with_suffix(".teil.mp4")
        audio = ["-c:a", "copy"] if info["audio"] == "aac" else ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        filter_ = f"scale={breite}:{hoehe}:flags=lanczos,fps={fps}" if (info["breite"], info["hoehe"]) != (breite, hoehe) else f"fps={fps}"
        gemeinsam.ffmpeg("-y", "-loglevel", "error", "-i", quelle, "-map", "0:v:0", "-map", "0:a:0?", "-vf", filter_,
                         "-c:v", "libx264", "-preset", preset, "-crf", crf, "-maxrate", maxrate, "-bufsize", bufsize,
                         "-profile:v", "high", "-level", level, "-pix_fmt", "yuv420p", "-g", fps * 2, "-keyint_min", fps,
                         *audio, "-movflags", "+faststart", teil)
        teil.replace(ziel)
    return {"hoehe": hoehe, "breite": breite, "fps": fps, "datei": f"video/{ziel.name}", "bytes": ziel.stat().st_size}


# ------------------------------------------------------------------------------------------------ main

def platzhalter(text: str, werte: dict[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: html.escape(werte.get(m[1], m[0])), text)


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    vorschau = gemeinsam.schalter_gesetzt("vorschau")
    e = projekt.einstellungen()
    web = {"akzent": "#4c8dff", "poster": 2.0, "ueber_text": "", "ueber_url": "", "hoster": "[Hoster]",
           "aufbewahrung_monate": 12, **e.get("website", {})}
    dateiname = e.get("dateiname", "video")
    quelle = projekt.ausgabe / ("vorschau/gesamt.mp4" if vorschau else f"final/{dateiname}.mp4")
    if not quelle.exists():
        raise SystemExit(f"{quelle} fehlt – erst bauen (python werkzeuge/baue.py{'' if vorschau else ' --final'}).")
    titel = {"de": e["titel"], "en": e.get("titel_en") or e["titel"]}
    dokus = doku_laden(projekt)
    kapitel, links = kapitel_laden(projekt, dokus, streng=not vorschau)
    info = sonde(quelle)
    dauer = kapitel[-1]["ende"]
    if abs(info["dauer"] - dauer) > 0.5:
        raise SystemExit(f"Video {info['dauer']:.1f} s, Kapitel zusammen {dauer:.1f} s – Bau und zeiten.json passen nicht "
                         "zusammen (alles neu bauen).")

    ziel = projekt.ausgabe / ("website-vorschau" if vorschau else "website")
    videos = ziel / "video"
    videos.mkdir(parents=True, exist_ok=True)
    stufen = VORSCHAU if vorschau else [f for f in FINAL if f[0] <= info["hoehe"]] or FINAL[-1:]
    fassungen = [kodieren(quelle, info, f, videos, dateiname) for f in stufen]

    poster_t = min(float(web["poster"]), dauer - 0.5)
    poster = videos / f"poster-{fingerabdruck(quelle, 'poster', poster_t)}.jpg"
    if not poster.exists():
        gemeinsam.ffmpeg("-y", "-loglevel", "error", "-ss", f"{poster_t:.2f}", "-i", quelle, "-frames:v", "1",
                         "-vf", "scale='min(1920,iw)':-2:flags=lanczos", "-q:v", "3", poster)
    behalten = {Path(f["datei"]).name for f in fassungen} | {poster.name}
    for alt in videos.iterdir():
        if alt.name not in behalten:
            alt.unlink()

    # page files: the skill's template, then the project's own website/ folder on top (favicon, extra CSS, texts)
    for wurzel in (SEITE, projekt.ordner / "website"):
        for datei in sorted(wurzel.rglob("*")) if wurzel.exists() else []:
            if datei.is_file() and datei.name != "doku.html":
                pfad = ziel / datei.relative_to(wurzel)
                pfad.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(datei, pfad)
    werte = {"hoster": str(web["hoster"]), "aufbewahrung": str(web["aufbewahrung_monate"]),
             "stand": time.strftime("%d.%m.%Y"), "stand_en": time.strftime("%Y-%m-%d"),
             "titel": titel["de"], "titel_en": titel["en"]}
    for seite in ziel.glob("*.html"):
        seite.write_text(platzhalter(seite.read_text(encoding="utf-8"), werte), encoding="utf-8", newline="\n")
    projekt_js = {"titel": titel, "marke": {"de": e.get("marke", ""), "en": e.get("marke_en") or e.get("marke", "")},
                  "ueber": {"text": web["ueber_text"], "url": web["ueber_url"]}, "ton": TON_NAME.get(e.get("sprache", "de"), TON_NAME["de"])}
    (ziel / "projekt.js").write_text(f"window.PROJEKT = {json.dumps(projekt_js, ensure_ascii=False)};\n", encoding="utf-8", newline="\n")
    akzent = web["akzent"] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(web["akzent"])) else "#4c8dff"
    (ziel / "thema.css").write_text(f":root {{ --akzent: {akzent}; }}\n", encoding="utf-8", newline="\n")
    doku_seiten(projekt, dokus, ziel, titel)

    (ziel / "untertitel").mkdir(exist_ok=True)
    for sprache in SPRACHEN:
        (ziel / "untertitel" / f"{sprache}.vtt").write_text(vtt(kapitel, sprache), encoding="utf-8", newline="\n")
    daten = {
        "dauer": round(dauer, 3),
        "ton": e.get("sprache", "de"),
        "fassungen": sorted(fassungen, key=lambda f: -f["hoehe"]),
        "poster": f"video/{poster.name}",
        "untertitel": {s: f"untertitel/{s}.vtt" for s in SPRACHEN},
        "kapitel": [{**k, "abschnitte": [{x: a[x] for x in ("start", "ende", "kurz", "links")} for a in k["abschnitte"]]}
                    for k in kapitel],
        "links": links,
        "doku": [{"name": n, "titel": d["titel"], "datei": d["datei"]} for n, d in dokus.items()],
    }
    (ziel / "daten.json").write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    groesse = sum(f["bytes"] for f in fassungen) / 1e9
    print(f"Fertig: {ziel} ({len(kapitel)} Kapitel, {dauer:.1f} s, {len(links)} Links, {len(dokus)} Doku-Seiten, "
          f"Videos {groesse:.2f} GB: " + ", ".join(f"{f['hoehe']}p {f['bytes'] / 1e6:.0f} MB" for f in fassungen) + ")")


if __name__ == "__main__":
    main()
