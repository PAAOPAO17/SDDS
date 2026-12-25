// Hand control: the phone camera watches your hand and turns it into a pointer, taps, swipes, scrolling, volume, copy and paste, on the PC (default) or on the phone.
// Tracking runs on the phone; the camera picture is never sent anywhere, only the finished gestures go to the PC. Loaded by theme.js on every page while it is switched on.
(function(){
if(window.PDHand)return;
const API="/api/x/handcontrol",PATH=location.pathname,root=document.documentElement;
const C=Object.assign({on:false,active:true,target:"pc",cam:"user",onSign:"vulcan",speed:1},(()=>{try{return JSON.parse(localStorage.pdHand||"{}")}catch(e){return{}}})());
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));

// ------------------------------------------------------------------ 1. from 21 hand points to gestures (no page access in here)
const TUNE={sign:600,hold:250,tapMax:500,swipe:1.3,swipeMs:320,dip:.8,pinOn:.28,pinOff:.42,
 // volume: lean the hand from where it was. Nothing below `dead`, `rate` percent a second at `ref`, never faster than `top` times that. A hand swinging faster than `swing` a second is ignored.
 dead:.12,ref:.52,rate:12,top:1.8,swing:2.8};
class Engine{
 constructor(emit){this.emit=emit;this.cut=1.1;this.reset()}
 reset(){Object.assign(this,{pos:null,raw:"",rawT:0,pose:"",poseT:0,kind:"",off:[0,0],hist:[],trail:[],base:0,dip:null,pin:null,closed:-1e9,sign:null,arm:true,slow:0,lastSwipe:[0,-1e9],openT:-1e9,f:null,sy:null,vol:null,seen:false,last:0})}
 // hand = {p:[{x,y}...21] in 0..1 of the picture, already mirrored, w:[{x,y,z}...21] in metres}; asp = picture width / height; t = ms
 feed(hand,asp,t,speed){
  if(!hand){if(this.seen&&t-this.last>350){if(this.pin&&this.pin.held)this.emit("release",this.pos);if(this.vol&&this.vol.on)this.emit("volend");this.reset();this.emit("lost")}return}
  const dt=this.seen?Math.max(1,t-this.last):33;this.last=t;if(!this.seen){this.seen=true;this.emit("found")}
  const p=hand.p,w=hand.w,d2=(a,b)=>Math.hypot((p[a].x-p[b].x)*asp,p[a].y-p[b].y),d3=(a,b)=>Math.hypot(w[a].x-w[b].x,w[a].y-w[b].y,w[a].z-w[b].z);
  const P2=d2(0,9)||1e-6,P3=d3(0,9)||1e-6;
  const ext=m=>(d2(m+3,0)/d2(m+1,0)-1)+(d3(m+3,0)/d3(m+1,0)-1.2)>0;
  const I=ext(5),M=ext(9),R=ext(13),L=ext(17),n=I+M+R+L,pr=(d2(4,8)/P2+d3(4,8)/P3)/2;
  const gap=[d2(8,12),d2(12,16),d2(16,20)].map(v=>v/P2);
  const vulcan=n===4&&gap[1]>.38&&gap[1]>1.55*Math.max(gap[0],gap[2]),horns=I&&L&&!M&&!R;
  const pinch=this.pin?pr<TUNE.pinOff:pr<TUNE.pinOn&&d3(8,0)/P3>1.05;
  const raw=pinch?"pinch":vulcan?"vulcan":horns?"horns":L&&n===1&&d3(4,5)/P3>.45?"call":n===4?"open":n===0?"fist":I&&M&&!R&&!L?"two":I&&!M&&!R&&!L?"point":"";
  if(raw!==this.raw){this.raw=raw;this.rawT=t}
  if(raw&&raw!==this.pose&&t-this.rawT>=60){this.pose=raw;this.poseT=t}
  const palm=[p[9].x*asp/P2,p[9].y/P2];   // in hand sizes, so it works near and far
  this.trail.push([t,palm[0],palm[1]]);while(this.trail.length&&t-this.trail[0][0]>TUNE.swipeMs)this.trail.shift();

  // on / off signs: held still for a moment
  if(raw==="vulcan"||raw==="horns"){const s=this.sign;
   if(!s||s.k!==raw||Math.hypot(palm[0]-s.x,palm[1]-s.y)>.8)this.sign={k:raw,t,x:palm[0],y:palm[1]};
   else if(!s.done&&t-s.t>=TUNE.sign){s.done=true;this.emit("sign",raw)}}
  else if(t-this.rawT>150)this.sign=null;

  // pointer: the index fingertip; while pinching or with an open/closed hand it keeps going from where it was, without a jump
  const rng=.32/speed,map=(x,y)=>[(x-.5)/(2*rng)+.5,(y-.45)/(2*rng)+.5];
  const kind=raw==="pinch"?"p":raw==="open"||raw==="fist"||raw==="vulcan"||raw==="horns"||raw==="call"?"c":raw?"i":this.kind||"i";
  let q=kind==="p"?map((p[4].x+p[8].x)/2,(p[4].y+p[8].y)/2):kind==="c"?map(p[9].x,p[9].y):map(p[8].x,p[8].y);
  if(kind!==this.kind){this.off=this.pos?[this.pos[0]-q[0],this.pos[1]-q[1]]:[0,0];this.kind=kind}
  if(kind==="i"){const k=Math.exp(-dt/180);this.off=[this.off[0]*k,this.off[1]*k]}
  q=[q[0]+this.off[0],q[1]+this.off[1]];
  if(!this.f)this.f={x:q,v:[0,0]};
  else{const f=this.f,a=c=>1/(1+1000/(2*Math.PI*c*dt));   // One Euro filter: steady when slow, quick when fast
   for(let i=0;i<2;i++){f.v[i]+=a(1)*((q[i]-f.x[i])/dt*1000-f.v[i])}
   const c=this.cut+5*Math.hypot(f.v[0],f.v[1]);f.x=[f.x[0]+a(c)*(q[0]-f.x[0]),f.x[1]+a(c)*(q[1]-f.x[1])]}
  const back=ms=>{let r=this.hist[0];for(const h of this.hist)if(h[0]<=t-ms)r=h;return r?[r[1],r[2]]:this.pos||q};

  // touch: the pointing finger dips and comes back. The pointer stays where it was before the dip.
  const len=d2(5,8)/P2;
  if(!this.dip){
   if(this.pose==="point"&&raw==="point"&&t-this.poseT>150&&this.base&&len<TUNE.dip*this.base)this.dip={t,at:back(120),x:palm[0],y:palm[1]};
   else if(raw==="point")this.base+=(len-this.base)*(this.base?(len>this.base?.5:.06):1);
   else if(raw!=="fist")this.base=0}
  else{const D=this.dip;
   if(raw==="pinch"||raw==="open"||raw==="two"||t-D.t>TUNE.tapMax||Math.hypot(palm[0]-D.x,palm[1]-D.y)>.6){this.dip=null;this.base=0;if(raw!=="pinch")this.f=null}
   else if(raw==="point"&&len>.9*this.base){this.dip=null;this.f={x:D.at.slice(),v:[0,0]};this.pos=D.at;if(t-D.t>=50)this.emit("tap",D.at)}}
  if(this.dip)this.pos=this.dip.at;else if(this.f)this.pos=[clamp(this.f.x[0],0,1),clamp(this.f.x[1],0,1)];
  if(!this.dip){this.hist.push([t,...this.pos]);while(t-this.hist[0][0]>400)this.hist.shift()}

  // pinch: short = click, held = pick up
  if(raw==="pinch"){
   if(!this.pin){this.pin={t,at:back(100),held:false}}
   else if(!this.pin.held&&t-this.pin.t>=TUNE.hold){this.pin.held=true;this.emit("hold",this.pin.at)}
   if(this.pin.held)this.closed=t}
  else if(this.pin){const a=this.pin;this.pin=null;
   if(a.held){this.closed=t;this.emit("release",this.pos)}
   else if(raw!=="fist"&&Math.hypot(this.pos[0]-a.at[0],this.pos[1]-a.at[1])<.12)this.emit("tap",a.at)}
  if(this.pose==="fist"&&raw==="fist"&&t-this.poseT>60)this.closed=t;

  // drop: a closed hand opens
  if(this.pose==="open"&&raw==="open"&&t-this.closed<600&&this.poseT>=this.closed-1){this.closed=-1e9;this.arm=false;this.slow=0;this.emit("drop",this.pos)}

  // swipe: a quick sideways wave with the hand open (or two fingers). The way back does not count.
  if(raw==="open"||raw==="two")this.openT=t;
  const a0=this.trail[0],dx=palm[0]-a0[1],dy=palm[1]-a0[2],span=t-a0[0];
  if(span>100&&Math.hypot(dx,dy)/span*1000<1.2){if(!this.slow)this.slow=t;if(t-this.slow>100)this.arm=true}else this.slow=0;
  if(this.arm&&t-this.openT<200&&!this.pin&&Math.abs(dx)>TUNE.swipe&&Math.abs(dx)>1.8*Math.abs(dy)){
   const s=Math.sign(dx);if(s===this.lastSwipe[0]||t-this.lastSwipe[1]>1200){this.lastSwipe=[s,t];this.emit("swipe",s)}
   this.arm=false;this.slow=0;this.sy=null}

  // scroll: two fingers up, the page follows them
  if(this.pose==="two"&&raw==="two"){const y=p[9].y/(2*rng);if(this.sy!=null&&t-this.poseT>90){const m=y-this.sy;if(Math.abs(m)>.0015)this.emit("scroll",m)}this.sy=y}
  else{if(this.sy!=null)this.emit("scrollend");this.sy=null}

  // volume: thumb and little finger out, then lean the hand like turning a knob. Upright again = stop.
  if(raw==="call"){const an=Math.atan2(p[9].y-p[0].y,(p[9].x-p[0].x)*asp);
   if(!this.vol)this.vol={t,at:t,a:an,lean:0,s:0,rate:0,on:false};
   const v=this.vol,d=Math.atan2(Math.sin(an-v.a),Math.cos(an-v.a)),sec=Math.min(.25,(t-v.at)/1000);v.a=an;v.at=t;
   if(!v.on){if(t-v.t>=200){v.on=true;v.lean=0;this.emit("volstart")}}
   else if(sec>0&&Math.abs(d)/sec<TUNE.swing){v.lean+=d;v.s+=.4*(v.lean-v.s);const k=Math.abs(v.s);
    const want=k<=TUNE.dead?0:Math.sign(v.s)*Math.min(TUNE.top,(k-TUNE.dead)/(TUNE.ref-TUNE.dead))*TUNE.rate,lim=(Math.abs(want)>Math.abs(v.rate)?50:150)*sec;
    v.rate+=clamp(want-v.rate,-lim,lim);if(Math.abs(v.rate)>.05)this.emit("vol",v.rate*sec)}}
  else if(this.vol&&(t-this.vol.at>200||!this.vol.on)){if(this.vol.on)this.emit("volend");this.vol=null}
  this.emit("move",this.pos,this.pose)}
}

