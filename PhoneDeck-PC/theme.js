// Shared by every page: themes (palettes.json), PC<->phone settings sync, page transitions, quick-nav menu, icons.
(function(){
const P=/*PAL*/{"midnight": ["Midnight", "#0e0f18", "#161824", "#202232", "#e8e9f3", "#9c9fb4", "#fb8e60"], "amoled": ["AMOLED", "#000000", "#0e0e0e", "#1b1b1b", "#ffffff", "#8b8b8b", "#22d3ee"], "sunset": ["Sunset", "#1a0f1f", "#2a1730", "#3a2040", "#fde8e0", "#c4a3b0", "#fb7185"], "ocean": ["Ocean", "#07161f", "#0d2530", "#143543", "#e0f2fe", "#8fb4c4", "#38bdf8"], "forest": ["Forest", "#0a1510", "#12241b", "#1b3428", "#e6f4ea", "#8fb09c", "#4ade80"], "mocha": ["Mocha", "#1c1512", "#2a201b", "#3a2d26", "#f3e9e2", "#b5a398", "#e0a96d"], "lavender": ["Lavender", "#15121f", "#211c33", "#2e2748", "#ece8ff", "#a69fc9", "#c084fc"], "synth": ["Synthwave", "#120a24", "#1d1038", "#2b1a52", "#f5e9ff", "#b79bd9", "#ff4fd8"], "paper": ["Paper", "#f6f4ef", "#ffffff", "#ebe7de", "#1f2430", "#6b7280", "#2563eb"]}/*PAL*/;
const root=document.documentElement;
const ls=k=>{try{return localStorage[k]}catch(e){}},cache=(k,v)=>{try{v==null?localStorage.removeItem(k):localStorage[k]=v}catch(e){}};
const S={theme:ls("theme")||"midnight",accent:ls("accent")||null,artAccent:ls("artAccent")!=="false",lyricStyle:ls("lyricStyle")||"auto",stageLook:ls("stageLook")||"classic",lyricOffsets:{},lyricLead:+(ls("lyricLead")||0.1),haptics:ls("haptics")!=="false",hapticMs:+(ls("hapticMs")||14),wallpaper:ls("wallpaper")||"",wallDim:+(ls("wallDim")||45),wallBlur:+(ls("wallBlur")||0),features:{}};
const lum=h=>{const n=parseInt(h.slice(1),16);return(.299*(n>>16)+.587*(n>>8&255)+.114*(n&255))/255};
let SD=ls("superDark")==="1";   // super dark: pure black, near-black surfaces, softer text, dimmed accent, no glow/wallpaper; works on top of any theme
const pal=()=>{const p=P[S.theme]||P.midnight||Object.values(P)[0];return SD?[p[0],"#000000","#070707","#101010","#c4c4c4","#686868",p[6]]:p};
const dimc=h=>{const n=parseInt(h.slice(1),16),f=.78;return"#"+[n>>16,n>>8&255,n&255].map(v=>Math.round(v*f).toString(16).padStart(2,"0")).join("")};
function paint(h){if(SD&&/^#[0-9a-f]{6}$/i.test(h))h=dimc(h);root.style.setProperty("--accent",h);root.style.setProperty("--on",lum(h)>.6?"#111":"#fff")}
function native(){const N=window.PhoneDeckNative,p=pal();if(N&&N.setPalette)try{N.setPalette([p[1],p[2],p[4],p[5],S.accent||p[6]].join(","))}catch(e){}
  if(N&&N.setHaptics)try{N.setHaptics(!!S.haptics)}catch(e){}}
function wall(){let w=document.getElementById("pd-wall");
  if(!S.wallpaper||/^\/(music|edit)/.test(location.pathname)){w&&w.remove();root.classList.remove("pd-wall");return}
  if(!document.getElementById("pd-wall-css")){const c=document.createElement("style");c.id="pd-wall-css";c.textContent="html.pd-wall body{background:transparent!important}";document.head.append(c)}
  if(!w){w=document.createElement("div");w.id="pd-wall";document.documentElement.append(w)}
  const d=(S.wallDim==null?45:S.wallDim)/100,b=+S.wallBlur||0;
  w.style.cssText=`position:fixed;inset:0;z-index:-1;pointer-events:none;background:linear-gradient(rgba(0,0,0,${d}),rgba(0,0,0,${d})),url(/wallpaper/${S.wallpaper}) center/cover no-repeat;filter:blur(${b}px);transform:scale(${b?1.1:1})`;
  root.classList.add("pd-wall")}
function vars(){const p=pal();window.__sk&&__sk();["bg","s1","s2","text","muted"].forEach((n,i)=>root.style.setProperty("--"+n,p[i+1]));
  root.style.colorScheme=lum(p[1])>.5?"light":"dark";const n=parseInt(p[4].slice(1),16);root.style.setProperty("--dim",`rgba(${n>>16},${n>>8&255},${n&255},.34)`);paint(S.accent||p[6]);wall()}
function save(patch){Object.assign(S,patch);for(const k in patch)if(patch[k]===null||typeof patch[k]!=="object")cache(k,patch[k]);
  fetch("/api/settings",{method:"POST",body:JSON.stringify(patch)}).catch(()=>{})}
window.setAccent=(h,temp)=>{paint(h);if(!temp){save({accent:h});native()}};
window.PD={settings:()=>S,save};
 
const SDCSS="html.sd body{background:#000!important}html.sd #pd-wall,html.sd #glow,html.sd #shade{display:none!important}html.sd *{text-shadow:none!important}html.sd .key,html.sd .wd{opacity:.78}html.sd body[data-m=stage] #stage,html.sd body[data-m=amb] #stage{opacity:.78}";
function applySd(){root.classList.toggle("sd",SD);let e=document.getElementById("pd-sd");if(SD&&!e){e=document.createElement("style");e.id="pd-sd";e.textContent=SDCSS;document.head.append(e)}if(!SD&&e)e.remove()}
window.superDark=()=>SD;
window.setSuperDark=v=>{SD=!!v;cache("superDark",SD?"1":"0");applySd();vars();native();document.dispatchEvent(new CustomEvent("pdsettings",{detail:S}))};
const M="html[data-ui=minimal]";
const MINCSS=`${M} *{animation:none!important;transition-duration:.1s!important;box-shadow:none!important;text-shadow:none!important;-webkit-backdrop-filter:none!important;backdrop-filter:none!important}
${M} button{background-image:none!important}
${M} #pd-wall,${M} #glow,${M} #shade{display:none!important}${M}.pd-wall body{background:var(--bg)!important}
${M} .key{background:var(--s1)!important;color:var(--text);border-radius:14px;gap:6px;box-shadow:inset 0 -3px 0 var(--c,var(--s2))!important}
${M} .key:active{background:var(--s2)!important;transform:none;filter:none}
${M} .lb{font-size:12.5px;font-weight:600}${M} .ic{font-size:clamp(26px,7vmin,38px)}${M} .ic-img{border-radius:10px}
${M} #grid{gap:10px}
${M} #tabs button{padding:8px 12px;border-radius:0}${M} #tabs button.on{background:none;color:var(--text);box-shadow:inset 0 -2px 0 var(--accent)!important}
${M} #volbar,${M} #mini,${M} .wd,${M} .it,${M} .r,${M} #sheet,${M} #fm>div,${M} #pair{border-radius:14px}
${M} #off{background:#000d}${M} #off span{border-radius:12px}
${M} .wd{background:none;padding:6px}
${M} #cover{border-radius:16px}${M} .bt #pp{width:64px;height:64px;font-size:32px}
${M} .seg,${M} #bar #tog{background:var(--s1)}${M} #lyr p.on{filter:none}
${M} #fab{background:var(--s1);opacity:.5}${M} #fm{border-radius:14px}
${M} .ok{box-shadow:none}`;
let UI=["minimal","classic"].includes(ls("uiMode"))?ls("uiMode"):"glass";   // glass (default), classic = the original colourful tiles, minimal
function applyUi(){if(UI==="minimal"){root.dataset.ui="minimal";if(!document.getElementById("pd-min")){const s=document.createElement("style");s.id="pd-min";s.textContent=MINCSS;document.head.append(s)}}
  else{root.dataset.ui=UI;const s=document.getElementById("pd-min");s&&s.remove()}skin()}
 
// ---- themed skins: some palettes also change the SHAPE of the interface (original angular / tech styling, no logos or characters)
const CH=n=>`polygon(${n}px 0,100% 0,100% calc(100% - ${n}px),calc(100% - ${n}px) 100%,0 100%,0 ${n}px)`,OC=n=>`polygon(${n}px 0,calc(100% - ${n}px) 0,100% ${n}px,100% calc(100% - ${n}px),calc(100% - ${n}px) 100%,${n}px 100%,0 calc(100% - ${n}px),0 ${n}px)`;
const HEX="url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='56' height='97' viewBox='0 0 56 97'%3E%3Cpath d='M28 0l28 16v32L28 64 0 48V16zM28 64v33M0 48v32M56 48v32' fill='none' stroke='%236dff3a' stroke-opacity='.08'/%3E%3C/svg%3E\")";
const SKIN={
gotham:`.G body{background-image:radial-gradient(120% 55% at 50% -12%,#f5c5181c,transparent 62%),repeating-linear-gradient(135deg,#ffffff06 0 2px,transparent 2px 16px)}
.G #tabs button{border-radius:0;clip-path:polygon(8px 0,100% 0,calc(100% - 8px) 100%,0 100%);text-transform:uppercase;letter-spacing:.1em;font-weight:800;font-size:13px;padding:8px 18px}
.G #tabs button.on{background:var(--accent);color:var(--on)}
.G .key{border-radius:0!important;clip-path:${CH(14)};background:linear-gradient(160deg,#21252c,#0c0e11)!important;box-shadow:inset 0 3px 0 var(--accent),inset 5px 0 0 var(--c,transparent)!important}
.G .key:active{background:linear-gradient(160deg,#2f343d,#15181d)!important;transform:scale(.97)}
.G .lb{text-transform:uppercase;letter-spacing:.1em;font-size:11.5px;font-weight:800}.G #clock{letter-spacing:.14em}
.G #volbar,.G #mini{border-radius:0;clip-path:${CH(12)};background:#111317}
.G #fab{border-radius:0;clip-path:${CH(10)}}.G #fm{border-radius:0;clip-path:${CH(12)}}`,
alienhero:`.A body{background-image:${HEX};background-size:56px 97px}
.A #tabs button{border:2px solid transparent;font-weight:800;font-style:italic}.A #tabs button.on{border-color:var(--accent);background:#6dff3a1f;color:var(--accent)}
.A .key{border-radius:0!important;clip-path:${OC(18)};background:radial-gradient(circle at 50% 30%,#18381c,#060c06 75%)!important;box-shadow:inset 0 0 0 2px var(--accent),inset 0 0 26px #6dff3a2e!important}
.A .key:active{background:radial-gradient(circle at 50% 30%,#2a6a31,#0a160a 75%)!important;transform:scale(.97)}
.A .ic{filter:drop-shadow(0 0 7px #6dff3a80)}.A .lb{font-weight:800;font-style:italic;letter-spacing:.04em;text-transform:uppercase;font-size:12px}
.A #volbar,.A #mini{border-radius:20px;box-shadow:inset 0 0 0 2px #6dff3a4d}
.A #fab{box-shadow:inset 0 0 0 2px var(--accent)}`};
const SKEY={gotham:"G",alienhero:"A"};
function skin(){const k=UI==="minimal"?null:SKEY[S.theme],old=document.getElementById("pd-skin");
  if(!k){old&&old.remove();delete root.dataset.skin;return}
  if(root.dataset.skin===k&&old)return;
  root.dataset.skin=k;const s=old||document.createElement("style");s.id="pd-skin";
  s.textContent=SKIN[S.theme].replace(/\.[GA] /g,`html[data-skin=${k}] `);if(!old)document.head.append(s)}
window.setTheme=k=>{save({theme:k,accent:null});vars();native()};
window.uiMode=()=>UI;
window.setUiMode=m=>{UI=["minimal","classic"].includes(m)?m:"glass";cache("uiMode",UI);applyUi();document.dispatchEvent(new CustomEvent("pduimode",{detail:UI}))};
window.__sk=skin;applyUi();applySd();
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
@keyframes pdHome{from{opacity:0;transform:scale(1.07) translateY(-3%)}to{opacity:1;transform:none}}
@keyframes pdToIdle{from{opacity:0;transform:scale(1.06)}to{opacity:1;transform:none}}
@keyframes pdFromIdle{from{opacity:0;transform:scale(.9)}to{opacity:1;transform:none}}
html[data-enter=fwd] body{animation:pdFwd .28s cubic-bezier(.2,.8,.2,1) both}
html[data-enter=back] body{animation:pdBack .28s cubic-bezier(.2,.8,.2,1) both}
html[data-enter=fade] body{animation:pdFade .22s ease-out both}
html[data-enter=down] body{animation:pdHome .3s cubic-bezier(.2,.8,.2,1) both}
html[data-enter=toidle] body{animation:pdToIdle .5s cubic-bezier(.2,.7,.2,1) both}
html[data-enter=fromidle] body{animation:pdFromIdle .3s cubic-bezier(.2,.8,.2,1) both}
body.leaving{transition:opacity .15s ease-in,transform .15s ease-in;opacity:0;will-change:opacity,transform}
body.l-fwd{transform:translateX(-7%)}body.l-back{transform:translateX(7%)}
body.l-down{transition-duration:.16s;transform:translateY(16%) scale(.9)}
body.l-toidle{transition-duration:.3s;transform:scale(.9)}
body.l-fromidle{transition-duration:.2s;transform:scale(1.1)}`;
document.head.append(css);
const ORDER=["/","/music","/files","/tv","/edit"];
window.go=(url,kind)=>{const from=location.pathname,to=url.split("?")[0];let k=kind||"fade";
  if(kind){}else if(to==="/idle")k="toidle";else if(from==="/idle")k="fromidle";
  else{const a=ORDER.indexOf(from),b=ORDER.indexOf(to);if(a>=0&&b>=0)k=b>a?"fwd":"back"}
  try{sessionStorage.pdEnter=k}catch(e){}
  document.body.classList.add("leaving","l-"+k);const up=reach();   // check the PC while the animation plays, not after it
  setTimeout(async()=>{if(await up)location.href=url;else{document.body.classList.remove("leaving","l-"+k);waitPc(url)}},k==="toidle"?400:k==="down"?200:210)};
// PC off / still booting / USB link not back yet: never navigate into a black error page; wait, then open
const reach=async()=>{try{const c=new AbortController(),t=setTimeout(()=>c.abort(),2500);const r=await fetch("/api/sync",{cache:"no-store",signal:c.signal});clearTimeout(t);return r.ok}catch(e){return false}};
function waitPc(url){if(document.getElementById("pd-wait"))return;const o=document.createElement("div");o.id="pd-wait";
  o.style.cssText="position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,.86);color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;font:700 18px system-ui";
  o.innerHTML="<div>Waiting for the PC…</div><div style='font:400 13px system-ui;opacity:.7'>It opens by itself when the PC is back · tap to cancel</div>";document.body.append(o);
  const t=setInterval(async()=>{if(await reach()){clearInterval(t);location.href=url}},1500);o.onclick=()=>{clearInterval(t);o.remove()}}
// ---- slide down to leave an app and go home: pull the page down from anywhere that doesn't scroll, or from the top strip of the screen
(()=>{const P=location.pathname;if(P==="/"||P==="/idle")return;let x0,y0,m,on,B=document.body;
const scrolled=el=>{for(;el&&el.nodeType===1;el=el.parentElement){const o=getComputedStyle(el).overflowY;if((o==="auto"||o==="scroll"||el===document.documentElement)&&el.scrollHeight>el.clientHeight+2&&el.scrollTop>0)return true}return false};
addEventListener("touchstart",e=>{B=document.body;m=0;on=0;if(e.touches.length!==1||e.target.closest("input,select,textarea,.pdv,[data-noswipe]")){x0=null;return}
 const t=e.touches[0];x0=t.clientX;y0=t.clientY;if(scrolled(e.target)&&y0>innerHeight*.28)x0=null},{passive:true});
addEventListener("touchmove",e=>{if(x0==null)return;const t=e.touches[0],dx=t.clientX-x0,dy=t.clientY-y0;
 if(!m){if(Math.abs(dx)<12&&Math.abs(dy)<12)return;m=1;on=dy>0&&dy>Math.abs(dx)*1.4;if(!on){x0=null;return}}
 if(!on)return;if(e.cancelable)e.preventDefault();B.style.transition="none";B.style.transform=`translateY(${dy*.55}px) scale(${1-Math.min(dy/1800,.07)})`;B.style.opacity=1-Math.min(dy/900,.4)},{passive:false});
const end=e=>{if(x0==null||!on){x0=null;return}const dy=(e.changedTouches?e.changedTouches[0].clientY:y0)-y0;x0=null;B.style.transition="";B.style.transform="";B.style.opacity="";
 if(dy>110)go("/","down");else B.animate([{transform:`translateY(${dy*.55}px)`},{transform:"none"}],{duration:260,easing:"cubic-bezier(.2,1.4,.4,1)"})};
addEventListener("touchend",end);addEventListener("touchcancel",end)})();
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
// one line-icon set for the deck tiles and the menu, instead of the emoji the phone draws; an emoji without a drawing here stays an emoji
const GL={"📺":'<rect x="3" y="7" width="18" height="13" rx="2.5"/><path d="M8 3l4 4 4-4"/>',"🎵":'<path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
"🗂️":'<path d="M7 8V6a2 2 0 0 1 2-2h3l2 2h5a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-2"/><path d="M3 10a2 2 0 0 1 2-2h3l2 2h5a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',"📁":'<path d="M3 7a2 2 0 0 1 2-2h4l2.5 2.5H19a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
"⏯️":'<path d="M4 6v12l8-6z" fill="currentColor"/><path d="M16 6v12M20 6v12"/>',"📸":'<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3.2"/>',
"🔒":'<rect x="5" y="11" width="14" height="9.5" rx="2.5"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11"/>',"🔊":'<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 0 1 0 6M18.3 6.3a8 8 0 0 1 0 11.4"/>',
"🧩":'<rect x="4" y="4" width="7" height="7" rx="2"/><rect x="4" y="13" width="7" height="7" rx="2"/><rect x="13" y="13" width="7" height="7" rx="2"/><path d="M16.5 4v7M13 7.5h7"/>',"🏠":'<path d="M4 11l8-7 8 7v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M10 20v-6h4v6"/>',
"🌙":'<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/>',"✏️":'<path d="M4 20l1-4.5L16.5 4a2 2 0 0 1 2.8 0l.7.7a2 2 0 0 1 0 2.8L8.5 19z"/><path d="M14.5 6l3.5 3.5"/>',"◐":'<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>',
"●":'<circle cx="12" cy="12" r="8.5" fill="currentColor"/>',"📳":'<rect x="8" y="4" width="8" height="16" rx="2"/><path d="M4.5 9v6M19.5 9v6"/>',"🎨":'<path d="M12 3.5a8.5 8.5 0 0 0 0 17c1.6 0 2-1.1 1.6-2.2-.5-1.4.3-2.8 2-2.8H18a2.5 2.5 0 0 0 2.5-2.7A8.6 8.6 0 0 0 12 3.5z"/><circle cx="8" cy="11" r=".8"/><circle cx="11" cy="7.5" r=".8"/><circle cx="15.5" cy="8.5" r=".8"/>'};
window.glyph=e=>{const p=GL[e]||GL[e+"\uFE0F"]||GL[String(e||"").replace("\uFE0F","")];return p?'<svg class="gl" viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+p+'</svg>':""};
// Fingerprint or face from the phone app. Resolves true only when the phone confirmed it; with no phone app / no screen lock it is false (a locked button stays locked).
let _au=0,_ap={},_al=0;
window.PD.auth=(title)=>new Promise(res=>{
  if(Date.now()-_al<15000)return res(true);   // one fingerprint covers the next presses for 15 s
  const N=window.PhoneDeckNative;
  if(!N||!N.authAvailable){toast("The phone app is the old version: install the new APK to use fingerprint / face");return res(false)}
  if(!N.authAvailable()){toast("No fingerprint or face is set up on the phone: check Settings > Security");return res(false)}
  const id=String(++_au);_ap[id]=res;
  window.__pdAuth=(i,ok)=>{const r=_ap[i];delete _ap[i];if(ok)_al=Date.now();r&&r(!!ok)};
  try{N.authenticate(id,title||"Confirm it's you")}catch(e){delete _ap[id];res(false)}
});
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
if(window.PhoneDeckNative){const s=document.createElement("script");s.src="/x/speaker.js";document.head.append(s)}   // two phones as speakers, in time
// ---- PC <-> phone sync: settings, layout and even updated pages show up live
let ver=null;
async function pull(){try{const s=await(await fetch("/api/settings")).json();if(s.error)return;
  Object.assign(S,s);["theme","accent","artAccent","lyricStyle","stageLook","lyricLead","haptics","hapticMs","wallpaper","wallDim","wallBlur"].forEach(k=>cache(k,S[k]));vars();native();loadFeat();
  document.dispatchEvent(new CustomEvent("pdsettings",{detail:S}))}catch(e){}}
let pT=0;
async function poll(){if(pT&&Date.now()-pT<6000)return;pT=Date.now();try{const v=await(await fetch("/api/sync")).json();
  if(!ver)pull();
  else{if(v.settings!==ver.settings)pull();
    if(v.assets!==ver.assets){toast("Updating…");setTimeout(()=>location.reload(),700)}
    if(v.config!==ver.config||v.widgets!==ver.widgets)document.dispatchEvent(new CustomEvent("pdsync",{detail:v}))}
  ver=v}catch(e){}pT=0}
setInterval(()=>{if(!document.hidden)poll()},2000);poll();
if(location.pathname==="/idle")return;
const BASE=[["/","🏠","Deck",""],["/music","🎵","Music","music"],["/files","🗂️","Files","files"],["/tv","📺","TV","tv"],["/idle","🌙","Idle screen","idle"]];
const navItems=()=>[...BASE.filter(n=>!n[3]||featureOn(n[3])),...FEAT.filter(f=>!f.builtin&&f.path&&f.on).map(f=>[f.path,f.icon||"🧩",f.label]),["/edit","✏️","Edit deck"]];
document.addEventListener("DOMContentLoaded",()=>{
  const st=document.createElement("style");
  st.textContent=`#fab{position:fixed;right:max(env(safe-area-inset-right),12px);bottom:max(env(safe-area-inset-bottom),12px);z-index:50;width:44px;height:44px;border-radius:50%;border:0;background:var(--s2);color:var(--text);font-size:22px;line-height:1;opacity:.3;transition:opacity .3s,transform .3s;box-shadow:0 4px 14px #0005}
#fm{position:fixed;right:max(env(safe-area-inset-right),12px);bottom:calc(max(env(safe-area-inset-bottom),12px) + 54px);z-index:50;background:var(--s1);color:var(--text);border-radius:18px;padding:6px;display:none;box-shadow:0 12px 40px #000a;min-width:190px;max-height:70vh;overflow:auto;font:15px system-ui;transform-origin:bottom right;animation:fmIn .2s cubic-bezier(.2,.8,.2,1)}
#fm a>span,#fm button>span{width:22px;font-size:20px;line-height:1;display:flex;justify-content:center;flex:none;color:var(--muted)}#fm button{justify-content:flex-start}#tp{grid-column:1/-1}
@media (orientation:landscape) and (max-height:520px){#fm{grid-template-columns:1fr 1fr;width:min(440px,78vw);max-height:calc(100vh - 84px)}#fm a,#fm>button{padding:10px 12px}#fm #tp .g{grid-template-columns:repeat(5,1fr)}}
@keyframes fmIn{from{opacity:0;transform:scale(.85) translateY(10px)}to{opacity:1;transform:none}}
#fm a,#fm button{display:flex;gap:12px;align-items:center;width:100%;padding:12px 14px;border:0;border-radius:12px;background:none;color:var(--text);text-decoration:none;font:inherit;text-align:left}
#fm a:active,#fm button:active{background:var(--s2)}
#tp{padding:10px 8px 4px;display:none}
#tp .g{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
#tp .sw{border:2px solid transparent;border-radius:12px;padding:8px 4px;font-size:11px;text-align:center;width:auto;display:block}
#tp .sw i{display:block;height:14px;border-radius:7px;margin-bottom:5px}#tp .sw.on{border-color:var(--accent)}
#tp label{display:flex;justify-content:space-between;align-items:center;margin-top:10px;font-size:13px}`;
  document.head.append(st);
  const fab=document.createElement("button");fab.id="fab";fab.setAttribute("aria-label","Menu");fab.textContent="⋯";
  const fm=document.createElement("div");fm.id="fm";document.body.append(fab,fm);
  let open=false,t;
  const wake=()=>{fab.style.opacity=".85";clearTimeout(t);t=setTimeout(()=>{if(!open)fab.style.opacity=""},3000)};
  document.addEventListener("touchstart",wake,{passive:true});wake();
  function menu(){
    fm.innerHTML=navItems().filter(n=>n[0]!==location.pathname).map(n=>`<a href="${n[0]}"><span>${glyph(n[1])||n[1]}</span>${n[2]}</a>`).join("")+
      (featureOn("audio")?'<button id="pa"><span>'+glyph("🔊")+'</span>Phone speaker: '+(phoneAudioOn()?"On":"Off")+'</button>':'')+'<button id="ui"><span>'+glyph("◐")+'</span>Interface: '+(UI==="minimal"?"Minimal":UI==="classic"?"Original":"Glass")+'</button><button id="sd"><span>'+glyph("●")+'</span>Super dark: '+(SD?"On":"Off")+'</button><button id="hv"><span>'+glyph("📳")+'</span>Vibration: '+(S.haptics?"On":"Off")+'</button><button id="thm"><span>'+glyph("🎨")+'</span>Theme &amp; colors</button><div id="tp"></div>';
    fm.querySelectorAll("a").forEach(a=>a.onclick=e=>{e.preventDefault();go(a.getAttribute("href"))});
    const pa=fm.querySelector("#pa");if(pa)pa.onclick=async()=>{await togglePhoneAudio();menu()};
    fm.querySelector("#ui").onclick=()=>{setUiMode({glass:"classic",classic:"minimal",minimal:"glass"}[UI]);menu()};
    fm.querySelector("#sd").onclick=()=>{setSuperDark(!SD);menu()};
    fm.querySelector("#hv").onclick=()=>{save({haptics:!S.haptics});native();buzz(20);menu()};
    fm.querySelector("#thm").onclick=()=>{const p=fm.querySelector("#tp");p.style.display=p.style.display==="block"?"none":"block";if(p.style.display==="block"){themes(p);p.scrollIntoView({block:"nearest"})}}}
  function themes(p){
    p.innerHTML='<div class=g>'+Object.entries(P).map(([k,v])=>`<button class="sw ${k===S.theme?"on":""}" data-k=${k} style="color:${v[4]};background:${v[1]}"><i style="background:${v[6]}"></i>${v[0]}</button>`).join("")+
    `</div><label>Accent <input type=color id=ac value="${S.accent||pal()[6]}"></label>
     <label>Album-art accent <input type=checkbox id=aa ${S.artAccent?"checked":""}></label>`;
    p.querySelectorAll(".sw").forEach(e=>e.onclick=()=>{save({theme:e.dataset.k,accent:null});vars();native();themes(p)});
    p.querySelector("#ac").oninput=e=>setAccent(e.target.value);
    p.querySelector("#aa").onchange=e=>save({artAccent:e.target.checked})}
  fab.onclick=()=>{open=!open;if(open){menu();fm.style.display="grid";fab.style.opacity="1";fab.textContent="✕";fab.style.transform="rotate(90deg)"}else{fm.style.display="none";fab.textContent="⋯";fab.style.transform="";wake()}};
  document.addEventListener("click",e=>{if(open&&!fm.contains(e.target)&&e.target!==fab)fab.click()});
});
})();
 
// PC lock screen (Lock PC button): while the PC is locked the phone shows an Unlock button that asks for fingerprint / face.
(function(){var off=0,el=null,busy=0;
function show(on){if(!on){if(el){el.remove();el=null}return}
 if(el)return;el=document.createElement("div");el.id="pd-lk";
 el.style.cssText="position:fixed;inset:0;z-index:99999;background:#000;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;color:#e8ecf4;font:600 20px system-ui,sans-serif";
 el.innerHTML='<svg width="54" height="54" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg><div>PC locked</div><button style="all:unset;padding:12px 26px;border-radius:14px;background:rgba(255,255,255,.1);font-size:16px">Unlock with fingerprint / face</button>';
 el.querySelector("button").onclick=function(){if(busy)return;busy=1;PD.auth("Unlock PC").then(function(ok){busy=0;if(ok)fetch("/api/x/lockpc?act=unlock",{method:"POST",headers:{"X-PhoneDeck":"1"}}).then(function(){show(false)}).catch(function(){})})};
 document.body.appendChild(el)}
var lT=0;function tick(){if(off||document.hidden||!window.PD||lT&&Date.now()-lT<6000)return;lT=Date.now();fetch("/api/x/lockpc?act=state",{cache:"no-store"}).then(function(r){if(r.status==404){off=1;return}return r.json()}).then(function(j){if(j)show(!!j.locked)}).catch(function(){}).then(function(){lT=0})}
setInterval(tick,2500)})();
// The songs that were played, in order, for the cover slider of the music player: the one before, and the one that follows.
// Windows and the browser do not say what comes next, so "next" is what followed this song last time (or the song you just went back from). Unknown = nothing is claimed.
window.pdSongs=(function(){var G=function(k,d){try{return JSON.parse(localStorage[k])||d}catch(e){return d}},P=function(k,v){try{localStorage[k]=JSON.stringify(v)}catch(e){}};
var D=G("pdSeq",0),C=G("pdCovs",0),seen=0,got="",backAt=0;if(!D||!Array.isArray(D.h)||!Array.isArray(D.n))D={h:[],n:[],t:0};if(!Array.isArray(C))C=[];try{localStorage.removeItem("pdCov");localStorage.removeItem("pdRec")}catch(e){}
var next=function(k){var x=D.n.find(function(p){return p[0]===k});return x?x[1]:""},learn=function(a,b){if(a!==b)D.n=[[a,b]].concat(D.n.filter(function(p){return p[0]!==a})).slice(0,300)};
var tell=function(dir){document.dispatchEvent(new CustomEvent("pdsongs",{detail:dir}))};
var U={key:""},qK="",qT=0;      // the player's real queue, when the browser extension sends it (ext/upnext.py)
function queue(k,now){if(k!==qK){qK=k;qT=0}if(now-qT<(U.key===k?2500:600))return;qT=now;fetch("/api/x/upnext",{cache:"no-store"}).then(function(r){return r.ok?r.json():{key:""}}).then(function(j){var o=JSON.stringify(U);U=j&&j.key?j:{key:""};if(JSON.stringify(U)!==o)tell(0)}).catch(function(){})}
function cover(s,k){var id=k+":"+s.artv;if(!s.art||got===id)return;got=id;var im=new Image();im.onload=function(){(window.requestIdleCallback||setTimeout)(function(){try{var c=document.createElement("canvas"),z=Math.min(im.width,im.height);c.width=c.height=200;c.getContext("2d").drawImage(im,(im.width-z)/2,(im.height-z)/2,z,z,0,0,200,200);
  localStorage["pdC:"+k]=c.toDataURL("image/jpeg",.76);C=[k].concat(G("pdCovs",[]).filter(function(x){return x!==k}));while(C.length>40)localStorage.removeItem("pdC:"+C.pop());P("pdCovs",C);tell(0)}catch(e){}},window.requestIdleCallback?{timeout:2500}:900)};im.src="/api/music/art?k="+s.id+"&v="+s.artv}
return{see:function(s){if(!s||!s.active)return;var k=s.key||s.id,now=Date.now(),a=D.h[D.h.length-1],dir=0;if(!k)return;
  if(k!==a){var p=D.h[D.h.length-2],pressed=now-backAt<8000;
    if(a&&now-D.t>20000)D.h.push(k);                         // nobody was watching for a while: other songs may have played in between, so learn nothing
    else if(a&&(pressed||k===p&&next(k)===a)){learn(k,a);D.h.pop();if(k!==p)D.h=[k];dir=-1}
    else{if(a){learn(a,k);dir=1}D.h.push(k)}
    D.h=D.h.slice(-30);D.t=now;seen=now;backAt=0;P("pdSeq",D);tell(dir)}
  else{D.t=now;if(now-seen>5000){seen=now;P("pdSeq",D)}}
  cover(s,k);queue(k,now)},
 back:function(){backAt=Date.now()},
 // [before, next, the one after that]: picture (or "") and names
 around:function(k){var i=D.h.lastIndexOf(k),f=function(x){var c="";try{c=x&&localStorage["pdC:"+x]||""}catch(e){}return{img:c,t:"",a:""}},g=function(x){return x?{img:x.img?"/api/x/upnext?art="+x.id:"",t:x.t,a:x.a}:{img:"",t:"",a:""}};
  if(U.key===k){var p=g(U.prev);return[p.img?p:f(i>0?D.h[i-1]:""),g(U.next[0]),g(U.next[1])]}
  return[f(i>0?D.h[i-1]:""),f(next(k)),f(next(next(k)))]}}})();
// Hand control (pages/handcontrol.js): loaded on every page while it is switched on in Hand control. Its own page loads it by itself.
(function(){try{if(location.pathname!=="/x/handcontrol"&&JSON.parse(localStorage.pdHand||"{}").on){var s=document.createElement("script");s.src="/x/handcontrol.js";document.head.append(s)}}catch(e){}})();
 