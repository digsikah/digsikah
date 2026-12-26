# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Statistics: a board of cards about what others download from you, or what you download. All of it can be clicked,
and then the whole page shows only that: an artist, a day, a country… A right click opens the menu of the thing."""

from collections import Counter
from datetime import date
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
from pynicotine.gtkgui.sdstatsdata import CoverLoader
from pynicotine.gtkgui.sdstatsdata import format_artists
from pynicotine.gtkgui.sdstatsdata import format_day
from pynicotine.gtkgui.sdstatsdata import format_days
from pynicotine.gtkgui.sdstatsdata import format_decade
from pynicotine.gtkgui.sdstatsdata import format_files
from pynicotine.gtkgui.sdstatsdata import format_format
from pynicotine.gtkgui.sdstatsdata import format_hours
from pynicotine.gtkgui.sdstatsdata import format_month
from pynicotine.gtkgui.sdstatsdata import format_short_day
from pynicotine.gtkgui.sdstatsdata import format_users
from pynicotine.gtkgui.sdstatsdata import get_country_name
from pynicotine.gtkgui.sdstatsdata import get_user_country
from pynicotine.gtkgui.widgets import sdworldmap
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdboard import GAP
from pynicotine.gtkgui.widgets.sdboard import HEADER_HEIGHT
from pynicotine.gtkgui.widgets.sdboard import Board
from pynicotine.gtkgui.widgets.sdboard import BoardCard
from pynicotine.gtkgui.widgets.sdboard import CardShape
from pynicotine.gtkgui.widgets.sdboard import keep_page_scrolling
from pynicotine.gtkgui.widgets.sdcharts import Bar
from pynicotine.gtkgui.widgets.sdcharts import BarChart
from pynicotine.gtkgui.widgets.sdcharts import FadingScroll
from pynicotine.gtkgui.widgets.sdcharts import Glide
from pynicotine.gtkgui.widgets.sdcharts import HourGrid
from pynicotine.gtkgui.widgets.sdcharts import Meter
from pynicotine.gtkgui.widgets.sdcharts import SplitBar
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sdfade import fade_in
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdworldmap import WorldMap
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.sddates import format_days_ago
from pynicotine.sddates import get_month_name
from pynicotine.sddates import get_short_weekday_name
from pynicotine.sddates import get_weekday_in_sentence
from pynicotine.sddates import get_weekday_name
from pynicotine.sdstats import count_by
from pynicotine.sdstats import count_refused
from pynicotine.sdstats import format_percent
from pynicotine.sdstats import get_change
from pynicotine.sdstats import get_song_title
from pynicotine.sdstats import get_total
from pynicotine.utils import human_percent
from pynicotine.utils import human_size
from pynicotine.utils import humanize


def set_css_class(widget, css_class, is_set):

    if is_set:
        add_css_class(widget, css_class)
    else:
        remove_css_class(widget, css_class)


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


class RowCell(Gtk.Box):
    """A row of a list, the same in Statistics and in your profile: name, thin bar and value, with the picture of a
    user or the flag of a country."""

    __gtype_name__ = "SdStatsRow"

    def __init__(self, is_tall=False):

        super().__init__(spacing=12)
        add_css_class(self, "sd-stats-row")
        self.is_tall = is_tall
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
        self.ban_mark = Gtk.Image(icon_name="sd-prohibited-symbolic", valign=Gtk.Align.CENTER, visible=False)
        self.ban_mark.sd_username = None
        add_css_class(self.ban_mark, "sd-banned-mark")
        name_box.append(self.ban_mark)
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
        self.append(self.note_label)

    def show_note(self, text):

        self.row = None

        for widget in (self.avatar.widget, self.leading_flag, self.middle):
            widget.set_visible(False)

        self.note_label.set_visible(True)
        self.note_label.set_label(text)
        self.set_tooltip_text(None)
        self.ban_mark.sd_username = None

        for css_class in ("sd-on", "sd-dim"):
            remove_css_class(self, css_class)

    def show_row(self, row, start=None):
        """start: the fraction its bar comes from, or None to paint it at once."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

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
        self.meter.set_visible(not row.second_line)
        self.meter.set_fraction(row.fraction, start=row.fraction if start is None else start)
        self.set_tooltip_text(row.tooltip or None)

        self.avatar.widget.set_visible(is_user)
        self.leading_flag.set_visible(not is_user and row.country is not None)
        self.flag.set_visible(is_user and row.country is not None)
        self.ban_mark.sd_username = row.username

        if is_user:
            self.avatar.set_username(row.username)
            update_banned_mark(self.ban_mark, row.username)
        else:
            self.ban_mark.set_visible(False)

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

    def __init__(self, on_click, on_menu, is_tall=False, on_hover=None, ban_marks=None):
        """on_click(key); on_menu(widget, row, pos_x, pos_y) → whether there is a menu; on_hover(row or None)."""

        super().__init__(vexpand=True, hexpand=True)
        self.on_click = on_click
        self.on_menu = on_menu
        self.on_hover = on_hover
        self.is_tall = is_tall
        self.ban_marks = ban_marks
        self.rows = []
        self.note = ""
        self.selected = None
        self._fractions = {}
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
        text_box.append(readable_text(self.text_label))
        self.add_named(text_box, "text")
        self.add_named(create_reading_notice(), "reading")

    def set_card_size(self, width, _height):

        num_columns = max(1, round(width / get_ui_scale() / self.COLUMN_WIDTH))

        if num_columns != self.view.get_max_columns():
            self.view.set_max_columns(num_columns)
            self.view.set_min_columns(num_columns)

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
                self._show_cell(cell, list_item.get_position())
        else:
            show_from_start(self.view, self.model, self.scrolled.get_vadjustment(), len(rows) + bool(note))

        self._fractions = {row.key: row.fraction for row in rows}

        if selected is not None:
            GLib.idle_add(self._show_selected)

    def _show_selected(self):

        position = next((index for index, row in enumerate(self.rows) if row.key == self.selected), None)

        if position is not None and hasattr(self.view, "scroll_to"):
            self.view.scroll_to(position, Gtk.ListScrollFlags.NONE, None)

        return GLib.SOURCE_REMOVE

    def _show_cell(self, cell, position):

        if position >= len(self.rows):
            cell.show_note(self.note)
            return

        row = self.rows[position]
        cell.show_row(row, start=self._fractions.get(row.key, 0) if self._fractions else 0)
        cell.set_state(row.key == self.selected, self.selected is not None and row.key != self.selected)

    def _on_setup(self, _factory, list_item):

        cell = RowCell(self.is_tall)
        list_item.set_child(cell)
        add_context_click(cell, lambda pos_x, pos_y: cell.row is not None and self.on_menu(
            cell, cell.row, pos_x, pos_y))

        if self.ban_marks is not None:
            self.ban_marks.append(cell.ban_mark)

        if self.on_hover is not None:
            motion = Gtk.EventControllerMotion()
            motion.connect("enter", lambda *_args: self.on_hover(cell.row))
            motion.connect("leave", lambda *_args: self.on_hover(None))
            cell.add_controller(motion)

    def _on_bind(self, _factory, list_item):

        cell = list_item.get_child()
        position = list_item.get_position()
        is_active = position < len(self.rows) and not self.rows[position].is_inert
        list_item.set_activatable(is_active)
        list_item.set_focusable(is_active)
        self._cells.add((cell, list_item))

        if position < len(self.rows):
            list_item.set_accessible_label(f"{self.rows[position].name}, {self.rows[position].value}")

        self._show_cell(cell, position)

    def _on_unbind(self, _factory, list_item):
        self._cells.discard((list_item.get_child(), list_item))

    def _on_activate(self, _view, position):

        if position < len(self.rows):
            self.on_click(self.rows[position].key)


