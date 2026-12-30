# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The small player.

A thin bar above the status bar to listen to what you already have (finished downloads and your shares). It goes through
the album, the loose songs of your collection or the folder, in order or shuffled, and its cover opens the same player
in a window of its own (sdplayerwindow.py). No playlists to save. Off by default (Settings › Player)."""

import math
import os
import random
import re
import sys
import time

from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine import sdaudio
from pynicotine import sdequalizer
from pynicotine import sdmediakeys
from pynicotine import sdstartmenu
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import get_database
from pynicotine.gtkgui.sdstories import shorten
from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.sdboard import ignore_wheel
from pynicotine.gtkgui.widgets.sdglide import GlidingThumb
from pynicotine.gtkgui.widgets.sdglide import SongClock
from pynicotine.gtkgui.widgets.sdheart import HeartButton
from pynicotine.gtkgui.widgets.sdnote import open_file
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.logfacility import log
from pynicotine.sdautoplay import pick_similar
from pynicotine.sdcollectionitems import format_artist
from pynicotine.sdfind import fold
from pynicotine.sdlistening import Listening
from pynicotine.sdsleep import OFF
from pynicotine.sdsleep import SleepTimer
from pynicotine.sdsleep import SONG
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.theme import add_colors_listener
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.utils import encode_path
from pynicotine.utils import humanize

BAR_HEIGHT = 48  # Like the box headers
TICK_MS = 500
TITLE_WIDTH = 280  # the column of the title...
TITLE_NARROW_WIDTH = 230  # ...in a narrow window, where the song's bar needs the room...
TITLE_PADDING = 8       # of the button that the title is, outside of its column
TITLE_MIN_WIDTH = 72  # ...and the least, in the smallest one: below that the bar was only its thumb
POSITION_MIN_WIDTH = 100
MIN_WIDTH = 620  # what is left of the smallest window: with less, the player would make it wider
SEEK_DELAY_MS = 120  # while the bar is dragged, seek only when it rests a moment
SEEK_HOLD = 1.5      # seconds the bar keeps the chosen point while the player gets there
SEEK_NEAR = 0.1      # seconds from it, to say that it did
COVER_WIDTH = 32
COVER_RADIUS = 4
MAX_SKIPPED = 5      # songs in a row that can't be played: with more, it's a disk that is missing
MAX_NOTE_LETTERS = 40  # of a title, in the note that says it was skipped
WARNING_ICON = "dialog-warning-symbolic"
# Seconds before the end: the next song is given to the player, that opens it for when it's needed, and looks for where
# this one ends for the ear, which can be long before
NEXT_TIME = 25
FADE_TIME = 5        # seconds of two songs at once
RESTART_AFTER = 3    # seconds: later than this, Previous starts the same song again, as every player does


def is_enabled():
    return bool(config.sections["souldigger"].get("player_enabled")) and sdaudio.is_available()


def format_time(seconds):

    if seconds is None:
        return "0:00"

    seconds = int(seconds)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)

    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"

    return f"{minutes}:{seconds:02d}"


class SongInfo(NamedTuple):
    """What a file says of itself. Empty what it doesn't say, but for the title, which is then its name."""

    title: str
    artist: str = ""
    album: str = ""
    year: str = ""
    number: int = 0
    duration: "float | None" = None
    bitrate: "float | None" = None
    sample_rate: "int | None" = None
    bit_depth: "int | None" = None

    @property
    def other_album(self):
        """The album, or "" when it only repeats the name of the song or of the artist."""
        return self.album if fold(self.album)[0] not in {fold(self.title)[0], fold(self.artist)[0]} else ""

    def get_details(self, file_path):
        """"Artist · Album". Without tags, the folder says more than an empty line."""

        return (" · ".join(part for part in (self.artist, self.other_album) if part)
                or os.path.basename(os.path.dirname(file_path)))


def read_song_info(file_path):

    tag = None

    try:
        from pynicotine.external.tinytag import TinyTag  # pylint: disable=import-outside-toplevel

        tag = TinyTag.get(encode_path(file_path), tags=True, duration=True, image=False)

    except Exception as error:  # pylint: disable=broad-except
        log.add_debug("Player: no tags in %s: %s", (file_path, error))

    base_name = os.path.splitext(os.path.basename(file_path))[0]

    if tag is None:
        return SongInfo(base_name.strip())

    number = re.match(r"\s*(\d+)", str(tag.track or ""))
    year = re.search(r"\d{4}", str(tag.year or ""))

    return SongInfo(
        title=(tag.title or "").strip() or base_name.strip(), artist=format_artist(tag.artist),
        album=(tag.album or "").strip(), year=year.group() if year else "",
        number=int(number.group(1)) if number else 0,
        duration=tag.duration if tag.duration and tag.duration > 0 else None, bitrate=tag.bitrate,
        sample_rate=tag.samplerate, bit_depth=tag.bitdepth)


def get_playable_download(selected_transfers, even_if_off=False):
    """The finished song selected in Downloads, or None. With even_if_off, also when the small player is off but
    could play it (the first double click asks, and choosing it turns it on)."""

    is_usable = sdaudio.is_available() if even_if_off else is_enabled()

    if not is_usable or len(selected_transfers) != 1:
        return None

    from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

    transfer = next(iter(selected_transfers))

    if transfer.status != TransferStatus.FINISHED:
        return None

    file_path = core.downloads.get_current_download_file_path(transfer)

    if not sdaudio.is_audio_file(file_path) or not os.path.isfile(file_path):
        return None

    return file_path


def get_folder_songs(file_path):
    """Those of the folder of this one, in name order."""

    folder_path = os.path.dirname(file_path)

    try:
        names = sorted((name for name in os.listdir(folder_path) if sdaudio.is_audio_file(name)),
                       key=str.casefold)
    except OSError:
        return []

    return [os.path.join(folder_path, name) for name in names]


def find_in_folder(file_path, step):
    """The next song of the same folder, or with step -1 the previous one, in name order."""

    songs = get_folder_songs(file_path)
    current = os.path.basename(file_path).casefold()

    for song_path in songs if step > 0 else reversed(songs):
        name = os.path.basename(song_path).casefold()

        if name > current if step > 0 else name < current:
            return song_path

    return None


def put_after(songs, song_path, file_paths):
    """These ones after another, or at the end without one. In no other place: the ones that were there are moved."""

    if not file_paths or not songs:
        return songs

    others = tuple(path for path in songs if path not in file_paths)
    index = others.index(song_path) + 1 if song_path in others else len(others)
    return others[:index] + tuple(file_paths) + others[index:]


def describe_failure(file_path):
    """Why the player couldn't play it."""

    if os.path.isfile(encode_path(file_path)):
        return _("Digsikah can't play this file. Try your usual player.")

    # Moved or deleted since the list was read: no other player would open it either
    return _("This file isn't in its folder anymore.")


class FailedMark(Gtk.Image):
    """Beside the title of a song that the player couldn't play, in every list where it is. Its tooltip says why."""

    __gtype_name__ = "DigsikahFailedMark"

    def __init__(self, **kwargs):
        super().__init__(icon_name=WARNING_ICON, visible=False, **kwargs)
        add_css_class(self, "sd-warn")

    def update(self, player, file_path):
        """Returns why it couldn't be played, or None."""

        reason = describe_failure(file_path) if player is not None and file_path in player.failed_paths else None
        self.set_visible(reason is not None)
        self.set_tooltip_text(reason)
        return reason


