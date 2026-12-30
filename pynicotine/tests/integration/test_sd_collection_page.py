# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import shutil
import subprocess
import sys

from unittest import skipIf
from unittest import TestCase

DATA_FOLDER_PATH = os.path.join(os.path.dirname(os.path.realpath(__file__)), "temp_collection_page_data")
REPO_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))


@skipIf(os.environ.get("NICOTINE_GUI_TESTS") == "0" or not os.environ.get("DISPLAY"),
        reason="Needs a display (e.g. xvfb-run)")
class CollectionPageTest(TestCase):
    """"Your collection" opens without filling rows that nobody sees, and its covers move to their new size."""

    maxDiff = None

    def tearDown(self):
        shutil.rmtree(DATA_FOLDER_PATH, ignore_errors=True)

    def test_open_and_change_size(self):

        os.makedirs(DATA_FOLDER_PATH, exist_ok=True)
        config_path = os.path.join(DATA_FOLDER_PATH, "config")
        output_path = os.path.join(DATA_FOLDER_PATH, "collection.json")

        with open(config_path, "w", encoding="utf-8") as file_handle:
            file_handle.write("[server]\nlogin = 'collectiontest'\npassw = 'x'\nauto_connect_startup = False\n")

        subprocess.run([sys.executable, "-m", "pynicotine.tests.integration.sd_collection_page_probe", output_path,
                        f"--config={config_path}", f"--user-data={DATA_FOLDER_PATH}", "--ci-mode"],
                       timeout=220, check=False, cwd=REPO_PATH)

        with open(output_path, encoding="utf-8") as file_handle:
            results = json.load(file_handle)

        opened = results["opened"]
        self.assertIn(0, opened)
        self.assertEqual(len(opened), len(set(opened)))
        self.assertLessEqual(len(opened), results["num_in_sight"] + 3)

        # They were all filled, some 200, with six covers in each one
        self.assertIn(0, results["opened_again"])
        self.assertLessEqual(len(results["opened_again"]), 2 * (results["num_in_sight"] + 3))

        self.assertEqual([motion["size"] for motion in results["motions"]], ["small", "large"])

        for motion in results["motions"]:
            self.assertTrue(motion["has_moved"])
            self.assertEqual(motion["opacity"], 1)

        # What you were looking at stays there
        self.assertLess(results["motions"][0]["distance"], 3)

        self.assertEqual(results["widths"], [[True, True], [False, True], [True, True]])

        self.assertEqual(results["opacity_after_leaving"], 1)
        self.assertFalse(results["held_without_animations"])

        self.assertEqual(results["focus"], [2, 0, 2, 0])

        self.assertEqual(results["new_row"], [False, True])
        self.assertEqual(results["hidden_field"], [False, False])

        # Between the title of the page (28) and the names (14), in the same 48 px and its line
        self.assertEqual(results["box_title"]["sizes"], [[18, 600], [12, 400]])
        self.assertEqual(results["box_title"]["height"], 49)
        # The margin of the note is for the letters of Segoe UI, where both end on the same pixel at 100 and 125 %.
        # Those of the tests (Inter) are a little off; without the margin, by more than 2 px
        self.assertLess(abs(results["box_title"]["lines"][0] - results["box_title"]["lines"][1]), 1.5)

        self.assertEqual(results["num_out_of_sight"], 0)
        self.assertEqual(results["marked"], [results["places"], results["places"][::-1]])
        self.assertEqual([title for title, _top in results["clicked"]], results["places"])
        self.assertEqual(results["clicked"][0][1], 0)

        for _title, top in results["clicked"][1:]:
            # The title of its section, with the margin of the page over it
            self.assertIn(top, (8, True))

        self.assertEqual(results["play_margins"][0], 8)
        self.assertLessEqual(abs(results["play_margins"][1] - 8), 1)
        self.assertAlmostEqual(results["icon"][0], results["icon"][1] / 4, delta=4)

        self.assertEqual([texts[0].split()[0] for texts in results["texts"].values()], ["Album"] * 2)
        self.assertEqual([texts[1].split()[0] for texts in results["texts"].values()], ["Someone"] * 2)
        self.assertTrue(all(texts[2].startswith(" · ") for texts in results["texts"].values()))

        self.assertEqual(len(results["album_covers"]), 6)

        for width, height in results["album_covers"]:
            self.assertGreater(width, 100)
            self.assertLessEqual(abs(width - height), 1)

        # The names, that open the artist, the buttons and, under a line, what it is
        self.assertEqual(results["album_card"][:4], ["Button", "Box", "Separator", "Label"])

        for artist_text, year_text, year in results["other_texts"]:
            self.assertEqual((artist_text, year_text), ("", year))

        self.assertEqual(results["bars"], [[False, False, False], [True, False, True], [True, False, True]])
        # On a cover too, the dots of what is paused are where the bars stood
        self.assertEqual(results["cover_bars"], [[[19, True]] * 4, [[19, False]] * 4])
        self.assertEqual(results["other_marks"], [False, True, False])
        self.assertEqual(results["cover_marks"], [[True, True], [False, False]])
        song = results["song"]
        self.assertTrue(song["is_chosen"])
        self.assertEqual(song["selected_path"], song["path"])
        self.assertFalse(song["single_click"])
        self.assertEqual(song["played_by_click"], 0)
        self.assertEqual(song["played"], [[[song["path"]], song["path"]]])

        self.assertEqual([motion["page"] for motion in results["album_motions"]],
                         ["album", "album", "collection", "album", "collection", "artist", "album"])
        # The first album is the oldest: in sight in the page of the artist, but not among the others of the second one
        self.assertEqual([motion["has_cover"] for motion in results["album_motions"]],
                         [True, False, True, True, True, True, True])

        for motion in results["album_motions"]:
            self.assertTrue(motion["is_held"])
            self.assertTrue(motion["has_moved"])
            self.assertEqual((motion["opacity"], motion["cover_opacity"], motion["is_visible"]), (1, 1, False))
            # The page is made once, already with its songs
            self.assertEqual(motion["fills"], [1] if motion["page"] == "album" else [])

        artist = results["artist"]
        first, other = artist["places"][-1][2].partition("Album")[1:], artist["places"][1][1]
        first = "".join(first)
        self.assertEqual(artist["places"], [
            ["artist", "Someone", f"Back to {first}"], ["album", other, "Back to Someone"],
            ["artist", "Someone", f"Back to {first}"], ["album", first, "Back to Your collection"],
            ["collection", "Someone", "Back to your profile"],
            ["album", other, "Back to Someone"], ["artist", "Someone", f"Back to {first}"]])
        self.assertEqual(artist["num_albums"], 300)
        name, steps, num_steps = artist["path"]
        self.assertEqual((name, steps, num_steps),
                         (artist["places"][1][2].removeprefix("Back to "), ["Your collection"], 2))
        self.assertEqual(artist["path_up"], ["artist", name, True])
        left, other_artist, returned, opened = artist["positions"]
        self.assertEqual(left, ["Someone", True, 900])
        self.assertEqual(other_artist, ["Other 1", False, 0])
        self.assertEqual(returned, left)
        self.assertEqual(opened, ["Someone", False, 0])
        # Never as if they were by the artist you go to
        self.assertEqual({tuple(asked) for asked in artist["asked_covers"]},
                         {("Someone", "Not mine"), ("Someone", "Another")})
        self.assertEqual(artist["songs"], ["/none/loose.flac"])
        self.assertEqual(artist["played"], [[1, "/none/loose.flac"], [301, None]])
        (oldest_first, is_filled, num_covers), (newest_first, is_filled_again, _num), covers = artist["blocks"]
        years = [year for year in oldest_first if year]
        self.assertEqual(years, sorted(years))
        self.assertEqual(newest_first, years[::-1] + oldest_first[len(years):])
        self.assertEqual((len(oldest_first), is_filled, is_filled_again, num_covers), (300, True, True, 0))
        self.assertEqual(covers, [[], True, 300])
        self.assertEqual(artist["blocks_in_boxes"], 12)  # one box each, as far apart as any others
        self.assertEqual(artist["block_side"], [True, True, [0, 40, 100, 0]])  # its cover goes with its songs
        self.assertEqual(artist["blocks_chosen"], [False, True])
        self.assertEqual(artist["blocks_played"], [[True, True]])
        self.assertEqual(results["favorites"], [
            [False, 0, False], [True, 1, True], [True, 5, True], [True, 7, True], [False, 0, False]])
        self.assertEqual(results["favorites_columns"], [False, True, True])
        self.assertEqual(results["row_moves"], [
            [0, False], [0, False], [0, True], [0, False], [0, True], [0, False]])
        self.assertEqual(results["narrow_hearts"], [False, True, False])
        self.assertEqual(results["favorites_list"], ["Favorites", 7])
        self.assertEqual(results["lists_in_player"], [[False, False], [False, True]])
        self.assertEqual(results["add_songs"], [
            [True, False], [True, "sd-checkmark-symbolic", True], [False, "sd-add-symbolic", True], True, "No results",
            True, ["title", False]])

        for width, height in artist["covers"]:
            self.assertGreater(width, 100)
            self.assertLessEqual(abs(width - height), 1)

        artists = results["artists"]
        self.assertEqual(artists["grouping"][1], "name")
        self.assertTrue(artists["reviewing"])
        # [pictures to go through, marked, whether the review, the search and the list are there]
        self.assertEqual(artists["review"], [
            [39, 0, True, False, False], [39, 1, True, False, False], [1, 1, False, True, True]])
        self.assertEqual(artists["review_fits"], [True, True, True])
        self.assertEqual(artists["review_marks"], [True, False, False])
        self.assertTrue(artists["review_saved"])
        self.assertEqual(artists["review_index"], [True, True])
        self.assertEqual(artists["review_changed"], [1])
        self.assertEqual(artists["grouping_after"], artists["grouping"][0])
        self.assertEqual(artists["num_shown"], 39)
        self.assertEqual(artists["dividers"], ["9 artists"])
        self.assertEqual(artists["places"], ["A", "Without any album"])
        self.assertEqual(artists["playing"], ["Artist 03"])
        self.assertEqual(artists["ring"], [True, False, True, False, True, False])
        self.assertEqual(artists["texts"], ["Artist 03", "1 album · 1 song"])
        self.assertIn([False, True, True], artists["shapes"])
        self.assertTrue(all(is_round for _is_small, is_round, _is_large in artists["shapes"]))
        self.assertEqual(artists["neighbors"], ["Artist 29", "Only 00", "Only 01", "Only 00"])
        self.assertEqual(artists["back_text"], "Back to Your collection")
        self.assertEqual(artists["at_the_start"], [False, True])
        self.assertEqual(artists["only_album"], [1, 1])
        self.assertEqual(artists["related"], [5, 38])
        self.assertFalse(artists["is_related_to_itself"])
        self.assertEqual(artists["back"], ["collection", "artists", True])
        self.assertFalse(artists["neighbors_shown"])

        # [the tab, the header, "Sort by", the sizes, how many, the rows]: of the songs by their artist, only two
        found = ["all", False, False, False, 11, [
            ["Albums", "1", ""], ["albums", 1], ["Artists", "1", ""], ["beside", 9]]]
        self.assertEqual(results["piles"], {
            "has_menu": True,
            "sections": ["Lists", "Other songs"], "titles": [["Dub", 5], ["House", 4]], "num_shuffled": 9,
            "opened": ["album", "Dub", 5, "Back to Your collection"], "played": [5, 2], "back": ["collection", "songs"],
            "from_player": ["House", True], "search": [2, True, False],
            "click": [[0, True], [1, True], False], "by_date": [7, True],
            "years": [False, True],
            "after_search": ["songs", False], "found": [found, found], "found_played": [9, True],
            "few": ["all", ["large-songs", 1, 0], 144, True, 1, False], "few_columns": [1, 2, 3, 2, 3, 3, 3],
            "beside": {
                "title": ["Songs", "9", "songs"], "albums": [False, True, True, True], "names_artist": [False] * 5,
                "short_steps": [6, None, 2],
                "steps": [[None, 1, None, None], [0, 5, None, 2], [0, 8, 3, None], [8, None, 11, None]]},
            "by_album": {
                "titles": [[0, "Own"], [3, "Other songs"]], "num_songs": [4, 7], "in_order": True,
                "columns": [[0, 2], [1, 3]], "is_sorted_by_you": False,
                "details": "Artist 0 · 2000 · 4 songs", "are_tracks": [True, True, False], "played": [True],
                "opened": ["album", True], "back": ["songs", "artist 0"]},
            "found_album": ["album", True], "not_found": ["all", True, False], "after_reset": ["songs", "", False],
            "various": [[["Dub", "House"], 2], True, [[], 3]], "appearances": ["Mix", "Other mix"],
            "loose": [3, 1], "title_lines": [[False, -1], [True, 2], [False, -1]],
            "discs": [["Disc 1", "2 songs · 3 min"], ["Disc 2", "1 song · 3 min"]],
            "appearance": ["Mix", "Back to Artist 0", True]})

        self.assertEqual(results["lists"], {
            "none": ["You don't have any lists",
                     "Put together the songs you want to hear one after the other, wherever they "
                     "are. No\xa0file is\xa0moved.",
                     "New list"],
            "counts": ["Lists", "1", False, False, False],
            "box": ["ListCell", 64, True, True], "dragged": True, "removed": [1, True], "added": True,
            "deleted": ["collection", "songs", 0]})

        self.assertEqual(results["played"], {
            "offered": [False, True], "places": ["Lately", "Not listened to yet"], "first": [True, "20 min"],
            "tab": [True, "listened", True, False, False, "20 min · 1 song"], "last": [2, True],
            "opened": ["album", "Back to Your collection"], "back": ["collection", "listened", True],
            "search": ["all", False, False], "after_search": ["listened", True], "period": ["7", True],
            "stats": "up", "cleared": ["albums", False, False, "years", False]})

        self.assertEqual(results["here"], {
            "fade": [[False, True], [True, False], [False, True], [False, False]], "has_steps": True,
            "light": ["sd-found"], "still_light": ["sd-here-light"], "on_arrival": False,
            "row_still_light": ["sd-here-light", 0, False], "row_light": ["sd-found", 0, False],
            "num_new_places": [1, 0],
            "was_whole": False, "has_come": True})

        self.assertEqual(results["after_leaving"], [1, False, False])
        self.assertEqual(results["jump"], [True, 1, True])
        self.assertTrue(results["jump_new_part"])
        self.assertEqual(results["moves_without_animations"], [False, False])

        before, after = results["escape"]
        self.assertGreater(before[-1], 0)
        self.assertEqual(before, after)
        self.assertEqual(results["escape_from_album"], ["collection", "album 1", True])
        # A section: Esc doesn't take you out of it
        self.assertEqual(results["escape_from_collection"], "collection")
        # Typed, it's cleared first; the name that History was opened with isn't
        self.assertEqual(results["escape_from_history"], ["history", "profile", "profile"])

        # As it scrolls, nothing moves over the list, though the menu says one name after another
        self.assertEqual(len(results["steady"]), 6)
        self.assertEqual([num_moved for num_moved, _num_names in results["steady"].values()], [0] * 6)
        self.assertGreater(results["steady"]["small genres"][1], 3)
        self.assertGreater(results["steady"]["large genres"][1], 3)

        # Every genre is in the panel, and those of "Other genres" only when you look for them
        self.assertEqual(results["genre_panel"], {
            "is_inside": True, "has_focus": True, "shown": [24, 24], "current": ["A name " * 12],
            "is_marked": [True, False],
            "small": ["Small 139"], "empty": [0, True], "by_name": ["A name " * 12, "Other genres"],
            "chosen": ["Genre 07", True]})
        self.assertEqual(results["small_genres"], [
            "Other genres", [" · Small 138", " · Small 138"], "Small 138", "300 albums · 1 song"])
        self.assertEqual(results["families"], {
            "places": [["Rock, punk and metal", "162 albums"], ["Reggae, dub and ska", "60 albums"],
                       ["Rap and hip-hop", "41 albums"], ["More genres", "7 albums"], ["No genre", "30 albums"]],
            "more": [True, "All genres"], "menu": True,
            "panel": ["Punk", "Metal", "Oi!", "Dub", "Rap", "Trap", "Xyz", "No genre"],
            # The first genre of a section, with its title over it; another one, at its row
            "chosen": [["Reggae, dub and ska", "Reggae, dub and ska", []],
                       ["Rock, punk and metal", "Album 160", ["Oi!"]]]})

        self.assertEqual(results["playing"], [["collection", "songs", "", False, [[True, True]]],
                                              ["album", "songs", "", True, []]])

        for before, song, after in results["returning"]:
            self.assertEqual(before[:2], ["collection", "albums"])
            self.assertTrue(before[-1])
            self.assertEqual(song[:4], ["collection", "songs", "", ""])
            self.assertEqual(before, after)

        self.assertEqual(len(results["returning"]), 4)
        self.assertEqual(results["bars_moving"], [True, True, False, True, False])
        # The dots of what is paused are where the bars stood
        self.assertEqual(results["bars_feet"], [[17], [17], [17]])
        self.assertEqual(results["bars_paused"], [3, 3, 3, 3])

        shown, in_sight = results["place_after_going"]
        self.assertGreater(in_sight, 0)
        self.assertEqual(shown, in_sight)

        # The cover isn't cut because the name under it is long
        width, width_beside_songs, cover_size = results["only_album"]
        self.assertEqual(width, width_beside_songs)
        self.assertAlmostEqual(width, cover_size, delta=1)
        self.assertEqual(results["crumbs"], [[True, True], [True, False]])

        self.assertEqual(results["no_songs"][0], "You don't have any lists")

        self.assertEqual(results["counts"], [False, False])

        # What came or went is in the list without leaving it
        self.assertEqual(results["scanned"], [True, 300, 299, True, 0, 298])
