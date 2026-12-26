"""USB check: what Windows and adb see on USB right now (reads only, changes nothing). GET /api/x/usbcheck"""
import json, subprocess, time

PS = r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$d = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like 'USB\*' -or $_.Class -in 'WPD','AndroidUsbDeviceClass','Modem' }
$now = @($d | ForEach-Object { $p = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_Service','DEVPKEY_Device_BusReportedDeviceDesc','DEVPKEY_Device_CompatibleIds','DEVPKEY_Device_LastArrivalDate' -ErrorAction SilentlyContinue
  $v = @{}; foreach ($q in $p) { $v[$q.KeyName] = $q.Data }
  [pscustomobject]@{ name=$_.FriendlyName; cls=$_.Class; status="$($_.Status)"; problem="$($_.Problem)"; hw=($_.InstanceId -split '\\')[1]; svc=$v['DEVPKEY_Device_Service']; bus=$v['DEVPKEY_Device_BusReportedDeviceDesc']; compat=(@($v['DEVPKEY_Device_CompatibleIds'])[0]); arrived="$($v['DEVPKEY_Device_LastArrivalDate'])" } })
$old = @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { -not $_.Present -and ($_.Class -in 'WPD','AndroidUsbDeviceClass' -or $_.InstanceId -match 'VID_(2A70|18D1|2B4C|0E8D|22D9|1EBF|2717|05C6|2970)') } | ForEach-Object { [pscustomobject]@{ name=$_.FriendlyName; cls=$_.Class; hw=($_.InstanceId -split '\\')[1] } })
$ph = @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -match 'VID_18D1' } | ForEach-Object { $x = $_
  $p = @{}; Get-PnpDeviceProperty -InstanceId $x.InstanceId -ErrorAction SilentlyContinue | Where-Object { $_.KeyName -match 'CompatibleIds|HardwareIds|FirstInstallDate|LastArrivalDate|LastRemovalDate|DriverInfPath|DriverProvider|_Class$|Service|LocationInfo|BusReported' } | ForEach-Object { $p[($_.KeyName -replace '.*Device_','')] = ($_.Data -join ' | ') }
  $g = (Get-ItemProperty -Path ("HKLM:\SYSTEM\CurrentControlSet\Enum\" + $x.InstanceId + "\Device Parameters") -ErrorAction SilentlyContinue)
  [pscustomobject]@{ name=$x.FriendlyName; present=$x.Present; hw=($x.InstanceId -split '\\')[1]; p=$p; guid=("" + $g.DeviceInterfaceGUIDs + $g.DeviceInterfaceGUID) } })
@{ now=$now; before=$old; google=$ph } | ConvertTo-Json -Depth 4 -Compress
"""

def _run(cmd, t):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=t, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    except Exception as e: return f"{type(e).__name__}: {e}"

def handle(h, method):
    import diagnose
    a = diagnose._adb()
    out = {"at": time.strftime("%H:%M:%S"), "adb": _run([a, "devices", "-l"], 10).splitlines()[1:], "adbver": _run([a, "version"], 10), "fastboot": _run([str(__import__("pathlib").Path(a).with_name("fastboot.exe")), "devices"], 10)}
    if "try" in h.path:      # is it adb itself? ask a second, private adb (own port, own log), once per USB method, and close it again; PhoneDeck's own adb is not touched
        import os
        out["server"] = _run([a, "server-status"], 10)
        out["procs"] = _run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process -Filter \"name='adb.exe'\" | ForEach-Object { \"$($_.ProcessId) $($_.CreationDate) $($_.ExecutablePath) $($_.CommandLine)\" }"], 20)
        for lib in ("1", "0"):
            env = dict(os.environ, ADB_LIBUSB=lib, ADB_TRACE="usb,transport"); r = []
            def q(*c, t=12):
                try: x = subprocess.run([a, "-P", "5047", *c], capture_output=True, timeout=t, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)); return (x.stdout + x.stderr).decode("utf-8", "replace")
                except Exception as e: return f"{type(e).__name__}: {e}"
            try:
                q("start-server"); time.sleep(4); r = [l for l in q("devices", "-l").splitlines() if "adb" not in l[:4]][-4:]; st = q("server-status")[-700:]
            finally: q("kill-server")
            log = os.path.join(os.environ.get("TEMP", ""), "adb.log")
            try: tail = open(log, encoding="utf-8", errors="replace").read()[-2500:]
            except OSError as e: tail = str(e)
            out["libusb" + lib] = {"devices": r, "status": st, "log": tail}
        return h.send(json.dumps(out), "application/json")
    raw = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], 60)
    try: out["usb"] = json.loads(raw)
    except ValueError: out["usb"] = raw[-1500:]
    h.send(json.dumps(out), "application/json")
