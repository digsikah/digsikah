# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The player in a window of its own: the cover, the song and its controls, and what comes next.

It's the same player as the bar's (sdplayer.py), seen larger: the bars of the song and of the volume share their values
with it, and the texts and icons follow the bar's. Closing this window doesn't stop the music, and the main one can be
minimized meanwhile. It's always as large, with the cover or with the list.

It has no button in the taskbar, where Digsikah is one program with one window. That's why it can't be minimized: there
would be no way back. The cover of the bar brings it to the front."""

import os
import sys
import threading

from collections import deque

from gi.repository import Gdk
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine import sdaudio
from pynicotine.config import config
from pynicotine.gtkgui.sdcollectionpage import SONGS
from pynicotine.gtkgui.sdcollectionpage import count_text
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdplayer import read_song_info
from pynicotine.gtkgui.sdstatsdata import COVER_SIZE as READ_COVER_SIZE
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import LooseSong
from pynicotine.gtkgui.widgets.columnview import format_quality
from pynicotine.gtkgui.widgets.sdboard import ignore_wheel
from pynicotine.gtkgui.widgets.sdequalizerbox import EqualizerPopover
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdselector import EASE
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.window import Window
from pynicotine.logfacility import log
from pynicotine.slskmessages import FileAttributes

WIDTH = 360
MARGIN = 16
COVER_SIZE = 326
SMALL_COVER_SIZE = 64
ROW_COVER_SIZE = 32
DURATION = 0.25
SEEK_STEP = 5                 # seconds, with the arrows
MAX_KNOWN_SONGS = 1000
STAYS_ON_TOP = sys.platform == "win32"  # GTK has nothing for it


class SongReader:
    """What the files of the list say of themselves, read in a thread as their rows come into sight."""

    def __init__(self):

        self._infos = {}
        self._waiting = deque()
        self._callbacks = {}
        self._thread = None

    def get(self, file_path, callback):
        """callback(SongInfo), at once if it's known."""

        if file_path in self._infos:
            callback(self._infos[file_path])
            return

        self._callbacks.setdefault(file_path, []).append(callback)

        if len(self._callbacks[file_path]) > 1:
            return

        self._waiting.append(file_path)

        if self._thread is None:
            self._start()

    def _start(self):
        self._thread = threading.Thread(target=self._read_waiting, name="DigsikahPlayerSongs", daemon=True)
        self._thread.start()

    def _read_waiting(self):

        while self._waiting:
            file_path = self._waiting.popleft()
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


class Stage(Gtk.Widget):
    """The cover with the song under it or, with the list, the cover small in its corner, the song beside it and what
    comes next below. It's as high both ways, so that the controls never move."""

    __gtype_name__ = "DigsikahPlayerStage"

    def __init__(self, cover, large_texts, small_texts, next_box):

        super().__init__()
        self.cover = cover
        self.large_texts = large_texts
        self.small_texts = small_texts
        self.next_box = next_box
        self.is_list = False
        self._amount = self._start = 0  # of the list: 1, whole
        self._motion = Motion(self, DURATION, self._on_step, self._on_end)

        # The last one is painted over the others: on its way, the cover passes in front of the texts
        for child in (large_texts, small_texts, next_box, cover):
            child.set_parent(self)

        self._on_end()

    def _get_children(self):
        return self.cover, self.large_texts, self.small_texts, self.next_box

    def show_list(self, is_list):

        if is_list == self.is_list:
            return

        self.is_list = is_list

        if not self.get_mapped() or not animations_enabled():
            self._motion.stop()
            self._on_end()
            return

        # Halfway, it goes back from where it is
        self._start = self._amount
        self.cover.set_size(COVER_SIZE)
        self._motion.start(is_ready=True)

    def _on_step(self, progress):
        self._set_amount(self._start + (int(self.is_list) - self._start) * EASE(progress))

    def _on_end(self):

        self._set_amount(int(self.is_list))
        self.cover.set_size(SMALL_COVER_SIZE if self.is_list else COVER_SIZE)

    def _set_amount(self, amount):

        self._amount = amount

        # One goes before the other comes: over each other, they can't be read
        for child, opacity in ((self.large_texts, 1 - 2 * amount), (self.small_texts, 2 * amount - 1),
                               (self.next_box, 2 * amount - 1)):
            opacity = max(0, min(1, opacity))
            child.set_opacity(opacity)
            child.set_child_visible(opacity > 0)

        self.queue_allocate()

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, _for_size):

        scale = get_ui_scale()

        if orientation == Gtk.Orientation.HORIZONTAL:
            for child in self._get_children():
                child.measure(orientation, -1)

            return round(WIDTH * scale), round(WIDTH * scale), -1, -1

        height = round(COVER_SIZE * scale) + self.large_texts.measure(orientation, -1)[1]
        return height, height, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        scale = get_ui_scale()
        margin = round(MARGIN * scale)
        large = round(COVER_SIZE * scale)
        small = round(SMALL_COVER_SIZE * scale)
        left = (width - large) // 2
        size = self.cover.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        shown = large + (small - large) * self._amount
        self._allocate(self.cover, size, size, left + (margin - left) * self._amount, 0, shown / size)
        self._allocate(self.large_texts, width - 2 * margin, height - large, margin, large)
        text_left = margin + small + round(12 * scale)
        self._allocate(self.small_texts, width - margin - text_left, small, text_left, 0)
        self._allocate(self.next_box, width, height - small, 0, small)

    @staticmethod
    def _allocate(child, width, height, pos_x, pos_y, scale=1):

        child.measure(Gtk.Orientation.HORIZONTAL, -1)
        child.measure(Gtk.Orientation.VERTICAL, width)
        position = Graphene.Point()
        position.x, position.y = pos_x, pos_y
        transform = Gsk.Transform().translate(position)
        child.allocate(width, height, -1, transform.scale(scale, scale) if scale != 1 else transform)

    def do_dispose(self):

        for child in self._get_children():
            if child is not None and child.get_parent() is self:
                child.unparent()

        Gtk.Widget.do_dispose(self)


