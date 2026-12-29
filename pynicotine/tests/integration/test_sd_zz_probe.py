import base64, ctypes, sys, time
from ctypes import wintypes
from unittest import TestCase, skipUnless
from pynicotine.tests.integration import test_sd_cover_flight as T
from pynicotine.gtkgui.widgets import sdcoverflight as F


def shot():
    from gi.repository import GdkPixbuf, GLib
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"); P = ctypes.c_void_p; n = ctypes.c_int
    u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateDIBSection.restype = g.SelectObject.restype = P
    u.GetDC.argtypes = g.CreateCompatibleDC.argtypes = (P,); g.SelectObject.argtypes = (P, P)
    g.CreateDIBSection.argtypes = (P, P, wintypes.UINT, P, P, wintypes.DWORD)
    g.BitBlt.argtypes = (P, n, n, n, n, P, n, n, wintypes.DWORD)
    s = u.GetDC(None); c = g.CreateCompatibleDC(s); a = P()
    b = g.CreateDIBSection(c, (wintypes.DWORD * 13)(40, 1024, -768 & 0xffffffff, 1 | 32 << 16), 0, ctypes.byref(a), None, 0)
    g.SelectObject(c, b); r = g.BitBlt(c, 0, 0, 1024, 768, s, 0, 0, 0x40CC0020)
    d = ctypes.string_at(a, 1024 * 768 * 4)
    q = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(d), 0, True, 8, 1024, 768, 4096).add_alpha(False, 0, 0, 0)
    rgb = bytearray(d); rgb[3::4] = b"\xff" * (1024 * 768)
    q = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgb)), 0, True, 8, 1024, 768, 4096).scale_simple(256, 192, 2)
    ok, buf = q.save_to_bufferv("png", [], [])
    return r, base64.b64encode(buf).decode()


@skipUnless(sys.platform == "win32", "")
class Probe(TestCase):
    def test_probe(self):
        u = ctypes.WinDLL("user32"); P = ctypes.c_void_p; u.CreateWindowExW.restype = P
        print("\nPROBE escriptori", *shot(), flush=True)
        h = u.CreateWindowExW(0x8 | 0x80 | 0x08000000, "Button", "CONTROL", 0x90000000, 300, 300, 200, 100, None, None, None, None)
        m = wintypes.MSG()
        for _ in range(20):
            while u.PeekMessageW(ctypes.byref(m), None, 0, 0, 1):
                u.DispatchMessageW(ctypes.byref(m))
            time.sleep(.01)
        print("PROBE control", *shot(), flush=True)
        real = F._call
        for name, skip in (("tot", ()), ("sense retall", (13,)), ("sense retall ni escala", (13, 7)), ("nomes contingut", (13, 7, 3, 5))):
            def call(unknown, index, *args, has_result=True):
                if index in skip and len(args) == 1 and isinstance(args[0], P):
                    return 0
                return real(unknown, index, *args, has_result=has_result)
            F._call = call
            try:
                F._compositor.open()
                with F.FlyingWindow(T.BAR, T.WINDOW) as w:
                    F._compositor.fly(w, F.get_square_picture(T.create_texture(400, 400)), T.BAR, T.WINDOW, 0.5)
                    time.sleep(.8)
                    print("PROBE", name, *shot(), flush=True)
            except Exception as e:
                print("PROBE", name, repr(e), flush=True)
        F._call = real
        # D3D: es pinta la textura?
        u.DestroyWindow.argtypes = (P,); u.DestroyWindow(h)
