// Shared by every page: themes (palettes.json), PC<->phone settings sync, page transitions, quick-nav menu, icons.
(function(){
const P=/*PAL*/{"midnight": ["Midnight", "#0b0f19", "#161c2b", "#222a3c", "#e5e7eb", "#9ca3af", "#818cf8"], "amoled": ["AMOLED", "#000000", "#0e0e0e", "#1b1b1b", "#ffffff", "#8b8b8b", "#22d3ee"], "sunset": ["Sunset", "#1a0f1f", "#2a1730", "#3a2040", "#fde8e0", "#c4a3b0", "#fb7185"], "ocean": ["Ocean", "#07161f", "#0d2530", "#143543", "#e0f2fe", "#8fb4c4", "#38bdf8"], "forest": ["Forest", "#0a1510", "#12241b", "#1b3428", "#e6f4ea", "#8fb09c", "#4ade80"], "mocha": ["Mocha", "#1c1512", "#2a201b", "#3a2d26", "#f3e9e2", "#b5a398", "#e0a96d"], "lavender": ["Lavender", "#15121f", "#211c33", "#2e2748", "#ece8ff", "#a69fc9", "#c084fc"], "synth": ["Synthwave", "#120a24", "#1d1038", "#2b1a52", "#f5e9ff", "#b79bd9", "#ff4fd8"], "paper": ["Paper", "#f6f4ef", "#ffffff", "#ebe7de", "#1f2430", "#6b7280", "#2563eb"]}/*PAL*/;
const root=document.documentElement;
const ls=k=>{try{return localStorage[k]}catch(e){}},cache=(k,v)=>{try{v==null?localStorage.removeItem(k):localStorage[k]=v}catch(e){}};
const S={theme:ls("theme")||"midnight",accent:ls("accent")||null,artAccent:ls("artAccent")!=="false",lyricStyle:ls("lyricStyle")||"auto",lyricOffsets:{},lyricLead:0.1,haptics:ls("haptics")!=="false",hapticMs:+(ls("hapticMs")||14),features:{}};
const lum=h=>{const n=parseInt(h.slice(1),16);return(.299*(n>>16)+.587*(n>>8&255)+.114*(n&255))/255};
const pal=()=>P[S.theme]||P.midnight||Object.values(P)[0];
function paint(h){root.style.setProperty("--accent",h);root.style.setProperty("--on",lum(h)>.6?"#111":"#fff")}
function native(){const N=window.PhoneDeckNative,p=pal();if(N&&N.setPalette)try{N.setPalette([p[1],p[2],p[4],p[5],S.accent||p[6]].join(","))}catch(e){}
  if(N&&N.setHaptics)try{N.setHaptics(!!S.haptics)}catch(e){}}
function vars(){const p=pal();["bg","s1","s2","text","muted"].forEach((n,i)=>root.style.setProperty("--"+n,p[i+1]));
  root.style.colorScheme=lum(p[1])>.5?"light":"dark";const n=parseInt(p[4].slice(1),16);root.style.setProperty("--dim",`rgba(${n>>16},${n>>8&255},${n&255},.34)`);paint(S.accent||p[6])}
function save(patch){Object.assign(S,patch);for(const k in patch)if(patch[k]===null||typeof patch[k]!=="object")cache(k,patch[k]);
  fetch("/api/settings",{method:"POST",body:JSON.stringify(patch)}).catch(()=>{})}
window.setAccent=(h,temp)=>{paint(h);if(!temp){save({accent:h});native()}};
window.PD={settings:()=>S,save};
vars();native();
// ---- vibration on every button press (switch in the menu or in Studio); and feature on/off switches
window.buzz=ms=>{if(!S.haptics)return;const m=ms||S.hapticMs||14;
  try{if(window.PhoneDeckNative&&PhoneDeckNative.vibrate)return PhoneDeckNative.vibrate(m)}catch(e){}
  try{navigator.vibrate&&navigator.vibrate(m)}catch(e){}};
document.addEventListener("pointerdown",e=>{const b=e.target.closest&&e.target.closest("button,a,.key,input[type=range]");if(b&&!b.disabled)buzz()},{passive:true});
let FEAT=[];window.featureOn=id=>(S.features||{})[id]!==false;window.featuresList=()=>FEAT;
async function loadFeat(){try{const j=await(await fetch("/api/features")).json();if(j.features){FEAT=j.features;document.dispatchEvent(new CustomEvent("pdfeatures"))}}catch(e){}}
// ---- page-enter animation (chosen by the page we just left)
try{const k=sessionStorage.pdEnter;if(k){root.dataset.enter=k;sessionStorage.removeItem("pdEnter");setTimeout(()=>delete root.dataset.enter,1200)}}catch(e){}
const css=document.createElement("style");
css.textContent=`@keyframes pdFwd{from{opacity:0;transform:translateX(8%)}to{opacity:1;transform:none}}
@keyframes pdBack{from{opacity:0;transform:translateX(-8%)}to{opacity:1;transform:none}}
@keyframes pdFade{from{opacity:0}to{opacity:1}}
@keyframes pdToIdle{from{opacity:0;transform:scale(1.1);filter:blur(12px)}to{opacity:1;transform:none;filter:none}}
@keyframes pdFromIdle{from{opacity:0;transform:scale(.9)}to{opacity:1;transform:none}}
html[data-enter=fwd] body{animation:pdFwd .4s cubic-bezier(.2,.8,.2,1) both}
html[data-enter=back] body{animation:pdBack .4s cubic-bezier(.2,.8,.2,1) both}
html[data-enter=fade] body{animation:pdFade .35s ease-out both}
html[data-enter=toidle] body{animation:pdToIdle .8s cubic-bezier(.2,.7,.2,1) both}
html[data-enter=fromidle] body{animation:pdFromIdle .5s cubic-bezier(.2,.8,.2,1) both}
body.leaving{transition:opacity .26s ease-in,transform .26s ease-in,filter .26s ease-in;opacity:0}
body.l-fwd{transform:translateX(-7%)}body.l-back{transform:translateX(7%)}
body.l-toidle{transition-duration:.45s;transform:scale(.88);filter:blur(10px)}
body.l-fromidle{transition-duration:.32s;transform:scale(1.14);filter:blur(8px)}`;
document.head.append(css);
const ORDER=["/","/music","/files","/tv","/edit"];
window.go=url=>{const from=location.pathname,to=url.split("?")[0];let k="fade";
  if(to==="/idle")k="toidle";else if(from==="/idle")k="fromidle";
  else{const a=ORDER.indexOf(from),b=ORDER.indexOf(to);if(a>=0&&b>=0)k=b>a?"fwd":"back"}
  try{sessionStorage.pdEnter=k}catch(e){}
  document.body.classList.add("leaving","l-"+k);
  setTimeout(()=>{location.href=url},k==="toidle"?440:250)};
// ---- icons
const svg=p=>'<svg viewBox="0 0 24 24" width="1em" height="1em" fill="currentColor">'+p+'</svg>';
const SPK='<path d="M4 9v6h4l5 5V4L8 9H4z"/>',ST='fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"';
window.ICON={
 play:svg('<path d="M8 5v14l11-7z"/>'),pause:svg('<path d="M6 5h4v14H6zM14 5h4v14h-4z"/>'),
 next:svg('<path d="M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z"/>'),prev:svg('<path d="M6 6h2v12H6zM9.5 12l8.5 6V6z"/>'),
 volDown:svg(SPK),volUp:svg(SPK+'<path d="M15.5 8.5a5 5 0 0 1 0 7M18 6a8.5 8.5 0 0 1 0 12" '+ST+'/>'),
 mute:svg(SPK+'<path d="M16 9.5l5 5m0-5l-5 5" '+ST+'/>'),
 back:svg('<path d="M15 5l-7 7 7 7" '+ST+' stroke-width="2.4" stroke-linejoin="round"/>'),
 lyrics:svg('<path d="M4 6h16M4 12h10M4 18h13" '+ST+' stroke-width="2.2"/>')};
function toast(t){let e=document.getElementById("pdt");if(!e){e=document.createElement("div");e.id="pdt";
  e.style.cssText="position:fixed;top:max(env(safe-area-inset-top),14px);left:50%;transform:translateX(-50%);background:var(--accent);color:var(--on);padding:10px 18px;border-radius:999px;font:600 14px system-ui;z-index:99;max-width:90vw;text-align:center";document.body.append(e)}
  e.textContent=t;e.style.display="block";clearTimeout(e.t);e.t=setTimeout(()=>e.style.display="none",2800)}
window.phoneAudioOn=()=>!!(window.PhoneDeckNative&&PhoneDeckNative.audioOn());
window.togglePhoneAudio=async()=>{const N=window.PhoneDeckNative;
  if(!N)return toast("Open the deck in the PhoneDeck phone app to use this");
  if(N.audioOn()){N.audioStop();toast("Phone speaker off")}
  else{let s;try{s=await(await fetch("/api/audio/status")).json()}catch(e){return toast("PC not reachable")}
    if(!s.ok)return toast(s.error||"Audio capture unavailable");N.audioStart();toast("🔊 PC audio is playing on the phone")}
  document.dispatchEvent(new Event("phoneaudio"))};
// ---- PC <-> phone sync: settings, layout and even updated pages show up live
let ver=null;
async function pull(){try{const s=await(await fetch("/api/settings")).json();if(s.error)return;
  Object.assign(S,s);["theme","accent","artAccent","lyricStyle","haptics","hapticMs"].forEach(k=>cache(k,S[k]));vars();native();loadFeat();
  document.dispatchEvent(new CustomEvent("pdsettings",{detail:S}))}catch(e){}}
async function poll(){try{const v=await(await fetch("/api/sync")).json();
  if(!ver)pull();
  else{if(v.settings!==ver.settings)pull();
    if(v.assets!==ver.assets){toast("Updating…");setTimeout(()=>location.reload(),700)}
    if(v.config!==ver.config||v.widgets!==ver.widgets)document.dispatchEvent(new CustomEvent("pdsync",{detail:v}))}
  ver=v}catch(e){}}
setInterval(poll,2000);poll();
if(location.pathname==="/idle")return;
const BASE=[["/","🏠","Deck",""],["/music","🎵","Music","music"],["/files","🗂️","Files","files"],["/tv","📺","TV","tv"],["/idle","🌙","Idle screen","idle"]];
const navItems=()=>[...BASE.filter(n=>!n[3]||featureOn(n[3])),...FEAT.filter(f=>!f.builtin&&f.path&&f.on).map(f=>[f.path,f.icon||"🧩",f.label]),["/edit","✏️","Edit deck"]];
document.addEventListener("DOMContentLoaded",()=>{
  const st=document.createElement("style");
  st.textContent=`#fab{position:fixed;right:max(env(safe-area-inset-right),12px);bottom:max(env(safe-area-inset-bottom),12px);z-index:50;width:44px;height:44px;border-radius:50%;border:0;background:var(--s2);color:var(--text);font-size:22px;line-height:1;opacity:.3;transition:opacity .3s,transform .3s;box-shadow:0 4px 14px #0005}
#fm{position:fixed;right:max(env(safe-area-inset-right),12px);bottom:calc(max(env(safe-area-inset-bottom),12px) + 54px);z-index:50;background:var(--s1);color:var(--text);border-radius:18px;padding:6px;display:none;box-shadow:0 12px 40px #000a;min-width:190px;max-height:70vh;overflow:auto;font:15px system-ui;transform-origin:bottom right;animation:fmIn .22s cubic-bezier(.2,.9,.3,1.2)}
@keyframes fmIn{from{opacity:0;transform:scale(.85) translateY(10px)}to{opacity:1;transform:none}}
#fm a,#fm button{display:flex;gap:12px;align-items:center;width:100%;padding:12px 14px;border:0;border-radius:12px;background:none;color:var(--text);text-decoration:none;font:inherit;text-align:left}
#fm a:active,#fm button:active{background:var(--s2)}
#tp{padding:10px 8px 4px;display:none}
#tp .g{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
#tp .sw{border:2px solid transparent;border-radius:12px;padding:8px 4px;font-size:11px;text-align:center;width:auto;display:block}
#tp .sw i{display:block;height:14px;border-radius:7px;margin-bottom:5px}#tp .sw.on{border-color:var(--accent)}
#tp label{display:flex;justify-content:space-between;align-items:center;margin-top:10px;font-size:13px}`;
  document.head.append(st);
  const fab=document.createElement("button");fab.id="fab";fab.textContent="⋯";
  const fm=document.createElement("div");fm.id="fm";document.body.append(fab,fm);
  let open=false,t;
  const wake=()=>{fab.style.opacity=".85";clearTimeout(t);t=setTimeout(()=>{if(!open)fab.style.opacity=""},3000)};
  document.addEventListener("touchstart",wake,{passive:true});wake();
  function menu(){
    fm.innerHTML=navItems().filter(n=>n[0]!==location.pathname).map(n=>`<a href="${n[0]}"><span>${n[1]}</span>${n[2]}</a>`).join("")+
      (featureOn("audio")?'<button id="pa"><span>🔊</span>Phone speaker: '+(phoneAudioOn()?"On":"Off")+'</button>':'')+'<button id="hv"><span>📳</span>Vibration: '+(S.haptics?"On":"Off")+'</button><button id="thm"><span>🎨</span>Theme &amp; colors</button><div id="tp"></div>';
    fm.querySelectorAll("a").forEach(a=>a.onclick=e=>{e.preventDefault();go(a.getAttribute("href"))});
    const pa=fm.querySelector("#pa");if(pa)pa.onclick=async()=>{await togglePhoneAudio();menu()};
    fm.querySelector("#hv").onclick=()=>{save({haptics:!S.haptics});native();buzz(20);menu()};
    fm.querySelector("#thm").onclick=()=>{const p=fm.querySelector("#tp");p.style.display=p.style.display==="block"?"none":"block";if(p.style.display==="block")themes(p)}}
  function themes(p){
    p.innerHTML='<div class=g>'+Object.entries(P).map(([k,v])=>`<button class="sw ${k===S.theme?"on":""}" data-k=${k} style="color:${v[4]};background:${v[1]}"><i style="background:${v[6]}"></i>${v[0]}</button>`).join("")+
    `</div><label>Accent <input type=color id=ac value="${S.accent||pal()[6]}"></label>
     <label>Album-art accent <input type=checkbox id=aa ${S.artAccent?"checked":""}></label>`;
    p.querySelectorAll(".sw").forEach(e=>e.onclick=()=>{save({theme:e.dataset.k,accent:null});vars();native();themes(p)});
    p.querySelector("#ac").oninput=e=>setAccent(e.target.value);
    p.querySelector("#aa").onchange=e=>save({artAccent:e.target.checked})}
  fab.onclick=()=>{open=!open;if(open){menu();fm.style.display="block";fab.style.opacity="1";fab.textContent="✕";fab.style.transform="rotate(90deg)"}else{fm.style.display="none";fab.textContent="⋯";fab.style.transform="";wake()}};
  document.addEventListener("click",e=>{if(open&&!fm.contains(e.target)&&e.target!==fab)fab.click()});
});
})();
