# Run PhoneDeck as administrator at every Windows logon (no UAC prompt after this one-time setup). "-Undo" goes back to normal.
param([switch]$Undo)
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyw = (Get-Command pythonw.exe -ErrorAction Stop).Source
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
# stop every running PhoneDeck (tray + Studio)
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' or Name='python.exe'" | Where-Object { $_.CommandLine -like '*tray.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep 1
Unregister-ScheduledTask -TaskName PhoneDeck -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName PhoneDeckStudio -Confirm:$false -ErrorAction SilentlyContinue
if ($Undo) {
  Set-ItemProperty $run PhoneDeck ('"' + $pyw + '" "' + $dir + '\tray.py"')
  Start-Process $pyw -ArgumentList ('"' + $dir + '\tray.py"') -WorkingDirectory $dir
  Write-Host "PhoneDeck now runs as a normal program again."
} else {
  Remove-ItemProperty $run PhoneDeck -ErrorAction SilentlyContinue   # otherwise it would also start a second, non-admin copy
  $me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
  Register-ScheduledTask -TaskName PhoneDeck -Force `
    -Action (New-ScheduledTaskAction -Execute $pyw -Argument ('"' + $dir + '\tray.py"') -WorkingDirectory $dir) `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) `
    -Principal (New-ScheduledTaskPrincipal -UserId $me -RunLevel Highest -LogonType Interactive) `
    -Settings (New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable) | Out-Null
  # Studio must NOT be elevated: Windows blocks drag & drop from Explorer into an administrator window
  Register-ScheduledTask -TaskName PhoneDeckStudio -Force `
    -Action (New-ScheduledTaskAction -Execute $pyw -Argument ('"' + $dir + '\tray.py" --studio') -WorkingDirectory $dir) `
    -Principal (New-ScheduledTaskPrincipal -UserId $me -RunLevel Limited -LogonType Interactive) `
    -Settings (New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries) | Out-Null
  Start-ScheduledTask -TaskName PhoneDeck
  Write-Host "Done. PhoneDeck now starts as administrator with Windows (no prompt) and is running that way now."
}
