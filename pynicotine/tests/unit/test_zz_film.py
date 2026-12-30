# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Temporary: films the screen while the player window opens and closes."""

import base64
import math
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import wave


PROBES = []


def director(folder):
    """Minimizes and brings back each window, with and without the mouse, and says what is seen and when."""

    import ctypes
    from ctypes import wintypes
    user32, gdi32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("dwmapi")
    p, n = ctypes.c_void_p, ctypes.c_int
    user32.SetProcessDPIAware()
    user32.GetDC.restype = gdi32.CreateCompatibleDC.restype = gdi32.CreateDIBSection.restype = p
    user32.GetDC.argtypes = gdi32.CreateCompatibleDC.argtypes = (p,)
    gdi32.SelectObject.argtypes = (p, p)
    gdi32.CreateDIBSection.argtypes = (p, p, wintypes.UINT, p, p, wintypes.DWORD)
    gdi32.BitBlt.argtypes = (p, n, n, n, n, p, n, n, wintypes.DWORD)
    user32.PostMessageW.argtypes = (p, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
    user32.ShowWindow.argtypes = (p, n)
    user32.SetForegroundWindow.argtypes = user32.IsIconic.argtypes = (p,)
    user32.MoveWindow.argtypes = (p, n, n, n, n, n)
    user32.GetWindowTextW.argtypes = (p, wintypes.LPWSTR, n)
    user32.IsWindowVisible.argtypes = (p,)
    width, height = 1024, 768
    header = (wintypes.DWORD * 13)(40, width, -height & 0xffffffff, 1 | 32 << 16)
    address, screen = p(), user32.GetDC(None)
    context = gdi32.CreateCompatibleDC(screen)
    gdi32.SelectObject(context, gdi32.CreateDIBSection(context, header, 0, ctypes.byref(address), None, 0))
    kept = []

    def windows():
        found = {}
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, p, p)

        def each(handle, _data):
            name = ctypes.create_unicode_buffer(200)
            user32.GetWindowTextW(handle, name, 200)
            if user32.IsWindowVisible(handle) and name.value:
                found[name.value] = handle
            return True

        user32.EnumWindows(proc(each), None)
        return found

    def film(name, act, length=0.75):
        """In order: the compositor finishes one, and it's read."""

        frames, start = [], None
        begin = time.perf_counter()

        while start is None or time.perf_counter() - start < length:
            dwmapi.DwmFlush()
            moment = time.perf_counter()
            gdi32.BitBlt(context, 0, 0, width, height, screen, 0, 0, 0x00CC0020)
            pixels = ctypes.string_at(address, width * 700 * 4)
            took = time.perf_counter() - moment
            if not frames or frames[-1][1] != pixels:
                frames.append((moment, pixels))
            if start is None and moment - begin > 0.15:
                start = time.perf_counter()
                act()

        times = [round((moment - start) * 1000) for moment, _pixels in frames if moment > start]
        gaps = [b - a for a, b in zip(times, times[1:])]
        print("PROBE film", name, "at", round(start * 1000), "frames", len(times), times, "gap", max(gaps, default=0),
              "read", round(took * 1000), flush=True)
        kept.append((name, start, [f for f in frames if f[0] > start - 0.2]))

    def post(handle, command):
        return lambda: user32.PostMessageW(handle, 0x112, command, 0)

    def click():
        user32.mouse_event(2, 0, 0, 0, 0)
        user32.mouse_event(4, 0, 0, 0, 0)

    def point(x):
        user32.SetCursorPos(x, 660)
        for _ in range(21):
            user32.mouse_event(1, 0, 4, 0, 0)
            time.sleep(0.015)

    subprocess.Popen(["notepad.exe"])
    time.sleep(3)
    names = windows()
    print("PROBE windows", names, flush=True)
    ours = next(handle for name, handle in names.items() if name.startswith("Digsikah"))
    other = next(handle for name, handle in names.items() if "Notepad" in name)
    place = wintypes.RECT()
    user32.MoveWindow(other, 0, 0, 1010, 700, True)
    time.sleep(1)

    for size in ("maximized",):
        if size == "maximized":
            for handle in (ours, other):
                user32.ShowWindow(handle, 3)
                time.sleep(1)

        for label, handle, hidden in (("ours", ours, other), ("other", other, ours)):
            user32.SetCursorPos(500, 20)
            user32.ShowWindow(hidden, 6)
            user32.ShowWindow(handle, 9)
            time.sleep(1.2)

            for turn in "12":
                film(f"{label}-{size}-min{turn}", post(handle, 0xF020))
                time.sleep(0.5)
                film(f"{label}-{size}-res{turn}", post(handle, 0xF120))
                time.sleep(0.7)

    # As a person does it, with the pointer over the icon
    for label, handle, hidden, icon in (("ours", ours, other, 687), ("other", other, ours, 731)):
        user32.ShowWindow(hidden, 6)
        user32.ShowWindow(handle, 9)
        time.sleep(1.2)
        point(icon)
        time.sleep(1.2)

        for turn in "12":
            film(f"{label}-click-min{turn}", click)
            print("PROBE iconic", user32.IsIconic(handle), flush=True)
            time.sleep(1)
            film(f"{label}-click-res{turn}", click)
            print("PROBE iconic", user32.IsIconic(handle), flush=True)
            time.sleep(1)

        user32.SetCursorPos(500, 20)
        time.sleep(1)

    from gi.repository import GdkPixbuf, GLib

    for name, start, frames in kept:
        if not name.endswith("2"):
            continue
        for moment, pixels in frames:
            data = bytearray(pixels)
            data[0::4], data[2::4], data[3::4] = pixels[2::4], pixels[0::4], b"\xff" * (len(data) // 4)
            picture = GdkPixbuf.Pixbuf.new_from_bytes(
                GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8, width, 700, width * 4)
            picture = picture.composite_color_simple(512, 350, 2, 255, 8, 0, 0)
            _ok, jpeg = picture.save_to_bufferv("jpeg", ["quality"], ["80"])
            print("PROBE frame", name, round((moment - start) * 1000), base64.b64encode(jpeg).decode())


def fill(window):

    from pynicotine import slskmessages as m
    from pynicotine.core import core
    from pynicotine.events import events
    from pynicotine.slskmessages import FileAttributes, UserStatus
    from pynicotine.transfers import TransferStatus as S
    events.emit("server-login", m.Login(
        username="prova", password="", major_version=0, minor_version=0, success=True,
        local_address=m.Address("1.2.3.4", 2234), server_address=m.Address("server.slsknet.org", 2242)))

    for user in ("anna", "pol", "marta"):
        core.users.watch_user(user)
        core.users.statuses[user] = UserStatus.ONLINE
        events.emit("user-status", m.GetUserStatus(username=user, status=UserStatus.ONLINE))

    lossless = FileAttributes(length=300, sample_rate=44100, bit_depth=16)
    albums = (("anna", "Miles Davis", "Kind of Blue (1959)", ("So What", "Freddie Freeloader", "Blue in Green", "All Blues")),
              ("pol", "Pink Floyd", "The Dark Side of the Moon (1973)", ("Speak to Me", "Breathe", "Time", "Money")),
              ("marta", "Massive Attack", "Mezzanine (1998)", ("Angel", "Risingson", "Teardrop")))

    for user, artist, album, songs in albums:
        for n, song in enumerate(songs):
            core.downloads.enqueue_download(
                user, f"@@m\\{artist}\\{album}\\{n + 1:02d} - {song}.flac", size=30_000_000, file_attributes=lossless)

    states = [S.FINISHED, S.FINISHED, S.TRANSFERRING, S.QUEUED] * 3

    for transfer, status in zip(list(core.downloads.transfers.values()), states):
        transfer.status = status
        transfer.current_byte_offset = {S.FINISHED: transfer.size, S.TRANSFERRING: 12_600_000}.get(status, 0)
        if status == S.TRANSFERRING:
            transfer.speed, transfer.time_left = 1_250_000, 18
        window.downloads.update_model(transfer)

    window.change_main_page(window.downloads_page)


def drive(folder):

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from pynicotine.gtkgui import mainwindow, sdwindowpicture
    from pynicotine.gtkgui.widgets import sdminimizeanimation
    now = lambda: round(time.perf_counter() * 1000, 1)

    def follow(owner, name):
        method = getattr(owner, name)

        def run(*args, **kwargs):
            start = now()
            result = method(*args, **kwargs)
            if name != "_on_message" or now() - start > 3:
                print("PROBE did", start, name, [hex(a) for a in args if isinstance(a, int)][:3], "took",
                      round(now() - start, 1), flush=True)
            return result

        setattr(owner, name, run)

    for name in ("send_small", "send_large", "_install", "_on_message"):
        follow(sdwindowpicture.WindowPicture, name)
    follow(sdwindowpicture, "get_content")
    for name in ("_give_title_bar", "_take_title_bar"):
        follow(sdminimizeanimation.MinimizeAnimation, name)

    from pynicotine.gtkgui.widgets import sdmica, sdminimized
    keep = sdminimized.keep_styles

    def keep_styles(widget):
        print("PROBE did", now(), "keep", widget.is_suspended(), widget.get_css_classes(), int(widget.get_state_flags()),
              "took", 0, flush=True)
        result = keep(widget)
        print("PROBE did", now(), "kept", widget.get_css_classes(), int(widget.get_state_flags()), "took", 0, flush=True)
        return result

    sdminimized.keep_styles = keep_styles
    for name in ("_update_flyouts", "_update_clip", "apply", "_turn_on_if_ready"):
        follow(sdmica, name)
    for name in ("on_window_active_changed", "save_window_state", "set_urgency_hint", "on_cancel_auto_away"):
        follow(mainwindow.MainWindow, name)

    pictures = sdwindowpicture.WindowPicture
    create = pictures.__init__

    def created(self, *args):
        create(self, *args)
        original_default = self._comctl32.DefSubclassProc

        def default(handle, message, *rest):
            start = now()
            result = original_default(handle, message, *rest)
            if now() - start > 2:
                print("PROBE did", start, "default", hex(message), "took", round(now() - start, 1), flush=True)
            return result

        class Library:
            DefSubclassProc = staticmethod(default)
            SetWindowSubclass = self._comctl32.SetWindowSubclass

        self._comctl32 = Library

    pictures.__init__ = created

    original = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        last = [time.perf_counter()]

        def tick():
            moment = time.perf_counter()
            if moment - last[0] > 0.02:
                print("PROBE stall", round(last[0] * 1000), "for", round((moment - last[0]) * 1000), flush=True)
            last[0] = moment
            return True

        GLib.timeout_add(3, tick, priority=GLib.PRIORITY_HIGH)

        def ready():
            config_song = os.path.join(folder, "album", "a.wav")
            from pynicotine.config import config
            config.sections["souldigger"].update(player_enabled=True)
            self.sd_player.update_enabled()
            self.sd_player.play_file(config_song, [config_song])
            fill(self)
            clock = self.widget.get_frame_clock()
            self.widget.connect("notify::is-active", lambda *_a: print("PROBE did", now(), "notified-active", "took", 0, flush=True))
            self.widget.connect("state-flags-changed", lambda *_a: print("PROBE did", now(), "flags", str(_a[1]).replace(" ", ""), "->", str(self.widget.get_state_flags()).replace(" ", ""), "took", 0, flush=True))
            self.widget.connect("notify::css-classes", lambda *_a: print("PROBE did", now(), "classes", self.widget.get_css_classes(), int(self.widget.get_state_flags()), "took", 0, flush=True))
            self.widget.connect("notify::suspended", lambda *_a: print("PROBE did", now(), "suspended", self.widget.is_suspended(), self.widget.is_maximized(), self.widget.get_css_classes(), "took", 0, flush=True))
            self.widget.connect("notify::focus-widget", lambda *_a: print("PROBE did", now(), "focus", "took", 0, flush=True))
            begun = [0]
            clock.connect("before-paint", lambda *_a: begun.__setitem__(0, now()))
            clock.connect("after-paint", lambda *_a: print("PROBE paint", begun[0], "took", round(now() - begun[0], 1),
                                                           flush=True))
            GLib.timeout_add(1500, self.sd_player.toggle)

            def count(widget):
                child, total = widget.get_first_child(), 1
                while child:
                    total += count(child)
                    child = child.get_next_sibling()
                return total

            def cost():
                from gi.repository import Gtk
                print("PROBE widgets", count(self.widget), flush=True)
                for turn in range(3):
                    start = now()
                    self.widget.set_state_flags(Gtk.StateFlags.BACKDROP, False)
                    middle = now()
                    self.widget.unset_state_flags(Gtk.StateFlags.BACKDROP)
                    print("PROBE cost backdrop", round(middle - start, 1), round(now() - middle, 1), flush=True)
                return False

            GLib.timeout_add(4000, cost)
            return False

        GLib.timeout_add(3000, ready)

    mainwindow.MainWindow.__init__ = init
    from pynicotine import run
    sys.argv = [sys.argv[0], "--config=" + os.path.join(folder, "config"), "--user-data=" + folder]
    run()


def prepare(folder):

    from gi.repository import GdkPixbuf, GLib
    os.mkdir(os.path.join(folder, "album"))

    with open(os.path.join(folder, "config"), "w", encoding="utf-8") as handle:
        handle.write("[server]\nlogin = 'provaw'\npassw = 'x'\nauto_connect_startup = False\n[ui]\nwidth = 1000\n"
                     "height = 690\ndark_mode = True\nsd_mica = True\n[souldigger]\nwhats_new_enabled = False\n"
                     "window_size_set = True\n")

    for name in ("a.wav", "b.wav"):
        with wave.open(os.path.join(folder, "album", name), "wb") as song:
            song.setnchannels(1)
            song.setsampwidth(2)
            song.setframerate(8000)
            song.writeframes(b"".join(struct.pack("<h", int(20000 * abs(math.sin(i / 3000)) * math.sin(i / 3))) for i in range(80000)))

    size = 600
    data = b"".join(bytes((x * 255 // size, y * 255 // size, 255 if (x // 40 + y // 40) % 2 else 60))
                    for y in range(size) for x in range(size))
    GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, size, size,
                                    size * 3).savev(os.path.join(folder, "album", "cover.jpg"), "jpeg", [], [])


@unittest.skipUnless(sys.platform == "win32", "Only on Windows")
class ProbeTest(unittest.TestCase):

    def test_film(self):

        import ctypes
        user32 = ctypes.WinDLL("user32")
        user32.SystemParametersInfoW.argtypes = (ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint)
        user32.SystemParametersInfoW(0x103F, 0, 1, 3)
        user32.SystemParametersInfoW(0x1043, 0, 1, 3)
        user32.SystemParametersInfoW(0x49, 8, (ctypes.c_uint * 2)(8, 1), 3)
        folder = tempfile.mkdtemp()
        prepare(folder)
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": os.getcwd()}
        program = subprocess.Popen([sys.executable, __file__, "drive", folder], env=environment)
        time.sleep(14)
        try:
            subprocess.run([sys.executable, __file__, "director", folder], env=environment, timeout=150, check=False)
        finally:
            program.kill()


if __name__ == "__main__":
    {"director": director, "drive": drive}[sys.argv[1]](sys.argv[2])
