"""Connectivity: sound devices (like Windows' Sound settings), Wi-Fi, Bluetooth and everything plugged into / connected to this PC.
GET ?act=list (sound)  POST ?act=set {id, flow: "out"|"in"}   GET ?act=wifi  POST ?act=wifi_connect {name} | wifi_disconnect
GET ?act=bt   GET ?act=devices   POST ?act=open {page: "wifi"|"bt"|"sound"}
The sound calls run in a small helper process (this same file), so a COM problem can never take PhoneDeck down."""
import json, os, re, subprocess, sys, urllib.parse
from pathlib import Path

# ---------------------------------------------------------------- server side
def _helper(*args):
    if getattr(sys, "frozen", False):          # running as PhoneDeck.exe: use the Python that PhoneDeck.bat > 4 installed
        import shutil; py = shutil.which("python") or shutil.which("py")
        if not py: raise RuntimeError("Python was not found. Run PhoneDeck.bat, press 4, then start PhoneDeck again (close PhoneDeck.exe first).")
    else: py = sys.executable.replace("pythonw.exe", "python.exe")
    r = subprocess.run([py, str(Path(__file__).resolve()), *args], capture_output=True, text=True, timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try: out = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception: raise RuntimeError((r.stderr or r.stdout or "the audio helper failed").strip()[-220:])
    if out.get("error"): raise RuntimeError(out["error"])
    return out

def _run(args, timeout=20, env=None):
    r = subprocess.run(args, capture_output=True, timeout=timeout, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("utf-8", "replace") + ("" if r.returncode == 0 else r.stderr.decode("utf-8", "replace"))

def _ps(script, env=None, timeout=25):
    """Run PowerShell, return parsed JSON (always a list). `env` values reach the script as $env:NAME (never pasted into the code)."""
    out = _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='SilentlyContinue'; " + script], timeout, {**os.environ, **(env or {})}).strip()
    if not out: return []
    j = json.loads(out); return j if isinstance(j, list) else [j]

def _kv(line):
    k, _, v = line.partition(":"); return k.strip(), v.strip()

def wifi_parse(cur, nets, profs):
    """Parse `netsh wlan` output (English Windows). -> dict"""
    me = {}; blocks = re.split(r"\n\s*\n", cur.strip())      # one block per adapter (laptop card + USB dongle...)
    for blk in sorted(blocks, key=lambda b: not re.search(r"State\s*:\s*connected", b)):
        for ln in blk.splitlines():
            k, v = _kv(ln)
            if k in ("State", "SSID", "Signal", "Radio type", "Receive rate (Mbps)", "Name") and k not in me: me[k] = v
        if me.get("State"): break
    saved = {_kv(l)[1] for l in profs.splitlines() if "Profile" in l and ":" in l}
    seen = {}; ssid = None
    for ln in nets.splitlines():
        k, v = _kv(ln)
        if re.fullmatch(r"SSID \d+", k): ssid = v; seen.setdefault(ssid, {"name": v, "signal": 0, "auth": ""}) if v else None
        elif ssid and k == "Authentication": seen[ssid]["auth"] = v
        elif ssid and k == "Signal" and v.endswith("%"): seen[ssid]["signal"] = max(seen[ssid]["signal"], int(v[:-1] or 0))
    on = me.get("State", "").lower() == "connected"
    lst = sorted(seen.values(), key=lambda n: -n["signal"])
    for n in lst: n["saved"] = n["name"] in saved; n["current"] = on and n["name"] == me.get("SSID")
    return {"radio": bool(me) , "connected": on, "ssid": me.get("SSID", "") if on else "", "signal": int((me.get("Signal") or "0%").rstrip("%") or 0) if on else 0,
            "rate": me.get("Receive rate (Mbps)", "") if on else "", "networks": lst}

def wifi_basic():
    """Windows hides the Wi-Fi details from every program while Location is off (netsh then says "Access is denied"), also for a USB dongle. The adapter itself, the network it is on and its speed can still be asked."""
    r = _ps("""@(Get-NetAdapter -Physical | ? { $_.NdisPhysicalMedium -eq 9 -or $_.PhysicalMediaType -match '802\\.11' } | % { $p = Get-NetConnectionProfile -InterfaceIndex $_.ifIndex -ErrorAction SilentlyContinue
[pscustomobject]@{ adapter = $_.InterfaceDescription; up = ($_.Status -eq 'Up'); speed = $_.LinkSpeed; net = [string]$p.Name } }) | sort up -Descending | ConvertTo-Json -Compress""")
    if not r: return {"radio": False, "connected": False, "networks": []}
    a = r[0]; m = re.match(r"([\d.]+) (\w)bps", a.get("speed") or ""); up = bool(a.get("up"))
    return {"radio": True, "limited": True, "adapter": a.get("adapter") or "", "connected": up, "ssid": (a.get("net") or "Connected") if up else "", "signal": None, "networks": [],
            "rate": f"{float(m[1]) * {'K': .001, 'M': 1, 'G': 1000}.get(m[2], 1):g}" if up and m else ""}

def wifi_list():
    cur = _run(["netsh", "wlan", "show", "interfaces"])
    if "There is no wireless interface" in cur or not cur.strip(): return {"radio": False, "connected": False, "networks": []}
    if "Location" in cur or "error 5:" in cur or "Access is denied" in cur: w = wifi_basic()
    else: w = wifi_parse(cur, _run(["netsh", "wlan", "show", "networks", "mode=bssid"]), _run(["netsh", "wlan", "show", "profiles"]))
    try: w["power"] = radio("wifi")["on"]
    except Exception: w["power"] = None      # unknown: the page then hides the switch
    return w

def bt_list():
    rows = _ps(r"""$k='{83DA6326-97A6-4088-9453-A1923F573B29} 15';
$all=@(Get-PnpDevice -Class Bluetooth);
$dev=@($all | ? { $_.InstanceId -match '^BTH(ENUM|LE)\\DEV_' } | % { $c=(Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName $k).Data; [pscustomobject]@{name=$_.FriendlyName;conn=(($_.Status -eq 'OK') -and ($c -eq $true))} });
$ad=@($all | ? { $_.InstanceId -notmatch '^BTH' });
@{adapter=($ad.Count -gt 0);adapterOn=(@($ad | ? { $_.Status -eq 'OK' }).Count -gt 0);devices=$dev} | ConvertTo-Json -Depth 4 -Compress""")
    r = rows[0] if rows else {}; seen = {}
    for d in r.get("devices") or []:
        n = d.get("name") or ""
        if n and (n not in seen or d.get("conn")): seen[n] = bool(d.get("conn"))
    try: pw = radio("bt")
    except Exception: pw = {"found": False, "on": None}
    power = pw["on"] if pw["found"] else (bool(r.get("adapterOn")) if r.get("adapter") else None)   # adapter switched off in Device Manager = off
    return {"adapter": bool(r.get("adapter")) or pw["found"], "power": power, "devices": sorted(({"name": n, "connected": c} for n, c in seen.items()), key=lambda d: (not d["connected"], d["name"].lower()))}

_NOISE = re.compile(r"Root Hub|Composite Device|Host Controller|Enumerator|Generic USB Hub|Generic SuperSpeed", re.I)
_GROUPS = [("Monitor", "Displays"), ("Keyboard", "Keyboards"), ("Mouse", "Mice"), ("Camera", "Cameras"), ("Image", "Cameras"), ("DiskDrive", "Drives"),
           ("Printer", "Printers"), ("WPD", "Phones and portable devices"), ("USB", "Other USB devices")]

def devices_list():
    rows = _ps("""@(Get-PnpDevice -PresentOnly -Status OK | ? { @('Monitor','Keyboard','Mouse','Camera','Image','DiskDrive','Printer','WPD','USB') -contains $_.Class } | select Class,FriendlyName) | ConvertTo-Json -Compress""")
    out = []; mine = {}
    for r in rows:
        n = (r.get("FriendlyName") or "").strip()
        if n and not _NOISE.search(n): mine.setdefault(r.get("Class"), set()).add(n)
    for cls, title in _GROUPS:
        items = sorted(mine.get(cls, ()))
        g = next((x for x in out if x["title"] == title), None)
        if items:
            if g: g["items"] += [{"name": i} for i in items]
            else: out.append({"title": title, "items": [{"name": i} for i in items]})
    nics = _ps("""@(Get-NetAdapter | ? { $_.Status -eq 'Up' } | select Name,InterfaceDescription,LinkSpeed) | ConvertTo-Json -Compress""")
    if nics: out.append({"title": "Network adapters in use", "items": [{"name": n.get("Name") or "", "sub": f"{n.get('InterfaceDescription','')} - {n.get('LinkSpeed','')}"} for n in nics]})
    lan = []
    for ln in _run(["arp", "-a"]).splitlines():
        m = re.match(r"\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f]{2}(?:-[0-9a-f]{2}){5})\s+dynamic", ln, re.I)
        if m: lan.append({"name": m.group(1), "sub": m.group(2).upper().replace("-", ":")})
    if lan: out.append({"title": "Other devices on your network (seen recently)", "items": lan})
    return out

_RADIO = r"""Add-Type -AssemblyName System.Runtime.WindowsRuntime
$at=([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op,$t){ $n=$at.MakeGenericMethod($t).Invoke($null,@($op)); $n.Wait(-1) | Out-Null; $n.Result }
[void][Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
[void][Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime]
[void](Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]))
function Get-R { @((Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])) | ? { $_.Kind.ToString() -eq $env:PD_KIND }) }
$rs=Get-R; $st=''
if ($env:PD_STATE) { foreach ($x in $rs) { $st=(Await ($x.SetStateAsync($env:PD_STATE)) ([Windows.Devices.Radios.RadioAccessStatus])).ToString() }; $rs=Get-R }
@{found=($rs.Count -gt 0); on=(@($rs | ? { $_.State.ToString() -eq 'On' }).Count -gt 0); status=$st} | ConvertTo-Json -Compress"""

def _radio_once(kind, on=None):
    r = _ps(_RADIO, {"PD_KIND": {"wifi": "WiFi", "bt": "Bluetooth"}[kind], "PD_STATE": "" if on is None else ("On" if on else "Off")}, 40)
    return r[0] if r else {"found": False, "on": False, "status": ""}

def _bt_adapter_on():
    """Turning Bluetooth off can switch the whole adapter off in Device Manager (USB dongles do this): switch it back on. Needs administrator."""
    _ps(r"""Get-PnpDevice -Class Bluetooth | ? { $_.InstanceId -notmatch '^BTH' -and $_.Status -ne 'OK' } | % { Enable-PnpDevice -InstanceId $_.InstanceId -Confirm:$false }; Start-Sleep 3""", None, 30)

def radio(kind, on=None):
    """Wi-Fi / Bluetooth radio of every adapter (USB dongles included), like the switches in Windows' quick settings. -> {found, on, status}"""
    r = _radio_once(kind, on)
    if on and kind == "bt" and not r.get("on"):      # the radio vanished or stayed off: wake the adapter itself, then ask again
        _bt_adapter_on(); r = _radio_once(kind, True)
    return r

def bt_toggle(name, on):
    """Drop or reconnect one paired device by disabling/enabling its Bluetooth entries in Device Manager. Needs PhoneDeck running as administrator."""
    r = _ps(r"""$out=@{ok=0;error=''}
try { $d=@(Get-PnpDevice -Class Bluetooth -ErrorAction Stop | ? { $_.InstanceId -match '^BTH(ENUM|LE)\\DEV_' -and $_.FriendlyName -eq $env:PD_NAME })
if (-not $d.Count) { @{ok=0;error='device not found'} | ConvertTo-Json -Compress; exit }
$addr=@($d | % { if ($_.InstanceId -match 'DEV_([0-9A-Fa-f]{12})') { $Matches[1] } } | Select-Object -Unique)
$nodes=@(Get-PnpDevice | ? { $id=$_.InstanceId; $id -match '^BTH' -and ($addr | ? { $id -match $_ }) })
$on=($env:PD_ON -eq '1')
foreach ($n in $nodes) { try { if (-not $on) { if ($n.Status -eq 'OK') { Disable-PnpDevice -InstanceId $n.InstanceId -Confirm:$false -ErrorAction Stop; $out.ok++ } } elseif ($n.Status -ne 'OK') { Enable-PnpDevice -InstanceId $n.InstanceId -Confirm:$false -ErrorAction Stop; $out.ok++ } } catch { $out.error=$_.Exception.Message } }
if ($on -and $out.ok -eq 0 -and -not $out.error) { foreach ($n in $nodes) { try { Disable-PnpDevice -InstanceId $n.InstanceId -Confirm:$false -ErrorAction Stop; Start-Sleep 1; Enable-PnpDevice -InstanceId $n.InstanceId -Confirm:$false -ErrorAction Stop; $out.ok++ } catch { $out.error=$_.Exception.Message } } }
} catch { $out.error=$_.Exception.Message }
$out | ConvertTo-Json -Compress""", {"PD_NAME": name, "PD_ON": "1" if on else "0"}, 40)
    r = r[0] if r else {"ok": 0, "error": "no answer from Windows"}
    if not r.get("ok"):
        e = r.get("error") or "nothing to change"
        raise RuntimeError(("Needs administrator: use Run as administrator.bat. " if re.search(r"denied|privilege|administrator|0x80", e, re.I) else "") + e[:140])

_PAGES = {"wifi": "ms-settings:network-wifi", "bt": "ms-settings:bluetooth", "sound": "ms-settings:sound", "location": "ms-settings:privacy-location"}

def handle(h, method):
    act = urllib.parse.parse_qs(urllib.parse.urlparse(h.path).query).get("act", ["list"])[0]
    try:
        b = json.loads(h.rfile.read(int(h.headers.get("Content-Length") or 0)) or b"{}") if method == "POST" else {}
        if act == "set" and method == "POST":
            if b.get("flow") not in ("out", "in") or not b.get("id"): return h.send('{"ok":false,"error":"bad request"}', code=400)
            _helper("set", b["flow"], b["id"])
        elif act == "wifi": return h.send(json.dumps({"ok": True, **wifi_list()}))
        elif act == "wifi_connect" and method == "POST":
            name = str(b.get("name") or "")
            if not name or '"' in name: return h.send('{"ok":false,"error":"bad request"}', code=400)
            o = _run(["netsh", "wlan", "connect", "name=" + name]).strip()
            if "success" not in o.lower(): raise RuntimeError(o[-200:] or "could not connect (is this network saved on the PC?)")
            import time; time.sleep(2.5); return h.send(json.dumps({"ok": True, **wifi_list()}))
        elif act == "wifi_disconnect" and method == "POST": _run(["netsh", "wlan", "disconnect"]); return h.send(json.dumps({"ok": True, **wifi_list()}))
        elif act == "radio" and method == "POST":
            if b.get("kind") not in ("wifi", "bt"): return h.send('{"ok":false,"error":"bad request"}', code=400)
            r = radio(b["kind"], bool(b.get("on"))); import time; time.sleep(1.5)
            if bool(b.get("on")) and not r.get("on"): raise RuntimeError("Windows would not turn it on (" + (r.get("status") or "no answer") + "). Try Open Windows settings, or run PhoneDeck as administrator.")
            return h.send(json.dumps({"ok": True, **(wifi_list() if b["kind"] == "wifi" else bt_list())}))
        elif act == "bt_toggle" and method == "POST":
            if not b.get("name"): return h.send('{"ok":false,"error":"bad request"}', code=400)
            bt_toggle(str(b["name"]), bool(b.get("on"))); import time; time.sleep(2)
            return h.send(json.dumps({"ok": True, **bt_list()}))
        elif act == "bt": return h.send(json.dumps({"ok": True, **bt_list()}))
        elif act == "devices": return h.send(json.dumps({"ok": True, "groups": devices_list()}))
        elif act == "open" and method == "POST":
            if b.get("page") not in _PAGES: return h.send('{"ok":false,"error":"bad request"}', code=400)
            os.startfile(_PAGES[b["page"]]); return h.send('{"ok":true}')
        h.send(json.dumps({"ok": True, **_helper("list")}))
    except Exception as e:
        h.send(json.dumps({"ok": False, "error": str(e)}))

# ---------------------------------------------------------------- helper process (Windows only)
def _main(cmd, args):
    import ctypes
    from ctypes import POINTER, byref, c_long, c_ubyte, c_uint, c_ulong, c_ushort, c_void_p, c_wchar_p
    class GUID(ctypes.Structure): _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]
    class KEY(ctypes.Structure): _fields_ = [("g", GUID), ("pid", c_ulong)]
    class PV(ctypes.Structure): _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("p", c_void_p), ("x", c_void_p)]
    ole = ctypes.windll.ole32; ole.CoInitializeEx(None, 0)
    def guid(s): g = GUID(); ole.IIDFromString(s, byref(g)); return g
    def fn(p, idx, *types):   # method `idx` of a COM object
        table = ctypes.cast(ctypes.cast(c_void_p(p), POINTER(c_void_p))[0], POINTER(c_void_p))
        return ctypes.WINFUNCTYPE(c_long, c_void_p, *types)(table[idx])
    def ok(hr):
        if hr < 0: raise OSError("Windows audio error 0x%08X" % (hr & 0xFFFFFFFF))
    def create(clsid, iid):
        o = c_void_p(); ok(ole.CoCreateInstance(byref(guid(clsid)), None, 23, byref(guid(iid)), byref(o))); return o.value
    def dev_id(dev):
        p = c_void_p(); ok(fn(dev, 5, POINTER(c_void_p))(dev, byref(p))); s = c_wchar_p(p.value).value; ole.CoTaskMemFree(c_void_p(p.value)); return s
    def prop(store, fmt, pid):
        k = KEY(guid(fmt), pid); v = PV()
        if fn(store, 5, POINTER(KEY), POINTER(PV))(store, byref(k), byref(v)) < 0: return ""
        s = c_wchar_p(v.p).value if v.vt == 31 and v.p else ""; ole.PropVariantClear(byref(v)); return s or ""
    DEVICE = "{A45C254E-DF1C-4EFD-8020-67D146A850E0}"; IFACE = "{026E516E-B814-414B-83CD-856D6FEF4822}"
    if cmd == "list":
        enum = create("{BCDE0395-E52F-467C-8E3D-C4579291692E}", "{A95664D2-9614-4F35-A746-DE8DB63617E6}"); out = {"out": [], "in": []}
        for flow, name in ((0, "out"), (1, "in")):
            defs = set()
            for role in (0, 2):                       # console + communications defaults
                d = c_void_p()
                if fn(enum, 4, c_ulong, c_ulong, POINTER(c_void_p))(enum, flow, role, byref(d)) >= 0: defs.add(dev_id(d.value))
            coll = c_void_p(); ok(fn(enum, 3, c_ulong, c_ulong, POINTER(c_void_p))(enum, flow, 1, byref(coll)))     # 1 = active devices only
            n = c_uint(); ok(fn(coll.value, 3, POINTER(c_uint))(coll.value, byref(n)))
            for i in range(n.value):
                d = c_void_p(); ok(fn(coll.value, 4, c_uint, POINTER(c_void_p))(coll.value, i, byref(d)))
                st = c_void_p(); ok(fn(d.value, 4, c_ulong, POINTER(c_void_p))(d.value, 0, byref(st)))
                did = dev_id(d.value); full = prop(st.value, DEVICE, 14)
                out[name].append({"id": did, "name": prop(st.value, DEVICE, 2) or full, "sub": prop(st.value, IFACE, 2), "default": did in defs})
        print(json.dumps(out))
    elif cmd == "set":
        pc = create("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}", "{F8679F50-850A-41CF-9C72-430F290290C8}")      # IPolicyConfig (what Windows' own settings page uses)
        for role in (0, 1, 2): ok(fn(pc, 13, c_wchar_p, c_ulong)(pc, args[2], role))                           # SetDefaultEndpoint
        print(json.dumps({"ok": True}))

if __name__ == "__main__":
    try: _main(sys.argv[1], sys.argv[1:])
    except Exception as e: print(json.dumps({"error": str(e)}))
