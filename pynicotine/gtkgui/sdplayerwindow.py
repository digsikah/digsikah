# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The player in a window of its own: the cover, the song and its controls, and what comes next.

It's the same player as the bar's (sdplayer.py), seen larger: the bars of the song and of the volume share their values
with it, and the texts and icons follow the bar's. Closing this window doesn't stop the music, and the main one can be
minimized meanwhile. The list takes the place of the cover, so nothing else ever moves.

It has no button in the taskbar, where Digsikah is one program with one window. That's why it can't be minimized: there
would be no way back. The cover of the bar brings it to the front."""

import os
import sys
import threading

from collections import deque

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine import sdaudio
from pynicotine import sdwaveform
from pynicotine.config import config
from pynicotine.gtkgui.sdcollectionpage import SONGS
from pynicotine.gtkgui.sdcollectionpage import count_text
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdplayer import describe_failure
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdplayer import read_song_info
from pynicotine.gtkgui.sdstatsdata import COVER_SIZE as READ_COVER_SIZE
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatsdata import format_duration
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import LooseSong
from pynicotine.gtkgui.widgets.columnview import add_unselect_on_empty_click
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdboard import ignore_wheel
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdcoverflight import can_fly
from pynicotine.gtkgui.widgets.sdcoverflight import CoverFlight
from pynicotine.gtkgui.widgets.sdcoverflight import FADE_IN
from pynicotine.gtkgui.widgets.sdcoverflight import FADE_OUT
from pynicotine.gtkgui.widgets.sdcoverflight import get_picture
from pynicotine.gtkgui.widgets.sdcoverflight import get_screen_place
from pynicotine.gtkgui.widgets.sdcoverflight import is_in_sight
from pynicotine.gtkgui.widgets.sdcoverflight import is_same_screen
from pynicotine.gtkgui.widgets.sdcoverflight import Panel
from pynicotine.gtkgui.widgets.sdcoverflight import prepare as prepare_flight
from pynicotine.gtkgui.widgets.sdequalizerbox import EqualizerPopover
from pynicotine.gtkgui.widgets.sdglide import GlidingThumb
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdmica import CSS_CLASS as MICA_CLASS
from pynicotine.gtkgui.widgets.sdnote import ACTION_TIME
from pynicotine.gtkgui.widgets.sdreorder import RowReorder
from pynicotine.gtkgui.widgets.sdreorder import keep_scroll
from pynicotine.gtkgui.widgets.sdsolidbox import SolidBox
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.sdwaveform import WaveformScale
from pynicotine.gtkgui.widgets.sdwindowhandle import new_window_handle
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import is_dark_mode
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.window import Window
from pynicotine.logfacility import log
from pynicotine.sdsleep import OFF
from pynicotine.sdsleep import SONG
from pynicotine.slskmessages import FileAttributes

COVER_SIZE = 320             # as wide as the window
MARGIN = 16
ROW_COVER_SIZE = 32
WAVEFORM_MARGIN = 12         # from the waveform to its lines, and from the second one to Play
CONTROLS_MARGIN = 4
WAVEFORM_CONTROLS_MARGIN = 11  # so that the last button ends where the lines do
FADE_TIME = 167              # ms
FLY_TIME = 333               # of the cover, from the bar and back
FRAME_TIME = 16
SIGHT_TIME = 100             # what Windows takes, at most, to put a window over another one
LONGEST_HIDE_TIME = 1000     # whatever happens, the window you've opened is seen
MICA_SETTLE_TIME = 300       # Windows makes it come little by little too
NUM_LANDING_FRAMES = 3       # with the cover in its place under the one that travels
COVER_RADIUS = 8             # that of the window, over it
SEEK_STEP = 5                 # seconds, with the arrows
VOLUME_STEP = 4              # with the wheel over its button
MAX_KNOWN_SONGS = 1000
MAX_TIMED_SONGS = 500        # with more, how long they last isn't said: all the files have to be read
STAYS_ON_TOP = sys.platform == "win32"  # GTK has nothing for it


class SongReader:
    """What the files of the list say of themselves, read in a thread as their rows come into sight."""

    def __init__(self):

        self._infos = {}
        self._waiting = deque()
        self._callbacks = {}
        self._thread = None

    def get(self, file_path, callback, is_first=False):
        """callback(SongInfo), at once if it's known. is_first: before the ones that are waiting."""

        if file_path in self._infos:
            callback(self._infos[file_path])
            return

        self._callbacks.setdefault(file_path, []).append(callback)

        if is_first:
            # It may be waiting already, for the total: it's read once
            self._waiting.appendleft(file_path)

        elif len(self._callbacks[file_path]) == 1:
            self._waiting.append(file_path)

        else:
            return

        if self._thread is None:
            self._start()

    def _start(self):
        self._thread = threading.Thread(target=self._read_waiting, name="DigsikahPlayerSongs", daemon=True)
        self._thread.start()

    def _read_waiting(self):

        while self._waiting:
            file_path = self._waiting.popleft()

            if file_path in self._infos or file_path not in self._callbacks:
                continue

            call_from_thread(self._on_read, file_path, read_song_info(file_path))

        call_from_thread(self._on_finished)

    def _on_read(self, file_path, info):

        if len(self._infos) >= MAX_KNOWN_SONGS:
            del self._infos[next(iter(self._infos))]

        self._infos[file_path] = info

        for callback in self._callbacks.pop(file_path, ()):
            callback(info)

    def _on_finished(self):

        self._thread = None

        if self._waiting:
            # Asked for while the thread was ending
            self._start()


class NextRow(Gtk.Box):
    """A song with its cover and its artist, and its length: under the pointer, the button that takes it out."""

    __gtype_name__ = "DigsikahPlayerNextRow"

    def __init__(self, list_item, on_remove):

        super().__init__(spacing=12)
        self.list_item = list_item
        self.file_path = None
        self.cover = Cover(ROW_COVER_SIZE)
        self.cover.set_icon_name("sd-music-note-symbolic")
        self.cover.set_valign(Gtk.Align.CENTER)
        add_css_class(self.cover, "sd-small-cover")
        self.title_label = full_text_when_cut(new_label(css_classes=("sd-body",)))
        self.artist_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        self.duration_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(self.title_label)
        texts.append(self.artist_label)

        self.failed_mark = FailedMark()

        # With the keyboard, Delete: Tab doesn't stop in each one
        remove_button = Gtk.Button(
            child=Gtk.Image(icon_name="sd-dismiss-symbolic", pixel_size=12), tooltip_text=_("Remove from list"),
            halign=Gtk.Align.END, valign=Gtk.Align.CENTER, focusable=False)
        set_name(remove_button, _("Remove from list"))
        add_css_class(remove_button, "sd-next-remove")
        remove_button.connect("clicked", lambda *_args: on_remove(self.file_path))
        end = Gtk.Overlay(child=self.duration_label)
        end.add_overlay(remove_button)
        end.set_measure_overlay(remove_button, True)

        for widget in (self.cover, texts, self.failed_mark, end):
            self.append(widget)

    @property
    def row(self):
        """The one of GTK, which is painted: this is what it has inside."""
        return self.get_parent()

    def show_song(self, file_path, info, covers):

        self.file_path = file_path
        self.show_info(info)
        self.cover.show_album(file_path, get_loose_song(file_path, info), covers)

    def show_info(self, info):

        title = info.title if info is not None else os.path.splitext(os.path.basename(self.file_path))[0]
        artist = info.artist if info is not None else ""
        self.title_label.set_text(title)
        self.artist_label.set_text(artist)
        self.artist_label.set_visible(bool(artist) or info is None)
        self.duration_label.set_text(format_time(info.duration) if info is not None and info.duration else "")


