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


ICON = 709
MAIN = []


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

    while not os.path.exists(os.path.join(folder, "end")):
        dwmapi.DwmFlush()
        moment = time.perf_counter()
        gdi32.StretchBlt(context, 0, 0, width, height, screen, 0, 0, 1024, 768, 0x40CC0020)
        pixels = ctypes.string_at(address, width * height * 4)
        all_times.append(moment)

        if not frames or frames[-1][1] != pixels:
            frames.append((moment, pixels))

    from gi.repository import GdkPixbuf, GLib
    events = [line.split(" ", 1) for line in open(os.path.join(folder, "events"), encoding="utf-8")]
    events = [(float(moment), name.strip()) for moment, name in events]

    for moment, name in events:
        print("PROBE event", round(moment * 1000), name)

    for click, name in events:
        if not name.startswith("click"):
            continue

        taken = [round((moment - click) * 1000) for moment in all_times if -0.05 < moment - click < 0.9]
        print("PROBE taken", name[6:], taken)

        first = max((moment for moment, _pixels in frames if moment <= click), default=0)

        for moment, pixels in frames:
            if first <= moment < click + 0.9:
                data = bytearray(pixels)
                data[0::4], data[2::4], data[3::4] = pixels[2::4], pixels[0::4], b"\xff" * (len(data) // 4)
                picture = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8, width, height, width * 4)
                picture = picture.composite_color_simple(width, height, 0, 255, 8, 0, 0)
                _ok, jpeg = picture.save_to_bufferv(*(("png", [], []) if "hover" in name else ("jpeg", ["quality"], ["90"])))
                print("PROBE frame", name[6:], round((moment - click) * 1000), base64.b64encode(jpeg).decode())


