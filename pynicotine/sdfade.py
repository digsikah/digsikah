# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""When a song has to come in over the end of another one.

It goes by what is heard, not by the length of the files: many songs end with seconds of silence, or go down little by
little, and over that nothing is mixed: there was a hole, or a song that went away twice. So the end of the song is
measured before it sounds, and also the start of the next one."""

from typing import NamedTuple

SAMPLES_PER_SECOND = 3000  # that are looked at: enough to know how loud it is, and many times faster than all
PIECE_TIME = 0.05          # seconds
SILENCE = 10 ** (-50 / 10)  # power: from here down, nothing is heard
INAUDIBLE = 10 ** (-40 / 10)  # the same, beside how loud the song was
LOW = 10 ** (-8 / 10)      # the song is going away
CUT = 10 ** (-20 / 10)     # with more than this at the very end, it isn't an end: it goes on in the next song
END_TIME = 8               # seconds: what counts as the end of a song
SMOOTH_TIME = 1            # between two beats it isn't going away
STEADY_TIME = 2            # without being louder, backwards: it was only going away from here on
RISE = 10 ** (1 / 10)
LEAVING_TIME = 1           # of a song that goes away by itself: with less, it's only its last note
SHORTEST_FADE = 3
LONGEST_LEAVING = 8         # it's low already, and there's no hurry to take it away
SHORT_ENTRY = 1.5          # over a song that is already low, the next one doesn't have to wait


class PowerMeter:
    """Gets the samples of a song in pieces of any length, and measures them in pieces of the same time."""

    def __init__(self, rate, channels, piece_time=PIECE_TIME):

        self.powers = []
        self._step = max(1, rate // SAMPLES_PER_SECOND) * channels  # one channel is enough
        self._num_wanted = max(1, round(rate * piece_time * channels / self._step))
        self._offset = 0
        self._sum = 0.0
        self._count = 0
        self.piece_samples = self._num_wanted * self._step // channels

    def add(self, data):
        """data: bytes, of samples of 32 bits."""

        samples = memoryview(data).cast("f")
        chosen = samples[self._offset::self._step].tolist()
        self._offset = (self._offset - len(samples)) % self._step

        while chosen:
            part = chosen[:self._num_wanted - self._count]
            chosen = chosen[len(part):]
            self._sum += sum(sample * sample for sample in part)
            self._count += len(part)

            if self._count == self._num_wanted:
                self.powers.append(self._sum / self._count)
                self._sum = 0.0
                self._count = 0


class Fade(NamedTuple):

    start: float      # seconds, from where it was measured
    leaving: float    # how long the song takes to go...
    entering: float   # ...and the next one to be heard whole


def _get_last(powers, limit):
    """The piece after the last one that is over the limit."""
    return next((index + 1 for index in range(len(powers) - 1, -1, -1) if powers[index] > limit), 0)


def _smooth(powers, seconds, piece_time):
    """The strongest just before each piece."""

    num_pieces = max(1, round(seconds / piece_time))
    return [max(powers[max(0, index - num_pieces + 1):index + 1]) for index in range(len(powers))]


def _get_strength(powers, piece_time):
    """How loud the song was before it began to go away. Backwards from its end, for as long as it's louder and louder:
    a quiet end after a loud part is still music."""

    strongest, place = 0, len(powers)

    for index, power in reversed(list(enumerate(_smooth(powers, SMOOTH_TIME, piece_time)))):
        if power > strongest * RISE:
            strongest, place = power, index

        elif (place - index) * piece_time > STEADY_TIME:
            break

    return strongest


def plan_fade(powers, seconds, piece_time=PIECE_TIME):
    """powers: of the last part of a song, until its end. seconds: how long a fade is. None if there's only silence."""

    powers = powers[:_get_last(powers, SILENCE)]

    if not powers:
        return None

    strength = _get_strength(powers, piece_time)
    powers = powers[:_get_last(powers, max(SILENCE, strength * INAUDIBLE))]
    end = len(powers) * piece_time
    low = _get_last(powers, strength * LOW) * piece_time

    if end - low < LEAVING_TIME:
        # It ends at once: it goes away while the other one comes in
        return Fade(max(0, end - seconds), min(seconds, end), min(seconds, end))

    leaving = min(end, LONGEST_LEAVING, max(SHORTEST_FADE, end - low))
    return Fade(min(low, end - leaving), leaving, SHORT_ENTRY)


def goes_on(powers, piece_time=PIECE_TIME):
    """Whether the song is cut in the middle of the music, as in an album whose songs are played without stopping."""

    last = powers[-3:]  # some formats leave a bit of silence behind
    return bool(last) and max(last) > max(SILENCE * 10, max(powers[-round(END_TIME / piece_time):]) * CUT)


def get_silence(data, rate, channels):
    """How many samples there are before anything is heard. All of them, if nothing is. data: bytes."""

    num_values = max(1, round(rate * 0.02)) * channels
    values = memoryview(data).cast("f")
    step = max(1, rate // (4 * SAMPLES_PER_SECOND)) * channels

    for start in range(0, len(values), num_values):
        part = values[start:start + num_values:step].tolist()

        if sum(value * value for value in part) > SILENCE * len(part):
            return max(0, start - num_values) // channels

    return len(values) // channels
