"""USB check: what Windows and adb see on USB right now (reads only, changes nothing). GET /api/x/usbcheck"""
import json, subprocess, time

PS = r"""
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$d = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like 'USB\*' -or $_.Class -in 'WPD','AndroidUsbDeviceClass','Modem' }
$now = @($d | ForEach-Object { $p = Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_Service','DEVPKEY_Device_BusReportedDeviceDesc','DEVPKEY_Device_CompatibleIds','DEVPKEY_Device_LastArrivalDate' -ErrorAction SilentlyContinue
  $v = @{}; foreach ($q in $p) { $v[$q.KeyName] = $q.Data }
  [pscustomobject]@{ name=$_.FriendlyName; cls=$_.Class; status="$($_.Status)"; problem="$($_.Problem)"; hw=($_.InstanceId -split '\\')[1]; svc=$v['DEVPKEY_Device_Service']; bus=$v['DEVPKEY_Device_BusReportedDeviceDesc']; compat=(@($v['DEVPKEY_Device_CompatibleIds'])[0]); arrived="$($v['DEVPKEY_Device_LastArrivalDate'])" } })
$old = @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { -not $_.Present -and ($_.Class -in 'WPD','AndroidUsbDeviceClass' -or $_.InstanceId -match 'VID_(2A70|18D1|2B4C|0E8D|22D9|1EBF|2717|05C6|2970)') } | ForEach-Object { [pscustomobject]@{ name=$_.FriendlyName; cls=$_.Class; hw=($_.InstanceId -split '\\')[1] } })
@{ now=$now; before=$old } | ConvertTo-Json -Depth 4 -Compress
"""

def _run(cmd, t):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=t, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    except Exception as e: return f"{type(e).__name__}: {e}"

def handle(h, method):
    import diagnose
    a = diagnose._adb()
    out = {"at": time.strftime("%H:%M:%S"), "adb": _run([a, "devices"], 10).splitlines()[1:]}
    raw = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], 60)
    try: out["usb"] = json.loads(raw)
    except ValueError: out["usb"] = raw[-1500:]
    h.send(json.dumps(out), "application/json")