// ------------------------------------------------------------------ gestures for the PC: one request at a time, always with the newest hand position
const toPc=()=>C.on&&C.target==="pc";
const net={busy:false,ev:[],p:null,msg:"",vol:null,sent:0};
const lampName=()=>state==="err"?"err":state!=="run"?"watch":C.active?(hand?"hand":"on"):(hand?"offhand":"watch");
async function pcSend(){
 if(net.busy||!toPc())return;
 const o={s:lampName(),k:C.active?pose:""};if(net.p){o.p=net.p;net.p=null}if(net.ev.length)o.ev=net.ev.splice(0);if(net.msg){o.msg=net.msg;net.msg=""}if(net.vol!=null){o.vol=net.vol;net.vol=null}
 const now=performance.now();if(!o.p&&!o.ev&&!o.msg&&o.vol==null&&o.s+o.k===net.last&&now-net.sent<1000)return;
 net.busy=true;net.sent=now;net.last=o.s+o.k;
 try{const j=await post("?act=pc",JSON.stringify(o));
  if("copied"in j){if(j.copied)setClip({t:Date.now(),pc:1,p:o.ev.find(e=>e.t==="copy").p});net.msg=j.copied?"Copied. Move, then open your hand to paste it.":"Nothing to copy here"}
  if(j.pasted){net.msg="Pasted"}
 }catch(e){if(o.ev){msg.textContent="The PC did not do that: "+e.message;msg.style.display="block";clearTimeout(say.t);say.t=setTimeout(()=>msg.style.display="none",4000)}}
 net.busy=false;if(net.p||net.ev.length||net.msg||net.vol!=null)pcSend()}
