# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import os

from datetime import date
from datetime import datetime
from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock

from pynicotine.sdstats import Statistics
from pynicotine.sdstats import Transfer


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class FunFactsTest(TestCase):
    """The stories of Statistics: their sentences, which ones are shown and what a click on each opens."""

    def setUp(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from gi.repository import Pango  # pylint: disable=import-outside-toplevel

        self.gtk = Gtk
        self.pango = Pango

    def create_strip(self):

        from pynicotine.gtkgui.sdstories import StoryStrip  # pylint: disable=import-outside-toplevel

        return StoryStrip(Mock(stats_ban_marks=[]), Mock())

    @staticmethod
    def get_transfers():
        """Newest first, as the history."""

        rows = []

        for day, (username, country, hour) in enumerate((
            ("anna", "ES", 3), ("pol", "JP", 4), ("eva", "FR", 12), ("anna", "ES", 13), ("anna", "ES", 14)
        )):
            for number in range(2):
                moment = datetime(2026, 12, 25 - day, hour, 30 - number)
                rows.append(Transfer(
                    username=username, country=country, day=moment.toordinal(), weekday=moment.weekday(),
                    hours=hour // 2, is_song=True, artist="Snap!", genre=None, album=None, format=("FLAC", None),
                    size=1, song=f"/m/{number + 1:02} - Song {number}.flac", moment=moment.timestamp()))

        return rows

    def fill(self, strip, today=date(2026, 12, 26), is_up=True):

        statistics = Statistics([], {}, lambda _username: None)
        statistics.transfers = transfers = self.get_transfers()
        strip.fill(statistics, transfers, today, is_up, is_reading=False)

    def test_sentences(self):

        from pynicotine.gtkgui.sdstories import get_markup  # pylint: disable=import-outside-toplevel

        strip = self.create_strip()

        for is_up, num_stories in ((True, 6), (False, 5)):
            with self.subTest(is_up=is_up):
                self.fill(strip, is_up=is_up)
                self.assertEqual(len(strip.stories), num_stories)

                for story in strip.stories:
                    self.assertTrue(self.pango.parse_markup(get_markup(story.text), -1, "\0")[0])

        self.assertEqual(get_markup("a & \x01b\x02"), "a &amp; <span weight='600'>b</span>")

    def test_others_each_day_and_with_the_button(self):

        strip = self.create_strip()
        self.fill(strip)
        first = strip.shown
        self.assertEqual(len(first), 3)
        self.assertTrue(strip.more_button.get_visible())

        strip.more_button.emit("clicked")
        second = strip.shown
        self.assertEqual(set(first) | set(second), set(strip.stories))

        # The next day begins where this one ended
        other_strip = self.create_strip()
        self.fill(other_strip, today=date(2026, 12, 27))
        self.assertEqual(other_strip.shown, second)

    def test_what_a_click_opens(self):

        strip = self.create_strip()
        self.fill(strip)
        opened = []

        for story in strip.stories:
            strip.own_profile.reset_mock()
            tile = strip._create_tile(story)

            if not isinstance(tile, self.gtk.Button):
                opened.append(None)
                continue

            tile.emit("clicked")
            opened.append("folder" if strip.own_profile.show_folder.called else "user")

        # The song, the one who comes back, the artist, the night, the visit and the country
        self.assertEqual(opened, ["folder", "user", None, None, "user", "user"])

    def test_the_same_ones_on_your_profile(self):
        """One under the other, only as many as there's room for, and none when nobody came."""

        from pynicotine.gtkgui.sdstories import StoryList  # pylint: disable=import-outside-toplevel

        strip = self.create_strip()
        self.fill(strip)

        for has_click in (True, False):
            with self.subTest(has_click=has_click):
                story_list = StoryList(Mock(stats_ban_marks=[]), Mock(), has_click)
                self.fill(story_list)
                self.assertEqual(story_list.shown, strip.shown)
                self.assertEqual([story_list.show_more() for _index in range(4)], [True, True, True, False])
                tiles = list(story_list.widget)[1:]
                self.assertEqual(len(tiles), 3)
                self.assertEqual(any(isinstance(tile, self.gtk.Button) for tile in tiles), has_click)

        story_list = StoryList(Mock(stats_ban_marks=[]), Mock())
        story_list.fill(Statistics([], {}, lambda _username: None), [], date(2026, 12, 26), True, is_reading=False)
        self.assertFalse(story_list.show_more())

    def test_no_marks_of_banned_users_stay_behind(self):

        strip = self.create_strip()

        for _index in range(4):
            self.fill(strip)
            strip.more_button.emit("clicked")

        shown_users = [story for story in strip.shown if story.username is not None and not story.folder_paths]
        self.assertEqual(len(strip.own_profile.stats_ban_marks), len(shown_users))

    def test_no_facts_have_a_height(self):

        from pynicotine.gtkgui.sdstatspage import FactStrip  # pylint: disable=import-outside-toplevel

        strip = FactStrip()
        strip.set_facts([])

        for width in (100, 400, 1288):
            with self.subTest(width=width):
                self.assertGreater(strip.get_card_height(width), 0)

    def test_no_hand_over_the_buttons_of_a_header(self):
        """The hand says the card can be dragged: not over its "…", nor over what the card adds, greyed out or not."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdboard import BoardCard  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdboard import CardShape  # pylint: disable=import-outside-toplevel

        card = BoardCard("albums", CardShape("music"), Gtk.Box())
        arrows = Gtk.Box()
        arrows.append(Gtk.Button(sensitive=False))
        card.add_controls(arrows)
        card.set_can_move(True)

        self.assertIsNotNone(card.header.get_cursor())
        self.assertEqual(card.controls, [card.menu_button, arrows])

        for control in card.controls:
            self.assertEqual(control.get_cursor().get_name(), "default")
