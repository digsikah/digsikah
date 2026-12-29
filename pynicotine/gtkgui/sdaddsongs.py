# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Songs of your collection for one of your lists, without leaving it: the flyout of its Add songs button."""

from itertools import chain
from itertools import zip_longest

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import clear_text
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap

WIDTH = 360
COVER_SIZE = 32
ROW_HEIGHT = 55
GROUP_HEIGHT = 26
NUM_ROWS = 5.5     # the last one, cut: it says that there are more
PAGE_SONGS = 50    # each time that the end is in sight
NEAR_END = 200


def mix_artists(songs):
    """One of each artist, then another one of each, and so on: the first rows aren't all by the same one."""

    artists = {}

    for song in songs:
        artists.setdefault(song.sort_name, []).append(song)

    return [song for turn in zip_longest(*artists.values()) for song in turn if song is not None]


class SongRow(Gtk.ListBoxRow):

    __gtype_name__ = "DigsikahAddSongRow"

    def __init__(self, collection_page, song):

        super().__init__()
        self.song = song
        self.name = ", ".join(filter(None, (song.title, collection_page.get_item_text(song))))
        line = Gtk.Box(spacing=12)
        add_css_class(line, "sd-wish-idea")
        cover = Cover(COVER_SIZE)
        cover.set_icon_name("sd-music-note-symbolic")
        cover.set_valign(Gtk.Align.CENTER)
        cover.show_album(song.key, song, collection_page.get_song_covers())
        line.append(cover)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)

        for text, css_class in ((song.title, "sd-add-name"), (collection_page.get_item_text(song), "sd-t2")):
            label = new_label(text, css_classes=("sd-small", css_class), hexpand=True)
            label.set_max_width_chars(1)
            texts.append(label)

        line.append(texts)
        self.mark = Gtk.Image(pixel_size=16, valign=Gtk.Align.CENTER)
        add_css_class(self.mark, "sd-add-mark")
        line.append(self.mark)
        self.set_child(line)

    def set_in_list(self, is_in):
        self.mark.set_from_icon_name("sd-checkmark-symbolic" if is_in else "sd-add-symbolic")
        set_css_class(self.mark, "sd-on", is_in)
        set_name(self, f"{self.name}, {_('In the list')}" if is_in else self.name)