function pcDo(k,a){
 if(k==="tap")net.ev.push({t:"tap",p:a});
 else if(k==="hold")net.ev.push({t:"copy",p:a});
 else if(k==="drop"){const c=clip();if(!c||Date.now()-c.t<1500&&c.p&&Math.hypot(a[0]-c.p[0],a[1]-c.p[1])<.12)return;setClip(null);net.ev.push({t:"paste",p:a})}
 else if(k==="swipe")net.ev.push({t:"key",k:a<0?"right":"left"});
 else if(k==="scroll"){const d=Math.round(a*1500),l=net.ev[net.ev.length-1];if(!d)return;l&&l.t==="wheel"?l.d+=d:net.ev.push({t:"wheel",d})}
 else return;
 pcSend()}
setInterval(()=>{if(up)pcSend()},1000);

// ------------------------------------------------------------------ 2. what you see: light, pointer, frame around the target, messages
const css=document.createElement("style");
css.textContent=`#pdh-l,#pdh-p,#pdh-f,#pdh-g,#pdh-t,#pdh-v{position:fixed;pointer-events:none;z-index:2147483000;box-sizing:border-box}
#pdh-l{top:calc(env(safe-area-inset-top,0px) + 6px);right:calc(env(safe-area-inset-right,0px) + 6px);width:12px;height:12px;border-radius:50%;border:2px solid #8a8f9c;background:none;transition:background .15s,border-color .15s}
#pdh-l[data-s=on]{border-color:#ffd21f;background:#ffd21f;box-shadow:0 0 0 1px #0008,0 0 9px #ffd21f!important}
#pdh-l[data-s=hand]{border-color:#2f8bff;background:#2f8bff;box-shadow:0 0 0 1px #fff8,0 0 11px #2f8bff!important}
#pdh-l[data-s=offhand]{border-color:#2f8bff}#pdh-l[data-s=err]{border-color:#e5484d;background:#e5484d}
#pdh-p{left:0;top:0;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;border:3px solid #fff;background:#2f8bff40;box-shadow:0 0 0 2px #000a!important;display:none;will-change:transform}
#pdh-p i{position:absolute;inset:11px;border-radius:50%;background:#fff}#pdh-p[data-k=pinch]{background:#2f8bffcc}#pdh-p[data-k=two]{border-style:dashed}#pdh-p[data-k=tap]{background:#fff}
#pdh-f{border:3px solid #2f8bff;border-radius:16px;display:none;box-shadow:0 0 0 1px #0008!important}
#pdh-g{left:0;top:0;width:76px;height:76px;margin:16px 0 0 16px;border-radius:14px;border:2px solid #fff;background:#1b1f2a center/cover;display:none;align-items:center;justify-content:center;font-size:32px}
#pdh-t{left:50%;bottom:calc(env(safe-area-inset-bottom,0px) + 22px);transform:translateX(-50%);max-width:86vw;padding:10px 18px;border-radius:999px;background:#10131cf2;color:#fff;font:600 14px/1.35 system-ui;text-align:center;display:none}
#pdh-v{left:50%;top:50%;transform:translate(-50%,-50%);width:210px;padding:18px 20px;border-radius:24px;background:#10131cf2;color:#fff;font:700 34px/1 system-ui;text-align:center;display:none}
#pdh-v u{display:block;height:10px;margin:14px 0 12px;border-radius:9px;background:#ffffff2e;overflow:hidden;text-decoration:none}#pdh-v u i{display:block;height:100%;border-radius:9px;background:#2f8bff}
#pdh-v small{font:600 13px/1.35 system-ui;color:#c3c8d4}`;
const mk=(id,h)=>{const e=document.createElement("div");e.id=id;e.innerHTML=h||"";e.setAttribute("aria-hidden","true");return e};
const light=mk("pdh-l"),ptr=mk("pdh-p","<i></i>"),frame=mk("pdh-f"),ghost=mk("pdh-g"),msg=mk("pdh-t"),dial=mk("pdh-v","<b></b><u><i></i></u><small></small>");msg.removeAttribute("aria-hidden");msg.setAttribute("role","status");
let up=false;const mount=()=>{if(!up){up=true;document.head.append(css);root.append(light,ptr,frame,ghost,msg,dial)}};
const say=(t,ms)=>{msg.textContent=t;msg.style.display="block";clearTimeout(say.t);say.t=setTimeout(()=>msg.style.display="none",ms||2200);if(toPc()){net.msg=t;pcSend()}};
let state="off",hand=false,pos=null,pose="";
const lamp=()=>{light.style.display=C.on?"":"none";light.dataset.s=state==="err"?"err":state!=="run"?"":C.active?(hand?"hand":"on"):(hand?"offhand":"")};
const HOT="button,a,input,select,textarea,label,summary,[onclick],[role=button],.key,.it,.card,.wd,.gsw,#mini,#cover,p[data-i]";
const under=(x,y)=>{for(const [a,b] of [[0,0],[0,-22],[0,22],[-22,0],[22,0]]){const e=document.elementFromPoint(clamp(x+a,0,innerWidth-1),clamp(y+b,0,innerHeight-1)),h=e&&e.closest(HOT);if(h)return{el:e,hot:h,x:clamp(x+a,0,innerWidth-1),y:clamp(y+b,0,innerHeight-1)}}
 return{el:document.elementFromPoint(x,y)||document.body,hot:null,x,y}};
