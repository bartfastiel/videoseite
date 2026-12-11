"""Wertet die Messung der Webseite aus: liest das Zugriffslog von Caddy (nur Startseite und /m, Benutzername als
user_id, IP gekürzt) und zeigt je Benutzer eine Übersicht und je Sitzung (= ein Aufruf mit JavaScript), wann, woher
ungefähr, wie lange geschaut, welche Kapitel, ob bis zum Ende und welche Quellen oder Doku-Links geöffnet wurden.

    python werkzeuge/auswertung.py [--projekt <ordner>]               Log per ssh vom Server ([messung] in projekt.toml)
    python werkzeuge/auswertung.py --log ausgabe/lokal-zugriffe.log   Log aus einer Datei (z. B. von seite_lokal.py)
    python werkzeuge/auswertung.py --alle                             auch die eigenen Benutzer ([messung] eigene_benutzer)
    python werkzeuge/auswertung.py --tage 30                          nur Sitzungen der letzten 30 Tage in der Liste

Ereignisse der Seite (website/player.js): open beim Öffnen, play, tick alle 15 s während der Wiedergabe, pause, ende,
link beim Klick auf eine Einblendung. Geschaute Zeit = Summe der Abstände zwischen einem laufenden Ereignis (play/tick)
und dem nächsten, höchstens 20 s je Abstand – so zählen Pausen, Tabwechsel und Abbrüche nicht mit.
"""
from __future__ import annotations

import gzip
import json
import shlex
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gemeinsam  # noqa: E402

LAUFEND = {"play", "tick"}
LUECKE = 20  # seconds; longer gaps between two events do not count as watched


def berlin(ts: float) -> datetime:
    """Europe/Berlin without tzdata: CET, CEST from the last Sunday in March to the last Sunday in October (01:00 UTC)."""
    utc = datetime.fromtimestamp(ts, timezone.utc)

    def letzter_sonntag(monat: int) -> datetime:
        d = datetime(utc.year, monat, 31, 1, tzinfo=timezone.utc)
        return d - timedelta(days=(d.weekday() + 1) % 7)

    sommer = letzter_sonntag(3) <= utc < letzter_sonntag(10)
    return (utc + timedelta(hours=2 if sommer else 1)).replace(tzinfo=None)


def zeitstempel(wert) -> float:
    if isinstance(wert, (int, float)):
        return float(wert)
    return datetime.fromisoformat(str(wert).replace("Z", "+00:00")).timestamp()


def log_text(projekt: gemeinsam.Projekt) -> str:
    datei = gemeinsam.option("log")
    if datei:
        pfad = Path(datei)
        if not pfad.exists():
            raise SystemExit(f"{pfad} gibt es nicht.")
        roh = pfad.read_bytes()
        return (gzip.decompress(roh) if roh[:2] == b"\x1f\x8b" else roh).decode("utf-8", errors="replace")
    messung = projekt.abschnitt("messung")
    host, ordner = messung.get("ssh", ""), messung.get("logs", "")
    if not host or not ordner:
        raise SystemExit("Kein Log: --log <datei> angeben oder in projekt.toml [messung] ssh und logs eintragen.")
    befehl = f"cd {shlex.quote(ordner)} 2>/dev/null && ls *.log* >/dev/null 2>&1 && zcat -f *.log* || true"
    r = subprocess.run(["ssh", host, befehl], capture_output=True, creationflags=gemeinsam.fensterlos(True))
    if r.returncode:
        raise SystemExit(f"ssh {host} fehlgeschlagen: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", errors="replace")


def log_lesen(text: str) -> tuple[dict, dict]:
    """Returns (page views per user, beacon events per (user, session))."""
    aufrufe, sitzungen = defaultdict(list), defaultdict(list)
    for zeile in text.splitlines():
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        benutzer = e.get("user_id") or ""
        if not benutzer or e.get("status") not in (200, 204, 206, 304):
            continue
        ts = zeitstempel(e["ts"])
        ip = e["request"].get("client_ip") or e["request"].get("remote_ip", "?")
        teile = urlsplit(e["request"]["uri"])
        if teile.path in ("/", "/index.html"):
            aufrufe[benutzer].append((ts, ip))
            continue
        if teile.path != "/m":
            continue
        q = parse_qs(teile.query)
        s = q.get("s", [""])[0]
        if s:
            zahl = lambda name: int(float(q.get(name, ["0"])[0] or 0))  # noqa: E731
            sitzungen[(benutzer, s)].append({"ts": ts, "e": q.get("e", ["?"])[0], "t": zahl("t"), "k": zahl("k"),
                                             "q": q.get("q", [""])[0], "l": q.get("l", [""])[0], "z": q.get("z", [""])[0],
                                             "ip": ip})
    return aufrufe, sitzungen


