"""The real media flyout of Windows: what name it gives, before and after the entry in the Start menu."""
import os, sys, subprocess, time, threading, base64
REPO = os.getcwd(); sys.path.insert(0, REPO)
PS = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms, System.Runtime.WindowsRuntime
$A=[System.Windows.Automation.AutomationElement]; $T=[System.Windows.Automation.TreeScope]; $C=[System.Windows.Automation.Condition]::TrueCondition
Add-Type 'using System;using System.Runtime.InteropServices;public class W{[DllImport("user32.dll")]public static extern void keybd_event(byte v,byte s,uint f,UIntPtr e);[DllImport("user32.dll")]public static extern IntPtr FindWindowEx(IntPtr a,IntPtr b,string c,string d);public static void K(byte v,uint f){keybd_event(v,0,f,UIntPtr.Zero);}}'
$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Await($op,$type){$t=$asTask.MakeGenericMethod($type).Invoke($null,@($op));$null=$t.Wait(8000);$t.Result}
$M=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
try{ $m=Await ($M::RequestAsync()) $M; foreach($s in $m.GetSessions()){ "SESSION id=[$($s.SourceAppUserModelId)] status=$($s.GetPlaybackInfo().PlaybackStatus)"; $t=$s.GetTimelineProperties(); "TIMELINE pos=$($t.Position) end=$($t.EndTime) maxseek=$($t.MaxSeekTime) updated=$($t.LastUpdatedTime)"
 $c=$s.GetPlaybackInfo().Controls; "CAN seek=$($c.IsPlaybackPositionEnabled) next=$($c.IsNextEnabled)"
 if($env:SEEK){ "SEEK asked: $(Await ($s.TryChangePlaybackPositionAsync(900000000)) ([bool]))" } } }catch{"NO SESSIONS $_"}
[W]::K(0x5B,0);[W]::K(0x41,0);[W]::K(0x41,2);[W]::K(0x5B,2); Start-Sleep 4
$roots=@(); foreach($n in 'Windows.UI.Core.CoreWindow','ControlCenterWindow','XamlExplorerHostIslandWindow','Xaml_WindowedPopupClass','TopLevelWindowForOverflowXamlIsland'){$h=[IntPtr]::Zero; while(($h=[W]::FindWindowEx([IntPtr]::Zero,$h,$n,$null)) -ne [IntPtr]::Zero){$roots+=$h}}
foreach($h in $roots){ try{$w=$A::FromHandle($h); $all=$w.FindAll($T::Descendants,$C); if($all.Count -lt 1){continue}; "WIN [$($w.Current.Name)] $($w.Current.ClassName) $($w.Current.BoundingRectangle) n=$($all.Count)"
 foreach($e in $all){ if($e.Current.Name){"   [$($e.Current.Name)] $($e.Current.ControlType.ProgrammaticName) id=$($e.Current.AutomationId) $($e.Current.BoundingRectangle)"} } }catch{"  $_"} }
$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "SCREEN $b"
$w=[Math]::Min(420,$b.Width);$hh=[Math]::Min(720,$b.Height);$bmp=New-Object System.Drawing.Bitmap $w,$hh; $g=[System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($b.Width-$w,$b.Height-$hh,0,0,$bmp.Size); $ms=New-Object IO.MemoryStream; $bmp.Save($ms,[System.Drawing.Imaging.ImageFormat]::Png)
"PNG "+$env:SHOT+" "+[Convert]::ToBase64String($ms.ToArray())
[W]::K(0x1B,0);[W]::K(0x1B,2); Start-Sleep 1
"""
def look(name, seek=""):
    with open("exp/look.ps1", "w") as f: f.write(PS)
    print("=====", name, flush=True)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "exp/look.ps1"], capture_output=True, text=True, timeout=120, env={**os.environ, "SHOT": name, "SEEK": seek})
    print(r.stdout, r.stderr[-1500:], flush=True)

def child(add_link):
    import gi; gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk, GLib
    import pynicotine
    from pynicotine import sdmediakeys, sdstartmenu
    from pynicotine.config import config
    from pynicotine.logfacility import log
    log.add_debug = lambda text, *a: print("LOG", text, a, flush=True)
    if add_link:
        sdstartmenu.is_available = lambda: True
        config.sections["souldigger"]["start_menu_added"] = False
        t = time.perf_counter(); sdstartmenu.update()
        print("LINK ms", round((time.perf_counter() - t) * 1000), sdstartmenu.get_link_path(), "->", sdstartmenu.read_target(sdstartmenu.get_link_path()), config.sections["souldigger"]["start_menu_added"], flush=True)
        link = sdstartmenu.get_link_path(); real = sys.executable
        sdstartmenu.write_link(link, r"C:\Windows\notepad.exe"); sdstartmenu.update(); print("MOVED follows", sdstartmenu.read_target(link)); 
        os.remove(link); sdstartmenu.update(); print("DELETED stays", not os.path.exists(link))
        config.sections["souldigger"]["start_menu_added"] = False; sdstartmenu.write_link(link, r"C:\Windows\notepad.exe"); sdstartmenu.update(); print("NOT OURS kept", sdstartmenu.read_target(link))
        os.remove(link); sdstartmenu.update(); print("AGAIN", os.path.exists(link), flush=True)
    Gtk.init(); window = Gtk.Window(title="Digsikah", default_width=300, default_height=200); window.present()
    loop = GLib.MainLoop(); start = [time.monotonic() - 42]
    def begin():
        def seek(position): print("GOT SEEK", position, flush=True); start[0] = time.monotonic() - position
        keys = sdmediakeys.create_media_keys(window.get_surface().get_handle(), lambda b: print("GOT", b, flush=True), seek)
        print("KEYS", keys, "timeline", keys and bool(keys._timeline_controls), flush=True)
        import glob
        from PIL import Image; import io
        i = Image.new("RGB", (300, 300), (250, 120, 40)); b = io.BytesIO(); i.save(b, "PNG")
        keys.show_state(True, True, True); keys.show_song("Sexy Star", "AMANTRA", b.getvalue())
        n = [0]; original = keys.call
        def call(p, i, *a, **k):
            if i == keys.UPDATE_TIMELINE and p is keys._timeline_controls: n[0] += 1; print("TOLD", n[0], flush=True)
            return original(p, i, *a, **k)
        keys.call = call
        GLib.timeout_add(250, lambda: keys.show_position(time.monotonic() - start[0], 240, True) or True)
        GLib.timeout_add_seconds(75, lambda: (keys.close(), print("CLOSED", flush=True), loop.quit()))
        return False
    GLib.timeout_add(1500, begin); loop.run()

if len(sys.argv) > 1:
    child(sys.argv[1] == "link")
else:
    for name in ("plain", "link"):
        p = subprocess.Popen([sys.executable, __file__, name]); time.sleep(10)
        look(name); time.sleep(2); look(name + "-seek", "1")
        print("ended", p.wait(timeout=120), flush=True); time.sleep(4)
