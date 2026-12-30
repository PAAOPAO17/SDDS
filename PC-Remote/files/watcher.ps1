# Runs on Windows: shuts down on request, and streams the screen while someone is viewing.
# Writes C:\pc-remote-trigger\watcher.log so problems are visible.
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
# Windows PowerShell only knows C# 5: no "out float x" inside a call, or the whole block fails and the volume does nothing
Add-Type @"
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
    int f1(); int f2(); int f3(); int f4();
    int SetMasterVolumeLevelScalar(float level, System.Guid context);
    int f6(); int GetMasterVolumeLevelScalar(out float level);
    int f8(); int f9(); int f10();
    int f11();
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool mute, System.Guid context);
    int GetMute([MarshalAs(UnmanagedType.Bool)] out bool mute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref System.Guid id, int ctx, System.IntPtr aa, out IAudioEndpointVolume vol); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f1(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ep); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class Vol {
    static IAudioEndpointVolume Ep() {
        var en = (IMMDeviceEnumerator)new MMDeviceEnumeratorComObject();
        IMMDevice dev; IAudioEndpointVolume ep;
        Marshal.ThrowExceptionForHR(en.GetDefaultAudioEndpoint(0, 1, out dev));
        var g = typeof(IAudioEndpointVolume).GUID;
        Marshal.ThrowExceptionForHR(dev.Activate(ref g, 23, System.IntPtr.Zero, out ep));
        return ep;
    }
    public static int GetLevel() { float l; Marshal.ThrowExceptionForHR(Ep().GetMasterVolumeLevelScalar(out l)); return (int)System.Math.Round(l * 100); }
    public static bool GetMute() { bool m; Marshal.ThrowExceptionForHR(Ep().GetMute(out m)); return m; }
    public static void SetLevel(int pct) { Marshal.ThrowExceptionForHR(Ep().SetMasterVolumeLevelScalar(pct / 100f, System.Guid.Empty)); }
    public static void SetMute(bool m) { Marshal.ThrowExceptionForHR(Ep().SetMute(m, System.Guid.Empty)); }
}
"@
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Native {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [StructLayout(LayoutKind.Sequential)] struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUTINFO plii);
    // milliseconds since the last keyboard / mouse / touch input
    public static uint IdleMs() {
        LASTINPUTINFO i = new LASTINPUTINFO();
        i.cbSize = (uint)Marshal.SizeOf(typeof(LASTINPUTINFO));
        if (!GetLastInputInfo(ref i)) return 0;
        return unchecked((uint)Environment.TickCount - i.dwTime);
    }
}
"@
[Native]::SetProcessDPIAware() | Out-Null

$dir = "C:\pc-remote-trigger"
$f = "$dir\shutdown"; $hb = "$dir\view"; $img = "$dir\screen.jpg"; $tmp = "$dir\screen.tmp"; $logf = "$dir\watcher.log"; $msgf = "$dir\message.txt"; $clrf = "$dir\message.clear"
Remove-Item $f, $hb, $img, $tmp, "$dir\message.txt", "$dir\message.tmp", "$dir\message.clear", "$dir\activity.txt", "$dir\activity.tmp", "$dir\action.txt", "$dir\action.tmp", "$dir\message.on", "$dir\volume.txt", "$dir\volume.tmp" -Force -ErrorAction SilentlyContinue
Remove-Item "$dir\type-*" -Force -ErrorAction SilentlyContinue
Set-Content $logf ""
function Log($m) { Add-Content $logf ("{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $m) }
Log "watcher started (pid $PID)"

# quality profiles: picture width, JPEG quality, pause between frames (ms)
$profiles = @{
    low  = @{ w = 640;  q = 40; ms = 110 }   # mobile data
    med  = @{ w = 960;  q = 50; ms = 45 }
    high = @{ w = 1280; q = 60; ms = 15 }    # Wi-Fi
}
$jpg = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq "image/jpeg" }
$q = New-Object System.Drawing.Imaging.EncoderParameters(1)
$q.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]50)
$md5 = [System.Security.Cryptography.MD5]::Create()
$bmp = $null; $wasViewing = $false; $lastErr = ""; $lastAlive = [datetime]::MinValue
# activity alert: PC idle for $idleLimit seconds, then used again -> tell the container (which notifies your phone)
$idleLimit = 300; $wasIdle = $false; $maxIdle = 0; $lastIdleCheck = [datetime]::MinValue
$actf = "$dir\activity.txt"; $actTmp = "$dir\activity.tmp"
$pwrf = "$dir\action.txt"; $cfgf = "$dir\config.json"; $lastCfg = [datetime]::MinValue
$volf = "$dir\volume.txt"; $audiof = "$dir\audio.json"; $lastAudio = [datetime]::MinValue
$curProf = ""; $prof = "med"; $lastProfCheck = [datetime]::MinValue; $lastHash = ""; $cfg = $profiles["med"]

