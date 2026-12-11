// Full list of the video's sources, grouped by chapter (data from daten.json, built by werkzeuge/baue_website.py).
"use strict";
(async () => {
  const L = window.SPRACHE;
  const el = (tag, klasse, text) => {
    const e = document.createElement(tag);
    if (klasse) e.className = klasse;
    if (text != null) e.textContent = text;
    return e;
  };
  const link = (url, text, klasse) => {
    const a = el("a", klasse || "", text);
    Object.assign(a, { href: url, target: "_blank", rel: "noopener noreferrer", title: url });
    return a;
  };
  const daten = await (await fetch("daten.json", { cache: "no-cache" })).json();
  const liste = document.getElementById("liste");
  for (const k of daten.kapitel.filter((k) => k.quellen.length)) {
    const h2 = el("h2");
    const sprung = el("a", "", k.titel[L]);
    sprung.href = `./#kapitel-${k.nr}`;
    h2.append(el("span", "nr", String(k.nr).padStart(2, "0")), sprung);
    const ul = el("ul");
    for (const q of k.quellen) {
      const quelle = daten.links[q.link];
      const li = el("li");
      li.append(link(quelle.url, quelle.titel[L] || quelle.titel.de));
      for (const w of quelle.weitere || []) li.append(link(w.url, w.text, "neben"));
      ul.append(li);
    }
    liste.append(h2, ul);
  }
})();
