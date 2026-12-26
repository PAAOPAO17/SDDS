/* PhoneDeck volume control: two minimalist styles ("slider" and "knob") that set the PC's real system volume.
   PDVolume.mount(el, {style:"slider"|"knob", size:1, switchable:false, onStyle(fn)})  ->  {setStyle(s), destroy()} */
(function(){
const API="/api/x/volume",ARC=270,R=19,C=2*Math.PI*R;
const st={v:50,mute:false,ok:true},ctrls=new Set();let busy=0,sending=false,want=null,poll,asked=0;
const clamp=v=>Math.max(0,Math.min(100,Math.round(v)));
const css=document.createElement("style");css.textContent=`
.pdv{position:relative;display:inline-flex;align-items:center;gap:6px;color:var(--text);touch-action:none;-webkit-user-select:none;user-select:none;--sz:1}
.pdv>button{all:unset;box-sizing:border-box;display:flex;align-items:center;justify-content:center;width:calc(36px*var(--sz))!important;height:calc(36px*var(--sz))!important;border-radius:50%!important;font-size:inherit!important;color:var(--text);cursor:pointer;flex:none;-webkit-tap-highlight-color:transparent;transition:background .2s,transform .15s}
.pdv>button:active{transform:scale(.88)}.pdv>button:focus-visible,.pdv:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.pdv>button svg{width:calc(22px*var(--sz));height:calc(22px*var(--sz))}
.pdv .sw{width:calc(26px*var(--sz))!important;height:calc(26px*var(--sz))!important;margin-left:2px;opacity:.55}.pdv .sw svg{width:calc(15px*var(--sz));height:calc(15px*var(--sz))}
.pdv-track{position:relative;width:calc(96px*var(--sz));height:calc(30px*var(--sz));cursor:pointer;flex:none;outline:none}
.pdv-track::before,.pdv-fill{content:"";position:absolute;left:0;top:50%;height:4px;margin-top:-2px;border-radius:2px;transition:height .18s,margin-top .18s,opacity .25s}
.pdv-track::before{right:0;background:color-mix(in srgb,var(--text) 24%,transparent)}
.pdv-fill{width:calc(var(--p)*1%);background:var(--accent)}
.pdv-thumb{position:absolute;top:50%;left:calc(var(--p)*1%);width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;background:var(--text);box-shadow:0 1px 4px #0006;transition:transform .18s}
.pdv.act .pdv-track::before,.pdv.act .pdv-fill{height:6px;margin-top:-3px}.pdv.act .pdv-thumb{transform:scale(1.28)}
.pdv.mt .pdv-fill,.pdv.mt .pdv-arc{opacity:.35}
.pdv-knob{position:relative;width:calc(48px*var(--sz));height:calc(48px*var(--sz));cursor:grab;flex:none;outline:none;touch-action:none}
.pdv-knob svg{width:100%;height:100%;display:block;overflow:visible}.pdv.act .pdv-knob{cursor:grabbing}
.pdv-bg{fill:none;stroke:color-mix(in srgb,var(--text) 24%,transparent);stroke-width:3;stroke-linecap:round}
.pdv-arc{fill:none;stroke:var(--accent);stroke-width:3;stroke-linecap:round;transition:stroke-width .18s,opacity .25s}
.pdv.act .pdv-arc,.pdv.act .pdv-bg{stroke-width:4}
.pdv-dial{fill:var(--s2,#222);transition:transform .18s;transform-origin:24px 24px}.pdv.act .pdv-dial{transform:scale(1.04)}
.pdv-ind{stroke:var(--text);stroke-width:2.5;stroke-linecap:round}
.pdv-pct{position:absolute;left:50%;top:calc(100% + 2px);transform:translate(-50%,-4px);padding:3px 9px;border-radius:999px;background:var(--s2,#222);color:var(--text);font:700 12px system-ui;font-variant-numeric:tabular-nums;opacity:0;pointer-events:none;transition:opacity .2s,transform .2s;white-space:nowrap;z-index:5;box-shadow:0 2px 10px #0005}
.pdv.show .pdv-pct{opacity:1;transform:translate(-50%,0)}
.pdv.wide{display:flex;width:100%;justify-content:center}.pdv.wide .pdv-track{flex:1;width:auto}
/* wide slider strip (Controls page): mute, a thick easy-to-grab slider, the value, and the style switch */
.pdv.wide{gap:10px;padding:0 4px}.pdv.wide .pdv-track{height:calc(40px*var(--sz))}
.pdv.wide .pdv-track::before,.pdv.wide .pdv-fill{height:6px;margin-top:-3px}.pdv.wide .pdv-thumb{width:22px;height:22px;margin:-11px 0 0 -11px;box-shadow:none}
.pdv.wide .pdv-pct{margin-left:8px;position:static;opacity:1;transform:none;background:none;box-shadow:none;min-width:3.2em;text-align:right;font-size:15px;padding:0}
/* knob tile: sits in the deck grid like any other button; drag around it to turn, tap to mute */
.pdv.tile{display:flex;position:absolute;inset:0;padding:8%;align-items:center;justify-content:center}
.pdv-kn{height:100%;max-width:100%;aspect-ratio:1;cursor:grab;outline:none;touch-action:none}.pdv-kn svg{width:100%;height:100%;display:block;overflow:visible}
.kbg,.karc{fill:none;stroke-width:5;stroke-linecap:round}.kbg{stroke:color-mix(in srgb,var(--text) 16%,transparent)}.karc{stroke:var(--accent);transition:opacity .2s}
.kdial{fill:var(--s2)}.kdot{fill:var(--accent)}.kn-n{fill:var(--text);font:700 17px system-ui;font-variant-numeric:tabular-nums}.kn-l{fill:var(--muted);font:700 7.5px system-ui;letter-spacing:.14em}
.pdv.act .karc,.pdv.act .kbg{stroke-width:6.5}.pdv.mt .karc,.pdv.mt .kdot{opacity:.3}
.pdv.tile .sw{position:absolute;top:2px;right:2px;margin:0}`;
document.head.append(css);
const SPK='<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5H4z" fill="currentColor"/>';
const ICON=m=>`<svg viewBox="0 0 24 24" aria-hidden="true">${SPK}${m?'<path d="M15.5 9.5l5 5m0-5l-5 5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/>':'<path d="M15.5 9a4 4 0 010 6M18 6.5a8 8 0 010 11" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" fill="none"/>'}</svg>`;
const SWI='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 8h13l-3-3M17 16H4l3 3" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>';
async function req(act,body){try{return await(await fetch(API+"?act="+act,body?{method:"POST",body:JSON.stringify(body)}:undefined)).json()}catch(e){return null}}
function paint(){ctrls.forEach(c=>c.paint())}
async function pull(){if(busy||sending||want!=null||document.hidden||performance.now()-asked<4000&&asked||![...ctrls].some(c=>c.seen()))return;   // not while a slider is off screen, and never two at once
  asked=performance.now();const j=await req("get");asked=0;if(j&&j.ok&&!busy){const ch=st.ok&&(j.v!==st.v||j.mute!==st.mute);st.ok=true;st.v=j.v;st.mute=j.mute;paint();if(ch)ctrls.forEach(c=>c.flash&&c.flash())}else if(j&&!j.ok)st.ok=false}   // moved by the gesture knob or the PC: show it
async function push(){if(sending)return;sending=true;
  while(want!=null){const v=want;want=null;
    if(st.ok){const j=await req("set",{v});if(j&&j.ok===false)st.ok=false}
    if(!st.ok){const d=Math.round((v-st.sent)/2);st.sent=v;if(d)await req("step",{n:d})}   // no audio API: keyboard volume keys, 2% each
    await new Promise(r=>setTimeout(r,60))}
  sending=false}
st.sent=50;
function setVol(v){v=clamp(v);if(v===st.v&&!st.mute)return;st.v=v;if(st.mute){st.mute=false;req("mute",{mute:false})}want=v;push();paint()}
async function toggleMute(){st.mute=!st.mute;paint();const j=await req("mute",{mute:st.mute});if(j&&j.ok)st.mute=j.mute;else if(!st.ok)req("step",{n:0});paint()}
function mount(el,o){o=o||{};let style=o.style||"slider",hide;
  const root=document.createElement("div");root.className="pdv"+(o.wide?" wide":"");root.style.setProperty("--sz",o.size||1);
  const ctl={destroy(){ctrls.delete(ctl);root.remove()},setStyle(s){style=s;build();o.onStyle&&o.onStyle(s)},paint:()=>{},seen:()=>root.getClientRects().length>0};
  const flash=()=>{root.classList.add("show");clearTimeout(hide);hide=setTimeout(()=>root.classList.remove("show"),950)};ctl.flash=flash;
  function tile(){
    root.classList.add("tile");const L=2*Math.PI*42*ARC/360;
    root.innerHTML=`<div class="pdv-kn" tabindex="0" role="slider" aria-label="Volume" aria-valuemin="0" aria-valuemax="100"><svg viewBox="0 0 100 100"><circle class="kbg" cx="50" cy="50" r="42" transform="rotate(135 50 50)" stroke-dasharray="${L} 999"/>
      <circle class="karc" cx="50" cy="50" r="42" transform="rotate(135 50 50)" stroke-dasharray="${L} 999"/><circle class="kdial" cx="50" cy="50" r="30"/>
      <g class="krot" style="transform-origin:50px 50px"><circle class="kdot" cx="50" cy="25.5" r="3"/></g><text class="kn-n" x="50" y="56" text-anchor="middle"></text><text class="kn-l" x="50" y="95" text-anchor="middle">VOLUME</text></svg></div>`;
    const kn=root.firstChild,arc=kn.querySelector(".karc"),rot=kn.querySelector(".krot"),num=kn.querySelector(".kn-n");
    let last=null,moved=0,t0=0,lastTick=-1;const tick=()=>{const s=Math.round(st.v/5);if(s!==lastTick){lastTick=s;window.buzz&&buzz(5)}};
    kn.onpointerdown=e=>{kn.setPointerCapture(e.pointerId);const r=kn.getBoundingClientRect();kn._c=[r.left+r.width/2,r.top+r.height/2];
      last=Math.atan2(e.clientY-kn._c[1],e.clientX-kn._c[0]);moved=0;t0=performance.now();begin()};
    kn.onpointermove=e=>{if(last==null)return;const dx=e.clientX-kn._c[0],dy=e.clientY-kn._c[1];if(Math.hypot(dx,dy)<10)return;
      const a=Math.atan2(dy,dx);let d=a-last;if(d>Math.PI)d-=2*Math.PI;if(d<-Math.PI)d+=2*Math.PI;last=a;moved+=Math.abs(d);
      setVol(st.v+d*180/Math.PI/ARC*100);tick()};
    kn.onpointerup=kn.onpointercancel=()=>{if(last!=null&&moved<.12&&performance.now()-t0<400)toggleMute();last=null;end()};
    kn.onwheel=e=>{e.preventDefault();setVol(st.v+(e.deltaY<0?2:-2))};
    kn.onkeydown=e=>{const k={ArrowRight:2,ArrowUp:2,ArrowLeft:-2,ArrowDown:-2,PageUp:10,PageDown:-10}[e.key];if(k){e.preventDefault();setVol(st.v+k)}else if(e.key==="Enter"||e.key===" "){e.preventDefault();toggleMute()}};
    if(o.onSwitch){const sw=document.createElement("button");sw.className="sw";sw.innerHTML=SWI;sw.setAttribute("aria-label","Switch to the slider");sw.onclick=o.onSwitch;sw.onpointerdown=e=>e.stopPropagation();root.append(sw)}
    ctl.paint=()=>{root.classList.toggle("mt",st.mute);const v=st.mute?0:st.v;arc.style.strokeDashoffset=L*(1-v/100);rot.style.transform=`rotate(${-135+v/100*ARC}deg)`;
      num.textContent=st.mute?"MUTE":st.v+"%";num.style.fontSize=st.mute?"13px":"";kn.setAttribute("aria-valuenow",st.v);kn.setAttribute("aria-valuetext",st.mute?"Muted":st.v+" percent")};ctl.paint()}
  function build(){root.innerHTML="";root.classList.remove("act");if(o.tile)return tile();
    const mu=document.createElement("button");mu.setAttribute("aria-label","Mute");mu.onclick=()=>{toggleMute();flash()};root.append(mu);
    const pct=document.createElement("span");pct.className="pdv-pct";pct.setAttribute("aria-hidden","true");
    let main,upd;
    if(style==="knob"){
      main=document.createElement("div");main.className="pdv-knob";
      main.innerHTML=`<svg viewBox="0 0 48 48"><circle class="pdv-bg" cx="24" cy="24" r="${R+3}" transform="rotate(135 24 24)"/>
        <circle class="pdv-arc" cx="24" cy="24" r="${R+3}" transform="rotate(135 24 24)"/><circle class="pdv-dial" cx="24" cy="24" r="${R-4}"/>
        <g class="pdv-rot" style="transform-origin:24px 24px"><line class="pdv-ind" x1="24" y1="11.5" x2="24" y2="17"/></g></svg>`;
      const arc=main.querySelector(".pdv-arc"),rot=main.querySelector(".pdv-rot"),L=2*Math.PI*(R+3)*ARC/360;
      arc.setAttribute("stroke-dasharray",L+" 999");main.querySelector(".pdv-bg").setAttribute("stroke-dasharray",L+" 999");
      upd=()=>{const v=st.v;arc.style.strokeDashoffset=L*(1-v/100);rot.style.transform=`rotate(${-135+v/100*ARC}deg)`};
      let last=null;
      main.onpointerdown=e=>{main.setPointerCapture(e.pointerId);const r=main.getBoundingClientRect();main._c=[r.left+r.width/2,r.top+r.height/2];
        last=Math.atan2(e.clientY-main._c[1],e.clientX-main._c[0]);begin()};
      main.onpointermove=e=>{if(last==null)return;const dx=e.clientX-main._c[0],dy=e.clientY-main._c[1];if(Math.hypot(dx,dy)<9)return;
        const a=Math.atan2(dy,dx);let d=a-last;if(d>Math.PI)d-=2*Math.PI;if(d<-Math.PI)d+=2*Math.PI;last=a;
        setVol(st.v+d*180/Math.PI/ARC*100*(e.shiftKey?.25:1));flash()};
      main.onpointerup=main.onpointercancel=()=>{last=null;end()};
      main.onwheel=e=>{e.preventDefault();setVol(st.v+(e.deltaY<0?2:-2));flash()};
    }else{
      main=document.createElement("div");main.className="pdv-track";main.innerHTML='<i class="pdv-fill"></i><b class="pdv-thumb"></b>';
      const at=e=>{const r=main.getBoundingClientRect();setVol((e.clientX-r.left)/r.width*100);flash()};let on=false;
      main.onpointerdown=e=>{main.setPointerCapture(e.pointerId);on=true;begin();at(e)};
      main.onpointermove=e=>{if(on)at(e)};main.onpointerup=main.onpointercancel=()=>{on=false;end()};
      main.onwheel=e=>{e.preventDefault();setVol(st.v+(e.deltaY<0?2:-2));flash()};
      upd=()=>{root.style.setProperty("--p",st.v)};
    }
    main.tabIndex=0;main.setAttribute("role","slider");main.setAttribute("aria-label","Volume");main.setAttribute("aria-valuemin","0");main.setAttribute("aria-valuemax","100");
    main.onkeydown=e=>{const k={ArrowRight:2,ArrowUp:2,ArrowLeft:-2,ArrowDown:-2,PageUp:10,PageDown:-10}[e.key];
      if(k){e.preventDefault();setVol(st.v+k);flash()}else if(e.key==="Home"){e.preventDefault();setVol(0);flash()}else if(e.key==="End"){e.preventDefault();setVol(100);flash()}};
    root.append(main,pct);
    if(o.switchable){const sw=document.createElement("button");sw.className="sw";sw.innerHTML=SWI;sw.setAttribute("aria-label","Switch volume style (now "+style+")");
      sw.onclick=o.onSwitch||(()=>ctl.setStyle(style==="knob"?"slider":"knob"));root.append(sw)}
    ctl.paint=()=>{root.classList.toggle("mt",st.mute);mu.innerHTML=ICON(st.mute||st.v===0);mu.setAttribute("aria-pressed",st.mute);
      main.setAttribute("aria-valuenow",st.v);main.setAttribute("aria-valuetext",st.mute?"Muted":st.v+" percent");pct.textContent=st.mute?"Muted":st.v+"%";upd()};
    ctl.paint()}
  function begin(){busy++;root.classList.add("act");flash()}
  function end(){busy=Math.max(0,busy-1);root.classList.remove("act");flash()}
  build();ctrls.add(ctl);el.append(root);return ctl}
req("get").then(j=>{if(j&&j.ok){st.v=st.sent=j.v;st.mute=j.mute}else if(j)st.ok=false;paint()});
poll=setInterval(pull,1000);document.addEventListener("visibilitychange",pull);
window.PDVolume={mount,state:st,pull};
})();
