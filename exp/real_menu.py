"""The real program: its real tray icon, among the hidden ones, and its real menu."""
import ctypes, os, sys, threading, time
from ctypes import wintypes as w, byref, sizeof
sys.path.insert(0, os.getcwd())
def main():
    global VARIANT, u, s, d, IDENT, log, is_open, key, fg, shot, original, init, drive
    VARIANT = sys.argv[1]; sys.argv = ["digsikah"] + sys.argv[2:]
    u, s, d = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32"), ctypes.WinDLL("dwmapi")
    u.FindWindowW.restype = u.GetForegroundWindow.restype = ctypes.c_void_p
    u.FindWindowW.argtypes = (w.LPCWSTR, w.LPCWSTR); u.IsWindowVisible.argtypes = (w.HWND,)
    u.GetClassNameW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
    d.DwmGetWindowAttribute.argtypes = (w.HWND, w.DWORD, w.LPVOID, w.DWORD)
    class IDENT(ctypes.Structure): _fields_ = [("cb", w.DWORD), ("h", w.HWND), ("id", w.UINT), ("guid", ctypes.c_byte * 16)]
    def log(*a): print("REAL", VARIANT, *a, flush=True)
    def is_open():
        h = u.FindWindowW("TopLevelWindowForOverflowXamlIsland", None); c = w.DWORD()
        h and d.DwmGetWindowAttribute(h, 14, byref(c), 4)
        return bool(h and u.IsWindowVisible(h) and not c.value)
    def key(*v):
        for c in v: u.keybd_event(c, 0, 0, 0); time.sleep(.05)
        for c in reversed(v): u.keybd_event(c, 0, 2, 0); time.sleep(.05)
    def fg():
        b = ctypes.create_unicode_buffer(99); u.GetClassNameW(u.GetForegroundWindow(), b, 99); return b.value
    def shot(n):
        try:
            from PIL import ImageGrab; ImageGrab.grab().save(f"exp/real-{VARIANT}-{n}.png")
        except Exception as e: log("no shot", e)
    import gi
    gi.require_version("Gtk", "4.0")
    from pynicotine.gtkgui import mainwindow, sdtraymenu
    if VARIANT == "before": sdtraymenu.TrayMenu._tell_windows = lambda *_a, **_k: None
    original = mainwindow.MainWindow.__init__
    def init(self, *a, **k):
        original(self, *a, **k)
        threading.Thread(target=lambda: drive(self), daemon=True).start()
    mainwindow.MainWindow.__init__ = init
    def drive(win):
        try:
            time.sleep(8); app = win.application; imp = app.tray_icon.implementation
            h, r = imp._h_wnd, w.RECT(); i = IDENT(cb=sizeof(IDENT), h=h, id=0)
            menu = lambda: bool(app.sd_tray_menu and app.sd_tray_menu.window.get_visible())
            def right_click():
                for _ in range(4):
                    if not is_open(): key(0x5B, 0x42); time.sleep(.7); key(0x0D); time.sleep(1.5)
                    if is_open(): break
                res = s.Shell_NotifyIconGetRect(byref(i), byref(r))
                log("hidden icons open", is_open(), "rect", hex(res & 0xffffffff), r.left, r.top)
                cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                for n in range(8): u.SetCursorPos(cx - 8 + n, cy); time.sleep(.03)
                u.mouse_event(8, 0, 0, 0, 0); time.sleep(.05); u.mouse_event(16, 0, 0, 0, 0); time.sleep(1.5)
                return cx, cy
            cx, cy = right_click()
            log("menu", menu(), "hidden icons", is_open(), "foreground", fg())
            for n in range(30): u.SetCursorPos(cx + n * 2, cy - n * 3); time.sleep(.03)
            seen = []
            for n in range(16): seen.append(int(is_open())); u.SetCursorPos(cx + 60 + n % 3, cy - 90 + n % 5); time.sleep(.25)
            shot("on-menu"); log("RESULT", "".join(map(str, seen)), "menu", menu(), "foreground", fg())
            key(0x28); time.sleep(.2); key(0x1B); time.sleep(1)
            log("after Esc: menu", menu(), "hidden icons", is_open())
            cx, cy = right_click(); log("again: menu", menu(), "hidden icons", is_open())
            u.SetCursorPos(300, 300); time.sleep(.5); log("outside, no click: menu", menu(), "hidden icons", is_open())
            u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); time.sleep(1.5)
            shot("after"); log("click outside: menu", menu(), "hidden icons", is_open())
        except Exception as e: log("ERROR", repr(e))
        os._exit(0)
    from pynicotine import run
    run()

if __name__ == "__main__": main()
