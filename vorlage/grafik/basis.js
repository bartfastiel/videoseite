// Gemeinsame Helfer für die Kapitelgrafiken. Alles hängt nur von der Zeit t (Sekunden) ab, damit
// werkzeuge/grafik.py jedes Bild exakt reproduzierbar aufnehmen kann.
//
// Eine Kapitelgrafik (kapitel/<name>/grafik.html) enthält Abschnitte <section data-szene="bild">. Ein Abschnitt
// ist sichtbar ab dem ersten Satz mit diesem "bild" bis zum Beginn der nächsten Szene und wird weich ein- und
// ausgeblendet. Elemente mit data-ein="…" blenden von selbst ein. Eigene Bewegung kommt in window.zeichne(t).
//
// window.VIDEO setzt der Renderer: saetze [{bild, text, start, ende}], dauer, schalter, fakten, satz_fakten,
// fussnoten_im_bild und folgen ({name: {pfad, anzahl, endung, fps}}, fertige Bildfolgen aus ausgabe/folgen/).
// Mit VIDEO.live (werkzeuge/schau.py) läuft die Grafik in Echtzeit mit Ton – die Schnellvorschau ohne Rendern.
(function () {
  "use strict";
  const V = window.VIDEO || { saetze: [], dauer: 10, schalter: {}, fakten: {}, folgen: {} };
  V.folgen = V.folgen || {};
  const UEBERBLENDUNG = 0.45;

  // Scenes in the order they first appear, each until the next one begins.
  const szenen = [];
  for (const satz of V.saetze) {
    if (!szenen.length || szenen[szenen.length - 1].bild !== satz.bild) {
      if (szenen.some((s) => s.bild === satz.bild)) throw new Error(`Szene ${satz.bild} kommt zweimal vor`);
      szenen.push({ bild: satz.bild, start: satz.start, saetze: [] });
    }
    szenen[szenen.length - 1].saetze.push(satz);
  }
  szenen.forEach((s, i) => {
    s.ende = i + 1 < szenen.length ? szenen[i + 1].start : V.dauer;
    if (i === 0) s.start = 0;
  });

  const begrenze = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
  const sanft = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
  const raus = (x) => 1 - Math.pow(1 - x, 3);

  const B = {
    V, szenen, begrenze, sanft, raus,
    szene(bild) {
      return szenen.find((x) => x.bild === bild) || { start: Infinity, ende: Infinity, saetze: [], fehlt: true };
    },
    // 0..1 from start to start + dauer, easing out
    p(t, start, dauer = 0.6) { return raus(begrenze((t - start) / dauer)); },
    // linear 0..1
    lin(t, start, dauer) { return begrenze((t - start) / dauer); },
    // fade an element in from below at start
    rein(el, t, start, dauer = 0.6, weg = 28) {
      const x = B.p(t, start, dauer);
      el.style.opacity = x;
      el.style.transform = `translateY(${(1 - x) * weg}px)`;
      return x;
    },
    // start of the n-th sentence (0-based) of a scene, plus offset
    satzStart(bild, n = 0, versatz = 0) {
      const s = B.szene(bild);
      return (s.saetze[n] ? s.saetze[n].start : s.start) + versatz;
    },
    // spoken part of a scene: first sentence start .. last sentence end
    gesprochen(bild) {
      const s = B.szene(bild);
      return s.saetze.length ? { von: s.saetze[0].start, bis: s.saetze[s.saetze.length - 1].ende } : { von: s.start, bis: s.ende };
    },
    zahl(t, start, dauer, von, bis) { return von + (bis - von) * sanft(begrenze((t - start) / dauer)); },
    deutsch(x, stellen = 0) { return x.toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: stellen }); },
    // Deterministic random numbers (fixed seed): same picture in every run.
    zufall(saat = 1) {
      // Park–Miller generator; the seed is spread first, small seeds would otherwise start with tiny values
      let s = (Math.abs(Math.round(saat)) * 2654435761 + 12345) % 2147483647 || 1;
      const naechste = () => (s = (s * 48271) % 2147483647) / 2147483647;
      for (let i = 0; i < 4; i++) naechste();
      return naechste;
    },
    // Shows the matching frame of a finished frame sequence (ausgabe/folgen/<name>) in an <img>. With a frame rate
    // the sequence runs in real time from start and holds its last frame; without, it is stretched over start..ende.
    // Returns a promise that resolves when the frame is decoded; return it from window.zeichne.
    folge(el, folge, t, start, ende) {
      const x = folge.fps ? (t - start) * folge.fps : B.lin(t, start, ende - start) * (folge.anzahl - 1);
      const nummer = 1 + Math.max(0, Math.min(folge.anzahl - 1, Math.floor(x)));
      const pfad = `${folge.pfad}/${String(nummer).padStart(4, "0")}.${folge.endung || "jpg"}`;
      if (el.dataset.pfad === pfad) return Promise.resolve();
      el.dataset.pfad = pfad;
      el.src = pfad;
      return el.decode().catch(() => { throw new Error("Bild fehlt: " + pfad); });
    },
    wennSchalter(name, wert) { return String(V.schalter[name]) === String(wert); },
  };

  function skaliere() {
    const buehne = document.getElementById("buehne");
    buehne.style.transform = `scale(${window.innerWidth / 1920})`;
  }

  function szenenSichtbarkeit(t) {
    for (const el of document.querySelectorAll("[data-szene]")) {
      const s = B.szene(el.dataset.szene);
      const ein = s.start === 0 ? 1 : begrenze((t - s.start) / UEBERBLENDUNG);
      const aus = s.ende >= V.dauer ? 1 : 1 - begrenze((t - s.ende) / UEBERBLENDUNG);
      el.style.opacity = Math.min(ein, aus);
      el.style.visibility = t < s.start || t > s.ende + UEBERBLENDUNG ? "hidden" : "visible";
    }
  }

  // data-ein: element fades in by itself, relative to the scene of its <section>:
  //   "+0.8" = 0.8 s after the scene begins, "#1" = start of the scene's second sentence,
  //   "0.4"  = at 40 % of the scene's spoken time (first sentence start to last sentence end)
  function einblendzeit(el) {
    const s = B.szene(el.closest("[data-szene]").dataset.szene);
    const wert = el.dataset.ein.trim();
    if (wert.startsWith("+")) return s.start + parseFloat(wert.slice(1));
    if (wert.startsWith("#")) { const n = parseInt(wert.slice(1), 10); return (s.saetze[n] || s.saetze[s.saetze.length - 1] || s).start; }
    const g = B.gesprochen(el.closest("[data-szene]").dataset.szene);
    return g.von + (g.bis - g.von) * parseFloat(wert);
  }
  let einblender = [];

  // elements with data-nur-wenn="schalter=wert" only when the switch matches
  function schalterAnwenden() {
    for (const el of document.querySelectorAll("[data-nur-wenn]")) {
      const [name, wert] = el.dataset.nurWenn.split("=");
      if (String(V.schalter[name.trim()]) !== wert.trim()) el.remove();
    }
  }

  // Optional source footnote in the picture ([video] fussnoten_im_bild = true): while a sentence runs, the footnotes
  // of its facts are shown small at the bottom left. On the website the clickable overlay does this job.
  let fussnote = null;
  function fussnoteText(i) {
    const texte = ((V.satz_fakten || [])[i] || []).map((f) => (V.fakten[f] || {}).fussnote).filter(Boolean);
    return [...new Set(texte)].join(" · ");
  }
  function fussnoteZeigen(t) {
    if (!fussnote) return;
    let i = -1;
    V.saetze.forEach((satz, n) => { if (satz.start <= t + 0.001) i = n; });
    const text = i >= 0 ? fussnoteText(i) : "";
    if (fussnote.textContent !== (text ? `Quelle: ${text}` : "")) fussnote.textContent = text ? `Quelle: ${text}` : "";
    if (!text) { fussnote.style.opacity = 0; return; }
    const ende = i + 1 < V.saetze.length ? V.saetze[i + 1].start : V.dauer + 1;
    fussnote.style.opacity = Math.min(begrenze((t - V.saetze[i].start) / 0.3), 1 - begrenze((t - (ende - 0.3)) / 0.3));
  }

  // Live mode (schau.py): play the graphic in real time with the chapter's sound, with a small control bar.
  function live() {
    const ton = new Audio(V.live.ton);
    const leiste = document.createElement("div");
    leiste.className = "live-leiste";
    leiste.innerHTML = '<button type="button">▶</button><input type="range" min="0" step="0.01"><span></span>';
    document.body.append(leiste);
    const [knopf, regler, zeit] = leiste.children;
    regler.max = V.dauer;
    knopf.onclick = () => (ton.paused ? ton.play() : ton.pause());
    regler.oninput = () => { ton.currentTime = Number(regler.value); };
    document.addEventListener("keydown", (e) => { if (e.key === " ") { e.preventDefault(); knopf.onclick(); } });
    const schleife = () => {
      const t = ton.currentTime;
      window.zeige(t);
      regler.value = t;
      knopf.textContent = ton.paused ? "▶" : "❚❚";
      zeit.textContent = `${t.toFixed(1)} / ${V.dauer.toFixed(1)} s · ${(V.saetze.find((s) => s.start <= t && t <= s.ende + 0.35) || {}).text || ""}`;
      requestAnimationFrame(schleife);
    };
    ton.play().catch(() => {});
    requestAnimationFrame(schleife);
  }

  window.B = B;
  window.addEventListener("DOMContentLoaded", () => {
    skaliere();
    schalterAnwenden();
    for (const el of document.querySelectorAll("[data-szene]")) {
      if (B.szene(el.dataset.szene).fehlt) throw new Error(`Szene ${el.dataset.szene} hat keinen Satz in kapitel.toml`);
    }
    if (V.fussnoten_im_bild) {
      fussnote = document.createElement("div");
      fussnote.className = "fussnote";
      document.getElementById("buehne").appendChild(fussnote);
    }
    einblender = [...document.querySelectorAll("[data-ein]")].map((el) => ({ el, start: einblendzeit(el) }));
    if (V.live) live();
  });
  window.addEventListener("resize", skaliere);
  window.zeige = function (t) {
    szenenSichtbarkeit(t);
    for (const { el, start } of einblender) B.rein(el, t, start);
    fussnoteZeigen(t);
    if (typeof window.zeichne === "function") return window.zeichne(t);
  };
})();
