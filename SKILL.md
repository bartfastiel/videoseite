---
name: videoseite
description: Baut zu einem beliebigen Thema eine passwortgeschützte Videoseite – ein Kapitelvideo aus einem Drehbuch (Sätze, Grafik-Szenen, Faktentabelle mit Quellen), vertont per TTS (Piper, ElevenLabs) oder mit eigener Stimme über einen Teleprompter, Untertitel Deutsch/Englisch, Quellen- und Doku-Links zeitgenau klickbar über dem Video, Markdown-Dokumentation als Zusatzkapitel, Basic Auth vor allem und eine cookielose Messung je Benutzer. Verwenden, wenn jemand ein erklärendes Video, Präsentationsvideo, Pitch- oder Schulungsvideo mit Webseite bauen, ein bestehendes Videoprojekt weiterbauen, Text einsprechen, die Seite ausrollen oder auswerten will („mach ein Video zu …“, „Videoseite“, „Kapitelvideo“, „Teleprompter“, „mit mir vor dem Greenscreen“, „Video-Beitrag mit mir im Bild“, „wer hat das Video angesehen?“).
---

# Videoseite

Aus einem Drehbuch wird ein Video mit Kapiteln und daraus eine private Webseite. Alles ist Text im Projektordner
(TOML, HTML, Markdown) und wird mit den Werkzeugen in `werkzeuge/` gebaut – deterministisch, nur geänderte Kapitel neu.

- Formate aller Projektdateien: `docs/formate.md`
- Warum die Dinge so sind: `docs/best-practices.md` – vor dem ersten eigenen Projekt lesen
- Server: `deploy/README.md` (Caddy, Basic Auth, Messung)
- Vollständiges Beispiel: `vorlage/` („Wie man Brot backt“, drei Kapitel, baut ohne Zusatzdienste)

Pfade unten sind relativ zum Skill-Ordner (`<skill>`); das Projekt liegt woanders und wird mit `--projekt <ordner>`
angegeben (oder `VIDEOSEITE_PROJEKT`, oder die nächste `projekt.toml` oberhalb des aktuellen Ordners).

## Einrichten (einmal je Rechner)

Nötig: Python 3.11+, `ffmpeg`/`ffprobe` im PATH, Chrome oder Edge (Pfad notfalls in `CHROME`). Für eine echte
Ersatzstimme Piper im Skill-Ordner (ohne Piper ersetzt ein Platzhalterton die Sprache, Längen werden geschätzt):

```sh
cd <skill>
python -m venv .venv
.venv/Scripts/python -m pip install piper-tts          # Linux/macOS: .venv/bin/python
.venv/Scripts/python -m piper_tts.download_voices de_DE-thorsten-high --download-dir .cache/stimmen
python werkzeuge/pruefe.py --werkzeuge                 # Selbsttest
```

ElevenLabs nur mit `ELEVENLABS_API_KEY` und `ELEVENLABS_VOICE_ID` in der Umgebung – nie in Dateien.

## Ablauf

Jeder Schritt endet mit etwas, das sich ansehen oder anhören lässt. Erst wenn die Person zustimmt, weiter.

### 1. Thema klären

Fragen, bis klar ist: Wer schaut zu, was sollen sie danach wissen oder tun, wie lang (meist 3–10 Minuten), welche
Sprache spricht der Ton, gibt es Material (Dokumente, eigene App, Bilder), was darf auf keinen Fall vorkommen (→
`[pruefung] verboten`), wo soll die Seite laufen. Offene Entscheidungen werden Schalter (`[schalter]`).

```sh
python <skill>/werkzeuge/neu.py <projekt> "Titel des Videos"
```

### 2. Drehbuch: Sätze, Bilder, Fakten

- `projekt.toml`: Titel (de/en), Kapitelreihenfolge, `[pruefung] dauer`.
- Je Kapitel `kapitel/NN-name/kapitel.toml`: kurze, sprechbare Sätze (ein Gedanke je Satz), je Satz `bild` (Szene),
  `fakten`, `kurz`/`kurz_en`, `en`, optional `doku`.
