# Kamera-Prompter: selbst vor die Kamera, mit Greenscreen

Teleprompter, der gleichzeitig dich (bis 4K, angefragt 3840×2160 @ 30) und den Ton aufnimmt – mit Live-Freistellung
über dem Hintergrund im Format des späteren Beitrags (4:5 Feed, 9:16, 16:9). Typischer Einsatz: ein Video-Beitrag, in
dem du unten im Bild vor deinem Inhalt stehst und erklärst.

```sh
python <skill>/werkzeuge/kamera/server.py  --skript <text.md|kapitel.toml> --ziel <ordner> [--hintergrund <video|bild>]
python <skill>/werkzeuge/kamera/montage.py --ziel <ordner> [--hintergrund <video|bild>] [--ab <s>] [--gruenstich 0..1]
```

- **Skript:** Markdown/Text (eine Zeile = ein Satz, `#` = Kommentar) oder die `kapitel.toml` eines Videoprojekts.
- **Bedienung:** Leertaste startet/stoppt einen Take (danach nächster Satz), ←/→ wählt den Satz, B zeigt den letzten
  Take. Shift+Klick ins Bild nimmt den Grünton auf, Ziehen verschiebt die Person, Regler für Toleranz, Weichheit,
  Grünstich und Größe. Einstellungen bleiben im Browser gespeichert.
- **Qualität:** Takes werden **roh** gespeichert (`<ziel>/takes/NN-zeit.mp4|webm`, 60 Mbit/s, Ton ohne
  Rauschunterdrückung/Echo-/Pegelautomatik), daneben je eine `.json` mit Satz und Einstellungen. Freigestellt wird erst
  in der Montage – Einstellungen lassen sich also ohne neue Aufnahme ändern.
- **Freistellen:** Vorschau per WebGL-Shader (Farbabstand in YUV, Grünstich: Grün über max(Rot, Blau) wird abgezogen),
  Montage mit ffmpeg `chromakey` und derselben Grünstich-Formel (`geq`), damit Vorschau und Ergebnis übereinstimmen.
- **Montage:** je Satz der neueste Take (`--alle`: alle in Reihenfolge), Hintergrund bildfüllend zugeschnitten,
  Person an der Stelle aus der Vorschau, Ton −16 LUFS. Ausgabe `montage.mp4` (H.264 CRF 16) und `montage.srt`.
- **Hintergrund fürs Hochformat:** Ein 16:9-Film verliert im 4:5/9:16-Zuschnitt links und rechts viel – besser eigens
  im Zielformat bauen (Projekt mit `[video] vorschau/final` im Hochformat).
- Takes und Montage sind persönliche Aufnahmen: nicht in ein öffentliches Repository (`.gitignore` schließt `takes/`
  und `montage.*` aus).
