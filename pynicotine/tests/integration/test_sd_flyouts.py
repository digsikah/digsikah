# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_flyouts_data")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class FlyoutsTest(TestCase):
    """The flyouts and menus of the main window open and close as many times as you like, and searching takes the
    cursor out of the field."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'flyoutstest'\npassw = 'x'\nauto_connect_startup = False\n"
                              "[ui]\nwidth = 1280\nheight = 800\ndark_mode = True\n"
                              "[souldigger]\nwhats_new_enabled = False\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "flyouts.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_flyouts_probe", output_path,
                        f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=180, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_no_error(self):
        self.assertEqual(self.results["errors"], [])

    def test_buttons_open_their_flyout_every_time(self):

        self.assertEqual(self.results["opened"], {"filters": [True] * 9, "wishes": [True] * 3})
        self.assertGreater(self.results["menus"], 5)

    def test_flyouts_open_8_px_away_from_their_button(self):
        self.assertEqual(self.results["gaps"], {"filters": 8, "wishes": 8})

    def test_nothing_painted_around_the_box(self):
        """New message: the list of users came with a dark rectangle as big as its shadow, over the field."""
        self.assertEqual(self.results["margins"], {"dialog": 0, "menu": 0})

    def test_escape_in_the_countries_closes_only_them(self):
        self.assertEqual(self.results["escape"], {"was open": True, "countries": False, "filters": True})

    def test_every_text_can_be_read(self):
        """The labels of Filters came out dark on dark: the rule for the text of a pressed chip reached the flyout that
        hangs from it."""

        self.assertGreater(self.results["texts"], 50)
        self.assertEqual(self.results["unreadable"], [])

    def test_text_as_big_as_the_rest_of_the_window(self):
        # 14 is the title of the empty screen of Wishes, as in every empty screen
        self.assertEqual(self.results["sizes"], {"filters": [12], "wishes": [12, 14], "countries": [12]})

    def test_wishes_line_up_with_their_button(self):
        """With two wishes or more, or a long name, the flyout was drawn 54 px to the left of its button's edge."""

        self.assertEqual(self.results["wishes_off_edge"], [0, 0])

    def test_no_wishes_takes_less_room(self):
        """Without wishes the flyout was as wide as the list, most of it air."""

        empty, with_wishes = self.results["wishes_width"]
        self.assertLess(empty, 330)
        self.assertGreaterEqual(with_wishes, 360)

    def test_downloaded_wish(self):
        """A wish you already have stays in sight a few days, in case it wasn't the one."""

        self.assertEqual(self.results["wish_downloaded"],
                         {"last": True, "menu": 2, "count": "1", "searched again": True})

    def test_wish_groups_only_with_both(self):
        """A single group needs no title: it was bigger than the wishes and said nothing."""

        self.assertEqual(self.results["wish_groups"], [0, 2])

    def test_bell_as_tall_as_its_notices(self):
        """With one notice, most of it was air; with many, it stops and scrolls. The command only with notices."""

        heights = [height for height, _command in self.results["bell"]]
        self.assertLess(heights[0], 120)
        self.assertLess(heights[1], 120)
        self.assertGreater(heights[2], 280)
        self.assertLessEqual(heights[2], 520)
        self.assertEqual([command for _height, command in self.results["bell"]], [False, True, True])

    def test_menu_of_each_wish(self):
        """The ··· of a wish acts on its row, and removing one keeps the flyout open to remove more."""

        self.assertEqual(self.results["wish_menu"], {"of the row": True, "removed": True, "still open": True})

    def test_countries_have_room_for_their_names(self):
        """The field is as wide as what it says, and its list isn't as narrow."""

        field_width, list_width = self.results["country_widths"]
        self.assertGreaterEqual(list_width, 240)
        self.assertLess(field_width, list_width)

    def test_dialog_with_a_field(self):
        """It can't be accepted with nothing written, and its text takes the width of the field."""

        self.assertEqual(self.results["entry_dialog"], {"is_ready": [False, False, True], "is_text_wider": False})

    def test_dropdown_as_wide_as_the_option_it_shows(self):
        """As wide as its longest option, a short one left a gap before the arrow. The list shows them all whole."""

        field_width, list_width, width_with_long_option, width_after_removing_it = self.results["dropdown_widths"]
        self.assertLess(field_width, width_with_long_option)
        self.assertGreater(list_width, field_width)
        self.assertEqual(width_after_removing_it, field_width)
        self.assertEqual(len(self.results["dropdown_long_row"]), 1)

        for width, whole_width in self.results["dropdown_long_row"]:
            self.assertGreaterEqual(width, whole_width)

    def test_dropdown_lights_up_once(self):
        """With the mouse over a drop-down, a second rectangle came out behind its text."""

        self.assertEqual(self.results["dropdown_row_looks"], [True, True, True, True])

    def test_submenu_beside_its_row(self):
        """As in WinUI: over the margin of the menu but not over the highlight of the row, with its first row level
        with it."""

        submenu = self.results["submenu"]

        self.assertTrue(0 < submenu["over the menu"] <= 5, submenu)
        self.assertLessEqual(submenu["over the row"], 0, submenu)
        self.assertTrue(0 <= submenu["first row below"] <= 4, submenu)
        self.assertTrue(submenu["row marked"])
        self.assertFalse(submenu["row marked after closing"])

    def test_expand_and_collapse_a_group(self):
        self.assertEqual(self.results["groups"], [[True, "expand"], [True, "collapse"], False, False])

    def test_filters_in_plain_words(self):
        self.assertEqual(self.results["filters"], [">5:00 <=8:00", "field", "field", ["list"] * 4, "flac"])

    def test_fields_follow_the_type(self):
        """With FLAC, "Bitrate" still offered the 320 kbps of an MP3."""

        # Bitrate and resolution shown, bitrate and duration on, the bitrate, and the "Lossless" chip
        fields = self.results["filter_fields"]
        self.assertEqual(fields["any 320"], [True, False, True, True, ">=320", "Lossless", False])
        self.assertEqual(fields["flac"], [False, True, True, True, "", "FLAC", True])
        self.assertEqual(fields["flac 16"], [False, True, True, True, "", "FLAC · 16-bit", True])
        self.assertEqual(fields["lossless 24"], [False, True, True, True, "", "Lossless · 24-bit", True])
        self.assertEqual(fields["mp3"], [True, False, True, True, "", "Lossless", False])
        self.assertEqual(fields["image"], [True, False, False, False, "", "Lossless", False])
        self.assertTrue(self.results["flac_name"].startswith("FLAC · 16-bit"))
        self.assertEqual(self.results["resolution_follows_chip"], 2)
        self.assertEqual(self.results["type_follows_chip"], "flac")

    def test_written_filters(self):
        """The list of the field had conditions such as "!0" and "128 <=192", and an empty row."""

        self.assertEqual(self.results["written"], ["", ">=320", ">=192 <320", "<192", ">200"])
        self.assertEqual(self.results["written_picked"], [">=192 <320", 2, "list"])

    def test_clear_filters_only_with_filters(self):
        self.assertEqual(self.results["clear"], [True, False])

    def test_filter_count_is_what_you_see_on(self):
        """"Only music" and "FLAC" said "Filters 3": the FLAC chip counted as lossless and as its format."""

        self.assertEqual(self.results["filter_counts"], {
            "music": ["1", 1, 1], "lossless": ["2", 2, 2], "flac": ["2", 2, 2], "flac 24": ["2", 2, 2],
            "mp3 320": ["2", 2, 2], "all": ["4", 4, 4], "two fields": ["2", 2, 0], "none": ["0", 0, 0]})

    def test_person_menu_on_a_label_fits(self):

        self.assertEqual(len(self.results["person_menu"]), 2)

        for needed, visible in self.results["person_menu"]:
            self.assertGreater(needed, 50)
            self.assertLessEqual(needed, visible)

    def test_searching_takes_the_cursor_out_of_the_field(self):

        self.assertEqual(self.results["focus"], {
            "field after searching": False,
            "list with the first results": True,
            "field after a search without results": False,
            "field after searching from another section": False
        })
