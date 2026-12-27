# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Which conversations wait for your answer."""

from unittest import TestCase

from pynicotine.sdreplies import get_unanswered
from pynicotine.sdreplies import is_closing
from pynicotine.sdreplies import is_only_automatic


class RepliesTest(TestCase):

    def test_closing_messages(self):

        for message in ("ok", "OK :)", "Thanks!", "thank you so much", "Moltes gràcies", "D'acord", "👍", "de res", "k"):
            with self.subTest(message=message):
                self.assertTrue(is_closing(message))

        for message in ("how can i shere ?", "ok?", "thanks, can you unlock the album", "hola",
                        "do you have it in flac"):
            with self.subTest(message=message):
                self.assertFalse(is_closing(message))

    @staticmethod
    def _get(*messages):
        """messages: (who, text), the oldest first"""
        return get_unanswered([(moment, username, text) for moment, (username, text) in reversed(
            list(enumerate(messages)))], "me", "[Auto] ")

    def test_theirs_is_the_last(self):
        self.assertEqual(self._get(("me", "hi"), ("them", "do you have it?")), 1)

    def test_yours_is_the_last(self):
        self.assertIsNone(self._get(("them", "do you have it?"), ("me", "yes")))

    def test_automatic_messages_answer_nothing(self):

        self.assertEqual(self._get(("them", "how do I share?"), ("me", "[Auto] Share something")), 0)
        self.assertIsNone(self._get(("me", "hi"), ("them", "[Auto] I'm away")))

    def test_thanks_needs_no_answer(self):
        self.assertIsNone(self._get(("them", "do you have it?"), ("me", "yes"), ("them", "thanks")))

    def test_nothing_written(self):
        self.assertIsNone(self._get())


class OnlyAutomaticTest(TestCase):

    @staticmethod
    def _is_only(*messages, was_asked_to_share=True):
        """messages: (moment, who, text), the oldest first"""
        return is_only_automatic(messages, "me", "[Auto] ", was_asked_to_share)

    def test_nobody_has_written(self):

        self.assertTrue(self._is_only((0, "me", "Share something"), (1, "me", "Cheers!")))
        self.assertTrue(self._is_only((0, "me", "[Auto] It's locked"), was_asked_to_share=False))
        self.assertTrue(self._is_only((0, "me", "[Auto] It's locked"), (900, "me", "Share something")))

    def test_known_by_its_text(self):
        """They share now, so they aren't in the list of people asked to; and it went out twice, days apart"""

        messages = [(0, "me", "Share at least 10 files (please)"), (90000, "me", "Share at least 25 files (please)")]
        share_message = "Share at least %files% files (please)\n\nCheers!"

        self.assertTrue(is_only_automatic(messages, "me", "[Auto] ", False, share_message))
        self.assertFalse(is_only_automatic(
            [*messages, (90060, "me", "are you there?")], "me", "[Auto] ", False, share_message))

    def test_someone_has_written(self):

        self.assertFalse(self._is_only((0, "me", "Share something"), (60, "them", "sorry")))
        self.assertFalse(self._is_only((0, "me", "Share something"), (60, "me", "are you there?")))
        self.assertFalse(self._is_only((0, "me", "hi"), was_asked_to_share=False))
        self.assertFalse(self._is_only())
