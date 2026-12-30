# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Statistics: a board of cards about what others download from you, or what you download. All of it can be clicked,
and then the whole page shows only that: an artist, a day, a country… A right click opens the menu of the thing."""

import os

from collections import Counter
from datetime import date
from functools import partial
from time import monotonic
from typing import NamedTuple

from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import with_shortcut
from pynicotine.gtkgui.sdopen import open_files
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatsdata import format_day
from pynicotine.gtkgui.sdstatsdata import format_days
from pynicotine.gtkgui.sdstatsdata import format_decade
from pynicotine.gtkgui.sdstatsdata import format_files
from pynicotine.gtkgui.sdstatsdata import format_format
from pynicotine.gtkgui.sdstatsdata import format_hours
from pynicotine.gtkgui.sdstatsdata import format_long_day
from pynicotine.gtkgui.sdstatsdata import format_users
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatsdata import get_user_country
from pynicotine.gtkgui.widgets import sdworldmap
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdavatar import get_colour_index
from pynicotine.gtkgui.widgets.sdavatar import get_initial
from pynicotine.gtkgui.widgets.sdboard import GAP
from pynicotine.gtkgui.widgets.sdboard import HEADER_HEIGHT
from pynicotine.gtkgui.widgets.sdboard import LIST_HEIGHT
from pynicotine.gtkgui.widgets.sdboard import Board
from pynicotine.gtkgui.widgets.sdboard import BoardCard
from pynicotine.gtkgui.widgets.sdboard import CardShape
from pynicotine.gtkgui.widgets.sdboard import keep_page_scrolling
from pynicotine.gtkgui.widgets.sdcharts import FadingScroll
from pynicotine.gtkgui.widgets.sdcharts import Glide
from pynicotine.gtkgui.widgets.sdcharts import Meter
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import card_text
from pynicotine.gtkgui.widgets.sdclamp import pane_text
from pynicotine.gtkgui.widgets.sdfade import fade_in
from pynicotine.gtkgui.widgets.sdfade import skip_fade
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdteachingtip import TeachingTip
from pynicotine.gtkgui.widgets.sdteachingtip import was_seen
from pynicotine.gtkgui.widgets.sdworldmap import WorldMap
from pynicotine.gtkgui.widgets.sdworldmap import get_level_ranges
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_css_class
from pynicotine.sddates import format_days_ago
from pynicotine.sddates import format_weekly_moment
from pynicotine.sdcollectionitems import VARIOUS
from pynicotine.sdstats import WORLD_COUNTRIES
from pynicotine.sdstats import count_by
from pynicotine.sdstats import count_refused
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import get_total
from pynicotine.utils import encode_path
from pynicotine.utils import human_size
from pynicotine.utils import humanize


def show_from_start(view, model, adjustment, num_items):
    """Other items in a list, from the first one. Left alone, a list that was scrolled keeps its place among the new
    items, counted from the end of the old ones: it could open at the last ones."""

    # From the top before it's emptied, or a grid keeps how far it was into its first row
    adjustment.set_value(0)
    model.splice(0, model.get_n_items(), [])
    model.splice(0, 0, [str(index) for index in range(num_items)])

    if num_items and hasattr(view, "scroll_to"):
        view.scroll_to(0, Gtk.ListScrollFlags.NONE, None)


class Row(NamedTuple):
    key: object
    name: str
    fraction: float
    value: str
    tooltip: str = ""
    username: "str | None" = None   # with their picture and the menu of a user
    country: "str | None" = None    # a flag: after the name of a user, or before the name of the country
    detail: str = ""                # in grey, beside the name
    can_cut_detail: bool = False
    second_line: str = ""           # under the name, instead of the bar
    is_inert: bool = False          # it only says something: there's nothing to filter by
    artist: "str | None" = None     # with their picture, in a list that has where to read them from


class RowCell(Gtk.Box):
    """A row of a list, the same in Statistics and in your profile: name, thin bar and value, with the picture of a
    user or the flag of a country."""

    __gtype_name__ = "SdStatsRow"

    def __init__(self, is_tall=False, pictures=None):
        """pictures: the CoverLoader of the artists, if the row is about one."""

        super().__init__(spacing=12)
        add_css_class(self, "sd-stats-row")
        self.is_tall = is_tall
        self.pictures = pictures
        self.circle = None

        if pictures is not None:
            # It uses the pieces of this page
            from pynicotine.gtkgui.sdartistcell import ArtistCircle  # pylint: disable=import-outside-toplevel
            self.circle = ArtistCircle(32)
            self.append(self.circle)
        self.row = None

        self.avatar = PersonAvatar("", size="small")
        self.append(self.avatar.widget)
        self.leading_flag = Gtk.Image(valign=Gtk.Align.CENTER)
        add_css_class(self.leading_flag, "sd-stats-flag")
        self.append(self.leading_flag)

        self.middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        name_box = Gtk.Box(spacing=8)
        add_css_class(name_box, "sd-stats-name")
        self.name_label = new_label()
        name_box.append(self.name_label)
        self.detail_label = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
        name_box.append(self.detail_label)
        self.flag = Gtk.Image(valign=Gtk.Align.CENTER)
        add_css_class(self.flag, "sd-stats-flag")
        name_box.append(self.flag)
        self.name_label.sd_username = None
        # Over the bar and not after it: all the bars end at the edge of the texts
        self.value_label = new_label(xalign=1, css_classes=("sd-t2",), ellipsize=False, hexpand=True)
        name_box.append(self.value_label)
        self.middle.append(name_box)
        self.meter = Meter()
        self.middle.append(self.meter)
        self.second_label = new_label(css_classes=("sd-t2", "sd-small"))
        self.middle.append(self.second_label)
        self.append(self.middle)

        # The last line of a list: what isn't in it
        self.note_label = new_label(css_classes=("sd-t2", "sd-small"), hexpand=True)
        # As far from the row over it with one line as with two, in cards side by side
        self.note_label.set_valign(Gtk.Align.START)
        self.note_label.set_margin_top(8 if is_tall else 4)
        self.append(self.note_label)

    def show_note(self, text):

        self.row = None

        for widget in filter(None, (self.circle, self.avatar.widget, self.leading_flag, self.middle)):
            widget.set_visible(False)

        self.note_label.set_visible(True)
        self.note_label.set_label(text)
        self.set_tooltip_text(None)
        self.name_label.sd_username = None

        for css_class in ("sd-on", "sd-dim"):
            remove_css_class(self, css_class)

    def show_row(self, row, start=None):
        """start: the fraction its bar comes from, or None to paint it at once."""

        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

        self.row = row
        is_user = row.username is not None
        self.note_label.set_visible(False)
        self.middle.set_visible(True)
        self.name_label.set_label(row.name)
        self.value_label.set_label(row.value)
        self.detail_label.set_label(row.detail)
        self.detail_label.set_visible(bool(row.detail))
        # The name of an artist may be long; how many users never is
        self.detail_label.set_ellipsize(Pango.EllipsizeMode.END if row.can_cut_detail else Pango.EllipsizeMode.NONE)
        self.second_label.set_label(row.second_line)
        self.second_label.set_visible(bool(row.second_line))
        set_css_class(self, "sd-stats-row-tall", self.is_tall or bool(row.second_line))
        self.middle.set_spacing(0 if row.second_line else 4)
        # Without either, only the name: an empty bar would say it's nothing
        self.meter.set_visible(not row.second_line and row.fraction > 0)
        self.meter.set_fraction(row.fraction, start=row.fraction if start is None else start)
        self.set_tooltip_text(row.tooltip or None)

        if self.circle is not None:
            self.circle.set_visible(row.artist is not None)

            if row.artist is not None:
                self.circle.show_artist(row.artist, self.pictures)

        self.avatar.widget.set_visible(is_user)
        self.leading_flag.set_visible(not is_user and row.country is not None)
        # Centred with the ink of the name and the bar, not with their boxes, which leave room over the capitals
        self.leading_flag.set_margin_top(6 if self.meter.get_visible() else 0)
        self.flag.set_visible(is_user and row.country is not None)
        self.name_label.sd_username = row.username
        update_banned_name(self.name_label, row.username)

        if is_user:
            self.avatar.set_username(row.username)
            self.avatar.refresh_ban()

        if row.country is not None:
            flag = self.flag if is_user else self.leading_flag
            flag.set_from_icon_name(get_flag_icon_name(row.country))

    def set_state(self, is_selected, is_dimmed):
        set_css_class(self, "sd-on", is_selected)
        set_css_class(self, "sd-dim", is_dimmed)


class RowList(Gtk.Stack):
    """The list of a card: every row there is, scrolling inside the card. In a wide card, in two columns or three, so
    that the values aren't far from their names."""

    __gtype_name__ = "SdStatsList"

    COLUMN_WIDTH = 400
    ROW_HEIGHT = 40
    TALL_ROW_HEIGHT = 48
    MARGIN = 20  # over the first row and under the last one

    def __init__(self, on_click, on_menu, is_tall=False, on_hover=None, ban_marks=None, pictures=None):
        """on_click(key); on_menu(widget, row, pos_x, pos_y) → whether there is a menu; on_hover(row or None);
        pictures: the CoverLoader of a list of artists."""

        super().__init__(vexpand=True, hexpand=True)
        self.on_click = on_click
        self.on_menu = on_menu
        self.on_hover = on_hover
        self.is_tall = is_tall
        self.ban_marks = ban_marks
        self.pictures = pictures
        self.rows = []
        self.note = ""
        self.selected = None
        self._fractions = {}
        self._place_before = None  # where it was scrolled before a row was chosen
        self._cells = set()

        self.model = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._on_setup)
        factory.connect("bind", self._on_bind)
        factory.connect("unbind", self._on_unbind)
        self.view = Gtk.GridView(model=Gtk.NoSelection(model=self.model), factory=factory, single_click_activate=True,
                                 max_columns=1)
        add_css_class(self.view, "sd-stats-list")
        self.view.connect("activate", self._on_activate)
        self.scrolled = FadingScroll(child=self.view, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        add_css_class(self.scrolled, "sd-stats-scroll")
        self.add_named(self.scrolled, "list")

        self.text_label = new_label(css_classes=("sd-t2",), wrap=True)
        self.text_label.set_valign(Gtk.Align.START)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=16, margin_end=16, margin_top=12)
        text_box.append(pane_text(self.text_label))
        self.add_named(text_box, "text")
        self.add_named(create_reading_notice(), "reading")

    def set_card_size(self, width, _height):

        num_columns = max(1, round(width / get_ui_scale() / self.COLUMN_WIDTH))

        if num_columns != self.view.get_max_columns():
            self.view.set_max_columns(num_columns)
            self.view.set_min_columns(num_columns)

    def get_rows_height(self):
        """What all of it takes in one column, in effective px."""

        note_height = max(self.ROW_HEIGHT, 12 + 16 * len(self.note.split("\n"))) if self.note else 0
        return self.MARGIN + len(self.rows) * (self.TALL_ROW_HEIGHT if self.is_tall else self.ROW_HEIGHT) + note_height

    def show_text(self, text):

        self.rows = []
        self.model.splice(0, self.model.get_n_items(), [])
        self.text_label.set_label(text)
        self.set_visible_child_name("text")

    def show_reading(self):

        self.rows = []
        self.model.splice(0, self.model.get_n_items(), [])
        self.set_visible_child_name("reading")

    def set_rows(self, rows, selected=None, note=""):

        is_same = [row.key for row in rows] == [row.key for row in self.rows] and bool(note) == bool(self.note)
        self.rows = rows
        self.note = note
        self.selected = selected
        self.set_visible_child_name("list")

        if is_same:
            # The list stays where it was scrolled
            for cell, list_item in self._cells:
                self._show_item(cell, list_item)
        else:
            show_from_start(self.view, self.model, self.scrolled.get_vadjustment(), len(rows) + bool(note))

        self._fractions = {row.key: row.fraction for row in rows}

        if not is_same or selected is None:
            place, self._place_before = self._place_before if is_same else None, None

            if place is not None:
                # Where it was before it went to the chosen row
                self.scrolled.get_vadjustment().set_value(place)

        elif self._place_before is None:
            self._place_before = self.scrolled.get_vadjustment().get_value()

        if selected is not None:
            idle_add(self._show_selected)

    def _show_selected(self):

        position = next((index for index, row in enumerate(self.rows) if row.key == self.selected), None)

        if position is not None and hasattr(self.view, "scroll_to"):
            self.view.scroll_to(position, Gtk.ListScrollFlags.NONE, None)
            # Only once it has a place there: on the next frame
            ticks = iter((GLib.SOURCE_CONTINUE,))
            self.view.add_tick_callback(lambda *_args: next(ticks, None) or self._keep_selected_clear())

        return GLib.SOURCE_REMOVE

    def _keep_selected_clear(self):
        """The chosen row, away from the last one, that fades, and from the edges."""

        cell = next((cell for cell, _item in self._cells
                     if cell.row is not None and cell.row.key == self.selected), None)

        if cell is None or cell.get_parent() is None:
            return GLib.SOURCE_REMOVE

        is_valid, bounds = cell.get_parent().compute_bounds(self.scrolled)

        if not is_valid:
            return GLib.SOURCE_REMOVE

        adjustment = self.scrolled.get_vadjustment()
        room = self.scrolled.HEIGHT * get_ui_scale()
        top = bounds.get_y()
        too_low = top + bounds.get_height() - (self.scrolled.get_height() - room)

        # The adjustment stops at the first and the last rows, that need no room
        if too_low > 0:
            adjustment.set_value(adjustment.get_value() + too_low)
        elif top < room:
            adjustment.set_value(adjustment.get_value() + top - room)

        return GLib.SOURCE_REMOVE

    def _show_cell(self, cell, position):

        if position >= len(self.rows):
            cell.show_note(self.note)
            cell.set_state(False, self.selected is not None)
            return

        row = self.rows[position]
        cell.show_row(row, start=self._fractions.get(row.key, 0) if self._fractions else 0)
        cell.set_state(row.key == self.selected, self.selected is not None and row.key != self.selected)

    def _on_setup(self, _factory, list_item):

        cell = RowCell(self.is_tall, self.pictures)
        list_item.set_child(cell)
        add_context_click(cell, lambda pos_x, pos_y: cell.row is not None and self.on_menu(
            cell, cell.row, pos_x, pos_y))

        if self.ban_marks is not None:
            self.ban_marks.append(cell.name_label)

        if self.on_hover is not None:
            motion = Gtk.EventControllerMotion()
            motion.connect("enter", lambda *_args: self.on_hover(cell.row))
            motion.connect("leave", lambda *_args: self.on_hover(None))
            cell.add_controller(motion)

    def _on_bind(self, _factory, list_item):

        cell = list_item.get_child()
        self._cells.add((cell, list_item))
        self._show_item(cell, list_item)

    def _show_item(self, cell, list_item):

        position = list_item.get_position()
        is_active = position < len(self.rows) and not self.rows[position].is_inert
        list_item.set_activatable(is_active)
        list_item.set_focusable(is_active)

        if position < len(self.rows):
            list_item.set_accessible_label(f"{self.rows[position].name}, {self.rows[position].value}")

        self._show_cell(cell, position)

    def _on_unbind(self, _factory, list_item):
        self._cells.discard((list_item.get_child(), list_item))

    def _on_activate(self, _view, position):

        if position < len(self.rows):
            self.on_click(self.rows[position].key)


