# Best Practices

Erfahrungen aus echten Videoseiten. Die Werkzeuge setzen das meiste davon bereits um – hier steht, **warum**.

## Inhalt: nur Belegtes behaupten

- **Jede Aussage hat einen Eintrag in `fakten.toml`** – mit Status und Quelle. Jeder Satz verweist auf seine Fakten
  (`fakten = [...]`); `pruefe.py` bricht ab, wenn ein Satz keine hat oder auf einen fehlenden Eintrag zeigt.
- **Status ehrlich setzen:** `belegt` (öffentliche Quelle, selbst gelesen, Datum in `geprueft`), `eigen` (eigenes
  Wissen, eigene Messung – mit internem Beleg), `teilweise` (der Satz nennt nur den belegten Teil), `geplant`
  (der Satz sagt „soll“, „geplant“, „künftig“ …), `annahme` (der Satz sagt „etwa“, „rund“, „geschätzt“ …).
  `pruefe.py` verlangt diese Kennwörter bei `geplant` und `annahme`.
- **Quellen öffentlich und geprüft:** Nur Quellen nennen, die Zuschauer selbst öffnen können, und jede vorher selbst
  lesen – stützt sie wirklich genau diese Aussage? Lieber eine Aussage abschwächen als eine Quelle überdehnen.
  `pruefe.py --netz` prüft, ob alle Adressen erreichbar sind; nach einem Jahr meldet es veraltete Prüfdaten.
- **Offene Entscheidungen als Schalter:** Was noch nicht feststeht (z. B. ob Preise genannt werden), wird ein
  Schalter in `[schalter]` mit vorsichtigem Standard; Sätze (`nur_wenn`) und Bildteile (`data-nur-wenn`) hängen daran.
- **Beispieldaten als Beispiel kennzeichnen** – im Bild, im Text und in der Faktentabelle.
- **Verbotene Wörter** (interne Namen, Kunden, Codenamen) in `[pruefung] verboten` eintragen. `pruefe.py` sucht sie in
  allen Projektdateien, ebenso alles, was nach Passwort, Hash, Token oder Schlüssel aussieht.

## Bild: deterministisch statt Bildschirmaufnahme

- **Timing folgt der Stimme.** Erst wird vertont, dann wird gerendert: Jede Szene beginnt mit ihrem ersten Satz,
  Einblendungen hängen an Satzanfängen (`B.satzStart`, `data-ein`). Ändert sich ein Satz, wandert das Bild mit.
- **Bild für Bild rendern statt aufnehmen.** Die Grafik ist eine Funktion der Zeit (`zeige(t)`); Chrome headless
  macht pro Bild einen Screenshot. Kein Ruckeln, keine verpassten Bilder, jede Auflösung, jeder Lauf identisch.
  Echte Web-Oberflächen nimmt `ui_aufnahme.py` genauso auf – mit virtueller Uhr für Timer, Animationen und Zufall.
- **Gleiche Grafik für Vorschau und 4K:** Die Bühne ist immer 1920 × 1080 CSS-Pixel und wird nur skaliert.
- **Obere rechte Ecke und unteren Rand frei lassen.** Oben rechts legt die Webseite Quellen und Doku-Links über
  das Video, unten liegen Steuerleiste und Untertitel (auf dem Telefon ein Viertel der Bildhöhe). Wichtiges –
  auch ein Hinweis wie „Beispiel“ – gehört nach oben links oder in die Mitte.
- **Raster für Kapitellängen:** Jedes Kapitel wird auf 0,2 s aufgerundet – ganze Bilder bei 25, 30, 50 und 60 Bildern/s,
  damit Ton und Bild beim Aneinanderhängen nicht auseinanderlaufen.

## Ablauf: schnell sehen, spät rendern

- **Schnellvorschau ohne Rendern:** `schau.py` spielt eine Kapitelgrafik in Echtzeit zum Ton im Browser – ideal beim
  Gestalten. Der Teleprompter hat eine eigene Schnellvorschau aus vorhandenen Kapitelvideos und eigenen Aufnahmen.
- **Nur geänderte Kapitel neu bauen.** Ein Fingerabdruck über alles, was in Bild und Ton eingeht, entscheidet;
  der Rest wird nur wieder zusammengefügt (Video ohne Neukodierung, Ton einmal am Ende).
- **Vorschau zuerst, 4K danach.** Vorschau (960 × 540) prüfen, Kontaktabzüge (`*-uebersicht.jpg`) ansehen, dann
  `--final`. Ein 4K-Bau dauert ein Vielfaches.
- **Drehbuch zum Freigeben:** `drehbuch.py` schreibt alle Sätze mit Fakten, Status und Quellen als Markdown – zum
  Durchlesen und Weitergeben, bevor Zeit ins Rendern fließt.

## Ton: Teleprompter und Nachbearbeitung

- **1 s Verzögerung nach dem Klick:** Die Aufnahme beginnt erst eine Sekunde nach Leertaste oder Mausklick – das
  Klicken ist nicht im Take, und man kann noch Luft holen. Anfang und Ende werden zusätzlich minimal beschnitten.
