// The PC's sound on this phone, in time with the PhoneDeck phone on USB. Loaded by the app and, through deck-remote.js, by PhoneDeck's pages,
// so the sound carries on when you go from one to the other.
(() => {
  if (window.Speaker) return;
  const get = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, put = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const flag = v => { try { return v === undefined ? sessionStorage.getItem("pcr_spk") === "1" : sessionStorage.setItem("pcr_spk", v ? "1" : ""); } catch {} };
  const USB = 165;      // ms from the PC sending a piece to the USB phone playing it: its 1/8 s buffer and the phone itself. Fine-tuned with `trim`
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // Plays sample number n at the moment it is due. Small errors are taken away by playing up to 0.4% faster or slower, which can't be heard.
  const WORKLET = `registerProcessor("pc-sound", class extends AudioWorkletProcessor {
    constructor() {
      super(); this.size = 1 << 19; this.buf = [new Float32Array(this.size), new Float32Array(this.size)];
      this.end = -1; this.start = 0; this.pos = null; this.gain = 0; this.late = 0; this.said = 0; this.err = 0;
      this.port.onmessage = e => {
        const m = e.data;
        if (m.pcm) {
          const c = m.ch, x = new Int16Array(m.pcm), k = x.length / c, mask = this.size - 1;
          if (m.n !== this.end) { this.start = m.n; this.pos = null; }
          for (let i = 0, j = m.n; i < k; i++, j++) { this.buf[0][j & mask] = x[i * c] / 32768; this.buf[1][j & mask] = x[i * c + c - 1] / 32768; }
          this.end = m.n + k; this.n0 = m.n; this.t0 = m.t; this.rate = m.rate; this.start = Math.max(this.start, this.end - this.size + 4096);
        } else Object.assign(this, m);     // zero: PC time (ms) at which this player's time 0 is heard. delay: ms from capture to playing
      };
    }
    process(_, [out]) {
      const N = out[0].length, L = out[0], R = out[1] || out[0], b = this.buf, mask = this.size - 1;
      if (this.zero === undefined || this.n0 === undefined) return true;
      const want = this.n0 + (this.zero + currentTime * 1000 - this.delay - this.t0) * this.rate / 1000;
      let e = this.pos === null ? Infinity : want - this.pos;
      if (Math.abs(e) > this.rate * .04) { if (this.gain < .01 || this.pos === null) { this.pos = want; e = 0; this.gain = 0; } }     // far off: fade out, then jump
      const jump = Math.abs(e) > this.rate * .04;
      const step = this.rate / sampleRate * (1 + Math.max(-.004, Math.min(.004, e / this.rate)));
      let dry = false;
      for (let i = 0; i < N; i++) {
        const j = Math.floor(this.pos), f = this.pos - j, ok = j - 1 >= this.start && j + 2 < this.end;
        if (!ok && j + 2 >= this.end) dry = true;
        this.gain += ((ok && !jump ? 1 : 0) - this.gain) * (ok ? .01 : 1);
        for (let c = 0; c < 2; c++) {
          let v = 0;
          if (ok) { const d = b[c], y0 = d[(j - 1) & mask], y1 = d[j & mask], y2 = d[(j + 1) & mask], y3 = d[(j + 2) & mask];
            v = y1 + f * .5 * (y2 - y0 + f * (2 * y0 - 5 * y1 + 4 * y2 - y3 + f * (3 * (y1 - y2) + y3 - y0))); }
          if (c === 0) L[i] = v * this.gain; else if (out[1]) R[i] = v * this.gain;
        }
        this.pos += step;
      }
      if (dry) this.late++;
      if (currentTime - this.said > 1) { this.said = currentTime; this.port.postMessage({late: this.late, err: e / this.rate * 1000, ahead: (this.end - this.pos) / this.rate * 1000, pos: this.pos, at: currentTime}); this.late = 0; }
      return true;
    }
  });`;

  const S = window.Speaker = {
    on: false, state: "off", usb: 0, stat: null, trim: +get("pcr_trim", 0) || 0, hold: +get("pcr_hold", 250) || 250,
    start, stop, toggle: () => S.on ? stop() : start(),
    setTrim(ms) { S.trim = Math.max(-300, Math.min(500, Math.round(ms))); put("pcr_trim", S.trim); aim(); },
  };
  const tell = (state, error) => { S.state = state; document.dispatchEvent(new CustomEvent("pcspeaker", {detail: {state, error}})); };
  let run = 0, ctx, node, abort, held = 250, clock = [], zeros = [], bad = 0, keep;

  const aim = () => node && node.port.postMessage({delay: held + USB + S.trim});

  async function askClock(times, my) {
    for (let i = 0; i < times && my === run; i++) {
      const a = performance.now(), r = await fetch("/api/audio/clock?hold=" + S.hold, {cache: "no-store"}), j = await r.json(), b = performance.now();
      if (r.status === 401) throw Object.assign(new Error("Unlock Master Control first"), {final: true});
      if (r.status === 403) throw Object.assign(new Error("Phone speaker is turned off in PhoneDeck's settings"), {final: true});
      if (!r.ok) throw new Error("Your PC can't be reached");
      if (typeof j.t !== "number") throw Object.assign(new Error("PhoneDeck on the PC needs its update first"), {final: true});
      clock.push({rtt: b - a, off: j.t - (a + b) / 2}); if (clock.length > 24) clock.shift();
      const was = S.usb; S.usb = j.usb; if (held !== j.hold) { held = j.hold; aim(); } if (was !== j.usb) tell(S.state);
    }
  }
  function line() {      // PC time at which sound written at this player's time 0 comes out of the phone
    if (!clock.length || !node) return;
    const off = clock.reduce((m, c) => c.rtt < m.rtt ? c : m).off, o = ctx.getOutputTimestamp ? ctx.getOutputTimestamp() : {}, lag = ctx.currentTime - o.contextTime;
    const z = o.contextTime > 0 && lag >= 0 && lag < 1 ? o.performanceTime - o.contextTime * 1000
      : performance.now() - (ctx.currentTime - (ctx.outputLatency || ctx.baseLatency || 0)) * 1000;
    zeros.push(z); if (zeros.length > 15) zeros.shift();
    node.port.postMessage({zero: [...zeros].sort((a, b) => a - b)[zeros.length >> 1] + off});
  }

  // A silent track: Android then treats this as a player, keeps it alive with the screen off and shows it in the notification shade
  function keepAlive() {
    const n = 80000, w = new DataView(new ArrayBuffer(44 + n)), s = (o, t) => [...t].forEach((c, i) => w.setUint8(o + i, c.charCodeAt(0)));
    s(0, "RIFF"); w.setUint32(4, 36 + n, true); s(8, "WAVEfmt "); w.setUint32(16, 16, true); w.setUint16(20, 1, true); w.setUint16(22, 1, true); w.setUint32(24, 8000, true); w.setUint32(28, 8000, true); w.setUint16(32, 1, true); w.setUint16(34, 8, true); s(36, "data"); w.setUint32(40, n, true);
    for (let i = 0; i < n; i++) w.setUint8(44 + i, 128);
    const a = new Audio(URL.createObjectURL(new Blob([w.buffer], {type: "audio/wav"}))); a.loop = true; a.play().catch(() => {});
    if ("mediaSession" in navigator) {
      try { navigator.mediaSession.metadata = new MediaMetadata({title: "PC sound", artist: "Master Control", artwork: [{src: "/icon-512.png?v=2", sizes: "512x512", type: "image/png"}]}); } catch {}
      for (const k of ["pause", "stop"]) try { navigator.mediaSession.setActionHandler(k, () => stop()); } catch {}
    }
    return a;
  }

  // After a page change Chrome may want a tap before it plays anything
  async function awake(my) {
    const go = () => ctx && ctx.resume().catch(() => {});
    go(); for (let i = 0; i < 10 && ctx.state !== "running"; i++) await sleep(100);
    if (ctx.state === "running") return;
    tell("tap"); addEventListener("pointerup", go); addEventListener("click", go);
    while (my === run && ctx && ctx.state !== "running") await sleep(150);
    removeEventListener("pointerup", go); removeEventListener("click", go);
  }

  async function play(my) {
    clock = []; zeros = [];
    await askClock(6, my);
    abort = new AbortController();
    const r = await fetch("/api/audio/stream?sync=1", {cache: "no-store", signal: abort.signal});
    if (!r.ok) { let m; try { m = (await r.json()).error; } catch {} throw new Error(m || "The PC's sound can't be played"); }
    const rd = r.body.getReader(); let buf = new Uint8Array(0), rate = 0, ch = 2;
    const need = async n => {
      const parts = [buf]; let have = buf.length;
      while (have < n) { const {done, value} = await rd.read(); if (done) throw new Error("The sound stopped"); parts.push(value); have += value.length; }
      if (parts.length > 1) { const all = new Uint8Array(have); let o = 0; for (const p of parts) { all.set(p, o); o += p.length; } buf = all; }
      const out = buf.slice(0, n); buf = buf.subarray(n); return out;
    };
    const h = new DataView((await need(8)).buffer); rate = h.getInt32(0); ch = h.getInt32(4);
    if (my !== run) return;
    if (ctx.sampleRate !== rate) {
      ctx.close();
      node = null; ctx = new AudioContext({sampleRate: rate, latencyHint: "playback"});
      await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], {type: "application/javascript"})));
      await awake(my); if (my !== run) return;
    }
    if (node) node.disconnect();
    node = new AudioWorkletNode(ctx, "pc-sound", {numberOfInputs: 0, outputChannelCount: [2]}); node.connect(ctx.destination);
    node.port.onmessage = e => {
      S.stat = e.data; bad = e.data.late > 3 ? bad + 1 : Math.max(0, bad - .1);
      if (bad >= 3 && S.hold < 1000) { bad = 0; S.hold += 100; put("pcr_hold", S.hold); askClock(1, run).catch(() => {}); }     // slow connection: give the sound more time
    };
    aim(); line(); tell("on");
    const tick = setInterval(line, 400), ask = setInterval(() => askClock(2, my).catch(() => {}), 5000);
    try {
      while (my === run) {
        const d = new DataView((await need(20)).buffer), n = d.getFloat64(0), t = d.getFloat64(8), pcm = (await need(d.getUint32(16))).buffer;
        node.port.postMessage({pcm, n, t, ch, rate}, [pcm]);
      }
    } finally { clearInterval(tick); clearInterval(ask); abort.abort(); }
  }

  async function start() {
    if (S.on) return;
    const my = ++run; S.on = true; flag(true); tell("starting");
    if (!ctx) try { ctx = new AudioContext({sampleRate: 48000, latencyHint: "playback"}); await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], {type: "application/javascript"}))); }     // while the tap still counts
      catch { stop(); return tell("off", "This phone can't play it. Open the app from its https:// link"); }
    if (my !== run) return;
    keep = keepAlive(); await awake(my); if (my !== run) return;
    if (keep.paused) keep.play().catch(() => {});
    tell("starting");
    for (let wait = 1; my === run; wait = Math.min(wait * 2, 8)) {
      const t = Date.now();
      try { await play(my); } catch (e) {
        if (my !== run) return;
        if (e.final) { stop(); return tell("off", e.message); }
        tell("waiting", wait === 1 ? e.message : "");
      }
      if (Date.now() - t > 20000) wait = 1;
      if (my === run) await sleep(wait * 1000);
    }
  }
  function stop() {
    run++; S.on = false; S.usb = 0; flag(false); if (abort) abort.abort();
    if (node) { node.disconnect(); node = null; } if (ctx) { ctx.close().catch(() => {}); ctx = null; } if (keep) { keep.pause(); keep = null; }
    tell("off");
  }
  if (flag()) start();
})();
