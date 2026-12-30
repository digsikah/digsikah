# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""An artist in "Your collection": their picture in a circle, or the initial of their name on its colour, as the people
with no photo. Large, with the name under it, or in a small row for those you only have a few songs by."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdplayingring import PlayingRing
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdcollectionitems import ArtistItem
from pynicotine.sdfind import fold
from pynicotine.utils import humanize

RING_ROOM = 8            # beside a circle, what the ring of who is playing takes
SMALL_SIZE = 32
LARGE_RING = (3, 2)      # its width and its gap to the circle, as in the style sheet
SMALL_RING = (2, 1)
SHORT_WIDTH = 132        # with narrower columns, one number under the name
LARGE_INITIAL_SIZE = 96  # from here on, the initial is larger too


def get_picture_key(name):
    """In the CoverLoader."""
    return "artist", fold(name)[0]


def get_picture_item(name):
    """What a CoverLoader needs to read the picture of an artist."""
    return ArtistItem(name, "", 0, 0, 0, get_picture_key(name)[1], "")


def get_artist_counts(item, is_short=False):
    """"8 albums · 1 song". is_short: only the first one, where both would be cut."""

    counts = []

    if item.num_albums:
        counts.append(ngettext("%(num)s album", "%(num)s albums", item.num_albums) % {
            "num": humanize(item.num_albums)})

    if item.num_songs:
        counts.append(ngettext("%(num)s song", "%(num)s songs", item.num_songs) % {"num": humanize(item.num_songs)})

    return " · ".join(counts[:1] if is_short else counts)


class ArtistCircle(Cover):
    """The picture of an artist. Until it's known if there is one, nothing: hundreds of initials would turn into photos
    in front of you."""

    __gtype_name__ = "DigsikahArtistCircle"

    def __init__(self, size):

        super().__init__(size)
        self.is_waiting = False
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        add_css_class(self, "sd-artist-circle")
        self._fit_initial()

    def show_artist(self, name, loader):
        """loader: a CoverLoader."""

        self.set_initial(name)
        key = get_picture_key(name)

        if key != self.key:
            self.is_waiting = True
            self.show_album(key, get_picture_item(name), loader)

    def set_size(self, size):
        super().set_size(size)
        self._fit_initial()

    def _fit_initial(self):
        set_css_class(self, "sd-artist-circle-small", self.size <= SMALL_SIZE)
        set_css_class(self, "sd-artist-circle-large", self.size > LARGE_INITIAL_SIZE)

    def _on_read(self, textures):
        self.is_waiting = False
        super()._on_read(textures)

    def _show_icon(self, is_shown):
        super()._show_icon(is_shown and not self.is_waiting)


class ArtistCell(Gtk.Button):
    """In the list, in the place of a CollectionCell: what the page asks one, it asks the other."""

    __gtype_name__ = "DigsikahArtistCell"

    def __init__(self, page, size=SMALL_SIZE, is_small=False, is_like_albums=False):
        """is_like_albums: between rows of albums and songs, that start at the left of their column."""

        self.is_like_albums = is_like_albums
        self.cell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if is_small else Gtk.Orientation.VERTICAL,
                            spacing=12 if is_small else 6 if is_like_albums else 8)
        super().__init__(child=self.cell, valign=Gtk.Align.CENTER if is_small else Gtk.Align.START, hexpand=True)
        self.page = page
        self.item = None
        self.is_small = is_small
        self.cell.cover = ArtistCircle(self._get_circle_size(size))
        # The ring goes around a box: a circle cuts what is out of it
        self.cover_box = PlayingRing(self.cell.cover, *(SMALL_RING if is_small else LARGE_RING),
                                     halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                     margin_top=0 if is_small or is_like_albums else 4)
        self.cell.append(self.cover_box)

        xalign = 0 if is_small or is_like_albums else 0.5
        self.texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        self.cell.labels = [new_label(css_classes=("sd-body",), xalign=xalign),
                            new_label(css_classes=("sd-t2", "sd-small"), xalign=xalign)]

        for label in self.cell.labels:
            # As wide as its column, never more
            label.set_max_width_chars(1)
            label.set_hexpand(True)
            full_text_when_cut(label)
            self.texts.append(label)

        self.cell.append(self.texts)
        add_css_class(self, "flat")
        add_css_class(self, "sd-artist-cell")
        set_css_class(self, "sd-artist-cell-small", is_small)
        self.connect("clicked", lambda *_args: self.open())
        add_context_click(self, lambda pos_x, pos_y: self.page.popup_item_menu(self, self.item, pos_x, pos_y))

    def open(self):
        self.page.open_artist(self, self.item)

    def _get_circle_size(self, size):
        return size if self.is_small or self.is_like_albums else size - RING_ROOM

    def set_size(self, size):
        """size: the width of its column."""
        self.cell.cover.set_size(self._get_circle_size(size))

    def paint_cover(self, snapshot):
        self.cell.snapshot_child(self.cover_box, snapshot)

    def paint_texts(self, snapshot):
        self.cell.snapshot_child(self.texts, snapshot)

    def get_painted_width(self):
        """Of what paint_cover() paints, from the left of the cell."""
        return self.cover_box.get_width() if self.is_small else self.cell.get_width()

    def show_item(self, item, last_line=""):
        """last_line: what is said of them instead of how much you have by them. In a small row, nothing."""

        self.item = item
        last_line = "" if self.is_small else last_line
        counts = get_artist_counts(item)
        self.cell.cover.show_artist(item.name, self.page.pictures)

        is_short = not self.is_small and self.page.cover_size < SHORT_WIDTH

        for label, text in zip(self.cell.labels, (item.name, last_line or get_artist_counts(item, is_short))):
            label.set_label(text)

        set_name(self, ", ".join(filter(None, (item.name, last_line, counts))))
        self.update_playing()

    def point_out(self):
        sdhere.beat(self.cover_box)

    def update_playing(self):
        if self.item is not None:
            is_open = self.page.get_playing_artist() == self.item.sort_name
            set_css_class(self, "sd-playing", is_open)
            self.cover_box.set_playing(self.page.get_playing()[1], is_open)
