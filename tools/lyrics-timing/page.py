import sys,re
f=sys.argv[1]; s=open(f,newline='',encoding='utf-8').read(); crlf='\r\n' in s
if crlf: s=s.replace('\r\n','\n')
def r(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a[:80]); s=s.replace(a,b)
r('''const lead=()=>(PD.settings().lyricLead??0.1)+(BT.test(devKey())?0.2:0)-late();
''','''const late=()=>window.pcHear?pcHear():0;   // the phones play the PC's sound a moment after the PC: the words wait for it (speaker.js)
const btLate=()=>!late()&&(st&&st.bt!=null?st.bt:BT.test(devKey()))?.2:0;   // Bluetooth headphones play about this much after the PC: the words wait for them too
// your own correction from the Timing button, in seconds (minus = words later): one per output, one per song
const outKey=()=>late()?"phone":devKey().replace(/\\d+- /,"")||"pc",songKey=()=>"t:"+(st&&st.key||key);
const fixOut=()=>+(PD.settings().lyricLeadDev||{})[outKey()]||0,fixSong=()=>+(PD.settings().lyricOffsets||{})[songKey()]||0;
const lead=()=>(PD.settings().lyricLead??0.1)-btLate()-late()+fixOut()+fixSong();
''')
s,n=re.subn(r'const late=\(\)=>window\.pcHear\?pcHear\(\):0;   // the phones[^\n]*\n(?=let covT)','',s); assert n==1
r('seekTo(a-lead()-late()-offAt(a))','seekTo(a-(PD.settings().lyricLead??0.1)-fixSong()-offAt(a))')
r('zen/i.test(a)?.35:0};','zen/i.test(a)?0:0};')
r('aria-haspopup="dialog"></button><button id="sgo"','aria-haspopup="dialog"></button><button id="tmb" class="chip" aria-expanded="false" aria-label="Word timing"></button><button id="sgo"')
r('<div id="scrim" data-noswipe></div>\n','''<div id="scrim" data-noswipe></div>
<div id="tim" data-noswipe role="group" aria-label="Word timing" hidden><div><span id="tiv" role="status"></span><button id="tix" aria-label="Close">✕</button></div><div><button id="tie">Earlier</button><button id="til">Later</button></div><div class="tis"><button data-w="song">This song</button><button data-w="out">All songs</button></div></div>
''')
i=s.index('</style>',s.index('#acts{flex:none')); s=s[:i]+'''
#tim{position:fixed;z-index:60;left:50%;top:max(env(safe-area-inset-top),10px);transform:translateX(-50%);width:min(380px,calc(100vw - 20px));box-sizing:border-box;padding:10px;border-radius:22px;background:#15161d;color:#fff;box-shadow:0 10px 40px #000a;display:grid;gap:8px;font:600 15px system-ui}
#tim[hidden]{display:none}#tim>div{display:flex;gap:8px;align-items:center}#tiv{flex:1;min-width:0;padding-left:8px}#tim button{flex:1;height:46px;border:0;border-radius:14px;background:#ffffff1c;color:#fff;font:inherit;min-width:0;padding:0 10px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#tim button:active{background:#ffffff40}#tim #tix{flex:none;width:46px}
#tim .tis button{height:44px;font-size:13px;color:#ffffffb8}#tim .tis button.on{background:#fff;color:#111}
@media (max-width:379px){#acts .chip{padding:0 10px;font-size:13px}}
'''+s[i:]
r('$("#styb").onclick=()=>sheet(true);','''// ---- Timing: move the words earlier or later while the song plays, for this song or for everything on this output
{const T=$("#tim"),K=$("#tmb");let what="";K.innerHTML=IC('<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2h6"/>')+"Timing";
 const show=()=>{const v=-Math.round((what==="out"?fixOut():fixSong())*10)/10;$("#tiv").textContent=!v?"Words: automatic":"Words: "+Math.abs(v).toFixed(1)+" s "+(v>0?"later":"earlier");
  const o=outKey(),n=o==="phone"?"the phones":o==="pc"?"this PC":(o.match(/\\((.+)\\)/)||[0,o])[1];if(what==="out")$("#tiv").textContent+=" on "+n;T.querySelectorAll("[data-w]").forEach(b=>{b.classList.toggle("on",b.dataset.w===what);b.setAttribute("aria-pressed",b.dataset.w===what)})};
 const open=on=>{T.hidden=!on;K.setAttribute("aria-expanded",on);if(on){what=what||(fixOut()?"song":"out");show()}};
 const add=d=>{const out=what==="out",f=out?"lyricLeadDev":"lyricOffsets",v=Math.max(-5,Math.min(5,Math.round(((out?fixOut():fixSong())+d)*10)/10));PD.save({[f]:{...(PD.settings()[f]||{}),[out?outKey():songKey()]:v}});show();window.buzz&&buzz(8)};
 K.onclick=()=>open(T.hidden);$("#tix").onclick=()=>open(false);$("#tie").onclick=()=>add(.1);$("#til").onclick=()=>add(-.1);T.querySelectorAll("[data-w]").forEach(b=>b.onclick=()=>{what=b.dataset.w;show()});
 document.addEventListener("pdsettings",()=>T.hidden||show());setInterval(()=>T.hidden||show(),1500)}
$("#styb").onclick=()=>sheet(true);''')
if crlf: s=s.replace('\n','\r\n')
open(f,'w',newline='',encoding='utf-8').write(s)
