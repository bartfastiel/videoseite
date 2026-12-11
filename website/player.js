// Video player with chapter navigation, own controls, subtitles (WebVTT, rendered in an overlay so they look the same
// everywhere and stay visible in full screen), clickable source and documentation links timed to the narration
// (overlay inside the player, so they work in full screen as well), automatic quality and a small, cookie-free
// playback beacon. Data: daten.json from werkzeuge/baue_website.py.
"use strict";
(() => {
  const T = window.T, L = window.SPRACHE;
  const $ = (id) => document.getElementById(id);
  const player = $("player"), video = $("video"), leiste = $("zeitleiste");
  const TICK = 15000, VERSTECKEN = 2600, SPRUNG = 5;

  let daten = null, fassung = null, autoFassung = true;
  let kapIndex = -1, abIndex = -1, kapElemente = [], einblendungSchluessel = "";
  let utAn = false, utSprache = L, utCues = {}, utText = "";
  let tickTimer = 0, versteckTimer = 0, rahmen = 0, gestartet = false, ueberSteuerung = false;

  // ---------- helpers ----------
  const zeit = (s) => {
    s = Math.max(0, Math.floor(s || 0));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sek = String(s % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${sek}` : `${m}:${sek}`;
  };
  const nr = (n) => String(n).padStart(2, "0");
  const el = (tag, klasse, text) => {
    const e = document.createElement(tag);
    if (klasse) e.className = klasse;
    if (text != null) e.textContent = text;
    return e;
  };
  const neuerTab = (a, url) => Object.assign(a, { href: url, target: "_blank", rel: "noopener noreferrer" });
  const kapitelBei = (t) => {
    let i = 0;
    while (i + 1 < daten.kapitel.length && daten.kapitel[i + 1].start <= t + 0.05) i++;
    return i;
  };
  const abschnittBei = (k, t) => {
    const ab = daten.kapitel[k].abschnitte;
    let i = 0;
    while (i + 1 < ab.length && ab[i + 1].start <= t + 0.05) i++;
    return i;
  };
  const linkUrl = (link) => (typeof link.url === "string" ? link.url : link.url[L] || link.url.de);
  // German-only documentation in the English interface gets a small note
  const nurDeutsch = (link) => L !== "de" && typeof link.url !== "string" && link.url.en === link.url.de;
  // keep keyboard focus where it was when buttons are clicked with the mouse (so Space keeps meaning play/pause)
  const ohneFokus = (knopf) => knopf.addEventListener("mousedown", (e) => e.preventDefault());

  // ---------- beacon: no cookies, random id per page view, same origin only ----------
  const sitzung = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
  function messen(e, zusatz = "") {
    const t = video.currentTime || 0;
    const k = daten ? kapitelBei(t) + 1 : 0;
    const q = fassung ? fassung.hoehe : 0;
    try {
      fetch(`m?s=${sitzung}&e=${e}&t=${Math.round(t)}&k=${k}&q=${q}&l=${L}${zusatz}`,
        { cache: "no-store", keepalive: true, credentials: "same-origin" }).catch(() => {});
    } catch { /* measuring must never disturb playback */ }
  }
  const linkGeklickt = (link) => messen("link", `&z=${link.id}`);

  // ---------- navigation ----------
  function quellenBlock(k) {
    const quellen = k.quellen.map((q) => {
      const link = daten.links[q.link];
      const li = el("li", "quelle");
      const haupt = neuerTab(el("a", "", link.titel[L] || link.titel.de), link.url);
      haupt.title = link.url;
      haupt.addEventListener("click", () => linkGeklickt(link));
      li.append(haupt);
      (link.weitere || []).forEach((w, i) => {
        const neben = neuerTab(el("a", "neben", `${w.text}${link.weitere.length > 1 ? ` (${i + 1})` : ""}`), w.url);
        neben.title = w.url;
        li.append(neben);
      });
      return { li, abschnitte: q.abschnitte };
    });
    return quellen;
  }

  function navigationBauen() {
    const liste = $("kapitelliste");
    kapElemente = daten.kapitel.map((k, ki) => {
      const li = el("li", "kap");
      const knopf = el("button", "kap-knopf");
      knopf.type = "button";
      knopf.append(el("span", "kap-nr", nr(k.nr)), el("span", "kap-titel", k.titel[L]), el("span", "kap-dauer", zeit(k.ende - k.start)));
      knopf.title = k.titel[L];
      knopf.addEventListener("click", () => springen(k.start, true));
      ohneFokus(knopf);
      const fortschritt = el("div", "kap-fortschritt");
      const balken = el("i");
      fortschritt.append(balken);
      const huelle = el("div", "abschnitte-huelle");
      const ul = el("ol", "abschnitte");
      const abs = k.abschnitte.map((a, ai) => {
        const ali = el("li", "ab");
        const ak = el("button", "ab-knopf", a.kurz[L]);
        ak.type = "button";
        ak.title = a.kurz[L];
        ak.tabIndex = -1;
        ak.addEventListener("click", () => springen(ai === 0 ? k.start : Math.max(k.start, a.start - 0.25), true));
        ohneFokus(ak);
        ali.append(ak);
        ul.append(ali);
        return { li: ali, knopf: ak };
      });
      huelle.append(ul);
      const quellen = quellenBlock(k);
      if (quellen.length) {
        const block = el("div", "quellen");
        const qul = el("ul");
        qul.append(...quellen.map((q) => q.li));
        block.append(el("p", "quellen-titel", T.quellen), qul);
        const platz = el("li", "quellen-platz");
        platz.append(block);
        ul.append(platz);
      }
      li.append(knopf, fortschritt, huelle);
      liste.append(li);
      return { li, knopf, balken, abs, ki, quellen };
    });
    // documentation as additional chapters: opens in a new tab, the video keeps playing
    if (daten.doku.length) {
      $("zusatz").hidden = false;
      for (const d of daten.doku) {
        const li = el("li", "doku");
        const a = neuerTab(el("a", "doku-link"), d.datei[L] || d.datei.de);
        a.append(el("span", "doku-titel", d.titel[L] || d.titel.de));
        if (L !== "de" && d.datei.en === d.datei.de) a.append(el("small", "", T.nurDeutsch));
        a.title = T.neuerTab;
        li.append(a);
        $("dokuliste").append(li);
      }
    }
    // chapter marks on the timeline
    const marken = $("marken");
    for (const k of daten.kapitel.slice(1)) {
      const m = el("i");
      m.style.left = `${(k.start / daten.dauer) * 100}%`;
      marken.append(m);
    }
  }

  function navigationAktualisieren(t) {
    const k = kapitelBei(t), a = abschnittBei(k, t);
    if (k !== kapIndex) {
      kapElemente.forEach((e, i) => {
        e.li.classList.toggle("aktiv", i === k);
        e.li.classList.toggle("gesehen", i < k);
        e.knopf.setAttribute("aria-current", i === k ? "true" : "false");
        e.abs.forEach((x) => {
          x.knopf.tabIndex = i === k ? 0 : -1;
          if (i !== k) { x.li.classList.remove("aktiv", "gesehen"); x.knopf.removeAttribute("aria-current"); }
        });
      });
      const kap = daten.kapitel[k];
      const aktuell = $("aktuell");
      aktuell.replaceChildren(el("b", "", nr(kap.nr)), document.createTextNode(kap.titel[L]));
      aktuell.title = kap.titel[L];
      // keep the active chapter visible in the sidebar (desktop only; on phones the page would jump)
      if (kapIndex !== -1 && matchMedia("(min-width: 901px)").matches) {
        kapElemente[k].li.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
      kapIndex = k;
      abIndex = -1;
    }
    if (a !== abIndex) {
      kapElemente[k].abs.forEach((x, i) => {
        x.li.classList.toggle("aktiv", i === a);
        x.li.classList.toggle("gesehen", i < a);
        x.knopf.setAttribute("aria-current", i === a ? "true" : "false");
      });
      kapElemente[k].quellen.forEach((q) => q.li.classList.toggle("aktuell", q.abschnitte.includes(a)));
      abIndex = a;
    }
    const kap = daten.kapitel[k];
    kapElemente[k].balken.style.transform = `scaleX(${Math.min(1, Math.max(0, (t - kap.start) / (kap.ende - kap.start)))})`;
  }

  // ---------- timed links over the video ----------
  // While a sentence runs (from its start to the next sentence), its sources and documentation links are shown as
  // small clickable labels in the player. They open in a new tab; the video keeps playing, also in full screen.
  function einblendungenAktualisieren(t) {
    const k = kapitelBei(t), a = abschnittBei(k, t), ab = daten.kapitel[k].abschnitte[a];
    const ids = t + 0.05 >= ab.start ? ab.links : [];
    const schluessel = `${k}:${a}:${ids.join(",")}`;
    if (schluessel === einblendungSchluessel) return;
    einblendungSchluessel = schluessel;
    const box = $("einblendungen");
    const alt = [...box.children];
    alt.forEach((x) => { x.classList.add("weg"); setTimeout(() => x.remove(), 260); });
    ids.forEach((id, i) => {
      const link = daten.links[id];
      const a = neuerTab(el("a", `einblendung art-${link.art}`), linkUrl(link));
      a.append(el("span", "art", link.art === "doku" ? T.doku : T.quelle),
        el("span", "titel", link.titel[L] || link.titel.de));
      if (nurDeutsch(link)) a.append(el("small", "", T.nurDeutsch));
      a.append(Object.assign(el("span", "pfeil"), { ariaHidden: "true", textContent: "↗" }));
      a.title = `${link.art === "doku" ? (link.dokument[L] || link.dokument.de) + " – " : ""}${T.neuerTab}`;
      a.style.animationDelay = `${i * 90}ms`;
      a.addEventListener("click", () => { linkGeklickt(link); steuerungZeigen(); });
      box.append(a);
    });
  }

  // ---------- timeline ----------
  function zeitleisteAktualisieren(t) {
    const d = daten.dauer;
    $("gespielt").style.transform = `scaleX(${Math.min(1, t / d)})`;
    $("griff").style.left = `${(Math.min(1, t / d)) * 100}%`;
    let gepuffert = 0;
    for (let i = 0; i < video.buffered.length; i++) {
      if (video.buffered.start(i) <= t + 0.5) gepuffert = Math.max(gepuffert, video.buffered.end(i));
    }
    $("gepuffert").style.transform = `scaleX(${Math.min(1, gepuffert / d)})`;
    $("zeit").textContent = zeit(t);
    leiste.setAttribute("aria-valuenow", String(Math.round(t)));
    leiste.setAttribute("aria-valuetext", `${zeit(t)} – ${daten.kapitel[kapitelBei(t)].titel[L]}`);
  }

  const zeitAus = (x) => {
    const r = leiste.getBoundingClientRect();
    return Math.min(1, Math.max(0, (x - r.left) / r.width)) * daten.dauer;
  };
  function zeitvorschau(x) {
    const r = leiste.getBoundingClientRect();
    const t = zeitAus(x);
    const kap = daten.kapitel[kapitelBei(t)];
    $("zv-zeit").textContent = zeit(t);
    $("zv-titel").textContent = `${nr(kap.nr)} · ${kap.titel[L]}`;
    const box = $("zeitvorschau");
    const halb = box.offsetWidth / 2;
    box.style.left = `${Math.min(r.width - halb, Math.max(halb, x - r.left))}px`;
  }
  let ziehen = false, warSpielend = false;
  leiste.addEventListener("pointermove", (e) => {
    if (!daten) return;
    zeitvorschau(e.clientX);
    if (ziehen) { video.currentTime = zeitAus(e.clientX); aktualisieren(); }
  });
  leiste.addEventListener("pointerdown", (e) => {
    if (!daten || e.button !== 0) return;
    ziehen = true;
    warSpielend = !video.paused;
    leiste.setPointerCapture(e.pointerId);
    leiste.classList.add("ziehen");
    video.pause();
    video.currentTime = zeitAus(e.clientX);
    zeitvorschau(e.clientX);
    aktualisieren();
  });
  const ziehenEnde = () => {
    if (!ziehen) return;
    ziehen = false;
    leiste.classList.remove("ziehen");
    if (warSpielend) video.play();
  };
  leiste.addEventListener("pointerup", ziehenEnde);
  leiste.addEventListener("pointercancel", ziehenEnde);
  leiste.addEventListener("keydown", (e) => {
    if (!daten || !["Home", "End"].includes(e.key)) return;
    e.preventDefault();
    springen(e.key === "Home" ? 0 : daten.dauer - 0.2, false);
  });

  // ---------- subtitles ----------
  function vttLesen(text) {
    const cues = [];
    for (const block of text.replace(/\r/g, "").split(/\n\n+/)) {
      const zeilen = block.split("\n");
      const i = zeilen.findIndex((z) => z.includes("-->"));
      if (i < 0) continue;
      const [a, b] = zeilen[i].split("-->").map((s) => {
        const p = s.trim().split(/\s/)[0].split(":").map(Number);
        return p.length === 3 ? p[0] * 3600 + p[1] * 60 + p[2] : p[0] * 60 + p[1];
      });
      cues.push({ a, b, text: zeilen.slice(i + 1).join("\n") });
    }
    return cues;
  }
  async function untertitelLaden(sprache) {
    if (!utCues[sprache]) {
      utCues[sprache] = [];
      try {
        const antwort = await fetch(daten.untertitel[sprache], { cache: "no-cache" });
        utCues[sprache] = vttLesen(await antwort.text());
      } catch { delete utCues[sprache]; }
    }
    untertitelZeigen(video.currentTime);
  }
  function untertitelZeigen(t) {
    let text = "";
    if (utAn && utCues[utSprache]) {
      const cue = utCues[utSprache].find((c) => c.a <= t && t < c.b);
      if (cue) text = cue.text;
    }
    if (text !== utText) {
      $("untertitel").firstElementChild.textContent = text;
      utText = text;
    }
  }
  function untertitelSetzen(an, sprache) {
    utAn = an;
    if (sprache) utSprache = sprache;
    $("knopf-ut").setAttribute("aria-pressed", String(utAn));
    document.querySelectorAll("[data-ut-sprache]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.utSprache === utSprache)));
    // native tracks only matter in iOS full screen, where our overlay is not visible
    for (const track of video.textTracks) track.mode = utAn && track.language === utSprache ? "hidden" : "disabled";
    if (utAn) untertitelLaden(utSprache);
    else untertitelZeigen(0);
  }

  // ---------- quality ----------
  function autoWahl() {
    const dpr = window.devicePixelRatio || 1;
    const bildschirm = Math.max(screen.width, screen.height) * dpr;
    const telefon = Math.min(screen.width, screen.height) <= 520;
    let ziel = 1080;
    if (bildschirm >= 3200) ziel = 2160;
    if (telefon || navigator.connection?.saveData) ziel = 720;
    const sortiert = [...daten.fassungen].sort((a, b) => a.hoehe - b.hoehe);
    return sortiert.find((f) => f.hoehe >= ziel) || sortiert[sortiert.length - 1];
  }
  function fassungSetzen(f) {
    if (fassung && f.datei === fassung.datei) { qualitaetMenue(); return; }
    const t = video.currentTime, lief = !video.paused && !video.ended;
    fassung = f;
    if (video.currentSrc) player.classList.add("laedt");
    video.src = f.datei;
    if (t > 0) {
      video.addEventListener("loadedmetadata", () => {
        video.currentTime = t;
        if (lief) video.play().catch(() => {});
      }, { once: true });
    }
    qualitaetMenue();
  }
  const fassungName = (f) => (f.hoehe >= 2160 ? "4K" : `${f.hoehe}p`);
  function qualitaetMenue() {
    $("q-label").textContent = fassungName(fassung);
    const menue = $("q-menue");
    const eintrag = (text, klein, aktiv, wahl) => {
      const li = el("li");
      const b = el("button", "", text);
      b.type = "button";
      b.setAttribute("role", "menuitemradio");
      b.setAttribute("aria-checked", String(aktiv));
      if (klein) b.append(el("small", "", klein));
      b.addEventListener("click", () => { wahl(); menueZu(); });
      ohneFokus(b);
      li.append(b);
      return li;
    };
    const auto = autoWahl();
    menue.replaceChildren(
      eintrag(T.automatisch, fassungName(auto), autoFassung, () => { autoFassung = true; fassungSetzen(autoWahl()); }),
      ...daten.fassungen.map((f) => eintrag(fassungName(f), `${f.breite}×${f.hoehe}`, !autoFassung && f === fassung,
        () => { autoFassung = false; fassungSetzen(f); })),
    );
    $("knopf-q").parentElement.hidden = daten.fassungen.length < 2;
  }
  function menueZu() {
    $("q-menue").hidden = true;
    $("knopf-q").setAttribute("aria-expanded", "false");
  }

  // ---------- playback ----------
  function springen(t, abspielen) {
    video.currentTime = Math.max(0, Math.min(daten.dauer - 0.1, t));
    aktualisieren();
    if (abspielen) video.play().catch(() => {});
    steuerungZeigen();
  }
  const umschalten = () => (video.paused || video.ended ? video.play().catch(() => {}) : video.pause());

  function aktualisieren() {
    if (!daten) return;
    const t = video.currentTime || 0;
    navigationAktualisieren(t);
    zeitleisteAktualisieren(t);
    untertitelZeigen(t);
    einblendungenAktualisieren(t);
    adresseMerken(t);
  }

  // ---------- deep links: the address always carries the current position (#t=83), so it can simply be copied ----------
  let adresseT = -1, adresseBereit = false;
  function adresseMerken(t) {
    const s = Math.floor(t);
    if (!adresseBereit || s === adresseT) return;
    adresseT = s;
    history.replaceState(null, "", s > 0 ? `#t=${s}` : location.pathname + location.search);
  }
  function adresseLesen() {
    const h = location.hash;
    let m = /^#t=(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s?)?$/.exec(h);
    if (m && (m[1] || m[2] || m[3])) return (+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0);
    m = /^#kapitel-(\d+)$/.exec(h);
    if (m && daten.kapitel[Number(m[1]) - 1]) return daten.kapitel[Number(m[1]) - 1].start;
    return null;
  }
  addEventListener("hashchange", () => {
    const t = adresseLesen();
    if (t != null && Math.floor(t) !== adresseT) springen(t, false);
  });

  function schleife() {
    aktualisieren();
    rahmen = video.paused ? 0 : requestAnimationFrame(schleife);
  }

  function steuerungZeigen() {
    player.classList.add("steuerung-sichtbar");
    player.classList.remove("ruhig");
    clearTimeout(versteckTimer);
    if (!video.paused && !ueberSteuerung && $("q-menue").hidden) {
      versteckTimer = setTimeout(() => {
        if (video.paused || !$("q-menue").hidden || ziehen) return;
        player.classList.remove("steuerung-sichtbar");
        player.classList.add("ruhig");
      }, VERSTECKEN);
    }
  }

  video.addEventListener("play", () => {
    gestartet = true;
    player.classList.add("spielt");
    player.classList.remove("wartet", "ende");
    $("knopf-play").setAttribute("aria-label", T.pause);
    $("knopf-play").title = T.pause;
    if (!rahmen) rahmen = requestAnimationFrame(schleife);
    steuerungZeigen();
    if (!ziehen) messen("play");
    clearInterval(tickTimer);
    tickTimer = setInterval(() => { if (!video.paused) messen("tick"); }, TICK);
  });
  video.addEventListener("pause", () => {
    player.classList.remove("spielt");
    $("knopf-play").setAttribute("aria-label", T.abspielen);
    $("knopf-play").title = T.abspielen;
    clearInterval(tickTimer);
    steuerungZeigen();
    aktualisieren();
    if (!ziehen && !video.ended) messen("pause");
  });
  video.addEventListener("ended", () => {
    player.classList.add("ende");
    $("start-label").textContent = T.nochmal;
    messen("ende");
  });
  video.addEventListener("waiting", () => player.classList.add("laedt"));
  for (const e of ["playing", "canplay", "seeked", "loadeddata"]) video.addEventListener(e, () => player.classList.remove("laedt"));
  video.addEventListener("seeked", aktualisieren);
  video.addEventListener("timeupdate", () => { if (video.paused) aktualisieren(); });
  video.addEventListener("progress", () => { if (daten) zeitleisteAktualisieren(video.currentTime); });
  video.addEventListener("volumechange", () => {
    player.classList.toggle("stumm", video.muted || video.volume === 0);
    $("regler-ton").value = video.muted ? 0 : video.volume;
    const label = video.muted || video.volume === 0 ? T.tonAn : T.ton;
    $("knopf-ton").setAttribute("aria-label", label);
    $("knopf-ton").title = label;
  });
  video.addEventListener("error", () => {
    if (!video.error) return;
    player.classList.remove("laedt");
    $("start-info").textContent = T.fehler;
  });
  // close the measured interval when the page goes away while playing
  addEventListener("pagehide", () => { if (gestartet && !video.paused) messen("pause"); });

  // ---------- full screen: the whole player, so subtitles and links stay visible ----------
  const imVollbild = () => document.fullscreenElement === player || document.webkitFullscreenElement === player;
  function vollbild() {
    if (imVollbild()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    else if (player.requestFullscreen) player.requestFullscreen().catch(() => {});
    else if (player.webkitRequestFullscreen) player.webkitRequestFullscreen();
    else if (video.webkitEnterFullscreen) video.webkitEnterFullscreen(); // iPhone: only the video element can go full screen
  }
  const vollbildGeaendert = () => {
    const an = imVollbild();
    player.classList.toggle("vollbild", an);
    $("knopf-vollbild").setAttribute("aria-label", an ? T.vollbildEnde : T.vollbild);
    $("knopf-vollbild").title = an ? T.vollbildEnde : T.vollbild;
  };
  // iPhone full screen shows only native tracks: switch the chosen one to "showing" while it lasts
  const nativeSpur = (modus) => {
    for (const track of video.textTracks) track.mode = utAn && track.language === utSprache ? modus : "disabled";
  };
  video.addEventListener("webkitbeginfullscreen", () => nativeSpur("showing"));
  video.addEventListener("webkitendfullscreen", () => nativeSpur("hidden"));
  document.addEventListener("fullscreenchange", vollbildGeaendert);
  document.addEventListener("webkitfullscreenchange", vollbildGeaendert);

  // ---------- pointer and keyboard ----------
  let letzterZeiger = "mouse";
  player.addEventListener("pointerdown", (e) => { letzterZeiger = e.pointerType; }, true);
  player.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse") steuerungZeigen(); });
  $("steuerung").addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse") ueberSteuerung = true; });
  $("steuerung").addEventListener("pointerleave", () => { ueberSteuerung = false; });
  player.addEventListener("pointerleave", () => {
    if (!video.paused && $("q-menue").hidden) { clearTimeout(versteckTimer); versteckTimer = setTimeout(() => { if (!video.paused) player.classList.remove("steuerung-sichtbar"); }, 600); }
  });
  video.addEventListener("click", () => {
    // touch: first tap shows the controls, the next one toggles playback
    if (letzterZeiger !== "mouse" && !player.classList.contains("steuerung-sichtbar")) { steuerungZeigen(); return; }
    umschalten();
    steuerungZeigen();
  });
  video.addEventListener("dblclick", vollbild);
  $("start").addEventListener("click", () => { video.play().catch(() => {}); });
  $("knopf-play").addEventListener("click", umschalten);
  $("knopf-ton").addEventListener("click", () => {
    if (video.muted || video.volume === 0) { video.muted = false; if (video.volume === 0) video.volume = 0.6; } else video.muted = true;
  });
  $("regler-ton").addEventListener("input", (e) => { video.volume = Number(e.target.value); video.muted = video.volume === 0; });
  $("knopf-ut").addEventListener("click", () => untertitelSetzen(!utAn));
  document.querySelectorAll("[data-ut-sprache]").forEach((b) => b.addEventListener("click", () => untertitelSetzen(true, b.dataset.utSprache)));
  $("knopf-vollbild").addEventListener("click", vollbild);
  $("knopf-q").addEventListener("click", () => {
    const zu = !$("q-menue").hidden;
    if (zu) { menueZu(); return; }
    qualitaetMenue();
    $("q-menue").hidden = false;
    $("knopf-q").setAttribute("aria-expanded", "true");
    clearTimeout(versteckTimer);
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".qualitaet")) menueZu(); });
  player.querySelectorAll("button").forEach(ohneFokus);

  document.addEventListener("keydown", (e) => {
    if (!daten || e.ctrlKey || e.altKey || e.metaKey) return;
    const ziel = e.target;
    const eingabe = ziel.matches?.("input, textarea, select");
    const knopf = ziel.matches?.("button, a");
    switch (e.key) {
      case " ":
      case "k":
      case "K":
        if (knopf && e.key === " ") return; // keyboard users activate the focused button
        e.preventDefault();
        umschalten();
        break;
      case "ArrowLeft":
      case "ArrowRight":
        if (eingabe) return;
        e.preventDefault();
        springen(video.currentTime + (e.key === "ArrowLeft" ? -SPRUNG : SPRUNG), false);
        break;
      case "f":
      case "F":
        if (eingabe) return;
        vollbild();
        break;
      case "c":
      case "C":
        if (eingabe) return;
        untertitelSetzen(!utAn);
        steuerungZeigen();
        break;
      case "m":
      case "M":
        if (eingabe) return;
        video.muted = !video.muted;
        break;
      case "Escape":
        menueZu();
        break;
      default:
        return;
    }
  });

  // ---------- privacy notice ----------
  const hinweis = $("hinweis");
  let gelesen = false;
  try { gelesen = localStorage.getItem("videoseite-hinweis") === "1"; } catch { /* storage blocked: just show it */ }
  if (!gelesen) hinweis.hidden = false;
  $("hinweis-ok").addEventListener("click", () => {
    hinweis.hidden = true;
    try { localStorage.setItem("videoseite-hinweis", "1"); } catch { /* ignore */ }
  });

  // ---------- start ----------
  async function start() {
    try {
      daten = await (await fetch("daten.json", { cache: "no-cache" })).json();
    } catch {
      $("start-info").textContent = T.fehler;
      return;
    }
    navigationBauen();
    video.poster = daten.poster;
    for (const [sprache, datei] of Object.entries(daten.untertitel)) {
      const track = document.createElement("track");
      Object.assign(track, { kind: "subtitles", srclang: sprache, src: datei, label: sprache === "de" ? "Deutsch" : "English" });
      video.append(track);
    }
    $("start-info").textContent = `${Math.max(1, Math.round(daten.dauer / 60))} ${T.minuten} · ${T.tonSprache}`;
    leiste.setAttribute("aria-valuemax", String(Math.round(daten.dauer)));
    $("zeit-gesamt").textContent = zeit(daten.dauer);
    fassungSetzen(autoWahl());
    // subtitles in the interface language, switched on when the audio is in another language
    untertitelSetzen(L !== daten.ton && !!daten.untertitel[L], daten.untertitel[L] ? L : daten.ton);
    const ziel = adresseLesen();
    if (ziel != null) {
      video.currentTime = Math.min(ziel, daten.dauer - 0.5);
      if (ziel > 0) $("start-label").textContent = `${T.abspielenAb} ${zeit(ziel)}`;
    }
    adresseBereit = true;
    adresseT = Math.floor(ziel ?? 0);
    aktualisieren();
    messen("open");
  }
  start();
})();