const px=p=>[clamp(p[0]*innerWidth,0,innerWidth-1),clamp(p[1]*innerHeight,0,innerHeight-1)];
function paint(){
 const vis=C.target!=="pc"&&C.active&&hand&&pos&&pose!=="vulcan"&&pose!=="horns"&&pose!=="call";ptr.style.display=vis?"block":"none";
 const c=vis&&clip();ghost.style.display=c?"flex":"none";
 if(!vis){frame.style.display="none";return}
 const [x,y]=px(pos);ptr.style.transform=`translate(${x}px,${y}px)`;if(!ptr.t)ptr.dataset.k=pose;
 if(c){ghost.style.transform=`translate(${Math.min(x,innerWidth-96)}px,${Math.min(y,innerHeight-96)}px)`;const bg=c.url?`url("${CSS.escape?c.url.replace(/["\\]/g,"\\$&"):c.url}")`:"none";if(ghost.bg!==bg){ghost.bg=bg;ghost.style.backgroundImage=bg;ghost.textContent=c.url?"":"📋"}}
 const im=image(x,y),h=(im&&im.el)||under(x,y).hot;
 if(!h||onPc()){frame.style.display="none";return}
 const r=h.getBoundingClientRect();frame.style.display="block";frame.style.left=r.left-4+"px";frame.style.top=r.top-4+"px";frame.style.width=r.width+8+"px";frame.style.height=r.height+8+"px"}
