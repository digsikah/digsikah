"""The real TaskbarPlayer over a GTK window, with a real pointer."""
import base64, ctypes, io, os, subprocess, sys, threading, time, traceback
from ctypes import wintypes as w
sys.path.insert(0, os.getcwd())
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("GdkWin32", "4.0")
from gi.repository import Gdk, GdkWin32, GLib, Gtk
from PIL import Image, ImageDraw, ImageGrab
from pynicotine.logfacility import log
type(log).add_debug = lambda _s, text, *a: print("LOG", text, a, flush=True)
from pynicotine.config import config
config.sections["ui"]["sd_accent"] = "turquesa"
from pynicotine.gtkgui import sdtaskbar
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
def drive():
    try:
        time.sleep(2.5); open("exp/b.ps1", "w").write(PS); out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "exp/b.ps1"], capture_output=True, text=True, timeout=25); print("BUTTON", out.stdout, out.stderr[-300:], flush=True)
        x, y = map(int, (out.stdout.split() or ["710", "744"])[:2])
        name = sys.argv[1]
        hover(x, y); shot(name + "-playing")
        for n in range(4):
            hover(x, y)
            for i in range(20): move(x, y - i * 3)
            for i in range(10): move(x + (n * 28 - 42) * i / 9, y - 57)
            time.sleep(.3); click()
        shot(name + "-clicked"); away()
        on_main(lambda: window.minimize()); hover(x, y); shot(name + "-minimized"); away(); on_main(lambda: window.present())
        on_main(lambda: window.set_visible(False)); on_main(lambda: window.present()); time.sleep(1); hover(x, y); shot(name + "-after-tray"); away()
        on_main(lambda: player.show("03", "", None, False, False, None, False)); hover(x, y); shot(name + "-no-cover"); away()
        on_main(player.hide); hover(x, y); shot(name + "-closed"); away(); on_main(player.destroy)
        print("ALL DONE", flush=True)
    except BaseException: traceback.print_exc()
    os._exit(0)
def dog(): time.sleep(100); print("TOO LONG", flush=True); os._exit(4)
threading.Thread(target=dog, daemon=True).start()
Gtk.init(); Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(os.path.join(os.getcwd(), "pynicotine", "gtkgui", "icons"))
window = Gtk.Window(title="Digsikah", default_width=500, default_height=260); window.present()
i = Image.new("RGB", (600, 600), (242, 120, 36)); d = ImageDraw.Draw(i); d.ellipse((90, 60, 510, 480), fill=(20, 20, 24)); d.ellipse((240, 210, 360, 330), fill=(242, 120, 36)); d.rectangle((0, 520, 600, 600), fill=(250, 230, 200))
b = io.BytesIO(); i.save(b, "PNG"); texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(b.getvalue()))
state = {"playing": True, "heart": False}
def show(): player.show("Sexy Star", "AMANTRA", texture, state["playing"], True, state["heart"], False)
def on_button(n):
    print("CLICKED", sdtaskbar.BUTTONS.index(n), flush=True)
    if n == sdtaskbar.TOGGLE: state["playing"] = not state["playing"]
    if n == sdtaskbar.HEART: state["heart"] = not state["heart"]
    GLib.idle_add(lambda: show() and False)
original = sdtaskbar.TaskbarPlayer._send_picture
def send(self, width, height): t = time.perf_counter(); original(self, width, height); print("PICTURE", width, height, "ms", round((time.perf_counter() - t) * 1000), flush=True)
sdtaskbar.TaskbarPlayer._send_picture = send
def begin():
    global player
    player = sdtaskbar.create_taskbar_player(window, on_button); t = time.perf_counter(); show(); print("SHOW ms", round((time.perf_counter() - t) * 1000), "buttons", player._has_buttons, flush=True)
    threading.Thread(target=drive, daemon=True).start(); return False
GLib.timeout_add(1500, begin); GLib.MainLoop().run()