function Stop-Capture {
    foreach ($o in $script:gs, $script:small, $script:g, $script:bmp) { if ($o) { $o.Dispose() } }
    $script:bmp = $null
}


# Overlay window that never takes keyboard focus (falls back to a normal window if this can't compile)
$overlayOk = $true
try {
    Add-Type -ErrorAction Stop -WarningAction SilentlyContinue -ReferencedAssemblies System.Windows.Forms, System.Drawing -TypeDefinition @"
using System.Windows.Forms;
public class OverlayForm : Form {
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams {
        get { CreateParams p = base.CreateParams; p.ExStyle |= 0x80 | 0x08000000 | 0x20; return p; }   // tool window, never takes focus, mouse clicks pass straight through
    }
}
"@
} catch { $overlayOk = $false; Log "overlay fallback: $($_.Exception.Message)" }

# Shows plain text (no background) in the middle of the screen. White text with a thin dark outline so it
# is readable on any wallpaper. It cannot be dismissed on the PC (clicks pass through it): only the phone removes it.
function Show-Message($text) {
    if ($script:form) { $script:form.Close(); $script:form = $null }
    $key = [System.Drawing.Color]::FromArgb(1, 2, 3)   # this colour is made fully transparent
    if ($script:overlayOk) { $fm = New-Object OverlayForm } else { $fm = New-Object System.Windows.Forms.Form }
    $fm.FormBorderStyle = "None"; $fm.TopMost = $true; $fm.ShowInTaskbar = $false
    $fm.BackColor = $key; $fm.TransparencyKey = $key
    $area = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
    $size = 24; if ($text.Length -lt 120) { $size = 34 }; if ($text.Length -lt 40) { $size = 48 }
    $font = New-Object System.Drawing.Font("Segoe UI", $size, [System.Drawing.FontStyle]::Bold)
    $bm = New-Object System.Drawing.Bitmap 1, 1
    $mg = [System.Drawing.Graphics]::FromImage($bm)
    $m = $mg.MeasureString($text, $font, [int]($area.Width * 0.8))
    $mg.Dispose(); $bm.Dispose()
    $fw = [Math]::Min([int]$m.Width + 40, $area.Width); $fh = [Math]::Min([int]$m.Height + 40, $area.Height)
    $fm.StartPosition = "Manual"
    $fm.Bounds = New-Object System.Drawing.Rectangle(($area.Left + [int](($area.Width - $fw) / 2)), ($area.Top + [int](($area.Height - $fh) / 2)), $fw, $fh)
    $fm.Tag = @{ Text = $text; Font = $font }
    $fm.Add_Paint({
        param($s, $e)
        $g = $e.Graphics
        $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $sf = New-Object System.Drawing.StringFormat
        $sf.Alignment = [System.Drawing.StringAlignment]::Center; $sf.LineAlignment = [System.Drawing.StringAlignment]::Center
        foreach ($d in @(@(-2, 0), @(2, 0), @(0, -2), @(0, 2), @(-2, -2), @(2, -2), @(-2, 2), @(2, 2))) {
            $o = New-Object System.Drawing.RectangleF($d[0], $d[1], $s.ClientSize.Width, $s.ClientSize.Height)
            $g.DrawString($s.Tag.Text, $s.Tag.Font, [System.Drawing.Brushes]::Black, $o, $sf)
        }
        $r = New-Object System.Drawing.RectangleF(0, 0, $s.ClientSize.Width, $s.ClientSize.Height)
        $g.DrawString($s.Tag.Text, $s.Tag.Font, [System.Drawing.Brushes]::White, $r, $sf)
    })
    $fm.Add_FormClosed({ $script:form = $null; Remove-Item "$($script:dir)\message.on" -Force -ErrorAction SilentlyContinue })
    $fm.Show()
    $script:form = $fm
    Set-Content "$($script:dir)\message.on" "1"   # lets the phone know a message is showing
}
# Typing from the phone. SendKeys gives some characters a special meaning, so those go in braces
$keyMap = @{ enter = "{ENTER}"; backspace = "{BACKSPACE}"; escape = "{ESC}"; tab = "{TAB}"; delete = "{DELETE}"; up = "{UP}"; down = "{DOWN}"; left = "{LEFT}"; right = "{RIGHT}"
    start = "^{ESC}"; switch = "%{TAB}"; copy = "^c"; paste = "^v"; undo = "^z"; selectall = "^a"; closetab = "^w"; newtab = "^t" }