- **Sprechbeginn erkennen:** Video und Karaoke starten mit dem ersten Wort, nicht mit dem Klick.
- **Karaoke im Original-Tempo:** Die Wörter werden im Tempo der Ersatzstimme markiert – ein Taktgeber, kein Zwang.
- **Längenvergleich:** Jeder Take wird mit dem Original verglichen (±15 % gut, bis 35 % prüfen, darüber neu
  sprechen). Die Gesamtlänge des Videos wird live hochgerechnet.
- **Text in der Oberfläche ändern:** Wer beim Sprechen merkt, dass ein Satz holpert, ändert ihn direkt. Das
  schreibt `kapitel.toml`, protokolliert alt/neu und setzt `en_pruefen = true` – Übersetzung und
  Zwischenüberschrift müssen nachgezogen werden, sonst baut die finale Webseite nicht.
- **Abbrechen-Knopf:** Laufende Baus lassen sich stoppen – es werden nur die Prozesse beendet, die der Teleprompter
  selbst gestartet hat (per PID), nie andere.
- **Nachbearbeitung schonend:** Hochpass, Stille am Anfang und Ende weg, **Ausklingen statt hartem Schnitt**,
  zweistufige Lautheitsnormalisierung auf **−16 LUFS** (wie Podcasts und Web-Video). **Keine aggressive
  Rauschminderung** – sie klingt schnell blechern; lieber leiser Raum, ruhiges Mikrofon, gleicher Abstand.
- **Ersatzstimme bis zuletzt:** Sätze ohne eigene Aufnahme spricht Piper (lokal, kostenlos) – das Video ist jederzeit
  vollständig. Ohne Piper hält ein Platzhalterton die Länge.

## Webseite

- **Ton fest, Untertitel nach Browser-Sprache.** Die Oberfläche folgt der Browsersprache (Deutsch oder Englisch);
  Untertitel sind an, wenn sie von der Sprache des Tons abweicht. Beide Untertitelspuren sind immer wählbar.
- **Quellen und Doku-Links zeitgenau über dem Video:** Während ein Satz läuft, stehen seine Quellen als kleine
  klickbare Etiketten oben rechts im Player – auch im Vollbild, weil der ganze Player in den Vollbildmodus geht.
  Sie öffnen in einem neuen Tab, das Video läuft weiter. Alle Quellen stehen zusätzlich auf einer eigenen Seite.
- **Dokumentation als Zusatzkapitel:** Markdown aus `doku/` wird zu eigenen Seiten; Sätze verlinken mit
  `doku = ["datei#anker"]` an die passende Stelle. Englische Fassungen nutzen feste Anker (`## Titel {#anker}`),
  damit ein Link für beide Sprachen gilt.
- **Sprunglinks:** Die Adresse trägt immer die aktuelle Position (`#t=83`), `#kapitel-3` springt zu Kapitel 3 –
  einfach kopieren und weitergeben.
- **Mehrere Qualitätsstufen** (2160p, 1080p, 720p) mit automatischer Wahl nach Bildschirm und Datensparmodus.
  Videos tragen einen Fingerabdruck im Namen und dürfen dauerhaft im Browser-Cache bleiben.
- **Strenge CSP, keine fremden Quellen:** keine Inline-Skripte, keine Schriften oder Bibliotheken von anderen
  Servern. `pruefe_seite.py` meldet jeden CSP-Verstoß als Fehler.

## Schutz und Messung

- **Basic Auth vor allem** – auch vor HTML, CSS, Skripten, Untertiteln und Videos. Nichts ist öffentlich abrufbar,
  auch kein Vorschaubild. `pruefe_seite.py` prüft das vor jedem Ausrollen.
- **Ein Zugang je Empfängergruppe**, einer für die eigene Kontrolle. Passwort-Hashes nur in der Server-Umgebung.
- **Messung ohne Cookies:** Eine zufällige Kennung je Seitenaufruf (nicht gespeichert), der Benutzer kommt aus der
  Basic Auth, die IP wird gekürzt, Kopfzeilen werden nicht protokolliert. Das Log wird täglich neu begonnen und nach
  12 Monaten gelöscht.
- **Datenschutzhinweis ehrlich:** Er beschreibt genau das, was Caddyfile und Player tun – nicht mehr, nicht weniger.
  Ein kurzer Hinweis auf der Seite sagt es auch ohne Klick.

## Windows und Prozesse

- **Keine Konsolenfenster:** Alle Hilfsprozesse (ffmpeg, Chrome, Piper) starten mit `CREATE_NO_WINDOW`; ihre Ausgabe
  wird ausdrücklich weitergereicht, damit Meldungen trotzdem ankommen.
- **Prozesse nur per eigener PID beenden** – samt ihrer Kinder, nie per Name oder Muster. Auf einem Rechner laufen
  oft mehrere Browser, Konsolen und Werkzeuge, die niemand mitbeenden will.
- **Eigenes Chrome-Profil je Lauf** (temporär), damit nichts vom normalen Browser abhängt oder ihn stört.