class AddSongsFlyout:
    """Until you type, it proposes songs. A click adds one, or takes it out again, and it stays open for the next one."""

    def __init__(self, album_page):

        self.album_page = album_page
        self.collection_page = album_page.collection_page
        self.popover = None
        self.list_id = None
        self.songs = []
        self.entry = self.group_label = self.song_list = self.scrolled = None

    def open(self, button):
        """Under its button, but not inside of it: the page is made again with each song, and its button too."""

        self.list_id = self.album_page.album.name
        parent = self.album_page.scrolled
        has_bounds, bounds = button.compute_bounds(parent)

        if self.popover is not None or not has_bounds:
            return

        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y = round(bounds.get_x()), round(bounds.get_y())
        rectangle.width, rectangle.height = round(bounds.get_width()), round(bounds.get_height())
        self.popover = Gtk.Popover(
            child=self._build(), has_arrow=False, position=Gtk.PositionType.BOTTOM,
            halign=Gtk.Align.CENTER if button.get_halign() == Gtk.Align.CENTER else Gtk.Align.END)
        add_css_class(self.popover, "sd-wishes-flyout")
        add_css_class(self.popover, "sd-add-songs")
        set_name(self.popover, _("Add songs"))
        set_flyout_gap(self.popover)
        self.popover.set_parent(parent)
        self.popover.set_pointing_to(rectangle)
        self.popover.connect("closed", self._on_closed)
        self._find()
        self.popover.popup()
        self.entry.grab_focus()

    def _on_closed(self, popover):

        self.popover = None

        def leave():

            popover.unparent()
            page, button = self.album_page.scrolled, self.album_page.add_button
            window = page.get_root()

            if (window is not None and window.get_focus() in {None, page}
                    and button is not None and button.get_mapped()):
                # The one that opened it is gone if a song was added
                button.grab_focus()

        idle_add(leave)

    def _build(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=WIDTH)
        title = new_label(_("Add songs"), css_classes=("sd-body-strong",))
        self.entry = Gtk.SearchEntry(placeholder_text=_("Search your collection"))
        add_css_class(self.entry, "sd-panel-search")
        self.entry.connect("search-changed", self._find)
        self.entry.connect("activate", lambda *_args: self._focus_first())
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key_pressed)
        self.entry.add_controller(keys)

        for widget, margin_top, margin_bottom in ((title, 16, 12), (self.entry, 0, 4)):
            widget.set_margin_start(16)
            widget.set_margin_end(16)
            widget.set_margin_top(margin_top)
            widget.set_margin_bottom(margin_bottom)
            box.append(widget)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=4, margin_end=4, margin_bottom=4)
        self.group_label = new_label(css_classes=("sd-small", "sd-t2", "sd-wishes-group"))
        content.append(self.group_label)
        self.song_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, activate_on_single_click=True)
        add_css_class(self.song_list, "sd-wish-ideas")
        set_name(self.song_list, _("Songs"))
        self.song_list.connect("row-activated", self._on_song_activated)
        content.append(self.song_list)
        # Always as tall, so that nothing jumps while you type
        self.scrolled = Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           overflow=Gtk.Overflow.HIDDEN)
        self.scrolled.set_size_request(-1, round(GROUP_HEIGHT + NUM_ROWS * ROW_HEIGHT))
        self.scrolled.get_vadjustment().connect("value-changed", self._on_scrolled)
        box.append(self.scrolled)
        return box

    def _on_key_pressed(self, _controller, keyval, _keycode, _state):

        if keyval == Gdk.KEY_Escape:
            # First what is written, and then the flyout
            return clear_text(self.entry)

        return keyval in {Gdk.KEY_Down, Gdk.KEY_KP_Down} and self._focus_first()

    # What it shows #

    def _get_item(self):
        return self.collection_page.lists.lists.get_item(self.list_id)

    def _find(self, *_args):

        query = self.entry.get_text().strip()

        if query:
            self.songs = self.collection_page.find_songs(query)
            text = self.collection_page.count_songs(len(self.songs)) if self.songs else _("No results")
        else:
            text, self.songs = self._propose()

        self.group_label.set_label(text)
        self.song_list.remove_all()
        self.scrolled.get_vadjustment().set_value(0)
        self._add_rows()

    def _propose(self):
        """(what they are, songs that the list doesn't have): by its artists or, if there are none, the last ones that
        you've listened to, or that came to your collection."""

        item = self._get_item()
        songs = list(chain(*self.collection_page.get_all_songs()))

        if item is not None and item.songs:
            artists = {song.sort_name for song in item.songs if song.sort_name}
            others = [song for song in songs if song.sort_name in artists and song.file_path not in item.file_paths]

            if others:
                order = list(dict.fromkeys(song.sort_name for song in item.songs))
                return _("By the artists in this list"), mix_artists(
                    sorted(others, key=lambda song: order.index(song.sort_name)))

            songs = [song for song in songs if song.file_path not in item.file_paths]

        listened = self.collection_page.get_last_listened(songs)

        if listened:
            return _("Recently played"), listened

        return _("Recently added"), mix_artists(sorted(songs, key=lambda song: -song.added_at))

    def _add_rows(self):

        num_rows = len(list(self.song_list))

        for song in self.songs[num_rows:num_rows + PAGE_SONGS]:
            self.song_list.append(SongRow(self.collection_page, song))

        self.update()

    def _on_scrolled(self, adjustment):
        if adjustment.get_value() + adjustment.get_page_size() > adjustment.get_upper() - NEAR_END:
            self._add_rows()

    def update(self):
        """Which ones the list has now: it may have been undone, or done in the page."""

        if self.popover is None:
            return

        item = self._get_item()
        file_paths = set(item.file_paths) if item is not None else ()

        for row in self.song_list:
            row.set_in_list(row.song.file_path in file_paths)

    # What you do #

    def _focus_first(self):

        row = self.song_list.get_row_at_index(0)
        return row is not None and row.grab_focus()

    def _on_song_activated(self, _song_list, row):
        self.collection_page.lists.add_or_remove(self.list_id, row.song)
        self.update()
