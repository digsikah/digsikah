# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The card of a person, the same wherever someone's profile is shown (beside a chat, at full width, in a room, in
Discover and in Banned users): who they are in a column as wide as in your own profile, a line, and beside it their
music. In a narrow card, one over the other."""

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import add_header_reference
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale


HEADER_HEIGHT = 48  # px at 100 %
LINE_MARGIN = 12


def allocate_column_line(line, pos_x, height, is_whole=False):
    """The line between two columns with a header starts under the line of both and ends before the edge of the card, so
    they never cross. is_whole: the column on the left has no header, so the line goes from edge to edge and the one of
    the header on the right starts from it, without a cross."""

    scale = get_ui_scale()
    margin = 0 if is_whole else round(LINE_MARGIN * scale)
    pos_y = 0 if is_whole else round(HEADER_HEIGHT * scale) + margin
    line.measure(Gtk.Orientation.HORIZONTAL, -1)  # GTK warns about a size given without asking
    line.allocate(1, max(1, height - pos_y - margin), -1,
                  Gsk.Transform().translate(Graphene.Point().init(pos_x, pos_y)))


class PersonColumns(Gtk.Widget):
    """person and main side by side with a line between them or, narrower than STACKED_WIDTH, person over main.

    stacked_width: another limit, in effective px, for a main that needs more room.
    is_whole: when stacked, person takes all the height it needs, because the page that holds this scrolls. Without it,
    main keeps its minimum height and person gets the rest.
    on_stacked(is_stacked) runs when it changes, after the widget has its place."""

    __gtype_name__ = "DigsikahPersonColumns"

    PERSON_WIDTH = 320    # as the card of your own profile
    STACKED_WIDTH = 700   # px at 100 %

    def __init__(self, person, main, is_whole=True, on_stacked=None, stacked_width=STACKED_WIDTH):

        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.person = person
        self.main = main
        self.is_whole = is_whole
        self.stacked_width = stacked_width
        self.on_stacked = on_stacked
        self.is_stacked = None
        self.line = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)

        for child in (person, self.line, main):
            child.set_parent(self)

    def show_person(self, is_visible):

        self.person.set_visible(is_visible)
        self.line.set_visible(is_visible)

    def show_main(self, is_visible):
        """When stacked, person can have the whole card."""

        self.main.set_visible(is_visible)
        self.line.set_visible(is_visible and self.person.get_visible())

    def _get_person_width(self):
        return max(round(self.PERSON_WIDTH * get_ui_scale()), self._measure(self.person, True)[0])

    @staticmethod
    def _measure(child, is_width, for_size=-1):
        orientation = Gtk.Orientation.HORIZONTAL if is_width else Gtk.Orientation.VERTICAL
        return child.measure(orientation, for_size)[:2] if child.get_visible() else (0, 0)

    def _is_narrow(self, width):

        return (width < round(self.stacked_width * get_ui_scale())
                or width - self._get_person_width() - 1 < self._measure(self.main, True)[0])

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            main_min, main_natural = self._measure(self.main, True)
            minimum = max(self._measure(self.person, True)[0], main_min)
            return minimum, max(minimum, self._get_person_width() + 1 + main_natural), -1, -1

        if for_size < 0 or not self._is_narrow(for_size):
            person_width = self._get_person_width()
            main_width = max(-1, for_size - person_width - 1) if for_size >= 0 else -1
            person_min, person_natural = self._measure(self.person, False, person_width)
            main_min, main_natural = self._measure(self.main, False, main_width)
            minimum = max(person_min, main_min)
            return minimum, max(minimum, person_natural, main_natural), -1, -1

        person_min, person_natural = self._measure(self.person, False, for_size)
        main_min, main_natural = self._measure(self.main, False, for_size)
        return ((person_natural if self.is_whole else person_min) + 1 + main_min,
                person_natural + 1 + main_natural, -1, -1)

    @staticmethod
    def _allocate(child, pos_x, pos_y, width, height):

        if child.get_visible():
            child.measure(Gtk.Orientation.HORIZONTAL, -1)  # GTK warns about a size given without asking
            child.allocate(width, height, -1, Gsk.Transform().translate(Graphene.Point().init(pos_x, pos_y)))

    def do_size_allocate(self, width, height, _baseline):

        is_stacked = self._is_narrow(width)

        if is_stacked != self.is_stacked:
            self.is_stacked = is_stacked

            if self.on_stacked is not None:
                # What it holds can't change while it's being given its place
                after_layout(self, self._on_stacked)

        if not self.person.get_visible():
            self._allocate(self.main, 0, 0, width, height)

        elif is_stacked:
            main_min = self._measure(self.main, False, width)[0]
            person_min, person_natural = self._measure(self.person, False, width)
            person_height = max(person_min, min(person_natural, height - main_min - 1))
            self._allocate(self.person, 0, 0, width, person_height)
            self._allocate(self.line, 0, person_height, width, 1)
            self._allocate(self.main, 0, person_height + 1, width, max(main_min, height - person_height - 1))
        else:
            person_width = self._get_person_width()
            self._allocate(self.person, 0, 0, person_width, height)

            if self.line.get_visible():
                allocate_column_line(self.line, person_width, height, is_whole=True)

            self._allocate(self.main, person_width + 1, 0, width - person_width - 1, height)

    def _on_stacked(self):

        if self.on_stacked is not None:
            self.on_stacked(self.is_stacked)

        return False

    def do_dispose(self):

        self.on_stacked = None

        for child in (self.person, self.line, self.main):
            if child is not None:
                child.unparent()

        self.person = self.line = self.main = None


class AlbumColumns(Gtk.Widget):
    """albums and the songs of the one you pick, side by side with a line between them. The songs take what they need
    and the albums, that are many more, the rest. Narrower than BOTH_WIDTH they take turns: the albums and, once you
    open one, its songs. The songs never set how narrow the window can be. on_change() runs, after the widget has its
    place, when what shows changes."""

    __gtype_name__ = "DigsikahAlbumColumns"

    BOTH_WIDTH = 800         # px at 100 %
    SONGS_MAX_WIDTH = 560    # px at 100 %: a long title and its numbers
    SONGS_SHARE = 0.47

    def __init__(self, albums, songs, on_change=None):

        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.albums = albums
        self.songs = songs
        self.on_change = on_change
        self.shows_both = False
        self.shows_only_songs = False
        self.has_songs = True
        self._is_open = False
        self.line = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)

        for child in (albums, self.line, songs):
            child.set_parent(self)

        for child in (self.line, songs):
            child.set_child_visible(False)

    def set_has_songs(self, has_songs):

        if has_songs != self.has_songs:
            self.has_songs = has_songs
            self.queue_allocate()

    def open_songs(self, is_open=True):
        """Where both don't fit, the songs or the albums."""

        is_open = is_open and not self.shows_both

        if is_open != self._is_open:
            self._is_open = is_open
            self.queue_allocate()

    def _on_change(self):

        if self.on_change is not None:
            self.on_change()

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, _for_size):

        minimum, natural = self.albums.measure(orientation, -1)[:2]

        if orientation == Gtk.Orientation.VERTICAL:
            songs_minimum, songs_natural = self.songs.measure(orientation, -1)[:2]
            return max(minimum, songs_minimum), max(natural, songs_natural), -1, -1

        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        scale = get_ui_scale()
        songs_width = max(min(round(width * self.SONGS_SHARE), round(self.SONGS_MAX_WIDTH * scale)),
                          self.songs.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
        albums_width = width - songs_width - 1
        shown = (self.shows_both, self.shows_only_songs)
        self.shows_both = (self.has_songs and width >= round(self.BOTH_WIDTH * scale)
                           and albums_width >= self.albums.measure(Gtk.Orientation.HORIZONTAL, -1)[0])

        if self.shows_both:
            self._is_open = False

        self.shows_only_songs = self.has_songs and self._is_open

        if shown != (self.shows_both, self.shows_only_songs):
            # What it holds can't change while it's being given its place
            after_layout(self, self._on_change)

        self.albums.set_child_visible(not self.shows_only_songs)
        self.songs.set_child_visible(self.shows_both or self.shows_only_songs)
        self.line.set_child_visible(self.shows_both)

        if not self.shows_both:
            child = self.songs if self.shows_only_songs else self.albums
            child.measure(Gtk.Orientation.HORIZONTAL, -1)
            child.allocate(width, height, -1, None)
            return

        # Under the line too, so that the one of both headers isn't broken there
        self.albums.allocate(albums_width + 1, height, -1, None)
        allocate_column_line(self.line, albums_width, height)
        self.songs.measure(Gtk.Orientation.HORIZONTAL, -1)  # GTK warns about a size given without asking
        self.songs.allocate(songs_width, height, -1,
                            Gsk.Transform().translate(Graphene.Point().init(albums_width + 1, 0)))

    def do_dispose(self):

        for child in (self.albums, self.line, self.songs):
            if child is not None:
                child.unparent()

        self.albums = self.line = self.songs = self.on_change = None


def corner_button(icon_name, tooltip, callback, is_start=False):
    """A button in a top corner of the person's column, in the 48 px of the headers beside it: ← or, as a menu button
    (callback None), ···."""

    button = Gtk.MenuButton() if callback is None else Gtk.Button()
    button.set_icon_name(icon_name)
    button.set_tooltip_text(tooltip)
    button.set_valign(Gtk.Align.START)
    button.set_halign(Gtk.Align.START if is_start else Gtk.Align.END)
    button.set_margin_top(8)
    button.set_margin_start(8)
    button.set_margin_end(8)
    button.update_property([Gtk.AccessibleProperty.LABEL], [tooltip])
    add_css_class(button, "sd-icon-button")

    if is_start:
        add_css_class(button, "sd-back-arrow")  # the arrow narrows while pressed

    if callback is not None:
        add_css_class(button, "flat")
        button.connect("clicked", callback)

    return button


def with_header_reference(widget):
    """Who they are has no header of its own: this holds the 48 px that the line of the box on the left follows, while
    no other header sets it. Returns (the widget to show, the reference to show or hide)."""

    reference = Gtk.Box(valign=Gtk.Align.START, halign=Gtk.Align.START, can_target=False)
    add_css_class(reference, "sd-person-header-reference")
    add_header_reference(reference)
    overlay = Gtk.Overlay(child=widget, hexpand=True, vexpand=True)
    overlay.add_overlay(reference)
    return overlay, reference


def music_header(title):
    """The 48 px header of each part of their music, as those of the boxes of your profile. Returns (header, title)."""

    from pynicotine.gtkgui.sdcommon import new_label  # pylint: disable=import-outside-toplevel

    header = Gtk.Box(spacing=8)
    add_css_class(header, "sd-dash-header")
    add_css_class(header, "sd-plain-header")  # the person's, over it, is the one with a tone
    label = new_label(title, css_classes=("sd-box-title",), hexpand=True)
    header.append(label)
    return header, label
