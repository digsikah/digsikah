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
    width, height = 512, 384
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

        taken = [round((moment - click) * 1000) for moment in all_times if -0.05 < moment - click < (1.6 if name.startswith('click open') else 0.6)]
        print("PROBE taken", name[6:], taken)

        for moment, pixels in frames:
            if -0.05 < moment - click < (1.6 if name.startswith('click open') else 0.6):
                data = bytearray(pixels)
                data[0::4], data[2::4], data[3::4] = pixels[2::4], pixels[0::4], b"\xff" * (len(data) // 4)
                picture = GdkPixbuf.Pixbuf.new_from_bytes(
                    GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8, width, height, width * 4)
                picture = picture.composite_color_simple(width, height, 0, 255, 8, 0, 0)
                _ok, jpeg = picture.save_to_bufferv("jpeg", ["quality"], ["70"])
                print("PROBE frame", name[6:], round((moment - click) * 1000), base64.b64encode(jpeg).decode())


def steps(window, folder, log_event):

    from unittest.mock import Mock
    from pynicotine import sdaudio
    from pynicotine.config import config
    from pynicotine.gtkgui import sdplayer, sdplayerwindow
    from pynicotine.gtkgui.widgets import sdcoverflight

    class Backend:
        state = None

        def open(self, _path):
            self.state = sdaudio.PLAYING
            return True

        def close(self):
            self.state = sdaudio.EMPTY

        def get_state(self):
            return self.state

        def get_position(self):
            return 1.0

        def get_duration(self):
            return 200.0

        def __getattr__(self, _name):
            return Mock(return_value=None)

    sdplayer.sdaudio.get_backend = Backend
    sdplayer.MiniPlayer._start_media_keys = sdplayer.MiniPlayer._give_equalizer = lambda *_args: None
    config.sections["souldigger"].update(player_enabled=True, player_window_position=[640, 60])
    player = window.sd_player
    player.update_enabled()
    songs = [os.path.join(folder, "album", name) for name in ("a.wav", "b.wav")]
    player.play_file(songs[0], songs)
    yield 2500
    print("PROBE texture", player.get_cover_texture(), "place", player.get_cover_place(),
          "can fly", sdcoverflight.can_fly(), "size", window.widget.get_width(), window.widget.get_height(),
          window.widget.get_css_classes(), flush=True)

    def follow(owner, name):
        original = getattr(owner, name)

        def run(*args, **kwargs):
            log_event(name)
            result = original(*args, **kwargs)
            log_event(name + " done")
            return result

        setattr(owner, name, run)

    for owner, name in ((sdplayerwindow.PlayerWindow, "_on_opened"), (sdplayerwindow.PlayerWindow, "_on_flown_in"),
                        (sdplayerwindow.PlayerWindow, "_on_flown_out"), (sdplayerwindow.PlayerWindow, "present"),
                        (sdcoverflight.CoverFlight, "finish"), (sdcoverflight._compositor.__class__, "fly"),
                        (sdplayerwindow.PlayerWindow, "on_cover_here")):
        if hasattr(owner, name):
            follow(owner, name)

    follow(player.cover_button, "set_away")
    sdcoverflight.log = Mock(add_debug=lambda *args: print("PROBE error", args, flush=True))

    from gi.repository import Gtk
    from pynicotine.gtkgui.sdlayout import animations_enabled
    print("PROBE animations", animations_enabled(), flush=True)

    def click(name):
        log_event("click " + name)
        if name.startswith("open"):
            player.on_cover_clicked()
        else:
            player.window_view.close()

    def tell(name):
        view = player.window_view
        print("PROBE state", name, "active", view.widget.is_active(), "main", window.widget.is_active(),
              view.widget.get_css_classes(), "colour", view.body.colour and view.body.colour.to_string(),
              {key: colour.to_string() for key, colour in view._mica_colours.items()},
              player.cover_button.window_background.get_color().to_string(), flush=True)

    def follow_mica(*_args):
        log_event("classes " + " ".join(player.window_view.widget.get_css_classes()))

    player.on_cover_pointed()
    player.window_view.widget.connect("notify::css-classes", follow_mica)
    follow(player.window_view.body, "fade_colour")
    follow(player.window_view, "_on_mica_shown")
    yield 900

    for name in ("opencover", "openagain"):
        click(name)
        yield 1000
        tell(name)
        yield 1500
        tell(name)
        click("close" + name)
        yield 1300

    player.window_view.show_list(True)
    click("openlist")
    yield 2500
    tell("openlist")


def drive(folder):

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from pynicotine.gtkgui import mainwindow
    original = mainwindow.MainWindow.__init__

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
            song.writeframes(b"".join(struct.pack("<h", int(20000 * abs(math.sin(i / 3000)) * math.sin(i / 3)))
                                      for i in range(80000)))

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
        import winreg
        path = "Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as key:
            try:
                print("PROBE transparency", winreg.QueryValueEx(key, "EnableTransparency"))
            except OSError as error:
                print("PROBE transparency", error)
            winreg.SetValueEx(key, "EnableTransparency", 0, winreg.REG_DWORD, 1)
        user32.SendMessageTimeoutW.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_wchar_p,
                                               ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p)
        user32.SendMessageTimeoutW(0xFFFF, 0x1A, None, "ImmersiveColorSet", 2, 2000, None)
        folder = tempfile.mkdtemp()
        prepare(folder)
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONPATH": os.getcwd()}
        recorder = subprocess.Popen([sys.executable, __file__, "record", folder], env=environment)
        time.sleep(1)

        try:
            subprocess.run([sys.executable, __file__, "drive", folder], env=environment, timeout=90, check=False)
        except subprocess.TimeoutExpired:
            print("PROBE timeout")

        with open(os.path.join(folder, "end"), "w", encoding="utf-8"):
            pass

        recorder.wait(60)


if __name__ == "__main__":
    {"record": record, "drive": drive}[sys.argv[1]](sys.argv[2])
