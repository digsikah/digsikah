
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
    original([(a, b, '"' + os.path.join(os.getcwd(), "exp", "quitlog.py").replace("/", chr(92)) + '" ' + c, d) for a, b, c, d in tasks])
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
Add-Type 'using System;using System.Text;using System.Collections.Generic;using System.Runtime.InteropServices;public class W{delegate bool P(IntPtr h,IntPtr l);[DllImport("user32.dll")]static extern bool EnumWindows(P p,IntPtr l);[DllImport("user32.dll")]public static extern IntPtr FindWindowEx(IntPtr a,IntPtr b,string c,string d);[DllImport("user32.dll")]public static extern bool IsWindowVisible(IntPtr h);[DllImport("user32.dll")]public static extern void keybd_event(byte v,byte s,uint f,UIntPtr e);public static void K(byte v,uint f){keybd_event(v,0,f,UIntPtr.Zero);}public static List<IntPtr> Core(){var r=new List<IntPtr>();foreach(var c in new[]{"Windows.UI.Core.CoreWindow","Xaml_WindowedPopupClass","XamlExplorerHostIslandWindow","DV2ControlHost"}){IntPtr h=IntPtr.Zero;while((h=FindWindowEx(IntPtr.Zero,h,c,null))!=IntPtr.Zero)r.Add(h);}return r;}}'
function Look(){ foreach($h in [W]::Core()){ try{ $wn=$A::FromHandle($h); if($wn.Current.Name -notmatch "Jump"){continue}; "WIN [$($wn.Current.Name)] $($wn.Current.ClassName) visible=$([W]::IsWindowVisible($h)) $($wn.Current.BoundingRectangle)"
  foreach($e in $wn.FindAll($T::Descendants,$C)){ "   [$($e.Current.Name)] $($e.Current.ControlType.ProgrammaticName) $($e.Current.BoundingRectangle)"; if($e.Current.Name -eq 'Quit Digsikah' -and -not $script:quit){$script:quit=$e} } }catch{"  $_"} } }
$script:quit=$null
Click $button $true
for($i=0;$i -lt 8 -and -not $script:quit;$i++){ Start-Sleep 2; $out=Look }
"MOUSE:"; $out
if(-not $script:quit){ [W]::K(0x1B,0);[W]::K(0x1B,2);Start-Sleep 1
 [W]::K(0x5B,0);[W]::K(0x12,0);[W]::K(0x34,0);[W]::K(0x34,2);[W]::K(0x12,2);[W]::K(0x5B,2)
 for($i=0;$i -lt 6 -and -not $script:quit;$i++){ Start-Sleep 2; $out=Look }
 "WIN+ALT+4:"; $out }
if($script:quit){"FOUND QUIT"; if($env:DO_CLICK -eq '1'){Click $script:quit $false; "CLICKED"}else{[W]::K(0x1B,0);[W]::K(0x1B,2)}}else{"NO QUIT"}
"""
def main():
    home = tempfile.mkdtemp()
    os.makedirs(os.path.join(home, "Digsikah", "config"))
    with open(os.path.join(home, "Digsikah", "config", "config"), "w") as f:
        f.write("[server]\nlogin = 'jumptest'\npassw = 'x'\nauto_connect_startup = False\n[ui]\nwidth = 900\nheight = 600\nlanguage = 'en'\ntrayicon = True\n")
    # Explorer opens the second one with its own environment, as on a real computer
    env = {k: v for k, v in os.environ.items() if k not in ("HOME", "MSYSTEM")}
    env.update(APPDATA=home, TEMP=r"C:\Users\RUNNER~1\AppData\Local\Temp\2", TMP=r"C:\Users\RUNNER~1\AppData\Local\Temp\2")
    child = os.path.join(REPO, "exp", "child.py")
    with open(child, "w") as f:
        f.write(CHILD)
    with open(os.path.join(REPO, "exp", "quitlog.py"), "w") as f:
        f.write("""
import os, sys, traceback
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, root)
out = open(os.path.join(root, "exp", "quit.log"), "a"); print("started", sys.argv, file=out, flush=True)
try:
    import time, faulthandler
    faulthandler.dump_traceback_later(8, file=out)
    t = time.time()
    print("env", {k: v for k, v in os.environ.items() if k in ("USERNAME", "SESSIONNAME", "TEMP", "MSYSTEM", "DBUS_SESSION_BUS_ADDRESS")}, sys.executable, file=out, flush=True)
    from pynicotine import sdquit
    from gi.repository import Gio, GLib
    print("gi", time.time() - t, file=out, flush=True)
    try:
        c = Gio.bus_get_sync(Gio.BusType.SESSION)
        print("bus", c.get_unique_name(), time.time() - t, file=out, flush=True)
        print(c.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None, None, 0, 5000, None), file=out, flush=True)
    except GLib.Error as e: print("bus error", e, file=out, flush=True)
    print("quit_running", sdquit.quit_running(), file=out, flush=True)
except BaseException: traceback.print_exc(file=out)
out.close()
""")
    ps = os.path.join(REPO, "exp", "menu.ps1")
    with open(ps, "w") as f:
        f.write(PS)
    def menu(click):
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps], capture_output=True, text=True, timeout=150, env={**os.environ, "DO_CLICK": click})
        print(r.stdout[-6000:], r.stderr[-1500:], flush=True)
    print("no Digsikah open, --quit gives", subprocess.run([sys.executable, "nicotine", "--quit"], timeout=60, env=env).returncode, flush=True)
    p = subprocess.Popen([sys.executable, child], env=env, cwd=REPO)
    time.sleep(14)
    print("env here", {k: v for k, v in os.environ.items() if k in ("USERNAME", "SESSIONNAME", "TEMP", "MSYSTEM", "DBUS_SESSION_BUS_ADDRESS")})
    print("running", p.poll() is None, flush=True)
    menu("0"); time.sleep(1)
    menu("1")
    time.sleep(16)
    log = os.path.join(REPO, "exp", "quit.log")
    print("LOG", open(log).read() if os.path.exists(log) else "never started", flush=True)
    t = time.time()
    try:
        print("RESULT ended with", p.wait(timeout=25), "after s", round(time.time() - t, 1), flush=True)
    except subprocess.TimeoutExpired:
        print("RESULT still open after the click", flush=True)
        t = time.time()
        print("--quit directly:", subprocess.run([sys.executable, "nicotine", "--quit"], timeout=60, env=env).returncode, "s", round(time.time() - t, 1), flush=True)
        try: print("ended with", p.wait(timeout=20), flush=True)
        except subprocess.TimeoutExpired: print("still open", flush=True); p.kill()
main()
