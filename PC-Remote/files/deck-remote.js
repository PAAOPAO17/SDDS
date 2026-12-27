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

  // ---- when the session ends: back to the app, which asks for the fingerprint
  window.fetch = async (u, opt) => {
    const r = await real(u, opt);
    if (r.status === 401 && r.headers.get("X-PCR-Locked")) location.replace("/");
    return r;
  };
})();