def seitendaten(projekt: gemeinsam.Projekt) -> dict:
    for ordner in ("website", "website-vorschau"):
        datei = projekt.ausgabe / ordner / "daten.json"
        if datei.exists():
            return json.loads(datei.read_text(encoding="utf-8"))
    return {"kapitel": [{"titel": {"de": k.titel}} for k in projekt.alle_kapitel()], "links": []}


def main() -> None:
    gemeinsam.utf8_konsole()
    projekt = gemeinsam.projekt()
    alle = gemeinsam.schalter_gesetzt("alle")
    tage = float(gemeinsam.option("tage")) if gemeinsam.option("tage") else None
    eigene = set(projekt.abschnitt("messung").get("eigene_benutzer", []))
    aufrufe, roh_sitzungen = log_lesen(log_text(projekt))
    daten = seitendaten(projekt)
    titel = [k["titel"]["de"] for k in daten["kapitel"]]
    links = {str(link["id"]): link["titel"]["de"] for link in daten.get("links", [])}
    jetzt = time.time()

    sitzungen = []
    for (benutzer, s), ev in roh_sitzungen.items():
        ev.sort(key=lambda x: x["ts"])
        geschaut = sum(min(b["ts"] - a["ts"], LUECKE) for a, b in zip(ev, ev[1:]) if a["e"] in LAUFEND)
        sitzungen.append({
            "benutzer": benutzer, "beginn": ev[0]["ts"], "ende_ts": ev[-1]["ts"], "ip": ev[0]["ip"], "minuten": geschaut / 60,
            "kapitel": sorted({x["k"] for x in ev if x["e"] not in ("open", "link") and x["k"]}),
            "weiteste": max(x["t"] for x in ev), "ende": any(x["e"] == "ende" for x in ev), "q": ev[-1]["q"], "l": ev[0]["l"],
            "links": [x["z"] for x in ev if x["e"] == "link"]})

    benutzerliste = sorted(set(aufrufe) | {s["benutzer"] for s in sitzungen})
    if not alle:
        benutzerliste = [b for b in benutzerliste if b not in eigene]
    if not benutzerliste:
        print("Noch keine Zugriffe." + ("" if alle or not eigene else f" (--alle zeigt auch {', '.join(sorted(eigene))})"))
        return

    print("Übersicht je Benutzer")
    print(f"  {'Benutzer':12} {'erster Zugriff':16}  {'letzter Zugriff':16}  {'Aufrufe':>7}  {'7 Tage':>6}  {'30 Tage':>7}"
          f"  {'Sitzungen':>9}  {'mit Wiedergabe':>14}  {'Minuten':>7}  {'bis Ende':>8}  {'Links':>5}")
    for b in benutzerliste:
        seine = [s for s in sitzungen if s["benutzer"] == b]
        zeiten = [t for t, _ in aufrufe[b]] + [s["beginn"] for s in seine] + [s["ende_ts"] for s in seine]
        n = lambda tage_: sum(1 for t, _ in aufrufe[b] if t >= jetzt - tage_ * 86400)  # noqa: E731
        print(f"  {b:12} {berlin(min(zeiten)):%d.%m.%Y %H:%M}  {berlin(max(zeiten)):%d.%m.%Y %H:%M}  {len(aufrufe[b]):7d}  "
              f"{n(7):6d}  {n(30):7d}  {len(seine):9d}  {sum(1 for s in seine if s['minuten'] > 0):14d}  "
              f"{sum(s['minuten'] for s in seine):7.1f}  {sum(1 for s in seine if s['ende']):8d}  "
              f"{sum(len(s['links']) for s in seine):5d}")

    grenze = jetzt - tage * 86400 if tage else 0
    liste = sorted((s for s in sitzungen if s["benutzer"] in benutzerliste and s["beginn"] >= grenze), key=lambda s: s["beginn"])
    print(f"\nSitzungen{f' der letzten {tage:g} Tage' if tage else ''} (Zeit Europe/Berlin)")
    if not liste:
        print("  keine")
        return
    print(f"  {'Beginn':16}  {'Benutzer':12}  {'IP (gekürzt)':18}  {'Minuten':>7}  {'bis':>5}  {'Ende':4}  Spr.  Qual.  Kapitel")
    for s in liste:
        k = s["kapitel"]
        kap = (", ".join(map(str, k)) + (f" (zuletzt „{titel[k[-1] - 1]}“)" if k[-1] <= len(titel) else "")) if k else "– (nur geöffnet)"
        w = s["weiteste"]
        print(f"  {berlin(s['beginn']):%d.%m.%Y %H:%M}  {s['benutzer']:12}  {s['ip']:18}  {s['minuten']:7.1f}  {w // 60:2d}:{w % 60:02d}  "
              f"{'ja' if s['ende'] else 'nein':4}  {s['l']:4}  {(s['q'] + 'p') if s['q'] not in ('', '0') else '':5}  {kap}")
        for z in s["links"]:
            print(f"  {'':16}  {'':12}  ↗ {links.get(z, f'Link {z}')}")


if __name__ == "__main__":
    main()
