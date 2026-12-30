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
    return r;
  };
})();
