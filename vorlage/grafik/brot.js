// Zeichenhelfer des Beispielprojekts (Brot). Wie alles in den Grafiken nur von den Argumenten abhängig.
(function () {
  "use strict";
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  // mix two colours #rrggbb, x = 0..1
  B.mische = (a, b, x) => {
    const [p, q] = [hex(a), hex(b)];
    return `rgb(${p.map((v, i) => Math.round(v + (q[i] - v) * B.begrenze(x))).join(",")})`;
  };

  // A loaf as SVG into the given <svg>. Returns braeune(x): 0 = raw dough, 1 = baked crust.
  B.laib = function (svg, id) {
    svg.setAttribute("viewBox", "0 0 600 380");
    svg.innerHTML = `
      <defs>
        <radialGradient id="${id}-g" cx="42%" cy="30%" r="75%"><stop offset="0"/><stop offset="1"/></radialGradient>
      </defs>
      <ellipse cx="300" cy="338" rx="262" ry="24" fill="rgba(0,0,0,0.35)"/>
      <path d="M52 322 C 30 170, 150 62, 300 62 C 450 62, 570 170, 548 322 Q 300 352 52 322 Z" fill="url(#${id}-g)"/>
      <g fill="none" stroke-width="14" stroke-linecap="round">
        <path d="M200 112 q 46 70 4 170"/><path d="M300 96 q 46 80 4 196"/><path d="M400 112 q 46 70 4 170"/>
      </g>`;
    const stopps = svg.querySelectorAll("stop");
    const schnitte = svg.querySelector("g");
    return function braeune(x) {
      stopps[0].setAttribute("stop-color", B.mische("#f1e0bb", "#d98c45", x));
      stopps[1].setAttribute("stop-color", B.mische("#d9bd86", "#6e3812", x));
      schnitte.setAttribute("stroke", B.mische("#e6cf9f", "#f2c98a", x));
      schnitte.setAttribute("opacity", 0.35 + 0.65 * B.begrenze(x));
    };
  };
})();