function ConvertTo-SendKeys($text) {
    $t = $text -replace "`r`n", "`n"
    $t = [regex]::Replace($t, '[+^%~(){}\[\]]', { param($m) "{" + $m.Value + "}" })
    return $t.Replace("`n", "{ENTER}").Replace("`t", "{TAB}")
}
$lastType = [datetime]::MinValue
$lastLock = [datetime]::MinValue; $winLock = ""; $mySession = [System.Diagnostics.Process]::GetCurrentProcess().SessionId
$form = $null; $formEnd = [datetime]::MinValue

# Tells the setup page which Tailscale link this PC has (refreshed every 20 seconds). On a thread of its own: on a very busy PC
# Tailscale can take minutes to answer, and the phone must not lose its connection meanwhile.
$infoCode = {
param($dir)
function Update-Info {
    $tsx = "$env:ProgramFiles\Tailscale\tailscale.exe"
    $o = @{ pc = $env:COMPUTERNAME; state = "NotInstalled"; dns = ""; serving = $false; account = ""; phones_online = 0 }
    if (Test-Path $tsx) {
        try {
            $st = (& $tsx status --json | Out-String | ConvertFrom-Json)
            $o.state = [string]$st.BackendState
            $o.dns = ([string]$st.Self.DNSName).TrimEnd(".")
            try { $uid = [string]$st.Self.UserID; $o.account = [string]$st.User.$uid.LoginName } catch { }
            try { $o.phones_online = @($st.Peer.PSObject.Properties.Value | Where-Object { ($_.OS -eq "iOS" -or $_.OS -eq "android") -and $_.Online }).Count } catch { }
            $sv = (& $tsx serve status 2>&1 | Out-String)
            $o.serving = ($o.dns -ne "" -and $sv -match [regex]::Escape("https://" + $o.dns))
        } catch { $o.state = "Error" }
    }
    try {
        [System.IO.File]::WriteAllText("$dir\info.tmp", ($o | ConvertTo-Json -Compress))
        Move-Item "$dir\info.tmp" "$dir\info.json" -Force
    } catch { }
}
while ($true) { Update-Info; Start-Sleep -Seconds 20 }
}
$infoThread = [powershell]::Create()
$infoThread.AddScript($infoCode.ToString()).AddArgument($dir) | Out-Null
$infoThread.BeginInvoke() | Out-Null
# Looks for serious trouble in Windows' own logs and leaves a file for each: the container sends it to your phone. Reads only.
$alarmCode = {
param($dir)
$seen = @{}; $told = @{}; $mark = "$dir\alarms-seen.txt"; $since = (Get-Date).AddMinutes(-2)
try { $t = [datetime]::Parse([System.IO.File]::ReadAllText($mark), $null, "RoundtripKind"); if ($t -lt $since) { $since = $t } } catch { }     # what happened while the PC was restarting counts too
if ($since -lt (Get-Date).AddHours(-12)) { $since = (Get-Date).AddHours(-12) }
function Send-Alarm($kind, $title, $body) {
    $k = "$kind|$body"; if ($told[$k] -and ((Get-Date) - $told[$k]).TotalHours -lt 6) { return }
    $told[$k] = Get-Date; $n = "$dir\alarm-$([datetime]::UtcNow.Ticks)-$kind"
    [System.IO.File]::WriteAllText("$n.tmp", (@{ kind = $kind; title = $title; body = $body } | ConvertTo-Json -Compress)); Move-Item "$n.tmp" "$n.json" -Force
}
function Get-New($filter) {
    $filter.StartTime = $since.AddSeconds(-60)
    foreach ($e in @(Get-WinEvent -FilterHashtable $filter -MaxEvents 40 -ErrorAction SilentlyContinue)) { $k = "$($e.LogName)|$($e.RecordId)"; if (-not $seen[$k]) { $seen[$k] = 1; $e } }
}
function Get-Field($e, $name) { try { [string](([xml]$e.ToXml()).Event.EventData.Data | Where-Object { $_.Name -eq $name } | Select-Object -First 1).'#text' } catch { "" } }
function Find-Trouble {
    $start = Get-Date
    $av = @(Get-New @{ LogName = "Microsoft-Windows-Windows Defender/Operational"; Id = 1006, 1116, 1117, 1118, 1119, 5001, 5010, 5012 } | Sort-Object TimeCreated)
    foreach ($g in @($av | Where-Object { $_.Id -lt 2000 } | Group-Object { Get-Field $_ "Threat Name" })) {
        $ids = @($g.Group | ForEach-Object { $_.Id }); $file = Split-Path (((Get-Field $g.Group[0] "Path") -split ";")[0] -replace "^\w+:_", "") -Leaf -ErrorAction SilentlyContinue
        $what = $g.Name + $(if ($file) { " in $file" })
        if ($ids -contains 1118 -or $ids -contains 1119) { Send-Alarm "virus" "A virus could not be removed" "$what. Open Windows Security on your PC." }
        elseif ($ids -contains 1117) { Send-Alarm "virus" "Virus found and dealt with" "$what. Windows Defender took care of it." }
        else { Send-Alarm "virus" "Virus found on your PC" "$what. Open Windows Security on your PC." }
    }
    if (@($av | Where-Object { $_.Id -ge 5000 }).Count) { Send-Alarm "shield" "Virus protection was switched off" "Windows Defender's protection is off. If that wasn't you, look at your PC." }
    if (@(Get-New @{ LogName = "System"; ProviderName = "Microsoft-Windows-Kernel-Power"; Id = 41 }).Count) { Send-Alarm "crash" "Your PC stopped without shutting down" "It crashed or lost power, and has started again." }
    if (@(Get-New @{ LogName = "System"; ProviderName = "disk"; Id = 7, 51, 52 }).Count) { Send-Alarm "disk" "A disk in your PC has errors" "Windows reported a disk problem. Copy your important files soon." }
    try { $c = New-Object System.IO.DriveInfo $env:SystemDrive; if ($c.AvailableFreeSpace -lt 2GB) { Send-Alarm "space" "Your PC is almost full" "Less than 2 GB is free on $env:SystemDrive." } } catch { }
    $script:since = $start; try { [System.IO.File]::WriteAllText($mark, $start.ToString("o")) } catch { }
}
while ($true) { try { Find-Trouble } catch { }; Start-Sleep -Seconds 15 }
}
$alarmThread = [powershell]::Create()
$alarmThread.AddScript($alarmCode.ToString()).AddArgument($dir) | Out-Null
$alarmThread.BeginInvoke() | Out-Null
# started by Windows' task scheduler it would only get the processor time that other programs leave over
try { [System.Diagnostics.Process]::GetCurrentProcess().PriorityClass = "Normal" } catch { }

