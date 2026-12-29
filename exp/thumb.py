"""A window with its own picture and buttons in the taskbar preview, and what Windows does with them."""
import base64, ctypes, io, os, sys, time, threading
from ctypes import wintypes as w
from PIL import Image, ImageGrab, ImageDraw
sys.path.insert(0, os.getcwd())
from pynicotine.sdjumplist import Com, ICONS_PATH
u, g, d, k = (ctypes.WinDLL(n) for n in ("user32", "gdi32", "dwmapi", "kernel32"))
u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
SQUARE = sys.argv[1] == "square"
P = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
u.DefWindowProcW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM); u.DefWindowProcW.restype = ctypes.c_ssize_t
u.CreateWindowExW.argtypes = (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int]*4, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID); u.CreateWindowExW.restype = w.HWND
u.LoadImageW.restype = w.HANDLE; u.LoadImageW.argtypes = (w.HANDLE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT)
u.SendMessageW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
class WC(ctypes.Structure): _fields_ = [("style", w.UINT), ("proc", P), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", w.HINSTANCE), ("icon", w.HICON), ("cur", w.HANDLE), ("bg", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]
class BI(ctypes.Structure): _fields_ = [("s", w.DWORD), ("w", w.LONG), ("h", w.LONG), ("p", w.WORD), ("b", w.WORD), ("c", w.DWORD), ("i", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("u", w.DWORD), ("m", w.DWORD)]
class B(ctypes.Structure): _fields_ = [("mask", w.DWORD), ("id", w.UINT), ("bmp", w.UINT), ("icon", w.HANDLE), ("tip", w.WCHAR * 260), ("flags", w.DWORD)]
g.CreateDIBSection.argtypes = (w.HDC, ctypes.c_void_p, w.UINT, ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD); g.CreateDIBSection.restype = w.HANDLE
g.DeleteObject.argtypes = (w.HANDLE,); d.DwmSetIconicThumbnail.argtypes = (w.HWND, w.HANDLE, w.DWORD); d.DwmSetWindowAttribute.argtypes = (w.HWND, w.DWORD, w.LPVOID, w.DWORD)
def bitmap(width, height):
    i = Image.new("RGBA", (width, height), (27, 34, 39, 255)); r = ImageDraw.Draw(i)
    r.rectangle((0, 0, height - 1, height - 1), fill=(250, 120, 40, 255)); r.rectangle((0, 0, width - 1, height - 1), outline=(255, 0, 0, 255))
    bits = ctypes.c_void_p(); info = BI(40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    h = g.CreateDIBSection(None, ctypes.byref(info), 0, ctypes.byref(bits), None, 0); data = i.tobytes("raw", "BGRA"); ctypes.memmove(bits, data, len(data)); return h
created = u.RegisterWindowMessageW("TaskbarButtonCreated"); keep = []
def add_buttons(h):
    if keep: return
    com = Com(); t = com.create("56fdf344-fd6d-11d0-958a-006097c9a090", "ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"); com.call(t, 3); keep.append(com)
    bs = (B * 4)(*(B(2 | 4 | 8, n + 1, 0, small, "Button %d" % n, 0) for n in range(4))); com.call(t, 15, h, 4, bs, argtypes=(w.HWND, w.UINT, ctypes.c_void_p)); print("BUTTONS ok", flush=True)
@P
def proc(h, m, wp, lp):
    if m == created: add_buttons(h)
    if m == 0x323:
        width, height = (lp >> 16) & 0xffff, lp & 0xffff; size = (min(width, height),) * 2 if SQUARE else (width, height)
        b = bitmap(*size); print("ASKED", (width, height), "given", size, hex(d.DwmSetIconicThumbnail(h, b, 0) & 0xffffffff), flush=True); g.DeleteObject(b); return 0
    if m == 0x326: print("ASKED live preview", flush=True)
    if m == 0x111: print("COMMAND", hex(wp), flush=True)
    return u.DefWindowProcW(h, m, wp, lp)
ico = os.path.join(ICONS_PATH, "quit-black.ico").replace("/", "\\")
logo = u.LoadImageW(None, os.path.abspath(r"build-aux\windows\digsikah.ico"), 1, 32, 32, 0x10); small = u.LoadImageW(None, ico, 1, 16, 16, 0x10)
wc = WC(proc=proc, name="exp", icon=logo, bg=6); u.RegisterClassW(ctypes.byref(wc))
h = u.CreateWindowExW(0, "exp", "Digsikah", 0x10CF0000, 100, 60, 500, 260, None, None, None, None); u.ShowWindow(h, 5)
one = w.BOOL(1)
for a in (7, 10): print("attribute", hex(d.DwmSetWindowAttribute(h, a, ctypes.byref(one), 4) & 0xffffffff))
def shot(n):
    b = io.BytesIO(); i = ImageGrab.grab(); i.crop((0, i.height - 420, i.width, i.height)).save(b, "PNG"); print("PNG", n, base64.b64encode(b.getvalue()).decode(), flush=True)
def move(x, y):
    p = w.POINT(); u.GetCursorPos(ctypes.byref(p)); u.mouse_event(0x8001, int(x * 65536 / u.GetSystemMetrics(0)) + 30, int(y * 65536 / u.GetSystemMetrics(1)) + 30, 0, 0); time.sleep(.03)
PS = "$ErrorActionPreference='Continue';Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes;$A=[System.Windows.Automation.AutomationElement];$b=$A::RootElement.FindFirst('Children',(New-Object System.Windows.Automation.PropertyCondition($A::ClassNameProperty,'Shell_TrayWnd')));foreach($e in $b.FindAll('Descendants',[System.Windows.Automation.Condition]::TrueCondition)){if($e.Current.Name -match '^Digsikah'){$r=$e.Current.BoundingRectangle;\"$([int]($r.X+$r.Width/2)) $([int]($r.Y+$r.Height/2))\";break}}"
def dog():
    time.sleep(50); print("TOO LONG", flush=True); os._exit(4)
threading.Thread(target=dog, daemon=True).start()
def drive():
    try: drive_it()
    except BaseException:
        import traceback; traceback.print_exc(); os._exit(5)
def drive_it():
    import subprocess
    time.sleep(2); out = subprocess.run(["powershell", "-NoProfile", "-Command", PS], capture_output=True, text=True, timeout=25); print("BUTTON", out, flush=True); out = out.stdout.split()
    if not out: shot(sys.argv[1] + "-none"); out = ["710", "744"]
    x, y = map(int, out[:2])
    for i in range(30): move(x - 60 + i * 2, y - 60 + i * 2)
    for i in range(12): move(x + i % 3, y); time.sleep(.1)
    time.sleep(1.5); shot(sys.argv[1])
    for i in range(20): move(x, y - i * 3)
    for i in range(10): move(x + i % 3 - 30, y - 60); time.sleep(.1)
    time.sleep(1); shot(sys.argv[1] + "-over"); u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); time.sleep(1); os._exit(0)
m = w.MSG(); threading.Thread(target=drive, daemon=True).start()
while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0: u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
