// The PC's sound on this phone, in time with the PhoneDeck phone on USB. Loaded by the app and, through deck-remote.js, by PhoneDeck's pages,
// so the sound carries on when you go from one to the other. The USB phone uses the same file (PhoneDeck-PC/pages/speaker.js, keep them equal):
// while Master Control plays, it takes over from the PhoneDeck app's own player, which can't tell how late it is.
(() => {
  if (window.Speaker) return;
  const get = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, put = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const flag = v => { try { return v === undefined ? sessionStorage.getItem("pcr_spk") === "1" : sessionStorage.setItem("pcr_spk", v ? "1" : ""); } catch {} };
  const N = window.PhoneDeckNative, WIRED = !!(N && N.audioOn);
  const BASE = 225;      // every phone plays a sound this long, plus the PC's `hold`, after the PC made it (225 ms: what the PhoneDeck app's own player needs)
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
        this.gain += ((ok && !jump && !this.mute ? 1 : 0) - this.gain) * (ok ? .01 : 1);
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
  });
  registerProcessor("mic", class extends AudioWorkletProcessor {
    constructor() { super(); this.b = new Float32Array(4096); this.k = 0; }
    process([inp]) {
      const x = inp[0]; if (this.k === 0) this.f = currentFrame;
      if (x) this.b.set(x, this.k); else this.b.fill(0, this.k, this.k + 128);
      if ((this.k += 128) === 4096) { this.port.postMessage({f: this.f, x: this.b.slice()}); this.k = 0; }
      return true;
    }
  });`;

  const S = window.Speaker = {
    on: false, state: "off", usb: 0, stat: null, trim: WIRED ? 0 : +get("pcr_trim2", 0) || 0, web: 0,
    hold: +get("pcr_hold", 250) || 250,
    start, stop, toggle: () => S.on ? stop() : start(),
    beat, beating: false, autoSync, syncing: false, step: "",
    setTrim(ms) { S.trim = Math.max(-300, Math.min(900, Math.round(ms))); put("pcr_trim2", S.trim); aim(); },
  };
  const tell = (state, error) => { S.state = state; document.dispatchEvent(new CustomEvent("pcspeaker", {detail: {state, error}})); };
  let run = 0, ctx, node, abort, held = 250, clock = [], zeros = [], bad = 0, keep, past = [], zero = 0;

  const aim = () => node && node.port.postMessage({delay: held + BASE + S.trim});

  async function askClock(times, my) {
    for (let i = 0; i < times && my === run; i++) {
      const a = performance.now(), r = await fetch("/api/audio/clock" + (WIRED ? "" : "?hold=" + S.hold), {cache: "no-store"}), j = await r.json(), b = performance.now();
      if (r.status === 401) throw Object.assign(new Error("Unlock Master Control first"), {final: true});
      if (r.status === 403) throw Object.assign(new Error("Phone speaker is turned off in PhoneDeck's settings"), {final: true});
      if (!r.ok) throw new Error("Your PC can't be reached");
      if (typeof j.t !== "number") throw Object.assign(new Error("PhoneDeck on the PC needs its update first"), {final: true});
      clock.push({rtt: b - a, off: j.t - (a + b) / 2}); if (clock.length > 24) clock.shift();
      const was = S.usb; S.usb = j.usb; S.web = j.web || 0; if (held !== j.hold) { held = j.hold; aim(); } if (was !== j.usb) tell(S.state);
    }
  }
  function line() {      // PC time at which sound written at this player's time 0 comes out of the phone
    if (!clock.length || !node) return;
    const off = clock.reduce((m, c) => c.rtt < m.rtt ? c : m).off, o = ctx.getOutputTimestamp ? ctx.getOutputTimestamp() : {}, lag = ctx.currentTime - o.contextTime;
    const z = o.contextTime > 0 && lag >= 0 && lag < 1 ? o.performanceTime - o.contextTime * 1000
      : performance.now() - (ctx.currentTime - (ctx.outputLatency || ctx.baseLatency || 0)) * 1000;
    zeros.push(z); if (zeros.length > 15) zeros.shift();
    zero = [...zeros].sort((a, b) => a - b)[zeros.length >> 1] + off; node.port.postMessage({zero});
  }

  // ---- "Sync automatically": the microphone hears first the USB phone alone, then this phone, while music plays. Both are compared with the sound the PC
  // sent, which gives how late each one is. The difference is the timing to set. The recording never leaves the phone and is thrown away.
  function fft(re, im) {
    const n = re.length;
    for (let i = 1, j = 0; i < n; i++) { let b = n >> 1; for (; j & b; b >>= 1) j ^= b; j ^= b; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; } }
    for (let len = 2; len <= n; len <<= 1) {
      const h = len >> 1, wr = new Float64Array(h), wi = new Float64Array(h);
      for (let k = 0; k < h; k++) { wr[k] = Math.cos(2 * Math.PI * k / len); wi[k] = -Math.sin(2 * Math.PI * k / len); }
      for (let i = 0; i < n; i += len) for (let k = 0; k < h; k++) {
        const a = i + k, b = a + h, xr = re[b] * wr[k] - im[b] * wi[k], xi = re[b] * wi[k] + im[b] * wr[k];
        re[b] = re[a] - xr; im[b] = im[a] - xi; re[a] += xr; im[a] += xi;
      }
    }
  }
  const STEP = 4, SIZE = 65536, SURE = 6.5;      // works at a quarter of the sample rate
  /** How many ms after being picked up on the PC does the sound reach the microphone? sure: how clear the match is */
  function lateness(mic, rate, back, not) {
    const ref = past.slice(), last = ref[ref.length - 1], first = mic[0].f / rate;
    const at = last.n + (zero + first * 1000 - last.t) * rate / 1000;       // the sample the PC picked up when this recording began
    const span = Math.round(back * rate / 1000), n0 = Math.round(at - span);
    const xr = new Float64Array(SIZE), xi = new Float64Array(SIZE), yr = new Float64Array(SIZE), yi = new Float64Array(SIZE);
    let i = 0; for (const m of mic) for (const v of m.x) { const k = (i++ / STEP) | 0; if (k < SIZE) xr[k] += v; }
    const len = i;
    for (const p of ref) for (let k = 0, c = p.ch; k < p.x.length / c; k++) { const o = p.n + k - n0; if (o >= 0 && o < span + len && o / STEP < SIZE) yr[(o / STEP) | 0] += (p.x[k * c] + p.x[k * c + c - 1]) / 65536; }
    fft(xr, xi); fft(yr, yi);
    const lo = Math.round(250 * STEP / rate * SIZE), hi = Math.round(4500 * STEP / rate * SIZE), cr = new Float64Array(SIZE), ci = new Float64Array(SIZE);
    for (let k = lo; k < hi; k++) for (const j of [k, SIZE - k]) {      // only the timing of each tone counts, not how loud it is
      const a = xr[j] * yr[j] + xi[j] * yi[j], b = xi[j] * yr[j] - xr[j] * yi[j], m = Math.hypot(a, b) || 1; cr[j] = a / m; ci[j] = b / m;
    }
    fft(cr, ci);       // highest where the recording lies inside the sent sound
    const top = Math.floor(span / STEP); const ms = o => (span - o * STEP) * 1000 / rate; let b = 0, c = 0, sum = 0; const due = held + BASE + S.trim, own = o => ms(o) > due - 50 && ms(o) < due + 450;      // where this phone itself can be
    for (let o = 0; o < top; o++) { sum += cr[o] * cr[o]; if (cr[o] > cr[b]) b = o; if (not !== undefined && Math.abs(ms(o) - not) > 12 && own(o) && cr[o] > cr[c]) c = o; }
    const dev = Math.sqrt(sum / top);
    if (not !== undefined && Math.abs(ms(b) - not) <= 12 && cr[c] / dev > SURE && cr[c] > cr[b] * .25) b = c;      // the USB phone is the louder one here: take the other
    return {ms: ms(b), sure: cr[b] / dev};
  }
  const report = o => fetch("/api/speaker", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({trim: S.trim, held, hold: S.hold, usbon: S.usb, rtt: clock.length ? Math.min(...clock.map(c => c.rtt)) : -1,
    outlat: (ctx && ctx.outputLatency || 0) * 1000, baselat: (ctx && ctx.baseLatency || 0) * 1000, stamp: stampLag(), late: S.stat ? S.stat.late : -1, err: S.stat ? S.stat.err : 0, ahead: S.stat ? S.stat.ahead : 0, ...o})}).catch(() => {});
  const stampLag = () => { try { const o = ctx.getOutputTimestamp(); return (ctx.currentTime - o.contextTime) * 1000; } catch { return -1; } };
  async function autoSync() {
    if (S.syncing || !node) return;
    beat(false);
    if (!S.usb) throw new Error("Turn on Phone speaker on the PhoneDeck phone first");
    let mic, src, tap; const hush = v => node && node.port.postMessage({mute: v});
    S.syncing = true; tell(S.state); const seen = [], before = {ol0: (ctx.outputLatency || 0) * 1000, st0: stampLag()}; let by, why = 0; const step = t => { S.step = t; tell(S.state); };
    try {
      step("Waiting for the microphone. If your phone asks, tap Allow.");
      const ask = navigator.mediaDevices.getUserMedia({audio: {echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1}});
      try { mic = await Promise.race([ask, sleep(25000).then(() => { throw new Error("late"); })]); }
      catch (e) {
        ask.then(m => m.getTracks().forEach(t => t.stop()), () => {}); why = 1 + ["late", "NotAllowedError", "NotFoundError", "NotReadableError"].indexOf(e.message === "late" ? "late" : e.name);
        throw new Error(e.name === "NotReadableError" ? "Another app is using the microphone. Close it and try again" : "The microphone is off for Master Control. Allow it in your phone's settings: Apps, Chrome (or Master Control), Permissions, Microphone");
      }
      let got = []; src = ctx.createMediaStreamSource(mic); tap = new AudioWorkletNode(ctx, "mic", {numberOfOutputs: 0}); src.connect(tap); tap.port.onmessage = e => got.push(e.data);
      const record = async () => { got = []; const n = Math.ceil(2.7 * ctx.sampleRate / 4096); for (let i = 0; i < 80 && got.length < n; i++) await sleep(100); if (got.length < n || !node) throw new Error("The microphone gave no sound"); return got.slice(0, n); };
      const hear = async not => {
        for (let i = 0; i < 3; i++) { const r = lateness(await record(), ctx.sampleRate, 1900, not); seen.push(r); if (r.sure > SURE) return r.ms; }
        return null;
      };
      if (!S.web) step("Getting the PhoneDeck phone ready…");
      for (let i = 0; i < 12 && !S.web; i++) { await sleep(800); await askClock(1, run).catch(() => {}); }
      await sleep(1500);                                   // enough of the sent sound to compare with
      step("1 of 2: listening to the PhoneDeck phone. This phone is quiet for a moment."); hush(true); await sleep(700); const usb = await hear();
      hush(false); step("2 of 2: listening to this phone. Keep the music playing."); await sleep(700);
      if (usb === null) throw new Error("I couldn't hear the PhoneDeck phone. Play music, turn it up and put the phones close together");
      const own = await hear(usb);
      if (own === null) throw new Error("I couldn't hear this phone. Turn its volume up and try again");
      by = usb - own; if (Math.abs(by) > 900) throw new Error("The match wasn't clear. Try again with another song");
      S.setTrim(S.trim + by); put("pcr_synced2", Date.now()); return Math.round(by);
    } finally {
      hush(false); if (src) src.disconnect(); if (tap) tap.port.onmessage = null; if (mic) mic.getTracks().forEach(t => t.stop()); S.syncing = false; tell(S.state);
      const o = {...before, by: by ?? 9999, why}; seen.slice(0, 6).forEach((r, i) => { o["ms" + i] = r.ms; o["sure" + i] = r.sure; }); report(o); setTimeout(() => S.on && report({after: 1}), 6000);
    }
  }

  // ---- a steady beat on both phones instead of the PC's sound, to line them up by ear
  let beatT;
  const askBeat = v => fetch("/api/audio/clock?beat=" + v, {cache: "no-store"}).catch(() => {});
  function beat(v) {
    if (v === S.beating) return; clearInterval(beatT); S.beating = v; askBeat(v ? 1 : 0);
    if (v) { const end = Date.now() + 180000; beatT = setInterval(() => S.on && Date.now() < end ? askBeat(1) : beat(false), 2000); }
    tell(S.state);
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
    const r = await fetch("/api/audio/stream?sync=1" + (WIRED ? "&from=usb" : ""), {cache: "no-store", signal: abort.signal});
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
    const both = setInterval(() => {       // both phones play: line them up once by itself, then not again for 12 hours
      if (!S.web || S.syncing || !ctx || document.hidden || S.beating || !document.querySelector("[data-spk]") || Date.now() - get("pcr_synced2", 0) < 432e5) return;
      clearInterval(both); put("pcr_synced2", Date.now()); S.onauto && S.onauto();
    }, 3000);
    const tick = setInterval(line, 400), ask = setInterval(() => askClock(2, my).catch(() => {}), 5000);
    try {
      while (my === run) {
        const d = new DataView((await need(20)).buffer), n = d.getFloat64(0), t = d.getFloat64(8), pcm = (await need(d.getUint32(16))).buffer;
        if (S.syncing) { past.push({n, t, ch, x: new Int16Array(pcm.slice(0))}); while (past.length > 700) past.shift(); } else past = [];
        node.port.postMessage({pcm, n, t, ch, rate}, [pcm]);
      }
    } finally { clearInterval(tick); clearInterval(ask); clearInterval(both); abort.abort(); }
  }

  async function start() {
    if (S.on) return;
    const my = ++run; S.on = true; flag(true); tell("starting");
    if (!ctx) try { ctx = new AudioContext({sampleRate: 48000, latencyHint: "playback"}); await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], {type: "application/javascript"}))); }     // while the tap still counts
      catch { stop(); return tell("off", "This phone can't play it. Open the app from its https:// link"); }
    if (my !== run) return;
    if (!WIRED) keep = keepAlive(); await awake(my); if (my !== run) return;
    if (keep && keep.paused) keep.play().catch(() => {});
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
    beat(false);
    run++; S.on = false; S.usb = 0; flag(false); if (abort) abort.abort();
    if (node) { node.disconnect(); node = null; } if (ctx) { ctx.close().catch(() => {}); ctx = null; } if (keep) { keep.pause(); keep = null; }
    tell("off");
  }
  if (flag()) start();

  // ---- lyrics: how many seconds after the PC the sound is heard, so the music page can show the words with it. If this phone is quiet, the other
  // phone's sound counts; 0 when only the PC itself plays.
  let heard = 0;
  const hear = async () => {
    if (S.on) heard = held + BASE;
    else if (WIRED && N.audioOn()) heard = BASE;
    else if (!document.hidden) try {
      const r = await fetch("/api/audio/clock", {cache: "no-store"}), j = r.ok ? await r.json() : {};
      if (!S.on) heard = j.air || j.web ? j.hold + BASE : j.usb ? BASE : 0;
    } catch {}
  };
  if (/^\/music/.test(location.pathname)) { hear(); setInterval(hear, 3000); document.addEventListener("pcspeaker", hear); }
  window.pcHear = () => heard / 1000;

  // ---- on the USB phone: switch between the app's own player (alone) and this one (together with Master Control)
  if (WIRED) {
    const orig = window.togglePhoneAudio; let alone = 0, stuck = 0, notBefore = 0, busy = false;
    const redraw = () => document.dispatchEvent(new Event("phoneaudio"));
    window.phoneAudioOn = () => N.audioOn() || S.on;
    window.togglePhoneAudio = async () => { if (!S.on) return orig && orig(); if (N.audioOn()) N.audioStop(); stop(); redraw(); };
    document.addEventListener("pcspeaker", redraw);
    setInterval(async () => {
      if (busy || !(N.audioOn() || S.on)) return; busy = true;
      try {
        const j = await (await fetch("/api/audio/clock", {cache: "no-store"})).json();
        alone = j.air ? 0 : alone + 1;
        if (S.on && S.state === "on") { stuck = 0; if (N.audioOn()) N.audioStop(); }
        else if (S.on && ++stuck > 5) { stuck = 0; notBefore = Date.now() + 60000; if (!N.audioOn()) N.audioStart(); stop(); }       // it won't play here: back to the app's player
        if (j.air && !S.on && Date.now() > notBefore) start();
        else if (S.on && alone > 4) { if (!N.audioOn()) N.audioStart(); await sleep(1300); stop(); }
      } catch {} finally { busy = false; }
    }, 1500);
  }
})();