class TitleRow(Gtk.Widget):
    """The title and, after it, the rest of the player. The width of the title depends only on the window, never on the
    text, so the song's bar is always in the same place and as long whatever is playing."""

    __gtype_name__ = "DigsikahPlayerTitleRow"

    def __init__(self, title, rest):

        super().__init__(hexpand=True)
        self.title = title
        self.rest = rest

        for child in (title, rest):
            child.set_parent(self)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, _for_size):

        title_min, title_natural, _baseline, _natural_baseline = self.title.measure(orientation, -1)
        rest_min, rest_natural, _baseline, _natural_baseline = self.rest.measure(orientation, -1)

        if orientation == Gtk.Orientation.HORIZONTAL:
            title_width = int((TITLE_MIN_WIDTH + TITLE_PADDING) * get_ui_scale())
            return title_width + rest_min, title_width + rest_natural, -1, -1

        return max(title_min, rest_min), max(title_natural, rest_natural), -1, -1

    def do_size_allocate(self, width, height, _baseline):

        scale = get_ui_scale()
        padding = round(TITLE_PADDING * scale)
        width -= padding
        title_width = int(max(TITLE_NARROW_WIDTH * scale, min(TITLE_WIDTH * scale, width * 0.3)))
        title_width = min(title_width, max(0, width - self.rest.measure(Gtk.Orientation.HORIZONTAL, -1)[0]))
        natural_width = self.title.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        self.title.allocate(min(natural_width, title_width + 2 * padding), height, -1, None)
        position = Graphene.Point()
        position.x, position.y = title_width + padding, 0
        self.rest.allocate(width - title_width, height, -1, Gsk.Transform().translate(position))

    def do_dispose(self):

        for child in (self.title, self.rest):
            if child is not None and child.get_parent() is self:
                child.unparent()

        self.title = self.rest = None
        Gtk.Widget.do_dispose(self)


class CoverButton(Gtk.Button):
    """The cover of the song in the bar, which opens the player in its window. Under the pointer it says so. While the
    window shows it, it isn't here."""

    __gtype_name__ = "DigsikahPlayerCoverButton"

    def __init__(self):

        from pynicotine.gtkgui.sdstatspage import Cover  # pylint: disable=import-outside-toplevel

        super().__init__(valign=Gtk.Align.CENTER, margin_start=TITLE_PADDING)
        self.is_open = False  # what a click does, as it's shown: close the window, or open it
        self.cover = Cover(COVER_WIDTH)
        self.cover.set_icon_name("sd-music-note-symbolic")
        add_css_class(self.cover, "sd-small-cover")
        self.veil = Gtk.Image(icon_name="sd-expand-symbolic", pixel_size=16, can_target=False)
        add_css_class(self.veil, "sd-player-cover-veil")
        overlay = Gtk.Overlay(child=self.cover)
        overlay.add_overlay(self.veil)
        # Nothing is seen of it: it has the colour of the player's window, with Mica since before that one has it
        self.window_background = Gtk.Box(can_target=False)
        add_css_class(self.window_background, "sd-player-background")
        overlay.add_overlay(self.window_background)
        self.set_child(overlay)
        add_css_class(self, "sd-player-cover")

    def set_open(self, is_open):

        self.is_open = is_open
        label = _("Close the player window") if is_open else _("Open the player in a window")
        self.veil.set_from_icon_name("sd-shrink-symbolic" if is_open else "sd-expand-symbolic")
        self.set_tooltip_text(label)
        self.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def set_away(self, is_away, is_at_once=False):
        """The cover is in the window: here there's only its place, with the arrows. is_at_once: another cover covers
        this one until it changes."""

        (add_css_class if is_at_once else remove_css_class)(self, "sd-at-once")
        (add_css_class if is_away else remove_css_class)(self, "sd-away")


