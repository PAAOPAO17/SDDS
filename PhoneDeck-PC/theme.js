// Shared by every page: themes (palettes.json), PC<->phone settings sync, page transitions, quick-nav menu, icons.
(function(){
const P=/*PAL*/{"midnight": ["Midnight", "#0e0f18", "#161824", "#202232", "#e8e9f3", "#9c9fb4", "#fb8e60"], "amoled": ["AMOLED", "#000000", "#0e0e0e", "#1b1b1b", "#ffffff", "#8b8b8b", "#22d3ee"], "sunset": ["Sunset", "#1a0f1f", "#2a1730", "#3a2040", "#fde8e0", "#c4a3b0", "#fb7185"], "ocean": ["Ocean", "#07161f", "#0d2530", "#143543", "#e0f2fe", "#8fb4c4", "#38bdf8"], "forest": ["Forest", "#0a1510", "#12241b", "#1b3428", "#e6f4ea", "#8fb09c", "#4ade80"], "mocha": ["Mocha", "#1c1512", "#2a201b", "#3a2d26", "#f3e9e2", "#b5a398", "#e0a96d"], "lavender": ["Lavender", "#15121f", "#211c33", "#2e2748", "#ece8ff", "#a69fc9", "#c084fc"], "synth": ["Synthwave", "#120a24", "#1d1038", "#2b1a52", "#f5e9ff", "#b79bd9", "#ff4fd8"], "paper": ["Paper", "#f6f4ef", "#ffffff", "#ebe7de", "#1f2430", "#6b7280", "#2563eb"]}/*PAL*/;
const root=document.documentElement;
const ls=k=>{try{return localStorage[k]}catch(e){}},cache=(k,v)=>{try{v==null?localStorage.removeItem(k):localStorage[k]=v}catch(e){}};
const S={theme:ls("theme")||"midnight",accent:ls("accent")||null,artAccent:ls("artAccent")!=="false",lyricStyle:ls("lyricStyle")||"auto",stageLook:ls("stageLook")||"classic",lyricOffsets:{},lyricLead:+(ls("lyricLead")||0.1),haptics:ls("haptics")!=="false",hapticMs:+(ls("hapticMs")||14),wallpaper:ls("wallpaper")||"",wallDim:+(ls("wallDim")||45),wallBlur:+(ls("wallBlur")||0),features:{}};
const lum=h=>{const n=parseInt(h.slice(1),16);return(.299*(n>>16)+.587*(n>>8&255)+.114*(n&255))/255};
let SD=ls("superDark")==="1";   // super dark: pure black, near-black surfaces, softer text, dimmed accent, no glow/wallpaper; works on top of any theme
// ---- the New look (black and white): a theme named "mono" (light) or "monodark". Its deck, idle screen and app pages live on one page, /x/mono; every other page takes its colours and letters
const MONO={mono:["New look, light","#ffffff","#f3f3f4","#e6e6e8","#0a0a0b","#66666b","#0a0a0b"],monodark:["New look, dark","#0a0a0b","#1b1b1d","#2b2b2e","#f7f7f8","#9d9da3","#f7f7f8"]};for(const k in MONO)P[k]=P[k]||MONO[k];
// the deck app always opens in the New look. Classic, once chosen, stays until the app is opened again. "1" = opened, the PC's settings not looked at yet
const ss=v=>{try{if(v!=null)sessionStorage.pdStart=v;return sessionStorage.pdStart}catch(e){return"0"}};if(window.PhoneDeckNative&&!ss())ss("1");const opening=()=>!!window.PhoneDeckNative&&ss()==="1";if(opening()&&S.theme!=="mono"&&S.theme!=="monodark")S.theme="monodark";
const isMono=()=>S.theme==="mono"||S.theme==="monodark",MP="/x/mono",MPG={"/":"","/tv":"tv","/x/fps":"fps","/x/crypto":"crypto","/x/health":"health","/x/voicemod":"voicemod","/x/lyricdoctor":"lyricdoctor","/x/diag":"diag"};
// light or dark belongs to this device: the phone and the DECK window each keep their own. settings.json holds the DECK window's; here it is only remembered, to hand it back unchanged
const shade=()=>{let v=ls("monoShade");if(v!=="light"&&v!=="dark"){v=S.theme==="mono"||!isMono()&&ls("monoLast")==="light"?"light":"dark";cache("monoShade",v)}return v},own=()=>{if(isMono())S.theme=shade()==="light"?"mono":"monodark"};own();
const mroute=u=>{const[p,q]=u.split("#")[0].split("?");return isMono()&&p in MPG&&!/(^|&)full/.test(q||"")?MP+(MPG[p]?"#"+MPG[p]:""):u};
// true when this page is about to be replaced by the one that belongs to the current look
function where(){const l=location,u=mroute(l.pathname+l.search);if(u!==l.pathname+l.search){l.replace(u);return true}if(l.pathname===MP&&!isMono()){const k=Object.keys(MPG).find(k=>MPG[k]&&"#"+MPG[k]===l.hash);l.replace(k||"/");return true}return false}
window.monoLook=()=>isMono()?S.theme==="monodark"||SD?"dark":"light":"";
window.setMono=v=>{ss("0");if(v){cache("monoShade",v);cache("monoLast",v);if(!isMono())save({theme:ls("pcShade")||(v==="light"?"mono":"monodark"),accent:null,themeBefore:S.theme,accentBefore:S.accent||null});own();cache("theme",S.theme);if(v==="light"&&SD)setSuperDark(false)}else save({theme:S.themeBefore&&!MONO[S.themeBefore]?S.themeBefore:"midnight",accent:S.accentBefore||null});vars();native();document.dispatchEvent(new CustomEvent("pdsettings",{detail:S}));where()};
const pal=()=>{const p=isMono()&&SD?P.monodark:P[S.theme]||P.midnight||Object.values(P)[0];return SD&&!isMono()?[p[0],"#000000","#070707","#101010","#c4c4c4","#686868",p[6]]:p};
const dimc=h=>{const n=parseInt(h.slice(1),16),f=.78;return"#"+[n>>16,n>>8&255,n&255].map(v=>Math.round(v*f).toString(16).padStart(2,"0")).join("")};
function paint(h){if(SD&&!isMono()&&/^#[0-9a-f]{6}$/i.test(h))h=dimc(h);root.style.setProperty("--accent",h);root.style.setProperty("--on",lum(h)>.6?"#111":"#fff")}
function native(){const N=window.PhoneDeckNative,p=pal();if(N&&N.setPalette)try{N.setPalette([p[1],p[2],p[4],p[5],S.accent||p[6]].join(","))}catch(e){}
  if(N&&N.setHaptics)try{N.setHaptics(!!S.haptics)}catch(e){}}
function wall(){let w=document.getElementById("pd-wall");
  if(!S.wallpaper||isMono()||/^\/(music|edit)/.test(location.pathname)){w&&w.remove();root.classList.remove("pd-wall");return}
  if(!document.getElementById("pd-wall-css")){const c=document.createElement("style");c.id="pd-wall-css";c.textContent="html.pd-wall body{background:transparent!important}html.pd-wall:has(#pd-scene) #pd-wall{display:none}";document.head.append(c)}
  if(!w){w=document.createElement("div");w.id="pd-wall";document.documentElement.append(w)}
  const d=(S.wallDim==null?45:S.wallDim)/100,b=+S.wallBlur||0;
  w.style.cssText=`position:fixed;inset:0;z-index:-1;pointer-events:none;background:linear-gradient(rgba(0,0,0,${d}),rgba(0,0,0,${d})),url(/wallpaper/${S.wallpaper}) center/cover no-repeat;filter:blur(${b}px);transform:scale(${b?1.1:1})`;
  root.classList.add("pd-wall")}
function vars(){const p=pal();monoSkin();window.__sk&&__sk();["bg","s1","s2","text","muted"].forEach((n,i)=>root.style.setProperty("--"+n,p[i+1]));
  root.style.colorScheme=lum(p[1])>.5?"light":"dark";const n=parseInt(p[4].slice(1),16);root.style.setProperty("--dim",`rgba(${n>>16},${n>>8&255},${n&255},.34)`);paint(S.accent||p[6]);wall()}
// letters, rounding and grey pictures of the New look on the pages that keep their own layout
function monoSkin(){const on=isMono();root.classList.toggle("mono",on);let e=document.getElementById("pd-mono");if(!on){e&&e.remove();return}if(location.pathname==="/idle"&&!document.getElementById("pd-monoidle")){const j=document.createElement("script");j.id="pd-monoidle";j.src="/x/monoidle.js";document.body?document.body.append(j):addEventListener("DOMContentLoaded",()=>document.body.append(j))}if(e||location.pathname===MP||location.pathname==="/music")return;e=document.createElement("style");e.id="pd-mono";
  e.textContent=`@font-face{font-family:Geist;src:url(/fonts/geist.woff2) format("woff2");font-weight:100 900;font-display:swap}
html.mono body,html.mono button,html.mono input,html.mono select,html.mono textarea,html.mono h1,html.mono h2,html.mono b{font-family:Geist,system-ui,sans-serif!important}html.mono button{border-radius:11px;text-shadow:none}html.mono body::before{display:none!important}html.mono .key,html.mono .card,html.mono .it,html.mono .pill{box-shadow:none!important}html.mono img:not([data-photo]),html.mono .ic{filter:grayscale(1)}html.mono #fab{border-radius:11px;box-shadow:none;opacity:.9!important}html.mono #toast{color:var(--on);border-radius:16px}html.mono .th img,html.mono #ovb img{filter:none}`;document.head.append(e)}
function save(patch){Object.assign(S,patch);for(const k in patch)if(patch[k]===null||typeof patch[k]!=="object")cache(k,patch[k]);
  fetch("/api/settings",{method:"POST",body:JSON.stringify(patch)}).catch(()=>{})}
window.setAccent=(h,temp)=>{paint(h);if(!temp){save({accent:h});native()}};
window.PD={settings:()=>S,save};if(location.pathname===MP&&!isMono()){S.theme=shade()==="light"?"mono":"monodark"}if(where())document.documentElement.style.visibility="hidden";
 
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
 
const CH=n=>`polygon(${n}px 0,100% 0,100% calc(100% - ${n}px),calc(100% - ${n}px) 100%,0 100%,0 ${n}px)`,OC=n=>`polygon(${n}px 0,calc(100% - ${n}px) 0,100% ${n}px,100% calc(100% - ${n}px),calc(100% - ${n}px) 100%,${n}px 100%,0 calc(100% - ${n}px),0 ${n}px)`;
// ---- themed skins: some palettes also change the SHAPE of the interface. Every shape below is drawn here, from scratch
const svgU=s=>`url("data:image/svg+xml,${encodeURIComponent(s).replace(/'/g,"%27")}")`,XM="xmlns='http://www.w3.org/2000/svg'";
const BAT="M100 31L94 28 90 13 84 31C78 36 67 36 63 30 59 24 58 16 59 7 38 13 14 32 4 63 14 55 24 53 33 57 36 63 37 68 37 74 46 64 57 61 66 67 77 73 88 82 100 97 112 82 123 73 134 67 143 61 154 64 163 74 163 68 164 63 167 57 176 53 186 55 196 63 186 32 162 13 141 7 142 16 141 24 137 30 133 36 122 36 116 31L110 13 106 28Z";
// the chest plate behind a button's icon: yellow oval, wide bat, the icon sits on its body
const EMB=svgU(`<svg ${XM} viewBox='0 0 200 116'><defs><linearGradient id='y' x2='0' y2='1'><stop stop-color='#ffe04a'/><stop offset='1' stop-color='#e8a800'/></linearGradient></defs><ellipse cx='100' cy='58' rx='99' ry='57' fill='#0a0c10'/><ellipse cx='100' cy='58' rx='95' ry='53' fill='url(#y)'/><g fill='#0b0d12'><path d='${BAT}' transform='translate(5 3) scale(.95 1.02)'/><ellipse cx='100' cy='54' rx='33' ry='25'/></g></svg>`);
const batS=(f,x="")=>`<svg ${XM} viewBox='0 0 200 104'><path d='${BAT}' fill='${f}'${x}/></svg>`;
// tile outline: two ears on top, a scalloped cape edge below
const COWL=(()=>{const e="var(--e)",p=[`2px 0`,`calc(${e}*.95) calc(${e}*.8)`,`calc(${e}*1.5) ${e}`,`calc(100% - ${e}*1.5) ${e}`,`calc(100% - ${e}*.95) calc(${e}*.8)`,`calc(100% - 2px) 0`,`100% 100%`];for(let k=0;k<4;k++)for(let i=1;i<=7;i++){const u=i/7;p.push(`${(100-(k+u)*25).toFixed(2)}% calc(100% - ${e}*${(.62*Math.sin(u*Math.PI)).toFixed(3)})`)}return`polygon(${p.join(",")})`})();
const CITY=(()=>{let d="M0 100",w="",x=0,i=0;const h=[34,52,40,70,46,30,62,84,50,38,58,44,76,36,54,66,42,28,60,48];while(x<400){const b=14+((i*7)%5)*3,y=100-h[i%20];d+=`V${y}`;if(i%4===1)d+=`h${b/2-1}v-9h2v9h${b/2-1}`;else if(i%5===3)d+=`l${b/4} -7v-6l${b/4} 5 ${b/4} -5v6l${b/4} 7`;else d+=`h${b}`;for(let r=0;r<6;r++)for(let c=0;c<3;c++)if((i*5+r*3+c*7)%11<3&&y+8+r*9<96)w+=`<path d='M${x+3+c*4.5} ${y+7+r*9}h2v3h-2z'/>`;x+=b;i++}
 return svgU(`<svg ${XM} viewBox='0 0 ${x} 100' preserveAspectRatio='none'><path d='${d}V100Z' fill='#05070b'/><g fill='#ffcf3a' opacity='.6'>${w}</g></svg>`)})();
// the watch: metal ring with four green studs, black face, green hourglass; the icon is the hub
const lobes=(r,f)=>[0,180].map(a=>`<path d='M50 50L${50-r*.72} ${50-r*.69}A${r} ${r} 0 0 1 ${50+r*.72} ${50-r*.69}Z' transform='rotate(${a} 50 50)' fill='${f}'/>`).join("");
const RING=svgU(`<svg ${XM} viewBox='0 0 100 100'><defs><linearGradient id='m' x2='.6' y2='1'><stop stop-color='#eef2ef'/><stop offset='.45' stop-color='#8d9691'/><stop offset='.55' stop-color='#6a726d'/><stop offset='1' stop-color='#c3cbc6'/></linearGradient></defs><circle cx='50' cy='50' r='49' fill='#0a0d0a'/><circle cx='50' cy='50' r='43' fill='none' stroke='url(#m)' stroke-width='9'/>${[45,135,225,315].map(a=>`<rect x='43' y='2.500' width='14' height='9' rx='3' fill='#6dff3a' stroke='#0a0d0a' stroke-width='2' transform='rotate(${a} 50 50)'/>`).join("")}</svg>`);
const FACE=svgU(`<svg ${XM} viewBox='0 0 100 100'><defs><radialGradient id='g'><stop stop-color='#d9ffc4'/><stop offset='.55' stop-color='#79ff45'/><stop offset='1' stop-color='#2fae12'/></radialGradient></defs><circle cx='50' cy='50' r='38' fill='#050805'/>${lobes(37,"url(#g)")}<path d='M50 24L76 50 50 76 24 50Z' fill='#050805'/></svg>`);
const DIAL=svgU(`<svg ${XM} viewBox='0 0 100 100'><defs><radialGradient id='g'><stop stop-color='#d9ffc4'/><stop offset='.6' stop-color='#79ff45'/><stop offset='1' stop-color='#38c416'/></radialGradient></defs><circle cx='50' cy='50' r='49' fill='#0a0d0a'/><circle cx='50' cy='50' r='43' fill='none' stroke='#b7c0ba' stroke-width='8'/><circle cx='50' cy='50' r='38' fill='#050805'/>${lobes(36,"url(#g)")}<path d='M43 40h14v20h-14z' fill='#9dff72'/></svg>`);
const SKIN={
gotham:`@font-face{font-family:"Anton";src:url(/fonts/anton.woff2) format("woff2");font-display:swap}
.G .key{--e:clamp(9px,2.6vmin,15px);border:0!important;border-radius:0!important;clip-path:${COWL};background:linear-gradient(#ffd21f,#8a7316 9%,#39424f 24%,#1d232c 70%,#5b4d14)!important;box-shadow:none!important;padding-top:calc(var(--e)*.7)!important;gap:4px!important}
.G .key::after{display:block!important;content:"";inset:1.5px!important;height:auto!important;border-radius:0!important;clip-path:${COWL};z-index:-1;background:radial-gradient(90% 60% at 50% 34%,#2c3646,#0000),linear-gradient(#171c25,#0a0d12)!important;opacity:1}
.G .key:active{transform:scale(.96)!important;opacity:1}.G .key:active::after{background:radial-gradient(90% 70% at 50% 40%,#7d6512,#0000),linear-gradient(#2a2410,#12100a)!important}
.G .key:not(.kn) .pl{display:flex;align-items:center;justify-content:center;flex:none;height:clamp(40px,calc(var(--rh,86px)*.52),84px);aspect-ratio:200/116;background:${EMB} center/contain no-repeat}
.G .pl .ic{font-size:clamp(20px,calc(var(--rh,86px)*.21),32px);display:flex;color:#fff}.G .pl .ic-img{width:auto;height:38%;max-width:32%;border-radius:18%}
.G .lb{font:400 15px/1.15 "Anton",Impact,sans-serif;text-transform:uppercase;letter-spacing:.07em;color:#f4efdc}
.G #top::before{content:"";flex:none;width:58px;height:32px;margin-right:-4px;background:${svgU(batS("#f5c518"))} center/contain no-repeat}
.G #tabs button{border-radius:0;font:400 16px/1 "Anton",Impact,sans-serif;text-transform:uppercase;letter-spacing:.09em;padding:8px 20px;color:#b7b9bf}.G #tabs button.on::after{display:none}
.G #tabs button.on{background:#f5c518;color:#0a0c10;clip-path:polygon(0 0,9px 9px,calc(100% - 9px) 9px,100% 0,100% 82%,83% 100%,67% 82%,50% 100%,33% 82%,17% 100%,0 82%)}
.G #tabs button.on{padding-top:12px}
.G #clock{font:400 17px/1 "Anton",Impact,sans-serif;letter-spacing:.1em;color:#f5c518}
.G #volbar,.G #mini{border-radius:0;clip-path:${CH(12)};background:#10141bf2;box-shadow:inset 0 2px 0 #f5c518}
.G #top #mini{border-radius:0}.G #fab{border-radius:0;clip-path:${CH(10)};background:#f5c518!important;color:#0a0c10!important;opacity:1!important}.G #fm{border-radius:0;clip-path:${CH(12)}}
html.G:has(#pd-scene) body,html.sd.G:has(#pd-scene) body{background:none!important}html.G:has(#pd-scene) body::before{display:none}#pd-scene{position:fixed;inset:0;z-index:-1;overflow:hidden;pointer-events:none}#pd-scene i{display:block}#pd-scene.G{background:radial-gradient(70% 60% at 74% 26%,#3a4a6e,#0000 70%),linear-gradient(#0c1220,#17203a 55%,#2a2f4a 80%,#3d3850)}
.G #pd-scene .bm{will-change:transform;position:absolute;left:22%;bottom:-6%;width:86vmax;height:26vmin;transform-origin:0 50%;background:linear-gradient(90deg,#ffe89055,#ffe89022 60%,#ffe89010);clip-path:polygon(0 47%,100% 0,100% 100%,0 53%);animation:pdBm 9s ease-in-out infinite alternate}@keyframes pdBm{from{transform:rotate(calc(var(--a,-24deg) - 3deg))}to{transform:rotate(calc(var(--a,-24deg) + 1deg))}}
.G #pd-scene .cl{position:absolute;inset:0;background:radial-gradient(30% 12% at 20% 24%,#6b7aa033,#0000),radial-gradient(36% 14% at 66% 14%,#8492b93d,#0000),radial-gradient(28% 11% at 92% 36%,#6b7aa033,#0000)}
.G #pd-scene .sg{position:absolute;left:50%;top:0;width:min(62vw,46vh);aspect-ratio:1.55;border-radius:50%;translate:-50% 0;background:${svgU(batS("#0c1220"))} center 54%/76% no-repeat,radial-gradient(closest-side,#fff3b8,#ffdf6b 72%,#ffdf6b99 90%,#0000);box-shadow:0 0 12vmin 2vmin #ffdf6b40;animation:pdSg 5.5s ease-in-out infinite alternate}@keyframes pdSg{from{opacity:.86}to{opacity:1}}
.G #pd-scene .ct{position:absolute;left:0;right:0;bottom:0;height:min(30vh,60vw);background:${CITY} 0 100%/max(100%,760px) 100% repeat-x}
@media (orientation:portrait){.G #pd-scene .sg{top:69vh;width:56vw}.G #pd-scene .bm{left:-4%;bottom:0;height:30vw}.G .key:not(.kn) .pl{height:auto;width:88%}.G .pl .ic{font-size:17px}.G .lb{font-size:11.5px;letter-spacing:.04em;min-height:2.3em}.G #top::before{width:44px}.G #tabs button{padding-left:12px;padding-right:12px;font-size:14px}.G #top{gap:8px}}
@media (orientation:landscape){.G #pd-scene .sg{left:35.4%;top:5px;width:min(12.5vw,24vh);translate:none}.G #pd-scene .bm{left:2%;bottom:14%;width:62vw;height:16vh}.G #pd-scene{--a:-54deg}}
html.sd.G #pd-scene::after{content:"";position:absolute;inset:0;background:#0006}html.sd.G .key{opacity:.94!important}`,
alienhero:`@font-face{font-family:"Audiowide";src:url(/fonts/audiowide.woff2) format("woff2");font-display:swap}
.A .key{border:0!important;border-radius:20px!important;background:linear-gradient(90deg,#6dff3a 0 3px,#0000 3px calc(100% - 3px),#6dff3a calc(100% - 3px)),repeating-linear-gradient(#0000 0 9px,#0007 9px 11px),linear-gradient(90deg,#303733,#59625c 13%,#0c100d 13.5% 86.5%,#59625c 87%,#303733)!important;box-shadow:inset 0 0 0 1px #6dff3a40!important;gap:3px!important}
.A .key::after{display:block!important;content:"";inset:0!important;height:auto!important;border-radius:inherit!important;background:radial-gradient(circle at 50% 42%,#b6ff95,#6dff3a 45%,#1d7a08)!important;opacity:0;transition:opacity .28s;z-index:3;pointer-events:none}
.A .key:active{transform:scale(.97)!important;opacity:1}.A .key:active::after{opacity:.55;transition-duration:0s}
.A .key:not(.kn) .pl{position:relative;display:flex;align-items:center;justify-content:center;flex:none;height:clamp(46px,calc(var(--rh,86px)*.66),104px);aspect-ratio:1;background:${FACE} center/contain no-repeat;border-radius:50%;box-shadow:0 0 16px #6dff3a66}
.A .key:not(.kn) .pl::before{content:"";position:absolute;inset:0;background:${RING} center/contain no-repeat;-webkit-mask:radial-gradient(circle closest-side,#0000 76%,#000 78%);mask:radial-gradient(circle closest-side,#0000 76%,#000 78%);transition:transform .45s cubic-bezier(.2,1.5,.4,1)}.A .key:active .pl::before{transform:rotate(90deg);transition-duration:.12s}
.A .pl .ic{font-size:clamp(17px,calc(var(--rh,86px)*.21),32px);display:flex;color:#fff;filter:none}.A .pl .ic-img{width:33%;height:33%;border-radius:16%}
.A .lb{font:400 12px/1.2 "Audiowide",sans-serif;text-transform:uppercase;letter-spacing:.02em;color:#eaffdf;max-width:72%}
.A #top::before{content:"";flex:none;width:40px;height:40px;margin-right:-4px;background:${DIAL} center/contain no-repeat;border-radius:50%;box-shadow:0 0 14px #6dff3a80;animation:pdTw 12s cubic-bezier(.6,0,.3,1) infinite}@keyframes pdTw{0%,88%{transform:none}94%,100%{transform:rotate(180deg)}}
.A #tabs button{font:400 14px/1 "Audiowide",sans-serif;border-radius:10px;border:2px solid transparent}.A #tabs button.on{background:#6dff3a;color:#041002;border-color:#fff}.A #tabs button.on::after{display:none}
.A #clock{font:400 15px/1 "Audiowide",sans-serif;color:#6dff3a}
.A #volbar,.A #mini{border-radius:20px;background:#0c100df2;box-shadow:inset 0 0 0 2px #59625c,inset 0 0 0 3px #6dff3a66}
.A #fab{background:#6dff3a!important;color:#041002!important;box-shadow:inset 0 0 0 3px #0a0d0a!important;border:2px solid #b7c0ba;opacity:1!important}
html.A:has(#pd-scene) body,html.sd.A:has(#pd-scene) body{background:none!important}html.A:has(#pd-scene) body::before{display:none}#pd-scene{position:fixed;inset:0;z-index:-1;overflow:hidden;pointer-events:none}#pd-scene i{display:block}#pd-scene.A{background:radial-gradient(75% 75% at 50% 50%,#1c6a0b,#0a2a05 55%,#030903)}
.A #pd-scene .sp{position:absolute;left:50%;top:50%;width:150vmax;height:150vmax;margin:-75vmax;background:repeating-conic-gradient(#6dff3a1f 0 4deg,#0000 4deg 15deg);-webkit-mask:radial-gradient(circle,#0000 12%,#000 45%);mask:radial-gradient(circle,#0000 12%,#000 45%)}
.A #pd-scene .dl{position:absolute;left:50%;top:50%;width:104vmin;height:104vmin;margin:-52vmin;background:${DIAL} center/contain no-repeat;opacity:.55;animation:pdTw 16s cubic-bezier(.6,0,.3,1) 3s infinite}
@media (orientation:portrait){.A #pd-scene .dl{top:74vh;width:62vw;height:62vw;margin:-31vw;opacity:.95}.A .key{border-radius:14px!important}.A .key:not(.kn) .pl{height:auto;width:74%}.A .pl .ic{font-size:17px}.A .lb{font-size:9px;letter-spacing:-.03em;max-width:none;width:calc(100% + 10px);margin:0 -5px;text-shadow:0 0 3px #000,0 0 3px #000;min-height:2.3em}.A #top{gap:8px}.A #tabs button{padding-left:11px;padding-right:11px;font-size:12px}.A #clock{font-size:12px}}
html.sd.A #pd-scene::after{content:"";position:absolute;inset:0;background:#0007}html.sd.A .key{opacity:.94!important}`};
const SKEY={gotham:"G",alienhero:"A"},SCN={G:'<i class="cl"></i><i class="bm"></i><i class="sg"></i><i class="ct"></i>',A:'<i class="sp"></i><i class="dl"></i>'};
const calmM=()=>{try{return matchMedia("(prefers-reduced-motion:reduce)").matches}catch(e){return false}};
// the picture behind the deck. It takes the place of the wallpaper while one of these two modes is on
function scene(k){let e=document.getElementById("pd-scene");const on=k&&location.pathname==="/";if(!on){e&&e.remove();return}
  if(!e){e=document.createElement("div");e.id="pd-scene";root.append(e)}if(e._k!==k){e._k=k;e.className=k;e.innerHTML=SCN[k]}}
// one short entrance when the mode is switched on or the deck is opened: a swarm of bats, or the green flash of the watch
function bats(n,x,y,near){if(calmM())return;const W=innerWidth,H=innerHeight,b=document.createElement("div");b.style.cssText="position:fixed;inset:0;z-index:60;pointer-events:none;overflow:hidden";
  for(let i=0;i<n;i++){const r=Math.random,s=near?16+r()*16:46+r()*110,e=document.createElement("i"),x0=near?x-s/2:-s-r()*W*.5,y0=near?y:H*(.35+r()*.6),x1=near?x+(r()-.5)*W*.5:W+s,y1=near?y-H*(.35+r()*.4):H*(r()*.55-.1),d=near?620+r()*260:1100+r()*700;
    e.style.cssText=`position:absolute;left:0;top:0;width:${s}px;height:${s*.52}px;background:${svgU(batS("#05070b"," stroke='%23f5c518' stroke-width='1.5'".replace("%23","#")))} center/contain no-repeat`;b.append(e);
    const K=[];for(let j=0;j<=8;j++){const u=j/8;K.push({transform:`translate(${x0+(x1-x0)*u}px,${y0+(y1-y0)*u-Math.sin(u*Math.PI)*H*.08}px) scale(${near?1-u*.4:1},${j%2?.55:1})`,opacity:near?1-u:1})}
    e.animate(K,{duration:d,delay:near?0:i*70,fill:"both",easing:"linear"})}
  document.body.append(b);setTimeout(()=>b.remove(),near?950:2900)}
function flash(big){if(calmM())return;const f=document.createElement("div");f.style.cssText="position:fixed;inset:0;z-index:60;pointer-events:none;background:radial-gradient(circle,#efffe6,#6dff3a 45%,#1f8a08)";document.body.append(f);
  f.animate([{opacity:big?.95:.34},{opacity:0}],{duration:big?900:420,easing:"ease-out"}).onfinish=()=>f.remove();
  if(big){const d=document.createElement("div");d.style.cssText=`position:fixed;left:50%;top:50%;width:70vmin;height:70vmin;margin:-35vmin;z-index:61;pointer-events:none;background:${DIAL} center/contain no-repeat`;document.body.append(d);d.animate([{transform:"scale(.5) rotate(-180deg)",opacity:1},{transform:"scale(1) rotate(0)",opacity:1,offset:.55},{transform:"scale(1.7)",opacity:0}],{duration:950,easing:"cubic-bezier(.3,.8,.3,1)"}).onfinish=()=>d.remove()}}
function enter(k){const go=()=>k==="G"?bats(11):flash(true);document.body?go():addEventListener("DOMContentLoaded",go,{once:true})}
document.addEventListener("click",e=>{const k=root.dataset.skin,b=k&&location.pathname==="/"&&e.target.closest&&e.target.closest(".key:not(.kn)");if(b)k==="G"?bats(4,e.clientX,e.clientY,true):flash(false)},{passive:true,capture:true});
function skin(){const k=UI==="minimal"?null:SKEY[S.theme],old=document.getElementById("pd-skin"),was=root.dataset.skin;scene(k);
  root.classList.remove("G","A");if(!k){old&&old.remove();delete root.dataset.skin;return}
  root.classList.add(k);if(was===k&&old)return;
  root.dataset.skin=k;const s=old||document.createElement("style");s.id="pd-skin";s.textContent=SKIN[S.theme].replace(/(^|[{},\n])\.([GA]) /g,(m,a,b)=>`${a}html[data-skin=${b}] `);if(!old)document.head.append(s);
  let seen="";try{seen=sessionStorage.pdSkin;sessionStorage.pdSkin=k}catch(e){}if(seen!==k&&/^\/($|x\/uimode)/.test(location.pathname))enter(k)}
window.setTheme=k=>{save({theme:k,accent:null});vars();native();where()};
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
// where the browser can, it keeps showing the page you leave until the next one is ready and then moves from one to the other itself: no empty moment, nothing for the page to draw
const VT="onpagereveal" in window&&"CSSViewTransitionRule" in window&&!matchMedia("(prefers-reduced-motion:reduce)").matches;
try{const k=sessionStorage.pdEnter;if(k){root.dataset[VT?"vt":"enter"]=k;if(VT)setTimeout(()=>delete root.dataset.vt,1500);sessionStorage.removeItem("pdEnter");setTimeout(()=>delete root.dataset.enter,1200)}}catch(e){}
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
body.l-fromidle{transition-duration:.2s;transform:scale(1.1)}`+(VT?`
@view-transition{navigation:auto}
@keyframes vO{to{opacity:0}}@keyframes vI{from{opacity:0}}
@keyframes vOf{to{opacity:0;transform:translateX(-5%)}}@keyframes vIf{from{opacity:0;transform:translateX(7%)}}
@keyframes vOb{to{opacity:0;transform:translateX(5%)}}@keyframes vIb{from{opacity:0;transform:translateX(-7%)}}
@keyframes vOd{to{opacity:0;transform:translateY(14%) scale(.94)}}@keyframes vId{from{opacity:0;transform:scale(1.04)}}
@keyframes vIi{from{opacity:0;transform:scale(1.05)}}@keyframes vIo{from{opacity:0;transform:scale(.94)}}
::view-transition{background:var(--bg,#000)}::view-transition-group(root){animation-duration:.26s}
::view-transition-image-pair(root){isolation:auto}
::view-transition-old(root),::view-transition-new(root){mix-blend-mode:normal;animation:vO .16s ease-in both}::view-transition-new(root){animation:vI .22s cubic-bezier(.2,.8,.2,1) both}
html[data-vt=fwd]::view-transition-old(root){animation-name:vOf}html[data-vt=fwd]::view-transition-new(root){animation:vIf .26s cubic-bezier(.2,.8,.2,1) both}
html[data-vt=back]::view-transition-old(root){animation-name:vOb}html[data-vt=back]::view-transition-new(root){animation:vIb .26s cubic-bezier(.2,.8,.2,1) both}
html[data-vt=down]::view-transition-old(root){animation:vOd .2s cubic-bezier(.4,0,1,1) both;z-index:1}html[data-vt=down]::view-transition-new(root){animation:vId .28s cubic-bezier(.2,.8,.2,1) both}
html[data-vt=toidle]::view-transition-old(root){animation-duration:.3s}html[data-vt=toidle]::view-transition-new(root){animation:vIi .5s cubic-bezier(.2,.7,.2,1) both}
html[data-vt=fromidle]::view-transition-new(root){animation:vIo .3s cubic-bezier(.2,.8,.2,1) both}`:"");
document.head.append(css);
const ORDER=["/","/music","/files","/tv","/edit"];
window.go=(url,kind)=>{url=mroute(url);if(url.startsWith(MP)&&location.pathname===MP){const k=Object.keys(MPG).find(k=>MPG[k]===(url.split("#")[1]||""));return void document.dispatchEvent(new CustomEvent("pdopen",{detail:k}))}
  const from=location.pathname,to=url.split(/[?#]/)[0];let k=kind||"fade";
  if(kind){}else if(to==="/idle")k="toidle";else if(from==="/idle")k="fromidle";
  else{const a=ORDER.indexOf(from),b=ORDER.indexOf(to);if(a>=0&&b>=0)k=b>a?"fwd":"back"}
  try{sessionStorage.pdEnter=k}catch(e){}
  if(VT){const b=document.body;return void reach().then(ok=>{if(ok)return void(location.href=url);b.style.transition=b.style.transform=b.style.opacity="";waitPc(url)})}
  document.body.classList.add("leaving","l-"+k);const up=reach();   // check the PC while the animation plays, not after it
  setTimeout(async()=>{if(await up)location.href=url;else{document.body.classList.remove("leaving","l-"+k);waitPc(url)}},k==="toidle"?400:k==="down"?200:210)};
// PC off / still booting / USB link not back yet: never navigate into a black error page; wait, then open
const reach=async()=>{try{const c=new AbortController(),t=setTimeout(()=>c.abort(),2500);const r=await fetch("/api/sync",{cache:"no-store",signal:c.signal});clearTimeout(t);return r.ok}catch(e){return false}};
function waitPc(url){if(document.getElementById("pd-wait"))return;const o=document.createElement("div");o.id="pd-wait";
  o.style.cssText="position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,.86);color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;font:700 18px system-ui";
  o.innerHTML="<div>Waiting for the PC…</div><div style='font:400 13px system-ui;opacity:.7'>It opens by itself when the PC is back · tap to cancel</div>";document.body.append(o);
  const t=setInterval(async()=>{if(await reach()){clearInterval(t);location.href=url}},1500);o.onclick=()=>{clearInterval(t);o.remove()}}
// a page that draws itself again takes away what the finger is on, and then the end of the swipe only reaches that taken-away part: the page stayed half swiped. So a swipe also listens there
const hold=(el,mv,end)=>{const c=new AbortController(),o={signal:c.signal},f=e=>{if(!e.touches.length||e.type==="touchcancel"){c.abort();el.isConnected||end(e)}};el.addEventListener("touchend",f,o);el.addEventListener("touchcancel",f,o);el.addEventListener("touchmove",e=>{el.isConnected||mv(e)},{passive:false,signal:c.signal})};
// ---- swipe up on the deck: into the New look, and out of it again. The deck follows the finger; let go early and it falls back. A list that still has something below scrolls first, except from the bottom edge
(()=>{const P=location.pathname;if(P!=="/"&&P!==MP)return;const B=()=>document.body,need=()=>Math.min(170,innerHeight*.26);let x0=null,y0,t0,m,on,go1=0,lab,busy=0;
const below=el=>{for(;el&&el.nodeType===1;el=el.parentElement){const o=getComputedStyle(el).overflowY;if((o==="auto"||o==="scroll")&&el.scrollTop+el.clientHeight<el.scrollHeight-3)return true}return false};
const last=shade;
const label=()=>{const l=document.createElement("div");l.style.cssText="position:fixed;left:0;right:0;bottom:0;z-index:99;display:flex;flex-direction:column;align-items:center;gap:5px;padding-bottom:22px;pointer-events:none;color:var(--text,#fff);font:500 15px Geist,Inter,system-ui,sans-serif;opacity:0";l.innerHTML=`<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m6 14 6-6 6 6"/></svg><span></span>`;document.documentElement.append(l);return l};
const free=()=>{const b=B();b.style.transition=b.style.transform=b.style.opacity="";lab&&lab.remove();lab=null};
addEventListener("touchstart",e=>{x0=null;m=on=0;const f=document.getElementById("fm");if(busy||e.touches.length!==1||B().classList.contains("ov")||f&&getComputedStyle(f).display!=="none"||e.target.closest("input,select,textarea,.pdv,#volbar,[data-noswipe]"))return;const t=e.touches[0];if(below(e.target)&&t.clientY<innerHeight*.86)return;x0=t.clientX;y0=t.clientY;t0=performance.now();hold(e.target,mv,end)},{passive:true});
const mv=e=>{if(x0==null)return;if(window.__ringDrag||e.touches.length>1){if(on)B().animate([{transform:B().style.transform},{transform:"none"}],180);free();x0=null;return}const t=e.touches[0],dx=t.clientX-x0,up=y0-t.clientY;
 if(!m){if(Math.abs(dx)<10&&Math.abs(up)<10)return;m=1;on=up>0&&up>Math.abs(dx)*1.5;if(!on){x0=null;return}lab=label();go1=-1}
 if(e.cancelable)e.preventDefault();const u=Math.max(0,up),b=B(),q=u>=need()?1:0;b.style.transition="none";b.style.transform=`translateY(${-u*.5}px)`;b.style.opacity=1-Math.min(u/need(),1)*.55;lab.style.opacity=Math.min(1,u/need()*1.3);
 if(q!==go1){if(go1>=0||q)window.buzz&&buzz(12);go1=q;lab.lastChild.textContent=q?"Let go for "+(isMono()?"Classic look":"New look"):isMono()?"Classic look":"New look"}};addEventListener("touchmove",mv,{passive:false});
const end=e=>{if(x0==null||!on){x0=null;return}const u=Math.max(0,y0-(e.changedTouches?e.changedTouches[0].clientY:y0)),fast=u>70&&u/(performance.now()-t0)>.9,b=B(),o=b.style.opacity;x0=null;
 if(e.type==="touchend"&&(u>=need()||fast)){busy=1;b.style.transition="transform .2s cubic-bezier(.4,0,1,1),opacity .2s";b.style.transform=`translateY(${-innerHeight*.6}px)`;b.style.opacity=0;lab.style.transition="opacity .2s";lab.style.opacity=0;
  setTimeout(async()=>{if(!await reach()){free();busy=0;return toast("PC not reached")}try{sessionStorage.pdUp=1}catch(x){}setMono(isMono()?null:last());setTimeout(()=>{free();busy=0},1500)},200);return}
 free();b.animate([{transform:`translateY(${-u*.5}px)`,opacity:o},{transform:"none",opacity:1}],{duration:240,easing:"cubic-bezier(.2,.8,.2,1)"})};
addEventListener("touchend",end);addEventListener("touchcancel",end);
// the other look comes in from below, the way you swiped
try{if(sessionStorage.pdUp){delete sessionStorage.pdUp;const f=()=>document.body.animate([{transform:"translateY(26%)",opacity:0},{transform:"none",opacity:1}],{duration:340,easing:"cubic-bezier(.16,1,.3,1)"});document.body?f():addEventListener("DOMContentLoaded",f)}}catch(e){}
})();
// ---- slide down to leave an app and go home: pull the page down from anywhere that doesn't scroll, or from the top strip of the screen
(()=>{const P=location.pathname;if(P==="/"||P==="/idle"||P===MP)return;let x0,y0,m,on,B=document.body;
const scrolled=el=>{for(;el&&el.nodeType===1;el=el.parentElement){const o=getComputedStyle(el).overflowY;if((o==="auto"||o==="scroll"||el===document.documentElement)&&el.scrollHeight>el.clientHeight+2&&el.scrollTop>0)return true}return false};
addEventListener("touchstart",e=>{B=document.body;m=0;on=0;if(e.touches.length!==1||e.target.closest("input,select,textarea,.pdv,[data-noswipe]")){x0=null;return}
 const t=e.touches[0];if(B.style.transform)back();x0=t.clientX;y0=t.clientY;if(scrolled(e.target)&&y0>innerHeight*.28)x0=null;else hold(e.target,mv,end)},{passive:true});
const back=()=>{B.style.transition=B.style.transform=B.style.opacity=""};addEventListener("pageshow",e=>{if(e.persisted)back()});      // coming back to this page: never still half way
const mv=e=>{if(x0==null)return;const t=e.touches[0],dx=t.clientX-x0,dy=t.clientY-y0;
 if(!m){if(Math.abs(dx)<12&&Math.abs(dy)<12)return;m=1;on=dy>0&&dy>Math.abs(dx)*1.4;if(!on){x0=null;return}}
 if(!on)return;if(e.cancelable)e.preventDefault();B.style.transition="none";B.style.transform=`translateY(${dy*.55}px) scale(${1-Math.min(dy/1800,.07)})`;B.style.opacity=1-Math.min(dy/900,.4)};addEventListener("touchmove",mv,{passive:false});
const end=e=>{if(x0==null||!on){x0=null;return}const dy=(e.changedTouches?e.changedTouches[0].clientY:y0)-y0;x0=null;if(VT&&dy>110){setTimeout(back,2500);return go("/","down")}      // the page goes on from where your finger left it
 back();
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
// ---- buttons light up while their function is on: phone audio, the voice changer, webcam, gestures, eye + hand control, keyboard lights, a locked PC, and Play / Pause while music plays
if(location.pathname==="/"||location.pathname===MP){let on={},n=0;const hand=()=>{try{return!!JSON.parse(ls("pdHand")||"{}").on}catch(e){return false}};
  const is=b=>{const a=b.action||{},t=a.target||a.name||"";return a.type==="audio"?phoneAudioOn():t==="/x/handcontrol"?hand():t==="media_key"?!!window.deckPlaying&&(a.args||{}).key==="playpause":!!on[String(t).replace("/x/","")]};
  window.litKeys=()=>document.querySelectorAll(".key,.k").forEach(e=>{if(!e._b)return;const v=is(e._b);if(e.classList.contains("lit")!==v){e.classList.toggle("lit",v);e.setAttribute("aria-pressed",v)}});
  const ask=async()=>{if(document.hidden||document.body&&document.body.classList.contains("ov"))return;try{const r=await fetch("/api/x/onstate");if(r.ok)on=await r.json()}catch(e){}litKeys()};
  setInterval(()=>{if(!document.hidden)litKeys();if(++n%4===0)ask()},1000);addEventListener("DOMContentLoaded",()=>setTimeout(ask,300));document.addEventListener("visibilitychange",ask);document.addEventListener("phoneaudio",()=>setTimeout(litKeys,30));
  const c=document.createElement("style");c.textContent=`.key.lit{box-shadow:inset 0 0 0 2px var(--accent),0 0 18px -4px var(--accent)!important}.key.lit .lb{color:var(--accent)!important;font-weight:700}.key.lit:not(.lk):before,.k.lit s:before{content:"";position:absolute;right:9px;top:9px;left:auto;bottom:auto;width:9px;height:9px;border-radius:50%;opacity:1;background:var(--accent)!important;box-shadow:0 0 9px var(--accent);z-index:2}
.k.lit s{background:var(--t);color:var(--bg)}.k.lit s:before{right:8px;top:8px;width:7px;height:7px;background:var(--bg)!important;box-shadow:none}.k.lit>span{font-weight:650}`;document.head.append(c)}
// phone audio comes back by itself after a lost link or a reopened app, until you turn it off. Two wired phones never fight over it: three quick losses and it waits for your tap
if(window.PhoneDeckNative&&PhoneDeckNative.audioOn){let off=0,tries=0,up=0,mine;const N=PhoneDeckNative;setInterval(async()=>{
  if(window.togglePhoneAudio!==mine){const o=window.togglePhoneAudio;mine=window.togglePhoneAudio=async()=>{cache("phoneAudio",phoneAudioOn()?"0":"1");tries=0;return o()}}
  if(phoneAudioOn()){if(ls("phoneAudio")!=="0")cache("phoneAudio","1");off=0;if(++up>20)tries=0;return}up=0;
  if(ls("phoneAudio")!=="1"||++off<2||tries>=3)return;off=0;try{if(!(await fetch("/api/ping",{cache:"no-store"})).ok)return}catch(e){return}
  if(ls("phoneAudio")==="1"&&!phoneAudioOn()){tries++;N.audioStart();document.dispatchEvent(new Event("phoneaudio"))}},2500)}
if(window.PhoneDeckNative){const s=document.createElement("script");s.src="/x/speaker.js";document.head.append(s)}   // two phones as speakers, in time
// ---- PC <-> phone sync: settings, layout and even updated pages show up live
let ver=null;
async function pull(){try{const s=await(await fetch("/api/settings")).json();if(s.error)return;
  if(MONO[s.theme])cache("pcShade",s.theme);const op=opening();Object.assign(S,s);if(op){if(!MONO[s.theme])save({theme:ls("pcShade")||"monodark",accent:null,themeBefore:s.theme,accentBefore:s.accent||null});ss("0")}own();["theme","accent","artAccent","lyricStyle","stageLook","lyricLead","haptics","hapticMs","wallpaper","wallDim","wallBlur"].forEach(k=>cache(k,S[k]));if(where())return;vars();native();loadFeat();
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
    fm.innerHTML=navItems().filter(n=>n[0]!==location.pathname&&!(location.pathname===MP&&n[0]==="/")).map(n=>`<a href="${n[0]}"><span>${glyph(n[1])||n[1]}</span>${n[2]}</a>`).join("")+
      (featureOn("audio")?'<button id="pa"><span>'+glyph("🔊")+'</span>Phone speaker: '+(phoneAudioOn()?"On":"Off")+'</button><button id="vb"><span>'+glyph("🔊")+'</span>Volume boost: '+(S.audioBoost>1?Math.round(S.audioBoost*100)+"%":"Off")+'</button>':'')+'<button id="nl"><span>'+glyph("●")+'</span>'+(isMono()?"Classic look":"New look")+'</button>'+(isMono()?'<button id="ld"><span>'+glyph("◐")+'</span>'+(monoLook()==="dark"?"Light":"Dark")+'</button>':"")+'<button id="ui"><span>'+glyph("◐")+'</span>Interface: '+(UI==="minimal"?"Minimal":UI==="classic"?"Original":"Glass")+'</button><button id="sd"><span>'+glyph("●")+'</span>Super dark: '+(SD?"On":"Off")+'</button><button id="hv"><span>'+glyph("📳")+'</span>Vibration: '+(S.haptics?"On":"Off")+'</button><button id="thm"><span>'+glyph("🎨")+'</span>Theme &amp; colors</button><div id="tp"></div>';
    fm.querySelectorAll("a").forEach(a=>a.onclick=e=>{e.preventDefault();go(a.getAttribute("href"))});
    const pa=fm.querySelector("#pa");if(pa)pa.onclick=async()=>{await togglePhoneAudio();menu()};
    const vb=fm.querySelector("#vb");if(vb)vb.onclick=e=>{e.stopPropagation();const n=[1.5,2,3,4].find(x=>x>(S.audioBoost||1)+.01)||1;save({audioBoost:n});buzz(10);menu()};   // stopPropagation: the menu stays open for more taps. The phones' sound, made louder on the PC (audio_api.py)
    fm.querySelector("#nl").onclick=()=>setMono(isMono()?null:"dark");const ld=fm.querySelector("#ld");if(ld)ld.onclick=()=>{setMono(monoLook()==="dark"?"light":"dark");menu()};if(isMono())["ui","sd","thm"].forEach(i=>{const e=fm.querySelector("#"+i);if(e)e.style.display="none"});
    fm.querySelector("#ui").onclick=()=>{setUiMode({glass:"classic",classic:"minimal",minimal:"glass"}[UI]);menu()};
    fm.querySelector("#sd").onclick=()=>{setSuperDark(!SD);menu()};
    fm.querySelector("#hv").onclick=()=>{save({haptics:!S.haptics});native();buzz(20);menu()};
    fm.querySelector("#thm").onclick=()=>{const p=fm.querySelector("#tp");p.style.display=p.style.display==="block"?"none":"block";if(p.style.display==="block"){themes(p);p.scrollIntoView({block:"nearest"})}}}
  function themes(p){
    p.innerHTML='<div class=g>'+Object.entries(P).map(([k,v])=>`<button class="sw ${k===S.theme?"on":""}" data-k=${k} style="color:${v[4]};background:${v[1]}"><i style="background:${v[6]}"></i>${v[0]}</button>`).join("")+
    `</div><label>Accent <input type=color id=ac value="${S.accent||pal()[6]}"></label>
     <label>Album-art accent <input type=checkbox id=aa ${S.artAccent?"checked":""}></label>`;
    p.querySelectorAll(".sw").forEach(e=>e.onclick=()=>{if(MONO[e.dataset.k])return setMono(e.dataset.k==="mono"?"light":"dark");save({theme:e.dataset.k,accent:null});vars();native();if(where())return;themes(p)});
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
 