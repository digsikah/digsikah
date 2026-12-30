# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_profile_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
SHARED_PATH = os.path.join(DATA_FOLDER_PATH, "Música")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class ProfileTest(TestCase):
    """What once closed the program, done in the real window."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(os.path.join(SHARED_PATH, "Artista", "Ñandú & «L'Àlbum» 🎵"), exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'profiletest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "profile.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_profile_probe", output_path,
                        SHARED_PATH, f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_nothing_closes_the_program(self):
        self.assertEqual(self.results["errors"], [])

    def test_album_added_from_the_folder_chooser(self):
        self.assertEqual([os.path.basename(path) for path in self.results["recommended"]],
                         ["Ñandú & «L'Àlbum» 🎵"])

    def test_long_profile_is_not_cut(self):
        self.assertGreaterEqual(self.results["box_height"], self.results["column_height"])

    def test_show_more_and_less(self):
        """A long text opens and folds, and stays as you left it when the card is built again."""

        short, whole = ["Show more", False], ["Show less", True]
        expected = [short, whole, whole, short, short]
        self.assertEqual(self.results["long_text"], {"someone": expected, "own": expected})

    def test_who_you_are_goes_over_your_music_when_there_is_no_room(self):
        self.assertEqual(self.results["columns"], {"1000": [False, 117], "960": [False, 109], "633": [True, 110]})

    def test_fits_in_half_a_small_screen(self):
        """Half of 1366 px, less the margins."""

        for page_id, width in self.results["min_widths"].items():
            with self.subTest(page=page_id):
                self.assertLessEqual(width, 640)

    def test_statistics_with_a_filter(self):
        self.assertEqual(self.results["filters"], [[3, 2], [2, 1], [3, 2], False])

    def test_statistics_never_stays_reading(self):
        self.assertEqual(self.results["reading"], [True, False, True, False, False])

    def test_a_filter_leaves_the_fun_facts_alone(self):
        self.assertEqual(self.results["facts"], [True, True])

    def test_activity_with_a_filter_that_leaves_nothing(self):
        """Only the total and the denied requests, without a best day."""
        self.assertEqual(self.results["activity"], [2, 4])

    def test_filters_are_chips(self):
        self.assertEqual(self.results["chips"], [[1, True], [3, True], False, [{}, False]])

    def test_first_filter_is_explained_once(self):
        self.assertEqual(self.results["filter_tip"], [True, True, True, False, ["stats-filters"], False])

    def test_each_direction_has_its_board(self):
        self.assertEqual(self.results["boards"], [
            ["latest", ["new_artists"]], ["music", []],
            ["latest", ["formats", "new_artists"]]])

    def test_selector_slides_as_the_page_changes(self):
        self.assertEqual(self.results["selector"], [["down", True], ["down", False]])

    def test_period(self):
        self.assertEqual(self.results["period"], ["7", "7", 3])

    def test_the_profile_leads_to_statistics(self):
        self.assertEqual(self.results["statistics_link"], ["stats", "profile"])

    def test_statistics_open_where_you_left_them(self):
        self.assertEqual(self.results["statistics_place"], ["stats", 120])

    def test_someones_profile_and_folders_take_turns_in_a_narrow_card(self):
        self.assertEqual(self.results["someone"], [[True, True, True], [True, False, True]])

    def test_recommended_albums_are_found_in_their_folders(self):

        untrue, wall = "Music\\Dub\\Burial\\Untrue (2007)", "Music\\Pink Floyd\\The Wall\\CD1"
        self.assertEqual(self.results["recommended_folders"],
                         [untrue, untrue, untrue, wall, wall, "Music\\B\\Live", None, None])

    def test_profile_is_edited_where_it_is_read(self):

        editing = self.results["editing"]
        self.assertEqual(editing["private"], ["Hi", 1])
        self.assertEqual(editing["joined"], ["Hi\nHouse lover", []])
        self.assertEqual(editing["escape"], "Hi\nHouse lover")
        self.assertEqual(editing["escape_page"], [True, False, "edit", False])
        self.assertEqual(editing["left"], ["Changed", False])
        self.assertEqual(editing["undo"], ["Hi\nHouse lover", "Hi\nHouse lover"])
        self.assertEqual(editing["city"], [True, "following", True])
        self.assertEqual(editing["unliked"], [["jazz"], False])
        self.assertEqual(editing["rules"], [["Two"], 1])
        self.assertEqual(editing["done"], [["Two", "Three"], "profile"])

    def test_title_has_the_air_of_the_first_row_of_a_section(self):
        self.assertEqual(self.results["title_air"], [12, 12])

    def test_private_statistics_only_say_so(self):
        """A line in the menu, with nothing to press: nothing of Statistics or of your collection is sent."""
        self.assertEqual(self.results["privacy"], [["Only you can see them"], True, False])

    def test_menu_of_a_card_moves_it(self):

        before, after, moved = self.results["move"]
        self.assertIn(before, (["Move left", False], ["Move up", False], ["Move Up", False]))
        self.assertIn(after, (["Move right", True], ["Move down", True], ["Move Down", True]))
        self.assertEqual(moved, [["decades", "genres"], True])

    def test_nothing_of_your_collection_reaches_the_others(self):
        """Neither in the card of Digsikah nor in the text of the other programs."""
        self.assertEqual(self.results["collection"], [False, False, "profile"])

    def test_boxes_that_are_not_edited_say_nothing(self):
        """Neither your collection nor your statistics say "Only you", in your profile or while you edit it."""
        self.assertEqual(self.results["only_you"], [0, 0])

    def test_done_takes_you_back_to_edit(self):
        """One or the other, never both, and with "Done" the focus returns to the pencil."""
        self.assertEqual(self.results["edit_buttons"], [True, False, False, True, True, False])

    def test_your_collection_as_covers(self):

        steps = self.results["collection_page"]
        self.assertEqual(steps["places"], ["2000–2009", "1980–1989"])
        self.assertEqual(steps["dividers"], ["1990–1999", "1980–1989", "1970–1979"])
        self.assertFalse(steps["gaps"])
        self.assertEqual(steps["back"], ["album", "Back to Your collection", "collection", True, "profile"])
        self.assertEqual(steps["found"], ["2", "0", "1", "1"])
        self.assertEqual(steps["from_profile"], ["album", "Back to your profile", "Title 7", "Title 7", "profile"])
        self.assertFalse(steps["not_an_album"])
        self.assertEqual(steps["profile_menu"], [True, False, 1])
        self.assertFalse(steps["empty"])

    def test_large_map(self):
        """What is shared there, Esc for all the countries again, and Back always to where you were."""

        steps = self.results["large_map"]
        self.assertEqual(steps["opened"], ["map", "ES", "Back to Statistics", {"ES": 2, "FR": 1}])
        self.assertEqual(steps["facts"], [
            "Genres", "House", "2 users", "Artists", "Artist 7", "2 users", "More details", "The first time", "Today",
            "Main decade", "1990–1999"])
        self.assertEqual(steps["escape"], [True, None, "map"])
        # Of all the files, also those of no known country, as in the small map
        self.assertEqual(steps["countries"][:4], ["Spain", "22%", "France", "11%"])
        self.assertEqual(steps["artist"], ["artist", "map", True, "JM"])
        self.assertEqual(steps["back"], ["stats", {"country": "ES"}])

    def test_card_of_the_large_map(self):
        """With only one user, what they took and not what is liked there. Of the others, only the name."""

        self.assertEqual(self.results["large_map"]["card"], {
            "ES": ["Spain", "2 users · 2 files", "Genre", "House", "2 users", "Artist", "Artist 7", "2 users", "Decade",
                   "1990–1999", "2 users"],
            "FR": ["France", "1 user · 1 file", "Took", "Artist 7", "Genre", "House"],
            "JP": ["Japan"]})

    def test_your_artists_on_the_large_map(self):

        steps = self.results["large_map"]
        self.assertEqual(steps["artists"][:2], [{"JM": 2}, False])
        self.assertEqual(steps["artists"][2][:2], ["Jamaica", "2 artists"])
        self.assertEqual(steps["artists_of"][:6], [
            "Artist 7", "1 song", "Dub · Kingston", "Artist 8", "1 song", "Dub"])

    def test_an_album_plays_whole(self):
        self.assertEqual(self.results["collection_page"]["queue"], ["b", None, None])

    def test_ban_shows_at_once_in_history(self):
        self.assertEqual(self.results["ban_marks"], [[], ["leecher"], []])

    def test_a_ban_greys_the_whole_row_in_history(self):
        self.assertEqual(self.results["ban_cells"], [[0, False], [5, True], [0, False]])

    def test_numbers_of_history_follow_its_search(self):
        """Users and denied files, with everyone and with only one."""
        self.assertEqual([numbers.split(" · ")[2:] for numbers in self.results["history_numbers"]],
                         [["2 users", "2 denied"], ["1 user", "1 denied"]])

    def test_albums_of_history(self):

        steps = self.results["history_albums"]
        self.assertEqual(steps["folded"], [[3, 3, False]])
        self.assertEqual(steps["opened"], 4)
        # The path, in the menu of the album and of each of its songs
        self.assertEqual(steps["paths"][0], ["Copy _folder path", "@@a\\Portishead\\Dummy"])
        self.assertEqual(steps["paths"][1][0], "Copy _file path")
        self.assertRegex(steps["paths"][1][1], r"^@@a\\Portishead\\Dummy\\\d\.flac$")
        # Searched by a song, only that one; without the search, it's open as it was left
        self.assertEqual(steps["searched"], [[1, 3, True]])
        self.assertEqual(steps["cleared"], [[3, 3, True]])
        # Some of its files weren't sent: the icon says it too
        self.assertEqual(steps["result"], ["2 of 3 done", "dim", "sd-fl-dismiss-circle-symbolic"])

    def test_denied_files_step_back_only_beside_others(self):
        """A list with nothing but denied files, and one with something else."""
        self.assertEqual(self.results["dims_denied"], [False, True])

    def test_likes_shows_them_all(self):
        """Is there a section, and how many it has."""
        self.assertEqual(self.results["likes"], [[True, 2], [True, 1], [True, 0]])

    def test_waiting_ring_comes_back(self):
        self.assertEqual(self.results["waiting_ring"], [[True, True], False] * 2)

    def test_list_in_the_background_with_only_the_profile_open(self):
        self.assertFalse(self.results["browsed"])

    def test_titles_open_their_page(self):
        self.assertEqual(self.results["titles"], ["collection", "stats", 0])

    def test_band_ends_where_the_covers_start(self):
        """The two of them on one line, with and without albums that you recommend."""

        for (num_recommended, distance), expected in zip(self.results["band"], (1, 0)):
            self.assertEqual(num_recommended, expected)
            self.assertLessEqual(abs(distance), 1)