class MiniPlayer:

    order = ()  # the songs as they are shuffled
    similar = ()  # those of the queue that the player has put, after the ones you chose
    taken_out = ()  # those you took out of the queue: similar music doesn't bring them back
    added = ()  # the ones you put next that haven't come yet
    media_keys = None
    taskbar = None

    def __init__(self, window, status_bar):

        self.window = window
        self.file_path = None
        self.queue = ()           # the songs that Previous and Next go through: an album, or a list of loose songs
        self.given_queue = ()     # as it was before you put songs next or last
        self.goes_on = False      # it's an album: it plays whole, whatever the option about the end of a song says
        self.is_playing = False
        self.info = None          # SongInfo of the one in the player
        self.is_failed = False
        self.failed_paths = set()  # the songs that couldn't be played, until they can or Digsikah closes
        self._step = 0            # how the song was reached: 0, you chose it; 1 or -1, going through the others
        self._num_skipped = 0     # in a row
        self.covers = None
        self._cover_data = None   # of the song, as PNG, for the controls of Windows
        self._cover_texture = None  # the same one, for the player in a window
        self._are_keys_tried = False
        self.window_view = None   # the player in its window, made the first time
        self.listening = Listening(get_database)
        self.sleep = SleepTimer()
        self._is_silenced = False  # by the sleep timer, that gives the volume back once the song has stopped
        self.file_callbacks = []  # called when another song starts, or none, and when it's paused or goes on
        self._timer_id = None
        self._save_id = None
        self._updating = False
        self._last_state = None
        self._tag_duration = None
        self._times_logged = False
        self._is_missing = False
        self._seek_id = None
        self._seek_value = None
        self._seek_hold_until = 0
        self._accel_label = Gtk.accelerator_get_label(Gdk.KEY_space, Gdk.ModifierType.CONTROL_MASK)

        self.player_bar = Gtk.Box(accessible_role=Gtk.AccessibleRole.GROUP, visible=False,
                                  height_request=BAR_HEIGHT, valign=Gtk.Align.END)
        self.player_bar.update_property([Gtk.AccessibleProperty.LABEL], [_("Player")])
        add_css_class(self.player_bar, "sd-player")

        self.play_button = Gtk.Button(icon_name="sd-play-filled-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(self.play_button, "sd-player-play")
        self.play_button.connect("clicked", self.on_toggle)

        self.previous_button = Gtk.Button(icon_name="sd-previous-filled-symbolic", tooltip_text=_("Previous"),
                                          valign=Gtk.Align.CENTER)
        self.previous_button.connect("clicked", self.on_previous)
        self.next_button = Gtk.Button(icon_name="sd-next-filled-symbolic", tooltip_text=_("Next"),
                                      valign=Gtk.Align.CENTER)
        self.next_button.connect("clicked", self.on_next)

        for button, label in ((self.previous_button, _("Previous")), (self.next_button, _("Next"))):
            button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            add_css_class(button, "sd-icon-button")
            add_css_class(button, "sd-player-skip")

        self.cover_button = CoverButton()
        self.cover_button.connect("clicked", self.on_cover_clicked)
        self.cover_button.set_open(False)
        # Whether the window is covered is only known by looking
        self.cover_pointer = Gtk.EventControllerMotion()
        self.cover_pointer.connect("enter", self.on_cover_pointed)
        self.cover_pointer.connect("leave", self.on_cover_left)
        self.cover_button.add_controller(self.cover_pointer)
        press = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        press.connect("pressed", self.on_cover_pressed)
        self.cover_button.add_controller(press)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.title_label = Gtk.Label(xalign=0, ellipsize=3)
        add_css_class(self.title_label, "sd-player-title")
        self.details_label = Gtk.Label(xalign=0, ellipsize=3)
        add_css_class(self.details_label, "sd-player-details")
        text_box.append(self.title_label)
        text_box.append(self.details_label)
        # As wide as its text, not as the column: that is what is clicked
        self.title_button = Gtk.Button(child=text_box, valign=Gtk.Align.CENTER)
        add_css_class(self.title_button, "sd-player-song")
        self.title_button.connect("clicked", self.on_show_song)

        # Beside what it marks, and not at the end of its column
        self.heart = HeartButton(self.on_heart_clicked, is_in_row=False)
        self.heart.set_visible(False)
        title_box = Gtk.Box()
        title_box.append(self.title_button)
        title_box.append(self.heart)

        # The times next to the bar, and the line between the song and its controls: with a long title, it and the
        # time looked like one text
        title_separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER,
                                        margin_start=16, margin_end=16)
        self.position_label = Gtk.Label(xalign=1, width_chars=5, margin_end=20)
        self.duration_label = Gtk.Label(xalign=0, width_chars=5)

        for label in (self.position_label, self.duration_label):
            add_css_class(label, "sd-player-time")

        # The number on the right: the whole length, or (clicked) the time left counting down to 0, and back, as in
        # Windows Media Player. The choice is remembered
        self.duration_button = Gtk.Button(child=self.duration_label, margin_start=16, margin_end=12,
                                          valign=Gtk.Align.CENTER)
        add_css_class(self.duration_button, "sd-player-time-button")
        self.duration_button.connect("clicked", self.on_duration_clicked)
        self._duration = self._position = None
        self._update_duration_button()

        self.position_scale = Gtk.Scale(hexpand=True, width_request=POSITION_MIN_WIDTH, valign=Gtk.Align.CENTER,
                                        draw_value=False, adjustment=Gtk.Adjustment(lower=0, upper=1, step_increment=5))
        self.position_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Position")])
        self.position_scale.connect("change-value", self.on_seek)
        ignore_wheel(self.position_scale)
        self.song_clock = SongClock()
        self._album_paths = None, False  # of two songs, and whether the second one follows the first in its album
        self.position_thumb = GlidingThumb(self.position_scale, self.song_clock)

        # Click the speaker to mute, and again to get the sound back as it was (as in Windows' volume control)
        self.muted = False
        self.volume_button = Gtk.Button(icon_name="sd-speaker-symbolic", margin_end=8, valign=Gtk.Align.CENTER)
        add_css_class(self.volume_button, "sd-icon-button")
        add_css_class(self.volume_button, "sd-player-volume-icon")
        self.volume_button.connect("clicked", self.on_mute_clicked)
        self.volume_scale = Gtk.Scale(width_request=76, valign=Gtk.Align.CENTER, draw_value=False,
                                      adjustment=Gtk.Adjustment(lower=0, upper=100, step_increment=5,
                                                                page_increment=10))
        self.volume_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Volume")])
        self.volume_scale.set_value(self._get_saved_volume())
        self.volume_scale.connect("value-changed", self.on_volume_changed)
        self._update_mute_button()

        separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER,
                                  margin_start=12, margin_end=12)

        for line in (title_separator, separator):
            add_css_class(line, "sd-bar-sep")
            add_css_class(line, "sd-player-separator")

        open_label = (_("Open with the Windows player") if sys.platform == "win32"
                      else _("Open with your usual player"))
        self.open_button = Gtk.Button(icon_name="sd-open-external-symbolic", tooltip_text=open_label, margin_end=8,
                                      valign=Gtk.Align.CENTER)
        self.open_button.update_property([Gtk.AccessibleProperty.LABEL], [open_label])
        self.open_button.connect("clicked", self.on_open_external)

        self.close_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Close the player"),
                                       valign=Gtk.Align.CENTER)
        self.close_button.update_property([Gtk.AccessibleProperty.LABEL], [_("Close the player")])
        self.close_button.connect("clicked", self.on_close)

        for button in (self.open_button, self.close_button):
            add_css_class(button, "sd-icon-button")

        controls = Gtk.Box(valign=Gtk.Align.CENTER)

        for widget in (title_separator, self.position_label, self.position_scale, self.duration_button,
                       self.volume_button, self.volume_scale, separator, self.open_button, self.close_button):
            controls.append(widget)

        buttons = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)

        for button in (self.previous_button, self.play_button, self.next_button):
            buttons.append(button)

        self.open_separator = separator
        # 4 of the 16 px at the sides are inside what gets cut: the keyboard ring of the first and last buttons fits
        self.content = Gtk.Box(spacing=12 - TITLE_PADDING, margin_start=4, margin_end=4)
        self.content.append(buttons)
        self.content.append(self.cover_button)
        self.content.append(TitleRow(title_box, controls))
        self.player_bar.append(AdaptiveWidth(self.content, MIN_WIDTH, self.on_width))

        self._status_bar = status_bar
        self.place(None)

        # Ctrl+Space and the Play items of the menus
        self.play_file_action = Gio.SimpleAction(name="sd-play-file", parameter_type=GLib.VariantType("s"))
        self.play_file_action.connect("activate", self.on_play_file_action)
        self.toggle_action = Gio.SimpleAction(name="sd-player-toggle")
        self.toggle_action.connect("activate", self.on_toggle_action)
        window.application.add_action(self.play_file_action)
        window.application.add_action(self.toggle_action)
        window.application._set_accels_for_action(  # pylint: disable=protected-access
            "app.sd-player-toggle", ["<Primary>space"])
        sdspace.set_player(self.on_space)
        self.update_enabled()

    def on_width(self, width):
        """In the smallest windows there's no room for everything: opening it with another player is what is used the
        least, and then the cover."""

        for widget in (self.cover_button, self.open_separator, self.open_button):
            widget.set_visible(True)

        for widgets in ((self.open_separator, self.open_button), (self.cover_button,)):
            if self.content.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= width:
                break

            for widget in widgets:
                widget.set_visible(False)

        return GLib.SOURCE_REMOVE

    def place(self, overlay_box, has_page_margin=False):
        """At the end of the box of a page that covers the sections, or with None, over the status bar.
        has_page_margin: the page already leaves 12 px under it. The gap is always the 12 px between boxes, and the
        same under the player as above the page."""

        is_under_page = overlay_box is not None and not has_page_margin
        (add_css_class if is_under_page else remove_css_class)(self.player_bar, "sd-player-under-page")

        parent = self.player_bar.get_parent()
        new_parent = overlay_box or self._status_bar.get_parent()

        if parent is new_parent:
            return

        if parent is not None:
            parent.remove(self.player_bar)

        if overlay_box is not None:
            overlay_box.append(self.player_bar)
        else:
            new_parent.insert_child_after(self.player_bar, self._status_bar.get_prev_sibling())

    # Settings #

    @staticmethod
    def _get_saved_volume():
        return max(0, min(100, int(config.sections["souldigger"].get("player_volume", 70))))

    def update_enabled(self):
        """Called when the option changes in Settings: without it, there's no bar, menu item or shortcut."""

        enabled = is_enabled()
        self.play_file_action.set_enabled(enabled)
        self.toggle_action.set_enabled(enabled)

        if not enabled:
            self.close()

    # Playing #

    def play_file(self, file_path, queue=(), goes_on=True, step=0):
        """queue: the songs it's one of, for Previous and Next. goes_on: with the next one when it ends. step: 1 or -1
        when it's just the next song in that direction and not one you chose: if it can't be played, it's skipped."""

        self._num_skipped = 0
        self._open_file(file_path, queue, goes_on, step)

    def _open_file(self, file_path, queue, goes_on, step, is_sounding=False):
        """is_sounding: the one before has gone on with this one by itself."""

        backend = sdaudio.get_backend()

        if backend is None or not file_path:
            return

        self._start_media_keys()

        if self.media_keys is not None:
            self.media_keys.forget_position()

        if file_path != self.file_path:
            self._cover_data = self._cover_texture = None

        self.file_path = file_path
        self._step = step
        self._take_queue(tuple(queue), step)
        self.goes_on = bool(queue) and goes_on
        self._update_order()
        self._add_similar()
        next_files = self.get_next_files()
        self.added = tuple(song_path for song_path in self.added if song_path in next_files)
        self.next_button.set_sensitive(self._get_file(1) is not None)
        self._cancel_seek()
        self._times_logged = False
        self.is_failed = False
        self.info = read_song_info(file_path)
        title, details = self.info.title, self.info.get_details(file_path)
        self._tag_duration = self.info.duration
        self.listening.start(file_path, self.info.artist, self.info.title, self.info.album)
        self._show_cover()
        self.title_label.set_text(title)
        self._update_title_button()
        self.details_label.set_text(details)
        self.details_label.set_tooltip_text(file_path)
        self.position_label.set_text(format_time(0))
        self._duration, self._position = self._tag_duration, 0
        self._show_duration()
        self._set_position(0, self._tag_duration or 1)
        self._last_state = None

        self._give_equalizer(backend)

        # Windows takes seconds to say that a file isn't there
        self._is_missing = not is_sounding and not os.path.isfile(encode_path(file_path))

        if self._is_missing:
            backend.close()

        elif not is_sounding and backend.open(file_path):
            backend.set_volume(self._get_volume())
            backend.play()

        self._set_bar_visible(True)
        self._update()

        if self._timer_id is None:
            self._timer_id = GLib.timeout_add(TICK_MS, self._update)

        self._tell_file()

    def _show_cover(self):

        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui.sdstatspage import LooseSong

        cover = self.cover_button.cover

        if self.file_path is None:
            cover.clear()
            return

        if self.covers is None:
            # pylint: disable-next=import-outside-toplevel
            from pynicotine.gtkgui.sdstatsdata import CoverLoader
            self.covers = CoverLoader(max_covers=100)

        file_path = self.file_path
        song = LooseSong(self.info.title, self.info.artist, (os.path.dirname(file_path),), file_path)

        def on_read(textures):
            """The one before stays until this one is read: in an album they are the same."""

            if file_path != self.file_path:
                return

            if textures:
                cover.show_texture(file_path, textures[0])
            else:
                cover.clear()

            self._cover_texture = textures[0] if textures else None

            if self.media_keys is not None:
                self._cover_data = textures[0].save_to_png_bytes().get_data() if textures else None

            self._update_media_keys()

        self.covers.get(file_path, song, on_read)

    def is_in_collection(self, file_path=None):
        """Without a file, the song in the player."""

        file_paths = getattr(core.shares, "file_path_index", None) if core.shares is not None else None
        return bool(file_paths) and (file_path or self.file_path) in file_paths

    def _update_title_button(self):
        """It goes to the song in your collection, if it's there; if not, it's only a text."""

        is_shared = self.is_in_collection()
        self.title_button.set_can_target(is_shared)
        self.title_button.set_focusable(is_shared)
        self.title_button.set_tooltip_text(_("Show in your collection") if is_shared else None)
        self.heart.set_visible(is_shared)
        self.update_heart()

    def _get_lists(self):
        return self.window.sd_users.own_profile.collection_page.lists

    def update_heart(self):
        if self.file_path is not None and self.heart.get_visible():
            self.heart.set_on(self._get_lists().lists.is_favorite(self.file_path))
            self._update_taskbar()

    def on_heart_clicked(self):
        self._get_lists().toggle_favorite(self.file_path, self.info)

    # Media keys #

    def _start_media_keys(self):
        """With the first song: until then, they are for the other programs."""

        if self._are_keys_tried:
            return

        self._are_keys_tried = True

        if sys.platform != "win32":
            return

        # Windows takes the name and the icon of the program from there
        sdstartmenu.update()
        surface = self.window.get_surface()

        # The key is told from a thread of Windows
        self.media_keys = sdmediakeys.create_media_keys(
            surface.get_handle() if surface is not None else None,
            lambda button: GLib.idle_add(self.on_media_key, button),
            lambda position: GLib.idle_add(self.on_media_seek, position))

        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui.sdtaskbar import create_taskbar_player

        self.taskbar = create_taskbar_player(
            self.window.widget, lambda button: GLib.idle_add(self.on_taskbar_button, button))

        if self.taskbar is not None:
            add_colors_listener(self._update_taskbar)

    def _update_taskbar(self):

        if self.taskbar is None:
            return

        try:
            if self.file_path is None:
                self.taskbar.hide()
                return

            self.taskbar.show(
                is_playing=self.is_playing, has_next=self._get_file(1) is not None, is_failed=self.is_failed,
                is_favorite=self._get_lists().lists.is_favorite(self.file_path) if self.is_in_collection() else None)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player in the taskbar: %s", error)

    def on_taskbar_button(self, button):

        from pynicotine.gtkgui import sdtaskbar  # pylint: disable=import-outside-toplevel

        if button == sdtaskbar.HEART:
            if self.is_in_collection():
                self.on_heart_clicked()

            return GLib.SOURCE_REMOVE

        return self.on_media_key({
            sdtaskbar.PREVIOUS: "previous",
            sdtaskbar.TOGGLE: "pause" if self.is_playing else "play",
            sdtaskbar.NEXT: "next"
        }[button])

    def _update_media_keys(self):

        self._update_taskbar()

        if self.media_keys is None:
            return

        try:
            if self.file_path is None:
                self.media_keys.show_state(False)
                return

            self.media_keys.show_state(True, self.is_playing, self._get_file(1) is not None)
            self.media_keys.show_song(self.info.title, self.info.artist, self._cover_data)

        except OSError as error:
            log.add_debug("Player: media keys: %s", error)

    def _show_media_position(self, position, duration, is_playing):

        if self.media_keys is None:
            return

        try:
            self.media_keys.show_position(position, duration, is_playing)

        except OSError as error:
            log.add_debug("Player: media keys: %s", error)

    def on_media_seek(self, position):
        """The bar of Windows was moved."""

        self._seek_to(position)
        return GLib.SOURCE_REMOVE

    def on_media_key(self, button):

        if self.file_path is None:
            return GLib.SOURCE_REMOVE

        if button == "next":
            self.on_next()

        elif button == "previous":
            self.on_previous()

        elif (button == "play") != self.is_playing:
            self.toggle()

        return GLib.SOURCE_REMOVE

    def _tell_file(self):

        self._update_media_keys()

        for callback in self.file_callbacks:
            callback()

    def _get_file(self, step):
        """The next song, or with step -1 the previous one: of its album or list, and without one, of its folder."""

        if self.is_shuffled() and self.file_path in self.order:
            songs = self.order
        elif self.file_path in self.queue:
            songs = self.queue
        else:
            return find_in_folder(self.file_path, step)

        index = songs.index(self.file_path) + step
        return songs[index] if 0 <= index < len(songs) else None

    def get_next_files(self):
        """The songs that come after this one, as Next goes through them."""

        if self.file_path is None:
            return ()

        songs = self.order if self.is_shuffled() and self.file_path in self.order else self.queue

        if self.file_path not in songs:
            songs = get_folder_songs(self.file_path)

        if self.file_path not in songs:
            return ()

        return tuple(songs[songs.index(self.file_path) + 1:])

    # Next or last #

    def _take_queue(self, queue, step):
        """Another list takes the place of the one before, with the songs you had put next. With another song of the
        same list, they still come next."""

        if queue == self.queue:
            return

        if queue and queue == self.given_queue and not step:
            if self.file_path not in self.queue:
                # You had taken it out, and now you want it: the list is whole again
                self.queue = queue
                self.similar = self.taken_out = ()

            self._put_next(self.added)
            return

        self.queue = self.given_queue = queue
        self.added = self.similar = self.taken_out = ()

    def _put_next(self, file_paths):
        self.queue = put_after(self.queue, self.file_path, file_paths)
        self.order = put_after(self.order, self.file_path, file_paths)

    def can_add(self, file_path=None):
        """Not after a song that ended or can't be played: nothing would come next until you play something else. Nor
        the same one that is in the player."""

        return (self.file_path is not None and file_path != self.file_path and not self.is_failed
                and self._last_state != sdaudio.ENDED)

    def add_files(self, file_paths, is_next):
        """After the song in the player, or after all the others. One that was in the list already is moved. Returns
        what undoes it, or None if there's nothing to add."""

        file_paths = tuple(song_path for song_path in dict.fromkeys(file_paths) if song_path != self.file_path)

        if not self.can_add() or not file_paths:
            return None

        before = self.queue, self.order, self.added
        self.similar = tuple(song_path for song_path in self.similar if song_path not in file_paths)
        self._keep_folder()

        others = tuple(song_path for song_path in self.added if song_path not in file_paths)

        if is_next:
            self.added = file_paths + others
            self._put_next(self.added)

        elif self._goes_to_next():
            # The last of yours: the ones that the player goes on with come after
            self.added = others
            last_path = ([self.file_path] + [song_path for song_path in self.get_next_files()
                                             if song_path not in self.similar and song_path not in file_paths])[-1]
            self.queue = put_after(self.queue, last_path if self.similar else None, file_paths)
            self.order = put_after(self.order, last_path if self.similar else None, file_paths)

        else:
            # It would stop at the end of this song: the last one is the last you put
            self.added = others + file_paths
            self._put_next(self.added)

        after = self.queue
        self._update_next_files()

        def undo():

            if self.file_path is None:
                return

            if self.queue is after and self.file_path in (before[0] or get_folder_songs(self.file_path)):
                self.queue, self.order, self.added = before
            else:
                # Another song has started since: only the ones that haven't come go
                gone = set(file_paths) & set(self.get_next_files())
                self.queue, self.order, self.added = (
                    tuple(song_path for song_path in songs if song_path not in gone)
                    for songs in (self.queue, self.order, self.added))

            self._update_order()
            self._update_next_files()

        return undo

    def _get_order(self):
        """(name of the attribute, songs) that Next goes through."""

        name = "order" if self.is_shuffled() and self.file_path in self.order else "queue"
        return name, getattr(self, name)

    def take_out(self, file_path):
        """Out of what comes next. Returns what undoes it, or None if it wasn't there."""

        if file_path not in self.get_next_files():
            return None

        self._keep_folder()
        playing_path = self.file_path
        before = self.queue, self.order, self.added, self.similar
        self.queue, self.order, self.added, self.similar = after = tuple(
            tuple(song_path for song_path in songs if song_path != file_path) for songs in before)
        self.taken_out += (file_path,)
        self._update_next_files()

        def put_back(songs, old_songs):
            """After the one it went after or, if that has been heard already, after the one that plays."""

            if not songs:
                return songs

            index = songs.index(self.file_path)

            for song_path in reversed(old_songs[:old_songs.index(file_path)]):
                if song_path in songs:
                    index = max(index, songs.index(song_path))
                    break

            return put_after(songs, songs[index], (file_path,))

        def undo():

            if self.file_path not in before[0] or file_path in self.queue or self.file_path not in self.queue:
                # Another music has started since
                return

            self.taken_out = tuple(song_path for song_path in self.taken_out if song_path != file_path)

            now = self.queue, self.order, self.added, self.similar

            if self.file_path == playing_path and all(new is old for new, old in zip(now, after)):
                self.queue, self.order, self.added, self.similar = before
            else:
                self.queue = put_back(self.queue, before[0])
                self.order = put_back(self.order, before[1]) if self.order and before[1] else ()

                if file_path in before[3]:
                    self.similar += (file_path,)

            self._update_order()
            self._update_next_files()

        return undo

    def move_next(self, file_path, index):
        """To another place among the songs that come next: 0 is the first. Returns whether it has moved."""

        next_files = list(self.get_next_files())

        if file_path not in next_files:
            return False

        index = max(0, min(index, len(next_files) - 1))

        if next_files.index(file_path) == index:
            return False

        self._keep_folder()
        next_files.remove(file_path)
        next_files.insert(index, file_path)
        name, songs = self._get_order()
        setattr(self, name, songs[:songs.index(self.file_path) + 1] + tuple(next_files))

        # The ones you have put next are those at the front. This one is among them if that's where it is now
        added = []

        for song_path in next_files:
            if song_path != file_path and song_path not in self.added:
                break

            added.append(song_path)

        self.added = tuple(added)

        if any(song_path not in self.similar for song_path in next_files[index + 1:]):
            # Among the ones you chose, it's one of them
            self.similar = tuple(song_path for song_path in self.similar if song_path != file_path)

        self._update_next_files()
        return True

    def _keep_folder(self):
        """The songs of the folder become the list, to put others in it."""

        if self.file_path not in self.queue:
            songs = tuple(get_folder_songs(self.file_path))
            self.queue = songs if self.file_path in songs else (self.file_path,)

    # Similar music #

    def _add_similar(self):
        """In the last song, others of your collection like it come next. Not after one that you play alone."""

        if (not config.sections["souldigger"].get("player_similar") or not self._goes_to_next()
                or self._get_file(1) is not None):
            return

        page = self.window.sd_users.own_profile.collection_page

        if not page.load_items():
            # The tags are being read: at the end of the song, again
            return

        loose_songs, album_songs = page.get_all_songs()
        songs = (*loose_songs, *album_songs)
        file_paths = pick_similar(
            songs, self.file_path, (*(self.queue or get_folder_songs(self.file_path)), *self.taken_out))

        if not file_paths:
            return

        self._keep_folder()
        self.queue += file_paths
        self.order = self.order and self.order + file_paths
        self.similar += file_paths

    def update_similar(self):
        """It has been turned on or off, also for the song in the player."""

        if self.file_path is None:
            return

        if config.sections["souldigger"].get("player_similar"):
            self._add_similar()
        else:
            gone = set(self.similar) & set(self.get_next_files())
            self.queue, self.order, self.similar = (
                tuple(song_path for song_path in songs if song_path not in gone)
                for songs in (self.queue, self.order, self.similar))

        self._update_next_files()

    def is_similar_next(self):
        """Whether what you chose is over, and only what the player has put is left."""

        next_files = self.get_next_files()
        return bool(next_files) and set(next_files) <= set(self.similar)

    # Sleep timer #

    def set_sleep(self, choice):

        self.sleep.set(choice)
        backend = sdaudio.get_backend()

        if backend is not None and self.file_path is not None:
            # It may have been going down already
            backend.set_volume(self._get_volume())

        self._tell_file()

    def get_minutes_to_sleep(self):
        """At least one. None if it's off, or when the song ends and its length isn't known."""

        if self.sleep.choice != SONG:
            return self.sleep.get_minutes_left()

        if not self._duration:
            return None

        return max(1, math.ceil((self._duration - (self._position or 0)) / 60))

    def _sleep_after_song(self):

        if self.sleep.choice != SONG:
            return False

        self.sleep.set(OFF)
        self._tell_file()
        return True

    def _update_sleep(self, backend, state):
        """Whether it's time, and the song has been paused: tomorrow it goes on from here."""

        if self._is_silenced:
            self._is_silenced = False
            backend.set_volume(self._get_volume())

        if self.sleep.is_over():
            self.sleep.set(OFF)
            is_playing = state in {sdaudio.PLAYING, sdaudio.LOADING}

            if is_playing:
                backend.pause()

            self._is_silenced = True
            self._tell_file()
            return is_playing

        if self.sleep.get_loudness() < 1:
            backend.set_volume(self._get_volume())

        return False

    def _update_next_files(self):
        self.next_button.set_sensitive(self._get_file(1) is not None)
        self._tell_file()

    # Shuffle #

    @staticmethod
    def is_shuffled():
        return bool(config.sections["souldigger"].get("player_shuffle"))

    def _update_order(self):
        """The same songs keep the order they were given: Previous goes back to what you heard. The one that plays goes
        first when they are shuffled, so that all the others come after it, and before them the ones you put next."""

        if not self.is_shuffled():
            self.order = ()
            return

        songs = self.queue if self.file_path in self.queue else get_folder_songs(self.file_path)

        if self.file_path in self.order and len(self.order) == len(songs) and set(self.order) == set(songs):
            return

        if self.file_path in self.similar:
            # What you chose is over, and doesn't come back
            index = songs.index(self.file_path) + 1
            others = list(songs[index:])
            random.shuffle(others)
            self.order = put_after((*songs[:index], *others), self.file_path, self.added)
            return

        others = [song_path for song_path in songs if song_path != self.file_path and song_path not in self.similar]
        random.shuffle(others)
        self.order = put_after((self.file_path, *others, *self.similar), self.file_path, self.added)

    def set_shuffled(self, is_shuffled):

        config.sections["souldigger"]["player_shuffle"] = is_shuffled
        self._queue_save()

        if self.file_path is None:
            return

        self.order = ()
        self._update_order()
        self._put_next(self.added)
        self._update_next_files()

    # Equalizer #

    @staticmethod
    def get_equalizer():
        """Whether it's on, the name of its preset, and how many decibels each band goes up or down."""

        options = config.sections["souldigger"]
        preset = options.get("player_equalizer_preset")

        if preset not in sdequalizer.PRESETS:
            preset = sdequalizer.CUSTOM

        return (bool(options.get("player_equalizer")), preset,
                sdequalizer.get_gains(preset, options.get("player_equalizer_gains")))

    def set_equalizer(self, is_on=None, preset=None, gains=None):
        """What changes of it. gains: the ones of your own, which become the preset."""

        options = config.sections["souldigger"]

        if is_on is not None:
            options["player_equalizer"] = is_on

        if gains is not None:
            options["player_equalizer_gains"] = list(gains)
            preset = sdequalizer.CUSTOM

        if preset is not None:
            options["player_equalizer_preset"] = preset

        self._queue_save()
        backend = sdaudio.get_backend()

        if backend is not None and self.file_path is not None:
            self._give_equalizer(backend)

    def _give_equalizer(self, backend):

        if not sdaudio.has_equalizer():
            return

        is_on, _preset, gains = self.get_equalizer()
        backend.set_equalizer(is_on, gains)
        backend.set_seamless(self.get_transition() != "pause")

        # The usual player is loading the song again: as soon as it can, it goes on from where it was
        if backend.is_landing():
            GLib.timeout_add(30, backend.is_landing)

    # From one song to the next #

    @staticmethod
    def get_transition():
        """"pause", "seamless" or "fade"."""
        return config.sections["souldigger"].get("player_transition") if sdaudio.has_equalizer() else "pause"

    def update_transition(self):

        backend = sdaudio.get_backend()

        if backend is not None and self.file_path is not None:
            self._give_equalizer(backend)

            if sdaudio.has_equalizer():
                # What was ready was for the other way: it's given again if it's still needed
                backend.set_next(None)

    def _go_on(self, backend, state):
        """Whether another song sounds already, because it doesn't wait for this one to end."""

        transition = self.get_transition()

        if transition not in {"seamless", "fade"}:
            return False

        moved_to = backend.take_moved()

        if moved_to is not None:
            self._num_skipped = 0
            self._open_file(moved_to, self.queue, self.goes_on, step=1, is_sounding=True)
            return True

        # While the bar is being moved, it isn't known yet where the song will be
        if state != sdaudio.PLAYING or self._seek_id is not None:
            return False

        position = backend.get_position()
        duration = self._get_known_duration(backend, position) or backend.get_duration()

        if not position or not duration:
            return False

        next_path, fade = None, 0

        # A song that was ready isn't any more after going back, or when it has been taken out of the list
        if duration - position <= NEXT_TIME and self.sleep.choice != SONG:
            next_path = self._get_file_after_end()

            if transition == "fade" and duration > 4 * FADE_TIME:
                fade = FADE_TIME

        backend.set_next(next_path if fade or transition == "seamless" else None, fade,
                         bool(fade and next_path) and self._is_next_of_album(next_path))
        return False

    def _is_next_of_album(self, next_path):
        """Whether it's the one that comes after this one in the same album, whose music may not stop between them."""

        paths = self.file_path, next_path

        if self._album_paths[0] != paths:
            info, next_info = self.info, read_song_info(next_path)
            self._album_paths = paths, bool(
                info.album and info.album == next_info.album and info.number and next_info.number == info.number + 1
                and os.path.dirname(self.file_path) == os.path.dirname(next_path))

        return self._album_paths[1]

    def is_equalizer_failing(self):
        """It's on, but this song can't go through it."""

        backend = sdaudio.get_backend()
        return (sdaudio.has_equalizer() and self.file_path is not None and self.get_equalizer()[0]
                and not self.is_failed and not backend.is_equalized)

    def _goes_to_next(self):
        # Shuffled songs are to listen to for a while: they go on
        return self.goes_on or self.is_shuffled() or config.sections["souldigger"].get("player_end") == "next"

    def _get_file_after_end(self):

        self._add_similar()
        return self._get_file(1) if self._goes_to_next() or self.added else None

    def _skip_failed(self):
        """A song that can't be played doesn't leave the album in silence. Whether it went to another one: not from a
        song you chose, which says why, nor after some in a row, as when a whole disk is missing."""

        if not self._step or self._num_skipped >= MAX_SKIPPED:
            return False

        next_path = self._get_file(self._step)

        if next_path is None:
            return False

        self._num_skipped += 1

        if self._num_skipped > 1:
            text = ngettext("%s song skipped: it can't be played", "%s songs skipped: they can't be played",
                            self._num_skipped) % humanize(self._num_skipped)
        else:
            text = _("“%s” skipped: it can't be played") % shorten(self.info.title, MAX_NOTE_LETTERS)

        show_note(text, WARNING_ICON)
        self._open_file(next_path, self.queue, self.goes_on, self._step)
        return True

    def _get_state(self, backend):
        return sdaudio.FAILED if self._is_missing else backend.get_state()

    def _set_bar_visible(self, visible):
        """The player is one more box under the section's box, aligned with it. The page's own 12 px at the bottom are
        the gap between the two, and under the player there are as many (see the CSS)."""
        self.player_bar.set_visible(visible)

    def toggle(self):

        backend = sdaudio.get_backend()

        if backend is None or self.file_path is None:
            return

        state = self._get_state(backend)

        if state == sdaudio.ENDED:
            # The song had ended: start it again
            self.play_file(self.file_path, self.queue, self.goes_on)
            return

        if state == sdaudio.FAILED:
            return

        if state in {sdaudio.PLAYING, sdaudio.LOADING}:
            # The button already says "Pause" while the song is being opened
            backend.pause()
        else:
            backend.play()

        self._update()

    def close(self):

        backend = sdaudio.get_backend() if self.file_path is not None else None

        if backend is not None:
            backend.close()

        self._cancel_seek()
        self.song_clock.set(0, 0, is_running=False)
        self.listening.stop()
        self.file_path = self.info = None
        self.queue = self.given_queue = self.added = self.order = self.similar = self.taken_out = ()
        self.sleep.set(OFF)
        self.goes_on = self.is_playing = False
        self._set_bar_visible(False)

        if self.window_view is not None:
            self.window_view.close()

        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

        self._tell_file()

    def destroy(self):

        self.close()

        if self.media_keys is not None:
            self.media_keys.close()
            self.media_keys = None

        if self.taskbar is not None:
            self.taskbar.destroy()
            self.taskbar = None

        if self.window_view is not None:
            self.window_view.destroy()
            self.window_view = None

        if self._save_id is not None:
            GLib.source_remove(self._save_id)
            self._save_id = None

    def _set_position(self, position, duration, is_running=False):

        self._updating = True
        self.position_scale.set_range(0, max(duration, 1))
        self.position_scale.set_value(min(position, duration))
        self._updating = False
        self.song_clock.set(min(position, duration), max(duration, 1), is_running)

    def _update(self):

        backend = sdaudio.get_backend()

        if backend is None or self.file_path is None:
            self._timer_id = None
            return False

        state = self._get_state(backend)
        self._log_notes()

        if self._go_on(backend, state):
            return True

        if state == sdaudio.ENDED and self._last_state != sdaudio.ENDED:
            next_path = None if self._sleep_after_song() else self._get_file_after_end()

            if next_path:
                self.play_file(next_path, self.queue, self.goes_on, step=1)
                return True

        if state == sdaudio.FAILED and self._last_state != sdaudio.FAILED:
            self.failed_paths.add(self.file_path)

            if self._skip_failed():
                return True

        elif state == sdaudio.PLAYING:
            self._num_skipped = 0

            if self.file_path in self.failed_paths:
                self.failed_paths.discard(self.file_path)
                self._tell_file()

        self._last_state = state

        if self._update_sleep(backend, state):
            state = self._last_state = sdaudio.PAUSED

        if self.sleep.is_on and self.window_view is not None:
            self.window_view.update_sleep_time()

        is_playing = (state in {sdaudio.PLAYING, sdaudio.LOADING})

        if is_playing != self.is_playing:
            self.is_playing = is_playing
            self._tell_file()

        label = _("Pause") if is_playing else _("Play")
        self.play_button.set_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")
        self.play_button.set_tooltip_text(f"{label} ({self._accel_label})")
        self.play_button.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self.play_button.set_sensitive(state != sdaudio.FAILED)
        self.position_scale.set_sensitive(state != sdaudio.FAILED)

        if (state == sdaudio.FAILED) != self.is_failed:
            self.is_failed = not self.is_failed
            self._tell_file()

        if state == sdaudio.FAILED:
            text = describe_failure(self.file_path)
            self.details_label.set_text(text)
            self.details_label.set_tooltip_text(text)  # in a narrow window it's cut
            add_css_class(self.details_label, "sd-player-error")
            return True

        self.details_label.remove_css_class("sd-player-error")
        position = backend.get_position()
        duration = self._get_known_duration(backend, position)
        self._log_times(backend, state, position, duration)

        if state == sdaudio.PLAYING:
            self.listening.update(position, duration)

        is_held = self._is_seek_held(position)

        if is_held:
            # The bar was just moved: keep the chosen point until the player gets there
            position = self._seek_value

        elif state == sdaudio.ENDED and duration:
            position = duration

        if duration:
            self._duration, self._position = duration, position
            self._show_duration()
            self._set_position(position or 0, duration,
                               is_running=state == sdaudio.PLAYING and bool(position) and not is_held)

        self._show_media_position(position or 0, duration or 0, state == sdaudio.PLAYING)

        # The tags can be wrong by a little: never past the end
        self.position_label.set_text(format_time(min(position, duration) if position and duration else position))
        return True

    # In its window #

    def get_cover_place(self):
        """In the screen, to leave from there. None if it isn't in sight."""

        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdcoverflight import get_screen_place
        return get_screen_place(self.cover_button, COVER_RADIUS, COVER_RADIUS)

    def get_cover_texture(self):
        picture = self.cover_button.cover.picture
        return picture.texture if picture is not None else None

    def _is_window_in_sight(self):
        return self.window_view is not None and self.window_view.is_visible() and not self.window_view.is_covered()

    def on_cover_pointed(self, *_args):

        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdcoverflight import prepare

        self.cover_button.set_open(self._is_window_in_sight())
        prepare()

        if self.file_path is not None:
            self._create_window()
            self._hold_window()
            self.window_view.prepare()

    def on_cover_left(self, *_args):

        if self.window_view is not None:
            self.window_view.hold_over(False)

    def _hold_window(self):
        """With the pointer on the button that closes it, a click doesn't put the main window over it."""

        if self.window_view is not None:
            self.window_view.hold_over(self.cover_button.is_open and self.cover_pointer.contains_pointer())

    def on_window_visible(self, is_visible):
        self.cover_button.set_open(is_visible)
        self._hold_window()

    def _create_window(self):

        if self.window_view is None:
            # pylint: disable-next=import-outside-toplevel
            from pynicotine.gtkgui.sdplayerwindow import PlayerWindow
            self.window_view = PlayerWindow(self, self.on_window_visible, self.cover_button.set_away)

            for signal_name in ("notify::is-active", "notify::maximized"):
                self.window.widget.connect(signal_name, self.on_windows_changed)

    def on_windows_changed(self, *_args):

        if self.window_view is not None:
            self.window_view.check_sight()

    def on_cover_pressed(self, *_args):
        """With a finger, that doesn't point first, Windows has just put the main window over the one that closes."""

        if self.window_view is not None and self.cover_button.is_open:
            self.window_view.stay_over()

    def on_cover_clicked(self, *_args):

        if self.file_path is None:
            return

        self._create_window()

        # With the pointer, what the button said before the click: the click itself puts the main window over the other
        is_closing = (self.cover_button.is_open if self.cover_pointer.contains_pointer()
                      else self._is_window_in_sight())

        if is_closing and self.window_view.is_visible():
            self.window_view.close()
        else:
            self.window_view.present()
            self.on_window_visible(True)

    # Signals #

    def on_show_song(self, *_args):
        self.window.sd_users.show_in_collection(self.file_path)

    def on_toggle(self, *_args):
        self.toggle()

    def on_previous(self, *_args):

        if self.file_path is None:
            return

        backend = sdaudio.get_backend()
        position = backend.get_position() if backend is not None else None
        previous_path = None if position and position > RESTART_AFTER else self._get_file(-1)
        self.play_file(previous_path or self.file_path, self.queue, self.goes_on, step=-1 if previous_path else 0)

    def skip(self, seconds):
        """Forward or back from where the song is."""

        self._seek_to(self.position_scale.get_value() + seconds)

    def _seek_to(self, position):

        if self.file_path is not None and self._duration and not self.is_failed:
            value = max(0, min(position, self._duration))

            if not self.on_seek(None, None, value):
                self._set_position(value, self._duration)

    def on_next(self, *_args):

        next_path = self._get_file(1) if self.file_path is not None else None

        if next_path is not None:
            self.play_file(next_path, self.queue, self.goes_on, step=1)

    def on_space(self):

        if self.file_path is None or sdaudio.get_backend() is None:
            return False

        self.toggle()
        return True

    def on_toggle_action(self, *_args):

        if self.file_path is not None:
            self.toggle()
            return

        # Nothing loaded yet: play what's selected in the list you have open
        file_path = self._get_selected_file()

        if file_path:
            self.play_file(file_path)

    def _get_selected_file(self):

        page_id = getattr(self.window, "current_page_id", None)

        if page_id == "downloads":
            self.window.downloads.select_transfers()
            return get_playable_download(self.window.downloads.selected_transfers)

        if page_id == "myshares":
            return self.window.myshares.get_sd_playable_file()

        return None

    def on_play_file_action(self, _action, parameter):
        self.play_file(parameter.get_string())

    def _get_known_duration(self, backend, position=None):
        """The length of the song: from the tags first (they're read from the file and are reliable), and what
        the player says only without them, and only if it makes sense (at least 1 s and not less than where
        the song is). A wrong length made the bar go from 0 to 1 s, so every click went back to the start."""

        if self._tag_duration:
            return self._tag_duration

        duration = backend.get_duration()

        if not duration or duration < 1 or (position and duration < position):
            return None

        return duration

    def _log_notes(self):
        """What went wrong with the sound: it's heard, but nobody could tell why afterwards."""

        while sdequalizer.NOTES:
            self._write_log("Player: " + sdequalizer.NOTES.popleft())

    def _log_times(self, backend, state, position, duration):
        """Once per song, when it's playing: what the player answers for the times, in the error log. To find out why
        the length doesn't arrive on some computers."""

        if self._times_logged or state != sdaudio.PLAYING or not position or position < 3:
            return

        self._times_logged = True
        describe = getattr(backend, "describe_times", None)
        text = (f"Player: {os.path.splitext(self.file_path)[1].lower()} position={position} "
                f"player_duration={backend.get_duration()} tag_duration={self._tag_duration} used={duration}")

        if describe is not None:
            text += " | " + describe()

        self._write_log(text)

    @staticmethod
    def _write_log(text):

        log.add_debug(text)

        try:
            core.privacy.error_log.write(time.strftime("[%Y-%m-%d %H:%M:%S] ") + text)
        except Exception:  # pylint: disable=broad-except
            pass

    def on_seek(self, _scale, _scroll, value):

        backend = sdaudio.get_backend()

        if self._updating or backend is None or self.file_path is None:
            return False

        duration = self._get_known_duration(backend)

        if not duration:
            # Without knowing how long the song is, the bar doesn't mean a point in it: don't jump to the start
            return True

        value = max(0, min(value, duration))
        self._seek_value = value
        self.song_clock.set(value, duration, is_running=False)
        self.position_label.set_text(format_time(value))

        # While dragging, GTK sends many values: seek once the bar rests a moment
        if self._seek_id is not None:
            GLib.source_remove(self._seek_id)

        self._seek_id = GLib.timeout_add(SEEK_DELAY_MS, self._apply_seek)
        return False

    def _apply_seek(self):

        self._seek_id = None
        backend = sdaudio.get_backend()

        if backend is None or self.file_path is None or self._seek_value is None:
            return False

        state = backend.get_state()
        self._write_log(f"Player: seek to {self._seek_value:.1f} s (state {state}, "
                        f"position before {backend.get_position()})")
        backend.seek(self._seek_value)
        self._seek_hold_until = time.monotonic() + SEEK_HOLD

        if state == sdaudio.ENDED:
            backend.play()

        return False

    def _is_seek_held(self, position):

        if self._seek_value is None:
            return False

        if self._seek_id is not None:
            return True

        time_left = self._seek_hold_until - time.monotonic()

        if time_left <= 0:
            return False

        # As soon as the player is where it has to be, the bar goes on with it
        elapsed = SEEK_HOLD - time_left
        return position is None or not -SEEK_NEAR <= position - self._seek_value <= elapsed + SEEK_NEAR

    def _cancel_seek(self):

        if self._seek_id is not None:
            GLib.source_remove(self._seek_id)
            self._seek_id = None

        self._seek_value = None
        self._seek_hold_until = 0

    @staticmethod
    def _is_time_left():
        return bool(config.sections["souldigger"].get("player_time_left"))

    def _show_duration(self):

        if self._duration and self._is_time_left():
            time_left = max(0, self._duration - min(self._position or 0, self._duration))
            self.duration_label.set_text("\u2212" + format_time(time_left))
        else:
            self.duration_label.set_text(format_time(self._duration))

    def _update_duration_button(self):

        label = _("Show the whole length") if self._is_time_left() else _("Show the time left")
        self.duration_button.set_tooltip_text(label)
        self.duration_button.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def on_duration_clicked(self, *_args):

        config.sections["souldigger"]["player_time_left"] = not self._is_time_left()
        self._update_duration_button()
        self._show_duration()

        self._queue_save()

    def _get_volume(self):
        return 0.0 if self.muted else self.volume_scale.get_value() / 100 * self.sleep.get_loudness()

    def _update_mute_button(self):

        label = _("Unmute") if self.muted else _("Mute")
        # With the volume at 0 nothing is heard either
        is_silent = not self._get_volume()
        self.volume_button.set_icon_name("sd-speaker-mute-symbolic" if is_silent else "sd-speaker-symbolic")
        self.volume_button.set_tooltip_text(label)
        self.volume_button.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def set_muted(self, muted):

        self.muted = muted
        self._update_mute_button()
        backend = sdaudio.get_backend()

        if backend is not None and self.file_path is not None:
            backend.set_volume(self._get_volume())

    def on_mute_clicked(self, *_args):
        self.set_muted(not self.muted)

    def on_volume_changed(self, scale):

        if self.muted:
            # Moving the volume brings the sound back, as in Windows
            self.set_muted(False)

        self._update_mute_button()
        backend = sdaudio.get_backend()

        if backend is not None and self.file_path is not None:
            backend.set_volume(self._get_volume())

        config.sections["souldigger"]["player_volume"] = int(scale.get_value())

        self._queue_save()

    def _queue_save(self):
        if self._save_id is None:
            self._save_id = GLib.timeout_add_seconds(2, self._save)

    def _save(self):
        self._save_id = None
        config.write_configuration()
        return False

    def on_open_external(self, *_args):

        if self.file_path is None:
            return

        backend = sdaudio.get_backend()

        if backend is not None and backend.get_state() == sdaudio.PLAYING:
            backend.pause()
            self._update()

        open_file(self.file_path)

    def on_close(self, *_args):
        self.close()
