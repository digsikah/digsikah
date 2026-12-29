
"""The real program with its real taskbar button: opens the menu, reads it as a screen reader would, and chooses Quit."""
import ctypes, os, subprocess, sys, tempfile, time
from ctypes import wintypes as w
REPO = os.getcwd()
CHILD = r"""
import sys, os, time
sys.path.insert(0, os.getcwd())
from pynicotine import sdjumplist
sdjumplist.is_available = lambda: True
original = sdjumplist.set_tasks
def set_tasks(tasks):
    t = time.perf_counter()
    original([(a, b, '"' + os.path.join(os.getcwd(), "nicotine") + '" ' + c, d) for a, b, c, d in tasks])
    print("CHILD list set in ms", round((time.perf_counter() - t) * 1000), tasks, flush=True)
sdjumplist.set_tasks = set_tasks
delete = sdjumplist.delete_tasks
def delete_tasks():
    delete(); print("CHILD list deleted", flush=True)
sdjumplist.delete_tasks = delete_tasks
import pynicotine
sys.argv = ["nicotine"]
sys.exit(pynicotine.run())
"""
PS = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
$A=[System.Windows.Automation.AutomationElement]; $T=[System.Windows.Automation.TreeScope]
$C=[System.Windows.Automation.Condition]::TrueCondition
Add-Type 'using System;using System.Runtime.InteropServices;public class M{[DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);[DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);}'
function Click($e,$right){$r=$e.Current.BoundingRectangle;$x=[int]($r.X+$r.Width/2);$y=[int]($r.Y+$r.Height/2)
 [M]::SetCursorPos($x-3,$y);Start-Sleep -m 100;[M]::SetCursorPos($x,$y);Start-Sleep -m 200
 if($right){[M]::mouse_event(8,0,0,0,[UIntPtr]::Zero);[M]::mouse_event(16,0,0,0,[UIntPtr]::Zero)}else{[M]::mouse_event(2,0,0,0,[UIntPtr]::Zero);[M]::mouse_event(4,0,0,0,[UIntPtr]::Zero)}}
$bar=$A::RootElement.FindFirst($T::Children,(New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty,'Shell_TrayWnd')))
$button=$null
foreach($e in $bar.FindAll($T::Descendants,$C)){ if($e.Current.Name -match '^(Python|Digsikah)'){ "BUTTON [$($e.Current.Name)] $($e.Current.ClassName) id=$($e.Current.AutomationId)"; if(-not $button -and $e.Current.ControlType.ProgrammaticName -match 'Button'){$button=$e} } }
if(-not $button){"NO BUTTON"; foreach($e in $bar.FindAll($T::Descendants,$C)){"  $($e.Current.Name) / $($e.Current.ClassName)"}; exit}
Click $button $true; Start-Sleep 3
$quit=$null
foreach($top in $A::RootElement.FindAll($T::Children,$C)){ "TOP [$($top.Current.Name)] $($top.Current.ClassName)"
 if($top.Current.ClassName -notmatch 'gdk|Console|Progman'){ foreach($e in $top.FindAll($T::Descendants,$C)){ $n=$e.Current.Name; $k=$e.Current.ControlType.ProgrammaticName
  if($top.Current.ClassName -ne 'Shell_TrayWnd'){"   [$n] $k $($e.Current.BoundingRectangle)"}
  if($n -eq 'Quit Digsikah' -and -not $quit){$quit=$e} } } }
if($quit){"FOUND QUIT"; if($env:DO_CLICK -eq '1'){Click $quit $false; "CLICKED"}else{[System.Windows.Forms.SendKeys]::SendWait('{ESC}')}}else{"NO QUIT"}
"""
def main():
    home = tempfile.mkdtemp()
    os.makedirs(os.path.join(home, "Digsikah", "config"))
    with open(os.path.join(home, "Digsikah", "config", "config"), "w") as f:
        f.write("[server]\nlogin = 'jumptest'\npassw = 'x'\nauto_connect_startup = False\n[ui]\nwidth = 900\nheight = 600\nlanguage = 'en'\ntrayicon = True\n")
    # Explorer opens the second one with its own environment, as on a real computer
    env = {**os.environ, "APPDATA": home}
    child = os.path.join(REPO, "exp", "child.py")
    with open(child, "w") as f:
        f.write(CHILD)
    ps = os.path.join(REPO, "exp", "menu.ps1")
    with open(ps, "w") as f:
        f.write(PS)
    def menu(click):
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps], capture_output=True, text=True, timeout=90, env={**os.environ, "DO_CLICK": click})
        print(r.stdout[-6000:], r.stderr[-1500:], flush=True)
    print("no Digsikah open, --quit gives", subprocess.run([sys.executable, "nicotine", "--quit"], timeout=60).returncode, flush=True)
    p = subprocess.Popen([sys.executable, child], env=env, cwd=REPO)
    time.sleep(14)
    print("running", p.poll() is None, flush=True)
    menu("0"); time.sleep(1)
    menu("1")
    t = time.time()
    try:
        print("RESULT ended with", p.wait(timeout=25), "after s", round(time.time() - t, 1), flush=True)
    except subprocess.TimeoutExpired:
        print("RESULT still open after the click", flush=True)
        t = time.time()
        print("--quit directly:", subprocess.run([sys.executable, "nicotine", "--quit"], timeout=60).returncode, "s", round(time.time() - t, 1), flush=True)
        try: print("ended with", p.wait(timeout=20), flush=True)
        except subprocess.TimeoutExpired: print("still open", flush=True); p.kill()
main()