const flash=()=>{ptr.dataset.k="tap";clearTimeout(ptr.t);ptr.t=setTimeout(()=>{ptr.t=0},160)};

// ------------------------------------------------------------------ 3. gestures become touches on the page
const onPc=()=>PATH==="/x/monitor"&&(document.getElementById("v")||{}).style?.display==="block";
const touch=(type,el,pts)=>{const ts=pts.map(([x,y],i)=>new Touch({identifier:90+i,target:el,clientX:x,clientY:y,pageX:x,pageY:y})),end=type==="touchend";
 const e=new TouchEvent(type,{bubbles:true,cancelable:true,composed:true,touches:end?[]:ts,targetTouches:end?[]:ts,changedTouches:ts});el.dispatchEvent(e);return!e.defaultPrevented};
const point=(type,el,x,y)=>el.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,composed:true,pointerId:77,pointerType:"touch",isPrimary:true,clientX:x,clientY:y,button:type==="pointermove"?-1:0,buttons:type==="pointerup"?0:1}));
function tapAt(el,x,y){
 point("pointerdown",el,x,y);let ok=touch("touchstart",el,[[x,y]]);point("pointerup",el,x,y);ok=touch("touchend",el,[[x,y]])&&ok;
 if(!ok)return;
 const r=el.closest("input[type=range]");
 if(r){const b=r.getBoundingClientRect(),lo=+(r.min||0),hi=+(r.max||100);r.value=lo+clamp((x-b.left)/b.width,0,1)*(hi-lo);["input","change"].forEach(t=>r.dispatchEvent(new Event(t,{bubbles:true})));return}
 el.dispatchEvent(new MouseEvent("click",{bubbles:true,cancelable:true,composed:true,view:window,detail:1,clientX:x,clientY:y}));
 if(el.matches("input,textarea"))el.focus()}
function tap(p){const u=under(...px(p));flash();tapAt(u.el,u.x,u.y)}
function swipe(s){
 if(onPc())return keys(s<0?"right":"left");                                   // next / previous picture or slide on the PC
 const ov=document.getElementById("ov"),nx=document.getElementById(s<0?"nx":"pv");
 if(PATH==="/files"&&ov&&nx&&ov.style.display==="flex"&&nx.style.display!=="none")return nx.click();
 const W=innerWidth,H=innerHeight,no="button,input,.seg,.pdv,#bar,#top,#volbar,[data-noswipe]",x0=W*(s<0?.75:.25);let el,y=H*.5;
 for(const f of [.5,.4,.6,.3,.7,.2,.8]){const e=document.elementFromPoint(x0,H*f);if(e&&!e.closest(no)){el=e;y=H*f;break}}
 el=el||document.elementFromPoint(x0,y)||document.body;
 let i=0;point("pointerdown",el,x0,y);touch("touchstart",el,[[x0,y]]);
 const go=()=>{i++;const x=x0+s*W*.45*Math.min(1,i/8);if(i<=8){point("pointermove",el,x,y);touch("touchmove",el,[[x,y]]);return setTimeout(go,16)}point("pointerup",el,x,y);touch("touchend",el,[[x,y]])};go()}
let sc=null;
function scroll(dy){
 if(!pos)return;const [x,y]=px(pos);
 if(onPc()){const v=document.getElementById("v");if(!sc){sc={v,y};touch("touchstart",v,[[x,y],[x+30,y]])}sc.y+=dy*innerHeight;touch("touchmove",v,[[x,sc.y],[x+30,sc.y]]);return}
 if(!sc){const can=e=>{const o=getComputedStyle(e).overflowY;return e.scrollHeight>e.clientHeight+2&&(o==="auto"||o==="scroll")};let e=document.elementFromPoint(x,y);while(e&&e!==root&&!can(e))e=e.parentElement;
  if(!e||e===root){e=[...document.querySelectorAll("body *")].filter(k=>k.clientHeight>innerHeight*.3&&can(k)).sort((a,b)=>b.clientHeight*b.clientWidth-a.clientHeight*a.clientWidth)[0]||document.scrollingElement}
  sc={e,snap:e.style.scrollSnapType,top:e.scrollTop};e.style.scrollSnapType="none"}
 sc.top=clamp(sc.top-dy*innerHeight*1.4,0,sc.e.scrollHeight-sc.e.clientHeight);sc.e.scrollTo({top:sc.top,behavior:"instant"})}
