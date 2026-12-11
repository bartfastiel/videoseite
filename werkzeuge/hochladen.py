"""Lädt die gebaute Webseite per ssh auf den Server (Ziel aus projekt.toml, Abschnitt [ausrollen]).

    python werkzeuge/hochladen.py [--projekt <ordner>] [--vorschau]

- Ziel: [ausrollen] ssh (Alias aus ~/.ssh/config), ziel (Ordner, aus dem Caddy ausliefert), url (nur für die Meldung).
- Impressum: Name, Anschrift und E-Mail werden erst beim Hochladen eingesetzt – nie im Repository, nie in ausgabe/.
  Quelle: Umgebungsvariablen IMPRESSUM_NAME, IMPRESSUM_ANSCHRIFT (Zeilen mit „|“ getrennt) und IMPRESSUM_EMAIL,
  sonst dieselben Namen aus einer .env-Datei auf dem Server ([ausrollen] server_env). Ohne sie bricht das Hochladen ab.
- Videos: Übertragen wird nur, was auf dem Server fehlt (der Name enthält einen Fingerabdruck). Vorher wird der
  freie Platz geprüft. Danach kommen die kleinen Dateien (HTML, daten.json, Untertitel), zuletzt werden Videos
  gelöscht, auf die daten.json nicht mehr zeigt. Wer die Seite gerade offen hat, merkt vom Austausch nichts.
"""
from __future__ import annotations

import html
import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402

RESERVE = 1_500_000_000  # keep this much free on the server volume
FELDER = ("IMPRESSUM_NAME", "IMPRESSUM_ANSCHRIFT", "IMPRESSUM_EMAIL")


def ssh(host: str, befehl: str, eingabe: bytes | None = None) -> str:
    r = subprocess.run(["ssh", host, befehl], input=eingabe, capture_output=True, creationflags=gemeinsam.fensterlos(True))
    if r.returncode:
        raise SystemExit(f"ssh fehlgeschlagen ({befehl[:60]}…): {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode(errors="replace")


def impressum_werte(host: str, server_env: str) -> dict[str, str]:
    werte = {f: os.environ.get(f, "").strip() for f in FELDER}
    if not all(werte.values()) and server_env:
        muster = "|".join(FELDER)
        for zeile in ssh(host, f"grep -E '^({muster})=' {shlex.quote(server_env)} || true").splitlines():
            name, _, wert = zeile.partition("=")
            if not werte.get(name):
                werte[name] = wert.strip().strip("'\"")
    return werte


def einsetzen(text: str, werte: dict[str, str]) -> str:
    anschrift = "\n".join(html.escape(z.strip()) for z in werte["IMPRESSUM_ANSCHRIFT"].split("|") if z.strip())
    email = html.escape(werte["IMPRESSUM_EMAIL"])
    return (text.replace("<!--NAME-->", html.escape(werte["IMPRESSUM_NAME"]))
            .replace("<!--ANSCHRIFT-->", anschrift)
            .replace("<!--EMAIL-->", f'<a href="mailto:{email}">{email}</a>'))


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    ausrollen = projekt.abschnitt("ausrollen")
    host, ziel = ausrollen.get("ssh", ""), ausrollen.get("ziel", "").rstrip("/")
    if not host or not ziel:
        raise SystemExit("projekt.toml [ausrollen]: ssh und ziel eintragen (siehe deploy/README.md).")
    quelle = projekt.ausgabe / ("website-vorschau" if gemeinsam.schalter_gesetzt("vorschau") else "website")
    daten_datei = quelle / "daten.json"
    if not daten_datei.exists():
        raise SystemExit(f"{quelle} fehlt – erst python werkzeuge/baue_website.py")
    werte = impressum_werte(host, ausrollen.get("server_env", ""))
    fehlend = [f for f in FELDER if not werte.get(f)]
    if fehlend:
        raise SystemExit(f"Impressum unvollständig: {', '.join(fehlend)} als Umgebungsvariable setzen "
                         "(oder in der .env auf dem Server, [ausrollen] server_env). Nichts hochgeladen.")
    daten = json.loads(daten_datei.read_text(encoding="utf-8"))
    videos = [f["datei"] for f in daten["fassungen"]] + [daten["poster"]]
    z = shlex.quote(ziel)

    vorhanden = set(ssh(host, f"mkdir -p {z}/video && ls -1 {z}/video").split())
    fehlend_videos = [v for v in videos if Path(v).name not in vorhanden]
    bedarf = sum((quelle / v).stat().st_size for v in fehlend_videos)
    frei = int(ssh(host, f"df --output=avail -B1 {z} | tail -1").strip())
    print(f"Server: {frei / 1e9:.1f} GB frei, zu übertragen {bedarf / 1e9:.2f} GB in {len(fehlend_videos)} Datei(en)")
    if bedarf + RESERVE > frei:
        raise SystemExit("Zu wenig Platz auf dem Server – nichts übertragen.")
    for v in fehlend_videos:
        pfad = shlex.quote(f"{ziel}/{v}")
        teil = shlex.quote(f"{ziel}/{v}.teil")
        print(f"  ↑ {v} ({(quelle / v).stat().st_size / 1e6:.0f} MB)", flush=True)
        with open(quelle / v, "rb") as f:
            r = subprocess.run(["ssh", host, f"cat > {teil} && mv {teil} {pfad}"], stdin=f,
                               creationflags=gemeinsam.fensterlos(False), **gemeinsam.erbe_ausgabe({}))
        if r.returncode:
            raise SystemExit(f"Übertragung von {v} fehlgeschlagen")

    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w") as tar:
        for datei in sorted(quelle.rglob("*")):
            rel = datei.relative_to(quelle).as_posix()
            if not datei.is_file() or rel.startswith("video/"):
                continue
            inhalt = datei.read_bytes()
            if datei.suffix == ".html":
                inhalt = einsetzen(inhalt.decode("utf-8"), werte).encode("utf-8")
            info = tarfile.TarInfo(rel)
            info.size, info.mode = len(inhalt), 0o644
            tar.addfile(info, io.BytesIO(inhalt))
    ssh(host, f"tar -x --no-same-owner -C {z}", puffer.getvalue())
    print(f"  ↑ Seiten, daten.json, Untertitel ({len(puffer.getvalue()) / 1e3:.0f} kB)")

    behalten = {Path(v).name for v in videos}
    alt = [n for n in ssh(host, f"ls -1 {z}/video").split() if n not in behalten]
    if alt:
        ssh(host, f"cd {z}/video && rm -f -- " + " ".join(shlex.quote(n) for n in alt))
        print(f"  × entfernt: {', '.join(alt)}")
    print(f"Fertig{': ' + ausrollen['url'] if ausrollen.get('url') else ''}")


if __name__ == "__main__":
    main()
