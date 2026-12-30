// The start-up animation of Master Control: a drawn head-up display. HUD.open() runs behind the lock screen (Unlock can be pressed right away),
// HUD.enter() runs after the fingerprint, or on opening when the app is still unlocked. A tap skips it. Settings > Opening animation turns it off.
window.HUD = (() => {
  const $ = id => document.getElementById(id), TAU = Math.PI * 2, ICE = "143,227,255", RED = "255,75,75";
  const LOGO = "M0 100V0H25L52 40 79 0H160V25H104V75H160V100H79V41L52 80 25 41V100Z";
  const calm = matchMedia("(prefers-reduced-motion:reduce)");
  const get = () => { try { return localStorage.getItem("hud") !== "0"; } catch { return true; } };
  const on = () => get() && !calm.matches;
  // Every part is drawn once, on a small picture of its own. After that only turning, growing and fading, which the phone's graphics chip does
  // by itself: it stays smooth while the page is still loading.
  const el = (host, css, text) => { const e = document.createElement("div"); e.style.cssText = "position:absolute;" + css; if (text !== undefined) e.textContent = text; host.append(e); return e; };
  const EASE = "cubic-bezier(.2,.8,.2,1)", move = (e, frames, ms, delay = 0, easing = "linear") => e.animate(frames, {duration: ms, delay, easing, fill: "both"});
  const middle = () => { const r = $("logo").getBoundingClientRect(); return r.width ? [r.left + r.width / 2, r.top + r.height / 2, r.width] : [innerWidth / 2, innerHeight * .42, Math.min(innerWidth * .44, 176)]; };
  function layer(id, host, css) { $(id)?.remove(); const e = document.createElement("div"); e.id = id; e.setAttribute("aria-hidden", "true"); e.style.cssText = "overflow:hidden;contain:strict;" + css; host.prepend(e); return e; }

  function rings(host, x, y, R) {                                     // everything that turns around the logo
    const H = Math.ceil(R * 1.4), d = Math.min(devicePixelRatio || 1, 2), all = el(host, `left:${x - H}px;top:${y - H}px;width:${H * 2}px;height:${H * 2}px`);
    const part = (r, paint) => {
      const c = document.createElement("canvas"), n = Math.ceil(r) + 3; c.width = c.height = n * 2 * d; c.style.cssText = `position:absolute;left:${H - n}px;top:${H - n}px;width:${n * 2}px;height:${n * 2}px;will-change:transform,opacity`;
      const g = c.getContext("2d"); g.scale(d, d); g.translate(n, n); paint(g, (r, from, len, w, col, al) => { g.beginPath(); g.arc(0, 0, r, from, from + len); g.lineWidth = w; g.strokeStyle = `rgba(${col},${al})`; g.stroke(); }); all.append(c); return c;
    };
    const glow = el(all, `inset:0;background:radial-gradient(circle,rgba(${ICE},.17),rgba(${ICE},0) 68%);will-change:opacity`);
    const circle = part(R, (g, arc) => arc(R, 0, TAU, 1.2, ICE, .75));
    const scale = part(R * 1.14, g => { for (let i = 0; i < 72; i++) { const q = i / 72 * TAU, big = i % 6 === 0, r1 = R * 1.05, r2 = r1 + R * (big ? .085 : .04); g.beginPath(); g.moveTo(Math.cos(q) * r1, Math.sin(q) * r1); g.lineTo(Math.cos(q) * r2, Math.sin(q) * r2); g.lineWidth = big ? 1.8 : 1; g.strokeStyle = `rgba(${ICE},${big ? .9 : .45})`; g.stroke(); } });
    const three = part(R * .92, (g, arc) => { for (let i = 0; i < 3; i++) arc(R * .89, i * TAU / 3, TAU / 3 * .62, R * .045, ICE, .55); });
    const two = part(R * 1.23, (g, arc) => { for (let i = 0; i < 2; i++) arc(R * 1.22, i * Math.PI, 1.15, 1.4, ICE, .8); });
    const dash = part(R * 1.34, (g, arc) => { for (let i = 0; i < 24; i++) arc(R * 1.32, i * TAU / 24, .11, R * .02, ICE, .3); });
    const red = part(R * 1.24, (g, arc) => { arc(R * 1.22, 0, .5, 3, RED, 1); for (let i = 0; i < 3; i++) { const q = .62 + i * .06; g.beginPath(); g.arc(Math.cos(q) * R * 1.22, Math.sin(q) * R * 1.22, 1.4, 0, TAU); g.fillStyle = `rgb(${RED})`; g.fill(); } });
    return {all, turn(ms, easing) {
      const A = [move(glow, [{opacity: 0}, {opacity: 1}], 600)];
      [[circle, 0, .72], [scale, -70, 1.25], [three, 210, .6], [two, -150, 1.4], [dash, 60, 1.18], [red, 330, 1]].forEach(([c, deg, from], i) => {
        A.push(move(c, [{transform: `rotate(${-deg}deg)`}, {transform: "rotate(0deg)"}], ms, 0, easing));
        A.push(c.animate([{scale: String(from), opacity: 0}, {scale: "1", opacity: 1}], {duration: 650, delay: i * 70, easing: "cubic-bezier(.16,1,.3,1)", fill: "both"}));
      });
      return A;
    }};
  }
  const svg = (host, x, y, w) => { const e = el(host, `left:${x - w / 2}px;top:${y - w * .3125}px;width:${w}px;height:${w * .625}px;will-change:transform,opacity`); e.innerHTML = `<svg viewBox="0 0 160 100" style="width:100%;height:100%;display:block;overflow:visible"><path d="${LOGO}" fill="#f4f4f2"/></svg>`; return e; };
  const corners = host => [["left", "top"], ["right", "top"], ["left", "bottom"], ["right", "bottom"]].map(([a, b]) => el(host, `${a}:18px;${b}:18px;width:34px;height:34px;border:0 solid rgba(${ICE},.7);border-${a}-width:1.5px;border-${b}-width:1.5px;transform-origin:${a} ${b}`));
  const scan = (host, ms, delay) => { const h = innerHeight; return move(el(host, `left:0;right:0;top:-91px;height:90px;border-bottom:1px solid rgba(${ICE},.6);background:linear-gradient(rgba(${ICE},0),rgba(${ICE},.13));will-change:transform`), [{transform: "none"}, {transform: `translateY(${h + 91}px)`}], ms, delay); };

  function open() {
    const G = $("gate"); $("hudbg")?.remove(); if (!on() || G.hidden) return;
    const B = layer("hudbg", G, ""), L = $("logo"), [x, y, lw] = middle(), R = Math.min(lw * .86, innerWidth * .36), r = rings(B, x, y, R);
    [...G.querySelectorAll("#gh,#gp,#unlock,#reg")].forEach((e, i) => e.animate([{opacity: 0, transform: "translateY(12px)"}, {opacity: 1, transform: "none"}], {duration: 450, delay: 250 + i * 110, easing: EASE, fill: "backwards"}));
    L.animate([{opacity: 0, transform: "scale(.8)"}, {opacity: 1, transform: "none"}], {duration: 700, delay: 200, easing: "cubic-bezier(.16,1,.3,1)", fill: "backwards"});
    r.turn(2600, "cubic-bezier(.1,.7,.2,1)"); corners(B).forEach(e => move(e, [{transform: "scale(0)", opacity: 1}, {transform: "none", opacity: 1, offset: .3}, {transform: "none", opacity: .3}], 2500, 100));
    move(r.all, [{opacity: 1}, {opacity: .28}], 900, 1700); scan(B, 1200, 150);
  }

  function enter() {
    const at = middle(); $("hudbg")?.remove(); if (!on()) return;
    const [x, y, lw] = at, w = innerWidth, h = innerHeight, R = Math.min(lw * .86, w * .36), GO = 1400, low = Math.min(h - 70, y + R * 1.32 + 40), A = [];
    const B = layer("hud", document.body, "background:none"), back = el(B, "inset:0;background:#000;will-change:opacity"), val = id => ($(id)?.textContent || "").trim();
    const r = rings(B, x, y, R), L = svg(B, x, y, lw), flash = el(B, `left:${x - R}px;top:${y - R}px;width:${R * 2}px;height:${R * 2}px;border-radius:50%;border:2px solid rgb(${ICE});will-change:transform,opacity`), C = corners(B);
    const words = (css, s, size, col, delay) => { const e = el(B, `font:500 ${size}px ui-monospace,"Roboto Mono",Menlo,monospace;letter-spacing:2px;white-space:nowrap;color:rgba(${col});${css}`, s); A.push(move(e, [{opacity: 0, transform: "translateY(8px)"}, {opacity: 1, transform: "none"}], 260, delay, EASE), e.animate([{opacity: 1}, {opacity: 0}], {duration: 180, delay: GO, fill: "forwards"})); return e; }, MID = "left:0;right:0;text-align:center;", dim = ICE + ",.8";
    const top = words(`${MID}top:${low}px;letter-spacing:4px`, "ACCESS GRANTED", Math.min(17, w / 24), "244,244,242,1", 200);
    words("left:32px;top:36px", new Date().toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}), 11, dim, 250);
    const live = [[words(`${MID}top:${low + 28}px`, "", 11, dim, 450), () => val("pc").toUpperCase().slice(0, 22)], [words("right:32px;top:36px", "", 11, dim, 300), () => val("state").toUpperCase()], [words("left:32px;bottom:36px", "", 11, dim, 500), () => val("cpu") && "CPU " + val("cpu")], [words("right:32px;bottom:36px", "", 11, dim, 550), () => val("ram") && "MEM " + val("ram")], [words(MID + "bottom:36px", "", 11, dim, 600), () => w > 300 && $("vol") ? "VOL " + $("vol").value : ""]];     // what the PC really says at this moment
    const say = () => live.forEach(([e, f]) => { const s = f() || ""; if (e.textContent !== s) e.textContent = s; }); say(); setTimeout(say, 450); setTimeout(say, 900);
    try { navigator.vibrate?.([12, 60, 18]); } catch {}
    A.push(...r.turn(GO, "cubic-bezier(.5,0,.6,1)"), scan(B, 850, 100), move(flash, [{transform: "none", opacity: 0}, {transform: "none", opacity: 1, offset: .01}, {transform: "scale(2.6)", opacity: 0}], 480, 120, "ease-out"));
    C.forEach(e => A.push(move(e, [{transform: "scale(0)"}, {transform: "none"}], 400, 0, EASE), e.animate([{opacity: 1}, {opacity: 0}], {duration: 300, delay: GO, fill: "forwards"})));
    A.push(move(r.all, [{transform: "none", opacity: 1}, {transform: "scale(3)", opacity: 0}], 520, GO, "cubic-bezier(.5,0,.8,.6)"), move(L, [{transform: "none", opacity: 1}, {transform: "scale(1.5)", opacity: 0}], 420, GO, "cubic-bezier(.5,0,.8,.6)"), move(back, [{opacity: 1}, {opacity: 0}], 420, GO, "ease-out"));
    [...document.querySelectorAll("#app>header,.view:not([hidden])>:not([hidden]),#app>nav")].forEach((e, i) => A.push(e.animate([{opacity: 0, transform: "translateY(26px) scale(.95)"}, {opacity: 1, transform: "none"}], {duration: 520, delay: GO - 40 + Math.min(i, 9) * 40, easing: "cubic-bezier(.16,1,.3,1)", fill: "backwards"})));
    let over = false; const done = () => { if (!over) { over = true; B.remove(); } }, off = () => { B.style.pointerEvents = "none"; };
    const T = [setTimeout(off, GO + 120), setTimeout(done, GO + 560)];
    B.onclick = () => { T.forEach(clearTimeout); off(); A.forEach(a => { if ((a.currentTime || 0) < GO) a.currentTime = GO; }); setTimeout(done, 560); };
  }

  // on opening, not when coming back from a deck page. Android keeps the app in memory: after 10 minutes away it counts as opening again
  const seen = () => { try { const s = sessionStorage.getItem("hud"); sessionStorage.setItem("hud", "1"); return !!s; } catch { return true; } };
  let left = 0; document.addEventListener("visibilitychange", () => { if (document.hidden) left = Date.now(); else if (left && Date.now() - left > 600000 && $("gate").hidden) enter(); });
  return {open() { seen(); open(); }, enter() { seen(); enter(); }, start() { if (!seen()) enter(); }, get, set(v) { try { localStorage.setItem("hud", v ? "1" : "0"); } catch {} if (v) enter(); }};
})();