function scrollEnd(){const s=sc;sc=null;if(!s)return;if(s.v)touch("touchend",s.v,[[0,0]]);else s.e.style.scrollSnapType=s.snap}

// ---- copy (pinch and hold) and paste (open your hand)
const post=async(q,b)=>{const r=await fetch(API+q,{method:"POST",body:b});let j={};try{j=await r.json()}catch(e){}if(!r.ok||j.error)throw new Error(j.error||"PC error");return j};
const keys=k=>post("?act=keys",JSON.stringify({k})).catch(e=>say("The PC did not answer: "+e.message));
const clip=()=>{try{const c=JSON.parse(sessionStorage.pdClip||"null");return c&&Date.now()-c.t<120000?c:null}catch(e){return null}};
const setClip=c=>{try{c?sessionStorage.pdClip=JSON.stringify(c):sessionStorage.removeItem("pdClip")}catch(e){}};
function image(x,y){
 for(const e of document.elementsFromPoint(x,y).slice(0,8)){if(e===document.body||e===root||e.closest("button"))return null;const r=e.getBoundingClientRect();if(r.width<40||r.height<40)continue;
  if(e.tagName==="IMG"&&e.naturalWidth&&e.id!=="v")return{el:e,url:e.currentSrc||e.src};
  if(r.width*r.height<innerWidth*innerHeight*.9){const m=/^url\("(.+?)"\)/.exec(getComputedStyle(e).backgroundImage);if(m&&!m[1].startsWith("data:image/svg"))return{el:e,url:m[1]}}}
 return null}
let job=null;
async function grab(p){
 const [x,y]=px(p);
 if(onPc()){tapAt(document.getElementById("v"),x,y);await new Promise(r=>setTimeout(r,180));await keys("copy");setClip({t:Date.now(),pc:1,p});window.buzz&&buzz(30);return say("Copied on the PC. Open your hand where you want it.")}
 const im=image(x,y);if(!im)return say("No picture here. Pinch and hold on a picture to copy it.");
 window.buzz&&buzz(30);say("Copying…",8000);
 const send=async u=>{const r=await fetch(u);if(!r.ok)throw new Error("picture not found");return post("?act=copy",await r.blob())};
 const full=im.url.replace("/api/files/thumb?","/api/files/raw?");                // a thumbnail stands for the real photo
 setClip({t:Date.now(),url:im.url,full,p,from:PATH});
 job=(async()=>{try{await send(full)}catch(e){if(full===im.url)throw e;await send(im.url)}})();
 try{await job;say("Copied. Move, then open your hand to paste it.")}catch(e){setClip(null);say("Could not copy: "+e.message,4000)}}
async function drop(p){
 const c=clip();if(!c)return;
 if((c.from===undefined||c.from===PATH)&&Date.now()-c.t<1500&&c.p&&Math.hypot(p[0]-c.p[0],p[1]-c.p[1])<.12)return;   // let go on the same spot: it stays copied
 setClip(null);try{await job}catch(e){return}
 try{
  if(onPc()){const [x,y]=px(p);tapAt(document.getElementById("v"),x,y);await new Promise(r=>setTimeout(r,180));await post("?act=keys",'{"k":"paste"}');say("Pasted on the PC")}
  else if(PATH==="/files"&&c.full&&typeof path==="string"&&typeof load==="function"){                                  // Files page: save it in the open folder
   const b=await(await fetch(c.full)).blob(),x=(b.type.split("/")[1]||"png").replace("jpeg","jpg").replace(/\W.*/,"");
   const r=await fetch("/api/files/upload?path="+encodeURIComponent(path)+"&name=copy_"+Date.now()+"."+x,{method:"POST",body:b});if(!r.ok)throw new Error("upload failed");load();say("Pasted in this folder")}
  else{await post("?act=keys",'{"k":"paste"}');say("Pasted in the window that is open on the PC")}
  window.buzz&&buzz(30)
 }catch(e){setClip({...c,t:Date.now()});say("Could not paste: "+e.message,4000)}}

