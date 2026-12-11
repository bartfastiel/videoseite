# Ausrollen mit Caddy

Die Webseite ist rein statisch: HTML, CSS, JavaScript, `daten.json`, Untertitel und Videos. Caddy liefert sie aus,
schützt **alles** mit Basic Auth und schreibt das kleine Messprotokoll. Getestet mit dem offiziellen Image `caddy:2`.

## 1. Server vorbereiten

```sh
sudo mkdir -p /srv/videoseite /var/log/caddy
```

`Caddyfile` aus diesem Ordner übernehmen (oder den Block `(videoseite)` in ein bestehendes Caddyfile kopieren und mit
`import videoseite` in den eigenen Site-Block holen). Pfade, Benutzernamen und Domain nach Bedarf anpassen.

## 2. Zugänge anlegen

Ein Benutzer je Empfängergruppe – die Auswertung zeigt je Benutzer, ob und wie weit geschaut wurde – und einer für
die eigene Kontrolle (`[messung] eigene_benutzer` in `projekt.toml`, damit er in der Auswertung ausgeblendet wird).

```sh
caddy hash-password            # oder: docker run --rm -it caddy:2 caddy hash-password
```

Die Hashes kommen in die Umgebung von Caddy (Vorlage: `umgebung.beispiel`), **nie** ins Repository. In einer
`.env`-Datei in einfache Anführungszeichen setzen, weil bcrypt-Hashes `$` enthalten. Passwörter über einen anderen
Kanal weitergeben als den Link. Zugang entziehen: Zeile löschen, `caddy reload`.

Beispiel mit Docker Compose:

```yaml
services:
  caddy:
    image: caddy:2
    restart: unless-stopped
    ports: ["80:80", "443:443"]
    env_file: /etc/caddy/videoseite.env
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - /srv/videoseite:/srv/videoseite:ro
      - /var/log/caddy:/var/log/caddy
      - caddy_data:/data
    logging:                     # error output of Caddy: limited and overwritten, as the privacy notice says
      driver: local
      options: { max-size: "10m", max-file: "3" }
volumes:
  caddy_data:
```

Ohne Docker (systemd): Die Fehlermeldungen von Caddy landen im Journal; dessen Größe begrenzt `SystemMaxUse=` in
`/etc/systemd/journald.conf`. Der Datenschutzhinweis sagt, dass sie begrenzt und laufend überschrieben werden – das
muss auf dem Server auch so eingestellt sein.

## 3. Projekt eintragen

In `projekt.toml` des Projekts:

```toml
[website]
hoster = "Name des Hosters, Standort"   # steht so im Datenschutzhinweis
aufbewahrung_monate = 12                # muss zu roll_keep_for im Caddyfile passen (8760h)

[ausrollen]
ssh = "mein-server"        # Alias aus ~/.ssh/config
ziel = "/srv/videoseite"
url = "https://video.example.org/"
server_env = ""            # optional: .env auf dem Server mit den IMPRESSUM_*-Werten

[messung]
ssh = "mein-server"
logs = "/var/log/caddy"
eigene_benutzer = ["ich"]
```

Für das Impressum `IMPRESSUM_NAME`, `IMPRESSUM_ANSCHRIFT` (Zeilen mit `|` getrennt) und `IMPRESSUM_EMAIL` als
Umgebungsvariablen setzen oder auf dem Server in `server_env` ablegen. `hochladen.py` setzt sie erst beim Hochladen
ein und bricht ab, wenn eine fehlt – sie stehen nie im Repository und nie in `ausgabe/`.

## 4. Hochladen und prüfen

```sh
python werkzeuge/baue_website.py      # aus dem Final-Bau
python werkzeuge/pruefe_seite.py      # Browser-Test hinter Basic Auth, Screenshots
python werkzeuge/hochladen.py
curl -I https://video.example.org/    # muss 401 liefern – auch für /stil.css und /video/…
```

Übertragen wird nur, was fehlt; Videos tragen einen Fingerabdruck im Namen und werden erst gelöscht, wenn
`daten.json` nicht mehr auf sie zeigt. Wer die Seite gerade offen hat, merkt vom Austausch nichts.

## 5. Auswerten

```sh
python werkzeuge/auswertung.py            # Empfänger
python werkzeuge/auswertung.py --alle     # auch die eigenen Benutzer (zeigt, dass die Messung läuft)
```

## Was protokolliert wird

Nur die Startseite und der Messpunkt `/m`: Zeit, Benutzername (nicht das Passwort), IP gekürzt (IPv4 ohne letztes
Byte, IPv6 nur die ersten 32 Bit), Protokoll und die Anfrage selbst. Keine Kopfzeilen, keine Cookies, kein
Fingerprinting. Täglich eine neue Datei, nach 12 Monaten gelöscht. Genau das beschreibt `website/datenschutz.html`;
wer am Caddyfile oder am Player etwas ändert, ändert dort den Text. Der Hinweis ist eine Vorlage, keine
Rechtsberatung.
