# Videoseite

Ein [Claude-Code](https://claude.com/claude-code)-Skill und ein Satz kleiner Werkzeuge, mit denen aus einem Drehbuch
ein Kapitelvideo und daraus eine private Webseite wird – zu einem beliebigen Thema.

![Player der Beispielseite: Kapitelnavigation, Quellen und Doku-Link über dem Video, englische Untertitel](docs/bilder/player.jpg)

- **Drehbuch als Text:** Sätze je Kapitel in TOML, jede Aussage mit einem Eintrag in einer Faktentabelle (Status,
  Quelle, Prüfdatum). Ein Prüfskript lässt nichts Unbelegtes durch.
- **Grafik als Code:** Szenen in HTML/SVG/JavaScript, Bild für Bild in Chrome headless gerendert – deterministisch,
  in jeder Auflösung bis 4K, das Timing folgt der Stimme. Nur geänderte Kapitel werden neu gebaut.
- **Stimme:** Piper (lokal, kostenlos), ElevenLabs oder die eigene Stimme über einen Teleprompter im Browser mit
  Karaoke im Original-Tempo, Längenvergleich, Textänderung und schonender Nachbearbeitung (−16 LUFS).
- **Selbst ins Bild:** Kamera-Prompter nimmt dich Satz für Satz in bis zu 4K auf, zeigt dich live vor dem
  Greenscreen freigestellt über dem Hintergrund (4:5, 9:16, 16:9) und montiert danach in voller Qualität
  ([docs/kamera.md](docs/kamera.md)).
- **Webseite:** eigener Player mit Kapiteln, Untertiteln Deutsch/Englisch nach Browsersprache, Quellen und
  Doku-Links zeitgenau klickbar über dem Video (auch im Vollbild), Markdown-Dokumentation als Zusatzkapitel,
  Sprunglinks, mehrere Qualitätsstufen, strenge CSP, keine fremden Quellen.
- **Privat und datensparsam:** Basic Auth vor allem (Caddy-Beispiel), Messung ohne Cookies je Benutzer mit
  gekürzter IP und ehrlichem Datenschutzhinweis, Auswertung per Skript.

## Schnellstart mit dem Beispiel

Voraussetzungen: Python 3.11+, `ffmpeg` im PATH, Chrome oder Edge. Sonst nichts – alles andere ist
Python-Standardbibliothek.

```sh
git clone https://github.com/bartfastiel/videoseite.git
cd videoseite
python werkzeuge/pruefe.py --projekt vorlage                  # Projekt und Werkzeuge prüfen
python werkzeuge/baue.py --projekt vorlage                    # Vorschau-Video (960×540) → vorlage/ausgabe/vorschau/
python werkzeuge/baue_website.py --projekt vorlage --vorschau # Webseite → vorlage/ausgabe/website-vorschau/
python werkzeuge/pruefe_seite.py --projekt vorlage --vorschau # Browser-Test mit Screenshots
python werkzeuge/seite_lokal.py --projekt vorlage --vorschau  # ansehen: http://127.0.0.1:8321 (gast / gast)
```

Ohne Piper spricht ein synthetischer Platzhalterton – Bild, Timing und Webseite sind trotzdem vollständig. Mit
Piper (empfohlen):

```sh
python -m venv .venv
.venv/Scripts/python -m pip install piper-tts             # Linux/macOS: .venv/bin/python
.venv/Scripts/python -m piper_tts.download_voices de_DE-thorsten-high --download-dir .cache/stimmen
```

Weiter mit 4K: `python werkzeuge/ui_aufnahme.py --projekt vorlage --final`, dann
`python werkzeuge/baue.py --projekt vorlage --final` und `python werkzeuge/baue_website.py --projekt vorlage`.

## Als Skill in Claude Code

Den Ordner unter `~/.claude/skills/videoseite` verfügbar machen – als Klon, Verknüpfung oder Junction:

```sh
git clone https://github.com/bartfastiel/videoseite.git ~/.claude/skills/videoseite
# Windows, vorhandener Klon:  mklink /J %USERPROFILE%\.claude\skills\videoseite C:\pfad\zu\videoseite
```

Danach genügt „Mach ein Video zu …“ oder „Ich will den Text selbst einsprechen“. Der Ablauf steht in
[`SKILL.md`](SKILL.md): Thema klären → Drehbuch mit Fakten → Grafik-Szenen → Vorschau → Teleprompter → Endbau →
Webseite → Passwortschutz und Ausrollen → Auswertung.

## Aufbau

| Ordner | Inhalt |
|---|---|
| `SKILL.md` | Anleitung für Claude Code |
| `werkzeuge/` | alle Werkzeuge (Python, Standardbibliothek; Piper optional in `.venv`) |
| `werkzeuge/aufnahme/` | Teleprompter (lokaler Server und Oberfläche) |
| `werkzeuge/kamera/` | Kamera-Prompter mit Greenscreen und Montage |
| `website/` | Vorlage der Webseite (Player, Quellen, Doku-Seiten, Impressum, Datenschutz) |
| `vorlage/` | Beispielprojekt „Wie man Brot backt“ – Ausgangspunkt für eigene Projekte (`neu.py`) |
| `deploy/` | Caddyfile mit Basic Auth, Kopfzeilen und Messprotokoll, Anleitung |
| `docs/` | [Best Practices](docs/best-practices.md), [Dateiformate](docs/formate.md) |

## Datenschutz und Sicherheit

- Passwort-Hashes, API-Schlüssel und Impressumsangaben kommen nur aus Umgebungsvariablen; `pruefe.py` meldet alles,
  was in Projektdateien nach einem Geheimnis aussieht.
- Eigene Stimm- und Kameraaufnahmen (`aufnahmen/`, `takes/`, `montage.*`) und alles Erzeugte (`ausgabe/`) sind von Git ausgeschlossen.
- Datenschutzhinweis und Impressum sind Vorlagen, die genau beschreiben, was Caddyfile und Player tun – keine
  Rechtsberatung. Wer etwas am Messverfahren ändert, ändert auch den Text.

## Lizenz

[MIT](LICENSE). Die Beispielquellen verweisen auf Wikipedia-Artikel; deren Texte sind nicht Teil des Repositorys.

---

## English

**Videoseite** turns a script into a chaptered explainer video and a private web page about any topic. It is a
[Claude Code](https://claude.com/claude-code) skill (`SKILL.md`, in German) plus small, dependency-free tools
(Python standard library, ffmpeg, headless Chrome/Edge; Piper TTS optional):

- Script in TOML, every claim backed by an entry in a fact table (status, source, date checked); a checker refuses
  unbacked statements.
- Graphics as HTML/SVG/JS, rendered frame by frame (deterministic, up to 4K), timed to the voice; only changed
  chapters are rebuilt. Web UIs are captured with a virtual clock instead of screen recording.
- Voice by Piper, ElevenLabs or your own via a browser teleprompter (karaoke at the original pace, length
  comparison, in-place text edits, gentle processing to −16 LUFS).
- Web player with chapters, German/English subtitles chosen by browser language, sources and documentation links
  shown as clickable overlays exactly while the matching sentence plays (also in full screen), Markdown docs as extra
  chapters, deep links, several quality levels, strict CSP.
- Basic Auth in front of everything (Caddy example), cookie-free per-user playback measurement with truncated IPs and
  an honest privacy notice, plus an analysis script.

Quick start: see the commands above (they work as-is). Code comments are in English, documentation in German.
License: MIT.
