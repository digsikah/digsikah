# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The sleep timer of the small player: after a while, or when the song ends, the music stops. It isn't remembered: it's
for tonight. Without GTK, so it can be tested on its own."""

import math
import time

OFF, SONG = "off", "song"
MINUTES = ("15", "30", "45", "60")
FADE_SECONDS = 10  # the sound goes down little by little, not to wake anyone up


class SleepTimer:

    def __init__(self, get_time=time.monotonic):
        self._get_time = get_time
        self._end = None
        self.choice = OFF

    def set(self, choice):
        """One of MINUTES, SONG or OFF. The same one again starts from the beginning."""

        self.choice = choice
        self._end = self._get_time() + int(choice) * 60 if choice in MINUTES else None

    @property
    def is_on(self):
        return self.choice != OFF

    def is_over(self):
        return self._end is not None and self._get_time() >= self._end

    def get_minutes_left(self):
        """At least one, or None when it isn't about time."""

        if self._end is None:
            return None

        return max(1, math.ceil((self._end - self._get_time()) / 60))

    def get_loudness(self):
        """From 1 to 0, of what the volume is."""

        if self._end is None:
            return 1

        return max(0, min(1, (self._end - self._get_time()) / FADE_SECONDS))
