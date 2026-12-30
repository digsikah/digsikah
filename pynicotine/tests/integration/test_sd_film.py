# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Temporary: films the screen while results arrive."""

import base64
import os
import subprocess
import sys
import tempfile
import time
import unittest


def record(folder):
    """Every different picture of the screen, half as large, with its time."""

    import ctypes
    from ctypes import wintypes
    user32, gdi32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("dwmapi")
    p, n = ctypes.c_void_p, ctypes.c_int
    user32.SetProcessDPIAware()
    user32.GetDC.restype = gdi32.CreateCompatibleDC.restype = gdi32.CreateDIBSection.restype = p
    user32.GetDC.argtypes = gdi32.CreateCompatibleDC.argtypes = (p,)
    gdi32.SelectObject.argtypes = (p, p)
    gdi32.CreateDIBSection.argtypes = (p, p, wintypes.UINT, p, p, wintypes.DWORD)
    gdi32.StretchBlt.argtypes = (p, n, n, n, n, p, n, n, n, n, wintypes.DWORD)
    width, height = 1024, 768
    header = (wintypes.DWORD * 13)(40, width, -height & 0xffffffff, 1 | 32 << 16)
    address, screen = p(), user32.GetDC(None)
    context = gdi32.CreateCompatibleDC(screen)
    gdi32.SelectObject(context, gdi32.CreateDIBSection(context, header, 0, ctypes.byref(address), None, 0))
    gdi32.SetStretchBltMode(p(context), 3)
    frames, all_times = [], []
    import zlib
    last = None

    while not os.path.exists(os.path.join(folder, "end")):
        dwmapi.DwmFlush()
        moment = time.perf_counter()
        gdi32.StretchBlt(context, 0, 0, width, height, screen, 0, 0, 1024, 768, 0x40CC0020)
        pixels = ctypes.string_at(address, width * height * 4)
        all_times.append(moment)

        if not frames or last != pixels:
            frames.append((moment, zlib.compress(pixels, 1)))
            last = pixels

    from gi.repository import GdkPixbuf, GLib
    events = [line.split(" ", 1) for line in open(os.path.join(folder, "events"), encoding="utf-8")]
    events = [(float(moment), name.strip()) for moment, name in events]

    for moment, name in events:
        print("PROBE event", round(moment * 1000), name)

    for click, name in events:
        if not name.startswith("click"):
            continue

        taken = [round((moment - click) * 1000) for moment in all_times if -0.05 < moment - click < 2.6]
        print("PROBE taken", name[6:], taken)

        for moment, pixels in frames:
            if -0.05 < moment - click < 2.6:
                pixels = zlib.decompress(pixels)
                data = bytearray(pixels)
                data[0::4], data[2::4], data[3::4] = pixels[2::4], pixels[0::4], b"\xff" * (len(data) // 4)
                picture = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8, width, height, width * 4)
                picture = picture.composite_color_simple(width, height, 0, 255, 8, 0, 0)
                _ok, jpeg = picture.save_to_bufferv("jpeg", ["quality"], ["70"])
                print("PROBE frame", name[6:], round((moment - click) * 1000), base64.b64encode(jpeg).decode())


def get_messages(token, term):
    import random
    from types import SimpleNamespace
    from pynicotine.slskmessages import FileAttributes, SharedFile
    r = random.Random(7)
    out = []
    for i in range(300):
        album, n, lossless = r.randrange(60), r.choice([1, 1, 1, 2, 3, 8, 12, 14]), r.random() < .5
        if n >= 8:
            album = int(r.paretovariate(1)) % 12
            n = 8 + album % 7
        ext = "flac" if lossless else "mp3"
        out.append((min(12, r.lognormvariate(0, .8) * 1.2 + .15), SimpleNamespace(
            username=f"usuari{i}", token=token, slot_available=i % 3 != 2, upload_speed=900000 - i * 100,
            num_queued_uploads=i % 50, private_files=[], addr=SimpleNamespace(ip="1.2.3.4"), unknown=None,
            public_files=[SharedFile(1, f"@@m\\{term}\\Album {album}\\{k + 1:02d} - {term} song {k}.{ext}", 9000000 + k, None,
                          FileAttributes(bitrate=None if lossless else 320, length=200 + k,
                                         sample_rate=44100 if lossless else None, bit_depth=16 if lossless else None))
                          for k in range(n)])))
    return sorted(out, key=lambda item: item[0])


