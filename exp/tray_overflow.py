"""Which menus of a tray icon keep the hidden icons of Windows 11 open while the pointer is on the menu."""
import ctypes, subprocess, sys, time
from ctypes import wintypes as w, byref, sizeof
u, s, k, d = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32"), ctypes.WinDLL("dwmapi")
LR = ctypes.c_ssize_t
PROC = ctypes.WINFUNCTYPE(LR, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
u.DefWindowProcW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM); u.DefWindowProcW.restype = LR
u.CreateWindowExW.argtypes = (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int]*4, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
u.CreateWindowExW.restype = u.FindWindowW.restype = u.GetForegroundWindow.restype = u.LoadIconW.restype = u.CreatePopupMenu.restype = u.SetCapture.restype = ctypes.c_void_p
u.LoadIconW.argtypes = (w.HINSTANCE, ctypes.c_void_p)
u.FindWindowW.argtypes = (w.LPCWSTR, w.LPCWSTR)
for f in ("SetForegroundWindow", "IsWindowVisible", "SetCapture"): getattr(u, f).argtypes = (w.HWND,)
u.GetClassNameW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
u.ShowWindow.argtypes = (w.HWND, ctypes.c_int); u.GetWindowRect.argtypes = (w.HWND, ctypes.POINTER(w.RECT))
u.SetWindowPos.argtypes = (w.HWND, w.HWND, *[ctypes.c_int]*4, w.UINT)
u.AppendMenuW.argtypes = (w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR)
u.TrackPopupMenu.argtypes = (w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID)
u.SetWindowLongPtrW.argtypes = (w.HWND, ctypes.c_int, ctypes.c_ssize_t)
u.SetTimer.argtypes = (w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID)
d.DwmGetWindowAttribute.argtypes = (w.HWND, w.DWORD, w.LPVOID, w.DWORD)
class WC(ctypes.Structure): _fields_ = [("style", w.UINT), ("proc", PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", w.HINSTANCE), ("icon", w.HICON), ("cur", w.HANDLE), ("bg", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]
class GUID(ctypes.Structure): _fields_ = [("d", ctypes.c_byte * 16)]
class NID(ctypes.Structure): _fields_ = [("cb", w.DWORD), ("h", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("msg", w.UINT), ("icon", w.HICON), ("tip", w.WCHAR * 128), ("st", w.DWORD), ("stm", w.DWORD), ("info", w.WCHAR * 256), ("ver", w.UINT), ("title", w.WCHAR * 64), ("inf", w.DWORD), ("guid", GUID), ("bal", w.HICON)]
class IDENT(ctypes.Structure): _fields_ = [("cb", w.DWORD), ("h", w.HWND), ("id", w.UINT), ("guid", GUID)]
VARIANT = sys.argv[1]
state = {"clicked": False}
def cls(h):
    b = ctypes.create_unicode_buffer(99); u.GetClassNameW(h, b, 99); return b.value
def overflow():
    h = u.FindWindowW("TopLevelWindowForOverflowXamlIsland", None)
    c = w.DWORD(); h and d.DwmGetWindowAttribute(h, 14, byref(c), 4)
    return h, bool(h and u.IsWindowVisible(h) and not c.value)
def log(*a): print(VARIANT, *a, flush=True)
def shot(n):
    try:
        from PIL import ImageGrab; ImageGrab.grab().save(f"{VARIANT}-{n}.png")
    except Exception as e: log("no shot", e)
def key(*v):
    for c in v: u.keybd_event(c, 0, 0, 0); time.sleep(.05)
    for c in reversed(v): u.keybd_event(c, 0, 2, 0); time.sleep(.05)
POPUP, TOPMOST, TOOL, NOACT = 0x80000000, 8, 0x80, 0x08000000
def on_click():
    p = w.POINT(); u.GetCursorPos(byref(p)); x, y = p.x, p.y - 200
    if VARIANT.startswith("native"):
        m = u.CreatePopupMenu()
        for i in range(8): u.AppendMenuW(m, 0, i + 1, "Item of the menu %d" % i)
        if "nofg" not in VARIANT: u.SetForegroundWindow(H)
        u.TrackPopupMenu(m, 0x20, p.x, p.y, 0, H, None); return
    ex = TOPMOST | TOOL | (0 if VARIANT.startswith("active") else NOACT)
    owner = overflow()[0] if "owned" in VARIANT else None
    m = state["m"] = u.CreateWindowExW(ex, "#32768" if "class" in VARIANT else "exp", "menu", POPUP, x, y, 180, 200, owner, None, None, None)
    if "hiddenfg" in VARIANT: u.SetForegroundWindow(H)
    u.ShowWindow(m, 5 if VARIANT.startswith("active") else 4)
    if VARIANT.startswith("active"): u.SetForegroundWindow(m)
    if "event" in VARIANT:
        t = m if "self" in VARIANT else H
        u.NotifyWinEvent.argtypes = (w.DWORD, w.HWND, w.LONG, w.LONG)
        u.NotifyWinEvent(4, t, -1, 0); u.NotifyWinEvent(6, m, -4, 0)
    if "later" in VARIANT:
        def go(): time.sleep(.3); u.PostMessageW(H, 0x8002, 0, 0)
        threading.Thread(target=go).start()
    if "capture" in VARIANT: u.SetCapture(m)
@PROC
def proc(h, m, wp, lp):
    if m == 0x8001 and (lp & 0xffff) == 0x205: state["clicked"] = True; on_click(); return 0
    if m == 0x8002: log("later", bool(u.SetForegroundWindow(state["m"]))); return 0
    if m in (0x100, 0x104): log("KEY", hex(wp))
    return u.DefWindowProcW(h, m, wp, lp)
wc = WC(proc=proc, name="exp", bg=6); u.RegisterClassW(byref(wc))
H = u.CreateWindowExW(0, "exp", "exp", 0x80000, 0, 0, 10, 10, None, None, None, None)
nid = NID(cb=sizeof(NID), h=H, id=7, flags=7, msg=0x8001, icon=u.LoadIconW(None, 32512), tip="exp")
log("icon", bool(s.Shell_NotifyIconW(0, byref(nid))))
import threading
def driver():
    time.sleep(2)
    key(0x5B, 0x42); time.sleep(.7); key(0x0D); time.sleep(1.5)   # Win+B, Enter: the chevron
    log("overflow open", overflow(), "taskbar", bool(u.FindWindowW("Shell_TrayWnd", None)))
    r = w.RECT(); i = IDENT(cb=sizeof(IDENT), h=H, id=7)
    log("rect", hex(s.Shell_NotifyIconGetRect(byref(i), byref(r)) & 0xffffffff), r.left, r.top, r.right, r.bottom); shot("0")
    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    for n in range(8): u.SetCursorPos(cx - 8 + n, cy); time.sleep(.03)
    u.mouse_event(8, 0, 0, 0, 0); time.sleep(.05); u.mouse_event(16, 0, 0, 0, 0); time.sleep(1)
    log("clicked", state["clicked"], "overflow", overflow()[1], "foreground", cls(u.GetForegroundWindow())); shot("1")
    for n in range(30): u.SetCursorPos(cx + n * 2, cy - n * 5); time.sleep(.03)
    key(0x28)
    seen = []
    for n in range(16): seen.append(int(overflow()[1])); u.SetCursorPos(cx + 60 + n % 3, cy - 150 + n % 5); time.sleep(.25)
    log("RESULT overflow while on the menu", "".join(map(str, seen)), "foreground", cls(u.GetForegroundWindow())); shot("2")
    nid2 = nid; s.Shell_NotifyIconW(2, byref(nid2)); import os; os._exit(0)
threading.Thread(target=driver, daemon=True).start()
msg = w.MSG()
while u.GetMessageW(byref(msg), None, 0, 0) > 0: u.TranslateMessage(byref(msg)); u.DispatchMessageW(byref(msg))
