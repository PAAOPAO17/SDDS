"""Read-only check: can the YouTube Music window's own queue be read? Looks only inside a window named YouTube Music."""
import base64, json, subprocess, time
PS = r"""
$ErrorActionPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[Windows.Automation.AutomationElement]; $T=[Windows.Automation.ControlType]; $S=[Windows.Automation.TreeScope]
$nav=[Windows.Automation.TreeWalker]::ControlViewWalker; $n=0
$w=$nav.GetFirstChild($A::RootElement)
while($w){ if($w.Current.ClassName -eq 'Chrome_WidgetWin_1' -and $w.Current.Name -match 'YouTube Music'){ $n++; 'WIN min='+$w.Current.IsOffscreen
  $d=$w.FindFirst($S::Descendants,(New-Object Windows.Automation.PropertyCondition($A::ControlTypeProperty,$T::Document)))
  if($d){ 'DOC '+$d.Current.Name; $all=$d.FindAll($S::Descendants,[Windows.Automation.Condition]::TrueCondition); 'COUNT '+$all.Count; $i=0
    foreach($e in $all){ if($i -ge 400){break}; $c=$e.Current; if($c.Name){ $i++; $c.ControlType.ProgrammaticName.Substring(12)+' | '+$c.ClassName+' | '+$c.Name } } } }
  $w=$nav.GetNextSibling($w) }
"WINDOWS $n"
"""
def handle(h, method):
    t = time.time(); enc = base64.b64encode(PS.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc], capture_output=True, timeout=40, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    h.send(json.dumps({"s": round(time.time() - t, 1), "out": r.stdout.decode("utf-8", "replace").splitlines()}))
