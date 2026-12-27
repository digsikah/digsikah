# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.gtkgui.sdfolderindex import FolderIndex
from pynicotine.gtkgui.sdfolderindex import link_folders
from pynicotine.slskmessages import FileAttributes
from pynicotine.slskmessages import SharedFile


def make_files(*names):
    return [SharedFile(1, name, 10, None, FileAttributes(length=60)) for name in names]


class FolderIndexTest(TestCase):

    def test_each_folder_counts_what_is_inside(self):

        index = FolderIndex([
            ("music\\A\\One", make_files("1.flac", "2.flac")),
            ("music\\A\\Two", make_files("1.mp3")),
            ("music\\B", make_files("cover.jpg"))
        ], [])

        self.assertEqual(index.roots, ["music"])
        self.assertEqual(index.children, {
            "music": ["music\\A", "music\\B"], "music\\A": ["music\\A\\One", "music\\A\\Two"]})
        self.assertEqual(index.info["music"], [4, 40, 240, {"FLAC": 2, "MP3": 1, "JPG": 1}, False])
        self.assertEqual(index.info["music\\A"][:3], [3, 30, 180])
        self.assertEqual(index.info["music\\A"][3].most_common(1), [("FLAC", 2)])
        self.assertEqual(index.locked, set())

    def test_a_folder_with_locked_and_unlocked_files_is_one(self):

        index = FolderIndex(
            [("music\\A", make_files("1.flac"))],
            [("music\\A [locked]", make_files("2.flac")), ("music\\C", make_files("3.flac"))])

        self.assertEqual(index.children, {"music": ["music\\A", "music\\C"]})
        self.assertEqual(index.info["music\\A"][0], 2)
        self.assertEqual(index.locked, {"music\\A", "music\\C"})
        self.assertTrue(index.info["music"][4])
        self.assertEqual(index.get_tree_path("music\\A [locked]"), "music\\A")
        self.assertEqual(index.get_tree_path("music\\C"), "music\\C")

    def test_in_the_order_of_the_tree(self):

        roots, children = link_folders(("m\\10", "m\\9", "m\\é", "m\\f", "b", "\\\\server\\x"))
        self.assertEqual(children["m"], ["m\\9", "m\\10", "m\\é", "m\\f"])
        self.assertEqual(set(roots), {"", "b", "m"})
        self.assertEqual(children[""], ["\\"])
        self.assertEqual(children["\\"], ["\\\\server"])
