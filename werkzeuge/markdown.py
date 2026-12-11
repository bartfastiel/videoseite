"""Kleiner Markdown-Umsetzer für die Dokumentation zum Video (doku/*.md → HTML), nur Standardbibliothek.

Kann: Überschriften (mit Anker, auch fest: „## Titel {#anker}“), Absätze, Listen (auch nummeriert), Zitate,
Codeblöcke (```), Tabellen, Trennlinien, **fett**, *kursiv*, `code`, [Links](ziel), ![Bilder](pfad), <https://…>.
Links auf andere .md-Dateien zeigen danach auf die .html-Seite; Links nach außen öffnen in einem neuen Tab.
Rohes HTML wird nicht durchgelassen (alles wird maskiert) – die Seiten laufen unter einer strengen CSP.

Anker entstehen aus dem Überschriftentext: klein, ä → ae, ö → oe, ü → ue, ß → ss, alles andere → „-“.
„## Gehen lassen“ bekommt also den Anker „gehen-lassen“, verlinkt im Drehbuch als doku = ["rezept#gehen-lassen"].
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

FESTER_ANKER = re.compile(r"\s*\{#([A-Za-z0-9_-]+)\}\s*$")


def anker(text: str) -> str:
    text = re.sub(r"[`*_\[\]()!]", "", text).lower()
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        text = text.replace(alt, neu)
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def ziel(url: str) -> tuple[str, bool]:
    """Link target for the HTML page and whether it leaves the site."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
        return url, not url.lower().startswith("mailto:")
    pfad, _, rest = url.partition("#")
    if pfad.endswith(".md"):
        pfad = pfad[:-3] + ".html"
    return pfad + (f"#{rest}" if rest else ""), False


def zeile(text: str) -> str:
    """Inline markup of one line or paragraph; everything else is escaped."""
    platzhalter: list[str] = []

    def merke(teil: str) -> str:
        platzhalter.append(teil)
        return f"\x00{len(platzhalter) - 1}\x00"

    text = re.sub(r"`([^`]+)`", lambda m: merke(f"<code>{html.escape(m[1])}</code>"), text)

    def bild(m: re.Match) -> str:
        quelle, _ = ziel(m[2])
        return merke(f'<img src="{html.escape(quelle)}" alt="{html.escape(m[1])}" loading="lazy">')

    def link(m: re.Match) -> str:
        adresse, aussen = ziel(m[2])
        extra = ' target="_blank" rel="noopener noreferrer"' if aussen else ""
        return merke(f'<a href="{html.escape(adresse)}"{extra}>') + m[1] + merke("</a>")

    text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", bild, text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, text)
    text = re.sub(r"<(https?://[^>\s]+)>", lambda m: merke(
        f'<a href="{html.escape(m[1])}" target="_blank" rel="noopener noreferrer">{html.escape(m[1])}</a>'), text)
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"<em>\1</em>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: platzhalter[int(m[1])], text)


@dataclass
class Dokument:
    html: str
    titel: str
    anker: list[str] = field(default_factory=list)
    ueberschriften: dict[str, str] = field(default_factory=dict)  # anchor → plain heading text
    gliederung: list[tuple[int, str]] = field(default_factory=list)  # (level, anchor) of the level-2 headings