def create_reading_notice(num_bars=4):
    """"Reading the tags of the files…" over some grey bars, where a list will be."""

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=16, margin_end=16, margin_top=12)
    box.append(new_label(_("Reading the tags of the files…"), css_classes=("sd-t2",)))

    for index, width in enumerate((184, 156, 128, 116)[:num_bars]):
        grey_bar = Gtk.Box(halign=Gtk.Align.START, width_request=width)
        add_css_class(grey_bar, "sd-skeleton-bar")
        holder = Gtk.Box()
        add_css_class(holder, f"sd-skeleton-d{index}")
        holder.append(grey_bar)
        box.append(holder)

    return box


class CoverPicture(Gtk.Widget):
    """An image that covers all its space, cut at the sides if the shape isn't the same."""

    __gtype_name__ = "SdStatsCoverPicture"

    def __init__(self, texture):
        super().__init__(can_target=False, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.texture = texture

    def do_measure(self, _orientation, _for_size):
        return 0, 0, -1, -1

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        width = self.get_width()
        height = self.get_height()
        scale = max(width / self.texture.get_width(), height / self.texture.get_height())
        image_width = self.texture.get_width() * scale
        image_height = self.texture.get_height() * scale
        snapshot.append_scaled_texture(
            self.texture, Gsk.ScalingFilter.TRILINEAR,
            Graphene.Rect().init((width - image_width) / 2, (height - image_height) / 2, image_width, image_height))


SMALLEST_ICON_SIZE = 32   # that of the style, in the covers up to 128
LARGE_ICONS = {           # the same drawings with a finer line, that isn't thick when they grow
    "sd-fl-album-symbolic": "sd-cover-album-symbolic",
    "sd-music-note-symbolic": "sd-cover-song-symbolic"
}


class Cover(Gtk.Widget):
    """The cover of an album, square, or a grey tile with a disc when it has none."""

    __gtype_name__ = "SdStatsCover"

    def __init__(self, size=0):
        """size 0: as large as it's given."""

        super().__init__(overflow=Gtk.Overflow.HIDDEN, can_target=False,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.size = size
        self.can_shrink = False  # in columns of the same width, that must not keep the window from getting narrower
        self.key = None
        self.picture = None
        self.icon = None  # what shows without a cover: a disc, or an initial
        self._icon_name = "sd-fl-album-symbolic"
        self._initial = ""
        add_css_class(self, "sd-stats-cover")

        self.icon = self._create_disc()
        self.icon.set_parent(self)
        self._update_icon()

    @staticmethod
    def get_fade_key(key):
        return "statistics", key

    def set_initial(self, name):
        """Without a cover, the initial of this name on its colour, as the people with no photo: in a row of songs, many
        discs in a row would all look the same. Empty, the disc."""

        if name == self._initial:
            return

        self._initial = name
        is_visible = self.icon.get_visible()
        self.icon.unparent()

        if name:
            self.icon = Gtk.Label(label=get_initial(name), visible=is_visible)
            add_css_class(self.icon, "sd-cover-initial")
            add_css_class(self.icon, f"sd-person-colour-{get_colour_index(name)}")
        else:
            self.icon = self._create_disc()
            self.icon.set_visible(is_visible)

        self.icon.set_parent(self)
        self._update_icon()

    def set_icon_name(self, icon_name):
        """The disc of an album, or what it is instead."""

        self._icon_name = icon_name
        self._update_icon()

    def _update_icon(self):
        """In a large cover, a quarter of its width: at the size of the others it's lost in the middle."""

        if isinstance(self.icon, Gtk.Image):
            size = self.size // 16 * 4
            is_large = size > SMALLEST_ICON_SIZE
            self.icon.set_from_icon_name(LARGE_ICONS.get(self._icon_name, self._icon_name) if is_large
                                         else self._icon_name)
            self.icon.set_pixel_size(round(size * get_ui_scale()) if is_large else -1)

    @staticmethod
    def _create_disc():
        return Gtk.Image(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)

    def show_album(self, key, album, loader):

        if key == self.key:
            return

        self.key = key
        self._set_texture(None)

        def on_read(textures):
            if self.key == key:
                self._on_read(textures)

        loader.get(key, album, on_read)

    def _on_read(self, textures):
        self._set_texture(textures[0] if textures else None)

    def show_texture(self, key, texture, is_new=False):
        """The cover of this album, that is already on the screen in another place, or else is_new."""

        self.key = key

        if not is_new:
            skip_fade(self.get_fade_key(key))

        self._set_texture(texture)

    def clear(self):
        self.key = None
        self._set_texture(None)

    def set_size(self, size):

        if size != self.size:
            self.size = size
            self._update_icon()
            self.queue_resize()

    def _set_texture(self, texture):

        if self.picture is not None:
            self.picture.unparent()
            self.picture = None

        if texture is None:
            self._show_icon(True)
            return

        self.picture = picture = CoverPicture(texture)
        picture.set_parent(self)

        def on_whole():
            if self.picture is picture:
                self._show_icon(False)

        # The grey tile stays under it until it's whole
        self._show_icon(fade_in(picture, self.get_fade_key(self.key), on_whole))

    def _show_icon(self, is_shown):

        if self.icon is not None:
            self.icon.set_visible(is_shown)

    def do_measure(self, orientation, _for_size):

        if self.icon is not None:
            self.icon.measure(Gtk.Orientation.HORIZONTAL, -1)

        size = round(self.size * get_ui_scale())
        return 0 if self.can_shrink and orientation == Gtk.Orientation.HORIZONTAL else size, size, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        if self.icon is not None and self.icon.get_visible():
            self.icon.measure(Gtk.Orientation.HORIZONTAL, -1)
            self.icon.measure(Gtk.Orientation.VERTICAL, -1)

            if isinstance(self.icon, Gtk.Image):
                self.icon.allocate(width, height, -1, None)
            else:
                # Its colour goes past the edges, that cut it: on Windows its last line was missing, and the circle was
                # flat
                self.icon.allocate(width + 2, height + 2, -1, Gsk.Transform().translate(Graphene.Point().init(-1, -1)))

        if self.picture is not None:
            self.picture.measure(Gtk.Orientation.HORIZONTAL, -1)
            self.picture.allocate(width, height, -1, None)

    def do_dispose(self):

        if self.picture is not None:
            self.picture.unparent()
            self.picture = None

        if self.icon is not None:
            self.icon.unparent()
            self.icon = None


class LooseSong(NamedTuple):
    """A song you downloaded on its own, with what it takes to find its cover."""

    title: str
    artist: str
    folder_paths: tuple
    file_path: str

    @property
    def cover_kind(self):
        return "song"


class AlbumItem(NamedTuple):
    key: tuple
    album: object
    title: str
    artist: str
    value: str
    tooltip: str
    is_outside: bool = False  # not in what the page is filtered by: after the others, paler
    initial: str = ""  # the name whose initial it shows without a cover; empty, a disc


class AlbumCell(Gtk.Box):

    __gtype_name__ = "SdStatsAlbum"

    def __init__(self, size):

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self, "sd-stats-album")
        self.item = None
        self.cover = Cover(size)
        self.cover.set_margin_bottom(6)
        self.append(self.cover)
        self.labels = [new_label(css_classes=("sd-body",)), new_label(css_classes=("sd-t2", "sd-small")),
                       new_label(css_classes=("sd-t2", "sd-small"))]

        for label in self.labels:
            # As wide as the cover, never more
            label.set_max_width_chars(1)
            label.set_hexpand(True)
            self.append(label)

    def show_item(self, item, loader, is_selected, is_dimmed):

        self.item = item

        self.cover.set_initial(item.initial)
        self.cover.show_album(item.key, item.album, loader)

        for label, text in zip(self.labels, (item.title, item.artist, item.value)):
            label.set_label(text)

        self.set_tooltip_text(item.tooltip)
        set_css_class(self, "sd-on", is_selected)
        set_css_class(self, "sd-dim", is_dimmed)


class AlbumShelf(Gtk.Stack):
    """The albums side by side, by their cover, all the ones there are. As many whole covers as fit, never half of
    one."""

    __gtype_name__ = "SdStatsShelf"

    GAP = 12
    MARGIN = 16
    BEST_COVER = 132
    TEXTS_HEIGHT = 6 + 20 + 16 + 16

    def __init__(self, on_click, on_menu, loader):

        super().__init__(vexpand=True, hexpand=True)
        self.on_click = on_click
        self.on_menu = on_menu
        self.loader = loader
        self.items = []
        self.selected = None
        self.cover_size = self.BEST_COVER
        self._cells = set()

        self.model = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._on_setup)
        factory.connect("bind", self._on_bind)
        factory.connect("unbind", self._on_unbind)
        self.view = Gtk.ListView(model=Gtk.NoSelection(model=self.model), factory=factory, single_click_activate=True,
                                 orientation=Gtk.Orientation.HORIZONTAL)
        add_css_class(self.view, "sd-stats-shelf")
        self.view.connect("activate", self._on_activate)
        # Without a bar: the arrows of the header, the keyboard, or two fingers
        self.scrolled = Gtk.ScrolledWindow(child=self.view, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                           margin_start=self.MARGIN, margin_end=self.MARGIN,
                                           margin_top=12, margin_bottom=12,
                                           hscrollbar_policy=Gtk.PolicyType.EXTERNAL)
        self.add_named(self.scrolled, "list")
        self.text_label = new_label(css_classes=("sd-t2",), wrap=True)
        self.text_label.set_valign(Gtk.Align.START)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=16, margin_end=16, margin_top=12)
        text_box.append(pane_text(self.text_label))
        self.add_named(text_box, "text")
        self.add_named(create_reading_notice(), "reading")

        self.arrows = Gtk.Box(spacing=4, halign=Gtk.Align.END, hexpand=True, valign=Gtk.Align.CENTER)
        self.arrow_buttons = []

        for step, icon_name, tooltip in ((-1, "sd-chevron-left-symbolic", _("Previous")),
                                         (1, "sd-chevron-right-symbolic", _("Next"))):
            button = Gtk.Button(icon_name=icon_name, tooltip_text=tooltip)
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", self._on_arrow_clicked, step)
            self.arrows.append(button)
            self.arrow_buttons.append(button)

        adjustment = self.scrolled.get_hadjustment()
        self._scroll = Glide(self, adjustment.set_value, duration=0.35)

        for signal_name in ("value-changed", "changed"):
            adjustment.connect(signal_name, self._update_arrows)

    @classmethod
    def get_cover_size(cls, width):
        """As close to 132 as it takes for a whole number of covers to fill the card."""

        scale = get_ui_scale()
        width = width / scale - 2 * cls.MARGIN - 2
        num_covers = max(2, round((width + cls.GAP) / (cls.BEST_COVER + cls.GAP)))
        return int((width - cls.GAP * (num_covers - 1)) / num_covers)

    @classmethod
    def get_card_height(cls, width):
        return round((HEADER_HEIGHT + 2 * 12 + 3 + cls.get_cover_size(width) + cls.TEXTS_HEIGHT) * get_ui_scale())

    def set_card_size(self, width, _height):

        self.cover_size = self.get_cover_size(width)

        for cell, _list_item in self._cells:
            cell.cover.set_size(self.cover_size)

        for cell, _list_item in self._cells:
            cell.queue_resize()

    def show_text(self, text):

        self.items = []
        self.model.splice(0, self.model.get_n_items(), [])
        self.text_label.set_label(text)
        self.set_visible_child_name("text")
        self.arrows.set_visible(False)

    def show_reading(self):
        self.show_text("")
        self.set_visible_child_name("reading")

    def set_items(self, items, selected=None):

        is_same = [item.key for item in items] == [item.key for item in self.items]
        self.items = items
        self.selected = selected
        self.set_visible_child_name("list")

        if is_same:
            for cell, list_item in self._cells:
                self._show_cell(cell, list_item.get_position())
        else:
            self._scroll.stop()
            show_from_start(self.view, self.model, self.scrolled.get_hadjustment(), len(items))

        self._update_arrows()

    def _show_cell(self, cell, position):

        item = self.items[position]
        cell.cover.set_size(self.cover_size)
        is_selected = item.key == self.selected
        cell.show_item(item, self.loader, is_selected,
                       item.is_outside or (self.selected is not None and not is_selected))

    def _on_setup(self, _factory, list_item):

        cell = AlbumCell(self.cover_size)
        list_item.set_child(cell)
        add_context_click(cell, lambda pos_x, pos_y: cell.item is not None and self.on_menu(
            cell, cell.item, pos_x, pos_y))

    def _on_bind(self, _factory, list_item):

        position = list_item.get_position()
        item = self.items[position]
        list_item.set_accessible_label(f"{item.title}, {item.artist}, {item.value}")
        self._cells.add((list_item.get_child(), list_item))
        self._show_cell(list_item.get_child(), position)

    def _on_unbind(self, _factory, list_item):
        self._cells.discard((list_item.get_child(), list_item))

    def _on_activate(self, _view, position):
        self.on_click(self.items[position].key)

    def get_cells(self):
        """Those in sight, and a few more."""
        return [cell for cell, _list_item in self._cells if cell.item is not None]

    def _update_arrows(self, *_args):

        value = self.scrolled.get_hadjustment().get_value()
        item_width, num_seen = self._get_seen()
        last = (len(self.items) - num_seen) * item_width
        self.arrows.set_visible(last > 0)
        self.arrow_buttons[0].set_sensitive(value > 1)
        self.arrow_buttons[1].set_sensitive(value < last - 1)

    def _get_seen(self):
        """How wide each album is, with the space after it, and how many are seen at once."""

        gap = round(self.GAP * get_ui_scale())
        item_width = round(self.cover_size * get_ui_scale()) + gap
        return item_width, max(1, round((self.scrolled.get_hadjustment().get_page_size() + gap) / item_width))

    def _on_arrow_clicked(self, _button, step):

        adjustment = self.scrolled.get_hadjustment()
        item_width, num_seen = self._get_seen()
        # From where it is, also if it was still moving or was moved with two fingers. Pressed again before it gets
        # there, it goes on from where it was going
        value = adjustment.get_value()
        first = round((self._scroll.goal if self._scroll.is_moving else value) / item_width) + step * num_seen
        self._scroll.stop()
        self._scroll.go(value, animate=False)
        self._scroll.go(max(0, min(len(self.items) - num_seen, first)) * item_width)


