// Eye + hand control: the phone camera follows your eyes to move the PC mouse pointer, and your hand to click, right-click, swipe, scroll, change the volume, copy and paste.
// Settings can hand the pointer to a finger instead, or control the phone screen (finger only).
// Tracking runs on the phone; the camera picture is never sent anywhere, only the finished gestures go to the PC. Loaded by theme.js on every page while it is switched on.
(function(){
if(window.PDHand)return;
const API="/api/x/handcontrol",PATH=location.pathname,root=document.documentElement;
const C=Object.assign({on:false,active:true,target:"pc",ptr:"eyes",web:true,cam:"user",onSign:"vulcan",speed:1},(()=>{try{return JSON.parse(localStorage.pdHand||"{}")}catch(e){return{}}})());
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));

// ------------------------------------------------------------------ 1. from 21 hand points to gestures (no page access in here)
const TUNE={sign:600,hold:250,tapMax:500,swipe:1.3,swipeMs:320,dip:.8,pinOn:.28,pinOff:.42,
 // volume: lean the hand from where it was. Nothing below `dead`, `rate` percent a second at `ref`, never faster than `top` times that. A hand swinging faster than `swing` a second is ignored.
 dead:.12,ref:.52,rate:12,top:1.8,swing:2.8};
class Engine{
 constructor(emit){this.emit=emit;this.cut=1.1;this.reset()}
 reset(){Object.assign(this,{pos:null,raw:"",rawT:0,pose:"",poseT:0,kind:"",off:[0,0],hist:[],trail:[],base:0,dip:null,pin:null,closed:-1e9,sign:null,arm:true,slow:0,lastSwipe:[0,-1e9],openT:-1e9,f:null,sy:null,vol:null,tri:null,seen:false,last:0})}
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
  const raw=pinch?"pinch":vulcan?"vulcan":horns?"horns":L&&n===1&&d3(4,5)/P3>.45?"call":n===4?"open":n===0?"fist":I&&M&&R&&!L?"three":I&&M&&!R&&!L?"two":I&&!M&&!R&&!L?"point":"";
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

