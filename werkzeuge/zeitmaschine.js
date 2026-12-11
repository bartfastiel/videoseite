// Virtual time for recording web pages frame by frame (werkzeuge/ui_aufnahme.py). Runs before every script of the
// page and replaces Date, performance.now, setTimeout/setInterval, requestAnimationFrame, requestIdleCallback,
// Math.random and crypto.getRandomValues (fixed seed). The recorder calls __zeit.advance(ms) once per frame: the
// clock moves on, due timers run in order, then the animation-frame callbacks. CSS animations, transitions,
// element.animate() and view transitions are paused and set to the virtual time. Same page, same frames – on any
// machine, at any load.
(() => {
  const RealDate = Date, realRaf = requestAnimationFrame.bind(window);
  const BASE = window.__ZEIT_BASIS || RealDate.UTC(2026, 0, 1, 9, 0, 0);
  let now = 0, nextId = 1;
  const timers = new Map(), rafs = new Map();
  function VDate(...a) {
    if (!new.target) return new RealDate(BASE + now).toString();
    return a.length ? new RealDate(...a) : new RealDate(BASE + now);
  }
  VDate.prototype = RealDate.prototype;
  VDate.now = () => BASE + now; VDate.parse = RealDate.parse; VDate.UTC = RealDate.UTC;
  window.Date = VDate;
  performance.now = () => now;
  let seed = 0x5eed1234;
  Math.random = () => { seed = (seed + 0x6d2b79f5) | 0; let x = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x; return ((x ^ (x >>> 14)) >>> 0) / 4294967296; };
  const origRandomValues = crypto.getRandomValues.bind(crypto);
  crypto.getRandomValues = (array) => { const bytes = new Uint8Array(array.buffer, array.byteOffset, array.byteLength);
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256); return array; };
  const plan = (fn, ms, args, every) => { const id = nextId++;
    timers.set(id, { id, at: now + Math.max(0, Number(ms) || 0), fn: typeof fn === "function" ? fn : new Function(String(fn)), args, every }); return id; };
  window.setTimeout = (fn, ms, ...args) => plan(fn, ms, args, 0);
  window.setInterval = (fn, ms, ...args) => plan(fn, ms, args, Math.max(4, Number(ms) || 0));
  window.clearTimeout = window.clearInterval = (id) => { timers.delete(id); };
  window.requestAnimationFrame = (fn) => { const id = nextId++; rafs.set(id, fn); return id; };
  window.cancelAnimationFrame = (id) => { rafs.delete(id); };
  window.requestIdleCallback = (fn) => plan(() => fn({ didTimeout: false, timeRemaining: () => 10 }), 1, [], 0);
  window.cancelIdleCallback = window.clearTimeout;
  // A real macrotask: lets microtasks, promise chains and browser events settle.
  const channel = new MessageChannel(); let waiting = [];
  channel.port1.onmessage = () => { const w = waiting; waiting = []; w.forEach((f) => f()); };
  const macrotask = () => new Promise((ok) => { waiting.push(ok); channel.port2.postMessage(0); });
  const errors = [];
  const run = (fn, args) => { try { fn(...args); } catch (e) { errors.push(String(e && e.stack || e)); } };
  const seen = new WeakMap();
  function syncAnimations() {
    for (const animation of document.getAnimations()) {
      if (!seen.has(animation)) seen.set(animation, now);
      const timing = animation.effect && animation.effect.getComputedTiming();
      if (!timing) continue;
      const local = (now - seen.get(animation)) * (animation.playbackRate || 1);
      if (Number.isFinite(timing.endTime) && local >= timing.endTime) { if (animation.playState !== "finished") animation.finish(); continue; }
      animation.pause();
      animation.currentTime = local;
    }
  }
  window.__zeit = {
    get now() { return now; },
    errors,
    async advance(target) {
      for (;;) {
        let next = null;
        for (const t of timers.values()) if (t.at <= target && (!next || t.at < next.at || (t.at === next.at && t.id < next.id))) next = t;
        if (!next) break;
        now = Math.max(now, next.at);
        if (next.every) next.at += next.every; else timers.delete(next.id);
        run(next.fn, next.args);
        await macrotask();
      }
      now = target;
      const due = [...rafs.values()]; rafs.clear();
      for (const fn of due) run(fn, [now]);
      await macrotask();
      await new Promise((ok) => realRaf(() => ok()));
      syncAnimations();
      await macrotask();
      return errors.length;
    },
  };
})();
