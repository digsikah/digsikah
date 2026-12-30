# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import tempfile

from unittest import skipIf
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class PlayerTest(TestCase):

    def test_the_songs_bar_does_not_depend_on_the_title(self):
        """Whatever the title, the bar starts at the same point and is as long, and the title keeps at least the width
        it had. On a wide window the title gets more room."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TITLE_NARROW_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TITLE_PADDING  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TITLE_WIDTH  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import TitleRow  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        scale = get_ui_scale()

        for window_width, title_width in ((700, TITLE_NARROW_WIDTH), (1500, TITLE_WIDTH)):
            places = set()

            for title in ("Time", "A very long title of a symphony with all its movements, " * 4):
                with self.subTest(window_width=window_width, title=title[:10]):
                    label = Gtk.Label(label=title, xalign=0, ellipsize=3)
                    song_bar = Gtk.Scale(hexpand=True, draw_value=False)
                    window = Gtk.Window(default_width=int(window_width * scale), default_height=100,
                                        child=TitleRow(label, song_bar))
                    window.present()
                    done = []
                    GLib.timeout_add(250, done.append, True)

                    while not done:
                        GLib.MainContext.default().iteration(True)

                    _is_ok, bounds = song_bar.compute_bounds(window.get_child())
                    places.add((bounds.get_x(), bounds.get_width()))
                    room = int(title_width * scale) + 2 * round(TITLE_PADDING * scale)

                    if title == "Time":
                        # What is clicked is as wide as the text
                        self.assertLess(label.get_width(), room / 2)
                    else:
                        self.assertEqual(label.get_width(), room)

                    self.assertGreater(bounds.get_width(), 0)
                    window.destroy()

            self.assertEqual(len(places), 1)

    def test_the_player_goes_under_a_page_that_covers_the_sections(self):
        """A song started from "Your collection" can be paused there: the player isn't left under the page."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        section_box, status_bar, overlay_box = Gtk.Box(), Gtk.Box(), Gtk.Box()
        content = Gtk.Box()
        section_box.append(content)
        section_box.append(status_bar)
        player = MiniPlayer.__new__(MiniPlayer)
        player.player_bar = Gtk.Box()
        player._status_bar = status_bar  # pylint: disable=protected-access

        player.place(None)
        self.assertEqual(content.get_next_sibling(), player.player_bar)

        player.place(overlay_box, has_page_margin=True)
        self.assertEqual(player.player_bar.get_parent(), overlay_box)
        self.assertFalse(player.player_bar.has_css_class("sd-player-under-page"))

        player.place(overlay_box)
        self.assertTrue(player.player_bar.has_css_class("sd-player-under-page"))

        player.place(None)
        self.assertEqual(player.player_bar.get_next_sibling(), status_bar)
        self.assertFalse(player.player_bar.has_css_class("sd-player-under-page"))

    def test_previous_and_next(self):
        """Through an album or a list of loose songs, and without one, through the folder. Only an album goes on by
        itself, and Previous starts the song again when it's well into it."""

        # pylint: disable=import-outside-toplevel,protected-access
        import gi
        gi.require_version("Gtk", "4.0")
        from pynicotine.config import config
        from pynicotine.gtkgui import sdplayer

        played = []
        player = sdplayer.MiniPlayer.__new__(sdplayer.MiniPlayer)
        player.play_file = lambda file_path, queue=(), goes_on=True, step=0: played.append((file_path, goes_on))
        backend = Mock()

        with (patch.dict(config.sections["souldigger"], {"player_end": "stop"}),
              patch.object(sdplayer.sdaudio, "get_backend", lambda: backend)):
            player.queue, player.goes_on = ("a", "b", "c"), True
            player.file_path = "b"
            backend.get_position.return_value = 1
            player.on_next()
            player.on_previous()
            backend.get_position.return_value = 40
            player.on_previous()
            self.assertEqual(played, [("c", True), ("a", True), ("b", True)])
            self.assertEqual(player._get_file_after_end(), "c")

            player.goes_on = False
            self.assertIsNone(player._get_file_after_end())

            player.file_path = "c"
            player.on_next()
            self.assertEqual(len(played), 3)

            with tempfile.TemporaryDirectory() as folder_path:
                file_paths = [os.path.join(folder_path, name) for name in ("1.mp3", "2.flac", "3.mp3")]

                for file_path in [*file_paths, os.path.join(folder_path, "cover.jpg")]:
                    with open(file_path, "wb"):
                        pass

                player.queue, player.file_path = (), file_paths[1]
                self.assertEqual([player._get_file(-1), player._get_file(1)], [file_paths[0], file_paths[2]])
                player.file_path = file_paths[2]
                self.assertIsNone(player._get_file(1))

    def test_shuffled_songs_play_once_each_and_go_back(self):

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        player = MiniPlayer.__new__(MiniPlayer)
        player.queue = tuple(f"{number}.flac" for number in range(20))
        player.goes_on = False
        player.file_path = "7.flac"

        with patch.dict(config.sections["souldigger"], {"player_shuffle": True, "player_end": "stop"}):
            player._update_order()  # pylint: disable=protected-access
            order = player.order
            self.assertEqual(order[0], "7.flac")
            self.assertEqual(sorted(order), sorted(player.queue))
            self.assertEqual(player.get_next_files(), order[1:])

            # Other songs go on, and the order stays as you go through it
            self.assertEqual(player._get_file_after_end(), order[1])  # pylint: disable=protected-access
            player.file_path = order[1]
            player._update_order()  # pylint: disable=protected-access
            self.assertEqual(player.order, order)
            self.assertEqual(player._get_file(-1), "7.flac")  # pylint: disable=protected-access

        with patch.dict(config.sections["souldigger"], {"player_shuffle": False, "player_end": "stop"}):
            self.assertEqual(player.get_next_files(), player.queue[int(order[1][:-5]) + 1:])
            self.assertIsNone(player._get_file_after_end())  # pylint: disable=protected-access

    def test_similar_music_after_what_you_chose(self):
        """In the last song, others like it come next, and they go away if it's turned off."""

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine.config import config
        from pynicotine.gtkgui import sdplayer

        player = sdplayer.MiniPlayer.__new__(sdplayer.MiniPlayer)
        player.window, player._last_state, player.is_failed = Mock(), None, False
        page = player.window.sd_users.own_profile.collection_page
        page.load_items.return_value = True
        page.get_all_songs.return_value = ((), ())
        player._update_next_files = Mock()
        player.queue = player.given_queue = ("a", "b")
        player.added, player.goes_on, player.file_path = (), True, "a"
        options = {"player_shuffle": False, "player_end": "stop", "player_similar": True}

        with (patch.dict(config.sections["souldigger"], options),
              patch.object(sdplayer, "pick_similar", lambda *_args: ("x", "y"))):
            # There's still one of yours
            player._add_similar()
            self.assertEqual(player.get_next_files(), ("b",))
            self.assertFalse(player.is_similar_next())

            player.file_path = "b"
            self.assertEqual(player._get_file_after_end(), "x")
            self.assertEqual(player.get_next_files(), ("x", "y"))
            self.assertTrue(player.is_similar_next())

            # What you put at the end comes before them, in the order you put it
            player.add_files(("c",), is_next=False)
            player.add_files(("y", "d"), is_next=False)
            self.assertEqual(player.get_next_files(), ("c", "y", "d", "x"))
            self.assertFalse(player.is_similar_next())

            # Shuffled, they still come after yours
            config.sections["souldigger"]["player_shuffle"] = True
            player._update_order()
            self.assertEqual(player.order[-1], "x")
            config.sections["souldigger"]["player_shuffle"] = False

            config.sections["souldigger"]["player_similar"] = False
            player.update_similar()
            self.assertEqual(player.get_next_files(), ("c", "y", "d"))

            # A song that you play alone stops
            config.sections["souldigger"]["player_similar"] = True
            player.queue, player.goes_on, player.similar = ("b",), False, ()
            player.update_similar()
            self.assertEqual(player.get_next_files(), ())

    def test_the_next_song_does_not_wait_for_the_end(self):

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine import sdaudio
        from pynicotine.gtkgui.sdplayer import FADE_TIME, MiniPlayer, SongInfo
        from pynicotine.sdsleep import SleepTimer, SONG

        player = MiniPlayer.__new__(MiniPlayer)
        player.sleep, player._seek_id, player.queue, player.goes_on = SleepTimer(), None, ("a", "b"), True
        player._tag_duration = 200
        player._get_file_after_end = lambda: "b"
        player.play_file, player._open_file = Mock(), Mock()
        player.file_path, player.info, player._album_paths = "a", SongInfo("A", album="X", number=1), (None, False)
        backend = Mock(**{"take_moved.return_value": None, "get_duration.return_value": 200})

        def go_on(transition, position, state=sdaudio.PLAYING):
            player.get_transition = lambda: transition
            backend.get_position.return_value = position
            backend.set_next.reset_mock()
            return player._go_on(backend, state)

        self.assertFalse(go_on("pause", 199))
        backend.set_next.assert_not_called()

        # A bar that was moved before doesn't change anything
        player._seek_value = 180
        self.assertFalse(go_on("seamless", 100))
        backend.set_next.assert_called_once_with(None, 0, False)
        self.assertFalse(go_on("seamless", 190))
        backend.set_next.assert_called_once_with("b", 0, False)

        # While it's being moved, it isn't known where the song will be
        player._seek_id = 1
        self.assertFalse(go_on("seamless", 190))
        backend.set_next.assert_not_called()
        player._seek_id = None

        # In another song already
        backend.take_moved.return_value = "b"
        self.assertTrue(go_on("seamless", 0))
        player._open_file.assert_called_once_with("b", ("a", "b"), True, step=1, is_sounding=True)
        backend.take_moved.return_value = None

        self.assertFalse(go_on("fade", 197, sdaudio.PAUSED))
        backend.set_next.assert_not_called()
        with patch("pynicotine.gtkgui.sdplayer.read_song_info", return_value=SongInfo("B", album="X", number=2)):
            self.assertFalse(go_on("fade", 190))

        backend.set_next.assert_called_once_with("b", FADE_TIME, True)

        # Two songs that aren't together in their album
        for info in (SongInfo("B", album="X", number=3), SongInfo("B", album="Y", number=2), SongInfo("B")):
            player._album_paths = None, False

            with patch("pynicotine.gtkgui.sdplayer.read_song_info", return_value=info):
                go_on("fade", 190)

            backend.set_next.assert_called_once_with("b", FADE_TIME, False)

        # Too short for that
        player._tag_duration = 15
        self.assertFalse(go_on("fade", 12))
        backend.set_next.assert_called_once_with(None, 0, False)
        player._tag_duration = 200

        # It stops when the song ends
        player.sleep.set(SONG)
        self.assertFalse(go_on("fade", 196))
        self.assertFalse(go_on("seamless", 196))
        backend.set_next.assert_called_once_with(None, 0, False)

    def test_sleep_timer_pauses_the_song(self):
        """When the time is over it's paused, and only then the volume comes back. Or nothing comes after the song."""

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine import sdaudio
        from pynicotine.gtkgui.sdplayer import MiniPlayer
        from pynicotine.sdsleep import OFF, SleepTimer, SONG

        now = [0]
        player, backend = MiniPlayer.__new__(MiniPlayer), Mock()
        player.sleep, player._is_silenced, player.muted = SleepTimer(lambda: now[0]), False, False
        player.volume_scale = Mock(**{"get_value.return_value": 80})
        player._tell_file = Mock()

        player.sleep.set("15")
        self.assertFalse(player._update_sleep(backend, sdaudio.PLAYING))
        backend.set_volume.assert_not_called()

        now[0] = 15 * 60 - 5
        self.assertFalse(player._update_sleep(backend, sdaudio.PLAYING))
        backend.set_volume.assert_called_once_with(0.4)

        now[0] = 15 * 60
        self.assertTrue(player._update_sleep(backend, sdaudio.PLAYING))
        self.assertEqual([call[0] for call in backend.method_calls], ["set_volume", "pause"])
        self.assertFalse(player.sleep.is_on)

        self.assertFalse(player._update_sleep(backend, sdaudio.PAUSED))
        backend.set_volume.assert_called_with(0.8)

        self.assertFalse(player._sleep_after_song())
        player.sleep.set(SONG)
        self.assertTrue(player._sleep_after_song())
        self.assertEqual(player.sleep.choice, OFF)

    def test_the_button_does_what_it_says(self):
        """While a song is being opened, which takes a while from a slow disk, it says "Pause"."""

        from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        for state, order in ((sdaudio.LOADING, "pause"), (sdaudio.PLAYING, "pause"), (sdaudio.PAUSED, "play")):
            with self.subTest(state=state):
                backend = Mock(**{"get_state.return_value": state})

                with patch.object(sdaudio, "get_backend", lambda backend=backend: backend):
                    MiniPlayer.toggle(Mock(**{"file_path": "song.mp3", "_get_state.return_value": state}))

                self.assertEqual([call[0] for call in backend.method_calls if call[0] in {"play", "pause"}], [order])

    def test_media_keys(self):
        """Play and Pause ask for one thing: pressed twice, they don't undo it."""

        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        player = MiniPlayer.__new__(MiniPlayer)
        player.toggle, player.on_next, player.on_previous = Mock(), Mock(), Mock()

        player.file_path = None
        player.on_media_key("play")
        player.toggle.assert_not_called()

        player.file_path = "1.flac"

        for button, is_playing, num_toggles in (
            ("play", True, 0), ("pause", True, 1), ("pause", False, 1), ("play", False, 2)
        ):
            player.is_playing = is_playing
            player.on_media_key(button)
            self.assertEqual(player.toggle.call_count, num_toggles)

        player.on_media_key("next")
        player.on_media_key("previous")
        player.on_next.assert_called_once()
        player.on_previous.assert_called_once()

    def test_the_bar_of_windows(self):
        """It goes where the bar of the player would, and never out of the song."""

        from pynicotine.gtkgui.sdplayer import MiniPlayer  # pylint: disable=import-outside-toplevel

        player = MiniPlayer.__new__(MiniPlayer)
        player.on_seek, player._set_position = Mock(return_value=False), Mock()
        player._duration, player.is_failed = 200, False

        player.file_path = None
        player.on_media_seek(90)
        player.on_seek.assert_not_called()

        player.file_path = "1.flac"

        for asked, wanted in ((90, 90), (500, 200), (-3, 0)):
            player.on_media_seek(asked)
            player.on_seek.assert_called_with(None, None, wanted)

    def test_the_line_under_the_title_repeats_no_name(self):
        """Artist and album, without the format. The album only when it says something new, also in the window."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from pynicotine.gtkgui.sdplayer import SongInfo  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdplayerwindow import get_info_parts  # pylint: disable=import-outside-toplevel

        file_path = os.path.join("music", "Tapes", "03.flac")

        for title, artist, album, details, window_album in (
            ("Fuego", "Omar Montes", "Fuego", "Omar Montes", ""),
            ("Fuego", "Omar Montes", "FUEGO", "Omar Montes", ""),
            ("Doo Wop", "Lauryn Hill", "The Miseducation", "Lauryn Hill · The Miseducation", "The Miseducation"),
            ("Buddy Holly", "Weezer", "Weezer", "Weezer", ""),
            ("Song", "Artist", "", "Artist", ""),
            ("Song", "", "Album", "Album", "Album"),
            ("03", "", "", "Tapes", "")
        ):
            with self.subTest(title=title, artist=artist, album=album):
                info = SongInfo(title, artist=artist, album=album, year="2019")
                self.assertEqual(info.get_details(file_path), details)
                self.assertEqual(get_info_parts(file_path, info)[:2], (window_album, "2019"))

    def test_the_line_of_the_window_drops_whole_pieces(self):
        """The kHz first, then the year. The album is only cut when it doesn't fit with the format alone."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

        if not Gtk.init_check():
            self.skipTest("No display")

        from pynicotine.gtkgui.sdplayerwindow import InfoLine  # pylint: disable=import-outside-toplevel

        quality = "FLAC 16-bit · 44.1 kHz"
        line = InfoLine(0)

        def get_width(text):
            return line.album_label.create_pango_layout(text).get_pixel_size()[0]

        whole = f"Album · 1998 · {quality}"

        with patch("pynicotine.gtkgui.sdplayerwindow.get_ui_scale", return_value=1):
            for shown in (whole, "Album · 1998 · FLAC 16-bit", "Album · FLAC 16-bit"):
                line.width = get_width(shown)
                line.show_parts("Album", "1998", quality)
                self.assertEqual(line.album_label.get_text() + line.rest_label.get_text(), shown)
                self.assertEqual(line.get_tooltip_text(), None if shown == whole else whole)

            line.width = get_width("Album · FLAC 16-bit") - 1
            line.show_parts("Album", "1998", quality)
            self.assertEqual(line.rest_label.get_text(), " · FLAC 16-bit")
            self.assertEqual(line.get_tooltip_text(), whole)

            line.show_text("It can't be played")
            self.assertFalse(line.rest_label.get_visible())

    def test_the_time_left_is_next_to_the_moon(self):
        """Over the list it's next to the title, with how many songs there are under it. Off, there's only the moon."""

        songs = self._create_songs(2)
        player = self._play(songs, broken=())

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine.gtkgui import sdplayerwindow
        from pynicotine.sdsleep import OFF, SONG

        sdplayerwindow.config.sections["souldigger"]["player_waveform"] = False
        window = sdplayerwindow.PlayerWindow(player, Mock(), Mock())  # it goes with the player
        player.window_view, now = window, [0]
        player.sleep._get_time = lambda: now[0]
        label, button = window.sleep_label, window.sleep_button

        for is_list in (False, True):
            with self.subTest(is_list=is_list):
                window.show_list(is_list)
                off_box = window.window_buttons if is_list else window.sleep_box
                self.assertEqual((label.get_visible(), button.get_parent()), (False, off_box))

                player.set_sleep("15")
                self.assertEqual((label.get_text(), label.get_visible()), ("15 min", True))
                self.assertEqual(button.get_parent(), window.sleep_title_box if is_list else window.sleep_box)
                self.assertTrue(window.count_label.get_visible())

                now[0] += 14 * 60 + 40
                player._update()
                self.assertEqual(label.get_text(), "1 min")

                # When the song ends: what's left of it, if it's known
                player.set_sleep(SONG)
                player._duration, player._position = 246, 60
                window.update_sleep_time()
                self.assertEqual(label.get_text(), "4 min")
                player._duration = None
                window.update_sleep_time()
                self.assertFalse(label.get_visible())

                player.set_sleep(OFF)
                self.assertFalse(button.has_css_class("sd-timed"))
                self.assertEqual(button.get_parent(), off_box)
                self.assertTrue(window.count_label.get_visible())

    def test_all_that_is_under_the_cover_comes_with_it(self):
        """The picture that travels with the cover has the texts and the buttons, on a colour with no holes."""

        player = self._play(self._create_songs(1), broken=())

        # pylint: disable=import-outside-toplevel,protected-access
        from gi.repository import GLib
        from pynicotine.gtkgui import sdplayerwindow

        sdplayerwindow.config.sections["souldigger"]["player_waveform"] = False
        window = sdplayerwindow.PlayerWindow(player, Mock(), Mock())
        self.addCleanup(window.destroy)
        self.assertFalse(window._is_painted())
        window.widget.present()
        done = []
        GLib.timeout_add(300, done.append, True)

        while not done:
            GLib.MainContext.default().iteration(True)

        self.assertTrue(window._is_painted())
        panel = window._get_panel()
        picture, scale = panel.picture, window.widget.get_scale_factor()
        under = window.body.get_height() - window.cover.get_height()

        if os.environ.get("SD_PANEL"):
            picture.savev(os.environ["SD_PANEL"], "png", [], [])

        self.assertGreater(under, 80)
        self.assertEqual(picture.get_width(), window.cover.get_width() * scale)
        self.assertEqual(picture.get_height() - panel.overlap, under * scale)

        data, stride = picture.read_pixel_bytes().get_data(), picture.get_rowstride()
        rows = [data[line * stride:line * stride + picture.get_width() * 4]
                for line in range(panel.overlap, picture.get_height())]
        # Without the style of Digsikah its colour isn't whole, but it's everywhere
        self.assertNotIn(0, {alpha for row in rows for alpha in row[3::4]})
        self.assertGreater(len({row[index:index + 4] for row in rows for index in range(0, len(row), 4)}), 10)

    def test_it_opens_with_the_colour_of_mica(self):
        """Windows takes a while to put Mica behind: until then it has its colour, that goes little by little."""

        player = self._play(self._create_songs(1), broken=())

        # pylint: disable=import-outside-toplevel,protected-access
        from gi.repository import GLib
        from pynicotine.gtkgui import sdplayerwindow

        def wait(is_done):

            timeout = []
            GLib.timeout_add(4000, timeout.append, True)

            while not is_done() and not timeout:
                GLib.MainContext.default().iteration(True)

            self.assertTrue(is_done())

        sdplayerwindow.config.sections["souldigger"]["player_waveform"] = False

        for has_mica in (False, True):
            with self.subTest(has_mica=has_mica):
                window = sdplayerwindow.PlayerWindow(player, Mock(), Mock())
                self.addCleanup(window.destroy)
                root = Mock()
                root.has_css_class.return_value = has_mica

                with patch.object(player.cover_button, "get_root", return_value=root, create=True):
                    window.present()

                self.assertEqual(window.body.colour is not None, has_mica)

                if has_mica:
                    wait(lambda window=window: not window._is_cloaked)
                    self.assertIsNotNone(window.body.colour)
                    self.assertFalse(window.body.is_going())
                    window.widget.add_css_class(sdplayerwindow.MICA_CLASS)
                    wait(window.body.is_going)
                    wait(lambda window=window: window.body.colour is None)

    def test_the_waveform_is_read_before_the_window_opens(self):
        """From when the pointer is over the button, so that it comes with the cover too."""

        songs = self._create_songs(2)
        player = self._play(songs, broken=())

        from pynicotine.gtkgui import sdplayerwindow  # pylint: disable=import-outside-toplevel

        sdplayerwindow.config.sections["souldigger"]["player_waveform"] = True

        with patch.object(sdplayerwindow.sdwaveform, "is_available", return_value=True), \
                patch.object(sdplayerwindow.sdwaveform.WaveformReader, "read") as read:
            player.on_cover_pointed()

        self.assertFalse(player.window_view.is_visible())
        self.assertEqual(read.call_args.args[0], tuple(songs))

    def test_the_waveform_is_between_two_lines(self):
        """With the usual bar there are none, and the window is as tall as before."""

        songs = self._create_songs(1)
        player = self._play(songs, broken=())

        from pynicotine.gtkgui import sdplayerwindow  # pylint: disable=import-outside-toplevel

        options = sdplayerwindow.config.sections["souldigger"]
        options["player_waveform"] = True
        heights = []

        with patch.object(sdplayerwindow.sdwaveform, "is_available", return_value=True):
            window = sdplayerwindow.PlayerWindow(player, Mock(), Mock())
            self.addCleanup(window.destroy)
            _first_line, last_line = window.waveform_lines

            for is_enabled in (True, False, True):
                options["player_waveform"] = is_enabled
                window.update_waveform()
                self.assertEqual([line.get_visible() for line in window.waveform_lines], [is_enabled] * 2)
                heights.append(window.widget.get_child().measure(1, -1)[1])

        self.assertGreater(heights[0], heights[1])
        self.assertEqual(heights[0], heights[2])
        # As much room over the last line as under it
        self.assertEqual(window.position_box.get_margin_bottom(), window.controls_box.get_margin_top())
        self.assertEqual(last_line.get_next_sibling(), window.controls_box)

    def test_a_song_that_is_gone_is_not_for_another_player(self):

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel

        backend = Mock()
        backend.get_state.return_value = sdaudio.FAILED

        with tempfile.NamedTemporaryFile(suffix=".flac") as file_handle, \
                patch.object(sdplayer.sdaudio, "get_backend", return_value=backend), \
                patch.object(sdplayer, "add_css_class"):

            for file_path, text in (
                (file_handle.name, "Digsikah can't play this file. Try your usual player."),
                (file_handle.name + "x", "This file isn't in its folder anymore.")
            ):
                player = Mock(file_path=file_path, is_failed=False, is_playing=False, _accel_label="Space",
                              failed_paths=set())
                player._get_state.return_value = sdaudio.FAILED
                player._skip_failed.return_value = False
                # pylint: disable=protected-access
                player._update_sleep.return_value = player._go_on.return_value = False
                sdplayer.MiniPlayer._update(player)  # pylint: disable=protected-access
                player.details_label.set_text.assert_called_once_with(text)

    def _play(self, songs, broken, first=0, step=1):
        """Plays the songs as an album, with these broken. Returns the player, still open."""

        import gi  # pylint: disable=import-outside-toplevel
        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel

        class Backend:
            """Says that it can't play a broken song as Windows does: when it's asked, not when it opens it."""

            file_path = None
            state = sdaudio.EMPTY
            position = 0

            def open(self, file_path):
                self.file_path = file_path
                self.state = sdaudio.FAILED if file_path in broken else sdaudio.PLAYING
                return True

            def close(self):
                self.state = sdaudio.EMPTY

            def get_state(self):
                return self.state

            def get_position(self):
                return self.position

            def __getattr__(self, _name):
                return Mock(return_value=None)

        self.backend = Backend()

        for patcher in (
            patch.dict(sdplayer.config.sections, {"souldigger": {
                "player_shuffle": False, "player_end": "stop", "player_volume": 70}}),
            patch.object(sdplayer.sdaudio, "get_backend", return_value=self.backend),
            patch.object(sdplayer.MiniPlayer, "_start_media_keys"),
            patch.object(sdplayer.MiniPlayer, "_give_equalizer"),
            patch.object(sdplayer.MiniPlayer, "_show_cover"),
            patch.object(sdplayer.MiniPlayer, "_update_title_button")
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        note_patcher = patch.object(sdplayer, "show_note")
        self.show_note = note_patcher.start()
        self.addCleanup(note_patcher.stop)
        player = sdplayer.MiniPlayer(Mock(notebook=None), Gtk.Box())
        self.addCleanup(player.close)
        player.play_file(songs[first], songs, step=step)
        return player

    def _create_songs(self, num_songs):

        folder = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(folder.cleanup)
        songs = [os.path.join(folder.name, f"{index:02}.flac") for index in range(num_songs)]

        for file_path in songs:
            with open(file_path, "wb"):
                pass

        return songs

    def test_a_song_that_cannot_be_played_is_skipped(self):

        songs = self._create_songs(5)
        os.remove(songs[2])
        player = self._play(songs, {songs[0]})

        # The first one of an album: nobody chose it
        self.assertEqual(player.file_path, songs[1])
        self.assertEqual(player.failed_paths, {songs[0]})
        self.show_note.assert_called_once()

        # One that isn't there anymore, when the one before ends
        from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
        self.backend.state = sdaudio.ENDED
        player._update()  # pylint: disable=protected-access
        self.assertEqual(player.file_path, songs[3])
        self.assertEqual(player.failed_paths, {songs[0], songs[2]})

        # Previous goes past it too, instead of coming back to the same song
        player.on_previous()
        self.assertEqual(player.file_path, songs[1])

        # Nothing before the first one: it stays there and says why
        player.on_previous()
        self.assertEqual(player.file_path, songs[0])
        self.assertTrue(player.is_failed)

    def test_a_song_you_chose_says_why_it_is_not_played(self):

        songs = self._create_songs(3)
        player = self._play(songs, {songs[1]}, first=1, step=0)
        self.assertEqual(player.file_path, songs[1])
        self.assertTrue(player.is_failed)
        self.assertEqual(player.failed_paths, {songs[1]})
        self.show_note.assert_not_called()

    def test_a_missing_disk_does_not_go_through_all_the_songs(self):

        from pynicotine.gtkgui.sdplayer import MAX_SKIPPED  # pylint: disable=import-outside-toplevel

        songs = self._create_songs(MAX_SKIPPED + 5)
        player = self._play(songs, set(songs))
        self.assertEqual(player.file_path, songs[MAX_SKIPPED])
        self.assertTrue(player.is_failed)

        # The mark goes when the song can be played again
        self.backend.open("another")
        player._update()  # pylint: disable=protected-access
        self.assertNotIn(songs[MAX_SKIPPED], player.failed_paths)

    def _end_song(self, player):

        from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel

        self.backend.state = sdaudio.ENDED
        player._update()  # pylint: disable=protected-access

    def test_songs_you_put_next_and_last(self):

        songs = self._create_songs(5)
        others = self._create_songs(3)
        player = self._play(songs, broken=())

        # The last one you put next is the first to come. One of the album is moved
        player.add_files([others[0]], is_next=True)
        player.add_files([songs[3]], is_next=True)
        player.add_files([others[1]], is_next=False)
        self.assertEqual(player.get_next_files(), (songs[3], others[0], songs[1], songs[2], songs[4], others[1]))

        # The one that plays can't come after itself
        self.assertFalse(player.can_add(songs[0]))
        self.assertIsNone(player.add_files([songs[0]], is_next=True))

        self._end_song(player)
        self.assertEqual(player.file_path, songs[3])
        player.on_previous()
        self.assertEqual(player.file_path, songs[0])
        player.on_next()

        # Another song of the same album: what you put next still comes next
        player.play_file(songs[2], songs)
        self.assertEqual(player.get_next_files(), (others[0], songs[4], others[1]))

        # Another list takes its place
        player.play_file(others[2], others)
        self.assertEqual((player.queue, player.added), (tuple(others), ()))

    def test_songs_you_put_next_when_shuffled(self):

        songs = self._create_songs(20)
        others = self._create_songs(2)
        player = self._play(songs, broken=())
        player.add_files(others, is_next=True)

        for is_shuffled in (True, False, True):
            player.set_shuffled(is_shuffled)
            self.assertEqual(player.get_next_files()[:2], tuple(others))
            self.assertEqual(len(set(player.get_next_files())), 21)

        player.on_next()
        player.set_shuffled(False)
        self.assertEqual(player.get_next_files()[0], others[1])

    def test_a_song_put_next_plays_though_the_rest_would_not(self):
        """A song of a folder, with the option of stopping at its end."""

        songs = self._create_songs(3)
        others = self._create_songs(2)
        player = self._play(songs, broken=())
        player.play_file(songs[0])
        player.add_files([others[0]], is_next=True)
        player.add_files([others[1]], is_next=False)

        for file_path in others:
            self._end_song(player)
            self.assertEqual(player.file_path, file_path)

        self._end_song(player)
        self.assertEqual(player.file_path, others[1])

        # Nothing comes after a song that ended
        self.assertFalse(player.can_add(songs[0]))

    def test_undo_of_songs_put_next(self):

        songs = self._create_songs(4)
        others = self._create_songs(2)
        player = self._play(songs, broken=())
        player.add_files([songs[2]], is_next=True)()
        self.assertEqual((player.queue, player.added), (tuple(songs), ()))

        # Too late for the one that has started already
        undo = player.add_files(others, is_next=True)
        player.on_next()
        undo()
        self.assertEqual(player.file_path, others[0])
        self.assertEqual(player.get_next_files(), tuple(songs[1:]))

    def test_a_song_is_taken_out_of_the_ones_that_come_next(self):

        songs = self._create_songs(5)
        player = self._play(songs, broken=())
        self.assertIsNone(player.take_out(songs[0]))

        undo = player.take_out(songs[2])
        self.assertEqual(player.get_next_files(), (songs[1], songs[3], songs[4]))
        undo()
        self.assertEqual(player.get_next_files(), tuple(songs[1:]))

        # Undone when the one it went after has been heard, and even the one after it
        for num_heard, expected in ((1, songs[2:]), (2, [songs[2], songs[4]])):
            player.play_file(songs[0], songs)
            undo = player.take_out(songs[2])

            for _index in range(num_heard):
                player.on_next()

            undo()
            self.assertEqual(player.get_next_files(), tuple(expected))
            player.play_file(self._create_songs(1)[0], ())

        # With another music in the player, there's nothing to put it back in
        player.play_file(songs[0], songs)
        undo = player.take_out(songs[2])
        others = self._create_songs(2)
        player.play_file(others[0], others)
        undo()
        self.assertEqual(player.queue, tuple(others))

        # Chosen in its album after taking it out, the album is whole again
        player.play_file(songs[0], songs)
        player.take_out(songs[2])
        player.play_file(songs[2], songs)
        self.assertEqual(player.get_next_files(), tuple(songs[3:]))

    def test_a_song_that_comes_next_is_moved(self):

        songs = self._create_songs(5)
        others = self._create_songs(2)
        player = self._play(songs, broken=())
        self.assertFalse(player.move_next(songs[1], 0))
        self.assertTrue(player.move_next(songs[4], 0))
        self.assertEqual(player.get_next_files(), (songs[4], songs[1], songs[2], songs[3]))

        # One put next goes before the one moved to the front, that stays before the rest
        player.add_files([others[0]], is_next=True)
        self.assertEqual(player.get_next_files()[:3], (others[0], songs[4], songs[1]))

        # Further down, it isn't one of those put next any more
        player.move_next(others[0], 3)
        self.assertEqual(player.added, (songs[4],))
        player.add_files([others[1]], is_next=True)
        self.assertEqual(player.get_next_files(), (others[1], songs[4], songs[1], songs[2], others[0], songs[3]))
        self.assertEqual(player.queue.index(player.file_path), 0)

    def test_shuffled_songs_are_moved_and_taken_out(self):

        songs = self._create_songs(8)
        player = self._play(songs, broken=())
        player.set_shuffled(True)
        next_files = list(player.get_next_files())
        undo = player.take_out(next_files[2])
        player.move_next(next_files[6], 1)
        expected = [next_files[i] for i in (0, 6, 1, 3, 4, 5)]
        self.assertEqual(player.get_next_files(), tuple(expected))
        undo()
        self.assertEqual(player.get_next_files(), tuple(next_files[i] for i in (0, 6, 1, 2, 3, 4, 5)))
        player.on_next()
        self.assertEqual(player.file_path, next_files[0])
        player.set_shuffled(False)

    def test_the_list_of_what_comes_next(self):
        """Only the rows that change are made again, and what's taken out can be put back there."""

        songs = self._create_songs(6)
        player = self._play(songs, broken=())
        player.covers = Mock()

        from pynicotine.gtkgui import sdplayerwindow  # pylint: disable=import-outside-toplevel

        sdplayerwindow.config.sections["souldigger"]["player_waveform"] = False
        window = sdplayerwindow.PlayerWindow(player, Mock(), Mock())
        self.addCleanup(window.destroy)
        changes = []
        window.next_files.connect("items-changed", lambda _files, *change: changes.append(change))

        def get_shown():
            return tuple(item.get_string() for item in window.next_files)

        for change, expected in (
            (lambda: player.move_next(songs[2], 3), (1, 3, 3)),
            (lambda: window.remove_song(songs[3]), (1, 1, 0)),
            (player.on_next, (0, 1, 0))
        ):
            changes.clear()
            change()
            window.update()
            self.assertEqual(get_shown(), player.get_next_files())
            self.assertEqual(changes, [expected])

        window.on_undo()
        window.update()
        self.assertIn(songs[3], get_shown())
        self.assertFalse(window.note.get_visible())

    def test_what_you_listen_to_is_written_down(self):

        songs = self._create_songs(2)
        player = self._play(songs, broken=())
        player.listening = Mock()
        self.backend.position = 1
        player._update()  # pylint: disable=protected-access
        player.listening.update.assert_called_once_with(1, None)

        player.on_next()
        path, _artist, title, _album = player.listening.start.call_args.args
        self.assertEqual((path, title), (songs[1], "01"))

        player.close()
        player.listening.stop.assert_called_once_with()

    def test_the_bar_goes_on_as_soon_as_the_song_is_where_it_was_moved(self):

        # pylint: disable=protected-access
        songs = self._create_songs(1)
        player = self._play(songs, broken=())
        player._tag_duration = 200
        player._times_logged = True
        self.backend.position = 20
        player._update()
        self.assertTrue(player.song_clock.is_running)

        # Dragging it: it's where the mouse is, whatever plays
        player.on_seek(None, None, 90)
        player._update()
        self.assertFalse(player.song_clock.is_running)
        self.assertAlmostEqual(player.song_clock.get_fraction(), 90 / 200)

        # The player hasn't got there yet
        from gi.repository import GLib  # pylint: disable=import-outside-toplevel
        GLib.source_remove(player._seek_id)
        player._apply_seek()
        self.backend.position = 20.5
        player._update()
        self.assertFalse(player.song_clock.is_running)
        self.assertAlmostEqual(player.song_clock.get_fraction(), 90 / 200)

        self.backend.position = 90.01
        player._update()
        self.assertTrue(player.song_clock.is_running)
        self.assertAlmostEqual(player.song_clock.get_fraction(), 90 / 200, places=3)

        player.close()
        self.assertFalse(player.song_clock.is_running)

    def test_a_double_click_on_the_song_that_plays_pauses_it(self):

        from pynicotine.gtkgui import sdopen  # pylint: disable=import-outside-toplevel

        songs = self._create_songs(2)
        window = Mock(sd_player=self._play(songs, broken=()))

        with patch.object(window.sd_player, "toggle") as toggle:
            self.assertFalse(sdopen.pause_playing(window, [songs[1]]))
            self.assertFalse(sdopen.pause_playing(window, songs))
            toggle.assert_not_called()
            self.assertTrue(sdopen.pause_playing(window, [songs[0]]))
            toggle.assert_called_once()
