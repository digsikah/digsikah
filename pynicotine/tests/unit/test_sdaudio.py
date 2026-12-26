# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase
from unittest.mock import patch

from pynicotine import sdaudio

# pylint: disable=protected-access

STOPPED, PLAYING, PAUSED = 1, 2, 3


class SlowWindowsPlayer(sdaudio._MediaFoundationPlayer):
    """Media Foundation's player without Windows: it takes the orders, and its state changes only when the test says."""

    def __init__(self):  # pylint: disable=super-init-not-called

        self._player = 1
        self._started = True
        self._paused = self._failed = False
        self._ordered_at = None
        self._opened_at = 0
        self.raw_state = PLAYING
        self.orders = []

    def _call(self, index, *_args, **_kwargs):
        self.orders.append(index)

    def _get_raw_state(self):
        return self.raw_state


class PlayPauseTest(TestCase):

    def setUp(self):

        self.now = 100
        patcher = patch("pynicotine.sdaudio.time.monotonic", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.player = SlowWindowsPlayer()

    def test_state_changes_with_the_order(self):
        """The button must not wait for Windows to obey."""

        self.player.pause()
        self.assertEqual(self.player.get_state(), sdaudio.PAUSED)

        self.player.raw_state = PAUSED
        self.assertEqual(self.player.get_state(), sdaudio.PAUSED)

        self.player.play()
        self.assertEqual(self.player.get_state(), sdaudio.PLAYING)

    def test_an_order_in_between_does_not_show(self):
        """Pause and play at once: Windows goes through paused, and the button doesn't blink."""

        self.player.pause()
        self.player.play()

        for raw_state in (PLAYING, PAUSED, PLAYING):
            self.player.raw_state = raw_state
            self.assertEqual(self.player.get_state(), sdaudio.PLAYING)

    def test_windows_has_the_last_word(self):
        """If the order isn't obeyed, the real state shows a moment later."""

        self.player.pause()
        self.now += self.player._ORDER_TIME
        self.assertEqual(self.player.get_state(), sdaudio.PLAYING)

    def test_the_end_of_the_song_shows_at_once(self):

        self.player.raw_state = PAUSED
        self.player.play()
        self.player.raw_state = STOPPED
        self.assertEqual(self.player.get_state(), sdaudio.ENDED)