class NextRow(Gtk.Box):
    """A song of an album as on its page (number, title, length), or a loose one with its cover and its artist."""

    __gtype_name__ = "DigsikahPlayerNextRow"

    def __init__(self):

        super().__init__(spacing=12)
        self.file_path = None
        self.number_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        self.number_label.set_size_request(20, -1)
        self.cover = Cover(ROW_COVER_SIZE)
        self.cover.set_icon_name("sd-music-note-symbolic")
        self.cover.set_valign(Gtk.Align.CENTER)
        add_css_class(self.cover, "sd-small-cover")
        self.title_label = full_text_when_cut(new_label())
        self.artist_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        self.duration_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(self.title_label)
        texts.append(self.artist_label)

        for widget in (self.number_label, self.cover, texts, self.duration_label):
            self.append(widget)

    def show_song(self, file_path, info, is_loose, covers):

        self.file_path = file_path
        self.number_label.set_visible(not is_loose)
        self.cover.set_visible(is_loose)
        self.artist_label.set_visible(is_loose)
        self.show_info(info)

        if is_loose:
            self.cover.show_album(file_path, get_loose_song(file_path, info), covers)
        else:
            self.cover.clear()

    def show_info(self, info):

        title = info.title if info is not None else os.path.splitext(os.path.basename(self.file_path))[0]
        self.title_label.set_text(title)
        self.artist_label.set_text(info.artist if info is not None else "")
        self.number_label.set_text(str(info.number or "") if info is not None else "")
        self.duration_label.set_text(format_time(info.duration) if info is not None and info.duration else "")


def get_loose_song(file_path, info):
    """What the cover of one file is read from."""

    return LooseSong(info.title if info is not None else "", info.artist if info is not None else "",
                     (os.path.dirname(file_path),), file_path)


def get_info_text(file_path, info):
    """"Set It Off · 2002 · FLAC 16-bit · 44.1 kHz"."""

    attributes = FileAttributes(
        bitrate=round(info.bitrate) if info.bitrate and not info.bit_depth else None,
        sample_rate=info.sample_rate if info.bit_depth else None, bit_depth=info.bit_depth)
    quality = format_quality(os.path.basename(file_path), attributes)
    return " · ".join(part for part in (info.album, info.year, quality) if part)


