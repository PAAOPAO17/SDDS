// Added to every PhoneDeck page that is opened in Master Control (see deck.py). PhoneDeck's own files stay as they are.
(() => {
  const PD = window.PD = window.PD || {};
  const enc = b => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const dec = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0)).buffer;
  const real = window.fetch.bind(window);
  const post = (p, body, h = {}) => real(p, {method: "POST", headers: {"Content-Type": "application/json", ...h}, body: body ? JSON.stringify(body) : undefined});

  function toast(t) {
    let e = document.getElementById("pcr-t");
    if (!e) {
      e = document.createElement("div"); e.id = "pcr-t"; e.setAttribute("role", "status");
      e.style.cssText = "position:fixed;top:max(env(safe-area-inset-top),14px);left:50%;transform:translateX(-50%);background:var(--accent,#334155);color:var(--on,#fff);padding:10px 18px;border-radius:999px;font:600 14px system-ui;z-index:100000;max-width:90vw;text-align:center";
      document.body.append(e);
    }
    e.textContent = t; e.hidden = false; clearTimeout(e.t); e.t = setTimeout(() => e.hidden = true, 3000);
  }

  // ---- fingerprint: the same check PC Remote uses, in place of the one in the PhoneDeck app
  async function biometric() {
    const r = await post("/api/auth/options");
    if (!r.ok) throw new Error("Register your fingerprint in Settings first");
    const o = await r.json();
    o.challenge = dec(o.challenge); (o.allowCredentials || []).forEach(c => c.id = dec(c.id));
    const c = await navigator.credentials.get({publicKey: o}), x = c.response;
    const v = await post("/api/auth/verify", {id: c.id, rawId: enc(c.rawId), type: c.type, clientExtensionResults: c.getClientExtensionResults(),
      response: {clientDataJSON: enc(x.clientDataJSON), authenticatorData: enc(x.authenticatorData), signature: enc(x.signature), userHandle: x.userHandle ? enc(x.userHandle) : undefined}});
    if (!v.ok) throw new Error("Fingerprint not recognised");
    return (await v.json()).token;
  }
  const why = e => e.name === "NotAllowedError" ? "Cancelled" : (e.message || "Something went wrong");
  let last = 0;
  PD.auth = async () => {
    if (Date.now() - last < 15000) return true;   // one fingerprint covers the next presses for 15 s, as in the PhoneDeck app
    try { await biometric(); last = Date.now(); return true; } catch (e) { toast(why(e)); return false; }
  };

  // ---- "Phone speaker" on these pages means this phone, not the one on USB
  const SP = window.Speaker;
  if (SP && window.togglePhoneAudio) {
    window.phoneAudioOn = () => SP.on;
    window.togglePhoneAudio = async () => { SP.toggle(); };
    document.addEventListener("pcspeaker", e => { document.dispatchEvent(new Event("phoneaudio")); if (e.detail.error) toast(e.detail.error); else if (e.detail.state === "on") toast("PC sound is on this phone"); });
  }

  // ---- upright: these pages were drawn for a phone lying on its side. The rules below only apply here and only
  // while the phone is held upright, so the deck on the USB phone keeps its layout.
  const page = location.pathname.replace(/\/+$/, "").split("/").pop();
  const SIDE = "padding-left:max(env(safe-area-inset-left),16px);padding-right:max(env(safe-area-inset-right),16px)";
  const TOP = `.top{flex-wrap:wrap;gap:8px}h1{flex:1 1 auto}button{min-height:44px}`;
  const FIT = {
    crypto: `
body{display:flex;flex-direction:column;gap:12px;height:auto;min-height:100vh;min-height:100dvh;${SIDE};padding-bottom:76px}
.l,.r{padding:18px}.l{flex:none}.r{flex:1 0 400px}
.top select{min-height:44px;font-size:15px;padding:0 12px}.live{font-size:12px}
.p{font-size:clamp(40px,13vw,60px);margin-top:16px}.sg{margin-top:12px}.why{font-size:14px}
.al{margin-top:14px;font-size:14px;flex-wrap:wrap}.al input{flex:1 1 130px;width:auto;min-width:0;min-height:46px;font-size:16px;padding:0 14px}
.hit{margin-top:8px;min-height:0}
.r .tabs button{flex:1;min-height:44px;font-size:14px}
svg#ch{flex:1 1 200px;min-height:200px;max-height:46vh;margin:14px 0}
.bar{flex:none;margin:6px 0 16px}
.st{display:grid;grid-template-columns:1fr 1fr;gap:8px}.st span,.st span:last-child{margin:0;background:var(--s2);border-radius:14px;padding:10px 14px;text-align:left!important}
.st b{font-size:17px;margin-top:2px}.st span:nth-child(2){order:3}.st span:nth-child(3){order:4}`,
    fps: `
body{height:100dvh;${SIDE}}${TOP}.m{order:9;flex:1 0 100%}
.main{flex-direction:column;justify-content:center;align-items:stretch;gap:28px;padding-bottom:60px}
.big{font-size:min(40vw,190px);text-align:center;min-width:0}.big small{display:block;margin:8px 0 0;font-size:20px}
.side{flex:none;gap:8px;text-align:center}.side b{overflow-wrap:anywhere}canvas{height:150px;margin-top:10px}.err{margin:auto}`,
    health: `
body{height:100dvh;${SIDE}}.top{flex-wrap:wrap}h1{flex:1}.tabs{order:9;flex:1 0 100%}.tabs button{flex:1;padding:0 6px}button{min-height:44px}
.row button{min-height:40px;padding:0 12px;font-size:13px}.row{flex-wrap:wrap}.row .p{white-space:normal;overflow-wrap:anywhere}
.row label{flex:1 1 60%}input[type=radio]{width:22px;height:22px;flex:none}.msg{bottom:70px;width:max-content;max-width:88vw;text-align:center}`,
    lyricdoctor: `body{height:100dvh;${SIDE}}${TOP}h1{white-space:nowrap}#go{order:9;flex:1 0 100%}`,
    rgbsync: `
body{height:100dvh;${SIDE}}${TOP}.row{flex-direction:column;align-items:stretch;gap:6px}label{min-height:44px;min-width:0;gap:12px}
select{flex:1 1 0;width:0;min-width:0;min-height:44px;font-size:15px;text-overflow:ellipsis}input[type=color]{width:64px;height:44px}input[type=range]{height:44px}input[type=checkbox]{width:22px;height:22px;flex:none}`,
    diag: `body{height:100dvh;${SIDE}}button{min-height:44px}pre{padding-bottom:60px;overflow-wrap:anywhere}`,
    audiodev: `.w{padding-bottom:80px}.pill,.tabs button{min-height:44px}.tabs{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:10px}`,
    voicemod: `.w{padding-bottom:80px}.pill{min-height:44px}#tabs{display:grid;grid-template-columns:1fr 1fr;gap:8px}#tabs button{min-height:44px;background:var(--s1)}#tabs button.on{background:var(--accent);color:var(--on)}`,
    gesture: `.w{padding-bottom:80px}.pill,.seg button{min-height:42px}.r{flex-wrap:wrap}.r>b{flex:1 1 150px}`,
    webcam: `.w{padding-bottom:80px}.pill,.seg button{min-height:42px}.r:not(.pr){flex-wrap:wrap}.r>b{flex:1 1 130px}`,
    uimode: `.w{padding-bottom:80px}.pill{min-height:44px}`,
    edit: `
.top b{flex:1 0 60%}.top button,.top select{min-height:44px}.r>button{min-height:44px;min-width:40px;padding:0 10px}
#fm:has(#ft){left:0;top:0;right:0;bottom:0;max-height:none;border-radius:0;background:#000b;padding:16px}
#fm:has(#ft) :is(input,select,button){min-height:46px;font-size:16px}#fm:has(#ft) #cn{background:var(--s2);justify-content:center}#fm:has(#ft) #sv{justify-content:center;text-align:center}
#tr button{min-height:44px}`,
    files: `
header{position:static;${SIDE}}.row{flex-wrap:wrap;overflow:visible;gap:8px;margin-bottom:8px}
header button,header select,header input,#bar button,#sheet button,#ov .row button{min-height:44px;font-size:14px}
header>.row:first-child #crumb{order:1;flex:1 0 60%;font-size:14px}#free{order:2;flex:none}.seg{order:3}#srt{order:4;flex:1}#srch{order:5;flex:1 0 100%;width:auto;font-size:16px!important}
header>.row:first-child>button,#up{order:0}.seg button{min-width:44px}
header>.row:last-child{display:grid;grid-template-columns:repeat(3,1fr)}header>.row:last-child .sp{display:none}
#chips{grid-column:1/-1;flex-wrap:nowrap;overflow-x:auto}
#list{padding-left:16px;padding-right:16px;padding-bottom:140px}[data-v=tiles]{grid-template-columns:repeat(3,1fr)}[data-v=boxes]{grid-template-columns:1fr 1fr}
.more{min-width:40px;min-height:40px;font-size:18px}[data-v=list] .nm{min-width:0;padding:10px}[data-v=list] .it{display:grid;grid-template-columns:52px 1fr auto}[data-v=list] .th{grid-row:1/3;height:100%}[data-v=list] .nm{padding:8px 10px 0}[data-v=list] .mt{grid-column:2;grid-row:2;padding:0 10px 8px}[data-v=list] .more{grid-column:3;grid-row:1/3}
#bar{right:0;padding:10px 66px 12px 16px!important;flex-wrap:wrap}#cnt{flex:1 0 100%}#bar button{flex:1}
#sheet{padding:16px;display:none;grid-template-columns:1fr 1fr;z-index:60}#sheet[style*=flex]{display:grid!important}#toast{max-width:90vw;width:max-content}#ovt{min-width:0;overflow:hidden;text-overflow:ellipsis}#ov .row{flex-wrap:nowrap}`,
    tv: `#top button{width:46px;height:46px}#top{height:48px}#apps{flex-wrap:wrap;overflow:visible;padding-bottom:70px}#apps button{flex:1 0 28%}#remote{gap:18px}.media button,.pair button{height:56px}#typed button{white-space:nowrap;padding:0 8px}`,
  };
  if (FIT[page]) {
    const st = document.createElement("style"); st.id = "pcr-fit";
    st.textContent = `@media (orientation:portrait){${FIT[page]}}`;
    document.head.append(st);
  }

  // ---- the New look on the pages that keep their own layout: flat panels, quiet headings and line icons instead of emoji
  const I = (d, w = 20) => `<svg width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="display:block;margin:auto">${d}</svg>`;
  const mono = () => document.documentElement.classList.contains("mono");
  const LINE = {
    ok: '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.500 2.500 4.500-5"/>', warn: '<path d="M12 4 2.800 20h18.400z"/><path d="M12 10v4.500M12 17.500v.01"/>', bad: '<circle cx="12" cy="12" r="9"/><path d="M12 7.500v5M12 16v.01"/>',
    "✏️": '<path d="M4 20h4L19 9l-4-4L4 16z"/>', "🗑": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>', "▲": '<path d="m6 15 6-6 6 6"/>', "▼": '<path d="m6 9 6 6 6-6"/>'};
  if (!/^(mono|music|music-cinematic-fast|idle|monitor|files|drive)$/.test(page)) {
    const st = document.createElement("style"); st.id = "pcr-look";
    st.textContent = `
html.mono .card{background:var(--s1);border:0;border-radius:16px}html.mono .card button:not(.go,.on,.sure,.row,.sw){background:var(--s2)}
html.mono h1{font-size:18px;font-weight:600;letter-spacing:-.01em}html.mono h2,html.mono h3{text-transform:none;letter-spacing:0;font-size:14px;font-weight:500;color:var(--muted)}html.mono .t{text-transform:none}
html.mono button{font-weight:500}html.mono button.go{color:var(--on)}html.mono .tabs{gap:4px}html.mono .tabs button:not(.on){background:none;color:var(--muted)}
html.mono .bar{height:6px}html.mono .hero b{font-size:19px;font-weight:600;letter-spacing:-.01em}html.mono .dot:not(:empty){background:var(--s2)}html.mono .bad .dot:not(:empty){background:var(--text);color:var(--bg)}
html.mono pre{font:13px/1.55 ui-monospace,monospace;border-radius:16px}html.mono input[type=checkbox],html.mono input[type=radio],html.mono input[type=range]{accent-color:var(--text)}html.mono body>.msg{font-weight:500}`;
    document.head.append(st);
    if (page === "health") try { if (mono()) for (const k in ICON) ICON[k] = I(LINE[k], 20); } catch (e) {}
    const EMO = /^[\p{Extended_Pictographic}\u{1F1E6}-\u{1F1FF}\uFE0F\u200D◐]+\s+(?=\S)/u;
    const tidy = () => {
      if (!mono()) return;
      for (const e of document.querySelectorAll("h1,.tabs button,#tabs button,.top button,.card>.m")) {
        const n = e.firstChild; if (n && n.nodeType === 3 && EMO.test(n.data)) n.data = n.data.replace(EMO, "");
      }
      if (page === "edit") for (const b of document.querySelectorAll("button")) { const d = b.childElementCount ? 0 : LINE[b.textContent.trim()]; if (d) { b.setAttribute("aria-label", b.getAttribute("aria-label") || {"✏️": "Edit", "🗑": "Delete", "▲": "Move up", "▼": "Move down"}[b.textContent.trim()]); b.innerHTML = I(d, 18); } }
    };
    let due = 0; tidy();
    new MutationObserver(() => { if (!due) due = requestAnimationFrame(() => { due = 0; tidy(); }); }).observe(document.body, {childList: true, subtree: true});
  }

  // ---- the New look's PC health and Diagnose are shorter than the full pages: a button to everything else
  let report = "";
  if (page === "mono") {
    const st = document.createElement("style"); st.id = "pcr-more";
    st.textContent = ".rw:has([data-pcr]){flex-wrap:wrap}@media (orientation:portrait){.port .rw:has([data-pcr]) .pill{flex:1 1 auto;padding:0 6px;gap:5px;font-size:13px}.port .rw:has([data-pcr]) .pill .i{font-size:16px}}";
    document.head.append(st);
    const more = () => {
      const R = document.querySelector("#ov .R"); if (!R) return;
      const here = location.hash.slice(1), b = document.createElement("button"); b.className = "pill f"; b.dataset.pcr = "1";
      if (here === "health") {
        const w = R.querySelector(".rw"), m = R.querySelector(".msg"); if (R.querySelector("[data-pcr]") || !(w || m)) return;
        b.textContent = "More"; b.setAttribute("aria-label", "All of PC health"); b.onclick = () => { location.href = "/x/health?full"; }; (w || m).append(b);
      } else if (here === "diag" && report && R.querySelector(".li") && !R.querySelector("[data-pcr]")) {
        b.textContent = "Full report"; b.style.alignSelf = "center"; b.style.flex = "none";
        b.onclick = () => {
          const l = R.querySelector(".li"), o = R.querySelector("pre");
          if (o) { o.remove(); l.style.display = ""; b.textContent = "Full report"; return; }
          const p = document.createElement("pre"); p.textContent = report; p.style.cssText = "flex:1;min-height:0;overflow:auto;margin:0;padding:14px;border-radius:14px;background:var(--f);font:12px/1.55 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;user-select:text;-webkit-user-select:text;touch-action:pan-y";
          l.style.display = "none"; b.before(p); b.textContent = "Short list";
        };
        R.append(b);
      }
    };
    let due = 0;
    new MutationObserver(() => { if (!due) due = requestAnimationFrame(() => { due = 0; more(); }); }).observe(document.body, {childList: true, subtree: true});
  }

  // ---- Phone files: "Download" in a file's menu, and the way to everything else on that phone
  if (page === "files" && typeof menu === "function" && document.getElementById("sheet")) {
    const old = menu, save = i => { const p = (path ? path + "/" : "") + i.name; location.href = `/api/x/drive?act=${i.dir ? "zip" : "file"}&path=${encodeURIComponent("PhoneDeck/" + p + (i.dir ? ".zip" : ""))}` + (i.dir ? "&n=" + encodeURIComponent(i.name) : ""); };
    menu = i => { old(i); const s = document.getElementById("sheet"), b = document.createElement("button"); b.textContent = "⬇ Download"; b.onclick = () => { s.style.display = "none"; save(i); }; s.prepend(b); };
    const b = document.createElement("button"); b.textContent = "All phone files"; b.onclick = () => { location.href = "/drive"; };
    document.getElementById("mk")?.before(b);
  }

  // ---- hide the phone's bars here too. A new page always starts with them, so the first tap puts them away.
  // Not on fields and lists (the keyboard and the list need the tap) and not where a page asks for something itself.
  addEventListener("click", e => {
    if (document.fullscreenElement || matchMedia("(display-mode:fullscreen)").matches || e.target.closest("input,select,textarea,label,video,a,#upl")) return;
    document.documentElement.requestFullscreen?.({navigationUI: "hide"}).catch(() => {});
  });

  // ---- when the session ends: back to the app, which asks for the fingerprint
  window.fetch = async (u, opt) => {
    const r = await real(u, opt);
    if (r.status === 401 && r.headers.get("X-PCR-Locked")) location.replace("/");
    if (u === "/api/x/diag" && page === "mono") r.clone().json().then(j => { report = j.text || ""; }).catch(() => {});
    return r;
  };
})();