def umsetzen(quelltext: str) -> Dokument:
    zeilen = quelltext.replace("\r\n", "\n").split("\n")
    teile: list[str] = []
    titel, alle_anker, ueberschriften, gliederung = "", [], {}, []
    i = 0

    def absatz_ende(z: str) -> bool:
        return (not z.strip() or z.startswith(("#", ">", "```", "|")) or re.match(r"^\s*([-*+]|\d+[.)])\s", z) is not None
                or re.match(r"^\s*(---+|\*\*\*+)\s*$", z) is not None)

    while i < len(zeilen):
        z = zeilen[i]
        if not z.strip():
            i += 1
            continue
        if z.startswith("```"):
            sprache = z[3:].strip()
            code = []
            i += 1
            while i < len(zeilen) and not zeilen[i].startswith("```"):
                code.append(zeilen[i])
                i += 1
            klasse = f' class="sprache-{html.escape(sprache)}"' if sprache else ""
            teile.append(f"<pre><code{klasse}>{html.escape(chr(10).join(code))}</code></pre>")
            i += 1
            continue
        if m := re.match(r"^(#{1,6})\s+(.*)$", z):
            ebene, text = len(m[1]), m[2].strip()
            fest = FESTER_ANKER.search(text)
            if fest:
                text = text[:fest.start()]
            kennung = fest[1] if fest else anker(text)
            basis, n = kennung, 2
            while kennung in alle_anker:
                kennung, n = f"{basis}-{n}", n + 1
            alle_anker.append(kennung)
            ueberschriften[kennung] = re.sub(r"[`*_]", "", text)
            titel = titel or (ueberschriften[kennung] if ebene == 1 else "")
            if ebene == 2:
                gliederung.append((ebene, kennung))
            teile.append(f'<h{ebene} id="{kennung}">{zeile(text)}</h{ebene}>')
            i += 1
            continue
        if re.match(r"^\s*(---+|\*\*\*+)\s*$", z):
            teile.append("<hr>")
            i += 1
            continue
        if z.startswith(">"):
            zitat = []
            while i < len(zeilen) and zeilen[i].startswith(">"):
                zitat.append(zeilen[i][1:].removeprefix(" "))
                i += 1
            innen = umsetzen("\n".join(zitat))
            alle_anker += innen.anker
            ueberschriften.update(innen.ueberschriften)
            teile.append(f"<blockquote>{innen.html}</blockquote>")
            continue
        if z.startswith("|") and i + 1 < len(zeilen) and re.match(r"^\|?\s*:?-+", zeilen[i + 1]):
            def zellen(text: str) -> list[str]:
                return [c.strip() for c in text.strip().strip("|").split("|")]
            kopf = zellen(z)
            ausrichtung = ["right" if c.endswith(":") and not c.startswith(":") else "center" if c.startswith(":") and c.endswith(":") else ""
                           for c in zellen(zeilen[i + 1])]
            def attr(n: int) -> str:
                return f' class="{ausrichtung[n]}"' if n < len(ausrichtung) and ausrichtung[n] else ""
            reihen = []
            i += 2
            while i < len(zeilen) and zeilen[i].startswith("|"):
                reihen.append(zellen(zeilen[i]))
                i += 1
            kopf_html = "".join(f"<th{attr(n)}>{zeile(c)}</th>" for n, c in enumerate(kopf))
            koerper = "".join("<tr>" + "".join(f"<td{attr(n)}>{zeile(c)}</td>" for n, c in enumerate(r)) + "</tr>" for r in reihen)
            teile.append(f'<div class="tabelle"><table><thead><tr>{kopf_html}</tr></thead><tbody>{koerper}</tbody></table></div>')
            continue
        if m := re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", z):
            nummeriert = m[2][0].isdigit()
            eintraege: list[str] = []
            while i < len(zeilen):
                m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", zeilen[i])
                if m and m[2][0].isdigit() == nummeriert:
                    eintraege.append(m[3])
                elif zeilen[i].startswith(("  ", "\t")) and zeilen[i].strip() and eintraege:
                    eintraege[-1] += " " + zeilen[i].strip()
                else:
                    break
                i += 1
            art = "ol" if nummeriert else "ul"
            teile.append(f"<{art}>" + "".join(f"<li>{zeile(e)}</li>" for e in eintraege) + f"</{art}>")
            continue
        absatz = [z.strip()]
        i += 1
        while i < len(zeilen) and not absatz_ende(zeilen[i]):
            absatz.append(zeilen[i].strip())
            i += 1
        teile.append(f"<p>{zeile(' '.join(absatz))}</p>")
    return Dokument(html="\n".join(teile), titel=titel, anker=alle_anker, ueberschriften=ueberschriften,
                    gliederung=gliederung)
