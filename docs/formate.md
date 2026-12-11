# Dateiformate eines Projekts

Ein Projekt ist ein Ordner. Das Beispiel `vorlage/` enthält jede Datei mit Kommentaren; `python werkzeuge/neu.py
<ordner>` kopiert es als Ausgangspunkt.

```
mein-projekt/
├── projekt.toml          Titel, Kapitelreihenfolge, Stimme, Videoformate, Webseite, Ausrollen, Messung, Prüfung
├── fakten.toml           Faktentabelle: jede Aussage mit Status und Quelle
├── aussprache.toml       Ersetzungen nur für synthetische Stimmen („230 Grad“ → „zweihundertdreißig Grad“)
├── kapitel/
│   └── 01-name/
│       ├── kapitel.toml  Sätze des Kapitels
│       └── grafik.html   Szenen des Kapitels (HTML/SVG/JS, eine Funktion der Zeit)
├── grafik/               gemeinsame Bausteine aller Kapitel (basis.js, basis.css, eigene Helfer)
├── doku/                 Markdown-Dokumentation (name.md, name.en.md, Bilder) – Zusatzkapitel der Webseite
├── material/             weiteres Material (Bilder, Web-Oberflächen für ui_aufnahme.py)
├── website/              optional: eigene Dateien, die die Player-Vorlage überschreiben (z. B. favicon.svg)
├── aufnahmen/            eigene Takes aus dem Teleprompter (nicht ins Git)
└── ausgabe/              alles Erzeugte (nicht ins Git)
```

## kapitel.toml

```toml
titel = "Der Teig"
titel_en = "The Dough"

[[satz]]
bild = "zutaten"                      # Szene in grafik.html (data-szene); Sätze einer Szene folgen aufeinander
text = "Brotteig besteht aus …"       # gesprochen und deutscher Untertitel
fakten = ["grundzutaten"]             # Einträge in fakten.toml – Pflicht
doku = ["rezept#zutaten"]             # optional: Links in doku/rezept.md, Anker der Überschrift
en = "Bread dough consists of …"      # englischer Untertitel
kurz = "Vier Zutaten"                 # Zwischenüberschrift in der Kapitelnavigation
kurz_en = "Four ingredients"
pause_danach = 0.3                    # zusätzliche Pause in Sekunden (Standard 0,35 s zwischen Sätzen)
nur_wenn = "preise_nennen=ja"         # optional: Satz nur, wenn der Schalter so steht
# en_pruefen = true                   # setzt der Teleprompter nach einer Textänderung; nach Prüfung entfernen
```

## fakten.toml

```toml
[grundzutaten]
aussage = "Brotteig besteht aus Mehl, Salz, Wasser und einem Triebmittel …"
status = "belegt"                     # belegt | eigen | teilweise | geplant | annahme
quelle = ["https://de.wikipedia.org/wiki/Brot"]   # URLs und/oder interne Belege
fussnote = "Wikipedia: Brot"          # so sehen Zuschauer die Quelle (Einblendung, Quellenseite)
fussnote_en = "Wikipedia (German): Bread"
geprueft = "2026-12-11"               # wann die Quelle gelesen wurde
# schalter = "name"                   # statt status: Status kommt aus [schalter] (für offene Entscheidungen)
```

Öffentliche Quellen (`http…` mit `fussnote`) erscheinen auf der Webseite zeitgenau über dem Video; interne Belege
bleiben intern.

## grafik.html

Die Bühne ist 1920 × 1080 CSS-Pixel. `grafik/basis.js` übernimmt Szenenwechsel, Einblendungen und Skalierung:

```html
<link rel="stylesheet" href="../../grafik/basis.css">
<div id="buehne">
  <div class="kapitelmarke">Kapitel 1 · Der Teig</div>
  <section data-szene="zutaten">
    <div class="ueberschrift" data-ein="+0.2">Vier Zutaten</div>      <!-- 0,2 s nach Szenenbeginn -->
    <div class="zeile" data-ein="#1">Salz</div>                        <!-- mit dem zweiten Satz der Szene -->
    <div class="zeile" data-ein="0.5" data-fakt="gluten">Gluten</div>  <!-- bei 50 % der gesprochenen Zeit -->
    <div data-nur-wenn="preise_nennen=ja">…</div>                      <!-- nur bei diesem Schalterwert -->
  </section>
</div>
<script src="../../grafik/basis.js"></script>
<script>
  window.zeichne = function (t) {                // eigene Bewegung; darf ein Promise liefern
    const s = B.szene("zutaten");                // {start, ende, saetze}
    const g = B.gesprochen("zutaten");           // {von, bis}: erster Satzanfang bis letztes Satzende
    el.style.opacity = B.p(t, B.satzStart("zutaten", 1));
  };
</script>
```

Helfer in `B`: `p(t, start, dauer)` (0…1, sanft auslaufend), `lin`, `zahl(t, start, dauer, von, bis)`,
`rein(el, t, start)`, `satzStart(bild, n, versatz)`, `gesprochen(bild)`, `szene(bild)`, `deutsch(x, stellen)`,
`zufall(saat)` (feste Saat – nie `Math.random`), `folge(img, folge, t, start, ende)` (Bildfolge aus
`ui_aufnahme.py`, Blender o. Ä.), `wennSchalter(name, wert)`. Alles hängt nur von `t` ab – keine Timer, keine
CSS-Animationen, kein `Date`.

`window.VIDEO` (setzt der Renderer): `saetze [{bild, text, start, ende}]`, `dauer`, `schalter`, `fakten`,
`satz_fakten`, `fussnoten_im_bild`, `folgen`.

## doku/*.md

Normales Markdown (Überschriften, Absätze, Listen, Tabellen, Zitate, Code, Links, Bilder). Jede Überschrift bekommt
einen Anker; feste Anker mit `## Titel {#anker}` – nötig, damit `name.en.md` dieselben Anker hat wie `name.md`.
Links auf andere `.md`-Dateien werden zu Links auf die erzeugten Seiten; Links ins Netz öffnen in einem neuen Tab.

## aussprache.toml

```toml
[alle]                  # für alle synthetischen Stimmen
"z. B." = "zum Beispiel"
[piper]                 # nur für Piper
"230 Grad" = "zweihundertdreißig Grad"
```

Eigene Aufnahmen sind davon nicht betroffen: Der Text im Teleprompter bleibt, wie er im Untertitel steht.
