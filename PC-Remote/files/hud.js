// The start-up animation of Master Control: a drawn head-up display. HUD.open() runs behind the lock screen (Unlock can be pressed right away),
// HUD.enter() runs after the fingerprint, or on opening when the app is still unlocked. A tap skips it. Settings > Opening animation turns it off.
window.HUD = (() => {
  const $ = id => document.getElementById(id), TAU = Math.PI * 2, ICE = "143,227,255", RED = "255,75,75";
  const LOGO = new Path2D("M0 100V0H25L52 40 79 0H160V25H104V75H160V100H79V41L52 80 25 41V100Z");
  const seg = (t, a, b) => Math.min(1, Math.max(0, (t - a) / (b - a))), out = x => 1 - (1 - x) ** 3, inn = x => x ** 3;
  const calm = matchMedia("(prefers-reduced-motion:reduce)");
  const get = () => { try { return localStorage.getItem("hud") !== "0"; } catch { return true; } };
  const on = () => get() && !calm.matches;
  let run = 0;

  function canvas(id, host) {
    let c = $(id); if (!c) { c = document.createElement("canvas"); c.id = id; c.setAttribute("aria-hidden", "true"); host.prepend(c); }
    const d = Math.min(devicePixelRatio || 1, 2), w = innerWidth, h = innerHeight;
    c.width = w * d; c.height = h * d; const g = c.getContext("2d"); g.scale(d, d); return {c, g, w, h};
  }
  const middle = () => { const r = $("logo").getBoundingClientRect(); return r.width ? [r.left + r.width / 2, r.top + r.height / 2, r.width] : [innerWidth / 2, innerHeight * .42, Math.min(innerWidth * .44, 176)]; };

  // everything that turns around the logo. t = seconds, k = 0..1 how far it is drawn, spin = extra turning
  function rings(g, x, y, R, t, k, spin, a) {
    const arc = (r, from, len, w, col, al) => { if (len <= 0 || al <= 0) return; g.beginPath(); g.arc(x, y, r, from, from + len); g.lineWidth = w; g.strokeStyle = `rgba(${col},${al * a})`; g.stroke(); };
    const e = out(k), turn = t * .5 + spin;
    const glow = g.createRadialGradient(x, y, R * .1, x, y, R * 1.35); glow.addColorStop(0, `rgba(${ICE},${.16 * e * a})`); glow.addColorStop(1, `rgba(${ICE},0)`); g.fillStyle = glow; g.fillRect(x - R * 1.4, y - R * 1.4, R * 2.8, R * 2.8);
    arc(R, -Math.PI / 2, TAU * e, 1.2, ICE, .75);
    for (let i = 0; i < 72; i++) {                                    // the scale
      const p = seg(k, .15 + i / 72 * .5, .3 + i / 72 * .5); if (!p) continue;
      const q = i / 72 * TAU - turn * .35, big = i % 6 === 0, r1 = R * 1.05, r2 = r1 + (big ? R * .085 : R * .04) * p;
      g.beginPath(); g.moveTo(x + Math.cos(q) * r1, y + Math.sin(q) * r1); g.lineTo(x + Math.cos(q) * r2, y + Math.sin(q) * r2); g.lineWidth = big ? 1.8 : 1; g.strokeStyle = `rgba(${ICE},${(big ? .9 : .45) * a})`; g.stroke();
    }
    const s = out(seg(k, .2, .8));
    for (let i = 0; i < 3; i++) arc(R * .89, turn * 1.3 + i * TAU / 3, TAU / 3 * .62 * s, R * .045, ICE, .55);
    for (let i = 0; i < 2; i++) arc(R * 1.22, -turn * .8 + i * Math.PI, 1.15 * s, 1.4, ICE, .8);
    for (let i = 0; i < 24; i++) arc(R * 1.32, turn * .4 + i * TAU / 24, .11 * out(seg(k, .4, 1)), R * .02, ICE, .3);
    arc(R * 1.22, turn * 2.1, .5 * s, 3, RED, 1);
    for (let i = 0; i < 3; i++) { const q = turn * 2.1 + .62 + i * .06; if (s === 1) { g.beginPath(); g.arc(x + Math.cos(q) * R * 1.22, y + Math.sin(q) * R * 1.22, 1.4, 0, TAU); g.fillStyle = `rgba(${RED},${a})`; g.fill(); } }
  }
  function logo(g, x, y, w, k, a) {                                   // an outline that draws itself, then fills
    const f = seg(k, .55, 1); g.save(); g.translate(x - w / 2, y - w * .3125); g.scale(w / 160, w / 160); g.lineWidth = 1.6;
    g.setLineDash([900]); g.lineDashOffset = 900 * (1 - out(seg(k, 0, .75))); g.strokeStyle = `rgba(${ICE},${a * (1 - f)})`; g.stroke(LOGO);
    g.fillStyle = `rgba(244,244,242,${a * f})`; g.fill(LOGO); g.restore();
  }
  function frame(g, w, h, k, a) {                                     // the corners of the screen, and lines to the middle
    const m = 18, l = 34 * out(k); g.strokeStyle = `rgba(${ICE},${.7 * a})`; g.lineWidth = 1.5; g.beginPath();
    for (const [x, y, i, j] of [[m, m, 1, 1], [w - m, m, -1, 1], [m, h - m, 1, -1], [w - m, h - m, -1, -1]]) { g.moveTo(x + i * l, y); g.lineTo(x, y); g.lineTo(x, y + j * l); }
    g.stroke();
  }
  function words(g, s, x, y, k, size, col, a, align, space) {         // typed letter by letter
    const n = Math.round(s.length * k); if (!n || a <= 0) return;
    g.font = `500 ${size}px ui-monospace,"Roboto Mono",Menlo,monospace`; if ("letterSpacing" in g) g.letterSpacing = (space ?? 2) + "px"; g.textAlign = "left";
    const full = g.measureText(s).width, from = align === "center" ? x - full / 2 : align === "right" ? x - full : x;
    g.fillStyle = `rgba(${col},${a})`; g.fillText(s.slice(0, n) + (k < 1 ? "▌" : ""), from, y);
  }
  function scan(g, w, h, k, a) { if (k <= 0 || k >= 1) return; const y = h * k, s = g.createLinearGradient(0, y - 90, 0, y); s.addColorStop(0, `rgba(${ICE},0)`); s.addColorStop(1, `rgba(${ICE},${.13 * a})`); g.fillStyle = s; g.fillRect(0, y - 90, w, 90); g.fillStyle = `rgba(${ICE},${.6 * a})`; g.fillRect(0, y, w, 1); }

  function play(end, draw, done) {
    const me = ++run; let t0 = null, over = false; const fin = () => { if (!over) { over = true; done(); } };
    const step = now => { if (over) return; if (me !== run) return fin(); t0 ??= now; const t = (now - t0) / 1000; try { draw(Math.min(t, end)); } catch { return fin(); } t < end ? requestAnimationFrame(step) : fin(); };
    requestAnimationFrame(step); setTimeout(fin, end * 1000 + 1500);             // never left hanging, also when the phone stops drawing
    return s => { if (t0 !== null) t0 = Math.min(t0, performance.now() - s * 1000); };
  }

  function open() {
    const G = $("gate"); $("hudbg")?.remove(); if (!on() || G.hidden) return;
    const {c, g, w, h} = canvas("hudbg", G), L = $("logo"); L.style.opacity = 0;
    [...G.querySelectorAll("#gh,#gp,#unlock,#reg")].forEach((e, i) => e.animate([{opacity: 0, transform: "translateY(12px)"}, {opacity: 1, transform: "none"}], {duration: 450, delay: 250 + i * 110, easing: "cubic-bezier(.2,.8,.2,1)", fill: "backwards"}));
    play(2.6, t => {
      const [x, y, lw] = middle(), R = Math.min(lw * .86, w * .36), a = 1 - .72 * inn(seg(t, 1.7, 2.6));
      g.clearRect(0, 0, w, h); rings(g, x, y, R, t, seg(t, 0, 1.5), -2.2 * (1 - out(seg(t, 0, 2.6))), a); logo(g, x, y, lw, seg(t, .2, 1.3), 1); frame(g, w, h, seg(t, .1, .7), a); scan(g, w, h, seg(t, .15, 1.35), 1);
    }, () => { L.style.opacity = ""; if (c.isConnected) { const [x, y, lw] = middle(); g.save(); g.globalCompositeOperation = "destination-out"; g.fillRect(x - lw / 2 - 2, y - lw * .3125 - 2, lw + 4, lw * .625 + 4); g.restore(); } });
  }

  function enter() {
    $("hudbg")?.remove(); $("logo").style.opacity = ""; if (!on()) return;
    $("hud")?.remove(); const at = middle(), {c, g, w, h} = canvas("hud", document.body), [x, y, lw] = at, R = Math.min(lw * .86, w * .36), GO = 1.45;
    const val = id => ($(id)?.textContent || "").trim(), pc = val("pc").toUpperCase().slice(0, 22), low = Math.min(h - 70, y + R * 1.32 + 54);
    try { navigator.vibrate?.([12, 60, 18]); } catch {}
    const later = GO * 1000 - 60, parts = [...document.querySelectorAll("#app>header,.view:not([hidden])>:not([hidden]),#app>nav")];
    const moves = parts.map((e, i) => e.animate([{opacity: 0, transform: "translateY(26px) scale(.94)", boxShadow: `0 0 0 1px rgba(${ICE},.9),0 0 28px rgba(${ICE},.35)`}, {opacity: 1, transform: "none", boxShadow: `0 0 0 1px rgba(${ICE},.5),0 0 18px rgba(${ICE},.18)`, offset: .55}, {opacity: 1, transform: "none", boxShadow: `0 0 0 1px rgba(${ICE},0),0 0 0 rgba(${ICE},0)`}], {duration: 760, delay: later + Math.min(i, 9) * 55, easing: "cubic-bezier(.16,1,.3,1)", fill: "backwards"}));
    const skip = play(2.1, t => {
      const go = seg(t, GO, 2), a = 1 - out(go), big = 1 + 2.6 * inn(go), k = .45 + .55 * seg(t, 0, .7);
      c.style.pointerEvents = go > .25 ? "none" : "";
      g.clearRect(0, 0, w, h); g.fillStyle = `rgba(0,0,0,${1 - out(seg(t, GO, GO + .4))})`; g.fillRect(0, 0, w, h);
      rings(g, x, y, R * big, t, k, 5.5 * inn(seg(t, 0, 1.6)), a); logo(g, x, y, lw * (1 + go * .5), 1, a); frame(g, w, h, seg(t, 0, .4), a);
      const flash = seg(t, .12, .6); if (flash > 0 && flash < 1) { g.beginPath(); g.arc(x, y, R * (1 + flash * 1.6), 0, TAU); g.lineWidth = 2; g.strokeStyle = `rgba(${ICE},${1 - flash})`; g.stroke(); }
      words(g, "ACCESS GRANTED", w / 2, low, seg(t, .2, .65), Math.min(17, w / 24), "244,244,242", a, "center", 4);
      if (pc) words(g, pc, w / 2, low + 24, seg(t, .5, .9), 11, ICE, .85 * a, "center");
      const cpu = val("cpu"), ram = val("ram"), vol = $("vol")?.value;                    // what the PC really says at this moment
      words(g, new Date().toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}), 32, 48, seg(t, .25, .5), 11, ICE, .8 * a, "left"); words(g, val("state").toUpperCase(), w - 32, 48, seg(t, .3, .6), 11, ICE, .8 * a, "right");
      if (cpu) words(g, "CPU " + cpu, 32, h - 40, seg(t, .5, .75), 11, ICE, .8 * a, "left"); if (ram) words(g, "MEM " + ram, w - 32, h - 40, seg(t, .55, .8), 11, ICE, .8 * a, "right"); if (vol && w > 300) words(g, "VOL " + vol, w / 2, h - 40, seg(t, .6, .85), 11, ICE, .8 * a, "center");
      scan(g, w, h, seg(t, .1, .95), a);
    }, () => c.remove());
    c.onclick = () => { skip(GO); moves.forEach(m => m.currentTime = Math.max(m.currentTime || 0, later)); };
  }

  // on opening, not when coming back from a deck page. Android keeps the app in memory: after 10 minutes away it counts as opening again
  const seen = () => { try { const s = sessionStorage.getItem("hud"); sessionStorage.setItem("hud", "1"); return !!s; } catch { return true; } };
  let left = 0; document.addEventListener("visibilitychange", () => { if (document.hidden) left = Date.now(); else if (left && Date.now() - left > 600000 && $("gate").hidden) enter(); });
  return {open() { seen(); open(); }, enter() { seen(); enter(); }, start() { if (!seen()) enter(); }, get, set(v) { try { localStorage.setItem("hud", v ? "1" : "0"); } catch {} if (v) enter(); }};
})();
