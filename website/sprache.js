// Interface language follows the browser: German for de*, English for everything else. The audio stays as it is;
// the subtitles default to the interface language (switched on when it differs from the audio).
// Loaded synchronously in <head> after projekt.js, so blocks marked lang="de"/lang="en" never flash in the wrong language.
(function () {
  "use strict";
  var lang = /^de\b/i.test(navigator.language || "") ? "de" : "en";
  var P = window.PROJEKT || { titel: { de: "", en: "" }, marke: { de: "", en: "" }, ueber: {}, ton: { de: "Deutsch", en: "German" } };
  var TEXTE = {
    de: {
      kapitel: "Kapitel",
      zusatz: "Dokumentation",
      quellen: "Quellen",
      alleQuellen: "Alle Quellen",
      impressum: "Impressum",
      datenschutz: "Datenschutz",
      zurueck: "Zurück zum Video",
      abspielen: "Abspielen",
      pause: "Pause",
      starten: "Video abspielen",
      abspielenAb: "Abspielen ab",
      nochmal: "Noch einmal ansehen",
      minuten: "Min.",
      ton: "Ton aus",
      tonAn: "Ton an",
      lautstaerke: "Lautstärke",
      untertitel: "Untertitel",
      untertitelSprache: "Sprache der Untertitel",
      qualitaet: "Qualität",
      automatisch: "Automatisch",
      vollbild: "Vollbild",
      vollbildEnde: "Vollbild beenden",
      zeitleiste: "Zeitleiste",
      tonSprache: "Ton: " + P.ton.de,
      quelle: "Quelle",
      doku: "Doku",
      neuerTab: "öffnet in neuem Tab, das Video läuft weiter",
      nurDeutsch: "auf Deutsch",
      links: "Quellen und Dokumentation zur aktuellen Stelle",
      hinweis: "Diese Seite setzt keine Cookies. Um zu sehen, ob und wie weit das Video angesehen wird, erfasst sie Wiedergabedaten zu Ihrem Zugang.",
      hinweisLink: "Mehr dazu",
      verstanden: "Verstanden",
      tasten: "Tastatur: Leertaste Wiedergabe · ←/→ 5 s · F Vollbild · C Untertitel",
      fehler: "Das Video ließ sich nicht laden. Bitte die Seite neu laden."
    },
    en: {
      kapitel: "Chapters",
      zusatz: "Documentation",
      quellen: "Sources",
      alleQuellen: "All sources",
      impressum: "Imprint",
      datenschutz: "Privacy",
      zurueck: "Back to the video",
      abspielen: "Play",
      pause: "Pause",
      starten: "Play video",
      abspielenAb: "Play from",
      nochmal: "Watch again",
      minuten: "min",
      ton: "Mute",
      tonAn: "Unmute",
      lautstaerke: "Volume",
      untertitel: "Subtitles",
      untertitelSprache: "Subtitle language",
      qualitaet: "Quality",
      automatisch: "Auto",
      vollbild: "Full screen",
      vollbildEnde: "Exit full screen",
      zeitleiste: "Timeline",
      tonSprache: "Audio: " + P.ton.en,
      quelle: "Source",
      doku: "Docs",
      neuerTab: "opens in a new tab, the video keeps playing",
      nurDeutsch: "in German",
      links: "Sources and documentation for the current part",
      hinweis: "This site sets no cookies. To see whether and how far the video is watched, it records playback data for your access credentials.",
      hinweisLink: "Learn more",
      verstanden: "Got it",
      tasten: "Keyboard: Space play/pause · ←/→ 5 s · F full screen · C subtitles",
      fehler: "The video could not be loaded. Please reload the page."
    }
  };
  var T = TEXTE[lang];
  T.titel = P.titel[lang] || P.titel.de;
  T.marke = P.marke[lang] || P.marke.de;
  T.ueber = (P.ueber && P.ueber.text) || "";
  var html = document.documentElement;
  if (!html.hasAttribute("data-sprache-fest")) html.lang = lang; // documentation pages keep the language of their text
  html.setAttribute("data-sprache", lang);
  window.SPRACHE = lang;
  window.T = T;
  document.addEventListener("DOMContentLoaded", function () {
    var titel = html.getAttribute("data-titel");
    if (titel) document.title = (T[titel] || document.title) + " · " + T.titel;
    else if (!html.hasAttribute("data-titel-fest")) document.title = T.titel;
    document.querySelectorAll("[data-t]").forEach(function (el) { el.textContent = T[el.getAttribute("data-t")]; });
    document.querySelectorAll("[data-t-label]").forEach(function (el) {
      var text = T[el.getAttribute("data-t-label")];
      el.setAttribute("aria-label", text);
      el.setAttribute("title", text);
    });
    var ueber = document.querySelector("[data-ueber]");
    if (ueber) {
      if (P.ueber && P.ueber.url && P.ueber.text) { ueber.href = P.ueber.url; ueber.textContent = P.ueber.text; }
      else ueber.remove();
    }
  });
})();
