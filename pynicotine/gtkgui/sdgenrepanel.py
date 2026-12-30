# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""All the genres of "Your collection" at once, however many there are: in groups, with a cover of yours and how much
there is of each, or by name, or the ones with what you type. The page that opens it says what a click does."""

import math

from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.sdartistcell import ArtistCircle
from pynicotine.gtkgui.sdartistcell import get_picture_key
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdselector import SelectorBar
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.sdcollectionitems import ArtistItem
from pynicotine.sdfind import fold
from pynicotine.sdgenres import BASS
from pynicotine.sdgenres import CHILL
from pynicotine.sdgenres import CLASSICAL
from pynicotine.sdgenres import DANCE
from pynicotine.sdgenres import ELECTRO
from pynicotine.sdgenres import HOUSE
from pynicotine.sdgenres import LATIN
from pynicotine.sdgenres import RAP
from pynicotine.sdgenres import REGGAE
from pynicotine.sdgenres import ROCK
from pynicotine.sdgenres import SOUL
from pynicotine.sdgenres import group_genres
from pynicotine.sdgenres import split_columns
from pynicotine.utils import humanize

FAMILIES, BY_NAME = ORDERS = ("families", "name")
PADDING = 16
COLUMN_GAP = 24
MIN_COLUMN_WIDTH = 216
MAX_COLUMNS = 5
COVER_SIZE = 32
MAX_COVERS = 200
MAX_TRIES = 8           # albums without a cover, before the genre is left with a disc
LINE_HEIGHT = 40
GROUP_HEIGHT = 32 + 20  # its title, and the gap after it
MIN_LIST_HEIGHT = 160
MARGIN = 28             # to the edge of the window: it ends inside of the box of the page


class Genre(NamedTuple):
    """What the panel shows of each one."""

    title: str
    num_items: int
    count: str              # "96 albums"
    items: list
    target: object          # what the page goes to
    is_genre: bool = True   # and not "Other genres" or "No genre"
    is_small: bool = False  # inside of "Other genres": only what you type finds it


def get_family_title(family):

    return {
        RAP: _("Rap and hip-hop"), REGGAE: _("Reggae, dub and ska"), ROCK: _("Rock, punk and metal"),
        DANCE: _("Dance and pop"), ELECTRO: _("Electro and breaks"), BASS: _("Drum & bass and bass"),
        HOUSE: _("House and techno"), CHILL: _("Downtempo and ambient"), SOUL: _("Soul, funk and jazz"),
        LATIN: _("Latin and world"), CLASSICAL: _("Classical and soundtracks")
    }.get(family) or _("More genres")


class GenreLine(Gtk.Button):

    __gtype_name__ = "DigsikahGenreLine"

    def __init__(self, genre, is_current, covers, pictures):

        content = Gtk.Box(spacing=12)
        super().__init__(child=content)
        self.genre = genre
        self.is_shown = False  # its cover: there can be a hundred, and most of them out of sight
        self.covers = covers
        self.pictures = pictures
        self.is_artist = isinstance(genre.items[0], ArtistItem)
        self.cover = ArtistCircle(COVER_SIZE) if self.is_artist else Cover(COVER_SIZE)
        self.cover.set_valign(Gtk.Align.CENTER)

        if self.is_artist:
            self.cover.set_icon_name("sd-person-symbolic")

        content.append(self.cover)
        label = new_label(genre.title, css_classes=("sd-body",))
        label.set_hexpand(True)
        full_text_when_cut(label)
        content.append(label)
        content.append(new_label(humanize(genre.num_items), css_classes=("sd-t2", "sd-small"), ellipsize=False))
        set_name(self, f"{genre.title}, {genre.count}")
        add_css_class(self, "flat")
        add_css_class(self, "sd-genre-line")

        if is_current:
            add_css_class(self, "sd-current")

        self.connect("map", self._on_map)

    def _on_map(self, *_args):

        if self.is_shown:
            return

        self.is_shown = True

        self._show_cover(0)

    def _show_cover(self, index):
        """Of the first of its albums, or of its artists, that has one."""

        item = self.genre.items[index]

        if self.is_artist:
            self._show_picture(item, index)
            return

        def on_read(textures):

            if textures is None and index + 1 < min(len(self.genre.items), MAX_TRIES):
                self._show_cover(index + 1)
                return

            self.cover.show_album(item.key, item, self.covers)

        self.covers.get(item.key, item, on_read)

    def _show_picture(self, artist, index):

        def on_read(textures):

            if textures is not None:
                self.cover.show_artist(artist.name, self.pictures)

            elif index + 1 < min(len(self.genre.items), MAX_TRIES):
                self._show_cover(index + 1)

        # The initial of an artist beside the name of a genre would look like a mistake: until there's one, a person
        self.pictures.get(get_picture_key(artist.name), artist, on_read)


class GenrePanel:

    def __init__(self, pictures, on_chosen, on_menu):
        """pictures: the CoverLoader of the artists. on_chosen(genre). on_menu(line, title, pos_x, pos_y)."""

        self.covers = CoverLoader(max_covers=MAX_COVERS, size=2 * COVER_SIZE)
        self.pictures = pictures
        self.on_chosen = on_chosen
        self.on_menu = on_menu
        self.families = ()  # the ones that go first
        self.popover = None
        self.button = None
        self.entry = None
        self.order_buttons = {}
        self.columns = []
        self.columns_box = None
        self.others_box = None
        self.list_box = None
        self.empty_label = None
        self.scrolled = None
        self.genres = []
        self.lines = {}  # id of its Genre: line
        self.shown_lines = []
        order = config.sections["souldigger"]["collection_genre_list"]
        self.order = order if order in ORDERS else FAMILIES

    def popup(self, parent, button, genres, current, width, gap=-1, families=()):
        """Under parent, as wide as what is there, in pixels. button: it's marked while this is open.
        families: the order of the page. gap: the line under the header of the box is its upper edge, and it's 8 px from
        the button all the same."""

        self.close()
        scale = get_ui_scale()
        inner_width = math.ceil((width - 2) / scale) - 2 * PADDING  # its border doesn't grow
        self.genres = genres
        self.families = families
        self.button = button
        self.lines = {}

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        content.set_size_request(inner_width, -1)
        content.append(self._build_top())
        self.empty_label = new_label(css_classes=("sd-t2", "sd-body"))
        self.empty_label.set_margin_bottom(PADDING)
        content.append(self.empty_label)
        num_columns = (inner_width + COLUMN_GAP) // (MIN_COLUMN_WIDTH + COLUMN_GAP)
        self.columns_box = Gtk.Box(spacing=COLUMN_GAP, homogeneous=True)
        self.columns = []

        for _index in range(max(1, min(num_columns, MAX_COLUMNS))):
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START, hexpand=True)
            self.columns.append(column)
            self.columns_box.append(column)

        # What isn't a genre, under all of them: at the end of a column it would seem one of its group
        self.others_box = Gtk.Box(spacing=COLUMN_GAP, homogeneous=True)
        add_css_class(self.others_box, "sd-genre-others")
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self.list_box, "sd-genre-columns")
        self.list_box.append(self.columns_box)
        self.list_box.append(self.others_box)
        self.scrolled = Gtk.ScrolledWindow(
            child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
            overlay_scrolling=False)  # always in sight, or nobody would know that there are more
        # Up to the edges of the panel: the light of a line, and the scroll bar, are out of the columns
        add_css_class(self.scrolled, "sd-genre-list")
        self.scrolled.get_vadjustment().connect("changed", self._on_height_changed, self.scrolled)
        content.append(self.scrolled)

        self.popover = popover = Gtk.Popover(child=content, has_arrow=False, position=Gtk.PositionType.BOTTOM,
                                             halign=Gtk.Align.CENTER)
        add_css_class(popover, "sd-genre-panel")
        popover.set_parent(parent)
        set_flyout_gap(popover, gap)
        success, bounds = parent.compute_bounds(parent.get_root())

        if success:
            room = parent.get_root().get_height() - bounds.get_y() - bounds.get_height()
            top_height = PADDING + 32 + 16 + MARGIN
            self.scrolled.set_max_content_height(max(
                round(MIN_LIST_HEIGHT * scale), math.floor(room - top_height * scale)))

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key_pressed)
        popover.add_controller(keys)

        for genre in genres:
            line = GenreLine(genre, genre.target is not None and genre.target is current, self.covers, self.pictures)
            line.connect("clicked", self._on_clicked)
            add_context_click(line, lambda pos_x, pos_y, line=line: self.on_menu(line, line.genre.title, pos_x, pos_y))
            self.lines[id(genre)] = line

        self._fill()
        popover.connect("closed", self._on_closed)
        add_css_class(button, "sd-open")
        popover.popup()
        self.entry.grab_focus()
        after_layout(self.scrolled, self._show_current)

    def close(self):
        if self.popover is not None:
            self.popover.popdown()

    def _build_top(self):

        box = Gtk.Box(spacing=12)
        text = _("Filter genres")
        self.entry = Gtk.SearchEntry(placeholder_text=text, search_delay=0)
        add_css_class(self.entry, "sd-panel-search")
        set_name(self.entry, text)
        self.entry.set_size_request(200, -1)
        self.entry.connect("search-changed", lambda *_args: self._fill())
        self.entry.connect("activate", self._on_activate)
        self.entry.connect("stop-search", lambda *_args: self.close())
        box.append(self.entry)
        box.append(Gtk.Box(hexpand=True))
        bar = SelectorBar(valign=Gtk.Align.CENTER)
        add_css_class(bar, "sd-segmented")
        self.order_buttons = {}

        for order, text, name in ((FAMILIES, _("By groups"), None), (BY_NAME, "A–Z", _("Sort by name"))):
            button = Gtk.ToggleButton(label=text, group=self.order_buttons.get(FAMILIES), active=order == self.order)
            self.order_buttons[order] = button

            if name:
                set_name(button, name)

            button.connect("notify::active", self._on_order_toggled, order)
            bar.append(button)

        box.append(bar)
        return box

    def _fill(self):

        query = fold(self.entry.get_text().strip())[0]
        found = [genre for genre in self.genres
                 if (query in fold(genre.title)[0] if query else not genre.is_small)]
        self.shown_lines = []

        for column in self.columns:
            # The lines are put in their new place, with their covers
            for group in list(column):
                for line in list(group):
                    group.remove(line)

                column.remove(group)

        for child in list(self.others_box):
            self.others_box.remove(child)

        genres = [genre for genre in found if genre.is_genre]
        others = [genre for genre in found if not genre.is_genre]
        fill = self._fill_families if self.order == FAMILIES else self._fill_names
        fill(genres)

        for genre in others:
            self.others_box.append(self.lines[id(genre)])
            self.shown_lines.append(self.lines[id(genre)])

        for _index in range(len(self.columns) - len(others) if others else 0):
            self.others_box.append(Gtk.Box())  # each one as wide as a column

        self.columns_box.set_visible(bool(genres))
        self.others_box.set_visible(bool(others))
        set_css_class(self.others_box, "sd-after-genres", bool(genres))

        self.empty_label.set_label(_("No genre with “%s”") % self.entry.get_text().strip())
        self.empty_label.set_visible(not found)
        self.scrolled.set_visible(bool(found))
        self.scrolled.get_vadjustment().set_value(0)

    def _add_group(self, column, genres, title=None):

        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(group, "sd-genre-group")

        if title:
            header = Gtk.Box(spacing=8)
            add_css_class(header, "sd-genre-title")
            label = new_label(title, css_classes=("sd-body-strong",))
            label.set_hexpand(True)
            full_text_when_cut(label)
            header.append(label)
            header.append(new_label(humanize(sum(genre.num_items for genre in genres)),
                                    css_classes=("sd-t2", "sd-small"), ellipsize=False))
            group.append(header)

        for genre in genres:
            group.append(self.lines[id(genre)])
            self.shown_lines.append(self.lines[id(genre)])

        self.columns[column].append(group)

    def _fill_families(self, found):

        by_title = {genre.title: genre for genre in found}
        groups = [(get_family_title(family), [by_title[title] for title in titles])
                  for family, titles in group_genres(
                      {title: genre.num_items for title, genre in by_title.items()}, self.families)]
        columns = split_columns([GROUP_HEIGHT + LINE_HEIGHT * len(genres) for _title, genres in groups],
                                len(self.columns))

        for column, (title, genres) in zip(columns, groups):
            self._add_group(column, genres, title)

    def _fill_names(self, found):

        found = sorted(found, key=lambda genre: fold(genre.title)[0])
        num_lines = max(1, math.ceil(len(found) / len(self.columns)))

        for column in range(math.ceil(len(found) / num_lines)):
            self._add_group(column, found[column * num_lines:(column + 1) * num_lines])

    @staticmethod
    def _on_height_changed(adjustment, scrolled):
        """The scroll bar takes its place from the margin: the columns stay where they are."""
        set_css_class(scrolled, "sd-scrolls", adjustment.get_upper() > adjustment.get_page_size())

    def _show_current(self):
        """Where you are, also when it's further down."""

        line = next((line for line in self.shown_lines if line.has_css_class("sd-current")), None)

        if line is None or self.popover is None:
            return

        success, bounds = line.compute_bounds(self.list_box)
        adjustment = self.scrolled.get_vadjustment()

        if success and bounds.get_y() + bounds.get_height() > adjustment.get_page_size():
            adjustment.set_value(bounds.get_y() - (adjustment.get_page_size() - bounds.get_height()) / 2)

    def _on_key_pressed(self, _controller, keyval, _keycode, state):
        """From the field to the first genre, and back from the first ones of the columns."""

        focus = self.popover.get_root().get_focus() if self.popover is not None else None

        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False

        if keyval == Gdk.KEY_Down and self.shown_lines and focus is not None and focus.is_ancestor(self.entry):
            self.shown_lines[0].grab_focus()
            return True

        if isinstance(focus, GenreLine) and keyval == Gdk.KEY_Up:
            index = self.shown_lines.index(focus)

            group = focus.get_parent()

            if group is not self.others_box and (not index or group.get_parent() is not (
                    self.shown_lines[index - 1].get_parent().get_parent())):
                self.entry.grab_focus()
                return True

        return False

    def _on_order_toggled(self, button, _pspec, order):

        if not button.get_active() or order == self.order:
            return

        self.order = config.sections["souldigger"]["collection_genre_list"] = order
        config.write_configuration()
        self._fill()

    def _on_activate(self, *_args):

        self._fill()  # with the last letters, that the field hasn't told yet

        if self.entry.get_text().strip() and self.shown_lines:
            self._on_clicked(self.shown_lines[0])

    def _on_clicked(self, line):
        self.close()
        self.on_chosen(line.genre)

    def _on_closed(self, popover):

        self.button.remove_css_class("sd-open")

        if self.popover is popover:
            self.popover = None

        GLib.idle_add(popover.unparent)