class NextList(Gtk.ListView):
    """The songs that come next. They change places when you drag them, as those of a list of yours."""

    __gtype_name__ = "DigsikahPlayerNextList"

    def __init__(self, on_move, **kwargs):
        super().__init__(**kwargs)
        self.reorder = RowReorder(self, on_move, inset=8)  # up to the scroll bar, which is over the rows

    def do_snapshot(self, snapshot):
        if not self.reorder.paint(snapshot):
            Gtk.ListView.do_snapshot(self, snapshot)


def get_loose_song(file_path, info):
    """What the cover of one file is read from."""

    return LooseSong(info.title if info is not None else "", info.artist if info is not None else "",
                     (os.path.dirname(file_path),), file_path)


def get_info_parts(file_path, info):
    """"Set It Off", "2002" and "FLAC 16-bit · 44.1 kHz". The album, if it isn't called like the song or the artist."""

    attributes = FileAttributes(
        bitrate=round(info.bitrate) if info.bitrate and not info.bit_depth else None,
        sample_rate=info.sample_rate if info.bit_depth else None, bit_depth=info.bit_depth)
    quality = format_quality(os.path.basename(file_path), attributes)
    return info.other_album, info.year, quality


class InfoLine(Gtk.Box):
    """Album, year and quality in one line. What doesn't fit goes whole, starting by the least important: first the
    kHz, then the year. Only then is the album cut, and the format always shows. The whole line is in the tooltip."""

    __gtype_name__ = "DigsikahPlayerInfoLine"

    def __init__(self, width):
        """width: the logical pixels there are for it."""

        super().__init__()
        self.width = width
        self.text = ""
        self.album_label, self.rest_label = (
            new_label(css_classes=("sd-t2", "sd-small"), ellipsize=is_album) for is_album in (True, False))
        self.append(self.album_label)
        self.append(self.rest_label)
        # The text is only measured right with its size, that comes with the window
        self.connect("map", lambda *_args: self._fit())
        self._parts = ("", "", "")

    def show_text(self, text):
        self.show_parts(text, "", "")

    def show_parts(self, album, year, quality):

        self._parts = (album, year, quality)
        self.text = " · ".join(part for part in self._parts if part)
        self._fit()

    def _fit(self):

        album, year, quality = self._parts
        file_format = quality.split(" · ", maxsplit=1)[0]
        width = round(self.width * get_ui_scale())

        for rest in ((year, quality), (year, file_format), (file_format,)):
            rest_text = " · ".join(part for part in rest if part)

            if album and rest_text:
                rest_text = " · " + rest_text

            text = album + rest_text

            if self.album_label.create_pango_layout(text).get_pixel_size()[0] <= width:
                break

        self.album_label.set_text(album)
        self.rest_label.set_text(rest_text)
        self.album_label.set_visible(bool(album))
        self.rest_label.set_visible(bool(rest_text))
        is_whole = text == self.text and self.album_label.create_pango_layout(text).get_pixel_size()[0] <= width
        self.set_tooltip_text(None if is_whole else self.text)


