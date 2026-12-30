# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.utils import is_only_emoji
from pynicotine.utils import is_room_spam
from pynicotine.utils import quote_message
from pynicotine.utils import split_message_lines
from pynicotine.utils import split_reply


class SplitLinesTest(TestCase):
    """A pasted text with line breaks goes out line by line."""

    def test_one_line(self):
        self.assertEqual(split_message_lines("hola", 4), ["hola"])

    def test_empty_lines_dropped(self):
        self.assertEqual(split_message_lines("a\r\n\n  b  \n", 4), ["a", "b"])

    def test_rest_goes_in_last_message(self):
        self.assertEqual(split_message_lines("1\n2\n3\n4\n5\n6", 4), ["1", "2", "3", "4 5 6"])

    def test_reply_quote_stays_with_answer(self):
        self.assertEqual(split_message_lines('> laia: "hola"\nquè tal\ni tu?', 4),
                         ['> laia: "hola"\nquè tal', "i tu?"])


class ReplyTest(TestCase):
    """The quote and the answer of a reply travel in one line, and can be told apart."""

    @staticmethod
    def _send(username, message, answer):
        return " ".join(split_message_lines(f"{quote_message(username, message)}\n{answer}", 8)).replace("\n", " ")

    def test_there_and_back(self):
        self.assertEqual(split_reply(self._send("laia", "hola, com va?", "molt bé")),
                         ("laia", "hola, com va?", "molt bé"))

    def test_quotes_and_colons_in_both(self):
        self.assertEqual(split_reply(self._send("a: b", 'el "Tago Mago": quin?', 'el "bo": aquest')),
                         ("a: b", "el 'Tago Mago': quin?", 'el "bo": aquest'))

    def test_long_message_is_cut(self):
        _username, quoted, answer = split_reply(self._send("laia", "molt llarg " * 20, "sí"))
        self.assertLessEqual(len(quoted), 60)
        self.assertTrue(quoted.endswith("…"))
        self.assertEqual(answer, "sí")

    def test_reply_to_a_reply_quotes_the_answer(self):
        self.assertEqual(quote_message("pol", self._send("laia", "hola", "adéu")), '> pol: "adéu"')

    def test_not_a_reply(self):
        for message in ("> laia: hola què tal", "hola", "> ", '> laia: "hola"', "a > b"):
            self.assertIsNone(split_reply(message))


class OnlyEmojiTest(TestCase):

    def test_only_emoji(self):
        # One, with skin tone and heart, a family, flags, a keycap and a star
        for message in ("\U0001F47D", "\U0001F44D\U0001F3FD \u2764\uFE0F", "\U0001F468\u200D\U0001F469\u200D\U0001F467",
                        "\U0001F3F4\u200D\u2620\uFE0F\U0001F1EA\U0001F1F8", "1\uFE0F\u20E3", "\u2B50"):
            self.assertTrue(is_only_emoji(message), message)

    def test_with_anything_else(self):
        for message in ("", " ", "12", "\u2192", ":)", "ok \U0001F47D", "\U0001F47D?", "\U0001F602" * 5000 + "a"):
            self.assertFalse(is_only_emoji(message), message[:9])


class RoomSpamTest(TestCase):
    """Drawings made of letters and endless texts in rooms."""

    def test_normal_message(self):
        self.assertFalse(is_room_spam("Algú té el primer disc de Stereolab en FLAC?"))

    def test_drawing(self):
        self.assertTrue(is_room_spam("#*# " * 60))

    def test_endless_text(self):
        self.assertTrue(is_room_spam("paraula diferent " * 30))
