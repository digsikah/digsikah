# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The pictures of artists that were added without you, a page at a time: you click those that are wrong, and going on
says that the others are fine. At the end, or when you ask, those you clicked are changed one after another. What you
have been through is remembered page by page, and what you clicked too: stop whenever you like."""

from gi.repository import GLib
from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.sdartistcell import RING_ROOM
from pynicotine.gtkgui.sdartistcell import ArtistCell
from pynicotine.gtkgui.sdartistcell import get_artist_counts
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import stand_on_line
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdartistpicture import MARKED
from pynicotine.sdartistpicture import UNSEEN
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_to_list
from pynicotine.sdartistpicture import read_list
from pynicotine.sdartistpicture import remove_from_list
from pynicotine.sdartistpicture import set_list
from pynicotine.utils import humanize

COLUMN_WIDTH = 148     # about: the columns fill the page
MIN_CIRCLE_SIZE = 104  # as many rows as there's room for with circles like this one, and then as large as they can be
TEXTS_HEIGHT = 4 + 8 + 20 + 16
GAP = 16
MAX_ROW_GAP = 32
MARGIN = 16
TOP_MARGIN = 12


class ReviewCell(ArtistCell):
    """An artist: a click marks their picture to be changed, and another one takes the mark away."""

    __gtype_name__ = "DigsikahReviewCell"

    def __init__(self, page, on_clicked):

        super().__init__(page, COLUMN_WIDTH)
        self.on_clicked = on_clicked
        self.set_hexpand(False)
        self.cell.remove(self.cover_box)
        self.cover_box.set_margin_top(0)
        overlay = Gtk.Overlay(child=self.cover_box, halign=Gtk.Align.CENTER, margin_top=4)
        self.mark = Gtk.Image(icon_name="sd-dismiss-symbolic", visible=False, can_target=False)
        add_css_class(self.mark, "sd-picture-mark")
        overlay.add_overlay(self.mark)
        self.cell.prepend(overlay)

    def open(self):
        self.on_clicked(self)

    def show_picture(self, item, is_marked):

        text = _("To be changed") if is_marked else item.genre or get_artist_counts(item)
        self.show_item(item, text)
        set_name(self, f"{item.name}, {text}")
        self.mark.set_visible(is_marked)
        set_css_class(self, "sd-marked", is_marked)

    def update_playing(self):
        """What is playing has nothing to do with it here."""


class PicturePage(Gtk.Widget):
    """The artists that fit, never scrolled. on_size() when there's room for more or for fewer."""

    __gtype_name__ = "DigsikahPicturePage"

    def __init__(self, on_size):

        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.on_size = on_size
        self.cells = []
        self.num_columns = 1
        self.num_rows = 1
        self.circle_size = COLUMN_WIDTH
        self._size = None

    @property
    def num_cells(self):
        """How many fit, or 0 until it's known."""
        return self.num_columns * self.num_rows if self._size is not None else 0

    def do_measure(self, orientation, _for_size):

        for cell in self.cells:
            cell.measure(orientation, -1)

        size = MIN_CIRCLE_SIZE + TEXTS_HEIGHT + 2 * TOP_MARGIN if orientation == Gtk.Orientation.VERTICAL else 0
        size = round(size * get_ui_scale())
        return size, size, -1, -1

    def _fit(self, width, height):

        width = width / get_ui_scale() - 2 * MARGIN
        height = height / get_ui_scale() - 2 * TOP_MARGIN
        self.num_columns = max(2, round((width + GAP) / (COLUMN_WIDTH + GAP)))
        self.num_rows = max(1, int((height + GAP) // (MIN_CIRCLE_SIZE + TEXTS_HEIGHT + GAP)))
        self.circle_size = int(max(MIN_CIRCLE_SIZE, min(
            (width - GAP * (self.num_columns - 1)) / self.num_columns - RING_ROOM,
            (height + GAP) / self.num_rows - GAP - TEXTS_HEIGHT)))

    def do_size_allocate(self, width, height, _baseline):

        if (width, height) != self._size:
            self._size = (width, height)
            self._fit(width, height)
            # Its cells can't change while they are being given their place
            after_layout(self, self.on_size)

        scale = get_ui_scale()
        gap, margin, top_margin = GAP * scale, MARGIN * scale, TOP_MARGIN * scale
        cell_width = (width - 2 * margin + gap) / self.num_columns - gap
        cell_height = (self.circle_size + TEXTS_HEIGHT) * scale
        spare = height - 2 * top_margin - self.num_rows * cell_height
        row_gap = min(MAX_ROW_GAP * scale, max(0, spare / max(1, self.num_rows - 1)))

        for index, cell in enumerate(self.cells):
            row, column = divmod(index, self.num_columns)
            place = Gdk.Rectangle()
            place.x = round(margin + column * (cell_width + gap))
            place.y = round(top_margin + row * (cell_height + row_gap))
            place.width = max(round(cell_width), cell.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
            place.height = max(round(cell_height), cell.measure(Gtk.Orientation.VERTICAL, place.width)[0])
            cell.size_allocate(place, -1)

    def set_num_cells(self, num_cells, create_cell):
        """Made once for all the pages."""

        while len(self.cells) < num_cells:
            cell = create_cell()
            cell.set_parent(self)
            self.cells.append(cell)

        while len(self.cells) > num_cells:
            self.cells.pop().unparent()

    def do_dispose(self):

        while self.cells:
            self.cells.pop().unparent()


class PictureReview:

    def __init__(self, page, on_change, on_finished):
        """page: the CollectionPage. on_change(file names of the marked, on_done): they are changed now. on_finished():
        there is nothing else to go through, or it's enough for today."""

        self.page = page
        self.on_change = on_change
        self.on_finished = on_finished
        self.items = []       # [ArtistItem], also those you have already been through
        self.file_names = {}  # name: as in the lists
        self.marked = set()   # file names
        self.index = 0        # of the first one of the page

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, vexpand=True, visible=False)
        self.widget.append(self._build_bar())
        self.picture_page = PicturePage(self._show_page)
        self.widget.append(self.picture_page)

    def _build_bar(self):

        header = Gtk.Box(spacing=8)
        add_css_class(header, "sd-collection-header")
        texts = Gtk.Box(spacing=12, hexpand=True)
        texts.append(new_label(_("Click the pictures that aren't right"), css_classes=("sd-body-strong",)))
        self.marked_label = new_label(css_classes=("sd-t2",))
        texts.append(self.marked_label)
        header.append(texts)

        self.count_label = new_label(css_classes=("sd-t2",), ellipsize=False)
        self.count_label.set_margin_end(4)  # 12 in all, as in the header of every box
        header.append(self.count_label)
        self.previous_button = Gtk.Button(icon_name="sd-chevron-left-symbolic", valign=Gtk.Align.CENTER,
                                          tooltip_text=_("Previous ones"))
        set_name(self.previous_button, _("Previous ones"))
        self.previous_button.connect("clicked", self.on_previous)
        header.append(self.previous_button)
        self.change_button = Gtk.Button()
        self.change_button.connect("clicked", self.on_change_now)
        header.append(self.change_button)
        self.next_button = Gtk.Button()
        add_css_class(self.next_button, "suggested-action")
        self.next_button.connect("clicked", self.on_next)
        header.append(self.next_button)
        later_button = Gtk.Button(label=_("Later"))
        later_button.connect("clicked", lambda *_args: self.on_finished())
        header.append(later_button)

        for button in (self.change_button, self.next_button, later_button):
            button.set_valign(Gtk.Align.BASELINE_CENTER)

        stand_on_line(header)
        return header

    @property
    def is_open(self):
        return bool(self.items)

    def open(self, items):
        """items: those with a picture that you haven't been through."""

        self.items = items
        self.file_names = {item.name: ArtistPicture(item.name).file_name for item in items}
        self.marked = read_list(MARKED) & set(self.file_names.values())
        self.index = 0
        self._show_page()
        self._focus_next()

    def close(self):

        if self.items:
            self.items = []
            self.file_names = {}
            self.marked = set()
            # Without its cells, the pictures aren't kept for nothing
            self.picture_page.set_num_cells(0, self._create_cell)

    def _focus_next(self):
        """Once it's in sight: Enter goes on."""
        GLib.idle_add(lambda: self.next_button.get_mapped() and self.next_button.grab_focus() and False)

    def _create_cell(self):
        return ReviewCell(self.page, self.on_cell_clicked)

    def _get_page_items(self):
        return self.items[self.index:self.index + self.picture_page.num_cells]

    def _show_page(self):

        items = self._get_page_items()

        if not items:
            # Not in sight yet
            return

        self.picture_page.set_num_cells(len(items), self._create_cell)

        for cell, item in zip(self.picture_page.cells, items):
            cell.set_size(self.picture_page.circle_size + RING_ROOM)
            cell.show_picture(item, self.file_names[item.name] in self.marked)

        self.picture_page.queue_allocate()
        self._update_bar()

    def _update_bar(self):

        num_items = len(self.items)
        last = min(self.index + self.picture_page.num_cells, num_items)
        is_last_page = last == num_items
        self.count_label.set_label(_("%(first)s–%(last)s of %(total)s") % {
            "first": humanize(self.index + 1), "last": humanize(last), "total": humanize(num_items)})
        num_marked = len(self.marked)
        self.marked_label.set_label(ngettext(
            "%(num)s to change at the end", "%(num)s to change at the end", num_marked) % {
                "num": humanize(num_marked)} if num_marked else "")
        self.change_button.set_label(ngettext("Change it now", "Change them now", num_marked))
        self.change_button.set_visible(num_marked > 0 and not is_last_page)
        self.previous_button.set_visible(self.index > 0)
        self.next_button.set_label(
            _("Next ones") if not is_last_page
            else ngettext("Change it", "Change them", num_marked) if num_marked else _("Done"))

    def on_cell_clicked(self, cell):

        file_name = self.file_names[cell.item.name]

        if file_name in self.marked:
            self.marked.discard(file_name)
            remove_from_list(MARKED, file_name)
        else:
            self.marked.add(file_name)
            add_to_list(MARKED, file_name)
            add_to_list(UNSEEN, file_name)  # you may have come back to it

        cell.show_picture(cell.item, file_name in self.marked)
        self._update_bar()

    def on_previous(self, *_args):
        self.index = max(0, self.index - self.picture_page.num_cells)
        self._show_page()

        if not self.index:
            self._focus_next()

    def on_next(self, *_args):

        items = self._get_page_items()

        if not items:
            return

        set_list(UNSEEN, read_list(UNSEEN) - ({self.file_names[item.name] for item in items} - self.marked))

        if self.index + len(items) < len(self.items):
            self.index += len(items)
            self._show_page()
        elif self.marked:
            self.on_change(set(self.marked), self.on_finished)
        else:
            self.on_finished()

    def on_change_now(self, *_args):
        self.on_change(set(self.marked), self.update)

    def update(self):
        """Some have another picture, or none. Those without any stay in their place until you go on."""

        if not self.items:
            return

        self.marked &= read_list(MARKED)

        for cell in self.picture_page.cells:
            cell.cell.cover.clear()

        self._show_page()
        self._focus_next()
