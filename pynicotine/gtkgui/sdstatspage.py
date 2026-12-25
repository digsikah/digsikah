# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Statistics: a board of cards about what others download from you, or what you download. All of it can be clicked,
and then the whole page shows only that: an artist, a day, a country… A right click opens the menu of the thing."""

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
from pynicotine.gtkgui.widgets import sdworldmap
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdboard import HEADER_HEIGHT
from pynicotine.gtkgui.widgets.sdboard import LOW_CARD_HEIGHT
from pynicotine.gtkgui.widgets.sdboard import Board
from pynicotine.gtkgui.widgets.sdboard import BoardCard
from pynicotine.gtkgui.widgets.sdboard import CardShape
from pynicotine.gtkgui.widgets.sdboard import keep_page_scrolling
from pynicotine.gtkgui.widgets.sdcharts import Bar
from pynicotine.gtkgui.widgets.sdcharts import BarChart
from pynicotine.gtkgui.widgets.sdcharts import FadingScroll
from pynicotine.gtkgui.widgets.sdcharts import Glide
from pynicotine.gtkgui.widgets.sdcharts import Meter
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddropdown import create_dropdown
from pynicotine.gtkgui.widgets.sdfade import fade_in
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.sdworldmap import WorldMap
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_flag_icon_name
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled
from pynicotine.sddates import format_days_ago
from pynicotine.sddates import get_month_name
from pynicotine.sddates import get_short_weekday_name
from pynicotine.sddates import get_weekday_name
from pynicotine.sdstats import count_by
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

    model.splice(0, model.get_n_items(), [])
    adjustment.set_value(0)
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
        self.middle.append(name_box)
        self.meter = Meter()
        self.middle.append(self.meter)
        self.second_label = new_label(css_classes=("sd-t2", "sd-small"))
        self.middle.append(self.second_label)
        self.append(self.middle)

        self.value_label = new_label(xalign=1, css_classes=("sd-t2",), ellipsize=False)
        self.append(self.value_label)
        # The last line of a list: what isn't in it
        self.note_label = new_label(css_classes=("sd-t2", "sd-small"), hexpand=True)
        self.append(self.note_label)

    def show_note(self, text):

        self.row = None

        for widget in (self.avatar.widget, self.leading_flag, self.middle, self.value_label):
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
        self.value_label.set_visible(True)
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
    """The list of a card: every row there is, scrolling inside the card."""

    __gtype_name__ = "SdStatsList"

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
        self._value_width = 0
        self._cells = set()

        self.model = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._on_setup)
        factory.connect("bind", self._on_bind)
        factory.connect("unbind", self._on_unbind)
        self.view = Gtk.ListView(model=Gtk.NoSelection(model=self.model), factory=factory, single_click_activate=True)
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
        self._measure_values()

        if is_same:
            # The list stays where it was scrolled
            for cell, list_item in self._cells:
                self._show_cell(cell, list_item.get_position())
        else:
            show_from_start(self.view, self.model, self.scrolled.get_vadjustment(), len(rows) + bool(note))

        self._fractions = {row.key: row.fraction for row in rows}

        if selected is not None:
            GLib.idle_add(self._show_selected)

    def _measure_values(self):
        """Every bar ends at the same place: the values take the width of the longest one."""

        texts = sorted({row.value for row in self.rows}, key=len)[-3:]
        self._value_width = max((self.view.create_pango_layout(text).get_pixel_size()[0] for text in texts), default=0)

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
        set_size_request_unscaled(cell.value_label, self._value_width, -1)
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


class FormatTable(Gtk.Box):
    """A row for each format: its share, with a bar, and its files, data and users. In a narrow card, first the users
    go away, and then the files."""

    __gtype_name__ = "SdStatsFormats"

    COLUMN_WIDTHS = {"files": 52, "data": 64, "users": 56}
    MIN_WIDTHS = {"files": 320, "users": 400}
    MIN_ROW_HEIGHT = 44
    MAX_ROW_HEIGHT = 52
    HEADING_HEIGHT = 34

    def __init__(self, on_click):

        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.on_click = on_click
        self.card_width = 0
        self._rows_height = LOW_CARD_HEIGHT - HEADER_HEIGHT - self.HEADING_HEIGHT
        self._shown = None  # what set_counts was given
        self._columns = []  # (column id, label)
        self._fractions = {}

        heading = Gtk.Box(spacing=16)
        add_css_class(heading, "sd-stats-table-heading")
        heading.append(new_label(_("Format"), css_classes=("sd-t2", "sd-small"), hexpand=True))
        self._heading_columns = self._add_columns(
            heading, {"files": _("Files"), "data": _("Data"), "users": _("Users")}, ("sd-t2", "sd-small"))
        self.append(heading)
        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.append(self.rows_box)
        self.text_label = new_label(css_classes=("sd-t2",), wrap=True)
        self.text_label.set_margin_start(16)
        self.text_label.set_margin_end(16)
        self.text_label.set_margin_top(12)
        self.append(self.text_label)
        self.heading = heading

    def _add_columns(self, box, texts, css_classes):

        columns = []

        for column_id, width in self.COLUMN_WIDTHS.items():
            label = new_label(texts[column_id], xalign=1, css_classes=css_classes, ellipsize=False)
            label.set_size_request(width, -1)
            box.append(label)
            columns.append((column_id, label))

        return columns

    def set_card_size(self, width, height=None):

        self.card_width = width
        scale = get_ui_scale()

        if height is not None:
            rows_height = int(height / scale) - HEADER_HEIGHT - self.HEADING_HEIGHT

            if rows_height != self._rows_height:
                self._rows_height = rows_height

                if self._shown is not None:
                    self.set_counts(*self._shown)
                    return

        for column_id, label in self._heading_columns + self._columns:
            label.set_visible(width >= self.MIN_WIDTHS.get(column_id, 0) * scale)

    def set_counts(self, counts, with_bits, selected=None):
        """As many formats as fit; the ones that don't, together in "Others"."""

        self._shown = (counts, with_bits, selected)
        max_rows = max(2, self._rows_height // self.MIN_ROW_HEIGHT)
        clear_box(self.rows_box)
        self._columns = []
        total = sum(count.num_files for count in counts)
        self.heading.set_visible(bool(counts))
        self.text_label.set_visible(not counts)
        self.text_label.set_label(_("Nothing with this filter."))
        rows = [(format_format(count.key, with_bits), count.key, (count,)) for count in counts]

        if len(rows) > max_rows:
            shown = rows[:max_rows - 1]
            rows = shown + [(_("Others"), None, tuple(counts[len(shown):]))]

        height = max(self.MIN_ROW_HEIGHT, min(self.MAX_ROW_HEIGHT, self._rows_height // max(1, len(rows))))
        fractions = {}

        for name, key, found in rows:
            num_files = sum(count.num_files for count in found)
            num_bytes = sum(count.num_bytes for count in found)
            usernames = set().union(*(count.usernames for count in found))
            fraction = num_files / total
            fractions[name] = fraction

            content = Gtk.Box(spacing=16)
            main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
            line = Gtk.Box(spacing=8)
            name_label = new_label(name, hexpand=True)
            add_css_class(name_label, "sd-stats-format")
            line.append(name_label)
            line.append(new_label(format_percent(num_files, total), css_classes=("sd-t2",), ellipsize=False))
            main.append(line)
            meter = Meter()
            meter.set_fraction(fraction, start=self._fractions.get(name, 0))
            main.append(meter)
            content.append(main)
            self._columns += self._add_columns(content, {
                "files": humanize(num_files), "data": human_size(num_bytes), "users": humanize(len(usernames))
            }, ("sd-t2",))

            if key is None:
                # Not one thing to filter by: it only says which ones they are
                row = Gtk.Box(tooltip_text=", ".join(format_format(count.key, with_bits) for count in found))
                content.set_hexpand(True)
                row.append(content)
            else:
                row = Gtk.Button(child=content, tooltip_text="\n".join((
                    _("%s per file on average") % human_size(num_bytes // num_files),
                    *(() if key == selected else (_("Click to see only this"),)))))
                add_css_class(row, "flat")
                row.connect("clicked", lambda _button, key=key: self.on_click(key))
                set_css_class(row, "sd-on", key == selected)

            add_css_class(row, "sd-stats-table-row")
            set_css_class(row, "sd-dim", selected is not None and key != selected)
            row.set_size_request(-1, height)
            self.rows_box.append(row)

        self._fractions = fractions

        if self.card_width:
            self.set_card_size(self.card_width)


class Highlights(Gtk.Box):
    """What stands out: an album, large, and three things more."""

    __gtype_name__ = "SdStatsHighlights"

    # In a row of lists, and in a low one: (height of the album, cover)
    SIZES = (112, 80)
    LOW_SIZES = (80, 56)

    def __init__(self, on_click, on_menu, loader):

        super().__init__(orientation=Gtk.Orientation.VERTICAL, vexpand=True)
        self.on_click = on_click
        self.on_menu = on_menu
        self.loader = loader
        self.album = None

        self.backdrop = Cover(is_backdrop=True)
        self.cover = Cover(self.SIZES[1])
        self.cover.set_valign(Gtk.Align.CENTER)
        content = Gtk.Box(spacing=16)
        add_css_class(content, "sd-stats-hero-content")
        content.append(self.cover)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        self.caption_label = new_label(css_classes=("sd-small", "sd-stats-hero-text"))
        self.title_label = new_label(css_classes=("sd-stats-hero-title",))
        self.detail_label = new_label(css_classes=("sd-small", "sd-stats-hero-text"))

        for label in (self.caption_label, self.title_label, self.detail_label):
            texts.append(label)

        content.append(texts)
        overlay = Gtk.Overlay(child=self.backdrop)
        overlay.add_overlay(content)
        overlay.set_measure_overlay(content, True)
        self.hero = Gtk.Button(child=overlay, overflow=Gtk.Overflow.HIDDEN)
        add_css_class(self.hero, "flat")
        add_css_class(self.hero, "sd-stats-hero")
        self.hero.connect("clicked", lambda *_args: self.on_click("album", self.album.key))
        add_context_click(self.hero, lambda pos_x, pos_y: self.on_menu(self.hero, self.album, pos_x, pos_y))
        self.append(self.hero)

        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, valign=Gtk.Align.CENTER)
        add_css_class(self.rows_box, "sd-stats-highlights")
        self.append(self.rows_box)

    def set_card_size(self, _width, height):

        is_low = height <= LOW_CARD_HEIGHT * get_ui_scale()
        hero_height, cover_size = self.LOW_SIZES if is_low else self.SIZES
        self.hero.set_size_request(-1, hero_height)
        self.cover.set_size(cover_size)

    def show_album(self, caption, item, is_selected):
        """item: AlbumItem, or None when no file says its album."""

        self.album = item
        self.hero.set_visible(item is not None)

        if item is None:
            return

        self.caption_label.set_label(caption)
        self.title_label.set_label(item.title)
        self.detail_label.set_label(" · ".join(text for text in (item.artist, item.value) if text))
        self.hero.set_tooltip_text(item.tooltip)
        set_css_class(self.hero, "sd-on", is_selected)
        self.cover.show_album(item.key, item.album, self.loader)
        self.backdrop.show_album(item.key, item.album, self.loader)

    def clear_rows(self):
        clear_box(self.rows_box)

    def add_row(self, art, caption, title, value, flag=None, on_click=None, is_selected=False):

        content = Gtk.Box(spacing=12)
        content.append(art)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        texts.append(new_label(caption, css_classes=("sd-t2", "sd-small")))
        line = Gtk.Box(spacing=8)
        add_css_class(line, "sd-stats-name")
        line.append(new_label(title, css_classes=("sd-stats-strong",)))

        if flag is not None:
            image = Gtk.Image(icon_name=get_flag_icon_name(flag), valign=Gtk.Align.CENTER)
            add_css_class(image, "sd-stats-flag")
            line.append(image)

        texts.append(line)
        content.append(texts)
        content.append(new_label(value, css_classes=("sd-t2",), ellipsize=False))
        button = Gtk.Button(child=content, tooltip_text=None if is_selected else _("Click to see only this"))
        add_css_class(button, "flat")
        add_css_class(button, "sd-stats-highlight")
        set_css_class(button, "sd-on", is_selected)
        button.connect("clicked", lambda *_args: on_click())
        self.rows_box.append(button)
        return button, line

    @staticmethod
    def icon_tile(icon_name):

        image = Gtk.Image(icon_name=icon_name, valign=Gtk.Align.CENTER)
        add_css_class(image, "sd-stats-tile")
        return image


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


class Figure:
    """A number of the strip at the top, which runs to its new value, and what it was before."""

    def __init__(self, format_value):

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        add_css_class(self.widget, "sd-stats-figure")
        self.format_value = format_value
        self.title_label = new_label(css_classes=("sd-t2", "sd-small"))
        self.value_label = new_label(css_classes=("sd-profile-tile-value",))
        self.change_label = new_label(css_classes=("sd-t2", "sd-small"))
        self._glide = Glide(self.widget, lambda value: self.value_label.set_label(self.format_value(round(value))))

        for label in (self.title_label, self.value_label, self.change_label):
            self.widget.append(label)

    def show(self, title, value, change_text, tooltip=None):
        """value None: not known yet."""

        self.title_label.set_label(title)
        self.change_label.set_label(change_text)
        self.widget.set_tooltip_text(tooltip)

        if value is None:
            self._glide.go(0, animate=False)
            self.value_label.set_label("…")
            return

        self._glide.go(value)


class StatisticsPage:

    METRICS = ("files", "data", "users", "artists")
    CARDS = {
        "highlights": CardShape(is_low=True, is_never_narrow=True),
        "artists": CardShape(),
        "genres": CardShape(),
        "albums": CardShape(is_row=True),
        "songs": CardShape(),
        "new_artists": CardShape(),
        "decades": CardShape(narrow_rank=2, is_low=True),
        "users": CardShape(),
        "map": CardShape(),
        "countries": CardShape(narrow_rank=2),
        "days": CardShape(is_low=True),
        "formats": CardShape(narrow_rank=1, is_low=True),
        "hours": CardShape(narrow_rank=2, is_low=True)
    }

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

        self.widget = Gtk.Overlay(hexpand=True, vexpand=True)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.figures = {
            "files": Figure(humanize), "data": Figure(human_size), "users": Figure(humanize),
            "artists": Figure(humanize)
        }
        self.strip = TileGrid(len(self.figures), min_tile_width=172)
        add_css_class(self.strip, "sd-card")

        for figure in self.figures.values():
            self.strip.add_tile(figure.widget)

        content.append(self.strip)
        self.board = Board(self._on_board_changed, self._on_card_hidden)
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
        self.board.set_state(options["stats_board_order"], options["stats_board_hidden"])

        self.scrolled = Gtk.ScrolledWindow(child=own_profile.clamp(AdaptiveWidth(content, 480, self._on_width)),
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        keep_page_scrolling(self.scrolled)
        self.widget.set_child(self.scrolled)
        self._create_filter_bar()

    def _on_width(self, width):

        self.strip.set_width(width / get_ui_scale())
        return GLib.SOURCE_REMOVE

    # Pieces #

    def _create_cards(self):

        self.lists = {
            "artist": RowList(lambda key: self.toggle("artist", key), self._popup_row_menu),
            "new_artist": RowList(lambda key: self.toggle("artist", key), self._popup_row_menu, is_tall=True),
            "song": RowList(lambda key: self.toggle("song", key), self._popup_song_menu),
            "genre": RowList(lambda key: self.toggle("genre", key), self._popup_genre_menu),
            "username": RowList(lambda key: self.toggle("username", key), self._popup_user_menu, is_tall=True,
                                on_hover=self._on_user_hovered, ban_marks=self.own_profile.stats_ban_marks),
            "country": RowList(lambda key: self.toggle("country", key), lambda *_args: False)
        }
        self.highlights = Highlights(self.toggle, self._popup_album_menu, self.covers)
        self.highlights_stack = Gtk.Stack(vexpand=True)
        self.highlights_stack.add_named(self.highlights, "content")
        self.highlights_stack.add_named(create_reading_notice(), "reading")
        nothing_label = new_label(_("Nothing with this filter."), css_classes=("sd-t2",), wrap=True)
        nothing_label.set_valign(Gtk.Align.START)
        nothing_label.set_margin_start(16)
        nothing_label.set_margin_top(12)
        self.highlights_stack.add_named(nothing_label, "text")

        self.shelf = AlbumShelf(self._on_album_clicked, self._popup_album_menu, self.covers)
        self.formats = FormatTable(lambda key: self.toggle("format", key))
        contents = {
            "highlights": self.highlights_stack, "artists": self.lists["artist"], "genres": self.lists["genre"],
            "albums": self.shelf, "songs": self.lists["song"], "users": self.lists["username"],
            "countries": self.lists["country"],
            "new_artists": self.lists["new_artist"], "decades": self._create_decades(),
            "days": self._create_days(), "formats": self.formats, "hours": self._create_hours()
        }

        self.map = None

        if sdworldmap.IS_AVAILABLE:
            self.map = WorldMap(lambda code: self.toggle("country", code), self._get_country_tooltip)
            self.map.set_margin_start(12)
            self.map.set_margin_end(12)
            self.map.set_margin_top(12)
            self.map.set_margin_bottom(12)
            contents["map"] = self.map

        for card_id, shape in self.CARDS.items():
            if card_id not in contents:
                continue

            self.board.add_card(BoardCard(card_id, shape, contents[card_id],
                                          get_height=AlbumShelf.get_card_height if card_id == "albums" else None))

        cards = self.board.cards
        cards["albums"].extras.append(self.shelf.arrows)
        cards["albums"].on_size_changed = self.shelf.set_card_size
        cards["highlights"].on_size_changed = self.highlights.set_card_size
        cards["formats"].on_size_changed = self.formats.set_card_size
        self.countries_label = new_label(css_classes=("sd-t2", "sd-small"))
        cards["countries"].extras.append(self.countries_label)
        self.new_artists_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        cards["new_artists"].extras.append(self.new_artists_label)
        self.songs_label = full_text_when_cut(new_label(css_classes=("sd-t2", "sd-small")))
        cards["songs"].extras.append(self.songs_label)
        self.decades_label = new_label(css_classes=("sd-t2", "sd-small"))
        cards["decades"].extras.append(self.decades_label)
        cards["days"].extras.append(self.metric_dropdown)
        cards["days"].extras.append(self.average_label)

    def _create_days(self):

        self.days_chart = BarChart(self._on_bucket_clicked, has_average=True)
        self.days_chart.set_margin_start(8)
        self.days_chart.set_margin_end(16)
        self.days_chart.set_margin_top(12)
        self.days_chart.set_margin_bottom(8)
        self.metric_dropdown = create_dropdown(
            [_("Files"), _("Data"), _("Users"), _("Artists")], valign=Gtk.Align.CENTER)
        add_css_class(self.metric_dropdown, "sd-stats-metric")
        self.metric_dropdown.set_tooltip_text(_("What the bars count"))
        self.metric_dropdown.connect("notify::selected", self._on_metric_selected)
        self.average_label = new_label(css_classes=("sd-t2", "sd-small"), xalign=1, hexpand=True)

        # The scale: without it, the bars don't say how much they are
        scale = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=16, margin_top=4,
                        margin_bottom=8 + BarChart.AXIS_HEIGHT - 8)
        self.days_scale_label = new_label(xalign=1, css_classes=("sd-t2", "sd-small"), ellipsize=False)
        scale.append(self.days_scale_label)
        scale.append(Gtk.Box(vexpand=True))
        scale.append(new_label("0", xalign=1, css_classes=("sd-t2", "sd-small"), ellipsize=False))
        box = Gtk.Box()
        box.append(scale)
        box.append(self.days_chart)
        return box

    def _create_hours(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.hours_stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.CROSSFADE)
        tabs = Gtk.Box(homogeneous=True)
        add_css_class(tabs, "sd-stats-tabs")
        self.peak_labels = {}
        self.hours_charts = {}
        group = None

        for kind, title in (("hours", _("Busiest hours")), ("weekday", _("Busiest day"))):
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            texts.append(new_label(title, css_classes=("sd-t2", "sd-small")))
            self.peak_labels[kind] = new_label(css_classes=("sd-stats-strong",))
            texts.append(self.peak_labels[kind])
            button = Gtk.ToggleButton(child=texts, group=group, active=group is None)
            add_css_class(button, "flat")
            add_css_class(button, "sd-stats-tab")
            button.connect("toggled", self._on_hours_tab_toggled, kind)
            tabs.append(button)
            group = group or button

            chart = BarChart(lambda key, kind=kind: self.toggle(kind, key), gap=4)
            add_css_class(chart, "sd-quiet-chart")
            chart.set_margin_start(16)
            chart.set_margin_end(16)
            chart.set_margin_top(12)
            chart.set_margin_bottom(8)
            self.hours_charts[kind] = chart
            self.hours_stack.add_named(chart, kind)

        box.append(tabs)
        box.append(self.hours_stack)
        return box

    def _create_decades(self):

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        facts = Gtk.Box(homogeneous=True)
        add_css_class(facts, "sd-stats-tabs")
        self.decade_facts = {}  # kind: (button, label)

        for kind, title in (("decade", _("Most downloaded")), ("album", _("Oldest album"))):
            texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            texts.append(new_label(title, css_classes=("sd-t2", "sd-small")))
            label = new_label(css_classes=("sd-stats-strong",))
            texts.append(label)
            button = Gtk.Button(child=texts)
            button.sd_key = None
            add_css_class(button, "flat")
            add_css_class(button, "sd-stats-tab")
            button.connect("clicked", lambda button, kind=kind: self.toggle(kind, button.sd_key))
            facts.append(button)
            self.decade_facts[kind] = (button, label)

        self.decades_chart = BarChart(lambda key: self.toggle("decade", key), gap=8)
        add_css_class(self.decades_chart, "sd-quiet-chart")
        self.decades_chart.set_margin_start(16)
        self.decades_chart.set_margin_end(16)
        self.decades_chart.set_margin_top(12)
        self.decades_chart.set_margin_bottom(8)
        box.append(facts)
        box.append(self.decades_chart)

        self.decades_text_label = new_label(css_classes=("sd-t2",), wrap=True)
        self.decades_text_label.set_valign(Gtk.Align.START)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=16, margin_end=16, margin_top=12)
        text_box.append(readable_text(self.decades_text_label))

        self.decades_stack = Gtk.Stack(vexpand=True)
        self.decades_stack.add_named(box, "content")
        self.decades_stack.add_named(text_box, "text")
        self.decades_stack.add_named(create_reading_notice(), "reading")
        return self.decades_stack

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

    def _on_metric_selected(self, dropdown, _param):

        self.metric = self.METRICS[dropdown.get_selected()]

        if self.period is not None:
            self._fill_days()

    def _on_hours_tab_toggled(self, button, kind):

        if button.get_active():
            self.hours_stack.set_visible_child_name(kind)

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

        for widget in (self.strip, self.board):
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
        self._fill_figures()
        self._fill_songs()
        self._fill_users()
        self._fill_countries()
        self._fill_days()
        self._fill_hours()
        self.formats.set_counts(self._count("format"), self.statistics.with_bits, self.filters.get("format"))
        self._fill_highlights()

    def _fill_empty(self):

        clear_box(self.empty_box)
        self.own_profile.fill_empty_activity(self.empty_box, self._is_up, self.period, bool(self.statistics.transfers),
                                             self._show_all_time)

    def _show_all_time(self):
        self.own_profile.set_period("all")

    def _fill_titles(self):

        is_up = self._is_up
        days_title = _("Month by month") if self.period.by_month else _("Day by day")
        titles = {
            "highlights": (_("Highlights"), None),
            "artists": (_("Artists they download most") if is_up else _("Artists you download most"), _("Artists")),
            "genres": (_("Genres they download most") if is_up else _("Genres you download most"), _("Genres")),
            "albums": (_("Albums they download most") if is_up else _("Albums you download most"), _("Albums")),
            "songs": (_("Songs they download most") if is_up else _("Songs on their own"), _("Songs")),
            "new_artists": (_("New artists"), None),
            "decades": (_("Decades"), None),
            "users": (_("Who downloads most from you") if is_up else _("Who you download most from"), _("Users")),
            "map": (_("Where they download from") if is_up else _("Where you download from"), _("Map")),
            "countries": (_("Countries"), None),
            "days": (days_title, None),
            "formats": (_("Formats they download most") if is_up else _("Formats you download most"), _("Formats")),
            "hours": (_("When they download from you") if is_up else _("When you download"), _("Hours and days"))
        }

        for card_id, card in self.board.cards.items():
            card.set_titles(*titles[card_id])

    def _fill_figures(self):

        total = get_total(self._select())
        before = None
        is_up = self._is_up
        # A day or a month has no "before", and neither have the new ones: they weren't there
        can_compare = not {"day", "month", "new"} & set(self.filters)

        if can_compare and self.period.previous is not None:
            before = get_total(self.statistics.select(
                self.statistics.get_period_transfers(self.period, previous=True), self.filters, self.period))

        for metric, title, get_value in (
            ("files", _("Files uploaded") if is_up else _("Files downloaded"), lambda count: count.num_files),
            ("data", _("Data"), lambda count: count.num_bytes),
            ("users", _("Users who downloaded from you") if is_up else _("Users"), lambda count: len(count.usernames)),
            ("artists", _("Artists"), lambda count: len(count.artists))
        ):
            if metric == "artists" and self._is_reading:
                self.figures[metric].show(title, None, "")
                continue

            value = get_value(total)
            if not can_compare:
                texts = ("", None)
            elif before is None:
                texts = (self._get_figure_detail(metric, total), None)
            else:
                texts = self._get_change_texts(value, get_value(before))

            self.figures[metric].show(title, value, *texts)

    def _get_figure_detail(self, metric, total):
        """What there is to say about a number when there is nothing before to compare it with."""

        if not total.num_files:
            return ""

        if metric == "files":
            first_day = max(self.period.start, self.period.first_day or self.period.start)
            per_day = total.num_files / ((self.period.today - first_day).days + 1)
            return _("%s a day on average") % humanize(round(per_day)) if per_day >= 1 else (
                _("less than 1 a day on average"))

        if metric == "data":
            return _("%s per file") % human_size(total.num_bytes // total.num_files)

        if metric == "artists":
            num_shared = sum(1 for count in count_by(self._select(), "artist")
                             if count.key is not None and len(count.usernames) > 1)
            return ngettext("%(num)s with more than one user", "%(num)s with more than one user", num_shared) % {
                "num": humanize(num_shared)}

        num_back = sum(1 for count in count_by(self._select(), "username") if len(count.days) > 1)

        if self._is_up:
            return ngettext("%(num)s came back another day", "%(num)s came back another day", num_back) % {
                "num": humanize(num_back)}

        return ngettext("%(num)s on more than one day", "%(num)s on more than one day", num_back) % {
            "num": humanize(num_back)}

    def _get_change_texts(self, value, value_before):
        """What it was before, in words, and what "before" is, for the tooltip."""

        tooltip = {
            "7": _("Compared with the 7 days before"), "30": _("Compared with the 30 days before"),
            "365": _("Compared with the same months a year before")
        }[self.period.period_id]
        change = get_change(value, value_before)

        if change is None:
            return _("None before"), tooltip

        if not change:
            return _("The same as before"), tooltip

        text = _("%s more than before") if change > 0 else _("%s less than before")
        return text % human_percent(abs(change)), tooltip

    @staticmethod
    def _join_tooltip(*lines, is_selected=False):
        """With what a click does, except on what the page already is about."""

        return "\n".join(line for line in (*lines, "" if is_selected else _("Click to see only this")) if line)

    def _fill_songs(self):
        """What comes from the tags: artists, genres and albums."""

        if self._is_reading:
            for widget in (self.lists["artist"], self.lists["new_artist"], self.lists["genre"], self.lists["song"],
                           self.shelf):
                widget.show_reading()

            for label in (self.new_artists_label, self.decades_label, self.songs_label):
                label.set_label("")

            self.decades_stack.set_visible_child_name("reading")
            return

        for kind in ("artist", "genre"):
            counts = [count for count in self._count(kind) if count.key is not None]
            songs = [transfer for transfer in self._select(kind if kind in self.filters else None) if transfer.is_song]
            num_songs = len(songs)
            num_unknown = num_songs - sum(count.num_files for count in counts)
            maximum = counts[0].num_files if counts else 1
            note = ""

            if num_unknown and kind == "artist":
                note = ngettext("%(num)s file without an artist tag", "%(num)s files without an artist tag",
                                num_unknown) % {"num": humanize(num_unknown)}
            elif num_unknown:
                note = _("%s without a genre tag") % format_percent(num_unknown, num_songs)

            rows = []

            for count in counts:
                users_text = format_users(len(count.usernames))

                if kind == "artist":
                    value = format_files(count.num_files)
                    detail = f"{human_size(count.num_bytes)} · {users_text}"
                else:
                    value = format_percent(count.num_files, num_songs)
                    detail = f"{format_files(count.num_files)} · {users_text}"

                rows.append(Row(count.key, count.key, count.num_files / maximum, value,
                                self._join_tooltip(detail, is_selected=self.filters.get(kind) == count.key),
                                detail=users_text if kind == "artist" else ""))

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
        text = ""

        if rows and self.period.covers_everything:
            text = _("the latest first")
        elif rows and self._is_up:
            text = ngettext("%(num)s nobody had downloaded from you before",
                            "%(num)s nobody had downloaded from you before", len(rows)) % {"num": humanize(len(rows))}
        elif rows:
            text = ngettext("%(num)s you had never downloaded", "%(num)s you had never downloaded", len(rows)) % {
                "num": humanize(len(rows))}

        elif not self.filters:
            # An empty card says less than who the last ones were
            rows = [Row(artist, artist, 0, format_days_ago(
                self.statistics.artist_first_days[artist], self.period.today.toordinal()),
                second_line=genres.get(artist, "\u2013"), is_inert=True)
                for artist in self.statistics.get_last_new_artists(self.period)]
            text = _("None in this period. The last ones:") if rows else ""

        self.new_artists_label.set_label(text)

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

        self.songs_label.set_label(_("one by one, without the whole album") if rows and self._is_up else "")
        self._show_rows("song", rows, nothing_text=_("Nobody has taken a song on its own: only whole albums.")
                        if self._is_up else _("You haven't downloaded any song on its own: only whole albums."))

    def _fill_decades(self):
        """By the year of the tags, one after the other also when there is nothing of some of them."""

        counts = self._count("decade")
        known = [count for count in counts if count.key is not None]
        num_songs = sum(1 for transfer in self._select("decade" if "decade" in self.filters else None)
                        if transfer.is_song)
        num_unknown = num_songs - sum(count.num_files for count in known)
        self.decades_label.set_label(
            _("%s without a year") % format_percent(num_unknown, num_songs) if known and num_unknown else "")

        if not known:
            self.decades_text_label.set_label(self._get_nothing_text(_("No file says its year in its tags.")))
            self.decades_stack.set_visible_child_name("text")
            return

        self.decades_stack.set_visible_child_name("content")
        # The bars stay where they are when something is filtered
        decades = {transfer.decade for transfer in self._transfers if transfer.decade is not None}
        this_decade = self.period.today.year // 10 * 10
        bars = []

        for key in range(min(*decades, 1990), max(*decades, this_decade) + 10, 10):
            count = self.counts["decade"].get(key)
            num_files = count.num_files if count is not None else 0
            text = f"{format_decade(key)}: {format_percent(num_files, num_songs)}"
            detail = f"{format_files(num_files)} · {format_users(len(count.usernames))}" if count is not None else ""
            bars.append(Bar(
                key, num_files, name=text, tooltip=self._join_tooltip(
                    text, detail, is_selected=count is None or self.filters.get("decade") == key),
                axis_text=str(key), is_top=key == known[0].key, is_empty=count is None))

        self.decades_chart.set_bars(bars, self.filters.get("decade"))
        self._show_decade_fact("decade", known[0].key, format_decade(known[0].key))
        oldest = self.statistics.get_oldest_album(count_by(self._select(), "album"))

        if oldest is None:
            self._show_decade_fact("album", None, "–")
            return

        album = self.statistics.albums[oldest.key]
        artist = _("Various artists") if album.is_compilation else album.artist
        self._show_decade_fact("album", oldest.key, str(album.year), " · ".join(
            text for text in (album.title, artist) if text))

    def _show_decade_fact(self, kind, key, text, detail=""):

        button, label = self.decade_facts[kind]
        button.sd_key = key
        button.set_sensitive(key is not None)
        tooltip = self._join_tooltip(detail, is_selected=self.filters.get(kind) == key) if key is not None else ""
        button.set_tooltip_text(tooltip or None)
        label.set_label(text)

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
        texts = [humanize(len(known))] if known else []

        if known and num_unknown:
            texts.append(_("%s unknown") % format_percent(num_unknown, total))

        self.countries_label.set_label(" · ".join(texts))

        if self.map is not None:
            self.map.set_values({count.key: count.num_files / maximum for count in known}, self.filters.get("country"))
            self.map.update_property([Gtk.AccessibleProperty.LABEL], [self.board.cards["map"].title])

    def _get_country_tooltip(self, code):

        count = self.counts["country"][code]
        return self._join_tooltip(
            f"{get_country_name(code)} · {format_percent(count.num_files, self._num_country_files)}",
            f"{format_files(count.num_files)} · {format_users(len(count.usernames))}",
            is_selected=self.filters.get("country") == code)

    def _get_metric(self, count):

        if count is None:
            return 0

        return {"files": count.num_files, "data": count.num_bytes, "users": len(count.usernames),
                "artists": len(count.artists)}[self.metric]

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
            from datetime import date  # pylint: disable=import-outside-toplevel
            moment = date.fromordinal(key)
            return f"{get_short_weekday_name(moment.weekday())} {moment.day}"

        step = max(1, round(num_buckets / 5))
        is_last = index == num_buckets - 1
        return text if is_last or (not index % step and index < num_buckets - step * 0.8) else ""

    def _fill_hours(self):

        for kind, num_bars, format_key in (("hours", 12, format_hours), ("weekday", 7, get_weekday_name)):
            counts = self._count(kind)
            top = counts[0].key if counts else None
            self.peak_labels[kind].set_label(format_key(top) if counts else "–")
            bars = []

            for key in range(num_bars):
                count = self.counts[kind].get(key)
                num_files = count.num_files if count is not None else 0
                text = f"{format_key(key)}: {format_files(num_files)}"
                axis_text = get_short_weekday_name(key) if kind == "weekday" else (
                    f"{key * 2} h" if key % 3 == 0 else "")
                bars.append(Bar(key, num_files, name=text, tooltip=self._join_tooltip(
                    text, format_users(len(count.usernames)) if count is not None else "",
                    is_selected=count is None or self.filters.get(kind) == key),
                    axis_text=axis_text, is_top=key == top, is_empty=count is None))

            self.hours_charts[kind].set_bars(bars, self.filters.get(kind))

    def _fill_highlights(self):

        if self._is_reading:
            self.highlights_stack.set_visible_child_name("reading")
            return

        transfers = self._select()
        found = self.statistics.get_highlights(transfers, self.period, by_people=self._is_up,
                                               is_new_filtered="new" in self.filters)
        self.highlights_stack.set_visible_child_name("content" if found else "text")
        self.highlights.show_album("", None, False)
        self.highlights.clear_rows()
        is_up = self._is_up
        num_users = len(get_total(transfers).usernames)
        num_songs = sum(1 for transfer in transfers if transfer.is_song)

        for role, kind, value, count in found:
            is_selected = self.filters.get(kind) == value
            files_text = format_files(count.num_files)

            if role == "album":
                self.highlights.show_album(
                    _("The album most users want") if is_up else _("The album you have downloaded most"),
                    self._get_album_item(count), is_selected)
                continue

            flag = None

            if role == "record":
                art = self.highlights.icon_tile("sd-fl-calendar-star-symbolic")
                caption = _("Best month") if self.period.by_month else _("Best day")
                title = format_month(value) if self.period.by_month else format_day(value)
                value_text = files_text

            elif role == "regular":
                art = PersonAvatar(value, size="small").widget
                caption = _("Who comes back most") if is_up else _("Who you go back to most")
                title = value
                value_text = format_days(len(count.days))
                flag = self.statistics_country(value)

            elif role == "new":
                art = self.highlights.icon_tile("sd-fl-people-team-symbolic")
                caption = _("They discovered you") if is_up else _("New sources")
                title = ngettext("%(num)s new user", "%(num)s new users", len(count.usernames)) % {
                    "num": humanize(len(count.usernames))}
                value_text = _("%s of all") % format_percent(len(count.usernames), num_users)

            elif role == "genre":
                art = self.highlights.icon_tile("sd-fl-tag-symbolic")
                caption = _("Most downloaded genre")
                title = value
                value_text = format_percent(count.num_files, num_songs)

            else:
                art = self.highlights.icon_tile("sd-music-note-symbolic")
                caption = _("Most downloaded artist")
                title = value
                value_text = files_text

            button, line = self.highlights.add_row(
                art, caption, title, value_text, flag, lambda kind=kind, value=value: self.toggle(kind, value),
                is_selected)

            if role == "regular":
                self._add_user_marks(button, line, value)

    def statistics_country(self, username):
        return next((transfer.country for transfer in self._select() if transfer.username == username), None)

    def _add_user_marks(self, button, line, username):
        """The menu of the user, and the red mark if they are banned."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel

        mark = Gtk.Image(icon_name="sd-prohibited-symbolic", valign=Gtk.Align.CENTER)
        mark.sd_username = username
        add_css_class(mark, "sd-banned-mark")
        update_banned_mark(mark, username)
        line.append(mark)
        marks = self.own_profile.stats_ban_marks
        previous = getattr(self, "_highlight_mark", None)

        if previous in marks:
            marks.remove(previous)

        self._highlight_mark = mark
        marks.append(mark)

        def popup(pos_x, pos_y):
            popup_person_menu(self.own_profile.users_view.window.application, button, username, pos_x, pos_y)
            return True

        add_context_click(button, popup)
