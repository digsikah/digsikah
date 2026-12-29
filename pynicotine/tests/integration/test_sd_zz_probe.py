import ctypes, sys, time
from ctypes import wintypes
from unittest import TestCase, skipUnless
from pynicotine.tests.integration import test_sd_cover_flight as T
from pynicotine.gtkgui.widgets import sdcoverflight as F


@skipUnless(sys.platform == "win32", "")
class Probe(TestCase):
    def test_probe(self):
        u = ctypes.WinDLL("user32"); d = ctypes.WinDLL("dwmapi"); g = ctypes.WinDLL("gdi32"); P = ctypes.c_void_p
        b = wintypes.BOOL(); d.DwmIsCompositionEnabled(ctypes.byref(b))
        print("\nPROBE dwm", b.value, "screen", u.GetSystemMetrics(0), u.GetSystemMetrics(1), flush=True)
        # control
        u.CreateWindowExW.restype = P
        g.CreateSolidBrush.restype = P
        old = F.FlyingWindow.__enter__
        for name, ex in (("layered", None), ("nolayered", 0x00200000 | 0x20 | 0x8 | 0x08000000 | 0x80), ("noredir-off", 0x80000 | 0x20 | 0x8 | 0x08000000 | 0x80), ("plain", 0x8 | 0x80 | 0x08000000)):
            def enter(s, ex=ex):
                old(s)
                if ex is not None:
                    s.user32.DestroyWindow(s.handle)
                    s.handle = s.user32.CreateWindowExW(ex, "Static", "", 0x80000000, s.left, s.top, s.width, s.height, None, None, None, None)
                    if ex & 0x80000:
                        s.user32.SetLayeredWindowAttributes(s.handle, 0, 255, 2)
                return s
            F.FlyingWindow.__enter__ = enter
            try:
                F._compositor.open()
                with F.FlyingWindow(T.BAR, T.WINDOW) as w:
                    F._compositor.fly(w, F.get_square_picture(T.create_texture(400, 400)), T.BAR, T.WINDOW, 0.5)
                    out = []
                    t = time.perf_counter()
                    while time.perf_counter() - t < 0.8:
                        out.append((round((time.perf_counter() - t) * 1000), T.find_cover()))
                    print("PROBE", name, out[::max(1, len(out) // 12)], flush=True)
                    # PrintWindow, full content
                    dc = g.CreateCompatibleDC; dc.restype = P
                    c = dc(None); hdr = (wintypes.DWORD * 13)(40, w.width, -w.height & 0xffffffff, 1 | 32 << 16); a = P()
                    g.CreateDIBSection.restype = P; g.CreateDIBSection.argtypes = (P, P, wintypes.UINT, P, P, wintypes.DWORD)
                    bm = g.CreateDIBSection(c, hdr, 0, ctypes.byref(a), None, 0); g.SelectObject.argtypes = (P, P); g.SelectObject(c, bm)
                    u.PrintWindow.argtypes = (P, P, wintypes.UINT); r = u.PrintWindow(w.handle, c, 2)
                    px = ctypes.string_at(a, w.width * w.height * 4)
                    print("PROBE", name, "printwindow", r, "red", px.count(b"\x00\x00\xff"), flush=True)
            except Exception as e:
                print("PROBE", name, repr(e), flush=True)
        F.FlyingWindow.__enter__ = old