// ---- volume: the same Windows volume as the knob and the slider
let V=null;
const volApi=async(q,b)=>{const r=await fetch("/api/x/volume"+q,b?{method:"POST",body:JSON.stringify(b)}:{cache:"no-store"}),j=await r.json();if(!r.ok||!j.ok)throw new Error(r.status===403||r.status===404?"the Volume control feature is off or missing":j.error||"PC error");return j};
function volPaint(dir){if(!V||V.v==null)return;const n=Math.round(V.v);dial.style.display="block";dial.children[0].textContent=(V.mute?"🔇 ":"🔊 ")+n+"%";dial.children[1].firstChild.style.width=n+"%";if(toPc()){net.vol=n;pcSend()}
 dial.children[2].textContent=dir>0?"Louder":dir<0?"Quieter":"Lean right for louder, left for quieter"}
async function volStart(){clearTimeout(volEnd.t);const me=V={v:null,sent:null,busy:false,mute:false};window.buzz&&buzz(30);
 try{const j=await volApi("?act=get");if(V!==me)return;me.v=me.sent=j.v;me.mute=j.mute;volPaint(0)}catch(e){if(V===me)V=null;say("Can't change the volume: "+e.message,4000)}}
function volTurn(d){if(!V||V.v==null)return;V.v=clamp(V.v+d,0,100);volPaint(d);volSend(V,d>0)}
async function volSend(me,up){if(me.busy)return;const n=Math.round(me.v),un=up&&me.mute;if(n===me.sent&&!un)return;me.busy=true;   // one request at a time, always the newest value
 try{if(un){await volApi("?act=mute",{mute:false});me.mute=false}await volApi("?act=set",{v:n});me.sent=n}catch(e){me.v=null;say("Can't change the volume: "+e.message,4000);dial.style.display="none"}
 me.busy=false;if(me.v!=null&&Math.round(me.v)!==me.sent)volSend(me,up)}
function volEnd(){V=null;clearTimeout(volEnd.t);volEnd.t=setTimeout(()=>dial.style.display="none",900)}

// ------------------------------------------------------------------ 4. camera, tracking and on / off
const offSign=()=>C.onSign==="vulcan"?"horns":"vulcan";
const save=()=>{try{localStorage.pdHand=JSON.stringify(C)}catch(e){}};
let err="",cbs=[];const tell=()=>{lamp();cbs.forEach(f=>f(api.status()))};
function setActive(v){if(C.active===v)return;C.active=v;save();scrollEnd();if(!v)setClip(null);window.buzz&&buzz(v?40:20);say(v?"✋ Hand control on":"Hand control off. Show the on sign to use it again.");paint();tell()}
const eng=new Engine((k,a,b)=>{
 if(k==="found"||k==="lost"){hand=k==="found";if(!hand){pos=null;scrollEnd()}paint();return tell()}
 if(k==="sign")return a===C.onSign?setActive(true):a===offSign()&&setActive(false);
 if(k==="volend")return volEnd();
 if(k==="move"){pos=a;pose=b;if(toPc()){if(C.active&&(b==="point"||b==="pinch"||b==="fist"&&clip()))net.p=a;pcSend()}return paint()}
 if(!C.active||document.body.classList.contains("leaving"))return;
 if(k==="volstart")volStart();else if(k==="vol")volTurn(a);else if(toPc())pcDo(k,a);else if(k==="tap")tap(a);else if(k==="hold")grab(a);else if(k==="drop")drop(a);else if(k==="swipe")swipe(a);else if(k==="scroll")scroll(a);else if(k==="scrollend")scrollEnd()});
// PhoneDeck goes to the idle screen when nobody touches it: a hand in front of the camera counts as a touch
setInterval(()=>{if(PATH==="/"&&hand&&C.active&&!toPc())dispatchEvent(new Event("click"))},4000);

