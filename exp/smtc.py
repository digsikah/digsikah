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

def safe(function):
    def run():
        try: return function()
        except BaseException:
            import traceback; traceback.print_exc(); os._exit(3)
    return run
def child(add_link):
    import gi; gi.require_version("Gtk", "4.0"); gi.require_version("GdkWin32", "4.0"); from gi.repository import GdkWin32
    from gi.repository import Gtk, GLib
    import pynicotine
    from pynicotine import sdmediakeys, sdstartmenu
    from pynicotine.config import config
    from pynicotine.logfacility import log
    type(log).add_debug = lambda _s, text, *a: print("LOG", text, a, flush=True)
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
        GLib.timeout_add_seconds(50, lambda: (keys.close(), print("CLOSED", flush=True), loop.quit()))
        return False
    GLib.timeout_add(1500, safe(begin)); loop.run()

THUMB_PS = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
$A=[System.Windows.Automation.AutomationElement]; $T=[System.Windows.Automation.TreeScope]; $C=[System.Windows.Automation.Condition]::TrueCondition
Add-Type 'using System;using System.Runtime.InteropServices;public class M{[DllImport("user32.dll")]public static extern bool SetCursorPos(int x,int y);[DllImport("user32.dll")]public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);}'
function Shot($n){$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds;$bmp=New-Object System.Drawing.Bitmap $b.Width,420; $g=[System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen(0,$b.Height-420,0,0,$bmp.Size); $ms=New-Object IO.MemoryStream; $bmp.Save($ms,[System.Drawing.Imaging.ImageFormat]::Png); "PNG $n "+[Convert]::ToBase64String($ms.ToArray())}
$bar=$A::RootElement.FindFirst($T::Children,(New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty,'Shell_TrayWnd')))
$b=$null; foreach($e in $bar.FindAll($T::Descendants,$C)){ if($e.Current.Name -match '^(Python|Digsikah)'){ "BUTTON [$($e.Current.Name)] $($e.Current.ClassName) $($e.Current.BoundingRectangle)"; if(-not $b){$b=$e} } }
if($b){$r=$b.Current.BoundingRectangle;$x=[int]($r.X+$r.Width/2);$y=[int]($r.Y+$r.Height/2); foreach($i in 8,4,2,0){[M]::SetCursorPos($x-$i,$y);Start-Sleep -m 80}; Start-Sleep 3; Shot "thumb"
 foreach($i in 0..20){[M]::SetCursorPos($x-12,$y-$i*4);Start-Sleep -m 15}; Start-Sleep 2; Shot "thumb-over"
 $h=$A::FromPoint((New-Object System.Windows.Point ($x-12),($y-80))); "UNDER [$($h.Current.Name)] $($h.Current.ClassName) $($h.Current.BoundingRectangle)" }
