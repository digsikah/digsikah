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
from pynicotine.gtkgui.widgets.sdcoverflight import ease          # noqa: E402  # pylint: disable=wrong-import-position
from pynicotine.gtkgui.widgets.sdcoverflight import get_place     # noqa: E402  # pylint: disable=wrong-import-position
from pynicotine.gtkgui.widgets.sdcoverflight import Place         # noqa: E402  # pylint: disable=wrong-import-position

BAR = Place(196, 869, 40, 5, 5)
WINDOW = Place(640, 130, 400, 10, 0)


def create_texture(width, height):
    """Red on the left half, blue on the right one."""

    line = b"\xff\x00\x00\xff" * (width // 2) + b"\x00\x00\xff\xff" * (width - width // 2)
    return Gdk.MemoryTexture.new(
        width, height, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(line * height), width * 4)


class CoverFlightTest(TestCase):

    def test_the_way(self):
        """From one place to the other, always forward, and it brakes at the end."""

        self.assertEqual(get_place(BAR, WINDOW, 0), BAR)
        self.assertEqual(get_place(BAR, WINDOW, 1), WINDOW)
        steps = [ease(number / 20) for number in range(21)]
        self.assertEqual(steps, sorted(steps))
        self.assertGreater(steps[10], 0.5)
        self.assertLess(steps[20] - steps[19], steps[10] - steps[9])

    def test_square_and_with_round_corners(self):
        """The middle of a wide cover, with the colours in the order of Windows. Also at its own size."""

        for width, height in ((100, 60), (60, 60), (60, 100)):
            picture = sdcoverflight.get_square_picture(create_texture(width, height))

            for size in (40, 60, 80):
                with self.subTest(width=width, height=height, size=size):
                    pixels = sdcoverflight.get_scaled_pixels(picture, size)
                    self.assertEqual(len(pixels), size * size * 4)
                    middle = size * (size // 2) * 4
                    self.assertEqual(pixels[middle:middle + 4], b"\x00\x00\xff\xff")
                    self.assertEqual(pixels[middle + size * 4 - 4:middle + size * 4], b"\xff\x00\x00\xff")

                    sdcoverflight.round_corners(pixels, size, 8, 0)
                    self.assertEqual(pixels[:4], bytes(4))
                    self.assertEqual(pixels[size * 4 - 4:size * 4], bytes(4))
                    self.assertEqual(pixels[-4:], b"\xff\x00\x00\xff")

    def test_a_failure_leaves_the_covers_in_their_place(self):

        calls = []

        with (patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()),
                patch.object(sdcoverflight, "FlyingWindow", side_effect=OSError)):
            flight = CoverFlight(create_texture(8, 8), BAR, WINDOW, 300,
                                 lambda: calls.append("start"), lambda: calls.append("land"))
            flight.thread.join(5)

        self.assertEqual(calls, ["start", "land"])

    @skipUnless(sys.platform == "win32", "Only on Windows")
    def test_it_flies(self):

        calls = []

        with patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()):
            for start, end in ((BAR, WINDOW), (WINDOW, BAR)):
                calls.clear()
                start_time = time.perf_counter()
                flight = CoverFlight(create_texture(400, 400), start, end, 300,
                                     lambda: calls.append("start"), lambda: calls.append("land"))

                while "land" not in calls and time.perf_counter() - start_time < 10:
                    time.sleep(0.01)

                flight.finish()
                flight.thread.join(5)
                print(f"\nCover that travels: {flight.num_frames} frames in 300 ms")
                self.assertEqual(calls, ["start", "land"])
                self.assertFalse(flight.thread.is_alive())
                self.assertGreater(flight.num_frames, 3)

    @skipUnless(sys.platform == "win32", "Only on Windows")
    def test_it_can_be_left_half_way(self):

        on_land = Mock()

        with patch.object(sdcoverflight, "call_from_thread", lambda callback: callback()):
            flight = CoverFlight(create_texture(40, 40), BAR, WINDOW, 5000, Mock(), on_land)
            time.sleep(0.2)
            flight.cancel()
            flight.thread.join(2)

        self.assertFalse(flight.thread.is_alive())
        on_land.assert_not_called()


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
        player.cover_button.set_open.assert_called_once_with(True)

    def test_with_the_keyboard_it_looks_at_the_window(self):

        self.click(has_pointer=False, says_close=False, is_in_sight=True).window_view.close.assert_called_once()
        self.click(has_pointer=False, says_close=True, is_in_sight=False).window_view.present.assert_called_once()