try {
while ($true) {
    if (((Get-Date) - $lastAlive).TotalSeconds -ge 2) {   # "I'm running" signal for the app
        try { Set-Content "$dir\alive" (Get-Date -Format o) } catch { }
        $lastAlive = Get-Date
    }
    if (((Get-Date) - $lastCfg).TotalSeconds -ge 10) {   # idle time chosen in the app
        $lastCfg = Get-Date
        try { $c = [System.IO.File]::ReadAllText($cfgf) | ConvertFrom-Json; if ([int]$c.idle_seconds -ge 30) { $idleLimit = [int]$c.idle_seconds } } catch { }
    }
    if (((Get-Date) - $lastIdleCheck).TotalMilliseconds -ge 1000) {   # idle / activity detection
        $lastIdleCheck = Get-Date
        $idle = [Native]::IdleMs() / 1000
        if ($idle -ge $idleLimit) {
            $wasIdle = $true
            if ($idle -gt $maxIdle) { $maxIdle = $idle }
        } elseif ($wasIdle) {   # was idle long enough, and there was input since
            try {
                [System.IO.File]::WriteAllText($actTmp, [string][int]$maxIdle)
                Move-Item $actTmp $actf -Force
                Log ("activity after {0} s idle" -f [int]$maxIdle)
            } catch { }
            $wasIdle = $false; $maxIdle = 0
        }
    }
    [System.Windows.Forms.Application]::DoEvents()
    if (Test-Path $clrf) {   # "remove message" from the phone
        Remove-Item $clrf -Force -ErrorAction SilentlyContinue
        if ($form) { $form.Close(); $form = $null }
        Log "message cleared"
    }
    if (Test-Path $msgf) {
        try {
            $text = [System.IO.File]::ReadAllText($msgf, [System.Text.Encoding]::UTF8)
            Remove-Item $msgf -Force
            Log "message shown"
            Show-Message $text
        } catch { }   # file briefly in use: try again next loop
    }
    if (Test-Path $volf) {   # volume / mute from the phone
        try {
            $c = [System.IO.File]::ReadAllText($volf) | ConvertFrom-Json; Remove-Item $volf -Force
            if ($null -ne $c.level) { [Vol]::SetLevel([int]$c.level) }
            if ($null -ne $c.mute)  { [Vol]::SetMute([bool]$c.mute) }
            $lastType = Get-Date   # stay quick while the slider moves
            Log ("volume: level=" + $c.level + " mute=" + $c.mute)
        } catch { Log "volume error: $($_.Exception.Message)" }
    }
    if (((Get-Date) - $lastAudio).TotalSeconds -ge 1) {   # report current level so sliders on other phones stay in sync
        $lastAudio = Get-Date
        try { Set-Content $audiof (@{ level = [Vol]::GetLevel(); mute = [Vol]::GetMute() } | ConvertTo-Json -Compress) } catch { if (-not $audioErr) { $audioErr = $true; Log "volume can't be read: $($_.Exception.Message)" } }
    }
    foreach ($tf in @(Get-ChildItem "$dir\type-*.json" -ErrorAction SilentlyContinue | Sort-Object Name)) {   # typing from the phone, oldest first
        try {
            $c = [System.IO.File]::ReadAllText($tf.FullName, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
            if ($c.text) { [System.Windows.Forms.SendKeys]::SendWait((ConvertTo-SendKeys ([string]$c.text))) }
            elseif ($keyMap.ContainsKey([string]$c.key)) { [System.Windows.Forms.SendKeys]::SendWait($keyMap[[string]$c.key]) }
        } catch { Log "typing error: $($_.Exception.Message)" }   # what was typed is never written to the log
        Remove-Item $tf.FullName -Force -ErrorAction SilentlyContinue
        $lastType = Get-Date
    }
    if (((Get-Date) - $lastLock).TotalSeconds -ge 3) {   # is Windows' own lock screen up? The phone shows it, but only the PC can open it
        $lastLock = Get-Date
        $now = if (Get-Process LogonUI -ErrorAction SilentlyContinue | Where-Object { $_.SessionId -eq $mySession }) { "1" } else { "0" }
        if ($now -ne $winLock) { try { [System.IO.File]::WriteAllText("$dir\winlock", $now); $winLock = $now } catch { } }
    }
    if (Test-Path $pwrf) {   # restart / lock from the phone
        try {
            $act = ([System.IO.File]::ReadAllText($pwrf)).Trim(); Remove-Item $pwrf -Force
            Log "action: $act"
            if ($act -eq "restart") { shutdown.exe /r /t 0 /f }
            elseif ($act -eq "lock") { rundll32.exe user32.dll,LockWorkStation }
        } catch { }
    }
    if (Test-Path $f) { Log "shutdown requested"; Remove-Item $f -Force; shutdown.exe /s /t 0 /f; break }

    $viewing = (Test-Path $hb) -and ([Math]::Abs(((Get-Date) - (Get-Item $hb).LastWriteTime).TotalSeconds) -lt 8)
    if ($viewing -and -not $wasViewing) { Log "viewing started" }
    if (-not $viewing -and $wasViewing) { Log "viewing stopped" }
    $wasViewing = $viewing

    if ($viewing) {
        $delay = 30
        try {
            # the phone's chosen quality is written into the "view" file by the container
            if (((Get-Date) - $lastProfCheck).TotalMilliseconds -gt 500) {
                $lastProfCheck = Get-Date
                try { $p = (Get-Content $hb -Raw -ErrorAction Stop).Trim() } catch { $p = $prof }
                if (-not $profiles.ContainsKey($p)) { $p = "med" }
                if ($p -ne $curProf) {
                    Stop-Capture
                    $curProf = $p; $prof = $p; $cfg = $profiles[$p]; $lastHash = ""
                    $q.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]$cfg.q)
                    Log "quality: $p"
                }
            }
            $delay = [int]$cfg.ms

            if (-not $bmp) {   # set up once per session / quality change, reuse for every frame
                $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
                $w = [Math]::Min([int]$cfg.w, $b.Width); $h = [int]($b.Height * $w / $b.Width)
                $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
                $g = [System.Drawing.Graphics]::FromImage($bmp)
                $small = New-Object System.Drawing.Bitmap $w, $h
                $gs = [System.Drawing.Graphics]::FromImage($small)
                $gs.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::Low
            }
            $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
            $gs.DrawImage($bmp, 0, 0, $w, $h)
            $ms = New-Object System.IO.MemoryStream
            $small.Save($ms, $jpg, $q)
            $bytes = $ms.ToArray(); $ms.Dispose()

            # only send a frame if the screen actually changed (saves data when idle)
            $hash = [Convert]::ToBase64String($md5.ComputeHash($bytes))
            if ($hash -ne $lastHash) {
                $lastHash = $hash
                [System.IO.File]::WriteAllBytes($tmp, $bytes)
                try { Move-Item $tmp $img -Force } catch { }   # reader briefly using the file: skip this frame
            }
        } catch {
            $err = $_.Exception.Message
            if ($err -ne $lastErr) { Log "capture error: $err"; $lastErr = $err }
            Stop-Capture
            Start-Sleep -Milliseconds 500
        }
        Start-Sleep -Milliseconds $delay
    } else {
        if ($bmp) { Stop-Capture }
        $curProf = ""
        Remove-Item $img -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds $(if ($form -or ((Get-Date) - $lastType).TotalSeconds -lt 20) { 50 } else { 400 })
    }
}
} catch { Log "FATAL: $($_.Exception.Message)" } finally { Log "watcher stopped" }
