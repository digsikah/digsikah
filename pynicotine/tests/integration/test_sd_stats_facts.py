# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

# pylint: disable=protected-access

import os

from datetime import date
from datetime import datetime
from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.sdartistplaces import ArtistPlace
from pynicotine.sdstats import Album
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

    def test_far_away(self):
        """An unusual one, the distances and never who took it. Nothing of distances while your country isn't known."""

        from pynicotine.gtkgui import sdstories  # pylint: disable=import-outside-toplevel

        transfers = []

        for number in range(40):
            username, country, genre, num_songs = f"user{number}", "US", "House", 1

            if number == 7:
                username, country, genre, num_songs = "ola_nordmann", "NO", "Cumbia", 9
            elif number == 8:
                username, country = "kiwi", "NZ"

            for song in range(num_songs):
                transfers.append(Transfer(
                    username=username, country=country, day=739000 - number, weekday=0, hours=6, is_song=True,
                    artist="Tremenda Jauría", genre=genre, album=("one", "x"), format=("FLAC", None), size=1,
                    song=f"/m/{genre}/{song}.flac", moment=(739000 - number) * 86400.0 + song))

        def get_texts(own_country, is_reading=False, places=None):
            strip = self.create_strip()
            statistics = Statistics([], {}, lambda _username: None)
            statistics.transfers = transfers
            statistics.albums = {("one", "x"): Mock(year=None)}

            with patch.object(sdstories, "get_user_country", return_value=own_country), \
                    patch.object(sdstories, "core", Mock()), \
                    patch.object(sdstories, "get_places", return_value=places or {}), \
                    patch.object(sdstories, "get_country_name", lambda country: country):
                strip.fill(statistics, transfers, date(2024, 4, 30), True, is_reading)

            return [story.text.replace("\x01", "").replace("\x02", "") for story in strip.stories]

        texts = get_texts("ES")
        unusual = [text for text in texts if "Cumbia" in text]
        self.assertEqual(unusual, ["Destination: NO. Someone took 1\xa0album: Tremenda Jauría (Cumbia)"])
        self.assertTrue(any("NZ" in text and "19,900\xa0km" in text for text in texts), texts)
        self.assertTrue(any("around the world" in text for text in texts), texts)

        for city, origin in (("Madrid", "Madrid"), ("", "ES")):
            texts = get_texts("ES", places={"tremenda jauria": ArtistPlace("ES", city)})
            self.assertIn(
                f"Departure: {origin}. Arrival: NO. 1\xa0album: Tremenda Jauría (Cumbia)", texts)

        # From there: it's a way back, not a trip abroad
        texts = get_texts("ES", places={"tremenda jauria": ArtistPlace("NO")})
        self.assertIn("Back home: NO. Someone took 1\xa0album: Tremenda Jauría (Cumbia)", texts)
        self.assertFalse(any("Destination: NO" in text or "Departure" in text for text in texts))

        self.assertFalse(any("km" in text for text in get_texts(None)))
        self.assertFalse(any("Cumbia" in text for text in get_texts("ES", is_reading=True)))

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

    def test_glimpse_on_your_profile(self):
        """What people want most only once there's enough to compare, and each piece opens its own place."""

        from pynicotine.gtkgui.sdglimpse import get_top_artists  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdglimpse import get_top_countries  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdglimpse import Glimpse  # pylint: disable=import-outside-toplevel

        statistics = Statistics([], {}, lambda _username: None)
        transfers = [transfer._replace(username=username, artist=artist, country=country)
                     for transfer, (artist, username, country) in zip(self.get_transfers(), (
                         ("a", "anna", "ES"), ("a", "pol", "JP"), ("a", "eva", "ES"), ("b", "anna", "ES"),
                         ("b", "pol", "JP"), ("c", "eva", "ES")))]

        self.assertEqual(get_top_artists([]), [])
        self.assertEqual(get_top_artists(transfers[:5]), [])   # only two artists
        self.assertEqual(get_top_artists(transfers[1:]), [])   # two users took the first one
        self.assertEqual([(count.key, len(count.usernames)) for count in get_top_artists(transfers)],
                         [("a", 3), ("b", 2), ("c", 1)])
        self.assertEqual(get_top_countries(transfers), [("ES", 2), ("JP", 1)])

        def get_buttons(widget):

            buttons = [widget] if isinstance(widget, self.gtk.Button) else []

            for child in widget:
                buttons += get_buttons(child)

            return buttons

        numbers = [{}, {}, {"card_id": "users"}, {"card_id": "map"}, {"card_id": "map"}]
        artists = [{"filters": {"artist": artist}} for artist in "abc"]
        nowhere = [transfer._replace(country=None) for transfer in transfers]

        for shown, places in (
            (transfers, numbers + artists), (transfers[:5], numbers), (nowhere, numbers[:3] + artists)
        ):
            on_open = Mock()

            for button in get_buttons(Glimpse(statistics, shown, Mock(), on_open)):
                button.emit("clicked")

            self.assertEqual([call.kwargs for call in on_open.call_args_list], places)

        self.assertEqual(get_buttons(Glimpse(statistics, transfers, Mock())), [])

    def test_glimpse_with_downloads(self):
        """With nothing uploaded yet, what you've downloaded, and both while there's little to say of your uploads."""

        from pynicotine.gtkgui.sdglimpse import Glimpse  # pylint: disable=import-outside-toplevel

        statistics = Statistics([], {}, lambda _username: None)
        transfers = [transfer._replace(username=username, artist=artist, country="ES")
                     for transfer, (artist, username) in zip(self.get_transfers(), (
                         ("a", "anna"), ("a", "pol"), ("a", "eva"), ("b", "anna"), ("b", "pol"), ("c", "eva")))]
        nowhere = [transfer._replace(country=None) for transfer in transfers[:1]]

        def get_rows(uploads, downloads):

            self.on_open = Mock()
            glimpse = Glimpse(statistics, uploads, Mock(), self.on_open, downloads)
            return [list(row) for row in glimpse if row.has_css_class("sd-glimpse-numbers")]

        rows = get_rows([], transfers)
        self.assertEqual([len(row) for row in rows], [5])

        for button in rows[0]:
            button.emit("clicked")

        self.assertEqual([call.kwargs for call in self.on_open.call_args_list], [
            {"direction": "down"}, {"direction": "down"}, {"direction": "down", "card_id": "users"},
            {"direction": "down", "card_id": "map"}, {"direction": "down", "card_id": "map"}])

        # Both rows have the same columns, also when a country isn't known
        rows = get_rows(nowhere, transfers)
        self.assertEqual([len(row) for row in rows], [5, 5])

        # Once there are artists to tell, only your uploads
        self.assertEqual(len(get_rows(transfers, transfers)), 1)

    def test_glimpse_countries_are_never_cut(self):
        """Always the three of them: with their name, with a shorter one or, if there's no room, the flags alone."""

        from pynicotine.gtkgui.sdglimpse import CountryList  # pylint: disable=import-outside-toplevel

        with patch("pynicotine.gtkgui.sdglimpse.get_country_name", lambda country: f"The country of {country}"):
            countries = CountryList([("US", 4), ("NL", 3), ("ES", 2), ("CO", 1)])

        height = countries.measure(self.gtk.Orientation.VERTICAL, -1)[1]
        widths = [line.measure(self.gtk.Orientation.HORIZONTAL, -1)[1] for line in countries.lines]
        self.assertEqual(widths, sorted(set(widths), reverse=True))
        self.assertEqual([len(list(line)) for line in countries.lines], [3, 3, 3])

        for width, shown in ((widths[0], 0), (widths[0] - 1, 1), (widths[1], 1), (widths[1] - 1, 2), (widths[2], 2)):
            countries.allocate(width, height, -1, None)
            self.assertEqual([line.get_child_visible() for line in countries.lines],
                             [index == shown for index in range(3)])

        for line in countries.lines:
            for piece in line:
                self.assertTrue(piece.get_tooltip_text())

        self.assertEqual(CountryList([]).measure(self.gtk.Orientation.HORIZONTAL, -1)[1], 0)

    def test_glimpse_artist_without_a_picture_has_a_cover(self):

        from pynicotine.gtkgui.sdglimpse import ArtistPhoto  # pylint: disable=import-outside-toplevel

        asked = []

        class Loader:
            @staticmethod
            def get(key, _album, callback):
                asked.append(key)
                callback(None)

        photo = ArtistPhoto(118)
        photo.show_artist("Snap!", (("a", "snap!"), Album("a", "Snap!", False, (), "")), Loader())
        photo.show_artist("Snap!", None, Loader())

        # The picture, the cover and then the picture alone
        self.assertEqual(len(asked), 3)
        self.assertEqual(asked[1], ("a", "snap!"))
        self.assertEqual(asked[2], asked[0])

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

    def test_size_of_what_facts_say(self):
        """Large, and all of them smaller when one wouldn't fit or has nothing to tell."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdstatspage import Fact  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdstatspage import FactStrip  # pylint: disable=import-outside-toplevel

        strip = FactStrip()
        window = Gtk.Window(child=strip)
        self.addCleanup(window.destroy)

        for title, width, is_note, is_large in (
            ("571", 1288, False, True), ("571", 820, False, True), ("571", 1288, True, False),
            ("Donnerstag, 24. Sept.", 1288, False, True), ("Donnerstag, 24. Sept.", 820, False, False)
        ):
            with self.subTest(title=title, width=width, is_note=is_note):
                facts = [Fact("sd-prohibited-symbolic", "Caption", text, "Text", is_note=is_note)
                         for text in ("1", "2", "3", title)]
                strip.set_card_size(width * get_ui_scale(), 0)
                strip.set_facts([strip.create_tile(fact) for fact in facts])
                titles = [tile.sd_title for tile in strip.grid.tiles]

                self.assertEqual({label.has_css_class("sd-large-strong") for label in titles}, {is_large})
                self.assertEqual({label.has_css_class("sd-box-title") for label in titles}, {not is_large})
                self.assertEqual(strip.get_card_height(width * get_ui_scale()),
                                 round((80 if is_note else 88) * get_ui_scale()))

    def test_short_form_of_what_facts_say(self):
        """The whole month where there is room, and its short name before all of them get smaller. And back again."""

        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdstatspage import Fact  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdstatspage import FactStrip  # pylint: disable=import-outside-toplevel

        strip = FactStrip()
        window = Gtk.Window(child=strip)
        self.addCleanup(window.destroy)

        whole, short = ("Donnerstag, 24. September", "Text"), ("Donnerstag, 24. Sept.", "Text")
        long_text, short_text = ("Els dimarts a la tarda", "84 fitxers en total, de 16 a 18 h"), ("Dimarts", "84")
        strip.set_card_size(1288 * get_ui_scale(), 0)
        strip.set_facts([strip.create_tile(fact) for fact in (
            Fact("sd-prohibited-symbolic", "Caption", *whole, short=short),
            Fact("sd-prohibited-symbolic", "Caption", *long_text, short=short_text),
            Fact("sd-prohibited-symbolic", "Caption", "571", "Text"),
            Fact("sd-prohibited-symbolic", "Caption", "571", "Text"))])

        for width, forms, is_large in (
            (1288, (whole, long_text), True), (900, (short, short_text), True), (820, (short, short_text), False),
            (1288, (whole, long_text), True)
        ):
            with self.subTest(width=width):
                strip.set_card_size(width * get_ui_scale(), 0)
                titles = [tile.sd_title for tile in strip.grid.tiles]

                self.assertEqual(
                    tuple((title.get_text(), title.sd_text_label.get_text()) for title in titles[:2]), forms)
                self.assertEqual({title.has_css_class("sd-large-strong") for title in titles}, {is_large})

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