def create_strip_tile(content, on_click=None, tooltip=None):
    """A piece of a strip: a button with a "›" when a click opens something."""

    # An overlay has no baseline: the grid would align the ones of a cover, a flag and an icon, and be taller
    child = Gtk.Overlay(child=content)

    if on_click is None:
        tile = Gtk.Box()
        child.set_hexpand(True)
        tile.append(child)
    else:
        chevron = Gtk.Image(icon_name="sd-chevron-right-symbolic", valign=Gtk.Align.CENTER)
        add_css_class(chevron, "sd-stats-chevron")
        content.append(chevron)
        tile = Gtk.Button(child=child)
        add_css_class(tile, "flat")
        tile.connect("clicked", lambda *_args: on_click())

    tile.set_tooltip_text(tooltip)
    add_css_class(tile, "sd-stats-fact")
    return tile


class Fact(NamedTuple):
    """Something in a strip: "Best day / Thursday, December 24 / 48 files"."""

    icon_name: str
    caption: str
    title: str
    text: str
    on_click: object = None           # what it opens; None: it only says something
    tooltip: "str | None" = None      # what a click opens, or more about it
    is_note: bool = False             # its title says there's nothing to tell yet: never large
    short: "tuple | None" = None      # another title and text, where those don't fit


class FactStrip(Gtk.Box):
    """A few facts side by side, or two by two in a narrow window. What each one says is as large as the numbers of your
    profile, or all of them smaller when one of them wouldn't fit. One that has a short form says it that way before
    getting smaller."""

    __gtype_name__ = "SdStatsFacts"

    MIN_TILE_WIDTH = 200
    ROW_HEIGHT = 80        # of stories
    FACT_ROW_HEIGHT = 88
    FACT_PADDING = 76      # in a fact, what isn't text: both sides, the icon and its space
    CHEVRON_WIDTH = 24

    def __init__(self, min_tile_width=MIN_TILE_WIDTH):
        super().__init__()
        self.min_tile_width = min_tile_width
        self.width = 0
        self.grid = None
        self._titles = []
        self._has_note = False
        self._text_width = None   # what the forms were chosen for, in real px

    def get_card_height(self, width):

        scale = get_ui_scale()
        num_facts = max(1, len(self.grid.tiles) if self.grid is not None else 0)
        num_columns = num_facts if width / scale >= num_facts * self.min_tile_width else max(1, num_facts // 2)
        row_height = self.FACT_ROW_HEIGHT if self._titles and not self._has_note else self.ROW_HEIGHT
        return round(row_height * scale) * -(-num_facts // num_columns)

    def set_card_size(self, width, _height):

        self.width = width / get_ui_scale()

        if self.grid is not None:
            self.grid.set_width(self.width)
            self._update_titles()

    def set_facts(self, tiles):
        """The buttons or boxes made by create_strip_tile()."""

        clear_box(self)
        self.grid = TileGrid(max(1, len(tiles)), min_tile_width=self.min_tile_width)
        self.grid.set_hexpand(True)
        self.grid.set_vexpand(True)  # the lines between them reach the edges of the card
        self.grid.set_row_homogeneous(True)

        for tile in tiles:
            self.grid.add_tile(tile)

        self._titles = [tile.sd_title for tile in tiles if hasattr(tile, "sd_title")]
        self._text_width = None
        self._has_note = any(title.sd_is_note for title in self._titles)
        self.append(self.grid)

        if self.width:
            self.grid.set_width(self.width)
            self._update_titles()

    def _update_titles(self):

        if not self._titles or self.get_root() is None:
            return

        text_width = (self.width / self.grid.num_columns - self.FACT_PADDING) * get_ui_scale()

        if text_width == self._text_width:
            return

        self._text_width = text_width

        for is_large in ((False,) if self._has_note else (True, False)):
            for title in self._titles:
                set_css_class(title, "sd-large-strong", is_large)
                set_css_class(title, "sd-box-title", not is_large)

            # All of them, as each one chooses its form
            if all([self._choose_form(title, text_width) for title in self._titles]):
                break

    def _choose_form(self, title, text_width):
        """The first form that fits, or the last one. Returns whether it does."""

        if title.sd_has_chevron:
            text_width -= self.CHEVRON_WIDTH * get_ui_scale()

        labels = (title, title.sd_text_label)

        for form in title.sd_forms:
            for label, text in zip(labels, form):
                if label.get_text() != text:
                    label.set_text(text)

            # Only the title makes them smaller: a long text under it is cut, as always
            title_fits, text_fits = (label.measure(Gtk.Orientation.HORIZONTAL, -1)[1] <= text_width for label in labels)

            if title_fits and text_fits:
                break

        return title_fits

    @staticmethod
    def create_tile(fact):

        content = Gtk.Box(spacing=12)

        icon = Gtk.Image(icon_name=fact.icon_name, valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-stats-tile")
        content.append(icon)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(full_text_when_cut(new_label(fact.caption, css_classes=("sd-t2", "sd-small"))))
        title = full_text_when_cut(new_label(fact.title, css_classes=("sd-large-strong",)))
        title.sd_has_chevron = fact.on_click is not None
        title.sd_is_note = fact.is_note
        texts.append(title)
        title.sd_text_label = full_text_when_cut(new_label(fact.text, css_classes=("sd-t2", "sd-small")))
        title.sd_forms = [(fact.title, fact.text)]

        if fact.short:
            title.sd_forms += [(fact.short[0], fact.text), fact.short]

        texts.append(title.sd_text_label)
        content.append(texts)

        tile = create_strip_tile(content, fact.on_click, fact.tooltip)
        tile.sd_title = title
        return tile


def get_refused_lines(reasons):
    """Why requests were denied, {reason: number}, in words: most are from users who don't share, not from the lock."""

    lines = []

    if reasons["no_share"] and reasons["no_share"] == sum(reasons.values()):
        return [_("Because they don't share")]  # their number is already said

    if reasons["no_share"]:
        lines.append(ngettext("%(num)s to a user who doesn't share", "%(num)s to users who don't share",
                              reasons["no_share"]) % {"num": humanize(reasons["no_share"])})

    if reasons["locked"]:
        lines.append(ngettext("%(num)s because of the lock", "%(num)s because of the lock",
                              reasons["locked"]) % {"num": humanize(reasons["locked"])})

    others = sum(reasons.values()) - reasons["no_share"] - reasons["locked"]

    if others and lines:
        lines.append(ngettext("%(num)s for other reasons", "%(num)s for other reasons", others) % {
            "num": humanize(others)})

    return lines


class TileGrid(Gtk.Grid):
    """Pieces of the same size side by side, in half the columns when each would be narrower than min_tile_width.
    Not a flow box, which puts the fourth one alone in a second row as soon as one title is long."""

    __gtype_name__ = "SdTileGrid"

    def __init__(self, num_columns, min_tile_width=0, spacing=0):

        super().__init__(column_homogeneous=True, column_spacing=spacing, row_spacing=spacing)
        self.full_columns = self.num_columns = num_columns
        self.min_width = num_columns * min_tile_width
        self.tiles = []

    def add_tile(self, tile):

        tile.set_hexpand(True)
        row, column = divmod(len(self.tiles), self.num_columns)
        self.attach(tile, column, row, 1, 1)
        self.tiles.append(tile)

        # A line between the pieces, none around them: the card has its own border
        set_css_class(tile, "sd-dash-cell-after", column > 0)
        set_css_class(tile, "sd-dash-cell-below", row > 0)

    def set_width(self, width):
        """The width it has, in effective px."""

        num_columns = self.full_columns if width >= self.min_width else self.full_columns // 2

        if num_columns == self.num_columns:
            return

        tiles, self.tiles = self.tiles, []
        self.num_columns = num_columns

        for tile in tiles:
            self.remove(tile)
            self.add_tile(tile)


class CountryArrows(Gtk.Box):
    """The two arrows in the header over the map, to go through its countries. Which one the page is about is said
    once, with the filters: they stay in sight however far down the page is."""

    __gtype_name__ = "SdStatsCountryArrows"

    def __init__(self, on_choose):
        """on_choose(code)."""

        super().__init__(spacing=4, valign=Gtk.Align.CENTER)
        self._codes = {}  # step: country before (-1) or after (1)
        self.buttons = {}

        for step, icon_name in ((-1, "sd-chevron-left-symbolic"), (1, "sd-chevron-right-symbolic")):
            self.buttons[step] = button = Gtk.Button(icon_name=icon_name)
            add_css_class(button, "sd-icon-button")
            button.connect("clicked", lambda _button, step=step: on_choose(self._codes[step]))
            self.append(button)

    def set_country(self, code, codes=()):
        """codes: those of the list, in its order. With none chosen, the next one is the first."""

        index = codes.index(code) if code in codes else -1
        self.set_visible(bool(codes))

        for step, button in self.buttons.items():
            is_there = 0 <= index + step < len(codes)
            self._codes[step] = codes[index + step] if is_there else None
            neighbor = get_country_name(self._codes[step]) if is_there else None
            text = _("Previous") if step < 0 else _("Next")
            button.set_sensitive(is_there)
            button.set_tooltip_text(neighbor or text)
            set_name(button, ": ".join(filter(None, (text, neighbor))))


class MapLegend(Gtk.Box):
    """What the greens of the map mean: "Less ▪▪▪▪▪ More files", and how many files each one is under the pointer."""

    __gtype_name__ = "SdStatsMapLegend"

    def __init__(self):

        super().__init__(spacing=4, hexpand=True, halign=Gtk.Align.END, valign=Gtk.Align.CENTER, margin_end=8)
        self.levels = []
        self.append(new_label(_("Less"), css_classes=("sd-t2", "sd-small"), ellipsize=False))

        for level in range(1, sdworldmap.NUM_LEVELS + 1):
            square = Gtk.Box(valign=Gtk.Align.CENTER, margin_start=4 if level == 1 else 0,
                             margin_end=4 if level == sdworldmap.NUM_LEVELS else 0)
            add_css_class(square, "sd-map-legend-level")
            add_css_class(square, f"sd-map-level-{level}")
            self.levels.append(square)
            self.append(square)

        self.more_label = new_label(_("More files"), css_classes=("sd-t2", "sd-small"), ellipsize=False)
        self.append(self.more_label)

    def set_maximum(self, maximum, format_count=format_files):
        """The files of the country with the most."""

        for square, (first, last) in zip(self.levels, get_level_ranges(maximum)):
            if first > last:
                # With so few files, no country can be in this one
                square.set_tooltip_text(None)
            elif first == last:
                square.set_tooltip_text(format_count(first))
            else:
                square.set_tooltip_text(f"{humanize(first)}–{format_count(last)}")


class MapZoomButtons(Gtk.Box):
    """Over the corner of the map where there's only sea."""

    __gtype_name__ = "SdStatsMapZoom"

    def __init__(self, world_map):

        super().__init__(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START, valign=Gtk.Align.END)
        add_css_class(self, "sd-map-zoom")
        self.world_map = world_map
        self.closer_button = self._create_button(
            "sd-add-symbolic", with_shortcut(_("Zoom in"), _("Ctrl + mouse wheel")), world_map.zoom_in)
        self.farther_button = self._create_button(
            "sd-subtract-symbolic", with_shortcut(_("Zoom out"), _("Ctrl + mouse wheel")), world_map.zoom_out)
        self.world_button = self._create_button("sd-globe-symbolic", _("The whole world"), world_map.show_world)
        world_map.on_view_changed = self.update
        self.update()

    def _create_button(self, icon_name, text, on_click):

        button = Gtk.Button(icon_name=icon_name, tooltip_text=text)
        add_css_class(button, "flat")
        add_css_class(button, "sd-pane-icon-button")
        set_name(button, text)
        button.connect("clicked", lambda *_args: on_click())
        self.append(button)
        return button

    def update(self):

        self.closer_button.set_sensitive(self.world_map.can_zoom_in)
        self.farther_button.set_sensitive(self.world_map.can_zoom_out)
        self.world_button.set_sensitive(self.world_map.can_zoom_out)


class WorldProgress(Gtk.Box):
    """Under the map, how many countries of the world have taken something from you, or given it to you, since the
    first day: a bar that fills up. It doesn't follow the period nor the filters, or it would empty again."""

    __gtype_name__ = "SdStatsWorldProgress"

    MAX_TOOLTIP_NAMES = 12
    MIN_METER_WIDTH = 120

    def __init__(self, on_country_clicked):
        """on_country_clicked(code): the first one or the latest one, that is a link."""

        super().__init__(spacing=12, margin_start=16, margin_end=16, margin_bottom=12)
        self.world_text = _("The countries of the world are the 193 of the United Nations, Vatican City and Palestine")
        self.count_label = new_label(css_classes=("sd-small",), ellipsize=False)
        self.meter = Meter()
        self.news_label = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
        # "The latest one: Vietnam", with the country as a link
        self.before_label = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
        self.country_label = new_label(css_classes=("sd-small",), ellipsize=False)
        self.country_button = Gtk.Button(child=self.country_label, valign=Gtk.Align.CENTER)
        self.after_label = new_label(css_classes=("sd-t2", "sd-small"), ellipsize=False)
        self.country_box = Gtk.Box(spacing=4)
        self._country = None
        self._width = None

        for css_class in ("flat", "sd-link", "sd-inline-link"):
            add_css_class(self.country_button, css_class)

        self.country_button.connect("clicked", lambda *_args: on_country_clicked(self._country))

        for widget in (self.before_label, self.country_button, self.after_label):
            self.country_box.append(widget)

        for widget in (self.count_label, self.meter, self.news_label, self.country_box):
            self.append(widget)

    def _show_country(self, text, code):
        """text: what is said of a country, with %s where its name goes."""

        before, _name, after = text.partition("%s")
        self._country = code
        self.before_label.set_label(before.strip())
        self.country_label.set_label(get_country_name(code))
        self.after_label.set_label(after.strip())
        self.after_label.set_visible(bool(after.strip()))

    def set_countries(self, first_days, today, is_up):
        """first_days: {country: day of its first file}, the first one at the beginning."""

        self.set_tooltip_text(_("Since the first day, whatever the period") + "\n" + self.world_text)

        codes = list(first_days)
        names = [get_country_name(code) for code in codes]
        month_start = today.replace(day=1).toordinal()
        new_names = [name for name, day in zip(names, first_days.values()) if day >= month_start]
        self.count_label.set_markup(
            GLib.markup_escape_text(_("%(num)s of %(total)s countries")) % {
                "num": f"<span weight='600'>{humanize(len(names))}</span>", "total": humanize(len(WORLD_COUNTRIES))})
        self.meter.set_fraction(len(names) / len(WORLD_COUNTRIES))
        is_complete = len(names) == len(WORLD_COUNTRIES)
        self.meter.set_visible(not is_complete)
        self.count_label.set_tooltip_text(None)

        if is_complete:
            # Nothing left to fill: a prize instead of the bar
            text = (_("They have downloaded from you in all %s countries") if is_up
                    else _("You have downloaded from all %s countries"))
            self.count_label.set_markup("<span weight='600'>%s</span> %s" % (
                GLib.markup_escape_text(_("World complete!")), GLib.markup_escape_text(text % humanize(len(names)))))
            self.count_label.set_tooltip_text(_("The latest one: %s") % names[-1])
        elif len(names) == 1:
            self._show_country(_("The first one: %s"), codes[0])
        elif names:
            self._show_country(_("The latest one: %s"), codes[-1])

        # None this month, or all of them in the first month: that number would say nothing
        has_number = 0 < len(new_names) < len(names) and not is_complete
        self.country_box.set_visible(bool(names) and not is_complete)
        self.news_label.set_label(ngettext(
            "%(num)s new this month", "%(num)s new this month", len(new_names)) % {
                "num": humanize(len(new_names))} if has_number else "")
        self.news_label.set_tooltip_text(
            ", ".join(new_names[-self.MAX_TOOLTIP_NAMES:]) if has_number else None)
        self._update_news()

    def set_artist_countries(self, codes):
        """Of your artists, who have no first day: only how many, and the bar."""

        self.set_countries(dict.fromkeys(codes, 0), date.max, True)
        self.country_box.set_visible(False)
        self.set_tooltip_text(self.world_text)

        if len(codes) == len(WORLD_COUNTRIES):
            self.count_label.set_label(_("World complete!"))
            self.count_label.set_tooltip_text(None)

    def set_width(self, width):
        """How wide the card leaves it."""

        self._width = width
        self._update_news()

    def _update_news(self):
        """How many are new is only said when there's room for the bar too: otherwise, in the tooltip of the latest."""

        text = self.news_label.get_label()
        has_room = True
        self.news_label.set_visible(bool(text))  # hidden, it would measure nothing

        if text and self._width is not None:
            widgets = (self.count_label, self.news_label, self.country_box)
            taken = sum(widget.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for widget in widgets)
            spaces = len(widgets) * self.get_spacing() + self.get_margin_start() + self.get_margin_end()
            has_room = self._width - taken - spaces >= self.MIN_METER_WIDTH * get_ui_scale()

        self.news_label.set_visible(bool(text) and has_room)
        self.country_button.set_tooltip_text(f"{text}\n{self.news_label.get_tooltip_text()}" if not has_room else None)


class StatisticsPage:

    MIN_MAP_CARD_WIDTH = 560
    GROUPS = ("music", "activity", "users", "tastes", "facts")
    # What a country likes, in the place of the fun facts, goes right under the map where it's chosen
    COUNTRY_GROUPS = ("music", "activity", "users", "facts", "tastes")
    CARDS = {
        "albums": CardShape("music", span=2),
        "artists": CardShape("music"),
        "songs": CardShape("music"),
        "activity": CardShape("activity", span=4, has_header=False),
        "map": CardShape("users", span=3, height=344),
        "users": CardShape("users", height=344),
        "genres": CardShape("tastes"),
        "decades": CardShape("tastes"),
        "formats": CardShape("tastes"),
        "new_artists": CardShape("tastes"),
        "facts": CardShape("facts", span=4, has_header=False)
    }
    # What others take says what they like most. You download each thing once: what came last and, below, only what
    # repeats. The map and its people are in the same place as those of uploads
    DOWN_GROUPS = ("latest", "activity", "users", "own_tastes", "facts")
    DOWN_CARDS = {
        "albums": CardShape("latest", span=4),
        "activity": CardShape("activity", span=4, has_header=False),
        "map": CardShape("users", span=3, height=344),
        "users": CardShape("users", height=344),
        "artists": CardShape("own_tastes"),
        "genres": CardShape("own_tastes"),
        "decades": CardShape("own_tastes"),
        "formats": CardShape("own_tastes"),
        "new_artists": CardShape("own_tastes"),
        "facts": CardShape("facts", span=4, has_header=False)
    }
    # Shown from Customize: it says little of songs from here and there
    DOWN_HIDDEN = ("new_artists",)
    DOWN_LISTS = {"artists": "artist", "genres": "genre", "decades": "decade", "formats": "format"}
    MIN_LIST_HEIGHT = 192  # two or three rows
    MIN_DOWN_FILES = 10  # with less, there's nothing to compare yet
    FILTER_TIP = "stats-filters"
    FILTER_TIP_WIDTH = 340  # with its tail

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.source = own_profile.source
        self.filters = {}
        self.filter_tip = None
        self.covers = CoverLoader()
        self._moved_paths = {}  # card: where the download is now
        self.period = None
        self.statistics = None
        self.counts = {}   # kind: {key: Count}, for the tooltips and the menus
        self._selected_transfers = {}
        self._down_height = LIST_HEIGHT
        self._opening_tick_id = None

        self.widget = Gtk.Overlay(hexpand=True, vexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.board = Board(self.GROUPS, self._on_board_changed, self._on_card_hidden)
        content.append(self.board)
        self.all_hidden_label = new_label(_("All the cards are hidden. Choose which ones to show in “…” › Customize."),
                                          css_classes=("sd-t2",), wrap=True)
        content.append(card_text(self.all_hidden_label))
        self.few_label = new_label(
            _("You haven't downloaded enough yet to tell your tastes."),
            css_classes=("sd-t2",), wrap=True)
        content.append(card_text(self.few_label))
        self.empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False)
        add_css_class(self.empty_box, "sd-card")
        add_css_class(self.empty_box, "sd-stats-empty")
        content.append(self.empty_box)
        self.content = content

        self._create_cards()
        self._board_direction = None
        self._set_board_direction("up")

        self.scrolled = Gtk.ScrolledWindow(child=own_profile.clamp(
            AdaptiveWidth(content, 480, lambda _width: GLib.SOURCE_REMOVE)),
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        keep_page_scrolling(self.scrolled)
        self.widget.set_child(self.scrolled)

    # Pieces #

    def _create_cards(self):

        self.lists = {
            "artist": RowList(lambda key: self.toggle("artist", key), self._popup_row_menu),
            "new_artist": RowList(lambda key: self.toggle("artist", key), self._popup_row_menu, is_tall=True),
            "song": RowList(lambda key: self.toggle("song", key), self._popup_song_menu),
            "genre": RowList(lambda key: self.toggle("genre", key), self._popup_genre_menu),
            "decade": RowList(lambda key: self.toggle("decade", key), lambda *_args: False),
            "format": RowList(lambda key: self.toggle("format", key), lambda *_args: False),
            "username": RowList(lambda key: self.toggle("username", key), self._popup_user_menu, is_tall=True,
                                on_hover=self._on_user_hovered, ban_marks=self.own_profile.stats_ban_marks),
            "country": RowList(lambda key: self.toggle("country", key), lambda *_args: False,
                               on_hover=self._on_country_hovered)
        }
        self.shelf = AlbumShelf(self._on_album_clicked, self._popup_album_menu, self.covers)
        # It uses the pieces of this page
        from pynicotine.gtkgui.sdstories import StoryStrip  # pylint: disable=import-outside-toplevel,cyclic-import

        self.stories = StoryStrip(self.own_profile, self.covers)
        self.activity = FactStrip()
        contents = {
            "albums": self.shelf, "artists": self.lists["artist"], "songs": self.lists["song"],
            "map": self._create_map(), "users": self.lists["username"], "facts": self.stories.strip,
            "genres": self.lists["genre"], "decades": self.lists["decade"], "formats": self.lists["format"],
            "new_artists": self.lists["new_artist"], "activity": self.activity
        }
        heights = {"albums": AlbumShelf.get_card_height, "facts": self.stories.strip.get_card_height,
                   "activity": self.activity.get_card_height}
        heights.update((card_id, partial(self._get_list_height, card_id))
                       for card_id in self.DOWN_LISTS)

        for card_id, shape in self.CARDS.items():
            self.board.add_card(BoardCard(card_id, shape, contents[card_id], get_height=heights.get(card_id)))

        self.board.groups["facts"].add_button(self.stories.more_button)
        cards = self.board.cards
        cards["albums"].add_controls(self.shelf.arrows)
        cards["map"].on_size_changed = self._on_map_size

        if self.map is not None:
            cards["map"].extras.append(self.map_legend)

        # Whose users they are, when the page is about a country
        self.users_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        self.users_label.set_margin_top(2)  # on the line of the title, that is bigger
        cards["users"].extras.append(self.users_label)
        self.country_arrows = CountryArrows(lambda code: self.toggle("country", code))
        cards["map"].add_controls(self.country_arrows)

        if self.map is not None:
            self.large_map_button = Gtk.Button(icon_name="sd-full-screen-symbolic", valign=Gtk.Align.CENTER,
                                               tooltip_text=_("Open the large map"))
            add_css_class(self.large_map_button, "sd-icon-button")
            set_name(self.large_map_button, _("Open the large map"))
            self.large_map_button.connect("clicked", lambda *_args: self.own_profile.show_map())
            cards["map"].add_controls(self.large_map_button)

        for card_id, content in contents.items():
            if card_id != "map":
                cards[card_id].on_size_changed = content.set_card_size

    def _get_list_height(self, card_id, _width):
        """Of your downloads, as tall as the fullest of the lists, so that a few names don't leave a hole. While the
        page is filtered it stays, or everything below would jump."""

        height = self.CARDS[card_id].height if self._board_direction == "up" else self._down_height
        return round(height * get_ui_scale())

    def _update_down_height(self):

        if not self.filters:
            tallest = max(self.lists[kind].get_rows_height() for kind in self.DOWN_LISTS.values())
            self._down_height = max(self.MIN_LIST_HEIGHT, min(LIST_HEIGHT, HEADER_HEIGHT + tallest))

    def _create_map(self):
        """The map and, beside it, its countries."""

        box = Gtk.Box()
        self.map = None

        if sdworldmap.IS_AVAILABLE:
            self.map = WorldMap(lambda code: self.toggle("country", code), self._get_country_tooltip)
            self.map_box = Gtk.Overlay(child=self.map, hexpand=True, margin_start=12, margin_end=12, margin_top=12,
                                       margin_bottom=12)
            self.map_box.add_overlay(MapZoomButtons(self.map))
            self.map_legend = MapLegend()
            self.world_progress = WorldProgress(self._show_world_country)
            self.map_side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.map_box.set_vexpand(True)
            self.map_side.append(self.map_box)
            self.map_side.append(self.world_progress)
            box.append(self.map_side)
            add_css_class(self.lists["country"], "sd-stats-beside")

        box.append(self.lists["country"])
        return box

    def _on_map_size(self, width, height):
        """The list is as wide as a card of one column, so that its edge goes on with the ones above and below."""

        has_map = self.map is not None and width / get_ui_scale() >= self.MIN_MAP_CARD_WIDTH
        list_width = (width - 2 * round(GAP * get_ui_scale())) // 3 if has_map else width

        if self.map is not None:
            self.map_side.set_visible(has_map)
            self.map_legend.set_visible(has_map)
            self.world_progress.set_width(width - list_width)
            set_css_class(self.lists["country"], "sd-stats-beside", has_map)

        self.lists["country"].set_hexpand(not has_map)
        self.lists["country"].set_size_request(list_width if has_map else -1, -1)
        self.lists["country"].set_card_size(list_width, height)

    def _get_board_options(self):
        """The names of what is kept of the board: its order and its hidden cards."""

        name = {"up": "board", "down": "downloads"}[self._board_direction]
        return f"stats_{name}_order", f"stats_{name}_hidden"

    def _set_board_direction(self, direction):

        if direction == self._board_direction:
            return

        self._board_direction = direction
        groups, cards, hidden_at_first = {
            "up": (self.GROUPS, self.CARDS, ()), "down": (self.DOWN_GROUPS, self.DOWN_CARDS, self.DOWN_HIDDEN)
        }[direction]
        order, hidden = (config.sections["souldigger"][option] for option in self._get_board_options())

        if any(card_id not in cards for card_id in order):
            # Of a board with other cards, that were placed in another way
            order = []

        self.board.set_layout(groups, cards, order, hidden, hidden_at_first)

    # Filters #

    def toggle(self, kind, value):

        if self.filters.get(kind) == value:
            del self.filters[kind]
        else:
            self.filters[kind] = value

        self._fill()

    def _show_world_country(self, code):
        """The first country or the latest one: of the whole history, so it may not be in what the page shows now."""

        if self.filters.get("country") == code:
            self.map.show_selected_again()
            return

        if code not in self.counts["country"]:
            # With the other filters, nothing would be left: only this one
            self.filters.clear()

        self.filters["country"] = code

        if any(transfer.country == code for transfer in self._transfers):
            self._fill()
        else:
            self._show_all_time()

    def _on_album_clicked(self, key):

        if self._is_down:
            # Seeing the page only for one song says nothing: it opens
            item = next(item for item in self.shelf.items if item.key == key)

            if key[0] == "song":
                open_files(self.own_profile.users_view.window, [item.album.file_path])
            else:
                self.own_profile.show_folder(item.album.folder_paths)

            return

        if any(item.is_outside for item in self.shelf.items if item.key == key):
            # With the other filters, nothing would be left: only this one
            self.filters.clear()

        self.toggle("album", key)

    def clear_filters(self, kind=None):

        if kind is None:
            self.filters.clear()
        else:
            self.filters.pop(kind, None)

        self._fill()

    def on_escape(self):
        """Esc: first what was being dragged, then the filters. False if there is nothing to undo."""

        if self.board.cancel_drag():
            return True

        if self.filters:
            self.clear_filters()
            return True

        return False

    def show_from_card(self, card_id=None):
        """Where the page is when it opens: at a card, once it has its size, or at the top (also if it's hidden)."""

        self.scrolled.get_vadjustment().set_value(0)

        if card_id not in self.board.visible_order:
            self._stop_opening()
            return

        def get_card_position():

            is_valid, bounds = self.board.cards[card_id].compute_bounds(self.content)

            if not is_valid or bounds.get_height() <= 0:
                return None

            return bounds.get_y(), bounds.get_y() + bounds.get_height()

        self._open_at(get_card_position)

    def get_scroll_position(self):
        return self.scrolled.get_vadjustment().get_value()

    def show_from_position(self, position):
        """Where you left the page, when you come back to it."""

        if position <= 0:
            self._stop_opening()
            return

        page_size = self.scrolled.get_vadjustment().get_page_size()
        self._open_at(lambda: (position, position + page_size))

    def _stop_opening(self):

        if self._opening_tick_id is not None:
            self.widget.remove_tick_callback(self._opening_tick_id)
            self._opening_tick_id = None

    def _open_at(self, get_position):
        """get_position(): where to scroll to and how long the page has to be for that, or None if it isn't known yet.
        It waits for the page to have its size, a second at most."""

        self._stop_opening()
        adjustment = self.scrolled.get_vadjustment()
        started_at = monotonic()

        def on_tick(*_args):

            place = get_position()

            if monotonic() - started_at <= 1 and (
                    not self.widget.get_mapped() or place is None or adjustment.get_upper() < place[1]):
                return GLib.SOURCE_CONTINUE

            if place is not None:
                adjustment.set_value(place[0])

            self._opening_tick_id = None
            return GLib.SOURCE_REMOVE

        self._opening_tick_id = self.widget.add_tick_callback(on_tick)

    def _on_user_hovered(self, row):

        if self.map is not None:
            code = row.country if row is not None else None
            self.map.set_highlighted(code, get_country_name(code) if code else None)

    def _on_country_hovered(self, row):

        if self.map is not None:
            # Only its outline: its name is already in the list, under the pointer
            self.map.set_highlighted(row.key if row is not None else None)

    def _get_filter_text(self, kind, value):

        if kind == "album":
            album = self.statistics.albums.get(value)
            return album.title if album is not None else value[0]

        if kind in {"artist", "genre", "username"}:
            return value

        if kind == "song":
            return self.statistics.get_song_title(value, self._get_song_artist(value))

        return {
            "country": get_country_name, "decade": format_decade,
            "format": lambda key: format_format(key, self.statistics.with_bits)
        }[kind](value)

    def _fill_filters(self):

        box = self.own_profile.filter_box
        window = self.own_profile.users_view.window.widget
        focus_widget = window.get_focus()
        had_focus = focus_widget is not None and focus_widget.is_ancestor(box)
        clear_box(box)
        box.set_visible(bool(self.filters))

        for kind, value in self.filters.items():
            box.append(self._create_chip(kind, value))

        if len(self.filters) > 1:
            clear_button = Gtk.Button(label=_("Show everything"), valign=Gtk.Align.CENTER)
            clear_button.connect("clicked", lambda *_args: self.clear_filters())
            box.append(clear_button)

        self.own_profile.fit_filters()
        self._update_filter_tip()

        if had_focus and not (self.filters and box.child_focus(Gtk.DirectionType.TAB_FORWARD)):
            # The button that was pressed is gone, and GTK would give the focus to the title bar, to its back button
            if not self.own_profile.stats_menu_button.grab_focus():
                window.set_focus(None)

    # Teaching tip #

    def _update_filter_tip(self):
        """What you click is far from the chip that appears at the top: the first time, a tip beside it says what has
        happened. It goes away once you remove the filter or add another one, which is what it explains."""

        if self.filter_tip is not None:
            if len(self.filters) == 1:
                # Another country instead of the first one: the chip is as wide as its name
                idle_add(self.filter_tip.update_area)
            else:
                self.close_filter_tip()
            return

        if len(self.filters) != 1 or was_seen(self.FILTER_TIP):
            return

        self.filter_tip = TeachingTip(
            self.FILTER_TIP, self.own_profile.toolbar_rows, _("You've filtered the whole page"),
            _("Add more filters, or remove them with their cross."),
            position=self._get_filter_tip_position, get_area=self._get_filter_box_area)
        self.filter_tip.show_when_mapped()

    def close_filter_tip(self):

        if self.filter_tip is not None:
            self.filter_tip.close()
            self.filter_tip = None

    def _get_filter_box_area(self):

        box = self.own_profile.filter_box
        found, bounds = box.compute_bounds(self.own_profile.toolbar_rows)

        if not found:
            return 0, 0, 1, 1

        # As wide as the chips: in a row of its own, the box fills the row. What it measures includes its margin
        width = box.measure(Gtk.Orientation.HORIZONTAL, -1)[1] - box.get_margin_start()
        return bounds.get_x(), bounds.get_y(), width, bounds.get_height()

    def _get_filter_tip_position(self):
        """On the right, where the row is empty and it covers nothing; under the chip if it doesn't fit."""

        pos_x, _pos_y, width, _height = self._get_filter_box_area()
        room = self.own_profile.toolbar_rows.get_width() - pos_x - width

        return (Gtk.PositionType.RIGHT if room >= self.FILTER_TIP_WIDTH * get_ui_scale()
                else Gtk.PositionType.BOTTOM)

    def _create_chip(self, kind, value):

        text = self._get_filter_text(kind, value)
        chip = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)

        for css_class in ("sd-chip", "sd-chip-removable", "sd-stats-chip"):
            add_css_class(chip, css_class)

        if kind == "country":
            flag = Gtk.Image(icon_name=get_flag_icon_name(value), valign=Gtk.Align.CENTER)
            add_css_class(flag, "sd-stats-flag")
            chip.append(flag)

        label = new_label(text)
        label.set_max_width_chars(28)
        chip.append(label)
        remove_text = _("Remove %s") % text
        button = Gtk.Button(icon_name="sd-dismiss-symbolic", valign=Gtk.Align.CENTER, tooltip_text=remove_text)
        add_css_class(button, "flat")
        add_css_class(button, "sd-chip-remove")
        button.connect("clicked", lambda *_args: self.clear_filters(kind))
        chip.append(button)
        return chip

    def _popup_row_menu(self, widget, row, pos_x, pos_y):
        popup_menu_at(widget, self.own_profile.create_item_menu(row.key), pos_x, pos_y)
        return True

    def _popup_song_menu(self, widget, row, pos_x, pos_y):
        artist = self._get_song_artist(row.key) or ""
        popup_menu_at(widget, self.own_profile.create_item_menu(f"{artist} {row.name}".strip()), pos_x, pos_y)
        return True

    def _popup_genre_menu(self, widget, row, pos_x, pos_y):
        popup_menu_at(widget, self.own_profile.create_genre_menu(row.key), pos_x, pos_y)
        return True

    def _popup_user_menu(self, widget, row, pos_x, pos_y):
        popup_person_menu(self.own_profile.users_view.window.application, widget, row.username, pos_x, pos_y)
        return True

    def _popup_album_menu(self, widget, item, pos_x, pos_y):

        count = self.counts.get("album", {}).get(item.key)
        usernames = sorted(filter(None, count.usernames)) if count is not None else []
        popup_menu_at(widget, self.own_profile.create_item_menu(
            f"{item.album.artist} {item.title}".strip(), users=usernames, is_up=self._is_up), pos_x, pos_y)
        return True

    # Board #

    def _on_board_changed(self):

        options = config.sections["souldigger"]
        order_option, hidden_option = self._get_board_options()
        options[order_option] = [] if self.board.is_default else list(self.board.order)
        options[hidden_option] = sorted(self.board.hidden)
        config.write_configuration()
        self._update_all_hidden()

    def _on_card_hidden(self, card):
        show_note(_("“%s” is hidden. You can bring it back in “…” › Customize.") % card.title, "sd-eye-off-symbolic")
        self.own_profile.stats_menu_button.grab_focus()

    def _update_all_hidden(self):
        self.all_hidden_label.set_visible(self.board.get_visible() and not self.board.visible_order)

    def popup_customize(self, button):

        popover = Gtk.Popover(has_arrow=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(box, "sd-stats-customize")
        box.append(new_label(_("Cards to show"), css_classes=("sd-box-title",)))
        checks = {}

        for card_id in self.board.order:
            checks[card_id] = check = Gtk.CheckButton(
                label=self.board.cards[card_id].title, active=card_id not in self.board.hidden)
            check.connect("toggled", self._on_card_toggled, card_id, lambda: update_reset())
            box.append(check)

        reset_button = Gtk.Button(label=_("Reset"), halign=Gtk.Align.END, margin_top=8)
        reset_button.connect("clicked", lambda *_args: (popover.popdown(), self.board.reset()))
        box.append(reset_button)

        def update_reset():
            reset_button.set_sensitive(not self.board.is_default or self.board.hidden != self.board.default_hidden)

        update_reset()
        popover.set_child(box)
        popover.set_parent(button)
        popover.connect("closed", lambda widget: idle_add(widget.unparent))
        popover.popup()

    def _on_card_toggled(self, check, card_id, on_done):
        self.board.set_card_shown(card_id, check.get_active())
        on_done()

    # Filling #

    @property
    def _is_up(self):
        return self.own_profile.direction == "up"

    @property
    def _is_down(self):
        return self.own_profile.direction == "down"

    def refresh(self):
        """Another direction or period, or more tags read."""

        direction = self.own_profile.direction
        self._set_board_direction(direction)
        self.statistics = self.source.get_statistics(direction)
        self.period = self.source.get_period(self.own_profile.period)
        self._fill()

        if self._transfers:
            # Of the whole period, whatever the page is filtered by
            self.stories.fill(self.statistics, self._transfers, self.period.today, self._is_up, self._is_reading)
            self._update_withheld()
            self.board.queue_resize()

    def _select(self, skip=None):
        """The transfers of the period with the filters, except the one of the card they are for."""

        if skip not in self._selected_transfers:
            self._selected_transfers[skip] = self.statistics.select(self._transfers, self.filters, skip)

        return self._selected_transfers[skip]

    def _count(self, kind):

        counts = count_by(self._select(kind if kind in self.filters else None), kind)
        self.counts[kind] = {count.key: count for count in counts}
        return counts

    @property
    def _has_few(self):
        return not self._is_up and len(self._transfers) < self.MIN_DOWN_FILES

    def _update_withheld(self):
        """The cards with too little to say."""

        self.board.set_withheld(
            card_id for card_id in self.board.default_order
            if (self._has_few and card_id != "albums") or (card_id == "facts" and not self.stories.has_content))

    def _fill(self):

        self._selected_transfers = {}
        self._transfers = self.statistics.get_period_transfers(self.period)
        is_empty = not self._transfers
        self.stories.set_country(self.filters.get("country") if self._is_up and not is_empty else None)

        self.board.set_visible(not is_empty)
        self.empty_box.set_visible(is_empty)
        self._update_withheld()
        self._place_facts()
        self.few_label.set_visible(self._has_few and not is_empty)
        self._update_all_hidden()

        if is_empty:
            self.filters.clear()
            self._fill_filters()
            self._fill_empty()
            return

        self._is_reading = self.source.is_reading(self.own_profile.direction, self.period)
        self._fill_titles()
        self._fill_filters()
        self._fill_songs()
        self._fill_users()
        self._fill_countries()
        self._fill_formats()
        self._update_down_height()
        self._fill_activity()

    def _place_facts(self):
        """The fun facts close the page, and what a country likes is seen without leaving the map."""

        if not self._is_up:
            return

        groups = self.GROUPS if self.stories.country is None else self.COUNTRY_GROUPS
        old_groups = list(self.board.groups)

        if old_groups == list(groups):
            return

        below_map = self.board.get_group_top(old_groups[old_groups.index("users") + 1])
        old_top = self.board.get_group_top("tastes")
        self.board.set_group_order(groups)
        new_top = self.board.get_group_top("tastes")
        adjustment = self.scrolled.get_vadjustment()

        if None not in {below_map, old_top, new_top} and adjustment.get_value() > below_map:
            # What you are looking at, further down than the map, stays under your eyes
            adjustment.set_value(adjustment.get_value() + new_top - old_top)

    def _fill_empty(self):

        clear_box(self.empty_box)
        self.own_profile.fill_empty_activity(self.empty_box, self._board_direction, self.period,
                                             bool(self.statistics.transfers), self._show_all_time)

    def _show_all_time(self):
        self.own_profile.set_period("all")

    def _fill_titles(self):

        is_up = self._is_up
        titles = {
            "albums": (_("Albums they download most"), _("Albums")) if is_up else (_("Latest downloads"), None),
            "artists": (_("Artists they download most") if is_up else _("Artists"), _("Artists")),
            "songs": (_("Songs they download most"), _("Songs")),
            "map": (_("Where they download from") if is_up else _("Where you download from"), _("Countries")),
            "users": (_("Who downloads most from you") if is_up else _("Who you download most from"), _("Users")),
            "facts": (_("Fun facts"), None),
            "genres": (_("Genres"), None),
            "decades": (_("Decades"), None),
            "new_artists": (_("New artists"), None),
            "formats": (_("Formats"), None),
            "activity": (_("Activity"), None)
        }

        country = self.filters.get("country")
        self.users_label.set_label(get_country_name(country) if country is not None else "")

        for card_id, card in self.board.cards.items():
            card.set_titles(*titles[card_id])

        # Under the map there's already a number of countries, since the first day. Another one here, of the period,
        # would seem to contradict it
        num_countries = 0 if self.map is not None else len(
            {transfer.country for transfer in self._select() if transfer.country is not None})
        # The only card of "latest" already says its name
        self.board.set_group_texts({
            "music": (_("Music"), ""),
            "users": (_("Users and countries"), ngettext("%(num)s country", "%(num)s countries", num_countries) % {
                "num": humanize(num_countries)} if num_countries and country is None else ""),
            "facts": self._get_facts_title(),
            "tastes": (_("Musical tastes"), ""),
            "activity": (_("Activity"), ""),
            "own_tastes": (_("Your tastes"), "")
        })

    def _get_facts_title(self):

        country = self.stories.country

        if country is not None:
            # The name apart: with "in" or "to", each language would need an article of its own for each country
            text = (_("%s, compared with the other countries") if len(self.filters) == 1
                    else _("%s, compared with the other countries, without the other filters"))
            return _("What they like there"), text % get_country_name(country)

        # They stay as they are, and beside what does change it has to be said
        return _("Fun facts"), _("Of the whole period, without filters") if self.filters else ""

    @staticmethod
    def _join_tooltip(*lines, is_selected=False):
        """With what a click does, except on what the page already is about."""

        return "\n".join(line for line in (*lines, "" if is_selected else _("Click to see only this")) if line)

    def _fill_songs(self):
        """What comes from the tags: artists, genres and albums."""

        if self._is_reading:
            for widget in (self.lists["artist"], self.lists["new_artist"], self.lists["genre"], self.lists["song"],
                           self.lists["decade"], self.shelf):
                widget.show_reading()

            return

        for kind in ("artist", "genre"):
            counts = [count for count in self._count(kind) if count.key is not None]
            by_people = kind == "artist" and self._is_up
            songs = [transfer for transfer in self._select(kind if kind in self.filters else None) if transfer.is_song]
            num_songs = len(songs)
            num_unknown = num_songs - sum(count.num_files for count in counts)
            note = ""

            if by_people:
                # As the albums and the songs: how many people want them
                counts.sort(key=lambda count: -len(count.usernames))

            maximum = len(counts[0].usernames) if counts and by_people else counts[0].num_files if counts else 1

            if num_unknown and kind == "artist":
                note = ngettext("%(num)s file without an artist tag", "%(num)s files without an artist tag",
                                num_unknown) % {"num": humanize(num_unknown)}
            elif num_unknown:
                note = _("%s without a genre tag") % format_percent(num_unknown, num_songs)

            rows = []

            for count in counts:
                files_text = format_files(count.num_files)
                users_text = format_users(len(count.usernames))

                if by_people:
                    value = users_text
                    detail = f"{files_text} · {human_size(count.num_bytes)}"
                elif kind == "artist":
                    value = files_text
                    detail = f"{human_size(count.num_bytes)} · {users_text}"
                else:
                    value = format_percent(count.num_files, num_songs)
                    detail = f"{files_text} · {users_text}"

                rows.append(Row(count.key, count.key,
                                (len(count.usernames) if by_people else count.num_files) / maximum, value,
                                self._join_tooltip(detail, is_selected=self.filters.get(kind) == count.key)))

            if self._is_down:
                rows, note = self._get_repeated(kind, rows, counts, note)

            self._show_rows(kind, rows, note)

        self._fill_new_artists()
        self._fill_loose_songs()
        self._fill_albums()
        self._fill_decades()

    def _get_repeated(self, kind, rows, counts, note=""):
        """Of your downloads, only what you took two files or more of: bars that are all of one file compare nothing.
        The others are said in one line, before the note of what isn't known."""

        single = {count.key for count in counts if count.num_files == 1} - {self.filters.get(kind)}
        repeated = [row for row in rows if row.key not in single]

        if single:
            text = ngettext("and %(num)s more with 1 file", "and %(num)s more with 1 file",
                            len(single)) if repeated else ngettext(
                                "%(num)s with 1 file", "%(num)s with 1 file each", len(single))
            note = "\n".join(line for line in (text % {"num": humanize(len(single))}, note) if line)

        return repeated, note

    def _fill_new_artists(self):
        """The artists that weren't there before, the last one first."""

        counts = self.statistics.get_new_artists(self.counts["artist"].values(), self.period)
        genres = self.statistics.main_genres
        rows = [
            Row(count.key, count.key, 0, format_days_ago(
                self.statistics.artist_first_days[count.key], self.period.today.toordinal()),
                self._join_tooltip(f"{human_size(count.num_bytes)} · {format_users(len(count.usernames))}",
                                   is_selected=self.filters.get("artist") == count.key),
                second_line=" · ".join(text for text in (
                    genres.get(count.key), format_files(count.num_files)) if text))
            for count in counts
        ]

        if rows or self.filters:
            title = _("New artists")
        else:
            # An empty card says less than who the last ones were
            title = _("Latest new artists")
            rows = [Row(artist, artist, 0, format_days_ago(
                self.statistics.artist_first_days[artist], self.period.today.toordinal()),
                second_line=genres.get(artist, ""), is_inert=True)
                for artist in self.statistics.get_last_new_artists(self.period)]

        self.board.cards["new_artists"].set_titles(title, _("New artists"))

        if rows:
            self.lists["new_artist"].set_rows(rows, self.filters.get("artist"))
        else:
            self.lists["new_artist"].show_text(self._get_nothing_text(_("No new artists in this period.")))

    def _get_song_artist(self, song):
        return next((transfer.artist for transfer in self._transfers if transfer.song == song), None)

    def _fill_loose_songs(self):
        """What others take one by one, by how many people."""

        if not self._is_up:
            return

        selected = self.filters.get("song")
        loose = self.statistics.select_loose_songs(
            self._select("song" if selected is not None else None), self._transfers)
        counts = sorted(count_by(loose, "song"), key=lambda count: (
            -len(count.usernames), -count.num_files, count.key))
        artists = {transfer.song: transfer.artist for transfer in loose}
        rows = []

        for count in counts:
            artist = artists[count.key] or ""
            num_users = len(count.usernames)
            rows.append(Row(
                count.key, self.statistics.get_song_title(count.key, artist), num_users / len(counts[0].usernames),
                format_users(num_users),
                self._join_tooltip(f"{format_files(count.num_files)} · {human_size(count.num_bytes)}",
                                   is_selected=selected == count.key),
                detail=artist, can_cut_detail=True))

        self._show_rows("song", rows, nothing_text=_("Nobody has taken a song on its own: only whole albums."))

    def _fill_decades(self):
        """By the year of the tags, the ones with more files first, as in the other lists."""

        selected = self.filters.get("decade")
        counts = self._count("decade")
        known = [count for count in counts if count.key is not None]
        num_songs = sum(1 for transfer in self._select("decade" if selected is not None else None) if transfer.is_song)
        num_unknown = num_songs - sum(count.num_files for count in known)
        note = _("%s without a year") % format_percent(num_unknown, num_songs) if known and num_unknown else ""
        maximum = known[0].num_files if known else 1
        rows = [
            Row(count.key, format_decade(count.key), count.num_files / maximum,
                format_percent(count.num_files, num_songs),
                self._join_tooltip(
                    f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
                    is_selected=selected == count.key))
            for count in known
        ]
        self._show_rows("decade", rows, note, nothing_text=_("No file says its year in its tags."))

    def _fill_albums(self):

        if not self._is_down:
            counts = self.statistics.sort_albums(self._count("album"))
            items = [self._get_album_item(count) for count in counts]
            nothing_text = _("No file says in its tags what album it's from.")
        else:
            items = self._get_latest_items(self._select())
            nothing_text = _("No songs in this period.")

        if not items:
            self.shelf.show_text(self._get_nothing_text(nothing_text))
            return

        if any(kind != "album" for kind in self.filters):
            # A filter can leave two or three albums in a row of nine: the others go after them, paler, as the other
            # genres or countries in their lists
            if not self._is_down:
                outside_counts = [count for count in count_by(self._transfers, "album")
                                  if count.key not in self.counts["album"]]
                self.counts["album"].update((count.key, count) for count in outside_counts)
                outside = [self._get_album_item(count) for count in self.statistics.sort_albums(outside_counts)]
            else:
                shown = {item.key for item in items}
                outside = [item for item in self._get_latest_items(self._transfers) if item.key not in shown]

            items += [item._replace(is_outside=True) for item in outside]

        self.shelf.set_items(items, self.filters.get("album"))

    def _get_latest_items(self, transfers):
        """The songs and the albums you downloaded, together: whoever takes songs from here and there has no albums."""

        today = self.period.today.toordinal()
        items = []

        for kind, key, transfer, num_files in self.statistics.get_latest(transfers, self._transfers):
            day = format_days_ago(transfer.day, today)

            if kind == "song":
                title = self.statistics.get_song_title(key, transfer.artist)
                items.append(AlbumItem(
                    key=(kind, key), album=LooseSong(title, transfer.artist or "", (os.path.dirname(key),), key),
                    title=title, artist=transfer.artist or "", value=day,
                    tooltip="\n".join((transfer.username, _("Open the song"))), initial=transfer.artist or title))
                continue

            album = self._find_moved((kind, key), self.statistics.albums[key])
            items.append(AlbumItem(
                key=(kind, key), album=album, title=album.title,
                artist=VARIOUS if album.is_compilation else album.artist,
                value=f"{day} · {format_files(num_files)}",
                tooltip="\n".join((*([_("Various artists")] if album.is_compilation else []), transfer.username,
                                   _("Open the folder"))), initial=album.artist or album.title))

        return items

    def _find_moved(self, key, album):
        """A download that you have put with the rest of your music: where it is now, for its cover and to open it."""

        if os.path.exists(encode_path(album.file_path)):
            return album

        found = self.own_profile.collection_page.find_same_album(album)

        if found is None:
            return album

        if self._moved_paths.get(key) != found.file_path:
            # Its cover may have been looked for where it was
            self._moved_paths[key] = found.file_path
            self.covers.forget(key)

        return album._replace(folder_paths=found.folder_paths, file_path=found.file_path)

    def _get_nothing_text(self, text=None):
        return text if text and not self.filters else _("Nothing with this filter.")

    def _show_rows(self, kind, rows, note="", nothing_text=None):

        if rows:
            self.lists[kind].set_rows(rows, self.filters.get(kind), note)
        else:
            # On its own, the note is the text of an empty card, at the same height as in the card beside it
            self.lists[kind].show_text(note or self._get_nothing_text(nothing_text))

    def _get_album_item(self, count):

        album = self.statistics.albums[count.key]
        # Uploads: how many people took it. Downloads: when
        texts = [format_users(len(count.usernames)), format_files(count.num_files)]

        if self._is_down:
            texts = [format_days_ago(max(count.days), self.period.today.toordinal()), texts[1]]

        return AlbumItem(
            key=count.key, album=album, title=album.title,
            artist=VARIOUS if album.is_compilation else album.artist, value=texts[0],
            tooltip=self._join_tooltip(_("Various artists") if album.is_compilation else "",
                                       f"{texts[1]} · {human_size(count.num_bytes)}",
                                       is_selected=self.filters.get("album") == count.key))

    def _fill_users(self):

        counts = self._count("username")
        maximum = counts[0].num_files if counts else 1
        countries = {transfer.username: transfer.country
                     for transfer in self._select("username" if "username" in self.filters else None)}
        artists = {}

        if not self._is_up:
            # Whoever has what you like: what of theirs you like
            for transfer in self._select("username" if "username" in self.filters else None):
                if transfer.artist:
                    artists.setdefault(transfer.username, Counter())[transfer.artist] += 1

        rows = [
            Row(count.key, count.key, count.num_files / maximum, format_files(count.num_files),
                self._join_tooltip(" · ".join(text for text in (
                    get_country_name(countries[count.key]) if countries[count.key] else "",
                    human_size(count.num_bytes), format_days(len(count.days))) if text),
                    is_selected=self.filters.get("username") == count.key),
                username=count.key, country=countries[count.key],
                second_line="" if self._is_up else ", ".join(
                    artist for artist, _number in artists.get(count.key, Counter()).most_common(3)
                ) or human_size(count.num_bytes))
            for count in counts
        ]
        self._show_rows("username", *((rows,) if self._is_up else self._get_repeated("username", rows, counts)))

    def _fill_countries(self):

        counts = self._count("country")
        total = sum(count.num_files for count in counts)
        known = [count for count in counts if count.key is not None]
        num_unknown = total - sum(count.num_files for count in known)
        maximum = known[0].num_files if known else 1
        self._num_country_files = total
        self.country_arrows.set_country(
            self.filters.get("country"), [count.key for count in known])
        rows = [
            Row(count.key, get_country_name(count.key), count.num_files / maximum,
                format_percent(count.num_files, total),
                self._join_tooltip(f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
                                   is_selected=self.filters.get("country") == count.key),
                country=count.key)
            for count in known
        ]
        note = _("%s with no known country") % format_percent(num_unknown, total) if known and num_unknown else ""
        self._show_rows("country", rows, note, nothing_text=_(
            "No countries yet: they show up as Soulseek tells us where people connect from."))

        if self.map is not None:
            self.map.set_values({count.key: count.num_files for count in known}, self.filters.get("country"))
            self.map_legend.set_maximum(known[0].num_files if known else 0)

            self.world_progress.set_countries(
                self.statistics.get_world_countries(), self.period.today, self._is_up)
            self.map.update_property([Gtk.AccessibleProperty.LABEL], [self.board.cards["map"].title])

    def _get_country_tooltip(self, code):

        count = self.counts["country"].get(code)

        if count is None:
            return get_country_name(code)

        return self._join_tooltip(
            f"{get_country_name(code)} · {format_percent(count.num_files, self._num_country_files)}",
            f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
            is_selected=self.filters.get("country") == code)

    def _fill_formats(self):

        counts = self._count("format")

        if not self._is_up:
            # The cover that comes with an album isn't a format you like
            songs = {transfer.format for transfer in self._transfers if transfer.is_song}
            counts = [count for count in counts if count.key in songs]

        total = sum(count.num_files for count in counts)
        rows = [
            Row(count.key, format_format(count.key, self.statistics.with_bits), count.num_files / counts[0].num_files,
                format_percent(count.num_files, total),
                self._join_tooltip(f"{format_files(count.num_files)} · {human_size(count.num_bytes)} · "
                                   f"{format_users(len(count.usernames))}",
                                   is_selected=self.filters.get("format") == count.key))
            for count in counts
        ]
        self._show_rows("format", rows)

    def _fill_activity(self):
        """How much there has been and when, of what the page is filtered by."""

        transfers = self._select()
        total = get_total(transfers)

        facts = [Fact(
            "sd-arrow-upload-symbolic" if self._is_up else "sd-arrow-download-symbolic", _("In total"),
            format_files(total.num_files), f"{human_size(total.num_bytes)} · {format_users(len(total.usernames))}")]

        if transfers:
            record = count_by(transfers, "day")[0]
            year = date.fromordinal(record.key).year
            text = format_files(record.num_files)

            if year != self.period.today.year:
                text = f"{text} · {year}"

            facts.append(Fact(
                "sd-fl-calendar-star-symbolic", _("Best day"), format_long_day(record.key), text,
                short=(format_day(record.key), text)))
            moments = {}

            for transfer in transfers:
                moments.setdefault((transfer.weekday, transfer.hours), []).append(transfer)

            totals = {moment: get_total(found) for moment, found in moments.items()}
            weekday, hours = max(totals, key=lambda moment: totals[moment].num_files)
            amount = format_files(totals[weekday, hours].num_files)
            # Of every week together, not of one day
            facts.append(Fact(
                "sd-fl-calendar-clock-symbolic", _("When they download most") if self._is_up
                else _("When you download most"),
                format_weekly_moment(weekday, hours * 2),
                _("%(amount)s, from %(start)s:00 to %(end)s:00") % {
                    "amount": amount, "start": hours * 2, "end": hours * 2 + 2},
                short=(format_weekly_moment(weekday, hours * 2, is_short=True), f"{amount} · {format_hours(hours)}")))

        if self._is_up:
            # Others deny you a file for their own reasons, and Soulseek doesn't count them
            facts.append(self._get_denied_fact())

        self.activity.set_facts([FactStrip.create_tile(fact) for fact in facts])
        self.board.queue_resize()

    def _get_denied_fact(self):

        reasons = count_refused(self.source.get_rows("up", self.period), self.filters, get_user_country)

        if reasons is None:
            return Fact("sd-prohibited-symbolic", _("Denied files"), "\u2013", _("It can't be filtered by this"))

        lines = get_refused_lines(reasons)
        num_refused = sum(reasons.values())
        # History knows who asked, but not from where
        can_open = bool(num_refused) and ("username" in self.filters or "country" not in self.filters)
        return Fact(
            "sd-prohibited-symbolic", _("Denied files"), humanize(num_refused), lines[0] if lines else "",
            self.own_profile.show_denied if can_open else None, "\n".join(lines) if len(lines) > 1 else None)
