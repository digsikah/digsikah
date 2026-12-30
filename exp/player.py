"""The real TaskbarPlayer over a GTK window, with a real pointer."""
import base64, ctypes, io, os, subprocess, sys, threading, time, traceback
from ctypes import wintypes as w
sys.path.insert(0, os.getcwd())
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("GdkWin32", "4.0")
from gi.repository import Gdk, GdkWin32, GLib, Gtk
from PIL import Image, ImageDraw, ImageGrab
from pynicotine.logfacility import log
type(log).add_debug = lambda _s, text, *a, **k: ("askbar" in str(text) or "layer" in str(text)) and print("LOG", text, a, flush=True)
import winreg
u = ctypes.WinDLL("user32"); u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
if "dark" in sys.argv:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0, winreg.KEY_SET_VALUE) as k:
        for n in ("SystemUsesLightTheme", "AppsUseLightTheme"): winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, 0)
    u.SendMessageTimeoutW(w.HWND(0xffff), 0x1A, 0, w.LPCWSTR("ImmersiveColorSet"), 2, 3000, None); time.sleep(2)
def shot(n):
    b = io.BytesIO(); i = ImageGrab.grab(); i.crop((400, i.height - 330, 1000, i.height)).save(b, "PNG"); print("PNG", n, base64.b64encode(b.getvalue()).decode(), flush=True)
def move(x, y):
    u.mouse_event(0x8001, int(x * 65536 / u.GetSystemMetrics(0)) + 30, int(y * 65536 / u.GetSystemMetrics(1)) + 30, 0, 0); time.sleep(.03)
def click(): u.mouse_event(2, 0, 0, 0, 0); time.sleep(.05); u.mouse_event(4, 0, 0, 0, 0); time.sleep(.7)
PS = "Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes;$A=[System.Windows.Automation.AutomationElement];$b=$A::RootElement.FindFirst('Children',(New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty,'Shell_TrayWnd')));foreach($e in $b.FindAll('Descendants',[System.Windows.Automation.Condition]::TrueCondition)){if($e.Current.Name -match '^Digsikah'){$r=$e.Current.BoundingRectangle;\"$([int]($r.X+$r.Width/2)) $([int]($r.Y+$r.Height/2))\";break}}"
def on_main(f):
    done = threading.Event()
    def run():
        try: f()
        except BaseException: traceback.print_exc()
        done.set()
    GLib.idle_add(run); done.wait(10); time.sleep(.6)
def away(): [move(200, 300 + i) for i in range(5)]; time.sleep(1.2)
def hover(x, y):
    for i in range(20): move(x - 40 + i * 2, y - 40 + i * 2)
    for i in range(10): move(x + i % 3, y); time.sleep(.1)
    time.sleep(1.2)

import tempfile, wave
D = tempfile.mkdtemp(); S = [os.path.join(D, n) for n in ("Sexy Star.wav", "Second One.wav")]
for p in S:
    with wave.open(p, "wb") as f: f.setparams((1, 2, 8000, 0, "NONE", None)); f.writeframes(bytes(16000 * 60))
i = Image.new("RGB", (600, 600), (242, 120, 36)); ImageDraw.Draw(i).ellipse((90, 60, 510, 480), fill=(20, 20, 24)); i.save(os.path.join(D, "cover.jpg"))
open(os.path.join(D, "config"), "w").write("[server]\nlogin = 'taskbartest'\npassw = 'x'\nauto_connect_startup = False\n[ui]\nwidth = 900\nheight = 600\nlanguage = 'en'\n[souldigger]\nwhats_new_enabled = False\nwindow_size_set = True\n")
def drive(window):
    try:
        time.sleep(4); p = window.sd_player
        original = p.on_taskbar_button
        def pressed(b): print("CLICKED", b - 0x5D01, flush=True); return original(b)
        p.on_taskbar_button = pressed
        on_main(lambda: window.widget.maximize()); on_main(lambda: p.play_file(S[0], S)); time.sleep(2)
        t = p.taskbar; print("TASKBAR", t, t and (t.is_open, t.has_buttons, t.song[:2], t.song[2]), "state", t and t.state, flush=True)
        x, y = 710, 744
        for name in ("maximized", "minimized", "normal"):
            if name == "minimized": on_main(lambda: window.widget.minimize())
            if name == "normal": on_main(lambda: window.widget.present()); on_main(lambda: window.widget.unmaximize())
            hover(x, y); shot("whole-" + name)
            if name == "maximized":
                for n in (1, 2, 0):
                    hover(x, y)
                    for i in range(20): move(x, y - i * 3)
                    for i in range(10): move(x + (n * 28 - 42) * i / 9, y - 57)
                    time.sleep(.3); click()
                print("SONG", p.file_path, flush=True)
            away()
        on_main(p.close); hover(x, y); shot("whole-closed"); print("ALL DONE", flush=True)
    except BaseException: traceback.print_exc()
    os._exit(0)
def dog(): time.sleep(100); print("TOO LONG", flush=True); os._exit(4)
threading.Thread(target=dog, daemon=True).start()
from pynicotine.gtkgui import mainwindow
begin = mainwindow.MainWindow.__init__
def init(self, *a, **k): begin(self, *a, **k); threading.Thread(target=drive, args=(self,), daemon=True).start()
mainwindow.MainWindow.__init__ = init
sys.argv = ["digsikah", "--config=" + os.path.join(D, "config"), "--user-data=" + D, "--ci-mode"]
from pynicotine import run
run()