class PlayerWindow(Window):

    sd_backdrop = True  # Mica, if the main window has it
    sd_reaches_edge = True

    def __init__(self, player, on_visible, on_cover_here):
        """on_visible(whether it's open), when it opens and when it closes. on_cover_here(whether it is, at once), when
        the cover is seen here instead of in the bar, and when it goes back: it's only in one of them."""

        self.player = player
        self.on_visible = on_visible
        self.on_cover_here = on_cover_here
        self.waveforms = sdwaveform.WaveformReader(call_from_thread)
        self._waveform_path = None
        self.flight = None        # the cover on its way from the bar, or back
        self._flight_id = None
        self._reveal_id = None    # while the window is open but not seen yet
        self._is_cloaked = False
        self._is_held_over = False  # over the main window, that a click on the bar puts over the others
        self._sight_id = None     # until Windows has put the windows one over the other
        self._mica_id = None      # until Mica is as it will be, or its colour can be read
        self._mica_colours = {}   # the one it had here, with dark mode and without it
        self.reader = SongReader()
        self.covers = None        # for the large one, with the pixels this screen needs
        self._note_id = None      # of the note under the list, while it's in sight
        self._undo = None
        self._shown_path = None
        self._bindings = []
        self._owner_handle = None  # of the hidden window that keeps this one out of the taskbar

        widget = Gtk.Window(title="Digsikah", resizable=False, titlebar=Gtk.Box(visible=False))
        super().__init__(widget)
        widget.connect("realize", self._leave_taskbar)
        add_css_class(widget, "sd-main")
        add_css_class(widget, "sd-player-window")

        self.body = body = SolidBox(on_gone=self._on_mica_shown)
        add_css_class(body, "sd-player")
        body.append(self._create_stage())
        # The waveform is between two lines. The usual bar is thin, and needs none
        self.waveform_lines = [Gtk.Separator(margin_start=MARGIN, margin_end=MARGIN) for _index in range(2)]
        self.waveform_lines[0].set_margin_top(8)  # and what the text has under its letters

        for line in self.waveform_lines:
            add_css_class(line, "sd-waveform-line")

        for row in (self._create_texts(), self.waveform_lines[0], self._create_position(), self.waveform_lines[1],
                    self._create_controls()):
            body.append(row)

        widget.set_child(FixedColumn(body))  # as wide as the cover, whatever the title

        # It isn't given to the application, that closes with the last of its windows
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key_pressed)
        widget.add_controller(keys)
        pointer = Gtk.EventControllerMotion()
        pointer.connect("enter", lambda *_args: prepare_flight())
        widget.add_controller(pointer)
        widget.connect("close-request", self.on_close_request)
        widget.connect_after("map", self._on_map)
        widget.connect("notify::visible", self._on_visible)
        widget.connect("notify::css-classes", self._on_mica_changed)
        widget.connect("notify::is-active", self.check_sight)

        player.file_callbacks.append(self.update)
        self.update_waveform()
        self.update()

    # What it's made of #

    def _create_window_buttons(self):
        """Over the cover, that stays clean until the pointer is on the window or the keyboard on them. The sleep timer,
        that stays in sight while it's on, has the other corner for itself; over the list, the title is there."""

        self.pin_button = Gtk.ToggleButton(
            icon_name="sd-fl-pin-symbolic", tooltip_text=_("Always on top"), visible=STAYS_ON_TOP,
            focus_on_click=False, active=bool(config.sections["souldigger"].get("player_on_top")))
        set_name(self.pin_button, _("Always on top"))
        self.pin_button.connect("toggled", self.on_pin_toggled)
        close_button = Gtk.Button(icon_name="sd-caption-close-symbolic", tooltip_text=_("Close"), focus_on_click=False)
        set_name(close_button, _("Close"))
        add_css_class(close_button, "sd-player-close")
        close_button.connect("clicked", self.close)

        self.sleep_action = Gio.SimpleAction.new_stateful("sleep", GLib.VariantType.new("s"), GLib.Variant("s", OFF))
        self.sleep_action.connect("change-state", lambda _action, choice: self.player.set_sleep(choice.get_string()))
        actions = Gio.SimpleActionGroup()
        actions.add_action(self.sleep_action)
        menu = Gio.Menu()

        for choice, label in ((OFF, _("Off")), ("15", _("In 15 minutes")), ("30", _("In 30 minutes")),
                              ("45", _("In 45 minutes")), ("60", _("In an hour")), (SONG, _("When the song ends"))):
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value("sdplayer.sleep", GLib.Variant("s", choice))
            menu.append_item(item)

        self.sleep_label = new_label(css_classes=("sd-small", "numeric"), ellipsize=False)
        self.sleep_label.set_visible(False)
        content = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        content.append(Gtk.Image(icon_name="sd-fl-weather-moon-symbolic"))
        content.append(self.sleep_label)
        self.sleep_button = Gtk.MenuButton(child=content, menu_model=menu, focus_on_click=False, has_tooltip=True)
        self.sleep_button.insert_action_group("sdplayer", actions)
        self.sleep_button.connect("query-tooltip", self._on_sleep_tooltip)
        self.sleep_button.get_popover().connect("closed", self._on_sleep_menu_closed)
        set_name(self.sleep_button, _("Sleep timer"))

        box = self.window_buttons = Gtk.Box(
            spacing=4, halign=Gtk.Align.END, valign=Gtk.Align.START, margin_top=8, margin_end=8)
        add_css_class(box, "sd-player-window-buttons")
        add_css_class(box, "sd-over-cover")

        self.sleep_box = Gtk.Box(halign=Gtk.Align.START, valign=Gtk.Align.START, margin_top=8, margin_start=8)
        add_css_class(self.sleep_box, "sd-player-window-buttons")
        add_css_class(self.sleep_box, "sd-over-cover")

        for button in (self.sleep_button, self.pin_button, close_button):
            add_css_class(button, "sd-icon-button")
            (self.sleep_box if button == self.sleep_button else box).append(button)

    def _on_sleep_tooltip(self, _button, _x, _y, _is_keyboard, tooltip):
        tooltip.set_text(self._get_sleep_text())
        return True

    def _on_sleep_menu_closed(self, *_args):
        """With the pointer, the keyboard doesn't stay on it: the buttons would stay over the cover."""

        def leave():
            self._place_sleep_button()

            if not self.widget.get_focus_visible():
                self.play_button.grab_focus()

            return GLib.SOURCE_REMOVE

        GLib.idle_add(leave)

    def _place_sleep_button(self):
        """Over the list, with the time left it's next to the title: with the window buttons, that are only seen with
        the pointer, it would be alone in the middle."""

        if self.sleep_button.get_popover().get_visible():
            # Once it's closed: the menu would go with the button
            return

        is_on = self.player.sleep.is_on
        box = self.sleep_box if not self.is_list else self.sleep_title_box if is_on else self.window_buttons

        if self.sleep_button.get_parent() != box:
            self.sleep_button.get_parent().remove(self.sleep_button)
            box.prepend(self.sleep_button)
            # One button less in the corner: its place is for how many songs come
            self.next_header.set_margin_end(84 if box is self.sleep_title_box else 120)

    def _get_sleep_text(self):

        sleep = self.player.sleep
        minutes = sleep.get_minutes_left()

        if minutes is not None:
            return ngettext("The music stops in %s minute", "The music stops in %s minutes", minutes) % minutes

        return _("The music stops when the song ends") if sleep.is_on else _("Sleep timer")

    def _update_sleep(self):

        sleep = self.player.sleep
        self.sleep_action.set_state(GLib.Variant("s", sleep.choice))
        (add_css_class if sleep.is_on else remove_css_class)(self.sleep_button, "sd-on")
        self.update_sleep_time()
        self._place_sleep_button()

    def update_sleep_time(self):
        """How long the music goes on, next to the moon."""

        minutes = self.player.get_minutes_to_sleep()
        text = _("%s min") % minutes if minutes is not None else ""

        if text == self.sleep_label.get_text():
            return

        self.sleep_label.set_text(text)
        self.sleep_label.set_visible(bool(text))
        (add_css_class if text else remove_css_class)(self.sleep_button, "sd-timed")
        set_name(self.sleep_button, ", ".join(part for part in (_("Sleep timer"), text) if part))

    def _create_stage(self):

        self.cover = Cover(COVER_SIZE)
        self.cover.set_icon_name("sd-music-note-symbolic")
        add_css_class(self.cover, "sd-player-large-cover")

        self.stage = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        # The window is moved by its cover: there's no title bar
        self.stage.add_named(new_window_handle(self.cover), "cover")
        self.stage.add_named(self._create_next_box(), "list")

        overlay = Gtk.Overlay(child=self.stage)
        self._create_window_buttons()
        overlay.add_overlay(self.sleep_box)
        overlay.add_overlay(self.window_buttons)
        return overlay

    def _create_texts(self):

        self.title_button, self.artist_button = (
            Gtk.Button(child=full_text_when_cut(new_label(css_classes=css_classes)), halign=Gtk.Align.START,
                       focus_on_click=False)
            for css_classes in (("sd-player-large-title",), ()))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=12, margin_start=MARGIN, margin_end=MARGIN)

        for button, on_clicked in ((self.title_button, self.on_title_clicked),
                                   (self.artist_button, self.on_artist_clicked)):
            add_css_class(button, "flat")
            add_css_class(button, "sd-album-artist")
            button.connect("clicked", on_clicked)
            box.append(button)

        self.info_line = InfoLine(COVER_SIZE - 2 * MARGIN)
        self.info_line.set_margin_top(4)
        box.append(self.info_line)
        return new_window_handle(box)

    def _create_next_box(self):

        # Until the buttons of the window, that are over it
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.next_header = header = Gtk.Box(spacing=12, height_request=48, margin_start=MARGIN, margin_end=120)
        header.append(texts)
        texts.append(new_label(_("Up next"), css_classes=("sd-player-title",), ellipsize=False))
        self.count_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        texts.append(self.count_label)
        self.sleep_title_box = Gtk.Box(valign=Gtk.Align.CENTER)
        add_css_class(self.sleep_title_box, "sd-player-window-buttons")
        header.append(self.sleep_title_box)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._on_setup_row)
        factory.connect("bind", self._on_bind_row)
        factory.connect("unbind", self._on_unbind_row)
        self.next_files = Gtk.StringList()
        selection = Gtk.SingleSelection(model=self.next_files, autoselect=False, can_unselect=True)
        self.next_view = NextList(self._on_song_dragged, model=selection, factory=factory)
        self.next_view.connect("activate", self.on_song_activated)
        add_css_class(self.next_view, "sd-rows")
        add_css_class(self.next_view, "sd-player-next")
        set_name(self.next_view, _("Up next"))
        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.next_view, vexpand=True)
        add_css_class(scrolled, "sd-player-next-box")
        add_unselect_on_empty_click(scrolled, selection)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_list_key_pressed)
        self.next_view.add_controller(keys)
        self._create_song_actions()

        last_state = StateView("sd-music-note-symbolic")
        last_state.show_empty(_("This is the last song"))
        self.next_stack = Gtk.Stack()
        self.next_stack.add_named(scrolled, "songs")
        self.next_stack.add_named(last_state.widget, "last")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(new_window_handle(header))
        box.append(self.next_stack)
        box.append(self._create_note())
        return box

    def _create_note(self):
        """Under the list, that makes room for it: the one of the program is in the main window, which may be
        minimized, and over the list it would cover the next songs."""

        self.note_label = full_text_when_cut(new_label(css_classes=("sd-small",), hexpand=True))
        button = Gtk.Button(label=_("Undo"), valign=Gtk.Align.CENTER)
        add_css_class(button, "sd-row-neutral")
        button.connect("clicked", self.on_undo)
        self.note = Gtk.Box(spacing=8, visible=False)
        add_css_class(self.note, "sd-player-note")
        self.note.append(self.note_label)
        self.note.append(button)
        return self.note

    def _create_song_actions(self):

        group = Gio.SimpleActionGroup()

        for name, callback in (
            ("play", self._play_next_file), ("next", lambda file_path: self.player.move_next(file_path, 0)),
            ("remove", self.remove_song), ("album", self._show_album)
        ):
            action = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType("s"))
            action.connect("activate", lambda _action, path, callback=callback: callback(path.get_string()))
            group.add_action(action)

        self.next_view.insert_action_group("sdnext", group)

    def _create_position(self):

        player = self.player
        self.position_scale = Gtk.Scale(draw_value=False, adjustment=player.position_scale.get_adjustment(),
                                        focus_on_click=False)
        self.position_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Position")])
        self.position_scale.connect("change-value", player.on_seek)
        ignore_wheel(self.position_scale)
        self._follow(player.position_scale, self.position_scale, "sensitive")

        self.waveform = WaveformScale(self.position_scale)
        self.position_thumb = GlidingThumb(self.position_scale, player.song_clock, self.waveform.shape.set_line)
        position_label = Gtk.Label(xalign=0)
        duration_label = Gtk.Label(xalign=1)

        for source, label in ((player.position_label, position_label), (player.duration_label, duration_label)):
            add_css_class(label, "sd-player-time")
            self._follow(source, label, "label")

        duration_button = Gtk.Button(child=duration_label, focus_on_click=False)
        add_css_class(duration_button, "sd-player-time-button")
        duration_button.connect("clicked", player.on_duration_clicked)
        self._follow_name(player.duration_button, duration_button)

        box = self.position_box = Gtk.Box(spacing=8, margin_start=MARGIN, margin_end=MARGIN)
        box.append(position_label)
        box.append(self.waveform.widget)
        box.append(duration_button)
        return box

    def _create_controls(self):
        """All in a row, with Play in the middle of the window."""

        box = self.controls_box = Gtk.Box(homogeneous=True, margin_bottom=12)

        for button in (*self._create_sound_buttons(), *self._create_song_buttons(), *self._create_view_buttons()):
            button.set_halign(Gtk.Align.CENTER)
            button.set_valign(Gtk.Align.CENTER)
            box.append(button)

        return box

    def _create_song_buttons(self):

        player = self.player
        buttons = []

        sources = (
            (player.previous_button, player.on_previous, ("sd-icon-button", "sd-player-skip")),
            (player.play_button, player.on_toggle, ("sd-player-play",)),
            (player.next_button, player.on_next, ("sd-icon-button", "sd-player-skip"))
        )

        for source, on_clicked, css_classes in sources:
            button = Gtk.Button(focus_on_click=False)
            button.connect("clicked", on_clicked)
            self._follow(source, button, "icon-name")
            self._follow(source, button, "sensitive")
            self._follow_name(source, button)
            buttons.append(button)

            for css_class in css_classes:
                add_css_class(button, css_class)

        self.play_button = buttons[1]
        return buttons

    def _create_volume_popover(self):

        player = self.player
        mute_button = Gtk.Button(focus_on_click=False)
        add_css_class(mute_button, "sd-icon-button")
        mute_button.connect("clicked", player.on_mute_clicked)
        self._follow(player.volume_button, mute_button, "icon-name")
        self._follow_name(player.volume_button, mute_button)
        scale = Gtk.Scale(width_request=160, valign=Gtk.Align.CENTER, draw_value=False, focus_on_click=False,
                          adjustment=player.volume_scale.get_adjustment())
        scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Volume")])

        box = Gtk.Box(spacing=4)
        box.append(mute_button)
        box.append(scale)
        popover = Gtk.Popover(has_arrow=False, position=Gtk.PositionType.TOP, child=box)
        add_css_class(popover, "sd-player-volume")
        return popover

    def _on_volume_scroll(self, _controller, _delta_x, delta_y):
        adjustment = self.player.volume_scale.get_adjustment()
        adjustment.set_value(adjustment.get_value() - delta_y * VOLUME_STEP)
        return True

    def _create_sound_buttons(self):

        player = self.player
        self.volume_popover = self._create_volume_popover()
        volume_button = Gtk.MenuButton(tooltip_text=_("Volume"), popover=self.volume_popover, focus_on_click=False,
                                       direction=Gtk.ArrowType.UP)
        self._follow(player.volume_button, volume_button, "icon-name")
        set_name(volume_button, _("Volume"))
        add_css_class(volume_button, "sd-icon-button")
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.connect("scroll", self._on_volume_scroll)
        volume_button.add_controller(wheel)

        self.shuffle_button = Gtk.ToggleButton(icon_name="sd-shuffle-symbolic", tooltip_text=_("Shuffle"),
                                               active=player.is_shuffled(), focus_on_click=False)
        set_name(self.shuffle_button, _("Shuffle"))
        add_css_class(self.shuffle_button, "sd-icon-button")
        add_css_class(self.shuffle_button, "sd-player-toggle")
        self.shuffle_button.connect("toggled", lambda button: player.set_shuffled(button.get_active()))
        return volume_button, self.shuffle_button

    def _create_view_buttons(self):

        self.view_button = Gtk.Button(focus_on_click=False)
        self.view_button.connect("clicked", lambda *_args: self.show_list(not self.is_list))
        add_css_class(self.view_button, "sd-icon-button")
        self._update_view_button()

        self.equalizer_popover = EqualizerPopover(self.player)
        self.equalizer_popover.switch.connect("notify::active", self._update_equalizer_button)
        self.equalizer_button = Gtk.MenuButton(icon_name="sd-equalizer-symbolic", tooltip_text=_("Equalizer"),
                                               popover=self.equalizer_popover, direction=Gtk.ArrowType.UP,
                                               focus_on_click=False, visible=sdaudio.has_equalizer())
        set_name(self.equalizer_button, _("Equalizer"))
        add_css_class(self.equalizer_button, "sd-icon-button")
        self._update_equalizer_button()
        return self.view_button, self.equalizer_button

    def _update_equalizer_button(self, *_args):
        is_on = self.equalizer_popover.switch.get_active()
        (add_css_class if is_on else remove_css_class)(self.equalizer_button, "sd-on")

    def _follow(self, source, target, name):
        self._bindings.append(source.bind_property(name, target, name, GObject.BindingFlags.SYNC_CREATE))

    def _follow_name(self, source, target):
        """The tooltip of an icon is its name too."""

        target.connect("notify::tooltip-text", lambda *_args: set_name(target, target.get_tooltip_text() or ""))
        self._follow(source, target, "tooltip-text")

    # The song #

    def update(self):
        """Another song, or this one was paused, or can't be played."""

        player = self.player

        if player.file_path is None or player.info is None:
            self._shown_path = None
            return

        info = player.info
        has_changed = player.file_path != self._shown_path
        self._shown_path = player.file_path
        # Without tags, the folder says more than an empty line
        artist = info.artist or os.path.basename(os.path.dirname(player.file_path))
        is_in_collection = player.is_in_collection()

        for button, text, can_go in ((self.title_button, info.title, is_in_collection),
                                     (self.artist_button, artist, is_in_collection and bool(info.artist))):
            button.get_child().set_text(text)
            button.set_can_target(can_go)
            button.set_focusable(can_go)

        if player.is_failed:
            self.info_line.show_text(describe_failure(player.file_path))
        else:
            self.info_line.show_parts(*get_info_parts(player.file_path, info))

        self.widget.set_title(f"{info.title} · {info.artist}" if info.artist else info.title)

        if has_changed:
            self._show_cover()

        self._update_next()
        self._update_sleep()
        self.equalizer_popover.update()

        if self.is_visible():
            self._show_waveform()

    def update_waveform(self):
        """The option changed in Settings."""

        is_enabled = config.sections["souldigger"]["player_waveform"] and sdwaveform.is_available()
        self.waveform.set_enabled(is_enabled)
        self.position_box.set_margin_top(WAVEFORM_MARGIN if is_enabled else 8)
        self.position_box.set_margin_bottom(WAVEFORM_MARGIN if is_enabled else 0)
        self.controls_box.set_margin_top(WAVEFORM_MARGIN if is_enabled else 4)
        controls_margin = WAVEFORM_CONTROLS_MARGIN if is_enabled else CONTROLS_MARGIN
        self.controls_box.set_margin_start(controls_margin)
        self.controls_box.set_margin_end(controls_margin)

        for line in self.waveform_lines:
            line.set_visible(is_enabled)

        self._waveform_path = None

        if not is_enabled:
            self.waveforms.stop()
            self.waveform.show(())

        elif self.is_visible():
            self._show_waveform()

    def _show_waveform(self):
        """The one of the song that comes next is read too, so that it's there from its first second. While nobody
        sees this window, none is."""

        player = self.player
        file_path = self._shown_path

        if file_path is None or not config.sections["souldigger"]["player_waveform"]:
            return

        if file_path != self._waveform_path:
            self._waveform_path = file_path
            self.waveform.show(self.waveforms.get(file_path) or ())

        self.waveforms.read((file_path, *player.get_next_files()[:1]), self._on_waveform_read)

    def _on_waveform_read(self, file_path, levels):
        if file_path == self._waveform_path:
            self.waveform.show(levels)

    def _show_cover(self):
        """The one before stays until this one is read: in an album they are the same."""

        size = max(READ_COVER_SIZE, round(COVER_SIZE * get_ui_scale()) * self.widget.get_scale_factor())

        if self.covers is None or self.covers.size != size:
            self.covers = CoverLoader(max_covers=10, size=size)

        file_path = self._shown_path

        def on_read(textures):

            if file_path != self._shown_path:
                return

            if textures:
                self.cover.show_texture(file_path, textures[0])
            else:
                self.cover.clear()

        self.covers.get(file_path, get_loose_song(file_path, self.player.info), on_read)

    # What comes next #

    def _update_next(self):

        player = self.player
        files = player.get_next_files()
        self._update_count(files)
        self.next_stack.set_visible_child_name("songs" if files else "last")
        old_files = tuple(item.get_string() for item in self.next_files)

        if files == old_files:
            return

        if self.next_view.reorder.is_dragging:
            # Where they were is no longer true. A song that was already falling changes the list
            self.next_view.reorder.cancel()
            self._update_next()
            return

        # Only what changes: the rest of the list stays where it is, also the row you chose
        shortest = min(len(files), len(old_files))
        start = next((i for i in range(shortest) if files[i] != old_files[i]), shortest)
        num_last = next((i for i in range(shortest - start) if files[-1 - i] != old_files[-1 - i]), shortest - start)
        self.next_files.splice(start, len(old_files) - start - num_last, list(files[start:len(files) - num_last]))

    def _update_count(self, files):
        """How many, and how long they last when all of them have been read. Only while the list is in sight."""

        text = _("Similar music") if self.player.is_similar_next() else count_text(len(files), SONGS) if files else ""
        self.count_label.set_text(text)
        self._counted_files = files

        if not self.is_list or not 0 < len(files) <= MAX_TIMED_SONGS:
            return

        durations = []

        def on_read(info):

            if files is not self._counted_files:
                return

            durations.append(info.duration)

            if len(durations) == len(files) and all(durations):
                self.count_label.set_text(f"{text} · {format_duration(sum(durations))}")

        for file_path in files:
            self.reader.get(file_path, on_read)

    def _on_setup_row(self, _factory, list_item):

        row = NextRow(list_item, self.remove_song)
        list_item.set_child(row)
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, pos_x, pos_y))

    def _on_bind_row(self, _factory, list_item):

        row = list_item.get_child()
        file_path = list_item.get_item().get_string()
        row.show_song(file_path, None, self.player.covers)
        row.failed_mark.update(self.player, file_path)

        def on_read(info):
            if row.file_path == file_path:
                row.show_info(info)
                list_item.set_accessible_label(", ".join(filter(None, (info.title, info.artist))))

        self.reader.get(file_path, on_read, is_first=True)

    @staticmethod
    def _on_unbind_row(_factory, list_item):
        row = list_item.get_child()
        row.file_path = None
        row.cover.clear()

    def on_song_activated(self, _view, position):

        file_path = self.next_files.get_string(position)

        if file_path:
            self._play_next_file(file_path)

    def _play_next_file(self, file_path):
        self.player.play_file(file_path, self.player.queue, self.player.goes_on)

    def _popup_song_menu(self, row, pos_x, pos_y):

        file_path, position = row.file_path, row.list_item.get_position()

        if file_path is None:
            return False

        self.next_view.get_model().set_selected(position)
        append_item = self.player.window.sd_users.own_profile.append_menu_item
        menu = Gio.Menu()
        append_item(menu, _("Play"), file_path, "sdnext.play")

        if position > 0:
            append_item(menu, _("Play next"), file_path, "sdnext.next")

        if self.player.is_in_collection(file_path):
            append_item(menu, _("Go to album"), file_path, "sdnext.album")

        append_item(menu, _("Remove from list"), file_path, "sdnext.remove")
        popup_menu_at(row, menu, pos_x, pos_y)
        return True

    def _show_album(self, file_path):
        self.player.window.present()
        self.player.window.sd_users.show_in_collection(file_path)

    def _on_song_dragged(self, old_position, position):

        file_path = self.next_files.get_string(old_position)

        if file_path and self.player.move_next(file_path, position):
            # It's already in sight
            self.next_view.get_model().set_selected(position)

    def _select_song(self, file_path, has_focus=False):

        files = self.player.get_next_files()

        if file_path in files:
            flags = Gtk.ListScrollFlags.SELECT | (Gtk.ListScrollFlags.FOCUS if has_focus else 0)
            # A row that has just come has no place yet
            after_layout(self.next_view, self.next_view.scroll_to, files.index(file_path), flags, None)

    def _on_list_key_pressed(self, _controller, keyval, _keycode, state):
        """Delete takes a song out, and Alt+↑ and Alt+↓ move it, as in a list of yours."""

        position = self.next_view.get_model().get_selected()

        if position == Gtk.INVALID_LIST_POSITION:
            return False

        file_path = self.next_files.get_string(position)
        modifiers = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK)
        step = {Gdk.KEY_Up: -1, Gdk.KEY_KP_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_KP_Down: 1}.get(keyval)

        if step is not None and modifiers == Gdk.ModifierType.ALT_MASK:
            if keep_scroll(self.next_view, self.player.move_next, file_path, position + step):
                self._select_song(file_path, has_focus=True)

            return True

        if keyval in {Gdk.KEY_Delete, Gdk.KEY_KP_Delete} and not modifiers:
            self.remove_song(file_path)
            files = self.player.get_next_files()

            if files:
                self._select_song(files[min(position, len(files) - 1)], has_focus=True)
            else:
                self.play_button.grab_focus()

            return True

        return False

    def remove_song(self, file_path):

        undo = keep_scroll(self.next_view, self.player.take_out, file_path)

        if undo is None:
            return

        self._hide_note()
        self._undo = undo
        self.reader.get(file_path, self._show_removed, is_first=True)

    def _show_removed(self, info):

        if self._undo is None:
            return

        if self._note_id is not None:
            GLib.source_remove(self._note_id)

        # Translators: a song that you take out of the ones that come next
        self.note_label.set_text(_("Removed: %s") % info.title)
        self._show_note(True)
        self._note_id = GLib.timeout_add(ACTION_TIME, self._on_note_seen)

    def _on_note_seen(self):
        self._note_id = None
        self._hide_note()
        return GLib.SOURCE_REMOVE

    def _hide_note(self):

        if self._note_id is not None:
            GLib.source_remove(self._note_id)
            self._note_id = None

        self._undo = None
        self._show_note(False)

    def _show_note(self, is_visible):
        """The list, shorter or longer, doesn't move: by itself, it would keep in place a row in the middle."""

        if self.note.get_visible() == is_visible:
            return

        adjustment = self.next_view.get_vadjustment()
        value = adjustment.get_value()

        def on_changed(*_args):
            if adjustment.get_value() != value:
                adjustment.set_value(value)

        def stop():
            adjustment.disconnect(handler_id)
            return GLib.SOURCE_REMOVE

        handler_id = adjustment.connect("value-changed", on_changed)
        GLib.timeout_add(3 * FRAME_TIME, stop)
        self.note.set_visible(is_visible)

    def on_undo(self, *_args):

        undo = self._undo
        self._hide_note()

        if undo is not None:
            keep_scroll(self.next_view, undo)

    @property
    def is_list(self):
        return self.stage.get_visible_child_name() == "list"

    def show_list(self, is_list):

        self.stage.set_transition_duration(FADE_TIME if animations_enabled() else 0)
        self.stage.set_visible_child_name("list" if is_list else "cover")
        (remove_css_class if is_list else add_css_class)(self.window_buttons, "sd-over-cover")
        self._place_sleep_button()
        self._update_view_button()
        self._hide_note()

        if is_list:
            self._update_count(self.player.get_next_files())

        if self.is_visible():
            self._stop_flight()
            self.on_cover_here(not is_list, False)

        focus_widget = self.widget.get_focus()

        if not is_list and focus_widget is not None and focus_widget.is_ancestor(self.next_view):
            self.play_button.grab_focus()

    def _update_view_button(self):
        """It shows what you'll see."""

        label = _("Show the cover") if self.is_list else _("Show what's up next")
        self.view_button.set_icon_name("sd-image-symbolic" if self.is_list else "sd-queue-symbolic")
        self.view_button.set_tooltip_text(label)
        set_name(self.view_button, label)

    # To your collection #

    def on_title_clicked(self, *_args):

        if self.player.is_in_collection():
            self.player.window.present()
            self.player.window.sd_users.show_in_collection(self.player.file_path)

    def on_artist_clicked(self, *_args):

        info = self.player.info

        if info is None or not info.artist or not self.player.is_in_collection():
            return

        self.player.window.present()
        own_profile = self.player.window.sd_users.own_profile

        # While the tags are being read, the covers say so
        if own_profile.collection_page.load_items():
            self.player.window.sd_users.show_from_player(
                lambda page, is_here: page.show_artist(info.artist, is_here))
        else:
            self.player.window.sd_users.show_own_profile("collection")

    # The window #

    def prepare(self):
        """The pointer is over the button that opens it: what takes a while to read is there when it opens."""

        if not self.is_visible():
            self.update()
            self._show_waveform()

    def present(self):

        self.update()
        is_opening = not self.is_visible()
        start = texture = None

        if is_opening:
            self._stop_flight()
            self.play_button.grab_focus()  # Space pauses

            self._hide_until_landing()
            self._show_mica_colour()
            start = self.player.get_cover_place()
            texture = self.player.get_cover_texture()

            if start is None or not can_fly() or (texture is None and not self.is_list):
                start = None

            elif not self.is_list:
                if self.cover.key == self._shown_path and self.cover.picture is not None:
                    texture = self.cover.picture.texture  # as sharp as it will be there

                elif self.cover.picture is None:
                    # The large one is still being read: it isn't a grey tile when the other arrives
                    self.cover.show_texture(self._shown_path, texture)

        super().present()
        self._raise()
        self._show_waveform()

        if is_opening:
            # Windows puts it in some other place first, with nothing painted
            self._flight_id = GLib.timeout_add(
                FRAME_TIME if start is not None else NUM_LANDING_FRAMES * FRAME_TIME, self._on_opened, texture, start)

    def close(self, *_args):

        if self.is_visible():
            self.on_close_request()

    def on_close_request(self, *_args):

        self._remember_position()
        self._read_mica_colour()
        self._stop_flight(is_closing=True)
        self.waveforms.stop()

        if not self._fly_out():
            self.hide()
            self.on_cover_here(False, False)

        return True

    # The cover, from the bar and back #

    def _grow_cover(self):
        """Without travelling: it grows here while the one in the bar goes, as your picture in the menu at the top."""

        add_css_class(self.cover, "sd-arriving")
        GLib.timeout_add(FRAME_TIME, remove_css_class, self.cover, "sd-arriving")

    def _set_cloaked(self, is_cloaked):
        """Open for GTK, which paints it, and for Windows, but not on the screen."""

        def call(_user32, handle, wintypes):

            from ctypes import byref, sizeof, windll  # pylint: disable=import-outside-toplevel

            value = wintypes.BOOL(is_cloaked)
            windll.dwmapi.DwmSetWindowAttribute(handle, 13, byref(value), sizeof(value))  # DWMWA_CLOAK

        self._is_cloaked = is_cloaked
        self._call_windows(call)

    def _hide_until_landing(self):
        """The window itself would be there before the cover, that travels with a picture of the rest."""

        self.widget.realize()  # its window of Windows
        self._set_cloaked(True)
        self._reveal_id = GLib.timeout_add(LONGEST_HIDE_TIME, self._reveal)

    def _reveal(self):

        if self._reveal_id is not None:
            GLib.source_remove(self._reveal_id)
            self._reveal_id = None

        if self._is_cloaked:
            self._set_cloaked(False)
            self._on_mica_changed()

        return GLib.SOURCE_REMOVE

    # Mica #

    def _show_mica_colour(self):
        """Windows takes Mica only when the window has been open for a while: it was plain grey until then, and changed
        at once. Meanwhile it has the colour that Mica will have, which then goes little by little."""

        button = self.player.cover_button
        root = button.get_root()
        colour = None

        if root is not None and root.has_css_class(MICA_CLASS):
            colour = self._mica_colours.get(is_dark_mode()) or button.window_background.get_color()

        self.body.show_colour(colour)
        self._stop_waiting_for_mica()

    def _on_mica_changed(self, *_args):

        if (self.body.colour is not None and self._mica_id is None and not self._is_cloaked
                and self.widget.has_css_class(MICA_CLASS)):
            self._mica_id = GLib.timeout_add(MICA_SETTLE_TIME, self._on_mica_settled)

    def _on_mica_settled(self):
        self._mica_id = None
        self.body.fade_colour()
        return GLib.SOURCE_REMOVE

    def _on_mica_shown(self):

        def read():
            self._mica_id = None
            self._read_mica_colour()
            return GLib.SOURCE_REMOVE

        # Once that frame is on the screen
        self._mica_id = GLib.timeout_add(MICA_SETTLE_TIME, read)

    def _read_mica_colour(self):
        """For the next time it opens. In a window that isn't the active one, Mica is plain grey."""

        if (self.is_visible() and self.body.colour is None and self.widget.is_active()
                and self.widget.has_css_class(MICA_CLASS) and not self._is_cloaked and not self.is_covered()):
            place = self._get_place()
            colour = self._get_shown_colour(place) if place is not None else None

            if colour is not None:
                self._mica_colours[is_dark_mode()] = colour

    def _stop_waiting_for_mica(self):

        if self._mica_id is not None:
            GLib.source_remove(self._mica_id)
            self._mica_id = None

    def _get_shown_colour(self, place):
        """That of the background on the screen, with Mica or without it, where there's never anything else: under the
        cover, at the left of the texts."""

        def call(user32, _handle, wintypes):

            from ctypes import windll  # pylint: disable=import-outside-toplevel

            user32.GetDC.restype = wintypes.HDC
            user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
            windll.gdi32.GetPixel.argtypes = (wintypes.HDC, wintypes.INT, wintypes.INT)
            windll.gdi32.GetPixel.restype = wintypes.DWORD
            screen = user32.GetDC(None)

            try:
                margin = MARGIN / 2 * get_ui_scale() * self.widget.get_scale_factor()
                value = windll.gdi32.GetPixel(
                    screen, round(place.left + margin), round(place.top + place.size + margin))
            finally:
                user32.ReleaseDC(None, screen)

            if value == 0xFFFFFFFF:  # CLR_INVALID
                return None

            colour = Gdk.RGBA()
            colour.red, colour.green, colour.blue = (((value >> shift) & 0xFF) / 255 for shift in (0, 8, 16))
            colour.alpha = 1
            return colour

        return self._call_windows(call)

    def _get_texture(self, top, height, colour=None):
        """A part of the window, as it is now. colour: of the background; if it isn't known, the one that Mica more or
        less has here."""

        width, scale = self.body.get_width(), self.widget.get_scale_factor()
        snapshot = Gtk.Snapshot()
        snapshot.scale(scale, scale)
        snapshot.append_color(
            colour or self.body.colour or self.player.cover_button.window_background.get_color(),
            Graphene.Rect().init(0, 0, width, self.body.get_height()))
        Gtk.WidgetPaintable(widget=self.body).snapshot(snapshot, width, self.body.get_height())
        return self.widget.get_renderer().render_texture(
            snapshot.to_node(), Graphene.Rect().init(0, top * scale, width * scale, height * scale))

    def _get_panel(self, colour=None):
        """What is under the cover."""

        height, scale = self.body.get_height(), self.widget.get_scale_factor()
        top = self.stage.get_height() - 2 * COVER_RADIUS  # the corners of the cover are round when it leaves

        if top <= 0 or height <= top:
            return None

        return Panel(get_picture(self._get_texture(top, height - top, colour)), 2 * COVER_RADIUS * scale,
                     COVER_RADIUS * get_ui_scale() * scale)

    def check_sight(self, *_args):
        """Under the main window, nothing says that this one is open: the cover goes back to the bar until this one is
        in sight again. Nothing tells when it's covered: it's looked at when another window becomes the active one."""

        self._stop_checking_sight()

        if self.is_visible():
            self._sight_id = GLib.timeout_add(SIGHT_TIME, self._on_check_sight)

    def _on_check_sight(self):

        self._sight_id = None

        if not self.widget.is_active() and not self.player.window.widget.is_active():
            self.hold_over(False)  # you've gone to another program

        # On its way, it's the flight that says where the cover is, and it's looked at again when it arrives
        if self.is_visible() and self.flight is None and self._flight_id is None and not self._is_cloaked:
            is_in_sight_now = not self.is_covered()
            self.on_visible(is_in_sight_now)
            self.on_cover_here(is_in_sight_now and not self.is_list, False)

        return GLib.SOURCE_REMOVE

    def _stop_checking_sight(self):

        if self._sight_id is not None:
            GLib.source_remove(self._sight_id)
            self._sight_id = None

    def _get_place(self):
        """That of the cover, or of the list instead of it."""
        return get_screen_place(self.stage, top_radius=COVER_RADIUS)

    def _on_opened(self, texture, start):

        if not self._is_painted() and self._is_cloaked:
            return GLib.SOURCE_CONTINUE

        self._flight_id = None

        if start is not None and self._is_painted():
            self._fly_in(texture, start)
        else:
            self._show_in_place()

        return GLib.SOURCE_REMOVE

    def _is_painted(self):
        """Its picture isn't empty."""

        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable(widget=self.body).snapshot(snapshot, self.body.get_width(), self.body.get_height())
        return snapshot.to_node() is not None

    def _show_in_place(self):
        """Without travelling."""

        self._grow_cover()
        self._reveal()
        self.on_cover_here(not self.is_list, False)
        self.check_sight()

    def _fly_in(self, texture, start):

        end = self._get_place()

        if end is None or not is_same_screen(start, end):
            self._show_in_place()
            return

        if self.is_list:
            # The cover stays in the bar: it's the window that comes from there
            self.flight = CoverFlight(
                self._get_texture(0, self.stage.get_height()), start, end, FLY_TIME,
                on_start=lambda: self.on_cover_here(False, False), on_land=self._on_flown_in,
                panel=self._get_panel(), fade=FADE_IN)
            return

        self.flight = CoverFlight(
            texture, start, end, FLY_TIME,
            on_start=lambda: self.on_cover_here(True, True), on_land=self._on_flown_in, panel=self._get_panel())

    def _on_flown_in(self):
        self._reveal()
        self._finish_flight(self.stage)
        self.check_sight()

    def _fly_out(self):

        start = self._get_place() if can_fly() else None

        if start is None or self.is_covered():  # then the bar has it already
            return False

        end = self.player.get_cover_place()
        has_way = (end is not None and is_same_screen(start, end)
                   and is_in_sight(self.player.cover_button, end, self.stage))

        if has_way and not self.is_list and self.cover.picture is not None:
            self.flight = CoverFlight(
                self.cover.picture.texture, start, end, FLY_TIME, on_start=self._hide_at_once,
                on_land=self._on_flown_out, panel=self._get_panel(self._get_shown_colour(start)))
            return True

        if self._is_cloaked:
            return False

        # The whole window goes to the bar, or away where it is if the bar isn't in sight
        colour = self._get_shown_colour(start)
        self.flight = CoverFlight(
            self._get_texture(0, self.stage.get_height(), colour), start, end if has_way else start,
            FLY_TIME if has_way else FADE_TIME, on_start=self._hide_at_once, on_land=self._on_faded_out,
            panel=self._get_panel(colour), fade=FADE_OUT)
        return True

    def _hide_at_once(self):
        """Without what Windows does when a window closes: its picture is over it."""

        self._set_cloaked(True)
        self.hide()

    def _on_faded_out(self):

        self.on_visible(False)
        self.on_cover_here(False, False)
        flight, self.flight = self.flight, None
        flight.finish()

    def _on_visible(self, *_args):
        """While the cover goes back, the arrows of its place don't change."""

        if not self.is_visible():
            self._stop_waiting_for_mica()

        if self.flight is None:
            self.on_visible(self.is_visible())

    def _on_flown_out(self):
        self.on_visible(False)
        self.on_cover_here(False, True)
        self._finish_flight(self.player.cover_button)

    def _finish_flight(self, widget):
        """The one that travels goes when the one under it has been painted, however long it takes."""

        flight, self.flight = self.flight, None
        num_frames = 0

        def on_frame(*_args):

            nonlocal num_frames
            num_frames += 1

            if num_frames <= NUM_LANDING_FRAMES:
                return GLib.SOURCE_CONTINUE

            flight.finish()
            return GLib.SOURCE_REMOVE

        if flight is not None:
            widget.add_tick_callback(on_frame)

    def _stop_flight(self, is_closing=False):
        """is_closing: if it wasn't seen yet, it won't be now."""

        if self._flight_id is not None:
            GLib.source_remove(self._flight_id)
            self._flight_id = None

        if self.flight is not None:
            self.flight.cancel()
            self.flight = None

        if not is_closing:
            self._reveal()

        elif self._reveal_id is not None:
            GLib.source_remove(self._reveal_id)
            self._reveal_id = None

    def destroy(self):

        self._stop_flight()
        self._stop_checking_sight()
        self._stop_waiting_for_mica()
        self._hide_note()
        self.waveforms.stop()
        self.position_thumb.destroy()

        if self.update in self.player.file_callbacks:
            self.player.file_callbacks.remove(self.update)

        for binding in self._bindings:
            binding.unbind()

        owner_handle = self._owner_handle
        super().destroy()

        if owner_handle:
            from ctypes import windll  # pylint: disable=import-outside-toplevel
            windll.user32.DestroyWindow(owner_handle)

    def on_key_pressed(self, _controller, keyval, _keycode, state):

        if self.equalizer_popover.get_visible() or self.volume_popover.get_visible():
            return False

        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        focus_widget = self.widget.get_focus()

        if keyval == Gdk.KEY_space and modifiers == Gdk.ModifierType.CONTROL_MASK:
            # Space alone is the same everywhere: sdspace
            self.player.toggle()
            return True

        if modifiers:
            return False

        if keyval == Gdk.KEY_Escape:
            if self.is_list:
                self.show_list(False)

            return True

        if keyval in {Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_KP_Left, Gdk.KEY_KP_Right}:
            if isinstance(focus_widget, Gtk.Scale):
                return False

            self.player.skip(SEEK_STEP if keyval in {Gdk.KEY_Right, Gdk.KEY_KP_Right} else -SEEK_STEP)
            return True

        return False

    def on_pin_toggled(self, button):

        config.sections["souldigger"]["player_on_top"] = button.get_active()
        config.write_configuration()
        self._place_on_top()

    # GTK can't put a window anywhere or over the others: these ask Windows

    def _call_windows(self, call):

        if sys.platform != "win32" or self.get_surface() is None:
            return None

        try:
            from ctypes import windll, wintypes  # pylint: disable=import-outside-toplevel
            return call(windll.user32, wintypes.HWND(self.get_surface().get_handle()), wintypes)

        except Exception as error:  # pylint: disable=broad-except
            log.add_debug("Player window: %s", error)
            return None

    def _leave_taskbar(self, *_args):
        """Windows gives no button to a window that has an owner. The main window can't be it, or this one would be
        minimized with it: it's one that is never seen."""

        def call(user32, handle, wintypes):

            from ctypes import c_int, c_void_p  # pylint: disable=import-outside-toplevel

            if self._owner_handle is None:
                create_window = user32.CreateWindowExW
                create_window.restype = wintypes.HWND
                create_window.argtypes = (
                    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, c_int, c_int, c_int, c_int,
                    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
                # WS_EX_TOOLWINDOW, WS_POPUP
                owner_handle = create_window(0x80, "Static", None, 0x80000000, 0, 0, 0, 0, None, None, None, None)
                self._owner_handle = wintypes.HWND(owner_handle)

            set_owner = user32.SetWindowLongPtrW
            set_owner.restype = c_void_p
            set_owner.argtypes = (wintypes.HWND, c_int, c_void_p)
            set_owner(handle, -8, self._owner_handle.value)  # GWLP_HWNDPARENT

        self._call_windows(call)

    def is_covered(self):
        """Open, but with another window over it, even if it's only a part."""

        if self._is_cloaked:
            return False

        def call(user32, handle, wintypes):

            from ctypes import byref  # pylint: disable=import-outside-toplevel

            rect = wintypes.RECT()

            if user32.IsIconic(handle):
                return True

            user32.GetWindowRect(handle, byref(rect))
            user32.WindowFromPoint.restype = user32.GetAncestor.restype = wintypes.HWND
            user32.WindowFromPoint.argtypes = (wintypes.POINT,)
            user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)

            user32.GetWindow.restype = wintypes.HWND
            user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)

            def is_own(found):
                """This window, or one of its menus or boxes: Windows has this one as their owner."""

                found = user32.GetAncestor(found, 2)  # GA_ROOT

                while found and found != handle.value:
                    found = user32.GetWindow(found, 4)  # GW_OWNER

                return bool(found)

            for part_x in (0.15, 0.5, 0.85):
                for part_y in (0.1, 0.5, 0.9):
                    point = wintypes.POINT(round(rect.left + (rect.right - rect.left) * part_x),
                                           round(rect.top + (rect.bottom - rect.top) * part_y))
                    found = user32.WindowFromPoint(point)

                    # Nothing is found out of the screen
                    if found and not is_own(found):
                        return True

            return False

        return self.is_visible() and bool(self._call_windows(call))

    def hold_over(self, is_held):
        """While the pointer is on the cover of the bar. With the click that closes this window, Windows puts the main
        one over it before anyone knows of that click: it vanished for a moment, and then it left from there."""

        if is_held == self._is_held_over:
            return

        self._is_held_over = is_held
        self._place_on_top()

        if not is_held and self.is_visible():
            self._stay_under_other_programs()

    def _stay_under_other_programs(self):
        """What isn't always on top any more goes over all the others, also those of the program you've gone to."""

        def call(user32, handle, wintypes):

            from ctypes import byref  # pylint: disable=import-outside-toplevel

            user32.GetForegroundWindow.restype = wintypes.HWND
            front, process, own_process = user32.GetForegroundWindow(), wintypes.DWORD(), wintypes.DWORD()

            if not front:
                return

            user32.GetWindowThreadProcessId(wintypes.HWND(front), byref(process))
            user32.GetWindowThreadProcessId(handle, byref(own_process))

            if process.value != own_process.value:
                user32.SetWindowPos(handle, wintypes.HWND(front), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

        if not self.pin_button.get_active():
            self._call_windows(call)

    def _place_on_top(self):

        is_on_top = self.pin_button.get_active() or self._is_held_over

        def call(user32, handle, wintypes):
            flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
            # HWND_TOPMOST, HWND_NOTOPMOST
            user32.SetWindowPos(handle, wintypes.HWND(-1 if is_on_top else -2), 0, 0, 0, 0, flags)

        self._call_windows(call)

    def _raise(self):
        """Over the main window, that has just been clicked: being the active one isn't always enough for that."""

        def call(user32, handle, _wintypes):
            user32.SetWindowPos(handle, None, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOP, SWP_NOSIZE | SWP_NOMOVE

        self._call_windows(call)

    def stay_over(self):
        """As _raise, but the main window is still the active one."""

        def call(user32, handle, _wintypes):
            user32.SetWindowPos(handle, None, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # and SWP_NOACTIVATE

        self._call_windows(call)

    def _remember_position(self):

        def call(user32, handle, wintypes):

            from ctypes import byref  # pylint: disable=import-outside-toplevel

            rect = wintypes.RECT()

            if user32.IsIconic(handle) or not user32.GetWindowRect(handle, byref(rect)):
                return

            config.sections["souldigger"]["player_window_position"] = [rect.left, rect.top]
            config.write_configuration()

        self._call_windows(call)

    def _on_map(self, *_args):

        position = config.sections["souldigger"].get("player_window_position")

        def call(user32, handle, wintypes):

            from ctypes import byref  # pylint: disable=import-outside-toplevel

            rect = wintypes.RECT()
            user32.GetWindowRect(handle, byref(rect))
            pos_x, pos_y = (int(value) for value in position)
            place = wintypes.RECT(pos_x, pos_y, pos_x + rect.right - rect.left, pos_y + rect.bottom - rect.top)

            # The screen it was on may not be there any more (MONITOR_DEFAULTTONULL)
            if user32.MonitorFromRect(byref(place), 0):
                flags = 0x0001 | 0x0004 | 0x0010  # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
                user32.SetWindowPos(handle, None, pos_x, pos_y, 0, 0, flags)

        if position and len(position) == 2:
            self._call_windows(call)

        if self.pin_button.get_active():
            self._place_on_top()
