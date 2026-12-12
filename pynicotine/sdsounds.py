# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Notification sounds (D-137, D-427).

«Discreet (Windows 11)» is the notification sound of Windows itself, the one each person has chosen in
their Windows. «Retro (2000s)» are our own sounds: synthesized here, note by note, so they belong to
nobody else. They are written once as small WAV files in the temporary folder and played from there.
"""

import math
import os
import struct
import sys
import tempfile
import wave

from pynicotine.config import config
from pynicotine.logfacility import log

DISCREET = "windows"
RETRO = "retro"
NONE = "none"

MESSAGE = "message"   # private messages and mentions
NOTICE = "notice"     # everything else

SAMPLE_RATE = 22050

# Notes in Hz, length in seconds. Square waves with a soft fade, as the chat programs of the 2000s
RETRO_MESSAGE_NOTES = [(784, 0.07), (0, 0.02), (1175, 0.11)]       # G5 › D6: «blip-blop»
RETRO_NOTICE_NOTES = [(659, 0.06), (880, 0.06), (1319, 0.14)]       # E5 A5 E6: a short arpeggio

_sound_paths = {}
_players = {}  # "gst": the GStreamer playbin, outside Windows


def get_pack():

    pack = config.sections["souldigger"].get("sound_pack")

    if pack not in {DISCREET, RETRO, NONE}:
        # Before D-427 there was only a switch
        pack = DISCREET if config.sections["notifications"].get("notification_popup_sound", True) else NONE

    return pack


def set_pack(pack):

    config.sections["souldigger"]["sound_pack"] = pack
    # Nicotine+'s switch still decides the sound of Windows' own notifications
    config.sections["notifications"]["notification_popup_sound"] = (pack == DISCREET)


def synthesize(notes, sample_rate=SAMPLE_RATE, volume=0.22):
    """16-bit mono samples of a few square-wave notes; 0 Hz is a silence."""

    frames = bytearray()

    for frequency, length in notes:
        num_samples = int(sample_rate * length)
        fade = max(1, int(sample_rate * 0.012))

        for index in range(num_samples):
            if frequency <= 0:
                value = 0.0
            else:
                value = 1.0 if math.sin(2 * math.pi * frequency * index / sample_rate) >= 0 else -1.0
                # Soft start and end, so it doesn't click
                envelope = min(1.0, index / fade, (num_samples - index) / fade)
                value *= volume * envelope

            frames += struct.pack("<h", int(value * 32767))

    return bytes(frames)


def _get_sound_path(kind):

    file_path = _sound_paths.get(kind)

    if file_path and os.path.isfile(file_path):
        return file_path

    folder_path = os.path.join(tempfile.gettempdir(), "souldigger-sounds")
    os.makedirs(folder_path, exist_ok=True)
    file_path = os.path.join(folder_path, f"retro-{kind}.wav")

    notes = RETRO_MESSAGE_NOTES if kind == MESSAGE else RETRO_NOTICE_NOTES
    wav_file = wave.Wave_write(file_path)

    try:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(synthesize(notes))
    finally:
        wav_file.close()

    _sound_paths[kind] = file_path
    return file_path


def windows_is_busy():
    """True if Windows asks not to be disturbed: full screen, a presentation or quiet hours."""

    if sys.platform != "win32":
        return False

    try:
        import ctypes  # pylint: disable=import-outside-toplevel

        state = ctypes.c_int(0)

        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False

        # QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE, QUNS_QUIET_TIME
        return state.value in {2, 3, 4, 6}

    except (AttributeError, OSError):
        return False


def _play_file(file_path):

    if sys.platform == "win32":
        import winsound  # pylint: disable=import-error,import-outside-toplevel
        winsound.PlaySound(file_path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        return

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gst", "1.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gst  # pylint: disable=import-outside-toplevel

    playbin = _players.get("gst")

    if playbin is None:
        Gst.init(None)
        playbin = _players["gst"] = Gst.ElementFactory.make("playbin", "souldigger-sounds")

    playbin.set_state(Gst.State.NULL)
    playbin.set_property("uri", GLib.filename_to_uri(file_path))
    playbin.set_state(Gst.State.PLAYING)


def play(kind=NOTICE):
    """Plays the retro sound of a notification. Returns False if Souldigger itself doesn't make the sound
    (Discreet: Windows' notification does it; None: silence)."""

    if get_pack() != RETRO or windows_is_busy():
        return False

    try:
        _play_file(_get_sound_path(kind))
        return True

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Sounds: can't play the %s sound: %s", (kind, error))
        return False


def play_sample():
    """In Settings, so you hear what you've just chosen."""

    pack = get_pack()

    if pack == RETRO:
        play(MESSAGE)
        return

    if pack != DISCREET:
        return

    try:
        if sys.platform == "win32":
            import winsound  # pylint: disable=import-error,import-outside-toplevel
            winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC)
            return

        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
        display = Gdk.Display.get_default()

        if display is not None:
            display.beep()

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Sounds: can't play the sample: %s", error)