def steps(window, folder, log_event):

    import ctypes
    from ctypes import wintypes

    user32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
    for name in ("ShowWindow", "IsIconic", "GetWindowRect", "PostMessageW", "GetWindowLongW", "SetForegroundWindow"):
        getattr(user32, name).argtypes = {
            "ShowWindow": (ctypes.c_void_p, ctypes.c_int), "IsIconic": (ctypes.c_void_p,),
            "GetWindowRect": (ctypes.c_void_p, ctypes.c_void_p), "SetForegroundWindow": (ctypes.c_void_p,),
            "PostMessageW": (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t),
            "GetWindowLongW": (ctypes.c_void_p, ctypes.c_int)}[name]
    dwmapi.DwmSetWindowAttribute.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint)
    user32.FindWindowW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
    user32.FindWindowW.restype = ctypes.c_void_p
    hwnd = window.get_surface().get_handle()

    def look():
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return ([rect.left, rect.top, rect.right, rect.bottom], hex(user32.GetWindowLongW(hwnd, -16) & 0xffffffff),
                window.widget.get_width(), window.widget.get_height(), window.widget.is_maximized(),
                window.widget.is_suspended())

    player = window.sd_player
    from pynicotine.config import config
    config.sections["souldigger"].update(player_enabled=True)
    player.update_enabled()
    song = os.path.join(folder, "album", "a.wav")
    player.play_file(song, [song])
    yield 2000
    player.toggle() if hasattr(player, "toggle") else None

    def mouse(x, y):
        user32.SetCursorPos(x, y)

    def click(x, y):
        user32.SetCursorPos(x, y)
        user32.mouse_event(2, 0, 0, 0, 0)
        user32.mouse_event(4, 0, 0, 0, 0)

    from pynicotine.gtkgui import sdwindowpicture
    pictures = window.sd_window_picture
    print("PROBE picture", pictures, flush=True)

    click(664, 746)
    yield 1200
    click(664, 746)
    yield 1200
    window.present()
    user32.SetForegroundWindow(hwnd)
    yield 800

    def point():
        mouse(ICON, 660)
        for _ in range(21):
            user32.mouse_event(1, 0, 4, 0, 0)
            yield 15

    def alt_tab():
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x09, 0, 0, 0)
        user32.keybd_event(0x09, 0, 2, 0)

    def alt_tab_end():
        user32.keybd_event(0x1B, 0, 0, 0)
        user32.keybd_event(0x1B, 0, 2, 0)
        user32.keybd_event(0x12, 0, 2, 0)

    tag = os.environ["SD_TAG"]
    fill(window)
    yield 1500
    mouse(300, 200)
    yield 500
    yield from point()
    yield 2500
    log_event("click hover-" + tag)
    yield 900
    mouse(300, 200)
    yield 1500
    log_event("start alttab-" + tag)
    alt_tab()
    yield 1800
    log_event("click hoveralttab-" + tag)
    yield 900
    alt_tab_end()
    yield 500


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
    from pynicotine.gtkgui import mainwindow
    original = mainwindow.MainWindow.__init__
    from pynicotine.gtkgui import sdwindowpicture

    if os.environ.get("SD_OLD"):
        mainwindow.create_window_picture = lambda _window: None

    def follow(name):
        method = getattr(sdwindowpicture.WindowPicture, name)

        def run(self, *args):
            start = time.perf_counter()
            try:
                result = method(self, *args)
            except Exception as error:
                print("PROBE error", name, args, repr(error), flush=True)
                raise
            print("PROBE call", name, round(start * 1000), args, "took", round((time.perf_counter() - start) * 1000),
                  flush=True)
            return result

        setattr(sdwindowpicture.WindowPicture, name, run)

    message_method = sdwindowpicture.WindowPicture._on_message
    seen = set()

    def on_message(self, handle, message, *args):
        if message in (0x0323, 0x0326):
            print("PROBE message", round(time.perf_counter() * 1000), hex(message), args[:2], flush=True)
            if not getattr(MAIN[0] if MAIN else None, "answers", True):
                return 0
        return message_method(self, handle, message, *args)

    sdwindowpicture.WindowPicture._on_message = on_message

    for name in ("send_small", "send_large", "_install", "_set_ours", "_listen_to_explorer", "_on_refresh"):
        follow(name)

    def log_event(name):
        with open(os.path.join(folder, "events"), "a", encoding="utf-8") as handle:
            handle.write(f"{time.perf_counter()} {name}\n")

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        MAIN.append(self)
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
        print("PROBE animations", user32.SystemParametersInfoW(0x103F, 0, 1, 3),  # UI effects
              user32.SystemParametersInfoW(0x1043, 0, 1, 3),  # those of the controls
              user32.SystemParametersInfoW(0x49, 8, (ctypes.c_uint * 2)(8, 1), 3))  # those of the windows
        subprocess.run(["reg", "add", r"HKCU\Software\Microsoft\Windows\DWM", "/v", "EnableAeroPeek", "/t", "REG_DWORD",
                        "/d", "1", "/f"], check=False)
        user32.SendMessageTimeoutW(0xFFFF, 0x31A, 0, 0, 2, 500, None)
        folder = tempfile.mkdtemp()
        prepare(folder)
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": os.getcwd()}
        recorder = subprocess.Popen([sys.executable, __file__, "record", folder], env=environment)
        time.sleep(1)

        for old, height, tag in (("", 560, "newwide"), ("1", 560, "oldwide"), ("", 690, "newtall")):
            text = open(os.path.join(folder, "config"), encoding="utf-8").read()
            import re
            text = re.sub(r"(?m)^height = .*$", f"height = {height}", text)
            text = re.sub(r"(?m)^window_size_set.*$", "window_size_set = True", text)
            open(os.path.join(folder, "config"), "w", encoding="utf-8").write(text)
            try:
                subprocess.run([sys.executable, __file__, "drive", folder], env={**environment, "SD_OLD": old, "SD_TAG": tag}, timeout=80,
                               check=False)
            except subprocess.TimeoutExpired:
                print("PROBE timeout")
            time.sleep(2)

        with open(os.path.join(folder, "end"), "w", encoding="utf-8"):
            pass

        recorder.wait(60)


if __name__ == "__main__":
    {"record": record, "drive": drive}[sys.argv[1]](sys.argv[2])