- `fakten.toml`: **jede Aussage** mit Status und Quelle. Quellen selbst öffnen und lesen (WebFetch), nur behaupten,
  was die Quelle trägt, `geprueft` setzen. Geplantes und Geschätztes im Satz als solches benennen.
- `python <skill>/werkzeuge/pruefe.py --projekt <projekt>` muss grün sein; `--netz` prüft alle Quellen-URLs.
- `python <skill>/werkzeuge/drehbuch.py --projekt <projekt>` → `ausgabe/drehbuch.md` zum Freigeben vorlegen.

### 3. Grafik-Szenen

Je Kapitel `grafik.html` mit einer `<section data-szene="…">` je `bild` (siehe `docs/formate.md`). Gemeinsames in
`grafik/` (Farben in `basis.css`). Die Grafik hängt nur von der Zeit ab: feste Zufallssaat, keine Timer, keine
CSS-Animationen. Die obere rechte Ecke frei lassen (dort erscheinen auf der Webseite die Quellen), ebenso den
unteren Rand (Steuerleiste und Untertitel des Players).

```sh
python <skill>/werkzeuge/schau.py --projekt <projekt> 02     # Echtzeit-Vorschau mit Ton im Browser, ohne Rendern
```

Echte Oberflächen (eigene Web-App) nicht per Bildschirmaufnahme, sondern deterministisch:
`[[aufnahme]]` in `projekt.toml`, dann `python <skill>/werkzeuge/ui_aufnahme.py [--final]`; die Grafik zeigt die
Bildfolge mit `B.folge()`. 3D aus Blender oder Unreal geht genauso: Bilder nach `ausgabe/folgen/<name>/0001.png …`
rendern, Datei `fertig` mit der Bildrate daneben legen.

### 4. Vorschau

```sh
python <skill>/werkzeuge/baue.py --projekt <projekt>          # alle Kapitel, 960×540, plus gesamt.mp4
python <skill>/werkzeuge/baue.py --projekt <projekt> 02       # nur ein Kapitel
```

Die Kontaktabzüge `ausgabe/vorschau/*-uebersicht.jpg` selbst ansehen (Read) – Überlappungen, leere Szenen,
abgeschnittene Texte – und erst dann der Person die Vorschau zeigen.

### 5. Eigene Stimme (optional): Teleprompter

```sh
python <skill>/werkzeuge/aufnahme/server.py --projekt <projekt>
```

Die Person spricht Satz für Satz ein (Leertaste, 1 s Vorlauf, Karaoke im Tempo der Ersatzstimme, Längenvergleich).
Textänderungen aus dem Teleprompter landen in `text-aenderungen.md` und setzen `en_pruefen = true` – danach `en`,
`kurz`, `kurz_en` nachziehen und die Markierung entfernen; Anmerkungen stehen in `text-anmerkungen.md` und sind
Arbeitsaufträge. Wenn alles eingesprochen ist: `[stimme] art = "eigene"`.

### 5b. Selbst ins Bild (optional): Kamera-Prompter mit Greenscreen

```sh
python <skill>/werkzeuge/kamera/server.py  --skript <text.md|kapitel.toml> --ziel <ordner> --hintergrund <video|bild>
python <skill>/werkzeuge/kamera/montage.py --ziel <ordner> --hintergrund <video|bild>
```

Nimmt die Person Satz für Satz mit Kamera (bis 4K, roh) und Ton auf, Vorschau freigestellt über dem Hintergrund im
Zielformat (4:5, 9:16, 16:9); die Montage stellt in voller Qualität frei (Grünstich-Regler) und schreibt
`montage.mp4` und `montage.srt`. Details: [`docs/kamera.md`](docs/kamera.md).

### 6. Endbau

```sh
python <skill>/werkzeuge/pruefe.py --projekt <projekt> --final
python <skill>/werkzeuge/ui_aufnahme.py --projekt <projekt> --final     # nur wenn es [[aufnahme]] gibt
python <skill>/werkzeuge/baue.py --projekt <projekt> --final            # 4K; dauert – im Hintergrund starten
```