  // right click: three fingers up, held for a moment. Once per time you show them (an opening hand passes through this shape much faster).
  if(raw==="three"){if(!this.tri)this.tri={t,at:back(80)};else if(!this.tri.done&&t-this.tri.t>=350){this.tri.done=true;this.emit("rtap",this.tri.at)}this.tri.last=t}
  else if(this.tri&&t-this.tri.last>200)this.tri=null;
  // click: the pointing finger dips and comes back. The pointer stays where it was before the dip.
  const len=d2(5,8)/P2;
  if(!this.dip){
   if(this.pose==="point"&&(raw==="point"||raw==="fist"||raw==="")&&t-this.poseT>150&&this.base&&len<TUNE.dip*this.base)this.dip={t,at:back(120),x:palm[0],y:palm[1]};
   else if(raw==="point")this.base+=(len-this.base)*(this.base?(len>this.base?.5:.06):1);
   else if(raw!=="fist")this.base=0}
  else{const D=this.dip;
   if(raw==="pinch"||raw==="open"||raw==="two"||raw==="three"||t-D.t>TUNE.tapMax||Math.hypot(palm[0]-D.x,palm[1]-D.y)>.6){this.dip=null;this.base=0;if(raw!=="pinch")this.f=null}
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
  if(this.pose==="two"&&raw==="two"&&!this.dip){const y=p[9].y/(2*rng);if(this.sy==null||t-this.poseT<=90){this.sy=this.sy0=y;this.sOn=false}else if(this.sOn||Math.abs(y-this.sy0)>.04){this.sOn=true;const m=y-this.sy;if(Math.abs(m)>.0015)this.emit("scroll",m);this.sy=y}else this.sy=y}
  else{if(this.sy!=null&&this.sOn)this.emit("scrollend");this.sy=null}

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

// Several hands in view (left, right, one resting on the mouse): follow the raised one and stay with it. up = how much a hand points upwards, -1..1
const Pick=class{constructor(){this.at=null;this.t=-1e9}
 up(h){const a=h.p[0],b=h.p[9];return(a.y-b.y)/(Math.hypot((a.x-b.x)*1.6,a.y-b.y)||1)}
 best(L,t){if(t-this.t>400)this.at=null;let g=null,s=-1;
  for(const h of L||[]){const u=this.up(h),near=this.at&&Math.hypot(h.p[0].x-this.at[0],h.p[0].y-this.at[1])<.2;if(u<(near?-.2:.35))continue;const v=u+Math.min(1,3*Math.hypot(h.p[0].x-h.p[9].x,h.p[0].y-h.p[9].y))+(near?2:0);if(v>s){s=v;g=h}}
  if(g){this.at=[g.p[0].x,g.p[0].y];this.t=t}return g}};
// ------------------------------------------------------------------ from a face to a point on the screen (no page access in here)
const Gaze={
 // what the pointer is worked out from: where each iris sits between the corners of its eye, how the eyes look, and how the head is turned and placed
 features(l,b,m){
  const eye=(a,c,i,u,d)=>{const dx=l[c].x-l[a].x,dy=l[c].y-l[a].y,w2=dx*dx+dy*dy||1e-9,px=l[i].x-(l[a].x+l[c].x)/2,py=l[i].y-(l[a].y+l[c].y)/2;return[(px*dx+py*dy)/w2,(py*dx-px*dy)/w2,Math.hypot(l[u].x-l[d].x,l[u].y-l[d].y)/Math.sqrt(w2)]};
  const A=eye(0,1,8,2,3),B=eye(4,5,9,6,7),z=Math.abs(m[14])||1;
  return[A[0],B[0],A[1],B[1],(A[2]+B[2])/2,(b.eyeLookOutLeft-b.eyeLookInLeft+b.eyeLookInRight-b.eyeLookOutRight)/2,(b.eyeLookUpLeft+b.eyeLookUpRight-b.eyeLookDownLeft-b.eyeLookDownRight)/2,
   Math.atan2(m[8],m[10]),Math.asin(clamp(-m[9],-1,1)),Math.atan2(m[1],m[5]),m[12]/z,m[13]/z,Math.log(z)]},
 FLOOR:[.03,.03,.015,.015,.03,.1,.1,.08,.08,.08,.04,.04,.1],
 // The webcam adds what two trained networks see. pt: 4 numbers = where WebEyeTrack thinks you look, hid: 32 more = how it got there, mir: the same 36 for the mirror image, mob: the direction MobileGaze sees (from the whole face).
 // all: one map from all of these to the movement of the gaze, learned from webcam recordings of 43 people looking at known dots (Eye of the Typer dataset, webgazer.cs.brown.edu/data). It only says how the gaze moves; calibration fits it to you.
 // Each kind is good where the others are weak, so several mixes are worked out and averaged; the ones that predict left-out dots best count most.
 KINDS:{lm:[0,13],pt:[13,17],hid:[17,49],mir:[49,85],mob:[85,87]},
 floor:i=>i<13?Gaze.FLOOR[i]:i<17?.02:i<85?.15:.02,
 ALL:{sd:[.0723,.0704,.0159,.0181,.0372,.328,.114,.08,.08,.08,.04,.04,.1,.302,.244,.303,.224,.49,.169,.15,.15,.15,.342,.15,.277,.15,.349,.15,.213,.15,.156,.254,.15,.15,.15,.319,.15,.15,.15,.15,.15,.238,.15,.15,.449,.15,.416,.15,.15,.302,.236,.3,.211,.503,.16,.15,.15,.15,.329,.15,.27,.15,.338,.15,.205,.15,.15,.242,.15,.15,.15,.301,.15,.15,.15,.15,.15,.252,.15,.15,.427,.15,.407,.15,.15,.201,.122],x:[-.0491,-.0365,-.0217,.0398,.00634,-.0324,-.00653,-.0353,.0175,.0403,-.0469,.0189,-.000553,.0114,.00986,.0268,.00292,.00212,.0176,.0,.0,-.00169,-.00213,.0,-.00204,.0,-.00602,.0,-.00837,.0328,-.00399,-.0217,.00458,.0,.0,-.0224,.0,.0,.0,.0325,.0,.0262,.00806,.0,-.00977,.0,.00541,-.0146,.0,-.0132,-.0105,-.0342,.00514,-.00866,-.00147,.0,.0,.00198,-.00173,.0,-.00882,.0,-.0103,.0,-.00686,-.029,-.00238,.0254,.00127,.0,.0,.0252,.0,.0,.0,-.0385,.0,-.0302,-.0048,.0,.0203,.0,-.006,.0301,.0,.0426,.000946],y:[.0114,-.0096,.0356,.0583,.00804,-.00578,.00307,-.00012,.0275,-.0197,-.0251,-.0947,.0465,.00937,.0181,.00817,.0142,.0141,-.0174,.0,.0,-.0302,.00125,.0,.0211,.0,.0228,.0,.0141,.0305,-.0161,.000118,-.00574,.0,.0,-.00294,.0,.0,.0,-.00792,.0,-.00621,-.00799,.0,.0159,.0,.0216,-.0377,.0,.0165,.0322,-.00783,.0215,.0104,-.0304,.0,.0,-.0445,-.00353,.0,.0346,.0,.0381,.0,.0258,.0175,-.0252,-.0274,-.00653,.0,.0,.0075,.0,.0,.0,.00609,.0,-.01,.014,.0,.0252,.0,.00535,.00357,.0,.00653,-.0594]},
 all(M,f){const o=[0,0];M.mid.forEach((m,i)=>{const z=clamp((f[i]-m)/Gaze.ALL.sd[i],-6,6);o[0]+=z*Gaze.ALL.x[i];o[1]+=z*Gaze.ALL.y[i]});return[o[0]*9,o[1]*9]},
 mixes(n){return n>=87?[["lm","pt","hid","mob","all"],["all"],["pt","mob"]]:n>=49?[["lm","pt","hid"],["pt"]]:[["lm"]]},
 row(M,f){const z=M.ix.map((i,k)=>clamp((f[i]-M.mu[k])/M.sd[k],-6,6)),r=[1,...z.map((v,k)=>v*M.sc[k])];if(M.mid)r.push(...Gaze.all(M,f));if(M.ix[0]===0){const h=(z[0]+z[1])/2,v=(z[2]+z[3])/2;r.push(h*h/2,v*v/2,h*v/2)}return r},
 // how badly each dot fits the others: {dot: distance, in screen heights}
 miss(S){const o={};for(const g of new Set(S.map(s=>s.g))){const M=Gaze.fit(S.filter(s=>s.g!==g),true),L=S.filter(s=>s.g===g),P=L.map(s=>Gaze.at(M,s.f)),a=[0,1].map(i=>P.reduce((q,p)=>q+p[i],0)/P.length);o[g]=Math.hypot((a[0]-L[0].x)*1.78,a[1]-L[0].y)}return o},
 // samples: [{f,x,y,g}] with g = which dot. old: samples of earlier calibrations in the same shape, with s = which one: they teach how your eyes move, the newest one says where zero is.
 // The strength of the smoothing is the one that predicts left-out dots of the newest calibration best.
 HEAD:.5,
 part(S,names,quick,old){const cnt={};S.forEach(s=>cnt[s.g]=(cnt[s.g]||0)+1);const M={ix:[],sc:[],mu:[],sd:[]};
  for(const k of names){if(k==="all"){const G=S.filter(s=>s.g!=="head"),t=G.reduce((q,s)=>q+1/cnt[s.g],0);M.mid=Gaze.ALL.sd.map((_,i)=>G.reduce((q,s)=>q+s.f[i]/cnt[s.g],0)/t);continue}const [a,b]=Gaze.KINDS[k];for(let i=a;i<b;i++){M.ix.push(i);M.sc.push(names.length>1?3/Math.sqrt(b-a):1)}}      // every kind has the same say, however many numbers it has
  for(const i of M.ix){const v=S.map(s=>s.f[i]),m=v.reduce((a,c)=>a+c,0)/v.length;M.mu.push(m);M.sd.push(Math.max(Gaze.floor(i),Math.sqrt(v.reduce((a,c)=>a+(c-m)**2,0)/v.length)))}
  // one table per dot (sums of products), so leaving a dot out is a subtraction
  const T=new Map(),put=(s,k,now)=>{const x=Gaze.row(M,s.f),n=x.length;let t=T.get(k);if(!t)T.set(k,t={k,g:s.g,now,n:0,m:new Float64Array(n),y:[s.x,s.y],A:new Float64Array(n*n)});t.n++;for(let i=0;i<n;i++){t.m[i]+=x[i];for(let j=0;j<=i;j++)t.A[i*n+j]+=x[i]*x[j]}};
  S.forEach(s=>put(s,s.g,true));(old||[]).forEach(s=>{if(s.g!=="head")put(s,s.s+"|"+s.g,false)});
  const G=[...T.values()],n=G[0].m.length;for(const t of G){t.w=t.g==="head"?Gaze.HEAD:1;for(let i=0;i<n;i++)t.m[i]/=t.n}
  const sum=new Float64Array(n*n),sy=[new Float64Array(n),new Float64Array(n)],now=G.filter(t=>t.now&&t.g!=="head");let tw=0;
  const add=(t,q)=>{const c=q*t.w/t.n;for(let i=0;i<n*n;i++)sum[i]+=c*t.A[i];for(const k of[0,1])for(let i=0;i<n;i++)sy[k][i]+=q*t.w*t.m[i]*t.y[k];tw+=q*t.w};
  const at=(B,t)=>B.map(b=>b.reduce((q,v,i)=>q+v*t.m[i],0));
  const solve=(lam,skip)=>{const A=Array.from({length:n},(_,i)=>{const r=new Float64Array(n+2);for(let j=0;j<n;j++)r[j]=j<=i?sum[i*n+j]:sum[j*n+i];r[n]=sy[0][i];r[n+1]=sy[1][i];if(i)r[i]+=lam*tw;return r});
   for(let i=0;i<n;i++){let p=i;for(let r=i+1;r<n;r++)if(Math.abs(A[r][i])>Math.abs(A[p][i]))p=r;[A[i],A[p]]=[A[p],A[i]];const d=A[i][i]||1e-12;for(let r=i+1;r<n;r++){const q=A[r][i]/d;if(q)for(let c=i;c<n+2;c++)A[r][c]-=q*A[i][c]}}
   const B=[0,1].map(k=>{const x=new Array(n);for(let i=n-1;i>=0;i--){let v=A[i][n+k];for(let c=i+1;c<n;c++)v-=A[i][c]*x[c];x[i]=v/(A[i][i]||1e-12)}return x});
   if(old&&old.length){const L=now.filter(t=>t!==skip),e=[0,0];for(const t of L){const q=at(B,t);e[0]+=t.y[0]-q[0];e[1]+=t.y[1]-q[1]}B[0][0]+=.8*e[0]/L.length;B[1][0]+=.8*e[1]/L.length}
   return B};
  G.forEach(t=>add(t,1));let best={lam:.01,e:.1};
  if(!quick){best=null;const E=[.0003,.001,.003,.01,.03,.1,.3].map(lam=>({lam,e:0}));for(const t of now){add(t,-1);for(const q of E){const p=at(solve(q.lam,t),t);q.e+=Math.hypot((p[0]-t.y[0])*1.78,p[1]-t.y[1])/now.length}add(t,1)}for(const q of E)if(!best||q.e<best.e)best=q}
  M.loo=best.e;M.B=solve(best.lam);return M},
 fit(S,quick,old){const n=Math.min(...S.map(s=>s.f.length)),O=(old||[]).filter(s=>s.f.length>=n),go=O=>{const P=Gaze.mixes(n).slice(0,quick?1:9).map(m=>Gaze.part(S,m,quick,O)),t=P.reduce((q,p)=>q+1/(p.loo*p.loo+1e-4),0);
   P.forEach(p=>p.w=1/(p.loo*p.loo+1e-4)/t);return{n,P,off:[0,0],loo:P.reduce((q,p)=>q+p.w*p.loo,0),past:new Set(O.map(s=>s.s)).size}};
  const A=go([]);if(!O.length)return A;const B=go(O);return B.loo<A.loo*1.1+.01?B:A},                  // earlier calibrations that do not fit any more (another place for the webcam) stay out
 raw(M,f){const o=M.off.slice();for(const p of M.P){const r=Gaze.row(p,f);for(const k of[0,1])o[k]+=p.w*r.reduce((a,v,j)=>a+v*p.B[k][j],0)}return o},
 // places you corrected yourself pull the pointer over when you look near them again
 at(M,f){const o=Gaze.raw(M,f);if(!M.fix||!M.fix.length)return o;let c=0,x=0,y=0;for(const q of M.fix){const w=Math.exp(-(((o[0]-q[0])*1.78)**2+(o[1]-q[1])**2)/.045);c+=w;x+=w*q[2];y+=w*q[3]}return[o[0]+x/(c+.3),o[1]+y/(c+.3)]},
 pins(M,S){const c={};S.forEach(s=>{if(s.g[0]==="c")(c[s.g]=c[s.g]||[]).push(s)});M.fix=Object.values(c).map(L=>{const P=L.map(s=>Gaze.raw(M,s.f)),p=[0,1].map(i=>P.reduce((q,v)=>q+v[i],0)/P.length);return[p[0],p[1],L[0].x-p[0],L[0].y-p[1]]});return M}};
// Steady pointer: it rests while you look at one spot and jumps when you look somewhere else
class Fix{
 constructor(){this.gap=.1;this.reset()}
 reset(){this.buf=[];this.fix=null;this.n=0;this.out=[];this.pos=null}
 push(g){this.buf.push(g);if(this.buf.length>5)this.buf.shift();
  const md=i=>this.buf.map(b=>b[i]).sort((a,b)=>a-b)[this.buf.length>>1],q=[md(0),md(1)];
  if(!this.fix){this.fix=q;this.n=1}
  else if(Math.hypot((q[0]-this.fix[0])*1.78,q[1]-this.fix[1])>this.gap){const o=this.out[this.out.length-1];if(o&&Math.hypot((q[0]-o[0])*1.78,q[1]-o[1])>this.gap)this.out=[];this.out.push(q);if(this.out.length>=3){this.fix=[0,1].map(i=>this.out.reduce((a,o)=>a+o[i],0)/this.out.length);this.n=3;this.out=[]}}
  else{this.out=[];this.n=Math.min(25,this.n+1);this.fix=this.fix.map((v,i)=>v+(q[i]-v)/this.n)}
  this.pos=this.pos?this.pos.map((v,i)=>v+(this.fix[i]-v)*.55):this.fix.slice();return this.pos.map(v=>clamp(v,0,1))}
}

// ------------------------------------------------------------------ gestures for the PC: one request at a time, always with the newest hand position
const toPc=()=>C.on&&C.target==="pc",byEye=()=>toPc()&&C.ptr==="eyes";
const net={busy:false,ev:[],p:null,msg:"",vol:null,sent:0};
const lampName=()=>state==="err"?"err":state!=="run"?"watch":C.active?(hand?"hand":"on"):(hand?"offhand":"watch");
async function pcSend(){
 if(net.busy||!toPc())return;
 const o={v:2,...(eye.fixing?{fix:1,hint:eye.hint}:{}),s:lampName(),k:!C.active?"":byEye()?(pose==="pinch"?"pinch":eye.ok&&ready()?"eye":""):pose};if("cal"in net){o.cal=net.cal;delete net.cal}if(net.p){o.p=net.p;net.p=null}if(net.ev.length){const L=net.ev.splice(0);if(!eye.fixing)o.ev=L}if(net.msg){o.msg=net.msg;net.msg=""}if(net.vol!=null){o.vol=net.vol;net.vol=null}
 const now=performance.now();if(!o.p&&!o.ev&&!o.msg&&!("cal"in o)&&o.vol==null&&o.s+o.k===net.last&&now-net.sent<1000)return;
 net.busy=true;net.sent=now;net.last=o.s+o.k;
 try{const j=await post("?act=pc",JSON.stringify(o));if(o.cal)net.shown=!!j.shown;if(j.click&&!eye.fixing)learn(j.click);if(j.spot&&eye.fixing)eye.spot=j.spot;
  if("copied"in j){if(j.copied)setClip({t:Date.now(),pc:1,p:o.ev.find(e=>e.t==="copy").p||undefined});net.msg=j.copied?"Copied. Move, then open your hand to paste it.":"Nothing to copy here"}
  if(j.pasted){net.msg="Pasted"}
 }catch(e){if(o.ev){msg.textContent="The PC did not do that: "+e.message;msg.style.display="block";clearTimeout(say.t);say.t=setTimeout(()=>msg.style.display="none",4000)}}
 net.busy=false;if("cal"in net||net.p||net.ev.length||net.msg||net.vol!=null)pcSend()}
function pcDo(k,a){
 if(byEye()&&k!=="swipe"&&k!=="scroll")a=ready()&&performance.now()-eye.seen<1500&&eye.at||null;   // the eyes say where, the hand says what
 if(k==="tap"||k==="rtap")net.ev.push({t:k,p:a,eye:byEye()});
 else if(k==="hold")net.ev.push({t:"copy",p:a,eye:byEye()});
 else if(k==="drop"){const c=clip();if(!c||Date.now()-c.t<1500&&c.p&&a&&Math.hypot(a[0]-c.p[0],a[1]-c.p[1])<.12)return;setClip(null);net.ev.push({t:"paste",p:a,eye:byEye()})}
 else if(k==="swipe")net.ev.push({t:"key",k:a<0?"right":"left"});
 else if(k==="scroll"){const d=Math.round(a*1500),l=net.ev[net.ev.length-1];if(!d)return;l&&l.t==="wheel"?l.d+=d:net.ev.push({t:"wheel",d})}
 else return;
 pcSend()}
setInterval(()=>{if(up)pcSend()},1000);

// ---- eyes: the phone camera and the PC webcam each make their own guess; the guesses are mixed, the more exact camera counting more
const NEW=()=>({t:-1e9,at:null,blink:-1e9});
const eye={M:{},phone:NEW(),web:NEW(),fix:new Fix(),at:null,ok:"",seen:-1e9,take:null,busy:false,stop:false,web_msg:""};
try{const m=JSON.parse(localStorage.pdEyes4||"{}");if(m.phone||m.web)eye.M=m}catch(e){}
const saveEyes=()=>{try{localStorage.pdEyes4=JSON.stringify(eye.M)}catch(e){}};
const upright=()=>!vid||!vid.videoWidth||vid.videoHeight>=vid.videoWidth;
const model=k=>{const m=eye.M[k];return m&&(k==="web"?C.web:m.up===upright())?m:null};       // the phone must be turned the way it was at calibration
const ready=()=>!!(model("phone")||model("web"));
const mix=(L,now)=>{                                                                        // L: {phone:[x,y], web:[x,y]}
 const g=Object.keys(L).map(k=>({p:L[k],e:eye.M[k].err,q:Math.hypot(eye.M[k].err[0]*1.78,eye.M[k].err[1])})).sort((a,b)=>a.q-b.q);
 if(g.length===2&&Math.hypot((g[0].p[0]-g[1].p[0])*1.78,g[0].p[1]-g[1].p[1])>.4)g.pop();      // they disagree badly: trust the better one
 return[0,1].map(i=>{const w=g.map(q=>1/(q.e[i]*q.e[i]+.0004)),t=w.reduce((a,b)=>a+b,0);return g.reduce((a,q,n)=>a+q.p[i]*w[n],0)/t})};   // one camera can be better sideways, the other up and down
const sane=p=>p[0]>-.35&&p[0]<1.35&&p[1]>-.45&&p[1]<1.45;                                     // far off the screen: you look elsewhere, or the camera reads you wrong
// A click with the real mouse shows where you looked at that moment: use it to correct both cameras a little
function learn(c){const t=performance.now();let n=0;if(eye.busy)return;
 for(const k of["phone","web"]){const M=model(k),E=eye[k];if(!M||!E.at||t-E.t>400)continue;const d=[c[0]-E.at[0],c[1]-E.at[1]];if(Math.hypot(d[0]*1.78,d[1])>.45)continue;M.off=[0,1].map(i=>clamp(M.off[i]+.3*d[i],-.4,.4));n++}
 if(n){eye.fix.reset();saveEyes()}}
function eyeSeen(){const n=performance.now(),k=["phone","web"].filter(q=>n-eye[q].t<700).join("+");if(k!==eye.ok){eye.ok=k;tell()}}
function look(k,f,t){
 const E=eye[k];E.t=eye.seen=t;eyeSeen();if(eye.fixing){eye.buf.push([k,f,t]);while(t-eye.buf[0][2]>2500)eye.buf.shift()}
 if(eye.take)return eye.take(k,f);
 const M=model(k);if(!M||!C.active||eye.busy||f.length<M.n)return;                              // (the big network needs a moment after a start)
 E.at=Gaze.at(M,f);if(!sane(E.at)){E.at=null;return}
 if(eng.dip||eng.pin&&!eng.pin.held)return;                                                  // do not move while clicking
 const L={};for(const q of["phone","web"])if(model(q)&&eye[q].at&&t-eye[q].t<250)L[q]=eye[q].at;
 if(!Object.keys(L).length)return;eye.fix.gap=clamp(eye.M.err?1.3*Math.hypot(eye.M.err[0]*1.78,eye.M.err[1]):.1,.1,.2);eye.at=eye.fix.push(mix(L));net.p=eye.at;pcSend()}
function onFace(r,t){
 if(!r||!r.l)return eyeSeen();
 if(r.b.eyeBlinkLeft>.5||r.b.eyeBlinkRight>.5){eye.phone.blink=t;return}if(t-eye.phone.blink<120)return;     // a blink pulls the eyes away
 look("phone",Gaze.features(r.l,r.b,r.m),t)}
const nap=ms=>new Promise(r=>setTimeout(r,ms));
// the webcam is read on the PC (same measurements); the phone asks for the newest ones
async function webLoop(live){let n=-1,hn=-1;while(live()){
 if(!toPc()||!C.web||document.hidden){if(eye.web_msg){eye.web_msg="";tell()}await nap(400);continue}
 try{const j=await(await fetch(API+"?act=eyes"+(byEye()&&(C.active||eye.busy)?"":"&face=0"),{cache:"no-store"})).json();if(j.msg!==eye.web_msg){eye.web_msg=j.msg||"";eye.web_need=!!j.need;tell()}
  eye.info=j.info;eye.big=j.big||"";if(j.f)eye.len=j.f.length;if(j.n!==n){n=j.n;const t=performance.now();if(j.f&&byEye())look("web",j.f,t);
   if(j.hn!==hn){hn=j.hn;hands("web",(j.h||[]).map(q=>({p:Array.from({length:21},(_,i)=>({x:1-q[i*2],y:q[i*2+1]})),w:Array.from({length:21},(_,i)=>({x:q[42+i*3],y:q[43+i*3],z:q[44+i*3]}))})),16/9,t)}}await nap(j.on?45:1500)}catch(e){await nap(1500)}eyeSeen()}}
const showDot=async c=>{net.cal=c;for(let i=0;i<60;i++){pcSend();await nap(50);if(!("cal"in net)&&!net.busy)break}};
const both=S=>["phone","web"].filter(k=>S[k].length);
async function collect(ms,min){const S={phone:[],web:[]},most=()=>Math.max(S.phone.length,S.web.length),slow=()=>["phone","web"].some(k=>performance.now()-eye[k].t<900&&S[k].length<Math.min(min,7));eye.take=(k,f)=>{if(!eye.min||k!=="web"||f.length>=eye.min)S[k].push(f)};const t0=performance.now();
 while(performance.now()-t0<ms||(most()<min&&performance.now()-t0<ms+3000)||(slow()&&performance.now()-t0<ms+1500)){if(state!=="run"||eye.stop)break;await nap(50);if(!("cal"in net)&&performance.now()-net.sent>900){net.last="";pcSend()}}eye.take=null;return S}
// the steadiest stretch of the samples: the eyes may still be on their way to the dot at the start, or slip away at the end
const wob=L=>{const n=L.length;let e=0;for(const i of[0,1,2,3,13,14,15,16,85,86]){if(i>=L[0].length)continue;const m=L.reduce((a,f)=>a+f[i],0)/n;e+=L.reduce((a,f)=>a+(f[i]-m)**2,0)/n/Gaze.floor(i)**2}return e};
const calm=S=>{const n=Math.max(Math.min(4,S.length),Math.ceil(S.length*.6));let b=S,e=1e9;for(let i=0;i+n<=S.length;i++){const L=S.slice(i,i+n),v=wob(L);if(v<e){e=v;b=L}}return b};
const rests=L=>{const q=i=>{const v=L.map(f=>f[i]),m=v.reduce((a,c)=>a+c,0)/v.length;return Math.sqrt(v.reduce((a,c)=>a+(c-m)**2,0)/v.length)};return q(0)<.012&&q(1)<.012};          // the eyes hold still (measured by the webcam)
// Everything you taught it before is kept on the PC (numbers, no pictures): each calibration adds to the ones before. A few averages per dot are enough.
const past={L:null};
const thin=(S,k)=>{const g={};S.forEach(s=>(g[s.g]=g[s.g]||[]).push(s));return Object.values(g).flatMap(L=>{const n=Math.min(k,L.length);return Array.from({length:n},(_,j)=>{const P=L.slice(Math.floor(j*L.length/n),Math.floor((j+1)*L.length/n));return{g:L[0].g,x:L[0].x,y:L[0].y,f:L[0].f.map((_,i)=>+(P.reduce((q,s)=>q+s.f[i],0)/P.length).toFixed(5))}})})};
async function loadPast(){if(past.L)return;try{const j=await(await fetch(API+"?act=past",{cache:"no-store"})).json();
  if(j.list)past.L=j.list;
  else if(j.last){const un=k=>{const g={};(j.last.S[k]||[]).forEach(r=>(g[r[0]]=g[r[0]]||[]).push({g:r[0],x:r[1],y:r[2],f:r.slice(3)}));return thin(Object.values(g).filter(L=>L[0].g==="head"||k!=="web"||rests(L.map(s=>s.f))).flat(),3)};past.L=[{t:j.last.t,err:j.last.err,S:{phone:[],web:un("web")}}]}      // the calibration from before this was kept
  else past.L=[]}catch(e){}}
// a calibration made before this version: work it out again in the better way, from its saved numbers
async function redo(){if(!eye.M.web||eye.M.n||eye.busy)return;await loadPast();const c=(past.L||[]).at(-1);if(!c||eye.busy||new Set((c.S.web||[]).map(s=>s.g)).size<9||Math.min(...c.S.web.map(s=>s.f.length))<eye.M.web.n)return;
 const e=eye.M.web.err,h=q=>Math.hypot(q[0]*1.78,q[1]);eye.M.web=Object.assign(Gaze.fit(c.S.web),{err:e});if(eye.M.phone&&h(eye.M.phone.err)>1.7*h(e)){delete eye.M.phone;eye.M.err=e}eye.M.n=1;saveEyes();tell()}
const savePast=()=>{if(past.L)post("?act=past",JSON.stringify({list:past.L.slice(-8)})).catch(()=>{})};
const older=(k,to)=>(past.L||[]).slice(-8).flatMap((c,i,A)=>c===to||k==="phone"&&c.up!==upright()?[]:(c.S[k]||[]).map(s=>({...s,s:i})));
const mean=G=>[0,1].map(i=>G.reduce((q,g)=>q+g[i],0)/G.length);
const LOST="I lost sight of your eyes too often. Put more light on your face and try again.";
// About a minute: 13 dots (the unclear ones again), then the middle dot while the head turns, then 5 dots to measure how well it works
async function calibrate(){
 if(eye.busy)return;if(state!=="run"||!byEye())throw new Error("Turn control on first.");
 eye.fixing=false;eye.busy=true;eye.stop=false;const all={phone:[],web:[]};
 const live=()=>{if(eye.stop)throw new Error("Calibration stopped.");if(state!=="run")throw new Error("The camera stopped.")};
 const need=(S,n)=>{live();if(Math.max(S.phone.length,S.web.length)<n)throw new Error("I can't see your eyes well enough. Put more light on your face or move the camera closer.");return S};
 const dot=async d=>{for(let i=0;i<3;i++){net.shown=false;await showDot({...d,dark:1});live();if(net.shown)return}throw new Error("The dots don't show on the PC screen. Close full-screen games or videos and try again.")};
 const sees=k=>performance.now()-eye[k].t<600;
 try{
  // first: which cameras see your eyes? Said on the PC screen, so you can fix it while you sit there
  let both0=0,t0=performance.now(),said="",tries=0;
  for(;;){live();const p=sees("phone"),w=sees("web"),t=performance.now()-t0,wait=w&&eye.len===85&&(eye.big||t<20000)&&t<150000,          // the big network is still coming
    m=(C.web?"Webcam: "+(wait?eye.big?"sees your eyes. Downloading the second eye tracker, a minute or two, once…":"sees your eyes. Starting the second eye tracker…":w?"sees your eyes":"looking for your eyes…")+"\n":"")+"Phone: "+(p?"sees your eyes":"can't see your eyes. Tilt it until your face is in its picture.");
   if(m!==said||!net.shown){net.shown=false;await showDot({x:.5,y:.5,dark:1,msg:m});if(net.shown)said=m;else if(++tries>4)throw new Error("The dots don't show on the PC screen. Close full-screen games or videos and try again.")}
   if(wait){both0=0;await nap(150);continue}
   if(p&&(w||!C.web)){if(!both0)both0=t;if(t-both0>1200)break}else both0=0;
   if(t>15000&&(p||w))break;if(t>30000)throw new Error("Neither camera can see your eyes. Put light on your face, not behind you.");await nap(150)}
  eye.min=eye.len===87?87:0;
  await dot({x:.5,y:.5,msg:"Look at the middle of each blue dot until it moves.\nSit the way you normally do and keep your head still."});await nap(3200);
  await loadPast();const nth=(past.L||[]).length,[u,v]=[[.28,.29],[.36,.18],[.2,.38],[.4,.4]][nth%4];                                      // other places inside the screen each time, so together they cover all of it
  const P=[[.5,.5],[.05,.07],[.5,.07],[.95,.07],[.95,.5],[.95,.93],[.5,.93],[.05,.93],[.05,.5],[u,v],[1-u,v],[1-u,1-v],[u,1-v]];
  const take=async i=>{const [x,y]=P[i];await dot({x,y});await nap(800);let S=need(await collect(1100,10),6);if(S.web.length>4&&!rests(calm(S.web)))S=need(await collect(1100,10),6);                      // still moving: look again
   for(const k of both(S))if(S[k].length>=5){all[k]=all[k].filter(s=>s.g!=="d"+i);calm(S[k]).forEach(f=>all[k].push({f,x,y,g:"d"+i}))}};
  for(let i=0;i<P.length;i++)await take(i);
  const dots=k=>new Set(all[k].filter(s=>s.g!=="head").map(s=>s.g)).size;
  // dots that do not fit the rest (you blinked or looked away) come back once
  const odd={};for(const k of["phone","web"])if(dots(k)>=10)for(const [g,e] of Object.entries(Gaze.miss(all[k])))odd[g]=Math.min(odd[g]??9,e);
  for(const [g] of Object.entries(odd).filter(q=>q[1]>.14).sort((a,b)=>b[1]-a[1]).slice(0,4))await take(+g.slice(1));
  await dot({x:.5,y:.5,msg:"Keep looking at this dot and slowly turn your head:\nleft, right, up, down."});await nap(1200);
  const H=need(await collect(8000,40),20);for(const k of both(H))H[k].forEach(f=>all[k].push({f,x:.5,y:.5,g:"head"}));
  const M={},use=["phone","web"].filter(k=>dots(k)>=10&&H[k].length>=12);if(!use.length)throw new Error(LOST);
  for(const k of use)M[k]=Gaze.fit(all[k],false,older(k));
  await dot({x:.5,y:.5,msg:"Almost done. Look at the last dots."});await nap(2600);
  const E={phone:[],web:[]},seen=[];
  for(const [n,[x,y]] of [[[.2,.2],[.8,.35],[.35,.8],[.65,.6],[.85,.85]],[[.8,.2],[.2,.35],[.6,.75],[.35,.55],[.15,.85]],[[.35,.3],[.85,.6],[.15,.65],[.62,.4],[.5,.85]]][nth%3].entries()){await dot({x,y});await nap(900);let S=need(await collect(900,8),5);if(S.web.length>4&&!rests(calm(S.web)))S=need(await collect(900,8),5);const g={};for(const k of use)if(S[k].length>=4){const Q=calm(S[k]);g[k]=mean(Q.map(f=>Gaze.at(M[k],f)));E[k].push([g[k][0]-x,g[k][1]-y]);Q.forEach(f=>all[k].push({f,x,y,g:"v"+n}))}seen.push([g,x,y])}
  const avg=L=>[0,1].map(i=>L.reduce((a,e)=>a+Math.abs(e[i]),0)/L.length),size=e=>Math.hypot(e[0]*1.78,e[1]);
  for(const k of use){if(E[k].length<4){delete M[k];continue}M[k].err=avg(E[k])}
  let ks=use.filter(k=>M[k]).sort((a,b)=>size(M[a].err)-size(M[b].err));if(!ks.length)throw new Error(LOST);
  if(ks[1]&&size(M[ks[1]].err)>1.7*size(M[ks[0]].err))delete M[ks.pop()];              // this camera would only make it worse
  const old=eye.M;eye.M=M;M.err=avg(seen.map(([g,x,y])=>{const L={};for(const k of ks)if(g[k])L[k]=g[k];if(!Object.keys(L).length)return null;const p=mix(L);return[p[0]-x,p[1]-y]}).filter(Boolean));
  if(!(size(M.err)<.3)){eye.M=old;throw new Error("That was not exact enough to steer the mouse (about "+Math.round(size(M.err)*100)+"% of the screen height off). Put more light on your face, sit closer and try again.")}
  post("?act=cal",JSON.stringify({t:new Date().toISOString(),err:M.err,cams:Object.fromEntries(use.map(k=>[k,{n:all[k].length,err:E[k].length?avg(E[k]):null}])),fits:Object.fromEntries(ks.map(k=>[k,{n:M[k].n,loo:M[k].loo}])),web:eye.info,S:Object.fromEntries(use.map(k=>[k,all[k].map(s=>[s.g,s.x,s.y,...s.f.map(v=>+v.toFixed(5))])]))})).catch(()=>{});
  for(const k of ks){const e=M[k].err;M[k]=Gaze.fit(all[k],false,older(k));M[k].err=e}                               // the check dots make the final result better too
  if(past.L){past.L=[...past.L,{t:new Date().toISOString(),err:M.err,up:upright(),S:Object.fromEntries(["phone","web"].map(k=>[k,use.includes(k)?thin(all[k],3):[]]))}].slice(-8);savePast()}
  M.n=(past.L||[1]).length;M.was=(past.L||[]).at(-2)?.err;if(M.phone)M.phone.up=upright();M.t=Date.now();
  for(const q of["phone","web"])eye[q].at=null;eye.fix.reset();saveEyes();return M
 }catch(e){eye.said=e.message;throw e}
 finally{eye.busy=false;eye.take=null;eye.min=0;await showDot(null);if(eye.said){net.msg=eye.said;eye.said="";pcSend()}tell()}}
// The other way to calibrate: you look at something, and where the ring is off you put the real mouse on the spot you look at and hold it still. That spot is learned at once.
async function correct(){
 if(eye.fixing){eye.fixing=false;return}
 if(state!=="run"||!byEye())throw new Error("Turn control on first.");if(!ready())throw new Error("Do the calibration with the dots first.");if(eye.busy)return;
 past.L=past.L||null;await loadPast();if(!past.L||!past.L.length)throw new Error("Calibrate with the dots once more first, then correct it here.");
 if(!C.active){C.active=true;save();paint()}
 eye.fixing=true;eye.fixed=0;eye.buf=[];eye.spot=null;eye.hint="Look at something. Is the ring off? Put the mouse where you look and hold it still.";eye.fix.reset();tell();let t0=performance.now();
 try{while(eye.fixing&&state==="run"&&C.active&&toPc()&&performance.now()-t0<300000){await nap(60);if(performance.now()-net.sent>300){net.last="";pcSend()}
  const c=eye.spot;if(!c)continue;eye.spot=null;t0=performance.now();const cur=past.L.at(-1),n=performance.now();let ok=0,far=0;
  for(const k of["web","phone"]){const M=model(k);if(!M||new Set((cur.S[k]||[]).filter(s=>s.g[0]==="d").map(s=>s.g)).size<8)continue;let L=eye.buf.filter(b=>b[0]===k&&n-b[2]<800&&b[1].length>=M.n).map(b=>b[1]);if(L.length<4)continue;L=calm(L);if(k==="web"&&!rests(L))continue;
   const G=mean(L.map(f=>Gaze.at(M,f)));if(Math.hypot((G[0]-c[0])*1.78,G[1]-c[1])>.6){far=1;continue}
   const S=cur.S[k]||[];cur.S[k]=[...S.filter(s=>!(s.g[0]==="c"&&Math.hypot((s.x-c[0])*1.78,s.y-c[1])<.08)),...thin(L.map(f=>({g:"c"+Date.now(),x:c[0],y:c[1],f})),3)];
   const cs=[...new Set(cur.S[k].filter(s=>s.g[0]==="c").map(s=>s.g))];if(cs.length>40){const drop=cs.slice(0,cs.length-40);cur.S[k]=cur.S[k].filter(s=>!drop.includes(s.g))}
   const N=Gaze.fit(cur.S[k],false,older(k,cur));N.err=M.err;if(M.up!=null)N.up=M.up;eye.M[k]=Gaze.pins(N,cur.S[k]);ok=1}
  if(ok){eye.fixed++;eye.web.at=eye.phone.at=null;eye.fix.reset();saveEyes();savePast();net.msg="Learned ("+eye.fixed+"). Look at something else."}
  else net.msg=far?"That is far from where I saw you look. Look at the mouse pointer and hold it still.":"I could not see your eyes rest there. Look at the mouse pointer and hold it still.";
  tell()}}
 finally{eye.fixing=false;eye.buf=[];eye.hint=null;net.last="";net.msg=eye.fixed?"Done. "+eye.fixed+(eye.fixed===1?" spot":" spots")+" learned.":"";eye.fix.reset();pcSend();tell()}}
// Each time control is switched on: one look at a dot corrects the drift since the last time (you sit a little differently)
async function recenter(){
 if(eye.busy||eye.fixing||!byEye()||!ready())return;eye.busy=true;eye.stop=false;
 try{await showDot({x:.5,y:.5,msg:"Look at the dot"});await nap(700);const S=net.shown?await collect(900,8):{phone:[],web:[]};let good=0;
  for(const k of both(S)){const M=model(k);if(M)S[k]=S[k].filter(f=>f.length>=M.n);if(!M||S[k].length<5)continue;const G=calm(S[k]).map(f=>Gaze.at(M,f)),a=mean(G),sd=Math.sqrt(G.reduce((q,g)=>q+(g[0]-a[0])**2+(g[1]-a[1])**2,0)/G.length);
   if(sd<.12&&Math.hypot(a[0]-.5,a[1]-.5)<.45){M.off=[M.off[0]+.5-a[0],M.off[1]+.5-a[1]];good++}}
  if(good)saveEyes();else if(!eye.stop)net.msg="I can't find your eyes. Calibrate again on the phone if the pointer is off.";
  eye.fix.reset()}finally{eye.busy=false;await showDot(null)}}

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
function setActive(v){if(C.active===v){if(v)recenter();return}C.active=v;save();scrollEnd();if(!v)setClip(null);window.buzz&&buzz(v?40:20);if(v&&byEye()&&ready())recenter();else say(!v?"Control off. Show the on sign to use it again.":byEye()?"Control on. Calibrate your eyes on the phone first.":"✋ Hand control on");paint();tell()}
const eng=new Engine((k,a,b)=>{
 if(k==="found"||k==="lost"){hand=k==="found";if(!hand){pos=null;scrollEnd()}paint();return tell()}
 if(k==="sign")return a===C.onSign?setActive(true):a===offSign()&&setActive(false);
 if(k==="volend")return volEnd();
 if(k==="move"){pos=a;pose=b;if(toPc()){if(!byEye()&&C.active&&(b==="point"||b==="pinch"||b==="fist"&&clip()))net.p=a;pcSend()}return paint()}
 if(eye.busy||!C.active||document.body.classList.contains("leaving"))return;
 if(k==="volstart")volStart();else if(k==="vol")volTurn(a);else if(toPc())pcDo(k,a);else if(k==="tap")tap(a);else if(k==="hold")grab(a);else if(k==="drop")drop(a);else if(k==="swipe")swipe(a);else if(k==="scroll")scroll(a);else if(k==="scrollend")scrollEnd()});
// Both cameras look for hands. The one that sees a raised hand leads; the other takes over when that one has lost it.
const see={src:"phone",phone:new Pick(),web:new Pick()};
function hands(k,L,asp,t){const h=see[k].best(L,t),o=see[see.src];
 if(k!==see.src){if(!h||t-o.t<300)return h;see.src=k;eng.reset()}
 eng.feed(h,asp,t,C.speed);return h}
// PhoneDeck goes to the idle screen when nobody touches it: a hand in front of the camera counts as a touch
setInterval(()=>{if(PATH==="/"&&hand&&C.active&&!toPc())dispatchEvent(new Event("click"))},4000);

const WORK=`self.exports={};self.module={exports:self.exports};
onmessage=async e=>{const m=e.data;try{
 if(m.init){importScripts(m.lib+"vision.js");const V=self.module.exports,mk=d=>V.HandLandmarker.createFromOptions({wasmLoaderPath:m.lib+"wasm.js",wasmBinaryPath:m.lib+"wasm.wasm"},{baseOptions:{modelAssetPath:m.lib+"hand.task",delegate:d},runningMode:"VIDEO",numHands:2,minHandDetectionConfidence:.6,minHandPresenceConfidence:.6,minTrackingConfidence:.5});
  self.pdHand=await mk("CPU");
  self.face=()=>V.FaceLandmarker.createFromOptions({wasmLoaderPath:m.lib+"wasm.js",wasmBinaryPath:m.lib+"wasm.wasm"},{baseOptions:{modelAssetPath:m.lib+"face.task",delegate:"CPU"},runningMode:"VIDEO",numFaces:1,outputFaceBlendshapes:true,outputFacialTransformationMatrixes:true});
  return postMessage({ok:1})}
 const out={};
 if(m.hand){const r=self.pdHand.detectForVideo(m.f,m.t);out.hs=r.landmarks.map((p,i)=>({p,w:r.worldLandmarks[i]}))}
 if(m.face){if(!self.pdFace)self.pdFace=await self.face();const W=m.f.width,H=m.f.height,r=self.pdFace.detectForVideo(m.f,m.t),l=r.faceLandmarks[0];out.face={};
  if(l&&r.facialTransformationMatrixes[0])out.face={l:[33,133,159,145,362,263,386,374,468,473].map(i=>({x:l[i].x*W,y:l[i].y*H})),b:Object.fromEntries(r.faceBlendshapes[0].categories.map(q=>[q.categoryName,q.score])),m:Array.from(r.facialTransformationMatrixes[0].data),W,H}}
 m.f.close();postMessage(out)
}catch(x){postMessage({err:String(x&&x.message||x)})}}`;
let run=0,worker=null,stream=null,vid=null;
const ask=(w,m,t)=>new Promise((ok,no)=>{const to=setTimeout(()=>no(new Error("hand tracking stopped answering")),30000);w.onmessage=e=>{clearTimeout(to);e.data.err?no(new Error(e.data.err)):ok(e.data)};w.onerror=e=>{clearTimeout(to);no(new Error(e.message||"hand tracking failed"))};w.postMessage(m,t||[])});
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function closeCam(){if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;if(vid)vid.srcObject=null}
function stop(){run++;eye.ok="";eye.at=null;eye.fix.reset();closeCam();if(worker)worker.terminate();worker=null;hand=false;pos=null;pose="";scrollEnd();eng.reset();state="off";if(up)paint();tell()}
// "Start camera" was tapped (maybe on the PC, while this page stays open): let go of the camera, the phone can't share it
async function camLoop(live){
 while(live()){await wait(1500);if(!live())return;
  try{if((await(await fetch("/api/x/webcam?act=cam")).json()).hold&&live())return fail(Object.assign(new Error("The PC is using the phone camera (Phone webcam). Hand control comes back when that stops."),{again:15000}))}catch(e){}}}
async function start(){
 stop();if(!C.on||document.hidden||PATH==="/x/webcam")return;   // that page needs the camera for itself
 mount();const me=run,live=()=>me===run;state="load";err="";tell();
 try{
  let s=await(await fetch(API)).json();
  if(!s.ready||PATH==="/x/handcontrol")s=await post("?act=setup");
  while(!s.ready){if(!live())return;if(s.error)throw new Error(s.error);err="Getting the hand tracking files, once only: "+s.pct+"%";tell();await wait(1000);s=await(await fetch(API)).json()}
  err="";
  try{const c=await(await fetch("/api/x/webcam")).json();if(c.running||c.hold)throw Object.assign(new Error("The PC is using the phone camera (Phone webcam). Hand control comes back when that stops."),{again:15000})}catch(e){if(e.again)throw e}
  if(!live())return;
  if(!(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia))throw new Error("This phone app can't open the camera. Install the newest PhoneDeck app.");
  const cam=navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:C.cam},width:{ideal:byEye()?1280:640},height:{ideal:byEye()?720:480},frameRate:{ideal:30}}});
  const w=worker=new Worker(URL.createObjectURL(new Blob([WORK],{type:"text/javascript"})));
  const rdy=ask(w,{init:1,lib:location.origin+API+"/lib/"+s.ver+"/"});rdy.catch(()=>{});
  const st=await cam;if(!live())return st.getTracks().forEach(t=>t.stop());stream=st;
  st.getVideoTracks()[0].onended=()=>{if(live())fail(Object.assign(new Error("Another app took the camera."),{again:5000}))};
  if(!vid){vid=document.createElement("video");vid.muted=true;vid.playsInline=true;vid.style.cssText="position:fixed;width:2px;height:2px;opacity:.01;pointer-events:none;left:0;bottom:0";root.append(vid)}
  vid.srcObject=st;await vid.play();await rdy;if(!live())return;
  state="run";tell();webLoop(live);camLoop(live);if(toPc())redo();const mir=C.cam==="user";let last=0,seenT=0,turn=0;
  while(live()){
   const t0=performance.now();
   if(vid.videoWidth&&t0>last){last=t0;const W=vid.videoWidth,H=vid.videoHeight,face=byEye()&&(C.active||eye.busy),look=!face||performance.now()-seenT<1500||turn++%3===0,k=Math.min(1,(face?1280:384)/Math.max(W,H));
    const f=await createImageBitmap(vid,{resizeWidth:Math.round(W*k),resizeHeight:Math.round(H*k)});if(!live())return f.close();
    const r=await ask(w,{f,t:t0,hand:look,face},[f]);if(!live())return;
    const L=(r.hs||[]).map(h=>({p:h.p.map(q=>({x:mir?1-q.x:q.x,y:q.y})),w:h.w})),h=look?hands("phone",L,W/H,t0):null;if(L.length)seenT=t0;
    if(face)onFace(r.face,t0);if(api.onframe)api.onframe(vid,h,r.face)}
   const idle=!(byEye()&&C.active)&&performance.now()-seenT>1500;                          // rest between looks when there is no hand: saves battery and heat
   await wait(Math.max(4,(idle?(C.active?110:220):C.active?30:70)-(performance.now()-t0)))}
 }catch(e){if(live())fail(e)}}
