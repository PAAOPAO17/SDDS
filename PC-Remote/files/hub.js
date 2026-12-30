// The core: Master Control's own second screen. Swipe up on the home screen to open it, swipe up again (or Back) to close it.
// A ring you can turn (outside: the song, inside: the volume), and PhoneDeck's buttons in a honeycomb. Uses the page's own S, cfg, press, setVolume...
window.HUB = (() => {
  // line icons: Lucide (ISC licence), lucide.dev
  const IC = {"activity": "<path d=\"M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2\"/>", "audio-lines": "<path d=\"M2 10v3\"/><path d=\"M6 6v11\"/><path d=\"M10 3v18\"/><path d=\"M14 8v7\"/><path d=\"M18 5v13\"/><path d=\"M22 10v3\"/>", "bitcoin": "<path d=\"M10 20v2\"/><path d=\"M10 2v2\"/><path d=\"M14 20v2\"/><path d=\"M14 2v2\"/><path d=\"M6 12h9a4 4 0 0 1 0 8H7a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h7a4 4 0 0 1 0 8\"/>", "check": "<path d=\"M20 6 9 17l-5-5\"/>", "contrast": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 18a6 6 0 0 0 0-12z\"/>", "disc-3": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M6 12c0-1.7.7-3.2 1.8-4.2\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><path d=\"M18 12c0 1.7-.7 3.2-1.8 4.2\"/>", "eye": "<path d=\"M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>", "file-text": "<path d=\"M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z\"/><path d=\"M14 2v5a1 1 0 0 0 1 1h5\"/><path d=\"M10 9H8\"/><path d=\"M16 13H8\"/><path d=\"M16 17H8\"/>", "folder": "<path d=\"M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z\"/>", "folders": "<path d=\"M20 5a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h2.5a1.5 1.5 0 0 1 1.2.6l.6.8a1.5 1.5 0 0 0 1.2.6z\"/><path d=\"M3 8.268a2 2 0 0 0-1 1.738V19a2 2 0 0 0 2 2h11a2 2 0 0 0 1.732-1\"/>", "gamepad-2": "<line x1=\"6\" x2=\"10\" y1=\"11\" y2=\"11\"/><line x1=\"8\" x2=\"8\" y1=\"9\" y2=\"13\"/><line x1=\"15\" x2=\"15.01\" y1=\"12\" y2=\"12\"/><line x1=\"18\" x2=\"18.01\" y1=\"10\" y2=\"10\"/><path d=\"M17.32 5H6.68a4 4 0 0 0-3.978 3.59l-.017.152C2.604 9.416 2 14.456 2 16a3 3 0 0 0 3 3c1 0 1.5-.5 2-1l1.414-1.414A2 2 0 0 1 9.828 16h4.344a2 2 0 0 1 1.414.586L17 18c.5.5 1 1 2 1a3 3 0 0 0 3-3c0-1.545-.604-6.584-.685-7.258q-.01-.075-.017-.151A4 4 0 0 0 17.32 5\"/>", "gauge": "<path d=\"m12 14 4-4\"/><path d=\"M3.34 19a10 10 0 1 1 17.32 0\"/>", "globe": "<circle cx=\"12\" cy=\"12\" r=\"10\"/><path d=\"M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20\"/><path d=\"M2 12h20\"/>", "hand": "<path d=\"M18 11V6a2 2 0 0 0-2-2 2 2 0 0 0-2 2\"/><path d=\"M14 10V4a2 2 0 0 0-2-2 2 2 0 0 0-2 2v2\"/><path d=\"M10 10.5V6a2 2 0 0 0-2-2 2 2 0 0 0-2 2v8\"/><path d=\"M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-5.99-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15\"/>", "heart-pulse": "<path d=\"M2 9.5a5.5 5.5 0 0 1 9.591-3.676.56.56 0 0 0 .818 0A5.49 5.49 0 0 1 22 9.5c0 2.29-1.5 4-3 5.5l-5.492 5.313a2 2 0 0 1-3 .019L5 15c-1.5-1.5-3-3.2-3-5.5\"/><path d=\"M3.22 13H9.5l.5-1 2 4.5 2-7 1.5 3.5h5.27\"/>", "keyboard": "<path d=\"M10 8h.01\"/><path d=\"M12 12h.01\"/><path d=\"M14 8h.01\"/><path d=\"M16 12h.01\"/><path d=\"M18 8h.01\"/><path d=\"M6 8h.01\"/><path d=\"M7 16h10\"/><path d=\"M8 12h.01\"/><rect width=\"20\" height=\"16\" x=\"2\" y=\"4\" rx=\"2\"/>", "lock": "<rect width=\"18\" height=\"11\" x=\"3\" y=\"11\" rx=\"2\" ry=\"2\"/><path d=\"M7 11V7a5 5 0 0 1 10 0v4\"/>", "mic": "<path d=\"M12 19v3\"/><path d=\"M19 10v2a7 7 0 0 1-14 0v-2\"/><rect x=\"9\" y=\"2\" width=\"6\" height=\"13\" rx=\"3\"/>", "monitor": "<rect width=\"20\" height=\"14\" x=\"2\" y=\"3\" rx=\"2\"/><line x1=\"8\" x2=\"16\" y1=\"21\" y2=\"21\"/><line x1=\"12\" x2=\"12\" y1=\"17\" y2=\"21\"/>", "music": "<path d=\"M21 16V3a1 1 0 0 0-1.28-.96l-10 2.917a1 1 0 0 0-.72.96V19\"/><circle cx=\"18\" cy=\"16\" r=\"3\"/><circle cx=\"6\" cy=\"19\" r=\"3\"/>", "pause": "<rect x=\"14\" y=\"3\" width=\"5\" height=\"18\" rx=\"1\"/><rect x=\"5\" y=\"3\" width=\"5\" height=\"18\" rx=\"1\"/>", "play": "<path d=\"M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z\"/>", "power": "<path d=\"M12 2v10\"/><path d=\"M18.4 6.6a9 9 0 1 1-12.77.04\"/>", "rotate-cw": "<path d=\"M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8\"/><path d=\"M21 3v5h-5\"/>", "satellite-dish": "<path d=\"M18 12a6 6 0 0 0-6-6\"/><path d=\"M2.824 10.459a8 8 0 0 0 10.717 10.717c.558-.276.623-1.012.183-1.452l-9.448-9.448c-.44-.44-1.176-.375-1.452.183\"/><path d=\"M22 12A10 10 0 0 0 12 2\"/><path d=\"m9 15 4-4\"/>", "scan": "<path d=\"M3 7V5a2 2 0 0 1 2-2h2\"/><path d=\"M17 3h2a2 2 0 0 1 2 2v2\"/><path d=\"M21 17v2a2 2 0 0 1-2 2h-2\"/><path d=\"M7 21H5a2 2 0 0 1-2-2v-2\"/>", "shield-check": "<path d=\"M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z\"/><path d=\"m9 12 2 2 4-4\"/>", "skip-back": "<path d=\"M17.971 4.285A2 2 0 0 1 21 6v12a2 2 0 0 1-3.029 1.715l-9.997-5.998a2 2 0 0 1-.003-3.432z\"/><path d=\"M3 20V4\"/>", "skip-forward": "<path d=\"M21 4v16\"/><path d=\"M6.029 4.285A2 2 0 0 0 3 6v12a2 2 0 0 0 3.029 1.715l9.997-5.998a2 2 0 0 0 .003-3.432z\"/>", "speaker": "<rect width=\"16\" height=\"20\" x=\"4\" y=\"2\" rx=\"2\"/><path d=\"M12 6h.01\"/><circle cx=\"12\" cy=\"14\" r=\"4\"/><path d=\"M12 14h.01\"/>", "square-play": "<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"M9 9.003a1 1 0 0 1 1.517-.859l4.997 2.997a1 1 0 0 1 0 1.718l-4.997 2.997A1 1 0 0 1 9 14.996z\"/>", "sun": "<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2v2\"/><path d=\"M12 20v2\"/><path d=\"m4.93 4.93 1.41 1.41\"/><path d=\"m17.66 17.66 1.41 1.41\"/><path d=\"M2 12h2\"/><path d=\"M20 12h2\"/><path d=\"m6.34 17.66-1.41 1.41\"/><path d=\"m19.07 4.93-1.41 1.41\"/>", "tv": "<path d=\"m17 2-5 5-5-5\"/><rect width=\"20\" height=\"15\" x=\"2\" y=\"7\" rx=\"2\"/>", "volume-2": "<path d=\"M11 4.702a.705.705 0 0 0-1.203-.498L6.413 7.587A1.4 1.4 0 0 1 5.416 8H3a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2.416a1.4 1.4 0 0 1 .997.413l3.383 3.384A.705.705 0 0 0 11 19.298z\"/><path d=\"M16 9a5 5 0 0 1 0 6\"/><path d=\"M19.364 18.364a9 9 0 0 0 0-12.728\"/>", "webcam": "<circle cx=\"12\" cy=\"10\" r=\"8\"/><circle cx=\"12\" cy=\"10\" r=\"3\"/><path d=\"M7 22h10\"/><path d=\"M12 22v-4\"/>"};
  const MAP = {"tv": ["Apps", "tv"], "music": ["Apps", "music"], "chrome": ["Apps", "globe"], "yt": ["Apps", "square-play"], "notepad": ["Apps", "gamepad-2"], "vault": ["PC", "folders"], "files": ["PC", "folder"], "play": ["Controls", "play"], "shot": ["Controls", "scan"], "lock": ["Controls", "lock"], "phoneaudio": ["Controls", "speaker"], "pkg-voicemod": ["Apps", "mic"], "pkg-monitor": ["PC", "monitor"], "pkg-diag": ["PC", "activity"], "pkg-crypto": ["Apps", "bitcoin"], "pkg-uimode": ["Controls", "contrast"], "pkg-audiodev": ["Controls", "satellite-dish"], "pkg-health": ["PC", "heart-pulse"], "pkg-guard": ["PC", "shield-check"], "pkg-fps": ["PC", "gauge"], "pkg-restartpc": ["Controls", "rotate-cw"], "pkg-shutdownpc": ["Controls", "power"], "pkg-wakescreen": ["Controls", "sun"], "pkg-rgbsync": ["Controls", "keyboard"], "pkg-lyricdoctor": ["PC", "audio-lines"], "pkg-webcam": ["Hands", "webcam"], "pkg-gesture": ["Hands", "hand"], "pkg-handcontrol": ["Hands", "eye"], "page-music-cinematic-fast": ["Apps", "disc-3"]};
  const WORDS = [["steam", "gamepad-2"], ["youtube", "square-play"], ["brave|chrome|edge|browser|firefox", "globe"], ["notepad|word|docs", "file-text"], ["spotify", "music"], ["netflix", "tv"], ["game", "gamepad-2"], ["camera", "webcam"]];
  const ICE = "143,227,255", RED = "255,75,75", TAU = Math.PI * 2, HOME = document.getElementById("app");
  const ico = k => `<svg class="i" viewBox="0 0 24 24">${IC[k]}</svg>`, clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const calm = matchMedia("(prefers-reduced-motion:reduce)");
  const css = document.createElement("style"); css.textContent = `
#hub{position:fixed;inset:0;z-index:15;background:radial-gradient(circle,#1b1b1b 1px,transparent 1.4px) 50% 0/18px 18px #000;display:grid;grid-template:40px auto auto minmax(0,1fr)/minmax(0,1fr);padding:calc(var(--top) + 10px) 0 calc(var(--bot) + 14px);will-change:transform;touch-action:none}
#hub .ht{display:flex;justify-content:space-between;align-items:center;padding:0 24px;font:500 12px ui-monospace,"Roboto Mono",Menlo,monospace;letter-spacing:.14em;color:rgb(${ICE});text-transform:uppercase}#hub .ht span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;padding-right:12px}
#hcore{position:relative;width:min(100vw - 28px,var(--core,41vh),470px);aspect-ratio:1;margin:0 auto;touch-action:none}#hcore canvas{position:absolute;inset:0;width:100%;height:100%}
#hmid{position:absolute;inset:27%;border-radius:50%}
#hsong{text-align:center;padding:4px 28px 0;min-width:0}#hsong b,#hsong span{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#hsong b{font-size:20px;font-weight:600;line-height:1.25}#hsong span{color:var(--muted);font-size:14px;min-height:20px}
#hctl{display:flex;justify-content:center;align-items:center;gap:26px;margin-top:8px}#hctl button{width:52px;height:52px;display:grid;place-items:center;border-radius:50%}#hctl button:active{background:var(--s2)}#hctl #hpp{width:58px;height:58px;background:var(--red);color:#000}#hctl #hpp:active{background:#ff7a7a}#hctl .i{fill:currentColor}
#hdeck{min-height:0;display:flex;flex-direction:column;margin-top:14px}
#htabs{display:flex;justify-content:center;gap:4px;flex:none;overflow-x:auto;scrollbar-width:none;padding:0 12px}#htabs button{height:44px;padding:0 15px;color:var(--muted);font-size:15px;font-weight:500;position:relative;white-space:nowrap}#htabs button[aria-pressed=true]{color:var(--text)}#htabs button[aria-pressed=true]::after{content:"";position:absolute;left:50%;bottom:4px;width:18px;height:3px;margin-left:-9px;border-radius:2px;background:var(--red)}
#hgrid{flex:1;min-height:0;overflow-y:auto;scrollbar-width:none;touch-action:pan-y;padding:8px 0 10px;--w:min(22vw,92px);--g:4px}
.hr{display:flex;justify-content:center;gap:var(--g)}.hr+.hr{margin-top:calc(var(--w) * -.2)}
.hx{width:var(--w);height:calc(var(--w) * 1.1);clip-path:polygon(50% 0,100% 25%,100% 75%,50% 100%,0 75%,0 25%);background:#2c2c2c;position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:5px;font-size:11.5px;font-weight:500;line-height:1.1;flex:none}
.hx::before{content:"";position:absolute;inset:1.2px;clip-path:inherit;background:#101010;transition:background .15s}.hx>*{position:relative}.hx:active,.hx.ok{color:#000;background:rgb(${ICE})}.hx:active::before,.hx.ok::before{background:rgb(${ICE})}.hx.no,.hx.no::before{background:var(--red);color:#000}
.hx .i{width:25px;height:25px;stroke-width:1.5}.hx img{width:27px;height:27px;object-fit:contain;filter:grayscale(1)}.hx em{font-style:normal;font-size:22px;line-height:27px;filter:grayscale(1)}.hx .l{max-width:88%;line-height:1.3;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hx .k{position:absolute;top:13%;width:11px!important;height:11px!important;color:var(--red)}
#hnone{margin:auto;padding:20px 40px;text-align:center;color:var(--muted)}
@media (orientation:landscape){#hub{grid-template:32px auto minmax(0,1fr)/minmax(0,1fr) minmax(0,1.15fr);column-gap:8px}#hub .ht{grid-column:1/-1}#hcore{grid-area:2/1/3/2;width:min(44vw,100vh - 175px)}#hsong{grid-area:3/1/4/2}#hsong span{display:none}#hctl{margin-top:2px}#hctl button{width:44px;height:44px}#hctl #hpp{width:46px;height:46px}#hdeck{grid-area:2/2/4/3;margin-top:0}#hgrid{--w:min(11.5vw,96px)}}`;
  document.head.append(css);
  const el = document.createElement("section"); el.id = "hub"; el.hidden = true; el.setAttribute("aria-label", "Core");
  el.innerHTML = `<div class="ht"><span id="hpc"></span><span id="hck"></span></div><div id="hcore" data-noswipe><canvas></canvas><button id="hmid" aria-label="Open the music player"></button></div>
<div id="hsong"><b id="hti"></b><span id="har"></span><div id="hctl"><button data-h="prev" aria-label="Previous song">${ico("skip-back")}</button><button id="hpp" data-h="toggle" aria-label="Play or pause"></button><button data-h="next" aria-label="Next song">${ico("skip-forward")}</button></div></div>
<div id="hdeck"><div id="htabs"></div><div id="hgrid"></div></div>`;
  document.body.append(el);
  const $ = id => document.getElementById(id), core = $("hcore"), cv = core.firstChild, g = cv.getContext("2d");

  // ---- the song
  let now = {active: false}, pos = 0, got = 0, lvl = 0, lvlTo = 0, art = null, artKey = "", seekAt = 0, on = false, pp = null;
  async function music() {
    if (!on || document.hidden || !S.unlocked) return;
    let s = null; if (S.deck) try { s = await (await fetch("/api/music/now")).json(); } catch {}
    now = s && s.active && s.title ? s : {active: false};
    if (performance.now() - seekAt > 1500 && !(drag && drag.k === "song")) { pos = now.active && now.dur ? now.pos : 0; got = performance.now(); }
    $("hti").textContent = now.active ? now.title : "Nothing playing"; $("har").textContent = now.active ? now.artist || "" : "Play something on your PC";
    if (pp !== !!now.playing) { pp = !!now.playing; $("hpp").innerHTML = ico(pp ? "pause" : "play"); }
    const k = now.active && now.art ? `/api/music/art?k=${encodeURIComponent(now.id)}&v=${encodeURIComponent(now.artv)}` : "";
    if (k !== artKey) { artKey = k; if (!k) art = null; else { const m = new Image(); m.onload = () => { if (artKey === k) art = m; }; m.src = k; } }
  }
  let lb = false; async function level() { if (!on || document.hidden || !now.playing || lb) return; lb = true; try { lvlTo = Math.min(1, ((await (await fetch("/api/music/level")).json()).v || 0) * 3.2); } catch {} lb = false; }
  let load = {cpu: 0, ram: 0}, cpu = 0, ram = 0;
  async function health() { if (!on || document.hidden || !S.deck) return; try { const j = await (await fetch("/api/stats")).json(); if (!j.error) { load = {cpu: j.cpu / 100, ram: j.ram / 100}; head(); } } catch {} }
  const at = () => now.active && now.dur ? clamp((pos + (now.playing ? (performance.now() - got) / 1000 : 0)) / now.dur, 0, 1) : 0;
  const ctl = attempt(async (cmd, value) => { check(await post("/api/music/ctl", {cmd, value}), "The player didn't answer"); setTimeout(music, 350); });
  el.querySelectorAll("[data-h]").forEach(b => b.onclick = () => { buzz(10); ctl(b.dataset.h); });
  $("hmid").onclick = () => { location.href = "/music"; };

  // ---- the ring: turn the outside for the song, the inside for the volume
  const A0 = Math.PI * .75, SPAN = Math.PI * 1.5; let drag = null, vol = 0, spin = 0, boot = 0;
  const point = e => { const b = core.getBoundingClientRect(), x = e.clientX - b.left - b.width / 2, y = e.clientY - b.top - b.height / 2; return [Math.hypot(x, y) / (b.width / 2), (Math.atan2(y, x) + TAU) % TAU]; };
  function turn(e) {
    const a = point(e)[1];
    if (drag.k === "song") { const v = ((a + TAU / 4) % TAU) / TAU; if (drag.v !== undefined && Math.abs(v - drag.v) > .5) return; drag.v = v; pos = v * now.dur; got = performance.now(); }
    else { const v = Math.round(((a - A0 + TAU) % TAU) / SPAN * 100); if (v > 100 || drag.v !== undefined && Math.abs(v - drag.v) > 45) return; if (v !== drag.v) { if (v % 5 === 0) buzz(4); drag.v = v; S.vol = v; S.muted = false; paintVol(); sendVol({level: v}); } }
  }
  core.onpointerdown = e => { const [r] = point(e); drag = r > .82 && r < 1.12 ? now.active && now.dur ? {k: "song"} : null : r > .56 && r <= .82 ? {k: "vol"} : null; if (!drag) return; core.setPointerCapture(e.pointerId); turn(e); };
  core.onpointermove = e => drag && turn(e);
  core.onpointerup = core.onpointercancel = () => { if (drag && drag.k === "song" && drag.v !== undefined) { seekAt = performance.now(); ctl("seek", drag.v * now.dur); } drag = null; };

  function draw(dt) {
    const w = cv.clientWidth, d = Math.min(devicePixelRatio || 1, 2); if (!w) return;
    if (cv.width !== Math.round(w * d)) cv.width = cv.height = Math.round(w * d);
    boot = Math.min(1, boot + dt * 1.4); const e = 1 - (1 - boot) ** 3, R = w / 2 - 5, arc = (r, a, z, lw, col, al) => { if (z <= a) return; g.beginPath(); g.arc(0, 0, r, a, z); g.lineWidth = lw; g.strokeStyle = `rgba(${col},${al})`; g.stroke(); };
    cpu += (load.cpu - cpu) * Math.min(1, dt * 3); ram += (load.ram - ram) * Math.min(1, dt * 3); vol += (S.vol / 100 - vol) * Math.min(1, dt * (drag ? 30 : 8)); lvl += (lvlTo - lvl) * Math.min(1, dt * (lvlTo > lvl ? 20 : 5)); if (!now.playing) lvlTo = 0;
    spin += dt * (.12 + cpu * .9 + lvl * .8);
    g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, w); g.translate(w / 2, w / 2);
    const gl = g.createRadialGradient(0, 0, R * .2, 0, 0, R); gl.addColorStop(0, `rgba(${ICE},${.1 + lvl * .22})`); gl.addColorStop(1, `rgba(${ICE},0)`); g.fillStyle = gl; g.fillRect(-w / 2, -w / 2, w, w);
    const p = at(), N = 90; g.lineCap = "round";                                   // outside: the song
    for (let i = 0; i < N; i++) { const a = i / N * TAU - TAU / 4, lit = now.active && i / N < p, big = i % 15 === 0, r2 = R * .985, r1 = r2 - R * (big ? .075 : .045) * e; g.beginPath(); g.moveTo(Math.cos(a) * r1, Math.sin(a) * r1); g.lineTo(Math.cos(a) * r2, Math.sin(a) * r2); g.lineWidth = lit ? 2.4 : 1.3; g.strokeStyle = lit ? "#f4f4f2" : `rgba(${ICE},${big ? .6 : .26})`; g.stroke(); }
    if (now.active && now.dur) { const a = p * TAU - TAU / 4; g.beginPath(); g.moveTo(Math.cos(a) * R * .88, Math.sin(a) * R * .88); g.lineTo(Math.cos(a) * R, Math.sin(a) * R); g.lineWidth = 4; g.strokeStyle = `rgb(${RED})`; g.stroke(); }
    g.lineCap = "butt"; for (let i = 0; i < 3; i++) arc(R * .855, spin + i * TAU / 3, spin + i * TAU / 3 + .75 * e, 1.4, ICE, .75);
    arc(R * .855, -spin * 1.6, -spin * 1.6 + .3 * e, 2.6, RED, .9);
    const S0 = 40, vr = R * .72;                                                    // inside: the volume
    for (let i = 0; i < S0; i++) { const a = A0 + i / S0 * SPAN, lit = i / S0 < vol * e; arc(vr, a + .012, a + SPAN / S0 - .03, R * .1, lit ? (S.muted ? RED : "244,244,242") : ICE, lit ? 1 : .13); }
    g.fillStyle = `rgba(${ICE},.9)`; g.textAlign = "center"; g.textBaseline = "middle"; g.font = `500 ${Math.max(10, R * .062)}px ui-monospace,"Roboto Mono",Menlo,monospace`; g.fillText(S.muted ? "MUTED" : "VOL " + S.vol, 0, vr * .98);
    const c = R * .56; for (const [v, dir] of [[cpu, 1], [ram, -1]]) for (let i = 0; i < 10; i++) { const q = Math.PI / 2 + dir * (.95 + i * .125); arc(c, q, q + .085, 3, ICE, i / 10 < v ? .95 : .18); }     // left: processor, right: memory
    const m = R * .47;
    if (art) { g.save(); g.beginPath(); g.arc(0, 0, m * (1 + lvl * .035), 0, TAU); g.clip(); const z = m * 2.1, k = Math.min(art.naturalWidth, art.naturalHeight); g.globalAlpha = e; g.drawImage(art, (art.naturalWidth - k) / 2, (art.naturalHeight - k) / 2, k, k, -z / 2, -z / 2, z, z); g.restore(); arc(m * (1 + lvl * .035), 0, TAU, 1.5, ICE, .8); }
    else {                                                                            // the time, in dots
      const t = new Date(), s = String(t.getHours() % 12 || 12) + ":" + String(t.getMinutes()).padStart(2, "0"), rows = Array.from({length: 7}, (_, y) => [...s].map(ch => ch === ":" ? (y === 2 || y === 4 ? "1" : "0") : parseInt(FONT[ch].substr(y * 2, 2), 16).toString(2).padStart(5, "0")).join("0")), q = Math.min(m * 1.62 / rows[0].length, m * .13), ox = -rows[0].length * q / 2 + q / 2, oy = -3 * q - q * 1.2;
      rows.forEach((r, y) => [...r].forEach((b, x) => { if (b === "1") { g.beginPath(); g.arc(ox + x * q, oy + y * q, q * .41 * e, 0, TAU); g.fillStyle = "#f4f4f2"; g.fill(); } }));
      g.fillStyle = "#9b9b97"; g.font = `500 ${R * .075}px system-ui,sans-serif`; g.fillText(t.toLocaleDateString(undefined, {weekday: "short", day: "numeric", month: "short"}), 0, oy + 9.6 * q);
    }
  }
  let last = 0, sliding = false, drawnOnce = false; const loop = n => { if (!on) return; requestAnimationFrame(loop); if (document.hidden || n - last < 30 || (sliding && drawnOnce)) return; drawnOnce = true; draw(Math.min(.1, (n - last) / 1000)); last = n; };

  // ---- PhoneDeck's buttons
  let page = store.get("hubPage", ""), sig = "";
  const group = b => b.group || (["Apps", "Controls", "Main", undefined, ""].includes(b.page) && MAP[b.id] ? MAP[b.id][0] : b.page || "Main");
  const face = b => { const l = (b.label || "").toLowerCase(), w = WORDS.find(x => new RegExp(x[0]).test(l)); return w ? ico(w[1]) : MAP[b.id] ? ico(MAP[b.id][1]) : null; };
  const SHORT = {"Keyboard lights": "Key lights", "Eye + hand control": "Eye + hand", "Phone webcam": "Webcam", "Gesture volume": "Gestures"};
  const name = (b, L) => { const p = (b.label || "").split(" / "); return SHORT[b.label] || (/cinematic/.test(b.id) && "Cinematic") || (p[1] && L.some(o => o !== b && (o.label || "").split(" / ")[0] === p[0]) ? p[1] : p[0]); };      // two called "Music": the second part tells them apart
  function deck(force) { draws(force); fit(); }
  function draws(force) {
    if (!on) return;
    if (S.deck === false || !cfg) { sig = ""; $("htabs").textContent = ""; $("hgrid").innerHTML = `<p id="hnone">${S.deck ? "Loading your buttons…" : "PhoneDeck isn't running. Open it on your PC and your buttons come back by themselves."}</p>`; return; }
    const list = cfg.buttons.filter(visible), want = ["Apps", "PC", "Controls", "Hands"], rank = x => want.includes(x) ? want.indexOf(x) : 9, tabs = [...new Set(list.map(group))].sort((a, b) => rank(a) - rank(b));
    if (!tabs.includes(page)) page = tabs[0]; const s = JSON.stringify([list, page]); if (s === sig && !force) return; sig = s;
    $("htabs").replaceChildren(...tabs.map(t => { const b = document.createElement("button"); b.textContent = t; b.setAttribute("aria-pressed", t === page); b.onclick = () => pick(t); return b; }));
    const L = list.filter(b => group(b) === page), rows = [], n = 4; for (let i = 0, wide = true; i < L.length; wide = !wide) { const k = wide ? n : n - 1; rows.push(L.slice(i, i + k)); i += k; }
    let c = 0; $("hgrid").replaceChildren(...rows.map(r => {
      const row = document.createElement("div"); row.className = "hr";
      row.append(...r.map(b => {
        const x = document.createElement("button"), f = face(b), l = document.createElement("span"); x.className = "hx"; l.className = "l"; l.textContent = name(b, L);
        if (f) x.innerHTML = f; else if (b.img) { const im = new Image(); im.alt = ""; im.src = b.img; x.append(im); } else { const m = document.createElement("em"); m.textContent = b.icon || "●"; x.append(m); }
        x.append(l); if (b.lock) x.insertAdjacentHTML("beforeend", '<svg class="i k"><use href="#i-lock"/></svg>');
        x.onclick = attempt(async () => { const a = b.action || {}; if (a.type === "pc" || a.type === "open" && a.target.startsWith("/x/monitor")) close(); await press(x, b); });
        if (!calm.matches) x.animate([{opacity: 0, transform: "scale(.6)"}, {opacity: 1, transform: "none"}], {duration: 320, delay: c++ * 22, easing: "cubic-bezier(.2,1.3,.4,1)", fill: "backwards"});
        return x;
      })); return row;
    }));
    const short = rows.length > 1 && rows.at(-1).length % 2 !== (rows.length % 2 ? 0 : 1); if (short) { const f = document.createElement("i"); f.style.cssText = "width:var(--w);flex:none"; $("hgrid").lastChild.append(f); }        // the last row stays in the honeycomb
  }
  // the ring gets what is left over, so that the page with the most buttons fits without scrolling
  function fit() {
    if (!on || !cfg || innerWidth > innerHeight) return el.style.removeProperty("--core");
    const n = {}; cfg.buttons.filter(visible).forEach(b => { const k = group(b); n[k] = (n[k] || 0) + 1; }); let rows = 1; for (let k of Object.values(n)) { let r = 0; for (let w = 4; k > 0; w = 7 - w) { k -= w; r++; } rows = Math.max(rows, r); }
    const st = getComputedStyle(el), w = Math.min(innerWidth * .22, 92), need = w * 1.1 + (rows - 1) * w * .9 + 20, free = innerHeight - parseFloat(st.paddingTop) - parseFloat(st.paddingBottom) - 40 - $("hsong").offsetHeight - 14 - $("htabs").offsetHeight - need;
    el.style.setProperty("--core", Math.round(clamp(free, innerWidth * .56, innerHeight * .41)) + "px");
  }
  addEventListener("resize", () => fit());
  function pick(t) { page = t; store.set("hubPage", t); buzz(8); deck(); $("hgrid").scrollTop = 0; }
  let gx = null, gy; $("hgrid").addEventListener("touchstart", e => { gx = e.touches[0].clientX; gy = e.touches[0].clientY; }, {passive: true});
  $("hgrid").addEventListener("touchend", e => { if (gx === null) return; const dx = e.changedTouches[0].clientX - gx, dy = e.changedTouches[0].clientY - gy; gx = null; if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.4) return; const t = [...$("htabs").children], k = t.findIndex(b => b.textContent === page) + (dx < 0 ? 1 : -1); if (t[k]) pick(t[k].textContent); }, {passive: true});

  // ---- opening and closing. It follows the finger: from below on the way in, over the top on the way out
  const head = () => { $("hpc").textContent = $("pc").textContent; $("hck").textContent = art || !S.deck ? new Date().toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}) : `CPU ${Math.round(load.cpu * 100)}  MEM ${Math.round(load.ram * 100)}`; };
  const place = y => { sliding = !!y; el.style.transform = y ? `translateY(${y}px)` : ""; const k = clamp(1 - Math.abs(y) / innerHeight, 0, 1); HOME.style.transform = y > 0 || !y ? `scale(${1 - k * .07})` : ""; HOME.style.opacity = y > 0 ? 1 - k * .8 : 1; };
  const slide = (from, to, done) => { const t0 = performance.now(), ms = calm.matches ? 1 : 170 + 170 * Math.abs(to - from) / innerHeight; let over = false; const fin = () => { if (over) return; over = true; place(to); done && done(); }; const f = n => { if (over) return; const k = clamp((n - t0) / ms, 0, 1); if (k === 1) return fin(); place(from + (to - from) * (1 - (1 - k) ** 3)); requestAnimationFrame(f); }; requestAnimationFrame(f); setTimeout(fin, ms + 300); };
  const mem = v => { try { v ? sessionStorage.setItem("hub", "1") : sessionStorage.removeItem("hub"); } catch {} };
  function wake() { if (on) return; on = true; boot = 0; drawnOnce = false; HOME.style.willChange = "transform,opacity"; sig = ""; el.hidden = false; vol = S.vol / 100; head(); music(); health(); deck(); loadDeck(); last = performance.now(); requestAnimationFrame(loop); }
  function rest() { on = false; el.hidden = true; el.style.transform = ""; HOME.style.transform = HOME.style.opacity = HOME.style.willChange = ""; }
  function settled() { HOME.style.transform = HOME.style.opacity = HOME.style.willChange = ""; HOME.inert = true; mem(1); if (!history.state?.hub) history.pushState({hub: 1}, ""); }
  function open(from = innerHeight) { wake(); place(from); slide(from, 0, settled); }
  function close(from = 0, up) { if (!on) return; HOME.inert = false; mem(0); if (history.state?.hub) { quiet = true; history.back(); } slide(from, up ? -innerHeight : innerHeight, rest); }
  let quiet = false; addEventListener("popstate", () => { if (quiet) { quiet = false; return; } if (on && !history.state?.hub) { HOME.inert = false; mem(0); slide(0, innerHeight, rest); } });

  const below = n => { for (; n && n.nodeType === 1; n = n.parentElement) { const o = getComputedStyle(n).overflowY; if ((o === "auto" || o === "scroll") && n.scrollTop + n.clientHeight < n.scrollHeight - 3) return true; } return false; };
  const shut = e => !$("gate").hidden || !$("shade").hidden || !!$("hud") || !!e.target.closest(on ? "#hcore" : "input,select,textarea,#stage,#pad,.hold,#ear");
  let x0 = null, y0, t0, moved, mine;
  addEventListener("touchstart", e => { x0 = null; moved = mine = false; if (e.touches.length !== 1 || shut(e)) return; const t = e.touches[0]; if (below(e.target) && t.clientY < innerHeight * .88) return; x0 = t.clientX; y0 = t.clientY; t0 = performance.now(); }, {passive: true});
  addEventListener("touchmove", e => {
    if (x0 === null) return; const t = e.touches[0], dx = t.clientX - x0, up = y0 - t.clientY;
    if (!moved) { if (Math.abs(dx) < 10 && Math.abs(up) < 10) return; moved = true; mine = up > 0 && up > Math.abs(dx) * 1.5; if (!mine) { x0 = null; return; } mine = on ? "out" : "in"; if (mine === "in") wake(); }
    if (e.cancelable) e.preventDefault(); const u = Math.max(0, up); place(mine === "in" ? Math.max(0, innerHeight - u * 1.6) : -u);
  }, {passive: false});
  const end = e => {
    if (x0 === null || !mine) { x0 = null; return; } x0 = null; const u = Math.max(0, y0 - e.changedTouches[0].clientY), go = e.type === "touchend" && (u > Math.min(150, innerHeight * .2) || u > 50 && u / (performance.now() - t0) > .6);
    if (mine === "in") { const y = Math.max(0, innerHeight - u * 1.6); if (go) { buzz(12); store.set("hubUsed", "1"); slide(y, 0, settled); } else slide(y, innerHeight, rest); }
    else if (go) { buzz(12); store.set("hubLeft", "1"); close(-u, true); } else slide(-u, 0);
  };
  addEventListener("touchend", end); addEventListener("touchcancel", end);

  setInterval(music, 2000); setInterval(level, 140); setInterval(health, 4000); setInterval(() => { if (on) { head(); if (!S.deck || !sig) deck(); } }, 3000);
  // told until each has been used once
  let told = 0; const tell = setInterval(() => { if (document.hidden || !$("gate").hidden || $("hud") || !S.unlocked) return; if (!on && !store.get("hubUsed", "") && !(told & 1)) { told |= 1; toast("Swipe up for the core"); } if (on && !store.get("hubLeft", "") && !(told & 2)) { told |= 2; toast("Swipe up again to go back"); } if (told === 3) clearInterval(tell); }, 1500);
  return {get on() { return on; }, open, close, deck, hide() { if (on) { HOME.inert = false; rest(); } },
    back() { let was; try { was = sessionStorage.getItem("hub"); } catch {} if (was || location.hash === "#hub") { wake(); place(0); settled(); } }};      // coming back from an app that was opened here
})();
