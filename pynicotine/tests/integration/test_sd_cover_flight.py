# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The cover goes from the bar to the player window and back: it's only in one of them."""

import sys
import time

from unittest import skipUnless
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")

from gi.repository import Gdk   # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import GLib  # noqa: E402  # pylint: disable=wrong-import-position
from gi.repository import Gtk   # noqa: E402  # pylint: disable=wrong-import-position

from pynicotine.gtkgui.widgets import sdcoverflight               # noqa: E402  # pylint: disable=wrong-import-position
from pynicotine.gtkgui.widgets.sdcoverflight import CoverFlight   # noqa: E402  # pylint: disable=wrong-import-position
from pynicotine.gtkgui.widgets.sdcoverflight import Place         # noqa: E402  # pylint: disable=wrong-import-position

BAR = Place(196, 669, 40, 5, 5)  # inside the smallest screen, that of the tests on GitHub
WINDOW = Place(640, 130, 400, 10, 0)


def create_texture(width, height):
    """Red on the left half, blue on the right one."""

    line = b"\xff\x00\x00\xff" * (width // 2) + b"\x00\x00\xff\xff" * (width - width // 2)
    return Gdk.MemoryTexture.new(
        width, height, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(line * height), width * 4)


def read_screen():
    """Its top left part: how wide it is, how high, and its pixels."""

    import ctypes  # pylint: disable=import-outside-toplevel
    from ctypes import wintypes  # pylint: disable=import-outside-toplevel

    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    pointer, number = ctypes.c_void_p, ctypes.c_int
    user32.GetDC.restype = gdi32.CreateCompatibleDC.restype = pointer
    gdi32.CreateDIBSection.restype = gdi32.SelectObject.restype = pointer
    user32.GetDC.argtypes = gdi32.CreateCompatibleDC.argtypes = gdi32.DeleteDC.argtypes = (pointer,)
    gdi32.DeleteObject.argtypes = (pointer,)
    user32.ReleaseDC.argtypes = gdi32.SelectObject.argtypes = (pointer, pointer)
    gdi32.CreateDIBSection.argtypes = (pointer, pointer, wintypes.UINT, pointer, pointer, wintypes.DWORD)
    gdi32.BitBlt.argtypes = (pointer, number, number, number, number, pointer, number, number, wintypes.DWORD)

    width, height = 1100, 740
    header = (wintypes.DWORD * 13)(40, width, -height & 0xffffffff, 1 | 32 << 16)
    address = pointer()
    screen = user32.GetDC(None)
    context = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateDIBSection(context, header, 0, ctypes.byref(address), None, 0)
    old_bitmap = gdi32.SelectObject(context, bitmap)
    gdi32.BitBlt(context, 0, 0, width, height, screen, 0, 0, 0x40CC0020)  # SRCCOPY | CAPTUREBLT
    pixels = ctypes.string_at(address, width * height * 4)
    gdi32.SelectObject(context, old_bitmap)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(context)
    user32.ReleaseDC(None, screen)
    return width, height, pixels


def find_cover():
    """Left, top and size of the cover on the screen, or None. It's looked for by its left half, of pure red."""

    width, height, pixels = read_screen()
    lines = [line for line in range(height)
             if pixels.count(b"\x00\x00\xff", line * width * 4, (line + 1) * width * 4) > 10]

    if not lines:
        return None

    middle = pixels[lines[len(lines) // 2] * width * 4:][:width * 4]
    left = middle.find(b"\x00\x00\xff") // 4
    return left, lines[0], lines[-1] - lines[0] + 1


class CoverFlightTest(TestCase):

    def test_the_way(self):
        """Always forward, it brakes at the end, and no frame has a large part of it."""

        steps = [sdcoverflight.EASE(number / 20) for number in range(21)]
        self.assertLess(max(after - before for before, after in zip(steps, steps[1:])), 0.12)
        self.assertAlmostEqual(steps[0], 0)
        self.assertAlmostEqual(steps[-1], 1)
        self.assertEqual(steps, sorted(steps))
        self.assertGreater(steps[10], 0.5)
        self.assertLess(steps[20] - steps[19], steps[10] - steps[9])

    def test_the_curve_in_pieces(self):
        """Each piece starts where the one before ends."""

        pieces, (end_time, end_value) = sdcoverflight.get_curve(
            lambda progress: 40 + 360 * sdcoverflight.EASE(progress), 0.3)
        self.assertEqual(pieces[0][0], 0)
        self.assertAlmostEqual(pieces[0][1], 40, 5)
        self.assertAlmostEqual(end_time, sdcoverflight.START_TIME + 0.3)
        self.assertAlmostEqual(end_value, 400, 5)

        for (piece_time, value, speed), (next_time, next_value) in zip(
                pieces, [piece[:2] for piece in pieces[1:]] + [(end_time, end_value)]):
            self.assertAlmostEqual(value + speed * (next_time - piece_time), next_value)

    def test_the_middle_of_a_wide_cover(self):
        """With the colours in the order of Windows."""

        for width, height in ((100, 60), (60, 60), (60, 100)):
            with self.subTest(width=width, height=height):
                picture = sdcoverflight.get_square_picture(create_texture(width, height))
                pixels, stride = picture.read_pixel_bytes().get_data(), picture.get_rowstride()
                self.assertEqual((picture.get_width(), picture.get_height()), (60, 60))
                self.assertEqual(pixels[30 * stride:30 * stride + 4], b"\x00\x00\xff\xff")
                self.assertEqual(pixels[30 * stride + 59 * 4:30 * stride + 60 * 4], b"\xff\x00\x00\xff")

    def test_smaller_pictures(self):
        """At each point of the way there's one that has at most twice the pixels that are seen."""

        picture = sdcoverflight.get_square_picture(create_texture(400, 400))
        widths = [smaller.get_width() for smaller in sdcoverflight.get_smaller_pictures(picture, 40)]
        self.assertEqual(widths, [200, 100, 50])

        for size in range(40, 401, 10):
            seen = [400] + [width for width in widths if sdcoverflight.get_level_opacity(size, width) == 1]
            self.assertLessEqual(min(seen) / size, 3)

        self.assertEqual(sdcoverflight.get_smaller_pictures(picture, 400), [])

    def test_a_failure_leaves_the_covers_in_their_place(self):

        calls = []

        with (patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()),
                patch.object(sdcoverflight._compositor, "open", side_effect=OSError)):
            flight = CoverFlight(create_texture(8, 8), BAR, WINDOW, 300,
                                 lambda: calls.append("start"), lambda: calls.append("land"))
            flight.thread.join(5)

        self.assertEqual(calls, ["start", "land"])

    @skipUnless(sys.platform == "win32", "Only on Windows")
    def test_it_flies(self):
        """What the screen shows, with Digsikah so busy that no other thread gets a turn for a tenth of a second."""

        for start, end in ((BAR, WINDOW), (WINDOW, BAR)):
            for is_busy in (False, True):
                with self.subTest(start=start.left, is_busy=is_busy):
                    self.check_flight(start, end, is_busy)

    @skipUnless(sys.platform == "win32", "Only on Windows")
    def test_the_rest_of_the_window_comes_with_it(self):
        """As one piece: under it on the way, and in its place when it lands. Then it fades."""

        green = b"\x00\xff\x00"
        texture = Gdk.MemoryTexture.new(
            400, 220, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(b"\x00\xff\x00\xff" * 400 * 220), 400 * 4)
        panel = sdcoverflight.Panel(sdcoverflight.get_picture(texture), 20, 10)

        def get_pixel(left, top):
            width, _height, pixels = read_screen()
            offset = (top * width + left) * 4
            return pixels[offset:offset + 3]

        landed, places = [], []

        with patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()):
            flight = CoverFlight(create_texture(400, 400), BAR, WINDOW, 600, Mock(), lambda: landed.append(True), panel)

            while not landed and flight.error is None:
                width, height, pixels = read_screen()
                lines = [line for line in range(0, height, 2)
                         if pixels.count(green, line * width * 4, (line + 1) * width * 4) > 10]
                cover = find_cover()

                if lines and cover:
                    places.append((cover, lines[0], lines[-1]))

            self.assertIsNone(flight.error)
            time.sleep(0.1)
            under, corner = get_pixel(840, 700), get_pixel(641, 728)
            flight.finish()
            flight.thread.join(5)

        time.sleep(0.1)
        print("\nWith its window:", places)
        self.assertEqual(under, green)
        self.assertNotEqual(corner, green)
        self.assertNotEqual(get_pixel(840, 700), green)
        self.assertGreater(len(places), 2)

    @skipUnless(sys.platform == "win32", "Only on Windows")
    def test_the_whole_window_fades_on_the_way(self):
        """With the list there's no cover to leave in the bar: all of it comes into sight, or goes."""

        green = b"\x00\xff\x00"
        texture = Gdk.MemoryTexture.new(
            400, 400, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(b"\x00\xff\x00\xff" * 400 * 400), 400 * 4)
        panel = sdcoverflight.Panel(sdcoverflight.get_picture(texture), 20, 10)

        for fade, start, end, is_seen in ((sdcoverflight.FADE_OUT, WINDOW, BAR, False),
                                          (sdcoverflight.FADE_IN, BAR, WINDOW, True),
                                          (sdcoverflight.FADE_OUT, WINDOW, WINDOW, False)):
            with self.subTest(fade=fade, end=end), \
                    patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()):
                landed, num_seen = [], 0
                flight = CoverFlight(
                    texture, start, end, 400, Mock(), lambda landed=landed: landed.append(True), panel, fade)

                while not landed and flight.error is None:
                    num_seen += read_screen()[2].count(green) > 1000

                time.sleep(0.05)
                self.assertIsNone(flight.error)
                self.assertGreater(num_seen, 1)
                self.assertEqual(read_screen()[2].count(green) > 1000, is_seen)
                flight.finish()
                flight.thread.join(5)

    def check_flight(self, start, end, is_busy):

        calls = []

        with patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()):
            flight = CoverFlight(create_texture(400, 400), start, end, 600,
                                 lambda: calls.append(time.perf_counter()), lambda: calls.append("land"))
            shots = []

            while "land" not in calls and flight.error is None and len(shots) < 2000:
                shots.append((time.perf_counter(), find_cover()))

                if is_busy:
                    sys.setswitchinterval(0.1)

            sys.setswitchinterval(0.005)
            time.sleep(0.1)
            landed = find_cover()
            width, _height, pixels = read_screen()
            flight.finish()
            flight.thread.join(5)

        self.assertIsNone(flight.error)
        start_time = calls[0]
        way = [(round((when - start_time) * 1000), place) for when, place in shots if place is not None]
        print(f"\nCover that travels, busy {is_busy}:", way[::max(1, len(way) // 25)], "landed", landed)
        self.assertIsNotNone(landed)

        for found, expected in zip(landed, (end.left, end.top, end.size)):
            self.assertAlmostEqual(found, expected, delta=2)

        self.assertGreater(len({place for _time, place in way}), 5)

        # The corners that are round, at the top, let what is behind be seen
        for line, is_red in ((end.top, False), (end.top + end.size // 2, True)):
            offset = (line * width + end.left) * 4
            self.assertEqual(pixels[offset:offset + 3] == b"\x00\x00\xff", is_red)

    @skipUnless(sys.platform == "win32", "Only on Windows")
    def test_it_can_be_left_half_way(self):

        on_land = Mock()

        with patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()):
            flight = CoverFlight(create_texture(40, 40), BAR, WINDOW, 5000, Mock(), on_land)
            time.sleep(0.5)
            flight.cancel()
            flight.thread.join(5)

        self.assertFalse(flight.thread.is_alive())
        on_land.assert_not_called()
        sdcoverflight._compositor.close()


@skipUnless(Gtk.init_check(), "No display")
class CoverButtonTest(TestCase):

    def test_its_place_while_the_window_has_it(self):

        from pynicotine.gtkgui.sdplayer import CoverButton  # pylint: disable=import-outside-toplevel

        button = CoverButton()

        for is_open, icon_name in ((True, "sd-shrink-symbolic"), (False, "sd-expand-symbolic")):
            button.set_open(is_open)
            button.set_away(is_open, is_at_once=is_open)
            self.assertEqual(button.veil.get_icon_name(), icon_name)
            self.assertEqual(button.has_css_class("sd-away"), is_open)
            self.assertEqual(button.has_css_class("sd-at-once"), is_open)


@skipUnless(Gtk.init_check(), "No display")
class CoverInSightTest(TestCase):
    """Under the main window the player's isn't seen, and the bar had an empty tile instead of the cover."""

    @staticmethod
    def check(**state):

        from pynicotine.gtkgui.sdplayerwindow import PlayerWindow  # pylint: disable=import-outside-toplevel

        is_covered = state.pop("is_covered", False)
        window = Mock(**{"flight": None, "_flight_id": None, "_is_cloaked": False, "is_list": False, **state})
        window.is_covered.return_value = is_covered
        PlayerWindow._on_check_sight(window)
        return window

    def test_the_click_of_the_bar_does_not_cover_it(self):
        """Held over the main window while the pointer is on the button, unless you go to another program."""

        from pynicotine.gtkgui.sdplayer import MiniPlayer          # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayerwindow import PlayerWindow  # pylint: disable=import-outside-toplevel

        for is_open, has_pointer in ((True, True), (True, False), (False, True)):
            player = Mock()
            player.cover_button.is_open = is_open
            player.cover_pointer.contains_pointer.return_value = has_pointer
            MiniPlayer._hold_window(player)
            player.window_view.hold_over.assert_called_once_with(is_open and has_pointer)

        for is_active in (True, False):
            window = Mock(flight=None, _flight_id=None, _is_cloaked=False, is_list=False)
            window.widget.is_active.return_value = False
            window.player.window.widget.is_active.return_value = is_active
            PlayerWindow._on_check_sight(window)
            self.assertEqual(window.hold_over.called, not is_active)

    def test_covered_the_bar_has_it(self):

        window = self.check(is_covered=True)
        window.on_cover_here.assert_called_once_with(False, False)
        window.on_visible.assert_called_once_with(False)

    def test_in_front_again_the_window_has_it(self):

        window = self.check()
        window.on_cover_here.assert_called_once_with(True, False)
        window.on_visible.assert_called_once_with(True)

    def test_with_the_list_the_bar_always_has_it(self):
        self.check(is_list=True).on_cover_here.assert_called_once_with(False, False)

    def test_on_its_way_nothing_changes(self):

        for state in ({"flight": Mock()}, {"_flight_id": 1}, {"_is_cloaked": True}):
            self.check(is_covered=True, **state).on_cover_here.assert_not_called()

    @skipUnless(sys.platform == "win32", "Only Windows says which window is over another")
    def test_windows_says_it(self):

        from ctypes import create_unicode_buffer, windll, wintypes  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayerwindow import PlayerWindow  # pylint: disable=import-outside-toplevel

        def wait(milliseconds):
            context = GLib.MainContext.default()
            end_time = time.monotonic() + milliseconds / 1000

            while time.monotonic() < end_time:
                context.iteration(False)
                time.sleep(0.005)

        def create_window(size):

            widget = Gtk.Window(decorated=False, default_width=size, default_height=size,
                                child=Gtk.MenuButton(popover=Gtk.Popover(child=Gtk.Label(label="Equalizer" * 9))))
            widget.present()
            wait(500)
            return widget, wintypes.HWND(widget.get_surface().get_handle())

        def place(handle, size):
            # Always on top, so that no window of another program is in the middle. SWP_NOACTIVATE
            windll.user32.SetWindowPos(handle, wintypes.HWND(-1), 50, 50, size, size, 0x0010)
            wait(300)

        def describe():
            """What is there, to know why it fails."""

            found = wintypes.HWND(windll.user32.WindowFromPoint(wintypes.POINT(200, 200)))
            name, title = create_unicode_buffer(99), create_unicode_buffer(99)
            windll.user32.GetClassNameW(found, name, 99)
            windll.user32.GetWindowTextW(found, title, 99)
            owner = windll.user32.GetWindow(found, 4)
            return (f"player {player_handle.value}, main {main_handle.value}, found {found.value} {name.value} "
                    f"{title.value} of {owner}")

        player_widget, player_handle = create_window(300)
        main_widget, main_handle = create_window(500)
        window = Mock(_is_cloaked=False)
        window._call_windows = lambda call: call(windll.user32, player_handle, wintypes)

        place(player_handle, 300)
        place(main_handle, 500)
        self.assertTrue(PlayerWindow.is_covered(window), describe())

        place(player_handle, 300)
        self.assertFalse(PlayerWindow.is_covered(window), describe())

        # Its own menus don't count
        player_widget.get_child().popup()
        wait(500)
        self.assertTrue(player_widget.get_child().get_popover().get_mapped())
        self.assertFalse(PlayerWindow.is_covered(window), describe())

        player_widget.destroy()
        main_widget.destroy()


@skipUnless(Gtk.init_check(), "No display")
class HiddenWindowTest(TestCase):
    """The player window is open but isn't seen until the cover arrives. It can't be left so."""

    def setUp(self):

        from pynicotine.gtkgui.sdplayerwindow import PlayerWindow  # pylint: disable=import-outside-toplevel

        self.owner = PlayerWindow
        self.window = Mock(flight=None, _flight_id=None, _reveal_id=None)
        self.window._reveal = lambda: PlayerWindow._reveal(self.window)
        self.window._set_cloaked = self.set_cloaked
        self.set_cloaked(False)
        PlayerWindow._hide_until_landing(self.window)

    def set_cloaked(self, is_cloaked):
        self.window._is_cloaked = is_cloaked

    def check(self, is_seen):
        self.assertEqual(self.window._is_cloaked, not is_seen)

    def test_it_is_seen_when_the_cover_arrives(self):

        self.check(False)
        self.owner._on_flown_in(self.window)
        self.check(True)

    def test_it_is_seen_though_no_cover_comes(self):

        with patch("pynicotine.gtkgui.sdplayerwindow.LONGEST_HIDE_TIME", 20):
            self.owner._reveal(self.window)
            self.owner._hide_until_landing(self.window)
            self.check(False)
            end_time = time.monotonic() + 5

            while self.window._is_cloaked and time.monotonic() < end_time:
                GLib.MainContext.default().iteration(False)

        self.check(True)
        self.assertIsNone(self.window._reveal_id)

    def test_closed_on_the_way_it_does_not_flash(self):

        self.owner._stop_flight(self.window, is_closing=True)
        self.check(False)
        self.assertIsNone(self.window._reveal_id)

        # Opened again
        self.owner._stop_flight(self.window)
        self.check(True)


@skipUnless(Gtk.init_check(), "No display")
class CoverClickTest(TestCase):
    """A click puts the main window over the player's before it arrives: what counts is what the button said."""

    @staticmethod
    def click(has_pointer, says_close, is_in_sight):

        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        player = Mock()
        player.cover_pointer.contains_pointer.return_value = has_pointer
        player.cover_button.is_open = says_close
        player._is_window_in_sight.return_value = is_in_sight
        MiniPlayer.on_cover_clicked(player)
        return player

    def test_it_closes_though_the_click_has_covered_it(self):

        player = self.click(has_pointer=True, says_close=True, is_in_sight=False)
        player.window_view.close.assert_called_once()
        player.window_view.present.assert_not_called()

    def test_covered_it_comes_to_the_front_and_then_it_can_be_closed(self):

        player = self.click(has_pointer=True, says_close=False, is_in_sight=False)
        player.window_view.present.assert_called_once()
        player.on_window_visible.assert_called_once_with(True)

    def test_with_the_keyboard_it_looks_at_the_window(self):

        self.click(has_pointer=False, says_close=False, is_in_sight=True).window_view.close.assert_called_once()
        self.click(has_pointer=False, says_close=True, is_in_sight=False).window_view.present.assert_called_once()
