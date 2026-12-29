// Runs before every page of the PC inside the app, and gives it what Chrome would: fingerprint, sound in the background, a screen that stays on.
(() => {
  const app = window.MasterApp; if (!app || window.top !== window) return;
  const wait = new Map(); let n = 0;
  app.onmessage = e => { const m = JSON.parse(e.data), w = wait.get(m.n); if (!w) return; wait.delete(m.n);
    if (m.ok) w[0](m.ok); else w[1](m.kind === "Error" ? new Error(m.message) : new DOMException(m.message, m.kind)); };
  const send = (op, more) => app.postMessage(JSON.stringify({op, ...more}));
  const call = (op, more) => new Promise((ok, no) => { wait.set(++n, [ok, no]); send(op, {n, ...more}); });
  const enc = b => { const u = b instanceof ArrayBuffer ? new Uint8Array(b) : new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
    return btoa(String.fromCharCode(...u)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""); };
  const dec = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0)).buffer;
  const ids = l => (l || []).map(c => enc(c.id));

  // ---- fingerprint: the page asks the same way as in Chrome, the app answers
  const wrap = (r, response) => ({id: r.id, rawId: dec(r.id), type: "public-key", authenticatorAttachment: "platform", getClientExtensionResults: () => ({}), response});
  const credentials = {
    async get(o) { const k = o && o.publicKey; if (!k) return null;
      const r = await call("get", {challenge: enc(k.challenge), allowCredentials: ids(k.allowCredentials)});
      return wrap(r, {clientDataJSON: dec(r.clientDataJSON), authenticatorData: dec(r.authenticatorData), signature: dec(r.signature), userHandle: null}); },
    async create(o) { const k = o && o.publicKey; if (!k) return null;
      const r = await call("create", {challenge: enc(k.challenge), excludeCredentials: ids(k.excludeCredentials)});
      return wrap(r, {clientDataJSON: dec(r.clientDataJSON), attestationObject: dec(r.attestationObject), getTransports: () => ["internal"]}); },
    async store() {}, async preventSilentAccess() {}
  };
  Object.defineProperty(navigator, "credentials", {value: credentials, configurable: true});
  // Android's in-app browser doesn't have this one, and pages look for it before they ask for a fingerprint
  if (!window.PublicKeyCredential) window.PublicKeyCredential = class PublicKeyCredential {
    static async isUserVerifyingPlatformAuthenticatorAvailable() { return true; }
    static async isConditionalMediationAvailable() { return false; }
  };

  // ---- the app is full screen by itself
  Element.prototype.requestFullscreen = async () => {};

  // ---- the screen stays on where a page asks for it
  const lock = {request: async () => { send("awake", {on: true}); const l = new EventTarget(); l.released = false; l.type = "screen"; l.release = async () => { l.released = true; send("awake", {on: false}); }; return l; }};
  Object.defineProperty(navigator, "wakeLock", {value: lock, configurable: true});

  // ---- PC sound: the app keeps it going in the background, with a notification to stop it
  document.addEventListener("pcspeaker", () => { if (window.Speaker) send("sound", {on: !!window.Speaker.on}); });
  addEventListener("load", () => { if (window.Speaker) send("sound", {on: !!window.Speaker.on}); });

  // ---- notifications come through Chrome (an app can't receive them this way), so that row leads there
  addEventListener("click", e => { if (e.target.closest && location.pathname === "/" && e.target.closest("#notify")) { e.preventDefault(); e.stopImmediatePropagation(); send("chrome"); } }, true);
  addEventListener("DOMContentLoaded", () => { const s = location.pathname === "/" && document.getElementById("nstate"); if (s) s.textContent = "Opens in Chrome: turn them on there"; });
})();
