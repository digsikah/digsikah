# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import os

from unittest import TestCase

from pynicotine.utils import clean_file
from pynicotine.utils import folder_sort_key
from pynicotine.utils import natural_sort_key
from pynicotine.utils import safe_path_join


class UtilsTest(TestCase):

    def test_clean_file(self):
        """Verify that file path components are sanitized correctly."""

        self.assertEqual(
            clean_file("/basename-with-illegal-?chars?-?:><|*\"-extra-\\/"),
            "_basename-with-illegal-_chars_-_______-extra-__"
        )
        self.assertEqual(
            clean_file(
                "/basename-with-control-?chars?-\u0000\u0001\u0002\u0003\u0004\u0005\u0006\u0007\u0008"
                "\u0009\u000A\u000B\u000C\u000D\u000E\u000F\u0010\u0011\u0012\u0013\u0014\u0015\u0016"
                "\u0017\u0018\u0019\u001A\u001B\u001C\u001D\u001E\u001F"
            ),
            "_basename-with-control-_chars_-________________________________"
        )
        self.assertEqual(clean_file(" .path. "), ".path")
        self.assertEqual(clean_file(" . . . . "), "_________")
        self.assertEqual(clean_file("..."), "___")
        self.assertEqual(clean_file(".."), "__")
        self.assertEqual(clean_file(" .."), "___")
        self.assertEqual(clean_file(".. "), "___")
        self.assertEqual(clean_file(" .. "), "____")
        self.assertEqual(clean_file("."), "_")
        self.assertEqual(clean_file(" ."), "__")
        self.assertEqual(clean_file(". "), "__")
        self.assertEqual(clean_file(" . "), "___")
        self.assertEqual(clean_file(" "), "_")
        self.assertEqual(clean_file(""), "")
        self.assertEqual(clean_file("/"), "_")
        self.assertEqual(clean_file("/absolute"), "_absolute")
        self.assertEqual(clean_file("\\absolute"), "_absolute")

    def test_safe_path_join(self):
        """Verify that path components are joined and sanitized correctly."""

        base = os.path.abspath(".")

        self.assertEqual(
            safe_path_join(
                os.sep.join(["C:", "basepath", "folder"]),
                "..", ".", " .. ", "\\", "", "\\name", "", "D:relative", "", "C:\\absolute"
            ),
            os.path.abspath(
                os.sep.join(["C:", "basepath", "folder", "__", "_", "____", "_", "_name", "D_relative", "C__absolute"])
            )
        )
        self.assertEqual(
            safe_path_join(
                os.sep.join(["relative", "basepath", "folder"]),
                "..", ".", " .. ", "/", "", "/name", "", "relative", "", "/absolute"
            ),
            os.sep.join([
                base, "relative", "basepath", "folder", "__", "_", "____", "_", "_name", "relative", "_absolute"
            ])
        )
        self.assertEqual(
            safe_path_join(
                os.sep.join(["", "absolute", "basepath", "folder"]),
                "..", ".", " .. ", "/", "", "/name", "", "relative", "", "/absolute"
            ),
            os.path.abspath(
                os.sep.join([
                    "", "absolute", "basepath", "folder", "__", "_", "____", "_", "_name", "relative", "_absolute"
                ])
            )
        )
        self.assertEqual(
            safe_path_join(
                os.sep.join(["base", "path"]),
                "/basename-with-illegal-?chars?-?:><|*\"-extra-\\/", "//", "/absolute"
            ),
            os.sep.join([base, "base", "path", "_basename-with-illegal-_chars_-_______-extra-__", "__", "_absolute"])
        )
        self.assertEqual(
            safe_path_join(
                os.sep.join(["base", "path"]),
                "/basename-with-control-?chars?-\u0000\u0001\u0002\u0003\u0004\u0005\u0006\u0007\u0008"
                "\u0009\u000A\u000B\u000C\u000D\u000E\u000F\u0010\u0011\u0012\u0013\u0014\u0015\u0016"
                "\u0017\u0018\u0019\u001A\u001B\u001C\u001D\u001E\u001F",
                "/absolute"
            ),
            os.sep.join([
                base, "base", "path", "_basename-with-control-_chars_-________________________________", "_absolute"
            ])
        )
        self.assertEqual(
            safe_path_join(
                os.sep.join(["base", "path"]),
                " .path. ", " . . . . ", "...", "..", " ..", ".. ", " .. ", ".", " .", ". ", " . ", " ", "", "/",
                "/absolute"
            ),
            os.sep.join([
                base, "base", "path", ".path", "_________", "___", "__", "___", "___", "____", "_", "__", "__", "___",
                "_", "_", "_absolute"
            ])
        )
        self.assertEqual(
            safe_path_join(os.sep.join(["base", "path"]), "/absolute", "..", "."),
            os.sep.join([base, "base", "path", "_absolute", "__", "_"])
        )
        self.assertEqual(
            safe_path_join(os.sep.join(["base", "path"]), "\\absolute", "..", "."),
            os.sep.join([base, "base", "path", "_absolute", "__", "_"])
        )

    def test_natural_sort_key(self):
        """2. before 10., and no name of another user can make the sorting fail."""

        self.assertEqual(sorted(["10. b", "2. a", "B", "a"], key=natural_sort_key), ["2. a", "10. b", "a", "B"])
        self.assertEqual(sorted(["Zouk", "\u00c8tnica", "electro", "FUNK"], key=natural_sort_key),
                         ["electro", "\u00c8tnica", "FUNK", "Zouk"])

        for name in ("10\u00b2 - x.mp3", "3\u00b22", "1\u2460", "9" * 6000, "\u0663", ""):
            self.assertIsInstance(natural_sort_key(name), tuple)

    def test_folder_sort_key(self):
        """Shared folders go by their name, not by where they are."""

        folder_paths = [os.path.join(os.sep, *parts) for parts in (
            ("a", "Dance"), ("z", "Bass"), ("b", "10. Dub"), ("b", "2. Dub"), ("y", "bass"))]
        self.assertEqual(sorted(folder_paths, key=folder_sort_key), [
            folder_paths[index] for index in (3, 2, 4, 1, 0)])