class FittingRows(Gtk.Widget):
    """Rows one under the other: as many as fit, and never fewer than min_rows. What a card gets when the one beside it
    is taller is filled with more rows, not with a hole, and what isn't enough for one more is shared among them."""

    __gtype_name__ = "SdStatsFittingRows"

    MAX_EXTRA_HEIGHT = 16  # of a row: with few rows in a tall card, they'd be too far apart

    def __init__(self, row_height, min_rows):

        super().__init__(overflow=Gtk.Overflow.HIDDEN, hexpand=True, vexpand=True)
        self.row_height = row_height
        self.min_rows = min_rows

    def append(self, row):
        row.set_parent(self)

    def _get_rows(self):

        row = self.get_first_child()

        while row is not None:
            yield row
            row = row.get_next_sibling()

    def do_measure(self, orientation, _for_size):

        rows = list(self._get_rows())

        if orientation == Gtk.Orientation.VERTICAL:
            height = round(self.row_height * get_ui_scale()) * min(len(rows), self.min_rows)
            return height, height, -1, -1

        widths = [row.measure(Gtk.Orientation.HORIZONTAL, -1)[:2] for row in rows] or [(0, 0)]
        return max(width[0] for width in widths), max(width[1] for width in widths), -1, -1

    def do_size_allocate(self, width, height, _baseline):

        rows = list(self._get_rows())
        row_height = round(self.row_height * get_ui_scale())
        num_visible = min(len(rows), height // row_height)

        if num_visible:
            row_height = min(height // num_visible, row_height + round(self.MAX_EXTRA_HEIGHT * get_ui_scale()))

        for index, row in enumerate(rows):
            top = index * row_height
            row.measure(Gtk.Orientation.VERTICAL, width)
            row.set_child_visible(index < num_visible)
            row.allocate(width, row_height, -1, Gsk.Transform().translate(Graphene.Point().init(0, top)))

    def do_dispose(self):

        for row in list(self._get_rows()):
            row.unparent()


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


class Cover(Gtk.Widget):
    """The cover of an album, square, or a grey tile with a disc when it has none."""

    __gtype_name__ = "SdStatsCover"

    def __init__(self, size=0, is_backdrop=False):
        """size 0: as large as it's given. is_backdrop: the blurred image, behind the album that stands out."""

        super().__init__(overflow=Gtk.Overflow.HIDDEN, can_target=False,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.size = size
        self.is_backdrop = is_backdrop
        self.can_shrink = False  # in columns of the same width, that must not keep the window from getting narrower
        self.key = None
        self.picture = None
        self.icon = None
        add_css_class(self, "sd-stats-backdrop" if is_backdrop else "sd-stats-cover")

        if not is_backdrop:
            self.icon = Gtk.Image(icon_name="sd-fl-album-symbolic", halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            self.icon.set_parent(self)

    def show_album(self, key, album, loader):

        if key == self.key:
            return

        self.key = key
        self._set_texture(None)

        def on_read(textures):
            if self.key == key:
                self._set_texture(textures[int(self.is_backdrop)] if textures else None)

        loader.get(key, album, on_read)

    def clear(self):
        self.key = None
        self._set_texture(None)

    def set_size(self, size):

        if size != self.size:
            self.size = size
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
        self._show_icon(fade_in(picture, ("statistics", self.is_backdrop, self.key), on_whole))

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
            self.icon.allocate(width, height, -1, None)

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


class AlbumItem(NamedTuple):
    key: tuple
    album: object
    title: str
    artist: str
    value: str
    tooltip: str
    is_outside: bool = False  # not in what the page is filtered by: after the others, paler


class AlbumCell(Gtk.Box):

    __gtype_name__ = "SdStatsAlbum"

    def __init__(self, size):

        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(self, "sd-stats-album")
        self.item = None
        self.cover = Cover(size)
        self.cover.set_margin_bottom(6)
        self.append(self.cover)
        self.labels = [new_label(), new_label(css_classes=("sd-t2", "sd-small")),
                       new_label(css_classes=("sd-t2", "sd-small"))]

        for label in self.labels:
            # As wide as the cover, never more
            label.set_max_width_chars(1)
            label.set_hexpand(True)
            self.append(label)

    def show_item(self, item, loader, is_selected, is_dimmed):

        self.item = item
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
        text_box.append(readable_text(self.text_label))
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
        return round((HEADER_HEIGHT + 2 * 12 + 2 + cls.get_cover_size(width) + cls.TEXTS_HEIGHT) * get_ui_scale())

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


class FormatShare(Gtk.Box):
    """How much of each format there is: a bar shared out and, under it, what each colour is. The least usual ones go
    together."""

    __gtype_name__ = "SdStatsFormats"

    MAX_PARTS = 5

    def __init__(self, on_click):

        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(self, "sd-stats-formats")
        self.on_click = on_click
        self.bar = SplitBar()
        self.append(self.bar)
        self.legend = Gtk.Box(spacing=8)
        self.append(self.legend)
        self.text_label = new_label(_("Nothing with this filter."), css_classes=("sd-t2",))
        self.append(self.text_label)

    @classmethod
    def join(cls, counts):
        """[(key, counts)]: a part for each format, and the ones that don't fit in the last one, without a key."""

        if len(counts) <= cls.MAX_PARTS:
            return [(count.key, (count,)) for count in counts]

        num_alone = cls.MAX_PARTS - 1
        return [(count.key, (count,)) for count in counts[:num_alone]] + [(None, tuple(counts[num_alone:]))]

    def set_counts(self, counts, with_bits, selected=None):

        for widget, is_shown in ((self.bar, bool(counts)), (self.legend, bool(counts)), (self.text_label, not counts)):
            widget.set_visible(is_shown)

        clear_box(self.legend)
        total = sum(count.num_files for count in counts)
        pieces = []

        for index, (key, found) in enumerate(self.join(counts)):
            num_files = sum(count.num_files for count in found)
            num_bytes = sum(count.num_bytes for count in found)
            usernames = set().union(*(count.usernames for count in found))
            name = _("Others") if key is None else format_format(key, with_bits)
            colour = "sd-part-others" if key is None else f"sd-part-{index}"
            lines = [f"{name}: {format_percent(num_files, total)}",
                     f"{format_files(num_files)} · {human_size(num_bytes)} · {format_users(len(usernames))}"]

            if key is None:
                lines.append(", ".join(format_format(count.key, with_bits) for count in found))
            elif key != selected:
                lines.append(_("Click to see only this"))

            tooltip = "\n".join(lines)
            is_dimmed = selected is not None and key != selected
            piece = Gtk.Box(tooltip_text=tooltip)
            add_css_class(piece, colour)
            set_css_class(piece, "sd-dim", is_dimmed)
            pieces.append((piece, num_files / total))

            content = Gtk.Box(spacing=8)
            mark = Gtk.Box(valign=Gtk.Align.CENTER)
            add_css_class(mark, "sd-stats-mark")
            add_css_class(mark, colour)
            content.append(mark)
            content.append(new_label(name))
            content.append(new_label(format_percent(num_files, total), css_classes=("sd-t2",), ellipsize=False))

            if key is None:
                # Not one thing to filter by: it only says which ones they are
                item = Gtk.Box()
                item.append(content)
            else:
                item = Gtk.Button(child=content)
                add_css_class(item, "flat")
                item.connect("clicked", lambda _button, key=key: self.on_click(key))
                click = Gtk.GestureClick()
                click.connect("released", lambda *_args, key=key: self.on_click(key))
                piece.add_controller(click)

            item.set_tooltip_text(tooltip)
            add_css_class(item, "sd-stats-part")
            set_css_class(item, "sd-on", selected is not None and key == selected)
            set_css_class(item, "sd-dim", is_dimmed)
            self.legend.append(item)

        self.bar.set_pieces(pieces)


class Fact(NamedTuple):
    """Something curious: "Oldest album / Kind of Blue / Miles Davis · 1959"."""

    art: object                       # a widget, or the name of an icon
    caption: str
    title: str
    text: str
    on_click: object = None           # None: it only says something
    username: "str | None" = None     # with the menu of a user
    album: "AlbumItem | None" = None  # with the menu of an album


class FactStrip(Gtk.Box):
    """The curious things side by side, or two by two in a narrow window."""

    __gtype_name__ = "SdStatsFacts"

    MIN_TILE_WIDTH = 172
    ROW_HEIGHT = 80
    MAX_FACTS = 4

    def __init__(self):
        super().__init__()
        self.width = 0
        self.grid = None

    def get_card_height(self, width):

        scale = get_ui_scale()
        num_facts = len(self.grid.tiles) if self.grid is not None else 1
        num_columns = num_facts if width / scale >= num_facts * self.MIN_TILE_WIDTH else max(1, num_facts // 2)
        return round(self.ROW_HEIGHT * scale) * -(-num_facts // num_columns)

    def set_card_size(self, width, _height):

        self.width = width / get_ui_scale()

        if self.grid is not None:
            self.grid.set_width(self.width)

    def set_facts(self, tiles):
        """The buttons or boxes made by create_tile()."""

        clear_box(self)
        self.grid = TileGrid(max(1, len(tiles)), min_tile_width=self.MIN_TILE_WIDTH)
        self.grid.set_hexpand(True)

        for tile in tiles:
            self.grid.add_tile(tile)

        if self.width:
            self.grid.set_width(self.width)

        self.append(self.grid)

    @staticmethod
    def create_tile(fact):
        """The tile, and the line of its title."""

        content = Gtk.Box(spacing=12)

        if isinstance(fact.art, str):
            art = Gtk.Image(icon_name=fact.art, valign=Gtk.Align.CENTER)
            add_css_class(art, "sd-stats-tile")
        else:
            art = fact.art
            art.set_valign(Gtk.Align.CENTER)

        content.append(art)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        texts.append(full_text_when_cut(new_label(fact.caption, css_classes=("sd-t2", "sd-small"))))
        line = Gtk.Box(spacing=8)
        line.append(full_text_when_cut(new_label(fact.title, css_classes=("sd-box-title",))))
        texts.append(line)
        texts.append(full_text_when_cut(new_label(fact.text, css_classes=("sd-t2", "sd-small"))))
        content.append(texts)

        if fact.on_click is None:
            tile = Gtk.Box()
            tile.append(content)
        else:
            tile = Gtk.Button(child=content)
            add_css_class(tile, "flat")
            tile.connect("clicked", lambda *_args: fact.on_click())

        add_css_class(tile, "sd-stats-fact")
        return tile, line


def get_change_texts(period, value, value_before):
    """How much more or less than before a period, in words, and what "before" is, for the tooltip."""

    tooltip = {
        "7": _("Compared with the 7 days before"), "30": _("Compared with the 30 days before"),
        "365": _("Compared with the same months a year before")
    }[period.period_id]
    change = get_change(value, value_before)

    if change is None:
        return _("None before"), tooltip

    if not change:
        return _("The same as before"), tooltip

    text = _("%s more than before") if change > 0 else _("%s less than before")
    return text % human_percent(abs(change)), tooltip


def get_refused_lines(reasons):
    """Why requests were denied, {reason: number}, in words: most are from users who don't share, not from the lock."""

    lines = []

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


class StatisticsPage:

    METRICS = ("files", "data", "users", "artists")
    MIN_MAP_CARD_WIDTH = 560
    GROUPS = ("music", "users", "facts", "tastes", "days", "formats")
    CARDS = {
        "albums": CardShape("music", span=2),
        "artists": CardShape("music"),
        "songs": CardShape("music"),
        "map": CardShape("users", span=3, height=344),
        "users": CardShape("users", height=344),
        "facts": CardShape("facts", span=4, has_header=False),
        "genres": CardShape("tastes", span=2),
        "decades": CardShape("tastes"),
        "new_artists": CardShape("tastes"),
        "days": CardShape("days", span=3, has_header=False),
        "hours": CardShape("days"),
        "formats": CardShape("formats", span=3, height=104),
        "denied": CardShape("formats", height=104)
    }
    FORMATS_ALONE = CardShape("formats", span=4, height=60, has_header=False)

    def __init__(self, own_profile):

        self.own_profile = own_profile
        self.source = own_profile.source
        self.filters = {}
        self.metric = "files"
        self.covers = CoverLoader()
        self.period = None
        self.statistics = None
        self.counts = {}   # kind: {key: Count}, for the tooltips and the menus
        self._selected_transfers = {}
        self._fact_mark = None

        self.widget = Gtk.Overlay(hexpand=True, vexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.dates_label = new_label(css_classes=("sd-t2", "sd-stats-dates"))
        content.append(self.dates_label)
        self.board = Board(self.GROUPS, self._on_board_changed, self._on_card_hidden)
        content.append(self.board)
        self.all_hidden_label = new_label(_("All the cards are hidden. Choose which ones to show with “Customize”."),
                                          css_classes=("sd-t2",), wrap=True)
        content.append(readable_text(self.all_hidden_label))
        self.empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False)
        add_css_class(self.empty_box, "sd-card")
        add_css_class(self.empty_box, "sd-stats-empty")
        content.append(self.empty_box)
        self.content = content

        self._create_cards()
        options = config.sections["souldigger"]
        order = options["stats_board_order"]

        if any(card_id not in self.CARDS for card_id in order):
            # Of a board with other cards, that were placed in another way
            order = []

        self.board.set_state(order, options["stats_board_hidden"])

        self.scrolled = Gtk.ScrolledWindow(child=own_profile.clamp(
            AdaptiveWidth(content, 480, lambda _width: GLib.SOURCE_REMOVE)),
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        keep_page_scrolling(self.scrolled)
        self.widget.set_child(self.scrolled)
        self._create_filter_bar()

    # Pieces #

    def _create_cards(self):

        self.lists = {
            "artist": RowList(lambda key: self.toggle("artist", key), self._popup_row_menu),
            "new_artist": RowList(lambda key: self.toggle("artist", key), self._popup_row_menu, is_tall=True),
            "song": RowList(lambda key: self.toggle("song", key), self._popup_song_menu),
            "genre": RowList(lambda key: self.toggle("genre", key), self._popup_genre_menu),
            "decade": RowList(lambda key: self.toggle("decade", key), lambda *_args: False),
            "username": RowList(lambda key: self.toggle("username", key), self._popup_user_menu, is_tall=True,
                                on_hover=self._on_user_hovered, ban_marks=self.own_profile.stats_ban_marks),
            "country": RowList(lambda key: self.toggle("country", key), lambda *_args: False)
        }
        self.shelf = AlbumShelf(self._on_album_clicked, self._popup_album_menu, self.covers)
        self.facts = FactStrip()
        self.formats = FormatShare(lambda key: self.toggle("format", key))
        contents = {
            "albums": self.shelf, "artists": self.lists["artist"], "songs": self.lists["song"],
            "map": self._create_map(), "users": self.lists["username"], "facts": self.facts,
            "genres": self.lists["genre"], "decades": self.lists["decade"], "new_artists": self.lists["new_artist"],
            "days": self._create_days(), "hours": self._create_hours(),
            "formats": self.formats, "denied": self._create_denied()
        }
        heights = {"albums": AlbumShelf.get_card_height, "facts": self.facts.get_card_height}

        for card_id, shape in self.CARDS.items():
            self.board.add_card(BoardCard(card_id, shape, contents[card_id], get_height=heights.get(card_id)))

        cards = self.board.cards
        cards["albums"].extras.append(self.shelf.arrows)
        cards["map"].on_size_changed = self._on_map_size
        cards["map"].extras.append(self.countries_label)
        cards["denied"].extras.append(self.denied_link)

        for card_id in ("albums", "artists", "songs", "users", "facts", "genres", "decades", "new_artists"):
            cards[card_id].on_size_changed = contents[card_id].set_card_size

    def _create_map(self):
        """The map and, beside it, its countries."""

        box = Gtk.Box()
        self.map = None
        self.countries_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))

        if sdworldmap.IS_AVAILABLE:
            self.map = WorldMap(lambda code: self.toggle("country", code), self._get_country_tooltip)
            self.map.set_hexpand(True)
            self.map.set_margin_start(12)
            self.map.set_margin_end(12)
            self.map.set_margin_top(12)
            self.map.set_margin_bottom(12)
            box.append(self.map)
            add_css_class(self.lists["country"], "sd-stats-beside")

        box.append(self.lists["country"])
        return box

    def _on_map_size(self, width, height):
        """The list is as wide as a card of one column, so that its edge goes on with the ones above and below."""

        has_map = self.map is not None and width / get_ui_scale() >= self.MIN_MAP_CARD_WIDTH
        list_width = (width - 2 * round(GAP * get_ui_scale())) // 3 if has_map else width

        if self.map is not None:
            self.map.set_visible(has_map)
            set_css_class(self.lists["country"], "sd-stats-beside", has_map)

        self.lists["country"].set_hexpand(not has_map)
        self.lists["country"].set_size_request(list_width if has_map else -1, -1)
        self.lists["country"].set_card_size(list_width, height)

    def _create_days(self):
        """The four numbers, which choose what the bars under them count."""

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        tabs = Gtk.Box(homogeneous=True)
        box.append(tabs)
        self.metric_titles = {}
        self.metric_values = {}
        self.metric_glides = {}
        group = None

        for metric in self.METRICS:
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.metric_titles[metric] = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
            texts.append(self.metric_titles[metric])
            self.metric_values[metric] = value_label = new_label(css_classes=("sd-stats-number",))
            texts.append(value_label)
            format_value = human_size if metric == "data" else humanize
            self.metric_glides[metric] = Glide(
                value_label, lambda value, label=value_label, format_value=format_value: label.set_label(
                    format_value(round(value))))
            button = Gtk.ToggleButton(child=texts, group=group, active=group is None)
            add_css_class(button, "flat")
            add_css_class(button, "sd-stats-tab")
            button.connect("toggled", self._on_metric_toggled, metric)
            tabs.append(button)
            group = group or button

        heading = Gtk.Box(spacing=12, margin_start=16, margin_end=16, margin_top=12)
        self.days_label = new_label(css_classes=("sd-t2", "sd-small"))
        heading.append(self.days_label)
        self.average_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, hexpand=True)
        heading.append(self.average_label)
        box.append(heading)

        self.days_chart = BarChart(self._on_bucket_clicked, has_average=True)
        self.days_chart.set_margin_start(8)
        self.days_chart.set_margin_end(16)
        self.days_chart.set_margin_top(8)
        self.days_chart.set_margin_bottom(8)

        # The scale: without it, the bars don't say how much they are
        scale = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=16, margin_bottom=BarChart.AXIS_HEIGHT)
        self.days_scale_label = new_label(xalign=1, css_classes=("sd-t2", "sd-small"), ellipsize=False)
        scale.append(self.days_scale_label)
        scale.append(Gtk.Box(vexpand=True))
        scale.append(new_label("0", xalign=1, css_classes=("sd-t2", "sd-small"), ellipsize=False))
        chart_box = Gtk.Box(vexpand=True)
        chart_box.append(scale)
        chart_box.append(self.days_chart)
        box.append(chart_box)
        return box

    def _create_hours(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.hour_grid = HourGrid([get_short_weekday_name(day) for day in range(HourGrid.NUM_DAYS)], self.toggle_hours)
        self.hour_grid.set_margin_start(16)
        self.hour_grid.set_margin_end(16)
        self.hour_grid.set_margin_top(12)
        self.hour_grid.set_margin_bottom(4)
        box.append(self.hour_grid)
        scale = HourGrid.create_scale(_("Less"), _("More"))
        scale.set_margin_end(16)
        scale.set_margin_bottom(12)
        box.append(scale)
        return box

    def _create_denied(self):

        box = Gtk.Box(spacing=8, margin_start=16, margin_end=16)
        self.denied_number_label = new_label(css_classes=("sd-stats-number",), ellipsize=False)
        self.denied_number_label.set_valign(Gtk.Align.BASELINE_CENTER)
        box.append(self.denied_number_label)
        self.denied_text_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        self.denied_text_label.set_valign(Gtk.Align.BASELINE_CENTER)
        box.append(self.denied_text_label)
        self.denied_box = box
        self.denied_link = self.own_profile.create_link(_("Show them"), self.own_profile.show_denied)
        self.denied_link.set_halign(Gtk.Align.END)
        self.denied_link.set_valign(Gtk.Align.CENTER)
        self.denied_link.set_hexpand(True)
        return box

    def _create_filter_bar(self):

        self.filter_box = Gtk.Box(spacing=8)
        add_css_class(self.filter_box, "sd-stats-filters")
        self.filter_revealer = Gtk.Revealer(child=self.filter_box, halign=Gtk.Align.CENTER, valign=Gtk.Align.END,
                                            transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                                            margin_bottom=16, visible=False)
        self.filter_revealer.connect("notify::child-revealed", self._on_filters_revealed)
        self.widget.add_overlay(self.filter_revealer)

    # Filters #

    def toggle(self, kind, value):

        if self.filters.get(kind) == value:
            del self.filters[kind]
        else:
            self.filters[kind] = value

        self._fill()

    def toggle_hours(self, day, hours):
        """Two hours of a day of the week: both things at once."""

        chosen = {"weekday": day, "hours": hours}

        if all(self.filters.get(kind) == value for kind, value in chosen.items()):
            for kind in chosen:
                del self.filters[kind]
        else:
            self.filters.update(chosen)

        self._fill()

    def _on_album_clicked(self, key):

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

        adjustment = self.scrolled.get_vadjustment()
        adjustment.set_value(0)

        if card_id is None or card_id in self.board.hidden:
            return

        started_at = monotonic()

        def on_tick(*_args):

            if monotonic() - started_at > 1:
                return GLib.SOURCE_REMOVE

            is_valid, bounds = self.board.cards[card_id].compute_bounds(self.content)

            if (not self.widget.get_mapped() or not is_valid or bounds.get_height() <= 0
                    or adjustment.get_upper() < bounds.get_y() + bounds.get_height()):
                return GLib.SOURCE_CONTINUE

            adjustment.set_value(bounds.get_y())
            return GLib.SOURCE_REMOVE

        self.widget.add_tick_callback(on_tick)

    def forget_period_filters(self):
        """A day, or being new, only mean something in their period."""

        for kind in ("day", "month", "new"):
            self.filters.pop(kind, None)

    def _on_bucket_clicked(self, key):
        self.toggle(self.period.bucket_kind, key)

    def _on_metric_toggled(self, button, metric):

        if not button.get_active():
            return

        self.metric = metric

        if self.period is not None:
            self._fill_days()

    def _on_user_hovered(self, row):

        if self.map is not None:
            self.map.set_highlighted(row.country if row is not None else None)

    def _get_filter_text(self, kind, value):

        if kind == "new":
            return _("New users") if self._is_up else _("New sources")

        if kind == "album":
            album = self.statistics.albums.get(value)
            return album.title if album is not None else value[0]

        if kind in {"artist", "genre", "username"}:
            return value

        if kind == "song":
            return get_song_title(value, self._get_song_artist(value))

        return {
            "country": get_country_name, "day": format_day, "month": format_month, "hours": format_hours,
            "weekday": get_weekday_name, "decade": format_decade,
            "format": lambda key: format_format(key, self.statistics.with_bits)
        }[kind](value)

    def _fill_filters(self):

        is_shown = bool(self.filters)

        if is_shown:
            clear_box(self.filter_box)
            self.filter_box.append(new_label(_("Only:"), css_classes=("sd-t2",), ellipsize=False))

            for kind, value in self.filters.items():
                text = self._get_filter_text(kind, value)
                chip = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER)
                add_css_class(chip, "sd-chip")
                add_css_class(chip, "sd-chip-removable")
                add_css_class(chip, "sd-stats-chip")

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
                button.connect("clicked", lambda _button, kind=kind: self.clear_filters(kind))
                chip.append(button)
                self.filter_box.append(chip)

            clear_button = Gtk.Button(label=_("Show everything"), valign=Gtk.Align.CENTER)
            clear_button.connect("clicked", lambda *_args: self.clear_filters())
            self.filter_box.append(clear_button)

            if "username" in self.filters:
                self._add_filter_command("sd-person-symbolic", _("Open their profile"), "sdstats.profile",
                                         self.filters["username"])

            if "artist" in self.filters:
                self._add_filter_command("sd-search-symbolic", _("Search for the artist"), "sdstats.search",
                                         self.filters["artist"])

            self.filter_revealer.set_visible(True)

        self.filter_revealer.set_reveal_child(is_shown)
        # The last cards can still be seen over the bar
        self.content.set_margin_bottom(64 if is_shown else 0)

    def _add_filter_command(self, icon_name, text, action, target):

        content = Gtk.Box(spacing=8)
        content.append(Gtk.Image(icon_name=icon_name))
        content.append(Gtk.Label(label=text))
        button = Gtk.Button(child=content, valign=Gtk.Align.CENTER, action_name=action,
                            action_target=GLib.Variant("s", target))
        self.filter_box.append(button)

    def _on_filters_revealed(self, revealer, _param):

        if not revealer.get_child_revealed() and not self.filters:
            revealer.set_visible(False)

    # Menus #

    def _popup_row_menu(self, widget, row, pos_x, pos_y):
        popup_menu_at(widget, self.own_profile.create_item_menu(row.key), pos_x, pos_y)
        return True

    def _popup_song_menu(self, widget, row, pos_x, pos_y):
        popup_menu_at(widget, self.own_profile.create_item_menu(
            f"{row.detail} {row.name}".strip()), pos_x, pos_y)
        return True

    def _popup_genre_menu(self, widget, row, pos_x, pos_y):
        popup_menu_at(widget, self.own_profile.create_genre_menu(row.key), pos_x, pos_y)
        return True

    def _popup_user_menu(self, widget, row, pos_x, pos_y):
        popup_person_menu(self.own_profile.users_view.window.application, widget, row.username, pos_x, pos_y)
        return True

    def _popup_album_menu(self, widget, item, pos_x, pos_y):

        count = self.counts.get("album", {}).get(item.key)
        usernames = sorted(count.usernames) if count is not None else []
        popup_menu_at(widget, self.own_profile.create_item_menu(
            f"{item.album.artist} {item.title}".strip(), users=usernames, is_up=self._is_up), pos_x, pos_y)
        return True

    # Board #

    def _on_board_changed(self):

        options = config.sections["souldigger"]
        options["stats_board_order"] = [] if self.board.is_default else list(self.board.order)
        options["stats_board_hidden"] = sorted(self.board.hidden)
        config.write_configuration()
        self._update_all_hidden()

    def _on_card_hidden(self, card):
        show_note(_("“%s” is hidden. You can bring it back in Customize.") % card.title, "sd-eye-off-symbolic")
        self.own_profile.customize_button.grab_focus()

    def _update_all_hidden(self):
        self.all_hidden_label.set_visible(self.board.get_visible() and not self.board.visible_order)

    def popup_customize(self, button):

        popover = Gtk.Popover(has_arrow=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        add_css_class(box, "sd-stats-customize")
        box.append(new_label(_("Cards to show"), css_classes=("sd-profile-card-title",)))
        checks = {}

        for card_id in self.board.order:
            if card_id in self.board.unavailable:
                continue

            checks[card_id] = check = Gtk.CheckButton(
                label=self.board.cards[card_id].title, active=card_id not in self.board.hidden)
            check.connect("toggled", self._on_card_toggled, card_id, lambda: update_reset())
            box.append(check)

        reset_button = Gtk.Button(label=_("Put it back as it was at first"), halign=Gtk.Align.START, margin_top=8)
        reset_button.connect("clicked", lambda *_args: (popover.popdown(), self.board.reset()))
        box.append(reset_button)

        def update_reset():
            reset_button.set_sensitive(not self.board.is_default or bool(self.board.hidden))

        update_reset()
        popover.set_child(box)
        popover.set_parent(button)
        popover.connect("closed", lambda widget: GLib.idle_add(widget.unparent))
        popover.popup()

    def _on_card_toggled(self, check, card_id, on_done):
        self.board.set_card_shown(card_id, check.get_active())
        on_done()

    # Filling #

    @property
    def _is_up(self):
        return self.own_profile.direction == "up"

    def refresh(self):
        """Another direction or period, or more tags read."""

        direction = self.own_profile.direction
        self.statistics = self.source.get_statistics(direction)
        self.period = self.source.get_period(self.own_profile.period)
        self._fill()

    def _select(self, skip=None):
        """The transfers of the period with the filters, except the one of the card they are for."""

        if skip not in self._selected_transfers:
            self._selected_transfers[skip] = self.statistics.select(
                self._transfers, self.filters, self.period, skip)

        return self._selected_transfers[skip]

    def _count(self, kind):

        counts = count_by(self._select(kind if kind in self.filters else None), kind)
        self.counts[kind] = {count.key: count for count in counts}
        return counts

    def _fill(self):

        self._selected_transfers = {}
        self._transfers = self.statistics.get_period_transfers(self.period)
        is_empty = not self._transfers

        for widget in (self.dates_label, self.board):
            widget.set_visible(not is_empty)

        self.empty_box.set_visible(is_empty)
        self.own_profile.customize_button.set_sensitive(not is_empty)
        self._update_all_hidden()

        if is_empty:
            self.filters.clear()
            self._fill_filters()
            self._fill_empty()
            return

        self._is_reading = self.source.is_reading(self.own_profile.direction, self.period)
        self._fill_titles()
        self._fill_filters()
        self._fill_dates()
        self._fill_metrics()
        self._fill_songs()
        self._fill_users()
        self._fill_countries()
        self._fill_days()
        self._fill_hours()
        self.formats.set_counts(self._count("format"), self.statistics.with_bits, self.filters.get("format"))
        self._fill_denied()
        self._fill_facts()

    def _fill_empty(self):

        clear_box(self.empty_box)
        self.own_profile.fill_empty_activity(self.empty_box, self._is_up, self.period, bool(self.statistics.transfers),
                                             self._show_all_time)

    def _show_all_time(self):
        self.own_profile.set_period("all")

    def _fill_titles(self):

        is_up = self._is_up
        titles = {
            "albums": (_("Albums they download most") if is_up else _("Albums you download most"), _("Albums")),
            "artists": (_("Artists they download most") if is_up else _("Artists you download most"), _("Artists")),
            "songs": (_("Songs they download most") if is_up else _("Songs on their own"), _("Songs")),
            "map": (_("Where they download from") if is_up else _("Where you download from"), _("Countries")),
            "users": (_("Who downloads most from you") if is_up else _("Who you download most from"), _("Users")),
            "facts": (_("Fun facts"), None),
            "genres": (_("Genres"), None),
            "decades": (_("Decades"), None),
            "new_artists": (_("New artists"), None),
            "days": (_("Month by month") if self.period.by_month else _("Day by day"), None),
            "hours": (_("At what times"), _("Hours")),
            "formats": (_("Formats"), None),
            "denied": (_("Denied requests"), _("Requests"))
        }

        for card_id, card in self.board.cards.items():
            card.set_titles(*titles[card_id])

        self.days_label.set_label(titles["days"][0])
        # Others deny you a file for their own reasons, and Soulseek doesn't count them
        self.board.set_unavailable(() if is_up else ("denied",))
        # Alone in its group, whose title says it all
        self.board.set_shape("formats", self.CARDS["formats"] if is_up else self.FORMATS_ALONE)

        num_countries = len({transfer.country for transfer in self._select() if transfer.country is not None})
        details = {
            "users": ngettext("%(num)s country", "%(num)s countries", num_countries) % {
                "num": humanize(num_countries)} if num_countries else "",
            "days": self._get_busiest_text()
        }

        for group_id, title in (
            ("music", _("Music")), ("users", _("Users and countries")), ("facts", _("Fun facts")),
            ("tastes", _("Musical tastes")), ("days", _("Days and hours")),
            ("formats", _("Formats and requests") if is_up else _("Formats"))
        ):
            self.board.groups[group_id].set_texts(title, details.get(group_id, ""))

    def _get_busiest_text(self):
        """The two hours of the week with most files."""

        found = Counter((transfer.weekday, transfer.hours) for transfer in self._select()).most_common(1)

        if not found:
            return ""

        (day, hours), _num_files = found[0]
        return _("Mostly %(weekday)s, %(hours)s") % {
            "weekday": get_weekday_in_sentence(day), "hours": format_hours(hours)}

    def _fill_dates(self):
        """What days the page is about, as "30 days" doesn't say which ones."""

        first_day = max(self.period.start, self.period.first_day or self.period.start)
        today = self.period.today
        texts = [format_month(day.year * 12 + day.month - 1) if self.period.by_month
                 else format_short_day(day.toordinal()) for day in (first_day, today)]
        self.dates_label.set_label(" – ".join(dict.fromkeys(texts)))

    def _fill_metrics(self):

        total = get_total(self._select())

        for metric, title in (
            ("files", _("Files uploaded") if self._is_up else _("Files downloaded")), ("data", _("Data")),
            ("users", _("Users")), ("artists", _("Artists"))
        ):
            self.metric_titles[metric].set_label(title)
            glide = self.metric_glides[metric]

            if metric == "artists" and self._is_reading:
                glide.go(0, animate=False)
                self.metric_values[metric].set_label("…")
                continue

            glide.go(self._get_metric(total, metric))
            # A value that stays the same doesn't move, and the label may still have the dots
            if not glide.is_moving:
                self.metric_values[metric].set_label((human_size if metric == "data" else humanize)(round(glide.value)))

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

            self._show_rows(kind, rows, note)

        self._fill_new_artists()
        self._fill_loose_songs()
        self._fill_albums()
        self._fill_decades()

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
                second_line=genres.get(artist, "\u2013"), is_inert=True)
                for artist in self.statistics.get_last_new_artists(self.period)]

        self.board.cards["new_artists"].set_titles(title, _("New artists"))

        if rows:
            self.lists["new_artist"].set_rows(rows, self.filters.get("artist"))
        else:
            self.lists["new_artist"].show_text(self._get_nothing_text(_("No new artists in this period.")))

    def _get_song_artist(self, song):
        return next((transfer.artist for transfer in self._transfers if transfer.song == song), None)

    def _fill_loose_songs(self):
        """What others take one by one, by how many people, or what you did, the last one first: nobody downloads the
        same song twice."""

        selected = self.filters.get("song")
        loose = self.statistics.select_loose_songs(
            self._select("song" if selected is not None else None), self._transfers)
        counts = [count for count in count_by(loose, "song")]
        artists = {transfer.song: transfer.artist for transfer in loose}
        today = self.period.today.toordinal()
        rows = []

        if self._is_up:
            counts.sort(key=lambda count: (-len(count.usernames), -count.num_files, count.key))
        else:
            counts.sort(key=lambda count: (-max(count.days), count.key))

        for count in counts:
            artist = artists[count.key] or ""
            num_users = len(count.usernames)
            rows.append(Row(
                count.key, get_song_title(count.key, artist), num_users / len(counts[0].usernames),
                format_users(num_users) if self._is_up else format_days_ago(max(count.days), today),
                self._join_tooltip(f"{format_files(count.num_files)} · {human_size(count.num_bytes)}",
                                   is_selected=selected == count.key),
                detail=artist if self._is_up else "", can_cut_detail=True,
                second_line="" if self._is_up else artist or "\u2013"))

        self._show_rows("song", rows, nothing_text=_("Nobody has taken a song on its own: only whole albums.")
                        if self._is_up else _("You haven't downloaded any song on its own: only whole albums."))

    def _fill_decades(self):
        """By the year of the tags, the latest first, as the years go and not by their files."""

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
                self._join_tooltip(f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
                                   is_selected=selected == count.key))
            for count in sorted(known, key=lambda count: -count.key)
        ]
        self._show_rows("decade", rows, note, nothing_text=_("No file says its year in its tags."))

    def _fill_albums(self):

        counts = self.statistics.sort_albums(self._count("album"), by_people=self._is_up)

        if counts:
            items = [self._get_album_item(count) for count in counts]

            if any(kind != "album" for kind in self.filters):
                # A filter can leave two or three albums in a row of nine: the others go after them, paler, as the
                # other genres or countries in their lists
                outside = [count for count in count_by(self._transfers, "album")
                           if count.key not in self.counts["album"]]
                self.counts["album"].update((count.key, count) for count in outside)
                items += [self._get_album_item(count)._replace(is_outside=True)
                          for count in self.statistics.sort_albums(outside, by_people=self._is_up)]

            self.shelf.set_items(items, self.filters.get("album"))
        else:
            self.shelf.show_text(self._get_nothing_text(_("No file says in its tags what album it's from.")))

    def _get_nothing_text(self, text=None):
        return text if text and not self.filters else _("Nothing with this filter.")

    def _show_rows(self, kind, rows, note="", nothing_text=None):

        if rows or note:
            self.lists[kind].set_rows(rows, self.filters.get(kind), note)
        else:
            self.lists[kind].show_text(self._get_nothing_text(nothing_text))

    def _get_album_item(self, count):

        album = self.statistics.albums[count.key]
        # Uploads: how many people took it. Downloads: how many of its files you have
        texts = [format_users(len(count.usernames)), format_files(count.num_files)]

        if not self._is_up:
            texts.reverse()

        return AlbumItem(
            key=count.key, album=album, title=album.title,
            artist=_("Various artists") if album.is_compilation else album.artist, value=texts[0],
            tooltip=self._join_tooltip(f"{texts[1]} · {human_size(count.num_bytes)}",
                                       is_selected=self.filters.get("album") == count.key))

    def _fill_users(self):

        counts = self._count("username")
        maximum = counts[0].num_files if counts else 1
        countries = {transfer.username: transfer.country
                     for transfer in self._select("username" if "username" in self.filters else None)}
        rows = [
            Row(count.key, count.key, count.num_files / maximum, format_files(count.num_files),
                self._join_tooltip(" · ".join(text for text in (
                    get_country_name(countries[count.key]) if countries[count.key] else "",
                    human_size(count.num_bytes), format_days(len(count.days))) if text),
                    is_selected=self.filters.get("username") == count.key),
                username=count.key, country=countries[count.key])
            for count in counts
        ]
        self._show_rows("username", rows)

    def _fill_countries(self):

        counts = self._count("country")
        total = sum(count.num_files for count in counts)
        known = [count for count in counts if count.key is not None]
        num_unknown = total - sum(count.num_files for count in known)
        maximum = known[0].num_files if known else 1
        self._num_country_files = total
        rows = [
            Row(count.key, get_country_name(count.key), count.num_files / maximum,
                format_percent(count.num_files, total),
                self._join_tooltip(f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
                                   is_selected=self.filters.get("country") == count.key),
                country=count.key)
            for count in known
        ]
        self._show_rows("country", rows, nothing_text=_(
            "No countries yet: they show up as Soulseek tells us where people connect from."))
        self.countries_label.set_label(
            _("%s with no known country") % format_percent(num_unknown, total) if known and num_unknown else "")

        if self.map is not None:
            self.map.set_values({count.key: count.num_files / maximum for count in known}, self.filters.get("country"))
            self.map.update_property([Gtk.AccessibleProperty.LABEL], [self.board.cards["map"].title])

    def _get_country_tooltip(self, code):

        count = self.counts["country"][code]
        return self._join_tooltip(
            f"{get_country_name(code)} · {format_percent(count.num_files, self._num_country_files)}",
            f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
            is_selected=self.filters.get("country") == code)

    def _get_metric(self, count, metric=None):

        if count is None:
            return 0

        return {"files": count.num_files, "data": count.num_bytes, "users": len(count.usernames),
                "artists": len(count.artists)}[metric or self.metric]

    def _format_metric(self, value):
        return {"files": format_files, "data": human_size, "users": format_users,
                "artists": format_artists}[self.metric](value)

    def _fill_days(self):

        kind = self.period.bucket_kind
        self._count(kind)
        counts = self.counts[kind]
        buckets = self.period.get_buckets()
        bars = []

        for index, key in enumerate(buckets):
            count = counts.get(key)
            value = self._get_metric(count)
            name = format_month(key) if self.period.by_month else format_day(key)
            detail = ""

            if count is not None:
                parts = [format_files(count.num_files), human_size(count.num_bytes),
                         format_users(len(count.usernames))]
                detail = " · ".join(part for part in parts if part != self._format_metric(value))

            bars.append(Bar(
                key, value, name=f"{name}: {self._format_metric(value)}",
                tooltip=self._join_tooltip(f"{name}: {self._format_metric(value)}", detail,
                                           is_selected=count is None or self.filters.get(kind) == key),
                axis_text=self._get_axis_text(index, key, len(buckets)), is_empty=count is None))

        # Only since the history begins, as the average of the figures: the days before it aren't days without files
        average = sum(chart_bar.value for chart_bar in bars) / max(1, self.period.count_buckets_with_history())
        self.days_chart.set_bars(bars, self.filters.get(kind), average)
        maximum = max((chart_bar.value for chart_bar in bars), default=0)
        self.days_scale_label.set_label(human_size(maximum) if self.metric == "data" else humanize(maximum))
        text = human_size(average) if self.metric == "data" else humanize(round(average)) if average >= 1 else "<1"
        self.average_label.set_label("╌ " + _("Average: %s") % (text if average else "0"))

    def _get_axis_text(self, index, key, num_buckets):

        if self.period.by_month:
            if num_buckets <= 14:
                return get_month_name(key % 12)

            # Several years: only their January, by the year
            return str(key // 12) if key % 12 == 0 or not index else ""

        text = format_short_day(key)

        if num_buckets <= 7:
            moment = date.fromordinal(key)
            return f"{get_short_weekday_name(moment.weekday())} {moment.day}"

        step = max(1, round(num_buckets / 5))
        is_last = index == num_buckets - 1
        return text if is_last or (not index % step and index < num_buckets - step * 0.8) else ""

    def _fill_hours(self):

        kinds = ("weekday", "hours")
        chosen = {kind: self.filters[kind] for kind in kinds if kind in self.filters}
        found = {}

        for transfer in self._select(kinds if chosen else None):
            place = (transfer.weekday, transfer.hours)
            found.setdefault(place, []).append(transfer.username)

        def is_chosen(day, hours):
            return chosen.get("weekday", day) == day and chosen.get("hours", hours) == hours

        tooltips = {}

        for place in self.hour_grid.cells:
            day, hours = place
            usernames = found.get(place, ())
            tooltips[place] = self._join_tooltip(
                f"{get_weekday_name(day)}, {format_hours(hours)}: {format_files(len(usernames))}",
                format_users(len(set(usernames))) if usernames else "",
                is_selected=not usernames or (len(chosen) == len(kinds) and is_chosen(day, hours)))

        self.hour_grid.set_values({place: len(usernames) for place, usernames in found.items()}, tooltips, is_chosen)

    def _fill_denied(self):

        if not self._is_up:
            return

        reasons = count_refused(self.source.get_rows("up", self.period), self.filters, get_user_country)
        lines = get_refused_lines(reasons) if reasons is not None else []
        num_refused = sum(reasons.values()) if reasons is not None else 0
        self.denied_number_label.set_label(humanize(num_refused) if reasons is not None else "\u2013")
        self.denied_text_label.set_label(
            _("It can't be filtered by this") if reasons is None else lines[0] if lines else "")
        self.denied_box.set_tooltip_text("\n".join(lines) if len(lines) > 1 else None)
        self.denied_link.set_visible(num_refused > 0)

    def _fill_facts(self):

        facts = self._get_facts()
        tiles = []
        marks = self.own_profile.stats_ban_marks

        if self._fact_mark in marks:
            marks.remove(self._fact_mark)

        for fact in facts:
            tile, line = FactStrip.create_tile(fact)
            tiles.append(tile)

            if fact.on_click is not None:
                tile.set_tooltip_text(_("Click to see only this"))

            if fact.username is not None:
                self._add_user_marks(tile, line, fact.username)

            if fact.album is not None:
                add_context_click(tile, lambda pos_x, pos_y, tile=tile, item=fact.album: self._popup_album_menu(
                    tile, item, pos_x, pos_y))

        self.facts.set_facts(tiles)
        self.board.queue_resize()

    def _get_facts(self):

        transfers = self._select()
        is_up = self._is_up
        facts = []
        oldest = None if self._is_reading else self.statistics.get_oldest_album(count_by(transfers, "album"))

        if oldest is not None:
            item = self._get_album_item(oldest)
            cover = Cover(32)
            add_css_class(cover, "sd-small-cover")
            cover.show_album(item.key, item.album, self.covers)
            facts.append(Fact(
                cover, _("Oldest album"), item.title,
                " · ".join(text for text in (item.artist, str(item.album.year)) if text),
                None if self.filters.get("album") == item.key else lambda: self._show_only(album=item.key),
                album=item))

        visit = self.statistics.get_biggest_visit(transfers)

        if visit is not None:
            username, day, num_files = visit
            facts.append(Fact(
                "sd-fl-stack-symbolic", _("Biggest visit") if is_up else _("Biggest haul"), username,
                f"{format_files(num_files)} · {self._format_past_day(day)}",
                None if self.filters.get("username") == username and self.filters.get("day") == day
                else lambda: self._show_only(username=username, day=day), username=username))

        last = self.statistics.get_last_new_country(transfers)

        if last is not None:
            country, day = last
            flag = Gtk.Image(icon_name=get_flag_icon_name(country))
            add_css_class(flag, "sd-stats-large-flag")
            facts.append(Fact(
                flag, _("Latest new country"), get_country_name(country), self._format_past_day(day),
                None if self.filters.get("country") == country else lambda: self._show_only(country=country)))

        milestone = self.statistics.get_last_milestone() if not self.filters else None

        if milestone is not None:
            number, day = milestone
            facts.append(Fact(
                "sd-fl-flag-symbolic", _("Latest milestone"),
                (_("%s files uploaded") if is_up else _("%s files downloaded")) % humanize(number),
                self._format_past_day(day)))

        if len(facts) < FactStrip.MAX_FACTS:
            kind = self.period.bucket_kind
            records = count_by(transfers, kind)

            if records and self.filters.get(kind) != records[0].key:
                record = records[0]
                facts.append(Fact(
                    "sd-fl-calendar-star-symbolic", _("Best month") if self.period.by_month else _("Best day"),
                    (format_month if self.period.by_month else format_day)(record.key),
                    format_files(record.num_files), lambda: self._show_only(**{kind: record.key})))

        return facts

    def _show_only(self, **filters):
        self.filters.update(filters)
        self._fill()

    def _format_past_day(self, day):
        """"Nov 30", or with its year when it was another one."""

        moment = date.fromordinal(day)
        return format_short_day(day) if moment.year == self.period.today.year else format_month(
            moment.year * 12 + moment.month - 1)

    def _add_user_marks(self, button, line, username):
        """The menu of the user, and the red mark if they are banned."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        mark = Gtk.Image(icon_name="sd-prohibited-symbolic", valign=Gtk.Align.CENTER)
        mark.sd_username = username
        add_css_class(mark, "sd-banned-mark")
        update_banned_mark(mark, username)
        line.append(mark)
        marks = self.own_profile.stats_ban_marks
        self._fact_mark = mark
        marks.append(mark)

        def popup(pos_x, pos_y):
            popup_person_menu(self.own_profile.users_view.window.application, button, username, pos_x, pos_y)
            return True

        add_context_click(button, popup)