def steps(window, folder, log_event):

    from pynicotine import slskmessages as m
    from pynicotine.core import core
    from pynicotine.events import events
    events.emit("server-login", m.Login(
        username="prova", password="", major_version=0, minor_version=0, success=True,
        local_address=m.Address("1.2.3.4", 2234), server_address=m.Address("server.slsknet.org", 2242)))
    tag = "old" if os.environ.get("SD_OLD") else "new"
    state = {"page": None, "start": 0}
    rows = []

    def after(*_args):
        page = state["page"]
        if page is None or not page.num_results_visible:
            return
        view, height, places = page.tree_view, page.tree_view.widget.get_height(), []
        for row in list(view.iterators.values()):
            for cell in row.cells:
                if cell.widget is not None and cell.widget.get_mapped():
                    ok, bounds = cell.widget.compute_bounds(view.widget)
                    if ok and -5 < bounds.get_y() < height:
                        places.append(round(bounds.get_y()))
                    break
        rows.append((round((time.perf_counter() - state["start"]) * 1000), len(places), min(places, default=None),
                     view.view_model.get_n_items()))

    window.change_main_page(window.search_page)
    yield 1000
    window.widget.get_frame_clock().connect("after-paint", after)

    for term in ("chinese man", "tuesday burak", "papa gumbo"):
        rows.clear()
        log_event("click " + tag + "-" + term.split()[0])
        state["start"] = time.perf_counter()
        core.search.do_search(term, "global")
        state["page"] = window.search.pages[core.search._token]
        messages = get_messages(core.search._token, term)
        while time.perf_counter() - state["start"] < 4:
            while messages and messages[0][0] < time.perf_counter() - state["start"]:
                events.emit_main_thread("file-search-response", messages.pop(0)[1])
            yield 20
        print("PROBE rows", tag, term, rows, flush=True)


def drive(folder):

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from pynicotine.gtkgui import mainwindow
    original = mainwindow.MainWindow.__init__

    if os.environ.get("SD_OLD"):
        from pynicotine.gtkgui.widgets.columnview import ColumnTreeView

        def stay(self):
            self._stay_at_top_idle_id = None
            return False

        ColumnTreeView._stay_at_top = stay

    def log_event(name):
        with open(os.path.join(folder, "events"), "a", encoding="utf-8") as handle:
            handle.write(f"{time.perf_counter()} {name}\n")

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        generator = steps(self, folder, log_event)

        def go():
            try:
                GLib.timeout_add(next(generator), go)
            except StopIteration:
                os._exit(0)
            except Exception:
                import traceback
                traceback.print_exc()
                sys.stderr.flush()
                os._exit(1)

            return False

        GLib.timeout_add(3000, go)

    mainwindow.MainWindow.__init__ = init
    from pynicotine import run
    sys.argv = [sys.argv[0], "--config=" + os.path.join(folder, "config"), "--user-data=" + folder]
    run()


def prepare(folder):

    with open(os.path.join(folder, "config"), "w", encoding="utf-8") as handle:
        handle.write("[server]\nlogin = 'provaw'\npassw = 'x'\nauto_connect_startup = False\n[ui]\nwidth = 1000\n"
                     "height = 690\ndark_mode = True\nsd_mica = True\n[souldigger]\nwhats_new_enabled = False\n"
                     "window_size_set = True\n")


@unittest.skipUnless(sys.platform == "win32", "Only on Windows")
class ProbeTest(unittest.TestCase):

    def test_film(self):

        import ctypes
        user32 = ctypes.WinDLL("user32")
        user32.SystemParametersInfoW.argtypes = (ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint)
        print("PROBE animations", user32.SystemParametersInfoW(0x103F, 0, 1, 3),  # UI effects
              user32.SystemParametersInfoW(0x1043, 0, 1, 3),  # those of the controls
              user32.SystemParametersInfoW(0x49, 8, (ctypes.c_uint * 2)(8, 1), 3))  # those of the windows
        folder = tempfile.mkdtemp()
        prepare(folder)
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": os.getcwd()}
        recorder = subprocess.Popen([sys.executable, __file__, "record", folder], env=environment)
        time.sleep(1)

        for old in ("1", ""):
            try:
                subprocess.run([sys.executable, __file__, "drive", folder], env={**environment, "SD_OLD": old},
                               timeout=70, check=False)
            except subprocess.TimeoutExpired:
                print("PROBE timeout")

        with open(os.path.join(folder, "end"), "w", encoding="utf-8"):
            pass

        recorder.wait(60)


if __name__ == "__main__":
    {"record": record, "drive": drive}[sys.argv[1]](sys.argv[2])
