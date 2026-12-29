# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from unittest import TestCase

from pynicotine.sdsleep import OFF
from pynicotine.sdsleep import SleepTimer
from pynicotine.sdsleep import SONG


class SleepTimerTest(TestCase):

    def setUp(self):
        self.now = 1000
        self.timer = SleepTimer(lambda: self.now)

    def test_minutes_go_down_and_the_sound_with_them_at_the_end(self):

        self.timer.set("15")
        self.assertEqual((self.timer.is_on, self.timer.get_minutes_left()), (True, 15))

        self.now += 14 * 60 + 40
        self.assertEqual((self.timer.get_minutes_left(), self.timer.get_loudness()), (1, 1))

        self.now += 15
        self.assertEqual(self.timer.get_loudness(), 0.5)
        self.assertFalse(self.timer.is_over())

        self.now += 60
        self.assertEqual((self.timer.is_over(), self.timer.get_loudness()), (True, 0))

        self.timer.set("15")
        self.assertEqual((self.timer.is_over(), self.timer.get_minutes_left()), (False, 15))

    def test_the_song_and_off_have_no_time(self):

        for choice in (SONG, OFF):
            with self.subTest(choice=choice):
                self.timer.set("60")
                self.timer.set(choice)
                self.now += 9999
                self.assertEqual((self.timer.is_on, self.timer.is_over(), self.timer.get_minutes_left(),
                                  self.timer.get_loudness()), (choice == SONG, False, None, 1))
