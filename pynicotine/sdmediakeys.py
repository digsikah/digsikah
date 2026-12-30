# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The media keys of the keyboard and of the headphones, and what Windows says of the song that is playing (beside the
volume and on the lock screen). Windows calls them the System Media Transport Controls. Only for Windows."""

import sys
import time

from pynicotine.logfacility import log
from pynicotine.sdcom import ComCaller

# SystemMediaTransportControlsButton
BUTTONS = {0: "play", 1: "pause", 6: "next", 7: "previous"}
# MediaPlaybackStatus
CLOSED, PLAYING, PAUSED = 0, 3, 4
MUSIC = 1  # MediaPlaybackType
TICKS = 10_000_000     # of Windows, in a second
TIMELINE_INTERVAL = 5  # seconds between updates, as Windows asks for: in between, it counts by itself
TIMELINE_ERROR = 1     # seconds away from what Windows counts, to tell it before (the bar was moved)


class MediaKeys(ComCaller):

    # Methods of ISystemMediaTransportControls
    SET_STATUS, GET_DISPLAY, SET_ENABLED, ADD_BUTTON_PRESSED, REMOVE_BUTTON_PRESSED = 7, 8, 11, 32, 33
    SET_PLAY_ENABLED, SET_PAUSE_ENABLED, SET_PREVIOUS_ENABLED, SET_NEXT_ENABLED = 13, 17, 25, 27
    # Of its display updater
    SET_TYPE, SET_THUMBNAIL, GET_MUSIC, CLEAR_ALL, UPDATE = 7, 11, 12, 16, 17
    # Of the properties of the music
    SET_TITLE, SET_ARTIST = 7, 11
    # Of ISystemMediaTransportControls2
    UPDATE_TIMELINE, ADD_POSITION_REQUESTED, REMOVE_POSITION_REQUESTED = 12, 13, 14
    # Of the timeline
    SET_START, SET_END, SET_MIN_SEEK, SET_MAX_SEEK, SET_POSITION = 7, 9, 11, 13, 15

    def __init__(self, window_handle, on_button, on_seek):
        """on_button("play", "pause", "next" or "previous") and on_seek(seconds) come from a thread of Windows. It
        raises OSError where there are no such controls."""

        super().__init__()
        ctypes = self.ctypes
        self.on_button = on_button
        self.on_seek = on_seek
        self._combase = ctypes.WinDLL("combase.dll")
        self._controls = ctypes.c_void_p()
        self._timeline_controls = ctypes.c_void_p()
        self._token, self._seek_token = ctypes.c_longlong(), ctypes.c_longlong()
        self._shown = self._timeline = None

        factory = self._get_factory("Windows.Media.SystemMediaTransportControls",
                                    "ddb0472d-c911-4a1f-86d9-dc3d71a95f5a")
        try:
            self.call(factory, 6, ctypes.c_void_p(window_handle),
                      ctypes.byref(self.guid("99fa3ff4-1742-42a6-902e-087d41f965ec")), ctypes.byref(self._controls))
        finally:
            self.release(factory)

        self._references = []
        self._handler = self._create_handler("0557e996-7b23-5bae-aa81-ea0d671143a4", self._on_button_pressed)
        self._seek_handler = self._create_handler("44e34f15-bdc0-50a7-ace4-39e91fb753f1", self._on_position_requested)
        self.call(self._controls, self.ADD_BUTTON_PRESSED, ctypes.c_void_p(ctypes.addressof(self._handler)),
                  ctypes.byref(self._token))
        self._start_timeline()

    def _start_timeline(self):

        ctypes = self.ctypes

        try:
            self.call(self._controls, 0, ctypes.byref(self.guid("ea98d2f6-7f3c-4af2-a586-72889808efb1")),
                      ctypes.byref(self._timeline_controls))
            self.call(self._timeline_controls, self.ADD_POSITION_REQUESTED,
                      ctypes.c_void_p(ctypes.addressof(self._seek_handler)), ctypes.byref(self._seek_token))

        except OSError as error:
            # The keys and the title are worth it without the bar
            log.add_debug("Player: no timeline for Windows: %s", error)

    def _get_factory(self, class_name, interface_id):

        ctypes = self.ctypes
        factory = ctypes.c_void_p()
        name = self._create_string(class_name)

        try:
            self.check(self._combase.RoGetActivationFactory(
                name, ctypes.byref(self.guid(interface_id)), ctypes.byref(factory)))
        finally:
            self._combase.WindowsDeleteString(name)

        return factory

    def _create_string(self, text):

        ctypes = self.ctypes
        string = ctypes.c_void_p()
        units = len(text.encode("utf-16-le")) // 2
        self.check(self._combase.WindowsCreateString(
            ctypes.c_wchar_p(text), ctypes.c_uint32(units), ctypes.byref(string)))
        return string

    def _create_handler(self, interface_id, on_event):
        """The object that Windows calls when something is asked for: a table of four functions, as COM wants it. It
        lives as long as this one, so it doesn't count who uses it."""

        ctypes = self.ctypes
        pointer = ctypes.c_void_p
        accepted_ids = {bytes(self.guid(accepted_id)) for accepted_id in (
            "00000000-0000-0000-c000-000000000046",   # IUnknown
            "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90",   # IAgileObject: from any thread
            interface_id
        )}

        def query_interface(this, wanted_id, result):

            is_accepted = ctypes.string_at(wanted_id, 16) in accepted_ids
            ctypes.cast(result, ctypes.POINTER(pointer))[0] = this if is_accepted else None
            return 0 if is_accepted else -0x7FFFBFFE  # E_NOINTERFACE

        def invoke(_this, _controls, event):

            try:
                on_event(pointer(event))

            except Exception as error:  # pylint: disable=broad-except
                log.add_debug("Player: media key: %s", error)

            return 0

        functions = (
            ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer, pointer)(query_interface),
            ctypes.WINFUNCTYPE(ctypes.c_ulong, pointer)(lambda _this: 1),
            ctypes.WINFUNCTYPE(ctypes.c_ulong, pointer)(lambda _this: 1),
            ctypes.WINFUNCTYPE(ctypes.c_long, pointer, pointer, pointer)(invoke)
        )
        table = (pointer * 4)(*(ctypes.cast(function, pointer) for function in functions))
        self._references += [functions, table]
        return pointer(ctypes.addressof(table))

    def _on_button_pressed(self, event):

        button = self.ctypes.c_int(-1)
        self.call(event, 6, self.ctypes.byref(button))

        if button.value in BUTTONS:
            self.on_button(BUTTONS[button.value])

    def _on_position_requested(self, event):

        position = self.ctypes.c_longlong()
        self.call(event, 6, self.ctypes.byref(position))
        self.on_seek(position.value / TICKS)

    # What is playing #

    def show_state(self, is_open, is_playing=False, has_next=False):

        ctypes = self.ctypes

        for method, is_set in ((self.SET_ENABLED, is_open), (self.SET_PLAY_ENABLED, is_open),
                               (self.SET_PAUSE_ENABLED, is_open), (self.SET_PREVIOUS_ENABLED, is_open),
                               (self.SET_NEXT_ENABLED, is_open and has_next)):
            self.call(self._controls, method, ctypes.c_ubyte(is_set))

        self.call(self._controls, self.SET_STATUS,
                  ctypes.c_int(CLOSED if not is_open else PLAYING if is_playing else PAUSED))

    def show_song(self, title, artist, cover_data=None):
        """cover_data: bytes of a PNG. Without one, Windows shows the icon of the program."""

        shown = title, artist, cover_data

        if shown == self._shown:
            return

        self._shown = shown
        ctypes = self.ctypes
        display, music = ctypes.c_void_p(), ctypes.c_void_p()
        self.call(self._controls, self.GET_DISPLAY, ctypes.byref(display))

        try:
            self.call(display, self.CLEAR_ALL)
            self.call(display, self.SET_TYPE, ctypes.c_int(MUSIC))
            self.call(display, self.GET_MUSIC, ctypes.byref(music))

            for method, text in ((self.SET_TITLE, title), (self.SET_ARTIST, artist)):
                string = self._create_string(text)

                try:
                    self.call(music, method, string)
                finally:
                    self._combase.WindowsDeleteString(string)

            if cover_data:
                self._show_cover(display, cover_data)

            self.call(display, self.UPDATE)

        finally:
            self.release(music)
            self.release(display)

    def show_position(self, position, duration, is_playing):
        """In seconds; a duration of 0 takes the bar away. It can be called as often as wanted: Windows is told only
        what it can't count by itself."""

        if not self._timeline_controls:
            return

        position = max(0, min(position or 0, duration))
        now = time.monotonic()

        if self._timeline is not None:
            last_position, last_duration, was_playing, last_time = self._timeline
            elapsed = now - last_time
            expected = min(last_position + (elapsed if was_playing else 0), last_duration)

            if ((duration, is_playing) == (last_duration, was_playing) and abs(position - expected) < TIMELINE_ERROR
                    and (elapsed < TIMELINE_INTERVAL or not is_playing)):
                return

        self._timeline = position, duration, is_playing, now
        ctypes = self.ctypes
        instance, timeline = ctypes.c_void_p(), ctypes.c_void_p()
        name = self._create_string("Windows.Media.SystemMediaTransportControlsTimelineProperties")

        try:
            self.check(self._combase.RoActivateInstance(name, ctypes.byref(instance)))
            self.call(instance, 0, ctypes.byref(self.guid("5125316a-c3a2-475b-8507-93534dc88f15")),
                      ctypes.byref(timeline))

            for method, seconds in ((self.SET_START, 0), (self.SET_END, duration), (self.SET_MIN_SEEK, 0),
                                    (self.SET_MAX_SEEK, duration), (self.SET_POSITION, position)):
                self.call(timeline, method, ctypes.c_longlong(int(seconds * TICKS)))

            self.call(self._timeline_controls, self.UPDATE_TIMELINE, timeline)

        finally:
            self._combase.WindowsDeleteString(name)
            self.release(timeline)
            self.release(instance)

    def forget_position(self):
        """Another song: its position is told at once."""
        self._timeline = None

    def _show_cover(self, display, cover_data):

        ctypes = self.ctypes
        stream, reference = ctypes.c_void_p(), ctypes.c_void_p()
        memory = factory = None

        try:
            create = ctypes.WinDLL("shlwapi.dll").SHCreateMemStream
            create.restype = ctypes.c_void_p
            memory = ctypes.c_void_p(create(cover_data, len(cover_data)))

            if not memory:
                return

            self.check(ctypes.WinDLL("shcore.dll").CreateRandomAccessStreamOverStream(
                memory, 0, ctypes.byref(self.guid("905a0fe1-bc53-11df-8c49-001e4fc686da")), ctypes.byref(stream)))
            factory = self._get_factory("Windows.Storage.Streams.RandomAccessStreamReference",
                                        "857309dc-3fbf-4e7d-986f-ef3b1a07a964")
            self.call(factory, 8, stream, ctypes.byref(reference))
            self.call(display, self.SET_THUMBNAIL, reference)

        except OSError as error:
            # The title and the artist are worth it without the cover
            log.add_debug("Player: no cover for Windows: %s", error)

        finally:
            for pointer in (reference, factory, stream, memory):
                self.release(pointer)

    def close(self):

        if not self._controls:
            return

        try:
            self.show_state(False)
            self.call(self._controls, self.REMOVE_BUTTON_PRESSED, self._token)

            if self._timeline_controls:
                self.call(self._timeline_controls, self.REMOVE_POSITION_REQUESTED, self._seek_token)

        except OSError as error:
            log.add_debug("Player: could not leave the media keys: %s", error)

        self.release(self._timeline_controls)
        self.release(self._controls)
        self._controls = self._timeline_controls = None


def create_media_keys(window_handle, on_button, on_seek):
    """None outside Windows, or if it has no such controls (some editions leave them out)."""

    if sys.platform != "win32" or not window_handle:
        return None

    try:
        return MediaKeys(window_handle, on_button, on_seek)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Player: no media keys: %s", error)
        return None