class PlayerWindow(Window):

    sd_backdrop = True  # Mica, if the main window has it

    def __init__(self, player, on_visible):
        """on_visible(whether it's open), when it opens and when it closes."""

        self.player = player
        self.on_visible = on_visible
        self.reader = SongReader()
        self.covers = None        # for the large one, with the pixels this screen needs
        self.is_loose = False     # the list: loose songs, or the ones of an album or a folder
        self._shown_path = None
        self._bindings = []
        self._owner_handle = None  # of the hidden window that keeps this one out of the taskbar

        widget = Gtk.Window(title="Digsikah", resizable=False, titlebar=self._create_title_bar())
        super().__init__(widget)
        widget.connect("realize", self._leave_taskbar)
        add_css_class(widget, "sd-main")
        add_css_class(widget, "sd-player-window")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(body, "sd-player")
        body.append(self._create_stage())
        body.append(self._create_position())
        body.append(self._create_buttons())
        body.append(self._create_tools())
        widget.set_child(body)

        # It isn't given to the application, that closes with the last of its windows
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key_pressed)
        widget.add_controller(keys)
        widget.connect("close-request", self.on_close_request)
        widget.connect_after("map", self._on_map)
        widget.connect("notify::visible", lambda *_args: self.on_visible(widget.get_visible()))

        player.file_callbacks.append(self.update)
        self.update()

    # What it's made of #

    def _create_title_bar(self):

        content = Gtk.Box()
        logo = Gtk.Image(icon_name="sd-logo-symbolic", margin_start=MARGIN, margin_end=8)
        add_css_class(logo, "sd-logo")
        content.append(logo)
        name_label = new_label("Digsikah", css_classes=("sd-small",), hexpand=True)
        content.append(name_label)

        self.pin_button = Gtk.ToggleButton(
            icon_name="sd-fl-pin-symbolic", tooltip_text=_("Always on top"), visible=STAYS_ON_TOP,
            focus_on_click=False, active=bool(config.sections["souldigger"].get("player_on_top")))
        set_name(self.pin_button, _("Always on top"))
        add_css_class(self.pin_button, "sd-player-pin")
        self.pin_button.connect("toggled", self.on_pin_toggled)
        content.append(self.pin_button)
        content.append(Gtk.WindowControls(side=Gtk.PackType.END, decoration_layout=":close"))

        title_bar = Gtk.WindowHandle(child=content)
        add_css_class(title_bar, "sd-player-titlebar")
        return title_bar

    def _create_stage(self):

        self.cover = Cover(COVER_SIZE)
        self.cover.set_icon_name("sd-music-note-symbolic")

        large_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=16)
        small_texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title_buttons, self.artist_buttons, self.info_labels = [], [], []

        for box, title_class in ((large_texts, "sd-player-large-title"), (small_texts, "sd-player-title")):
            for buttons, css_classes, on_clicked in ((self.title_buttons, (title_class,), self.on_title_clicked),
                                                     (self.artist_buttons, (), self.on_artist_clicked)):
                button = Gtk.Button(child=full_text_when_cut(new_label(css_classes=css_classes)),
                                    halign=Gtk.Align.START, focus_on_click=False)
                add_css_class(button, "flat")
                add_css_class(button, "sd-album-artist")
                button.connect("clicked", on_clicked)
                buttons.append(button)
                box.append(button)

            info_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
            self.info_labels.append(info_label)
            box.append(info_label)

        self.stage = Stage(self.cover, large_texts, small_texts, self._create_next_box())
        return self.stage

    def _create_next_box(self):

        header = Gtk.Box(spacing=12, margin_top=16, margin_bottom=8, margin_start=MARGIN, margin_end=MARGIN)
        header.append(new_label(_("Up next"), css_classes=("sd-player-title",), ellipsize=False))
        self.count_label = new_label(css_classes=("sd-t2", "sd-small"))
        header.append(self.count_label)

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _factory, item: item.set_child(NextRow()))
        factory.connect("bind", self._on_bind_row)
        factory.connect("unbind", self._on_unbind_row)
        self.next_files = Gtk.StringList()
        selection = Gtk.SingleSelection(model=self.next_files, autoselect=False, can_unselect=True)
        self.next_view = Gtk.ListView(model=selection, factory=factory)
        self.next_view.connect("activate", self.on_song_activated)
        add_css_class(self.next_view, "sd-rows")
        add_css_class(self.next_view, "sd-player-next")
        set_name(self.next_view, _("Up next"))
        scrolled = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.next_view, vexpand=True)

        self.last_label = new_label(_("This is the last song."), css_classes=("sd-t2",), xalign=0.5, wrap=True)
        self.last_label.set_valign(Gtk.Align.CENTER)
        self.next_stack = Gtk.Stack()
        self.next_stack.add_named(scrolled, "songs")
        self.next_stack.add_named(self.last_label, "last")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(header)
        box.append(self.next_stack)
        return box

    def _create_position(self):

        player = self.player
        self.position_scale = Gtk.Scale(draw_value=False, adjustment=player.position_scale.get_adjustment(),
                                        focus_on_click=False)
        self.position_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Position")])
        self.position_scale.connect("change-value", player.on_seek)
        ignore_wheel(self.position_scale)
        self._follow(player.position_scale, self.position_scale, "sensitive")

        position_label = Gtk.Label(xalign=0, hexpand=True)
        duration_label = Gtk.Label(xalign=1)

        for source, label in ((player.position_label, position_label), (player.duration_label, duration_label)):
            add_css_class(label, "sd-player-time")
            self._follow(source, label, "label")

        duration_button = Gtk.Button(child=duration_label, focus_on_click=False)
        add_css_class(duration_button, "sd-player-time-button")
        duration_button.connect("clicked", player.on_duration_clicked)
        self._follow_name(player.duration_button, duration_button)

        times = Gtk.Box()
        times.append(position_label)
        times.append(duration_button)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=12, margin_start=MARGIN, margin_end=MARGIN)
        box.append(self.position_scale)
        box.append(times)
        return box

    def _create_buttons(self):

        player = self.player
        box = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER, margin_top=4)

        sources = (
            (player.previous_button, player.on_previous, ("sd-icon-button", "sd-player-skip")),
            (player.play_button, player.on_toggle, ("sd-player-play",)),
            (player.next_button, player.on_next, ("sd-icon-button", "sd-player-skip"))
        )

        for source, on_clicked, css_classes in sources:
            button = Gtk.Button(valign=Gtk.Align.CENTER, focus_on_click=False)
            button.connect("clicked", on_clicked)
            self._follow(source, button, "icon-name")
            self._follow(source, button, "sensitive")
            self._follow_name(source, button)
            box.append(button)

            for css_class in css_classes:
                add_css_class(button, css_class)

            if source is player.play_button:
                self.play_button = button

        return box

    def _create_tools(self):

        player = self.player
        self.volume_button = Gtk.Button(focus_on_click=False)
        self.volume_button.connect("clicked", player.on_mute_clicked)
        self._follow(player.volume_button, self.volume_button, "icon-name")
        self._follow_name(player.volume_button, self.volume_button)
        volume_scale = Gtk.Scale(width_request=96, valign=Gtk.Align.CENTER, draw_value=False, focus_on_click=False,
                                 adjustment=player.volume_scale.get_adjustment())
        volume_scale.update_property([Gtk.AccessibleProperty.LABEL], [_("Volume")])

        self.shuffle_button = Gtk.ToggleButton(icon_name="sd-shuffle-symbolic", tooltip_text=_("Shuffle"),
                                               active=player.is_shuffled(), focus_on_click=False)
        set_name(self.shuffle_button, _("Shuffle"))
        add_css_class(self.shuffle_button, "sd-player-toggle")
        self.shuffle_button.connect("toggled", lambda button: player.set_shuffled(button.get_active()))

        self.view_button = Gtk.Button(focus_on_click=False)
        self.view_button.connect("clicked", lambda *_args: self.show_list(not self.stage.is_list))
        self._update_view_button()

        self.equalizer_popover = EqualizerPopover(player)
        self.equalizer_popover.switch.connect("notify::active", self._update_equalizer_button)
        self.equalizer_button = Gtk.MenuButton(icon_name="sd-equalizer-symbolic", tooltip_text=_("Equalizer"),
                                               popover=self.equalizer_popover, direction=Gtk.ArrowType.UP,
                                               focus_on_click=False, visible=sdaudio.has_equalizer())
        set_name(self.equalizer_button, _("Equalizer"))
        self._update_equalizer_button()

        box = Gtk.Box(spacing=4, margin_top=8, margin_bottom=12, margin_start=8, margin_end=8)

        for button in (self.volume_button, self.shuffle_button, self.view_button, self.equalizer_button):
            add_css_class(button, "sd-icon-button")

        for child in (self.volume_button, volume_scale, Gtk.Box(hexpand=True), self.shuffle_button, self.view_button,
                      self.equalizer_button):
            box.append(child)

        return box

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
        info_text = player.details_label.get_text() if player.is_failed else get_info_text(player.file_path, info)
        is_in_collection = player.is_in_collection()

        for buttons, text, can_go in ((self.title_buttons, info.title, is_in_collection),
                                      (self.artist_buttons, artist, is_in_collection and bool(info.artist))):
            for button in buttons:
                button.get_child().set_text(text)
                button.set_can_target(can_go)
                button.set_focusable(can_go)

        for info_label in self.info_labels:
            info_label.set_text(info_text)

        self.widget.set_title(f"{info.title} · {info.artist}" if info.artist else info.title)

        if has_changed:
            self._show_cover()

        self._update_next()
        self.equalizer_popover.update()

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
        is_loose = bool(player.queue) and not player.goes_on
        self.count_label.set_text(count_text(len(files), SONGS) if files else "")
        self.next_stack.set_visible_child_name("songs" if files else "last")
        old_files = tuple(item.get_string() for item in self.next_files)

        if is_loose == self.is_loose and files == old_files:
            return

        num_gone = len(old_files) - len(files)

        if is_loose == self.is_loose and files and num_gone > 0 and old_files[num_gone:] == files:
            # Only the ones that have been heard go
            self.next_files.splice(0, num_gone, [])
            return

        self.is_loose = is_loose
        (add_css_class if is_loose else remove_css_class)(self.next_view, "sd-player-loose")
        self.next_files.splice(0, len(old_files), list(files))

    def _on_bind_row(self, _factory, list_item):

        row = list_item.get_child()
        file_path = list_item.get_item().get_string()
        is_loose = self.is_loose
        row.show_song(file_path, None, is_loose, self.player.covers)

        def on_read(info):
            if row.file_path == file_path:
                row.show_info(info)
                list_item.set_accessible_label(", ".join(filter(None, (info.title, info.artist))))

        self.reader.get(file_path, on_read)

    @staticmethod
    def _on_unbind_row(_factory, list_item):
        row = list_item.get_child()
        row.file_path = None
        row.cover.clear()

    def on_song_activated(self, _view, position):

        player = self.player
        file_path = self.next_files.get_string(position)

        if file_path:
            player.play_file(file_path, player.queue, player.goes_on)

    def show_list(self, is_list):

        self.stage.show_list(is_list)
        self._update_view_button()

        focus_widget = self.widget.get_focus()

        if not is_list and focus_widget is not None and focus_widget.is_ancestor(self.next_view):
            self.play_button.grab_focus()

    def _update_view_button(self):
        """It shows what you'll see."""

        label = _("Show the cover") if self.stage.is_list else _("Show what's up next")
        self.view_button.set_icon_name("sd-image-symbolic" if self.stage.is_list else "sd-queue-symbolic")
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
        if own_profile.collection_page.load_items() and self.player.window.sd_users.show_own_widget():
            own_profile.collection_page.show_artist(info.artist)
        else:
            self.player.window.sd_users.show_own_profile("collection")

    # The window #

    def present(self):

        self.update()

        if not self.is_visible():
            self.play_button.grab_focus()  # Space pauses

        super().present()
        self._raise()

    def close(self, *_args):

        if self.is_visible():
            self.on_close_request()

    def on_close_request(self, *_args):

        self._remember_position()
        self.hide()
        return True

    def destroy(self):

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

        if self.equalizer_popover.get_visible():
            return False

        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        focus_widget = self.widget.get_focus()

        if keyval == Gdk.KEY_space and modifiers in {0, Gdk.ModifierType.CONTROL_MASK}:
            if isinstance(focus_widget, Gtk.Button) and not modifiers:
                return False

            self.player.toggle()
            return True

        if modifiers:
            return False

        if keyval == Gdk.KEY_Escape:
            if self.stage.is_list:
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

        def call(user32, handle, wintypes):

            from ctypes import byref  # pylint: disable=import-outside-toplevel

            rect = wintypes.RECT()

            if user32.IsIconic(handle):
                return True

            user32.GetWindowRect(handle, byref(rect))
            user32.WindowFromPoint.restype = user32.GetAncestor.restype = wintypes.HWND
            user32.WindowFromPoint.argtypes = (wintypes.POINT,)
            user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)

            for part_x in (0.15, 0.5, 0.85):
                for part_y in (0.1, 0.5, 0.9):
                    point = wintypes.POINT(round(rect.left + (rect.right - rect.left) * part_x),
                                           round(rect.top + (rect.bottom - rect.top) * part_y))
                    found = user32.WindowFromPoint(point)

                    # Nothing is found out of the screen
                    if found and user32.GetAncestor(found, 2) != handle.value:  # GA_ROOT
                        return True

            return False

        return self.is_visible() and bool(self._call_windows(call))

    def _place_on_top(self):

        is_on_top = self.pin_button.get_active()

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