"""
def thumb():
    import ctypes, io
    from ctypes import wintypes as w
    import gi; gi.require_version("Gtk", "4.0"); gi.require_version("GdkWin32", "4.0"); from gi.repository import GdkWin32
    from gi.repository import Gtk, GLib
    from PIL import Image, ImageDraw
    from pynicotine.sdjumplist import Com, ICONS_PATH
    Gtk.init(); window = Gtk.Window(title="Digsikah", default_width=500, default_height=300); window.present(); loop = GLib.MainLoop()
    u, g, d, c = (ctypes.WinDLL(n) for n in ("user32", "gdi32", "dwmapi", "comctl32"))
    P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM, ctypes.c_size_t, ctypes.c_size_t)
    c.DefSubclassProc.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM); c.DefSubclassProc.restype = ctypes.c_ssize_t
    c.SetWindowSubclass.argtypes = (w.HWND, P, ctypes.c_size_t, ctypes.c_size_t)
    class BI(ctypes.Structure): _fields_ = [("s", w.DWORD), ("w", w.LONG), ("h", w.LONG), ("p", w.WORD), ("b", w.WORD), ("c", w.DWORD), ("i", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("u", w.DWORD), ("m", w.DWORD)]
    g.CreateDIBSection.argtypes = (w.HDC, ctypes.c_void_p, w.UINT, ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD); g.CreateDIBSection.restype = w.HANDLE
    d.DwmSetIconicThumbnail.argtypes = (w.HWND, w.HANDLE, w.DWORD); g.DeleteObject.argtypes = (w.HANDLE,)
    def bitmap(width, height):
        i = Image.new("RGBA", (width, height), (27, 34, 39, 255)); r = ImageDraw.Draw(i); r.rectangle((0, 0, height - 1, height - 1), fill=(250, 120, 40, 255)); r.rectangle((0, 0, width - 1, height - 1), outline=(255, 0, 0, 255)); r.text((height + 10, 20), "Sexy Star\nAMANTRA", fill="white")
        bits = ctypes.c_void_p(); info = BI(40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        h = g.CreateDIBSection(None, ctypes.byref(info), 0, ctypes.byref(bits), None, 0); data = i.tobytes("raw", "BGRA"); ctypes.memmove(bits, data, len(data)); return h
    def proc(h, m, wp, lp, _i, _r):
        if m == 0x323:
            size = (lp >> 16) & 0xffff, lp & 0xffff; b = bitmap(*size); print("ASKED", size, "gives", hex(d.DwmSetIconicThumbnail(h, b, 0) & 0xffffffff), flush=True); g.DeleteObject(b); return 0
        if m == 0x326: print("ASKED live preview", flush=True)
        if m == 0x111: print("COMMAND", hex(wp), flush=True)
        return c.DefSubclassProc(h, m, wp, lp)
    keep = P(proc)
    def begin():
        h = window.get_surface().get_handle(); print("SUBCLASS", c.SetWindowSubclass(h, keep, 7, 0))
        for a in (7, 10): d.DwmSetWindowAttribute(w.HWND(h), a, ctypes.byref(ctypes.c_int(1)), 4)
        class B(ctypes.Structure): _fields_ = [("mask", w.DWORD), ("id", w.UINT), ("bmp", w.UINT), ("icon", w.HANDLE), ("tip", w.WCHAR * 260), ("flags", w.DWORD)]
        u.LoadImageW.restype = w.HANDLE; u.LoadImageW.argtypes = (w.HANDLE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
        icon = u.LoadImageW(None, os.path.join(ICONS_PATH, "quit-white.ico").replace("/", chr(92)), 1, 16, 16, 0x10)
        com = Com(); t = com.create("56fdf344-fd6d-11d0-958a-006097c9a090", "ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"); com.call(t, 3)
        bs = (B * 4)(*(B(2 | 4 | 8, n + 1, 0, icon, "Button %d" % n, 0) for n in range(4)))
        com.call(t, 15, h, 4, bs, argtypes=(w.HWND, w.UINT, ctypes.c_void_p)); print("BUTTONS ok", flush=True)
        return False
    GLib.timeout_add(1500, safe(begin)); GLib.timeout_add_seconds(28, loop.quit); loop.run()

if len(sys.argv) > 1 and sys.argv[1] == "thumb":
    thumb()
elif len(sys.argv) > 1:
    child(sys.argv[1] == "link")
else:
    for name in ("plain", "link"):
        p = subprocess.Popen([sys.executable, __file__, name]); time.sleep(7)
        look(name); time.sleep(2); look(name + "-seek", "1")
        p.kill(); print("ended", flush=True); time.sleep(3)
    p = subprocess.Popen([sys.executable, __file__, "thumb"]); time.sleep(5)
    with open("exp/thumb.ps1", "w") as f: f.write(THUMB_PS)
    print("===== thumb", flush=True)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "exp/thumb.ps1"], capture_output=True, text=True, timeout=60); print(r.stdout, r.stderr[-1500:], flush=True); p.kill()
