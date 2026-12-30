# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_shares_data")
MUSIC_FOLDER_PATH = os.path.join(DATA_FOLDER_PATH, "music")
CONFIG_FILE = os.path.join(DATA_FOLDER_PATH, "config")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class SharesTest(TestCase):
    """The views of Shared folders, and the requests, users and groups of its pane."""

    @classmethod
    def setUpClass(cls):

        os.makedirs(os.path.join(MUSIC_FOLDER_PATH, "Locked"), exist_ok=True)

        with open(os.path.join(MUSIC_FOLDER_PATH, "cover.jpg"), "wb") as file_handle:
            file_handle.write(b"x")

        with open(CONFIG_FILE, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'sharestest'\npassw = 'x'\nauto_connect_startup = False\n"
                              f"[transfers]\nshared = [('Music', {MUSIC_FOLDER_PATH!r})]\n"
                              "[ui]\nwidth = 1280\nheight = 800\n")

        output_path = os.path.join(DATA_FOLDER_PATH, "shares.json")
        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_shares_probe", output_path,
                        MUSIC_FOLDER_PATH, f"--config={CONFIG_FILE}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=120, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            cls.results = json.load(file_handle)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_locked_line(self):
        """"With a lock" is always over the folders, as requests and access are in it, and a click on it when chosen
        leaves it chosen."""

        self.assertNotIn("error", self.results)
        self.assertEqual(self.results["open-folder"], ["Folder", True, True, False])
        self.assertEqual(self.results["no-locks"], [[True, True], "nothing-locked", "Access", False, True])
        self.assertEqual(self.results["views"], [[True, False], [True, True, True, True], [True, True, True, True]])
        self.assertEqual(self.results["last-lock"], [[True, True], "nothing-locked"])

    def test_requests_are_a_number(self):
        self.assertEqual(self.results["request-number"], [True, "1", True, "1", None])

    def test_item_shown_before_the_section_was_open(self):
        self.assertEqual(self.results["first-item"], [False, "music", ["Locked", "cover.jpg"]])

    def test_path(self):
        self.assertTrue(self.results["path"])
        self.assertTrue(self.results["path-click"])

    def test_groups(self):

        self.assertEqual(self.results["new"], [["group", "group"], ["Friends", [], 0]])
        self.assertEqual(self.results["filled"], [["group", "group"], ["Close friends", ["someone"], 1], True])
        self.assertEqual(self.results["emptied"], ["Close friends", [], 0])

        self.assertEqual(self.results["taken-name"], ["Close friends", True])

    def test_folder_stays_open(self):

        deep_path = os.path.join("Björk", *"abcdefg")
        self.assertEqual(self.results["deep"], [deep_path, "empty"])
        self.assertEqual(self.results["gone"], [deep_path, "unreadable"])

    def test_folder_list(self):

        self.assertEqual(self.results["broken-link"], ["Björk", "Locked", "cover.jpg"])
        self.assertEqual(self.results["origin-column"], [True, [1]])

    def test_folder_tree(self):
        """Each shared folder says how many files it has, and the line of the scan only shows when it failed."""

        self.assertEqual(sum(self.results["num-files"]), 1)
        self.assertEqual(self.results["scan"], [False, True, False])

    def test_folders_go_by_name(self):
        """The shared folders go in alphabetical order, and one you add is chosen in its place, in sight."""

        self.assertEqual(self.results["tree-order"], [
            ["1. Folder", "2. Folder", "3. Folder"],
            ["60. Folder", "Breaks", "Digsikah", "\u00c8tnica", "music", "Zouk"], "Breaks"])  # Digsikah: the downloads
        self.assertEqual(self.results["added"], [["Breaks", "Breaks", False, True]] * 2)

    def test_shared_folders_stand_out_over_the_ones_inside(self):
        self.assertEqual(self.results["weights"], [[False, 400], [True, 600]])

    def test_collapse_all(self):
        self.assertEqual(self.results["collapsed"], [True, [], True, True])
        self.assertEqual(self.results["collapse-button"], [True, False])  # only with something to fold

    def test_folder_of_an_album_says_which_one(self):

        album, mixed = self.results["album"]
        self.assertEqual(album, ["Album", "Tribe", "Chase & Status", "2017 · Drum & Bass"])
        self.assertEqual(self.results["album-songs"], ["Tribe", "3 songs", "30 min · 3 B"])
        self.assertEqual(self.results["album-song-click"], [True, True])
        folder_name = self.results["album-song-back"][4][2]
        self.assertEqual(self.results["album-song-back"], [
            ["Song", True, "[2017] Tribe", ["0.mp3"]], ["Album", True, "[2017] Tribe", []], True,
            ["Album", True, folder_name, ["[2017] Tribe"]], ["Folder", False, folder_name, []], False])
        self.assertEqual(mixed[:2], ["Folder", "[2017] Tribe"])
        self.assertEqual(self.results["album-play"], ["Open", "Play", True])
        self.assertEqual(self.results["albums-order"], [
            ["Albums inside", "2 · by artist and year", "Tribe", "Chase & Status · 2017"],
            ["Albums inside", "2", "Tribe", "2017 · 3 songs"]])
        self.assertEqual(self.results["folder-artist"], ["AC/DC", None, None])
        self.assertEqual(self.results["folder-compilations"][0], [False, "sd-cover-compilations-symbolic"])
        self.assertTrue(self.results["folder-compilations"][1][0])

    def test_search(self):
        """A search finds what has all the words in its name or the folders above it, and at least one in its name."""

        self.assertEqual(self.results["found"], [["Björk"], ["01 - Jóga.mp3"], ["Homogenic"], []])
        self.assertEqual(self.results["not-found"], "not-found")
        self.assertEqual(self.results["found-where"], [True, True, False])
        self.assertEqual(self.results["found-open"], [True, "", True, False])
        self.assertEqual(self.results["found-left"], ["", ["Björk", "Locked", "cover.jpg"]])
        self.assertEqual(self.results["found-scrolled"], [True, 0])
        self.assertEqual(self.results["found-from-locked"], [[False, True, True], [False, False, False]])

    def test_lists_that_are_yours(self):
        self.assertEqual(self.results["health"], ["untagged", False])
        self.assertEqual(self.results["health-strip"], [False, True])
        self.assertEqual(self.results["preview"], [None, False])

    def test_locked_list_keeps_the_pane(self):
        self.assertEqual(self.results["locked"], [[True, True], ["Locked"], "group"])
        self.assertEqual(self.results["locked-size"], [12])  # everything inside the folder

    def test_pane_opens_and_goes_back(self):

        self.assertEqual(self.results["overview"], [[None, "details"], ["groups", "people"]])
        self.assertEqual(self.results["person"], ["person", "person"])
        self.assertEqual(self.results["back"], [True, [None, "details"], True])

    def test_status_of_who_has_access(self):
        self.assertEqual(self.results["access-dot"], [False, True, False])
        self.assertEqual(self.results["person-status"], ["You're not connected", "Online now", "You're not connected"])

    def test_properties_of_your_files(self):
        self.assertEqual(self.results["properties"], [[False, None], [True, "Music\\cover.jpg"]])

    def test_long_name_does_not_widen_the_pane(self):

        width, fixed_width = self.results["pane-width"]
        self.assertEqual(width, fixed_width)

    def test_selection_goes_before_the_pane(self):

        self.assertEqual(self.results["selected"], [None, "details"])
        self.assertEqual(self.results["unselected"], [None, "details"])
        # The lock is in the pane: the bar only has it with the pane hidden
        self.assertEqual(self.results["bar"], [False, False, True])
        self.assertEqual(self.results["accent"], [[True, False], [False, True]])

    def test_several_things_are_one_selection(self):

        self.assertEqual(self.results["several"], [[None, "details"], True, "Mixed"])
        self.assertEqual(self.results["writing"], "friend")
        self.assertEqual(self.results["given"], [[True], []])
        self.assertEqual(self.results["same-lock"], "On request")
        self.assertEqual(self.results["note"], ["My own rip", []])

    def test_public_note_is_not_offered(self):
        """Nobody would receive it: neither the menus nor the pane talk about it, not even with a note written."""

        self.assertEqual(self.results["note-offered"], [False, False, False])

    def test_locks_inside_several_folders_are_said(self):
        self.assertEqual(self.results["several-locked-inside"], ["Selection", True, True, True])

    def test_what_is_locked_inside_is_said_in_files(self):
        self.assertEqual(self.results["locked-files"], [{"Closed": 2, "Open": 0}, "3 locked files"])

    def test_song_says_what_it_is_and_who_downloaded_it(self):
        self.assertEqual(self.results["song"], ["Song", True, True])
        self.assertEqual(self.results["downloaders"], [
            [None, "downloaders"], True, True, [None, "details"], [None, "details"]])

    def test_folder_says_which_songs_each_one_downloaded(self):

        songs = [f"0{number} - Song {number}" for number in range(1, 7)]
        self.assertEqual(self.results["downloaded"], [songs[:3] + ["And 3 more songs"], songs + ["Show less"]])

    def test_open_to_everyone_has_nobody_to_add(self):
        self.assertEqual(self.results["public"], ["Everyone", []])

    def test_request(self):

        self.assertEqual(self.results["request"], [["request", "request"], "Hello"])
        self.assertEqual(self.results["requested"], [["request", "request"], "Hello", True])
        self.assertTrue(self.results["real-path"])
        self.assertEqual(self.results["answered"], [None, "details"])

    def test_hidden_pane_says_how_many_requests(self):

        self.assertEqual(self.results["no-room"], [[False, True, True, True], [False, True, False, True]])
        self.assertEqual(self.results["room"], [True, False])

    def test_back_and_up_leave_a_list_to_its_folder(self):
        """From the results of a search, "With a lock" or the health notice, to the folder that was behind."""

        self.assertEqual(self.results["leave-list"], [[True, True, ["Album", False, False, None]]] * 6)
        self.assertIsNone(self.results["pane-of-search"])

    def test_hidden_files_are_not_counted(self):
        self.assertEqual(self.results["hidden"], [True, 1, ["1 file"]])

    def test_access_is_said_once(self):

        self.assertEqual(self.results["expiry"], ["Expires in 7 days", "Forever"])
        self.assertEqual(self.results["who"], "1 user")

    def test_access_says_first_when_it_ends(self):
        self.assertTrue(self.results["thing"].startswith("Forever · Individual · "), self.results["thing"])

    def test_folder_already_shared_is_not_added_again(self):

        results = self.results["again"]
        self.assertEqual([result[0] for result in results], [0, 0, 0, 1])
        self.assertEqual([result[1] for result in results], [
            "You already share it", "You already share it", "You already share them", "You already share it"])
        self.assertTrue(results[0][2].startswith("“Album” is inside “"), results[0][2])
        self.assertTrue(results[1][2].endswith("is already in your shared folders."), results[1][2])
        self.assertIn("“Album”, “", results[2][2])
        self.assertTrue(results[3][2].endswith("The other folder has been added."), results[3][2])
        self.assertEqual([result[3] for result in results], [
            ["cancel", "ok"], ["cancel", "ok"], ["cancel"], ["cancel", "ok"]])
        self.assertEqual(results[3][4], "Brand new")
        self.assertTrue(results[0][5])
        self.assertTrue(results[3][5])
        self.assertEqual(self.results["again-wizard"], [
            [1, "You already share it", ["cancel"]], [0, "You already share them", ["cancel"]]])

    def test_folder_that_contains_a_shared_one(self):

        self.assertEqual(self.results["contains"], [
            "“Outer” contains one you already share",
            "“Apart” will be shown inside “Outer”, and not apart. Its locks and access permissions stay the "
            "same.",
            ["_Cancel", "Add it"], [False, True], [True, False]])

    def test_name_for_a_group_stays_while_writing(self):
        self.assertEqual(self.results["group-writing"], ["some", "", ["somebody"]])

    def test_folder_not_shared_goes_away_at_once(self):
        self.assertFalse(self.results["stopped"][0])