const WORK=`self.exports={};self.module={exports:self.exports};
onmessage=async e=>{const m=e.data;try{
 if(m.init){importScripts(m.lib+"vision.js");const V=self.module.exports,mk=d=>V.HandLandmarker.createFromOptions({wasmLoaderPath:m.lib+"wasm.js",wasmBinaryPath:m.lib+"wasm.wasm"},{baseOptions:{modelAssetPath:m.lib+"hand.task",delegate:d},runningMode:"VIDEO",numHands:1,minHandDetectionConfidence:.6,minHandPresenceConfidence:.6,minTrackingConfidence:.5});
  self.pdHand=await mk("CPU");return postMessage({ok:1})}
 const r=self.pdHand.detectForVideo(m.f,m.t);m.f.close();postMessage({p:r.landmarks[0],w:r.worldLandmarks[0]})
}catch(x){postMessage({err:String(x&&x.message||x)})}}`;
let run=0,worker=null,stream=null,vid=null;
const ask=(w,m,t)=>new Promise((ok,no)=>{const to=setTimeout(()=>no(new Error("hand tracking stopped answering")),30000);w.onmessage=e=>{clearTimeout(to);e.data.err?no(new Error(e.data.err)):ok(e.data)};w.onerror=e=>{clearTimeout(to);no(new Error(e.message||"hand tracking failed"))};w.postMessage(m,t||[])});
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function closeCam(){if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;if(vid)vid.srcObject=null}
function stop(){run++;closeCam();if(worker)worker.terminate();worker=null;hand=false;pos=null;pose="";scrollEnd();eng.reset();state="off";if(up)paint();tell()}
async function start(){
 stop();if(!C.on||document.hidden||PATH==="/x/webcam")return;   // that page needs the camera for itself
 mount();const me=run,live=()=>me===run;state="load";err="";tell();
 try{
  let s=await(await fetch(API)).json();
  if(!s.ready||PATH==="/x/handcontrol")s=await post("?act=setup");
  while(!s.ready){if(!live())return;if(s.error)throw new Error(s.error);err="Getting the hand tracking files, once only: "+s.pct+"%";tell();await wait(1000);s=await(await fetch(API)).json()}
  err="";
  try{const c=await(await fetch("/api/x/webcam")).json();if(c.running)throw Object.assign(new Error("The PC is using the phone camera (Phone webcam). Hand control comes back when that stops."),{again:15000})}catch(e){if(e.again)throw e}
  if(!live())return;
  if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia))throw new Error("This phone app can't open the camera. Install the newest PhoneDeck app.");
  const cam=navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:C.cam},width:{ideal:640},height:{ideal:480},frameRate:{ideal:30}}});
  const w=worker=new Worker(URL.createObjectURL(new Blob([WORK],{type:"text/javascript"})));
  const rdy=ask(w,{init:1,lib:location.origin+API+"/lib/"+s.ver+"/"});rdy.catch(()=>{});
  const st=await cam;if(!live())return st.getTracks().forEach(t=>t.stop());stream=st;
  st.getVideoTracks()[0].onended=()=>{if(live())fail(Object.assign(new Error("Another app took the camera."),{again:5000}))};
  if(!vid){vid=document.createElement("video");vid.muted=true;vid.playsInline=true;vid.style.cssText="position:fixed;width:2px;height:2px;opacity:.01;pointer-events:none;left:0;bottom:0";root.append(vid)}
  vid.srcObject=st;await vid.play();await rdy;if(!live())return;
  state="run";tell();const mir=C.cam==="user";let last=0,seenT=0;
  while(live()){
   const t0=performance.now();
   if(vid.videoWidth&&t0>last){last=t0;const W=vid.videoWidth,H=vid.videoHeight,k=Math.min(1,384/Math.max(W,H));
    const f=await createImageBitmap(vid,{resizeWidth:Math.round(W*k),resizeHeight:Math.round(H*k)});if(!live())return f.close();
    const r=await ask(w,{f,t:t0},[f]);if(!live())return;
    const h=r.p&&{p:r.p.map(q=>({x:mir?1-q.x:q.x,y:q.y})),w:r.w};if(h)seenT=t0;
    eng.feed(h,W/H,t0,C.speed);if(api.onframe)api.onframe(vid,h)}
   const idle=performance.now()-seenT>1500;                          // rest between looks when there is no hand: saves battery and heat
   await wait(Math.max(4,(idle?(C.active?110:220):C.active?30:70)-(performance.now()-t0)))}
 }catch(e){if(live())fail(e)}}
function fail(e){
 const n=e.name,m=n==="NotAllowedError"?"The camera is not allowed. Install the newest PhoneDeck app, then allow Camera when it asks.":n==="NotReadableError"?"Another app is using the camera.":n==="NotFoundError"?"No camera found.":e.message||String(e);
 const again=e.again||(n==="NotReadableError"?10000:0);stop();state="err";err=m;tell();if(PATH!=="/x/handcontrol"&&!fail.said){fail.said=1;say(m,5000)}
 if(again){const r=run;setTimeout(()=>{if(r===run)start()},again)}}
document.addEventListener("visibilitychange",()=>{if(C.on)document.hidden?stop():start()});
addEventListener("pagehide",stop);addEventListener("pageshow",e=>{if(e.persisted&&C.on)start()});
const api=window.PDHand={Engine,cfg:C,onframe:null,watch:f=>{cbs.push(f);f(api.status())},status:()=>({state,err,hand,pose,active:C.active,on:C.on}),
 set(o){const pc=toPc(),cam=o.cam&&o.cam!==C.cam,on="on"in o&&o.on!==C.on;Object.assign(C,o);save();if(on||cam){if(on&&C.on)C.active=true;save();C.on?start():stop()}eng.cut=C.target==="pc"?.7:1.1;if(pc&&!toPc())navigator.sendBeacon(API+"?act=pc",JSON.stringify({s:"",k:""}));paint();tell()}};eng.cut=C.target==="pc"?.7:1.1;
if(C.on){if(document.body)start();else document.addEventListener("DOMContentLoaded",start)}
})();