### 7. Webseite

```sh
python <skill>/werkzeuge/baue_website.py --projekt <projekt> [--vorschau]   # Fassungen, Untertitel, Doku, daten.json
python <skill>/werkzeuge/pruefe_seite.py --projekt <projekt> [--vorschau]   # Browser-Test, Screenshots
python <skill>/werkzeuge/seite_lokal.py --projekt <projekt>                 # selbst ansehen: http://127.0.0.1:8321
```

`pruefe_seite.py` muss „Alles in Ordnung“ melden; die Screenshots in `ausgabe/pruefung-seite/` selbst ansehen.
Eigene Anpassungen der Seite (Favicon, Texte im Impressum) als Dateien in `<projekt>/website/`.

### 8. Passwortschutz und Ausrollen

Nach `deploy/README.md`: Caddy-Block übernehmen, einen Benutzer je Empfängergruppe plus einen eigenen anlegen
(Hashes nur in der Server-Umgebung), `[ausrollen]` und `[website] hoster` eintragen, Impressum-Angaben als
Umgebungsvariablen. Dann `python <skill>/werkzeuge/hochladen.py --projekt <projekt>` und mit `curl -I` prüfen, dass
ohne Anmeldung alles 401 liefert. Das Ausrollen ist nach außen sichtbar: vorher bestätigen lassen.

### 9. Auswertung

```sh
python <skill>/werkzeuge/auswertung.py --projekt <projekt> [--alle] [--tage 30]
```

Je Benutzer: Aufrufe, Sitzungen, geschaute Minuten, Kapitel, bis zum Ende, geöffnete Quellen.

## Regeln

- **Nur Belegtes behaupten.** Kein Satz ohne Fakt, kein `belegt` ohne selbst gelesene öffentliche Quelle.
- **Keine Geheimnisse in Dateien:** Passwörter, Hashes, API-Schlüssel, Anschrift fürs Impressum kommen aus der
  Umgebung. `pruefe.py` sucht danach – ein Treffer ist ein Fehler, nicht wegdiskutieren.
- **Basic Auth vor allem**, auch vor CSS und Video. Nichts öffentlich ablegen, auch nicht „kurz zum Testen“.
- **Vorschau vor 4K**, und bei jedem Bau nur, was sich geändert hat (die Werkzeuge erkennen das selbst).
- **Prozesse nur per eigener PID beenden** (die Werkzeuge tun das); nie Prozesse nach Namen beenden.
- **Eigene Stimmaufnahmen** (`aufnahmen/`) und `ausgabe/` gehören nicht in ein öffentliches Repository.

## Werkzeuge

| Werkzeug | Zweck |
|---|---|
| `neu.py` | neues Projekt aus der Vorlage |
| `pruefe.py` | Projekt prüfen (`--final` streng, `--netz` Links), Selbsttests (`--werkzeuge`) |
| `drehbuch.py` | Drehbuch mit Fakten als Markdown zum Freigeben |
| `schau.py` | Echtzeit-Vorschau einer Kapitelgrafik mit Ton |
| `tts.py` | Vertonung (von `baue.py` aufgerufen; `--stimme` überschreibt `[stimme] art`) |
| `baue.py` | Ton → Grafik → Kapitel → Gesamtvideo (`--final`, `--neu`, `--stimme`) |
| `ui_aufnahme.py` | Web-Oberflächen Bild für Bild mit virtueller Zeit aufnehmen |
| `aufnahme/server.py` | Teleprompter zum Selbst-Einsprechen |
| `kamera/server.py`, `kamera/montage.py` | Kamera-Prompter mit Greenscreen-Vorschau, Montage über einem Hintergrund |
| `baue_website.py` | Webseite aus dem Video bauen |
| `seite_lokal.py` | Webseite lokal wie hinter Caddy (Basic Auth, Header, Log) |
| `pruefe_seite.py` | Webseite im Browser prüfen, Screenshots |
| `hochladen.py` | per ssh ausrollen, Impressum einsetzen |
| `auswertung.py` | Messung auswerten (Server per ssh oder `--log`) |
