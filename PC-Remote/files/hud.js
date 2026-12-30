// The opening of Master Control: the logo and two thin rings. HUD.open() runs behind the lock screen (Unlock can be pressed right away), HUD.enter() after
// the fingerprint, or on opening when the app is still unlocked: one second, a tap skips it. Settings > Opening animation turns it off.
window.HUD = (() => {
  const $ = id => document.getElementById(id), TAU = Math.PI * 2, INK = "244,244,242";
  const LOGO = "M0 100V0H25L52 40 79 0H160V25H104V75H160V100H79V41L52 80 25 41V100Z";
  const calm = matchMedia("(prefers-reduced-motion:reduce)");
  const get = () => { try { return localStorage.getItem("hud") !== "0"; } catch { return true; } };
  const on = () => get() && !calm.matches;
  // Two thin rings, each drawn once. After that only turning and fading, which the phone's graphics chip does by itself.
  const EASE = "cubic-bezier(.16,1,.3,1)", move = (e, frames, ms, delay = 0, easing = EASE, more = {}) => e.animate(frames, {duration: ms, delay, easing, fill: "both", ...more});
  const middle = () => { const r = $("logo").getBoundingClientRect(); return r.width ? [r.left + r.width / 2, r.top + r.height / 2, r.width] : [innerWidth / 2, innerHeight * .42, Math.min(innerWidth * .44, 176)]; };
  function layer(id, host) { $(id)?.remove(); const e = document.createElement("div"); e.id = id; e.setAttribute("aria-hidden", "true"); e.style.cssText = "overflow:hidden;contain:strict;background:none"; host.prepend(e); return e; }
  function part(host, x, y, r, paint) {
    const c = document.createElement("canvas"), n = Math.ceil(r) + 4, d = Math.min(devicePixelRatio || 1, 3); c.width = c.height = n * 2 * d;
    c.style.cssText = `position:absolute;left:${x - n}px;top:${y - n}px;width:${n * 2}px;height:${n * 2}px;will-change:transform,opacity`;
    const g = c.getContext("2d"); g.scale(d, d); g.translate(n, n); g.lineCap = "round"; paint(g); host.append(c); return c;
  }
  function rings(host, x, y, R) {
    const scale = part(host, x, y, R * 1.12, g => { for (let i = 0; i < 60; i++) { const q = i / 60 * TAU; g.beginPath(); g.moveTo(Math.cos(q) * R * 1.07, Math.sin(q) * R * 1.07); g.lineTo(Math.cos(q) * R * 1.1, Math.sin(q) * R * 1.1); g.lineWidth = 1; g.strokeStyle = `rgba(${INK},.22)`; g.stroke(); } });
    const tail = part(host, x, y, R, g => {                            // a line that fades out behind a red dot
      g.beginPath(); g.arc(0, 0, R, 0, TAU); g.lineWidth = 1; g.strokeStyle = `rgba(${INK},.1)`; g.stroke();
      for (let i = 0; i < 60; i++) { const q = -TAU / 4 - i / 60 * 1.9; g.beginPath(); g.arc(0, 0, R, q - 1.9 / 60, q); g.lineWidth = 1.6; g.lineCap = "butt"; g.strokeStyle = `rgba(${INK},${.75 * (1 - i / 60) ** 1.6})`; g.stroke(); }
      g.beginPath(); g.arc(0, -R, 2.4, 0, TAU); g.fillStyle = "#ff4b4b"; g.fill(); });
    return [tail, scale];
  }

  let turns = [], fades = [], speed = 0;
  function open() {                                                    // behind the lock screen: calm, and it keeps turning slowly
    const G = $("gate"); $("hudbg")?.remove(); if (!on() || G.hidden) return;
    const B = layer("hudbg", G), [x, y, lw] = middle(), [tail, scale] = rings(B, x, y, Math.min(lw * .84, innerWidth * .36));
    [...G.querySelectorAll("#logo,#gh,#gp,#unlock,#reg")].forEach((e, i) => e.animate([{opacity: 0, transform: "translateY(8px)"}, {opacity: 1, transform: "none"}], {duration: 600, delay: i * 60, easing: EASE, fill: "backwards"}));
    [tail, scale].forEach(e => move(e, [{opacity: 0}, {opacity: 1}], 900, 200));
    fades = []; turns = [tail.animate([{transform: "rotate(0deg)"}, {transform: "rotate(360deg)"}], {duration: 16000, iterations: Infinity}), scale.animate([{transform: "rotate(0deg)"}, {transform: "rotate(-360deg)"}], {duration: 120000, iterations: Infinity})];
  }
  // the finger was read: the ring that is already there speeds up at once, while the PC checks the fingerprint. Nothing new has to be drawn for it
  function touch() {
    if (!$("hudbg")) return; clearTimeout(speed);
    const go = [3, 8, 14], up = i => { turns.forEach(a => a.updatePlaybackRate(go[i])); if (i < 2) speed = setTimeout(up, 110, i + 1); }; up(0);
    fades = [...$("gate").querySelectorAll("#gh,#gp,#unlock,#reg")].map(e => e.animate([{opacity: 1}, {opacity: 0}], {duration: 200, fill: "forwards", easing: "ease-out"}));
  }
  function miss() { clearTimeout(speed); turns.forEach(a => a.updatePlaybackRate(1)); fades.forEach(a => a.cancel()); fades = []; }
  const rise = delay => [...document.querySelectorAll("#app>header,.view:not([hidden])>:not([hidden]),#app>nav")].map((e, i) => e.animate([{opacity: 0, transform: "translateY(12px)"}, {opacity: 1, transform: "none"}], {duration: 460, delay: delay + Math.min(i, 8) * 28, easing: EASE, fill: "backwards"}));
  // the lock screen itself fades away over the app. The app starts its own work when that is over
  function leave(then) {
    const G = $("gate"), B = $("hudbg"); if (!on() || !B) { B?.remove(); G.classList.remove("out"); return void then(); }
    G.classList.add("out"); rise(60); move($("logo"), [{opacity: 1, transform: "none"}, {opacity: 0, transform: "scale(.97)"}], 260, 0, "ease-out", {fill: "forwards"});
    const f = move(G, [{opacity: 1}, {opacity: 0}], 340, 40, "ease-out"); let over = false;
    const done = () => { if (over) return; over = true; clearTimeout(speed); G.classList.remove("out"); B.remove(); fades.forEach(a => a.cancel()); fades = []; f.cancel(); $("logo").getAnimations().forEach(a => a.cancel()); then(); };
    f.onfinish = done; setTimeout(done, 700);
  }

  function enter() {
    const at = middle(); $("hudbg")?.remove(); if (!on()) return;
    const [x, y, lw] = at, GO = 620, END = GO + 380, A = [], B = layer("hud", document.body), back = document.createElement("div"), L = document.createElement("div");
    back.style.cssText = "position:absolute;inset:0;background:#000;will-change:opacity"; B.append(back);
    const [tail, scale] = rings(B, x, y, Math.min(lw * .84, innerWidth * .36));
    L.style.cssText = `position:absolute;left:${x - lw / 2}px;top:${y - lw * .3125}px;width:${lw}px;height:${lw * .625}px;will-change:transform,opacity`; L.innerHTML = `<svg viewBox="0 0 160 100" style="width:100%;height:100%;display:block"><path d="${LOGO}" fill="#f4f4f2"/></svg>`; B.append(L);
    A.push(move(tail, [{transform: "rotate(-300deg)"}, {transform: "rotate(0deg)"}], END, 0, "cubic-bezier(.45,0,.2,1)"), move(scale, [{transform: "rotate(20deg)"}, {transform: "none"}], END));
    [tail, scale].forEach(e => A.push(move(e, [{opacity: 0}, {opacity: 1, offset: .25}, {opacity: 1, offset: .6}, {opacity: 0}], END - 60, 0, "linear")));
    A.push(move(L, [{opacity: 1, transform: "none"}, {opacity: 0, transform: "scale(.97)"}], 240, GO, "ease-out"), move(back, [{opacity: 1}, {opacity: 0}], 340, GO + 40, "ease-out"));
    A.push(...rise(GO + 60));
    let over = false; const done = () => { if (!over) { over = true; B.remove(); } }, off = () => { B.style.pointerEvents = "none"; };
    const T = [setTimeout(off, GO), setTimeout(done, END + 20)];
    B.onclick = () => { T.forEach(clearTimeout); off(); A.forEach(a => { if ((a.currentTime || 0) < GO) a.currentTime = GO; }); setTimeout(done, 400); };
  }

  // on opening, not when coming back from a deck page. Android keeps the app in memory: after 10 minutes away it counts as opening again
  const seen = () => { try { const s = sessionStorage.getItem("hud"); sessionStorage.setItem("hud", "1"); return !!s; } catch { return true; } };
  let left = 0; document.addEventListener("visibilitychange", () => { if (document.hidden) left = Date.now(); else if (left && Date.now() - left > 600000 && $("gate").hidden) enter(); });
  return {open() { seen(); open(); }, touch, miss, leave(then) { seen(); leave(then); }, start() { if (!seen()) enter(); }, get, set(v) { try { localStorage.setItem("hud", v ? "1" : "0"); } catch {} if (v) enter(); }};
})();