function fail(e){
 const n=e.name,m=n==="NotAllowedError"?"The camera is not allowed. Install the newest PhoneDeck app, then allow Camera when it asks.":n==="NotReadableError"?"Another app is using the camera.":n==="NotFoundError"?"No camera found.":e.message||String(e);
 const again=e.again||(n==="NotReadableError"?10000:0);stop();state="err";err=m;tell();if(PATH!=="/x/handcontrol"&&!fail.said){fail.said=1;say(m,5000)}
 if(again){const r=run;setTimeout(()=>{if(r===run)start()},again)}}
document.addEventListener("visibilitychange",()=>{if(C.on)document.hidden?stop():start()});
addEventListener("pagehide",stop);addEventListener("pageshow",e=>{if(e.persisted&&C.on)start()});
const api=window.PDHand={Engine,Pick,cfg:C,onframe:null,watch:f=>{cbs.push(f);f(api.status())},calibrate,correct,stopCal:()=>{eye.stop=true},Gaze,Fix,status:()=>({state,err,hand,pose,eyes:eye.ok,src:see.src,cal:eye.M.err?{err:eye.M.err,n:eye.M.n,was:eye.M.was,phone:!!eye.M.phone,web:!!eye.M.web,ai:!!eye.M.web&&eye.M.web.n>13,fits:ready()}:null,webMsg:eye.web_msg,webNeed:!!eye.web_need,webInfo:eye.info||null,face:performance.now()-eye.phone.t<1500,byEye:byEye(),busy:eye.busy,fixing:!!eye.fixing,fixed:eye.fixed||0,active:C.active,on:C.on}),
 set(o){const pc=toPc(),cam=o.cam&&o.cam!==C.cam,on="on"in o&&o.on!==C.on;Object.assign(C,o);save();const how=o.ptr||o.target;if(on||cam||how){if(on&&C.on)C.active=true;save();C.on?start():stop()}eng.cut=C.target==="pc"?.7:1.1;if(pc&&!toPc())navigator.sendBeacon(API+"?act=pc",JSON.stringify({s:"",k:""}));paint();tell()}};eng.cut=C.target==="pc"?.7:1.1;
if(C.on){if(document.body)start();else document.addEventListener("DOMContentLoaded",start)}
})();
