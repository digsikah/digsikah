# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.utils import is_room_spam
from pynicotine.utils import split_message_lines


class SplitLinesTest(TestCase):
    """D-371: a pasted text with line breaks goes out line by line."""

    def test_one_line(self):
        self.assertEqual(split_message_lines("hola", 4), ["hola"])

    def test_empty_lines_dropped(self):
        self.assertEqual(split_message_lines("a\r\n\n  b  \n", 4), ["a", "b"])

    def test_rest_goes_in_last_message(self):
        self.assertEqual(split_message_lines("1\n2\n3\n4\n5\n6", 4), ["1", "2", "3", "4 5 6"])

    def test_reply_quote_stays_with_answer(self):
        self.assertEqual(split_message_lines("> laia: hola\nquè tal\ni tu?", 4), ["> laia: hola\nquè tal", "i tu?"])


class RoomSpamTest(TestCase):
    """D-371: drawings made of letters and endless texts in rooms."""

    def test_normal_message(self):
        self.assertFalse(is_room_spam("Algú té el primer disc de Stereolab en FLAC?"))

    def test_drawing(self):
        self.assertTrue(is_room_spam("#*# " * 60))

    def test_endless_text(self):
        self.assertTrue(is_room_spam("paraula diferent " * 30))
