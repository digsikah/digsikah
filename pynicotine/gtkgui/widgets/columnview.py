# SPDX-FileCopyrightText: 2026 Nicotine+ Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A list built on Gtk.ColumnView with the same interface as TreeView.

GtkTreeView can't do the selection pill, the 1 + 3 px progress bar, rows with buttons inside or screen readers,
and it's deprecated since GTK 4.10. This class keeps TreeView's methods (add_row, get_row_value, set_row_values,
iterators, select_row, expand_row...), so that Transfers and Search can use it without being rewritten.

- An "iterator" is a Row object. Rows keep their values in a list, in column order.
- Trees: each row has a Gio.ListStore of children, shown with Gtk.TreeListModel.
- Sorting: Gtk.SortListModel with the column's sorter, then the default sort column."""

import time
import weakref

from html import escape
from itertools import islice

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.accelerator import Accelerator
from pynicotine.gtkgui.widgets.sdbars import SmoothBars
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_text_scale
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled
from pynicotine.gtkgui.widgets.treeview import LIVE_TREE_VIEWS
from pynicotine.gtkgui.widgets.treeview import TreeView
from pynicotine.i18n import elide_before_name
from pynicotine.sdowned import LOSSLESS_EXTENSIONS
from pynicotine.sdsongs import has_quality
from pynicotine.sdsongs import is_song
from pynicotine.slskmessages import FileAttributes
from pynicotine.utils import get_decimal_separator
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key


class Row(GObject.Object):
    """One row of the list. Works as TreeView's "iterator"."""

    def __init__(self, values, parent=None):

        super().__init__()

        self.values = values
        self.parent = parent
        self.children = None
        self.is_in_tree = False    # it gets a list for its children when GTK asks
        self.order_key = None  # (round, its place in the default order), see _get_order_key()
        self.load_children = None  # adds its children, the first time they're needed
        self.cells = set()

    def __hash__(self):
        return id(self)

    def __eq__(self, other):
        return self is other


class _HeldModel(GObject.Object, Gio.ListModel):
    """The rows of the tree, or those there were when it was held. The list on screen then hears of all the changes at
    once: it keeps the cells of the rows that are still there, instead of building every one again."""

    def __init__(self, source):

        super().__init__()

        self.source = None
        self._handler_id = None
        self._held_items = None
        self.set_source(source)

    def do_get_item_type(self):
        return Gtk.TreeListRow.__gtype__

    def do_get_n_items(self):

        if self._held_items is not None:
            return len(self._held_items)

        return self.source.get_n_items() if self.source is not None else 0

    def do_get_item(self, position):

        if self._held_items is not None:
            return self._held_items[position] if position < len(self._held_items) else None

        return self.source.get_item(position) if self.source is not None else None

    def set_source(self, source):

        num_items = self.get_n_items()

        if self._handler_id is not None:
            self.source.disconnect(self._handler_id)
            self._handler_id = None

        self.source = source
        self._held_items = None

        if source is not None:
            self._handler_id = source.connect("items-changed", self._on_items_changed)

        self.items_changed(0, num_items, self.get_n_items())

    def hold(self):
        self._held_items = [self.source.get_item(position) for position in range(self.source.get_n_items())]

    def release(self):

        num_items = len(self._held_items)
        self._held_items = None
        self.items_changed(0, num_items, self.get_n_items())

    def _on_items_changed(self, _source, position, num_removed, num_added):
        if self._held_items is None:
            self.items_changed(position, num_removed, num_added)


class _Cell:
    """The widgets of one cell while it's bound to a row."""

    __slots__ = ("view", "column_id", "column_data", "widget", "label", "expander", "row", "list_item",
                 "start_image", "end_image", "tag_image", "tag_label", "button_image", "button_label", "subtitle_label",
                 "bar_row")

    def __init__(self, view, column_id, column_data):

        self.view = view
        self.column_id = column_id
        self.column_data = column_data
        self.widget = None
        self.label = None
        self.expander = None
        self.row = None
        self.list_item = None
        self.start_image = None
        self.end_image = None
        self.tag_image = None
        self.tag_label = None
        self.button_image = None
        self.button_label = None
        self.subtitle_label = None
        self.bar_row = None

    def update(self):

        row = self.row

        if row is None:
            return

        view = self.view
        column_data = self.column_data
        column_type = column_data["column_type"]
        target = self.label

        if column_type == "button":
            # Virtual column: the callback says what the button of this row is ("" = none)
            label, css_class, *icon_name = column_data["label_callback"](view, row)
            target.set_visible(bool(label or icon_name and icon_name[0]))

            if self.button_label.get_label() != label:
                self.button_label.set_label(label)

            self.button_label.set_visible(bool(label))

            # Optional icon before the text, e.g. the magnifier of "Find Missing"
            icon_name = icon_name[0] if icon_name else None
            self.button_image.set_visible(bool(icon_name))
            self.button_image.set_from_icon_name(icon_name)

            for other_class in column_data.get("css_classes", ()):
                if other_class != css_class:
                    target.remove_css_class(other_class)

            if css_class:
                target.add_css_class(css_class)

            value = None
        elif column_data.get("icon_callback") is not None:
            # Virtual icon column: the callback says which icon this row has, e.g. "›" on folders
            value = column_data["icon_callback"](view, row)
        else:
            value = row.values[view.column_index[self.column_id]]

        if column_type in {"text", "number"}:
            text_callback = column_data.get("text_callback")

            if text_callback is not None:
                # Text made from several values of the row (the stored value stays as it is)
                value = text_callback(view, row)

            text = "" if value is None else str(value)

            if column_data.get("use_markup"):
                if target.get_label() != text:
                    target.set_markup(text)

            elif target.get_text() != text:
                target.set_text(text)

            if self.subtitle_label is not None:
                subtitle = column_data["subtitle_callback"](view, row) or ""

                if self.subtitle_label.get_text() != subtitle:
                    self.subtitle_label.set_text(subtitle)

                self.subtitle_label.set_visible(bool(subtitle))

            underline_column = column_data.get("text_underline_column")
            weight_column = column_data.get("text_weight_column")

            if underline_column or weight_column:
                attributes = Pango.AttrList()

                if underline_column:
                    underline = row.values[view.column_index[underline_column]]

                    if underline:
                        attributes.insert(Pango.attr_underline_new(underline))

                if weight_column:
                    weight = row.values[view.column_index[weight_column]]

                    if weight:
                        attributes.insert(Pango.attr_weight_new(weight))

                target.set_attributes(attributes)

            if self.start_image is not None:
                # Icon before the text that changes with the row, e.g. a folder among files
                start_icon_class = None

                if column_data.get("start_icon_callback"):
                    # (icon, CSS class) or (None, None), e.g. the error icon of a failed transfer
                    start_icon_name, start_icon_class = column_data["start_icon_callback"](view, row)
                else:
                    start_icon_name = row.values[view.column_index[column_data["start_icon_column"]]]

                self.start_image.set_visible(bool(start_icon_name))
                self.start_image.set_from_icon_name(start_icon_name or None)

                if column_data.get("start_icon_tooltip_callback"):
                    self.start_image.set_tooltip_text(column_data["start_icon_tooltip_callback"](view, row))

                for other_class in column_data.get("start_icon_classes", ()):
                    if other_class != start_icon_class:
                        self.start_image.remove_css_class(other_class)

                if start_icon_class:
                    self.start_image.add_css_class(start_icon_class)

            if self.end_image is not None:
                # Small icon after the text, e.g. the lock of a locked folder
                if column_data.get("end_icon_callback"):
                    # (icon, CSS class, what a screen reader says) or (None, None, None)
                    end_icon_name, end_icon_class, end_icon_label = column_data["end_icon_callback"](view, row)

                    if end_icon_name:
                        add_css_class(self.end_image, end_icon_class)
                        self.end_image.update_property([Gtk.AccessibleProperty.LABEL], [end_icon_label])
                else:
                    end_icon_name = row.values[view.column_index[column_data["end_icon_column"]]]

                self.end_image.set_visible(bool(end_icon_name))
                self.end_image.set_from_icon_name(end_icon_name or None)

            if self.tag_label is not None:
                # A mark after the text, e.g. "✓ you have it" in search results: (words, icon, whether the icon is
                # enough). Without the words, they go to its tooltip and to screen readers
                tag_text, tag_icon_name, is_icon_only = column_data["tag_callback"](view, row)
                tag_tooltip = tag_text[:1].upper() + tag_text[1:] if is_icon_only else None

                self.tag_label.set_visible(bool(tag_text) and not is_icon_only)
                self.tag_image.set_visible(bool(tag_text))
                self.tag_image.set_from_icon_name(tag_icon_name)
                self.tag_image.set_tooltip_text(tag_tooltip)
                self.tag_image.update_property([Gtk.AccessibleProperty.LABEL], [tag_tooltip or ""])

                if tag_text and self.tag_label.get_label() != tag_text:
                    self.tag_label.set_label(tag_text)

        elif column_type == "progress":
            fraction = max(min((value or 0) / 100, 1), 0)

            # It glides only while it's the same row: one that comes in while scrolling starts at its own value
            view.smooth_bars.set_fraction(target, fraction, glide=self.bar_row is row)
            self.bar_row = row

            class_callback = column_data.get("progress_class_callback")

            if class_callback is not None:
                # The colour of the bar says the state, e.g. soft green when finished (Transfers)
                wanted = class_callback(view, row)

                for css_class in ("sd-done", "sd-paused", "sd-error"):
                    if css_class == wanted:
                        target.add_css_class(css_class)
                    else:
                        target.remove_css_class(css_class)

        elif column_type == "icon":
            target.set_from_icon_name(value or None)

        elif column_type == "toggle":
            if target.get_active() != bool(value):
                target.set_active(bool(value))

        sensitive_column = column_data.get("sensitive_column")

        if sensitive_column:
            sensitive = row.values[view.column_index[sensitive_column]]
            self.widget.set_sensitive(True if sensitive is None else bool(sensitive))

        children = row.children
        is_group = view.has_tree and (row.load_children is not None
                                      or (children is not None and children.get_n_items() > 0))

        if is_group and view.flatten_single_child_groups and children.get_n_items() == 1:
            # A folder with only one file is shown as that file, in one row
            is_group = False

        if self.expander is not None:
            self.expander.set_hide_expander(not is_group)

        if view.group_row_class:
            self._set_row_class(view.group_row_class, is_group)

        if view.banned_row_callback is not None:
            self._set_row_class("sd-banned-row", view.banned_row_callback(view, row))

    def _set_row_class(self, css_class, active):
        """Mark the cells of a whole row (e.g. an album row). Changing the row widget
        itself from a cell makes GTK crash, so the cells carry the style."""

        cell_widget = (self.expander or self.widget).get_parent()

        if cell_widget is None:
            return

        if active:
            cell_widget.add_css_class(css_class)
        else:
            cell_widget.remove_css_class(css_class)


def add_unselect_on_empty_click(scrolled_window, selection, can_unselect=None, is_grid=False):
    """Click on the empty part of a list (below the rows, or beside them) to clear the selection,
    as in Windows lists. Ctrl or Shift + click keeps it, to add more rows. can_unselect() may say not to, in a list with
    ticks. selection: anything with unselect_all(). is_grid: what you select are the buttons of each row, and the space
    around them is empty."""

    taken = {"header", "scrollbar", "button", "check", "entry", "link"}

    if not is_grid:
        taken.add("row")

    def on_pressed(gesture, _num_press, pos_x, pos_y):

        state = gesture.get_current_event_state()

        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK):
            return

        if can_unselect is not None and not can_unselect():
            return

        widget = scrolled_window.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        while widget is not None and widget is not scrolled_window:
            if widget.get_css_name() in taken:
                return

            widget = widget.get_parent()

        selection.unselect_all()

    gesture = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
    gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    gesture.connect("pressed", on_pressed)
    scrolled_window.add_controller(gesture)


def show_focus_among_selected(view, selection):
    """With one row selected, its background says where the keyboard is; with several, the style has to say in which."""

    def on_selection_changed(*_args):
        if selection.get_selection().get_size() > 1:
            add_css_class(view, "sd-many-selected")
        else:
            view.remove_css_class("sd-many-selected")

    selection.connect("selection-changed", on_selection_changed)


# The lists that are open, so Reset window and column sizes can reach them
LIVE_COLUMN_VIEWS = weakref.WeakSet()


def _forget_saved_widths(column_config):
    """Takes every saved width out of the columns' settings (also the nested ones, per tab), and keeps which
    columns are visible and how they're sorted."""

    if not isinstance(column_config, dict):
        return

    column_config.pop("width", None)

    for value in column_config.values():
        _forget_saved_widths(value)


def update_all_cells():
    """The rows on screen are drawn again, for the colours written in their text."""

    for view in list(LIVE_COLUMN_VIEWS):
        view.update_cells()


def reset_all_column_widths():
    """Every column of every list goes back to its default width. Closed lists pick it up the next time they open;
    open ones change at once."""

    _forget_saved_widths(config.sections["columns"])

    for view in list(LIVE_COLUMN_VIEWS):
        view.on_reset_column_widths()

    for view in list(LIVE_TREE_VIEWS):
        view.on_reset_column_widths()


class ColumnTreeView:

    RESORT_DELAY = 1
    # After a rebuild: the rows that fit on screen first (never more than these), and how many more in each step after
    # that. GTK keeps about 200 rows ready around the ones you see, and making them all in one go is what takes longest
    FIRST_ROWS = 60
    LOWEST_ROW_HEIGHT = 28
    REVEAL_ROWS = 40
    REVEAL_UNTIL = 210
    REVEAL_PAUSE = 10  # ms, for clicks and drawing
    ALL_ROWS = GLib.MAXUINT32

    def __init__(self, window, parent, columns, has_tree=False, multi_select=False,
                 persistent_sort=False, persistent_widths=True, name=None, secondary_name=None,
                 activate_row_callback=None, focus_in_callback=None, select_row_callback=None,
                 delete_accelerator_callback=None, search_entry=None, column_overrides=None, *,
                 group_sort_callback=None):

        if column_overrides:
            columns = {column_id: {**column_data, **column_overrides.get(column_id, {})}
                       for column_id, column_data in columns.items()}

            # Extra columns that only show something (e.g. a button) and store no value
            for column_id, column_data in column_overrides.items():
                if column_data.get("virtual"):
                    columns[column_id] = column_data

        LIVE_COLUMN_VIEWS.add(self)
        self.window = window
        self.multi_select = multi_select
        self.iterators = {}
        self._header_controllers = ()
        self._handlers = []       # [(what it's connected to, handler id)], see _let_go_callbacks()
        self._waiting_rows = {}  # key: what add_rows() needs to make the row
        self._waiting_timer_id = None
        self._keeps_place = False
        self._num_round_rows = 0  # rows added in this round of the main loop
        self._round_idle_id = None
        self._apart = None        # see _set_apart()
        self._new_children = (None, [])  # (group, its new rows) while the list is apart
        self._is_rebuilding = False
        self._replaced_rows = []  # by begin_rebuild(), until the new ones show
        self._resize_column = None
        # [(column, start width, minimum width)] on each side of the line, the nearest to it first
        self._resize_left = []
        self._resize_right = []
        # {column id: width} chosen by the user (or the default). A narrower window shows less, without forgetting them
        self._wanted_widths = {}
        self._last_resize_press = (None, 0)
        self._resizable_column_ids = set()
        self._default_widths = {}  # Width of each column before any drag, to go back to it
        self._narrow_widths = {}   # What the name keeps in a narrow list, and what the others give for it
        self._is_narrow = False
        self._compact_hidden = set()  # Columns hidden only while the window is narrow
        self._column_actions = None
        self.has_tree = has_tree
        self.column_index = {}
        self._columns = columns
        # Own key: columns saved by Nicotine+ (or imported from it) would bring back its widths and hidden columns, e.g.
        # the file type icons
        self._widget_name = f"sd_{name}" if name else name
        self._secondary_name = secondary_name
        self._persistent_sort = persistent_sort
        self._persistent_widths = persistent_widths
        self._iterator_key_column = 0
        self._default_sort_column = None
        self._default_sort_descending = False
        self._view_columns = {}
        self._expander_column_id = None
        self._frozen = False
        self._resort_timer_id = None
        self._last_resort_time = 0
        self._resort_idle_id = None
        self.sort_round = 0  # Goes up each time the whole list is sorted again
        self._sorted_column = None
        self._descending_column_ids = set()
        self._is_default_order = True
        self._activate_row_callback = activate_row_callback
        self._select_row_callback = select_row_callback
        self.group_row_class = None
        self.banned_row_callback = None  # Whether a row is of someone you banned: all of it steps back to grey
        self.flatten_single_child_groups = False  # A group of one row is shown as that row
        self.default_sort_key_callback = None
        self._search_entry = search_entry  # type-to-search is not supported yet
        self._column_menu = None
        self._column_popover = None

        for index, (column_id, column_data) in enumerate(columns.items()):
            if column_data.get("virtual"):
                continue

            self.column_index[column_id] = index

            if column_data.get("iterator_key"):
                self._iterator_key_column = index

            default_sort_type = column_data.get("default_sort_type")

            if default_sort_type:
                self._default_sort_column = index
                self._default_sort_descending = (default_sort_type == "descending")

        self._pending_removals = {}
        self._row_to_show = None
        self._removal_idle_id = None
        self.root_store = self.tree_model = self._tree_handler_id = None
        self._create_stores()

        self.widget = Gtk.ColumnView(
            show_row_separators=False, show_column_separators=False, reorderable=True, hexpand=True, vexpand=True)
        self.widget.x_pos = None
        add_css_class(self.widget, "sd-columnview")
        self.smooth_bars = SmoothBars(self.widget)

        self._is_fit_queued = False
        self._hadjustment = parent.get_hadjustment()
        self._connect(self._hadjustment, "notify::page-size", self._queue_fit_columns)
        self._create_columns()

        self._default_sorter = Gtk.CustomSorter.new(self._compare_default_rows)
        self._sorter = Gtk.MultiSorter()

        self._group_sort_callback = group_sort_callback
        self._group_sorter = None

        if group_sort_callback is not None:
            # Always first, whatever column and direction you sort by: e.g. folders before files, as in File Explorer.
            # The callback returns a number; smaller goes first.
            self._group_sorter = Gtk.CustomSorter.new(self._compare_groups)
            self._sorter.append(self._group_sorter)

        # Before the list hears of it and sorts the rows, so the comparisons already know the new direction
        self._connect(self.widget.get_sorter(), "changed", self._on_column_sort_changed)
        self._sorter.append(self.widget.get_sorter())
        self._sorter.append(self._default_sorter)
        self._row_sorter = Gtk.TreeListRowSorter.new(self._sorter)
        self._held_model = _HeldModel(self.tree_model)
        self.sort_model = Gtk.SortListModel(model=self._held_model, sorter=self._row_sorter)

        # Optional filter on root rows (e.g. "Show: Incomplete Albums"); children follow their root row
        self._root_filter_callback = None
        self.hidden_rows = set()
        self._reveal_limit = None
        self._reveal_timer_id = None
        self._filter = Gtk.CustomFilter.new(self._filter_tree_row)
        self._root_answers = None  # What the filter said of each root row, while it's asked about all of them
        self._filter_model = Gtk.FilterListModel(model=self.sort_model)
        # After a rebuild it lets the first rows through, and then the next ones a few at a time
        self.view_model = Gtk.SliceListModel(model=self._filter_model, size=self.ALL_ROWS)

        if multi_select:
            self.selection = Gtk.MultiSelection(model=self.view_model)

            # Drag the mouse over the rows to select several, as in SoulseekQt
            self.widget.set_enable_rubberband(True)
        else:
            self.selection = Gtk.SingleSelection(model=self.view_model, autoselect=False, can_unselect=True)

        self.widget.set_model(self.selection)
        parent.set_child(self.widget)
        add_css_class(parent, "sd-list-card")

        # GTK keeps the view anchored to a row, so rows sorted in above it push the
        # list down. When the list was at the top, keep it there while rows arrive.
        self._keep_top_timer_id = None
        self._vadjustment = parent.get_vadjustment()
        self._connect(self._vadjustment, "value-changed", self.on_vadjustment_changed)
        self._connect(self.view_model, "items-changed", self.on_items_changed)

        # On Windows the list could stay empty after rows arrived, or after coming back to a tab, until it was scrolled.
        # Anchor it again to the first row in those cases
        self._scroll_top_idle_id = None
        self._stay_at_top_idle_id = None
        self._connect(self.widget, "map", self.on_map)

        # For a list that fills up downwards, as a chat: it opens at its end, and stays there while rows arrive if you
        # were there. Only in its own order; sorted by a column the new ones can go anywhere
        self.follows_end = False
        self._end_frames = []
        self._wants_end = True
        self._scroll_end_idle_id = None

        self._connect(self.widget, "activate", self.on_activate)

        if select_row_callback:
            self._connect(self.selection, "selection-changed", self.on_selection_changed)

        if focus_in_callback:
            focus_controller = Gtk.EventControllerFocus()
            focus_controller.connect("enter", self.on_focus_in, focus_in_callback)
            self.widget.add_controller(focus_controller)

        # Right click selects the row under the pointer, before the context menu opens
        click_controller = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        click_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click_controller.connect("pressed", self.on_secondary_click)
        self.widget.add_controller(click_controller)
        self.widget.sd_select_row_at = self.select_row_at

        # A click on the empty space under the rows clears the selection, as in Windows
        add_unselect_on_empty_click(parent, self.selection)
        show_focus_among_selected(self.widget, self.selection)

        Accelerator("<Primary>c", self.widget, self.on_copy_cell_data_accelerator)
        Accelerator("Left", self.widget, self.on_collapse_row_accelerator)
        Accelerator("Right", self.widget, self.on_expand_row_accelerator)

        if delete_accelerator_callback:
            for accelerator in ("Delete", "KP_Delete"):
                Accelerator(accelerator, self.widget, lambda *_args: delete_accelerator_callback(self))

        self._restore_sort()

    def destroy(self):

        self._drop_pending_removals()
        self._drop_waiting_rows()
        self._row_to_show = None
        self._apart = None
        self._new_children = (None, [])
        self._stop_reveal()

        if self._round_idle_id is not None:
            GLib.source_remove(self._round_idle_id)
            self._round_idle_id = None

        if self._resort_timer_id is not None:
            GLib.source_remove(self._resort_timer_id)
            self._resort_timer_id = None

        if self._resort_idle_id is not None:
            GLib.source_remove(self._resort_idle_id)
            self._resort_idle_id = None

        if self._keep_top_timer_id is not None:
            GLib.source_remove(self._keep_top_timer_id)
            self._keep_top_timer_id = None

        if self._scroll_top_idle_id is not None:
            GLib.source_remove(self._scroll_top_idle_id)
            self._scroll_top_idle_id = None

        if self._stay_at_top_idle_id is not None:
            GLib.source_remove(self._stay_at_top_idle_id)
            self._stay_at_top_idle_id = None

        if self._scroll_end_idle_id is not None:
            GLib.source_remove(self._scroll_end_idle_id)
            self._scroll_end_idle_id = None

        self.widget.set_model(None)
        if self._column_popover is not None:
            self._column_popover.unparent()
            self._column_popover = None

        self._let_go_callbacks()
        self._let_go_rows()

        LIVE_COLUMN_VIEWS.discard(self)

    def _connect(self, instance, signal_name, callback):
        self._handlers.append((instance, instance.connect(signal_name, callback)))

    def _let_go_callbacks(self):
        """GTK has our callbacks and they have the list: without this, a list you close would never be freed."""

        for instance, handler_id in self._handlers:
            instance.disconnect(handler_id)

        self._handlers.clear()
        header = self._get_header()

        for controller in self._header_controllers:
            header.remove_controller(controller)

        self._header_controllers = ()
        self.widget.insert_action_group("columns", None)
        self._column_actions = None
        self.widget.sd_select_row_at = None
        self.sort_model.set_model(None)
        self._held_model.set_source(None)

        if self.tree_model is not None:
            self.tree_model.disconnect(self._tree_handler_id)
            self.tree_model = None

        self._filter.set_filter_func(None)
        columns = self.widget.get_columns()

        for sorter in (self._default_sorter, self._group_sorter,
                       *(columns.get_item(index).get_sorter() for index in range(columns.get_n_items()))):
            if isinstance(sorter, Gtk.CustomSorter):
                sorter.set_sort_func(None)

        for column in tuple(columns):
            column.set_factory(None)
            self.widget.remove_column(column)

    # Columns #

    def _create_columns(self):

        column_config = {}

        if self._widget_name:
            try:
                column_config = config.sections["columns"][self._widget_name][self._secondary_name]
            except KeyError:
                column_config = config.sections["columns"].get(self._widget_name, {})

        columns = {}

        for column_id, column_data in self._columns.items():
            title = column_data.get("title")

            if title is None:
                continue

            column_type = column_data["column_type"]

            if column_data.get("expander_column"):
                self._expander_column_id = column_id

            elif self._expander_column_id is None and column_type != "icon":
                self._expander_column_id = column_id

            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self.on_setup_cell, column_id, column_data)
            factory.connect("bind", self.on_bind_cell)
            factory.connect("unbind", self.on_unbind_cell)
            factory.connect("teardown", self.on_teardown_cell)

            column = Gtk.ColumnViewColumn(title="" if column_data.get("hide_header") else title, factory=factory)
            column.set_id(column_id)
            properties = column_config.get(column_id, {}) if isinstance(column_config, dict) else {}
            width = column_data.get("width")

            if isinstance(width, int) and width > 0:
                # Default widths, at the Windows scale factor. Saved widths are already scaled. Text columns also grow
                # with the Windows text size
                text_scale = get_text_scale() if column_data.get("column_type") != "icon" else 1.0
                width = round(width * get_ui_scale() * text_scale)

            if isinstance(width, int) and width > 0 and title and not column_data.get("hide_header"):
                # Never narrower than its title, in any language ("Geschwindigkeit", "Avanzamento"): the text, the
                # header's padding and room for the sort arrow. Size is never narrower than a figure
                width = max(width, self._get_column_min_width(column))

            self._default_widths[column_id] = width
            narrow_width = column_data.get("narrow_width")

            if narrow_width:
                self._narrow_widths[column_id] = round(narrow_width * get_ui_scale() * get_text_scale())

            if (self._persistent_widths and column_type != "icon"
                    and not column_data.get("expand_column")):
                # The elastic column (File) takes what's left, so its width isn't kept: a width saved by an earlier
                # version pushed the last columns out of the window for good
                saved_width = properties.get("width")

                if isinstance(saved_width, int) and saved_width > 0:
                    # However wide: _fit_columns() keeps every column inside the view
                    width = saved_width

                    if title and not column_data.get("hide_header"):
                        # A narrow Size column saved by an earlier version cut every size ("57,8 ...") in Uploads. Same
                        # limit as when you drag its line
                        width = max(width, self._get_column_min_width(column))

            elif column_data.get("expand_column") and self._persistent_widths and isinstance(width, int):
                # Only when it was made narrower than usual, so the columns beside it keep the width they were given
                saved_width = properties.get("width")

                if isinstance(saved_width, int) and 0 < saved_width < width:
                    width = saved_width

            if isinstance(width, int) and width > 0:
                column.set_fixed_width(width)

            self._wanted_widths[column_id] = column.get_fixed_width()

            # GTK's own resizing is off: it runs first, took the drag from ours and pushed the last columns out of the
            # window. The lines between titles are dragged with _add_resize_grips()
            column.set_resizable(False)

            # Every column with a title can be resized from the line on its right, Size included. Columns without a
            # title (the ··· and row buttons) go with the column before them and have no line of their own
            if title and not column_data.get("hide_header"):
                self._resizable_column_ids.add(column_id)

            column.set_expand(bool(column_data.get("expand_column")))
            column.set_visible(bool(properties.get("visible", column_data.get("default_visible", True))))
            column.set_id(column_id)

            if not column_data.get("virtual"):
                sort_index = self.column_index[column_data.get("sort_column", column_id)]
                sort_value_callback = column_data.get("sort_value_callback")

                if sort_value_callback is not None:
                    # For rows that show something else than their value in the model, e.g. what a folder adds up to
                    column.set_sorter(Gtk.CustomSorter.new(
                        self._compare_shown_rows, (column_id, sort_value_callback)))
                else:
                    column.set_sorter(Gtk.CustomSorter.new(self._compare_rows, sort_index))

            columns[column_id] = column

        # Restore the column order of the last session
        default_order = sorted(columns, key=lambda column_id: self._columns[column_id].get("position", 1000))

        # The buttons of the rows go at the right edge whatever the saved order: a ··· in the middle of the row belonged
        # to no column
        pinned = [column_id for column_id in default_order if self._columns[column_id].get("pinned")]
        order = [column_id for column_id in [*column_config, *default_order] if column_id not in pinned]

        for column_id in order + pinned:
            column = columns.pop(column_id, None)

            if column is not None:
                self.widget.append_column(column)
                self._view_columns[column_id] = column

        self._create_column_menu()

        if any(column_data.get("header_info") for column_data in self._columns.values()):
            self._connect(self.widget, "map", self._on_map_add_header_infos)

        self._add_resize_grips()
        self._connect(self.widget, "map", self._on_columns_changed)
        self._connect(self.widget.get_columns(), "items-changed", self._on_columns_changed)

        for column in self._view_columns.values():
            self._connect(column, "notify::visible", self._on_columns_changed)

    # Column widths, as in Windows: drag the line between two titles #

    RESIZE_GRIP_WIDTH = 6  # On each side of the line. GTK's own zone is 4 px each side, too thin to hit

    def _get_header(self):

        header = self.widget.get_first_child()

        while header is not None and header.get_css_name() != "header":
            header = header.get_next_sibling()

        return header

    def _add_resize_grips(self):

        header = self._get_header()

        if header is None:
            return

        drag = Gtk.GestureDrag()
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self.on_resize_begin)
        drag.connect("drag-update", self.on_resize_update)
        drag.connect("drag-end", self.on_resize_end)
        header.add_controller(drag)

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self.on_header_motion)
        motion.connect("leave", self.on_header_leave)
        header.add_controller(motion)
        self._header_controllers = (drag, motion)

    def _get_visible_titles(self):
        """[(column, title widget)] of the visible columns, in order."""

        header = self._get_header()
        titles = []
        title = header.get_first_child() if header is not None else None

        while title is not None:
            if title.get_visible() and title.get_width() > 0:
                titles.append(title)

            title = title.get_next_sibling()

        visible_columns = [column for column in self.widget.get_columns() if column.get_visible()]
        return list(zip(visible_columns, titles))

    def _get_line_owner(self, titles, index):
        """The column resized by the line on the left of the title at index, or None if that line isn't drawn: the
        nearest column with a title before it. A column without a title (···, a row button) has no line on its
        left, and the line on its right belongs to the column with a title before it, as if it were part of it."""

        if index <= 0 or not titles[index][0].get_title():
            return None

        # Something on its right must give the room (the last column with a title), or the line would push the last
        # columns out of the view. The title on the right of the line is always one
        if not any(column.get_id() in self._resizable_column_ids for column, _title in titles[index:]):
            return None

        for column, _title in reversed(titles[:index]):
            if column.get_title():
                return column if column.get_id() in self._resizable_column_ids else None

        return None

    def _find_resize_column(self, pos_x):
        """The resizable column whose right line is under the pointer, or None."""

        header = self._get_header()
        titles = self._get_visible_titles()

        for index in range(1, len(titles)):
            column = self._get_line_owner(titles, index)

            if column is None:
                continue

            _previous_column, previous_title = titles[index - 1]
            _next_column, next_title = titles[index]
            success, bounds = previous_title.compute_bounds(header)
            next_success, next_bounds = next_title.compute_bounds(header)

            if not success or not next_success:
                continue

            # The line is drawn between two titles, which have margins: measure from the line itself, not from the end
            # of the title. Otherwise the grip misses the line by 8 px and GTK's own, thinner one takes over, which also
            # sorts the column
            right_edge = bounds.get_x() + bounds.get_width()
            line_x = (right_edge + next_bounds.get_x()) / 2

            if abs(pos_x - line_x) <= self.RESIZE_GRIP_WIDTH:
                return column, round(next_bounds.get_x() - right_edge + bounds.get_width())

        return None

    def _on_columns_changed(self, *_args):
        idle_add(self._keep_pinned_columns_last)
        idle_add(self._update_title_lines)
        self._queue_fit_columns()

    def _queue_fit_columns(self, *_args):

        if not self._is_fit_queued:
            self._is_fit_queued = True
            after_layout(self.widget, self._fit_columns)

    def _fit_columns(self):
        """Widths given in a wide window pushed the last columns out of a narrower one: there, every column gives some
        room, and gets it back when the window is wide again."""

        self._is_fit_queued = False
        view_width = round(self._hadjustment.get_page_size())

        if self._resize_column is not None or view_width <= 1 or not self.widget.get_mapped():
            return False

        self._update_narrow(view_width)
        sizes = []

        for column in self._view_columns.values():
            wanted_width = self._wanted_widths.get(column.get_id(), -1)

            if not column.get_visible() or wanted_width <= 0:
                continue

            if column.get_expand() and wanted_width >= (self._default_widths.get(column.get_id()) or 0):
                # Unless it was made narrower by hand
                wanted_width = max(wanted_width, self._narrow_widths.get(column.get_id(), 0))

            can_give = column.get_id() in self._resizable_column_ids
            min_width = min(self._get_column_min_width(column), wanted_width) if can_give else wanted_width
            default_width = self._default_widths.get(column.get_id()) or wanted_width
            usual_width = min(max(default_width, min_width), wanted_width)
            narrow_width = usual_width

            if column.get_expand():
                usual_width = narrow_width = wanted_width

            elif column.get_id() in self._narrow_widths:
                narrow_width = min(max(self._narrow_widths[column.get_id()], min_width), usual_width)

            sizes.append((column, wanted_width, usual_width, narrow_width, min_width))

        for column, width in self._get_fitted_widths(view_width, sizes).items():
            if column.get_fixed_width() != width:
                column.set_fixed_width(width)

        return False

    def _update_narrow(self, view_width):
        """The columns with "hide_when_narrow" step aside when the name no longer has its room beside the usual width
        of the others. Widths given by hand don't count: dragging a line never makes a column go away. Only on a
        change, so a column shown again from the menu stays."""

        stepping_aside = [column_id for column_id, column_data in self._columns.items()
                          if column_data.get("hide_when_narrow")]

        if not stepping_aside:
            return

        needed_width = 0

        for column_id, column in self._view_columns.items():
            if column.get_visible() or (column_id in self._compact_hidden and column_id in stepping_aside):
                needed_width += max(self._default_widths.get(column_id) or 0,
                                    self._narrow_widths.get(column_id, 0) if column.get_expand() else 0)

        is_narrow = view_width < needed_width

        if is_narrow != self._is_narrow:
            self._is_narrow = is_narrow
            self.set_compact_hidden(stepping_aside, is_narrow)

    @staticmethod
    def _get_fitted_widths(view_width, sizes):
        """sizes is a list of (column, wanted width, usual width, narrow width, minimum width). The columns that were
        made wider than usual give first, then those that can be narrower without cutting much, and then all of them,
        each in proportion to what it can give."""

        widths = {size[0]: size[1] for size in sizes}
        excess = sum(widths.values()) - view_width

        for limit_index in (2, 3, 4):
            room = {size[0]: widths[size[0]] - size[limit_index] for size in sizes}
            total_room = sum(room.values())

            if excess <= 0 or total_room <= 0:
                continue

            taken = min(excess, total_room)
            remaining_room = total_room
            excess -= taken

            for column, column_room in room.items():
                if remaining_room <= 0:
                    break

                given = round(taken * column_room / remaining_room)
                widths[column] -= given
                taken -= given
                remaining_room -= column_room

        return widths

    def _keep_shown_widths(self):
        """After a drag, what you see is what you want."""

        for column in self._view_columns.values():
            if column.get_visible():
                self._wanted_widths[column.get_id()] = column.get_fixed_width()

    def _keep_pinned_columns_last(self):
        """Another column can be dragged after the buttons of the rows: they go back to the right edge."""

        order = [column.get_id() for column in self.widget.get_columns()]
        pinned = [column_id for column_id, column_data in sorted(
            self._columns.items(), key=lambda item: item[1].get("position", 1000))
            if column_data.get("pinned") and column_id in order]

        if pinned and order[-len(pinned):] != pinned:
            for column_id in pinned:
                self.widget.insert_column(len(order) - 1, self._view_columns[column_id])

        return False

    def _update_title_lines(self):
        """Only the lines that can be dragged are drawn: every line drawn is a handle."""

        # By visibility alone: right after the list is shown its titles may have no width yet
        header = self._get_header()
        title = header.get_first_child() if header is not None else None
        titles = []

        for column in self.widget.get_columns():
            if title is None:
                break

            if column.get_visible():
                titles.append((column, title))

            title = title.get_next_sibling()

        for index, (_column, title) in enumerate(titles):
            if self._get_line_owner(titles, index) is not None:
                title.remove_css_class("sd-no-line")
            else:
                add_css_class(title, "sd-no-line")

        return False

    def _get_title_min_width(self, title):
        """Never narrower than its title: the text, the header's padding and room for the sort arrow."""

        title_width, _title_height = self.widget.create_pango_layout(title or "").get_pixel_size()
        return max(round(32 * get_ui_scale()), title_width + round(36 * get_ui_scale()))

    def _get_column_min_width(self, column):

        if not column.get_title():
            return max(self._default_widths.get(column.get_id()) or 0, round(32 * get_ui_scale()))

        min_width = self._get_title_min_width(column.get_title())
        titles = self._get_visible_titles()

        if titles and titles[0][0] == column:
            # The first one starts 8 px further in, to leave room for the pill (CSS)
            min_width += round(8 * get_ui_scale())

        if (self._columns.get(column.get_id()) or {}).get("column_type") == "number":
            # Size: never narrower than its longest figure ("1023 MB"), with its padding and the room after it
            min_width = max(min_width, self._get_figure_width(column.get_id()) + round(28 * get_ui_scale()))

        return min_width

    def _get_figure_width(self, column_id):
        """The room of the longest figure of a column of numbers. Its figures line up on the right within this room,
        which starts where the column and its title start. If they went to the right edge of the column instead, the
        line on its left would move alone, with no data following it. The title isn't aligned on the right with them:
        every title is at the same distance from its line."""

        layout = self.widget.create_pango_layout(self._columns[column_id].get("figure_sample", "1023 MB"))

        # Every digit as wide as the others, like the figures ("numeric" class)
        attributes = Pango.AttrList()
        attributes.insert(Pango.attr_font_features_new("tnum=1"))
        layout.set_attributes(attributes)
        figure_width, _figure_height = layout.get_pixel_size()

        return figure_width

    def _get_allocated_widths(self):
        """{column: width} of the visible columns, counting the margins of each title (the space up to the
        next one)."""

        header = self._get_header()
        titles = self._get_visible_titles()
        widths = {}

        for position, (column, title) in enumerate(titles):
            width = title.get_width()

            if position + 1 < len(titles):
                success, bounds = title.compute_bounds(header)
                next_success, next_bounds = titles[position + 1][1].compute_bounds(header)

                if success and next_success:
                    width = round(next_bounds.get_x() - bounds.get_x())

            elif column.get_fixed_width() > 0:
                # The last title: its own width leaves out its margins, so it seemed to have less than its minimum and
                # could give nothing
                width = max(width, column.get_fixed_width())

            widths[column] = width

        return widths

    def _get_resizable_columns_after(self, resized_column):

        columns = [column for column, _title in self._get_visible_titles()]
        index = columns.index(resized_column)

        # Not the columns of a button or an icon (···, no title): they keep their size
        return [column for column in columns[index + 1:]
                if column.get_id() in self._resizable_column_ids and column.get_title()]

    def _get_resizable_columns_before(self, resized_column):
        """The nearest first."""

        columns = [column for column, _title in self._get_visible_titles()]
        index = columns.index(resized_column)

        return [column for column in reversed(columns[:index])
                if column.get_id() in self._resizable_column_ids and column.get_title()]

    def on_resize_begin(self, gesture, start_x, _start_y):

        found = self._find_resize_column(start_x)

        if found is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return

        # Claimed: the press doesn't sort the column on the right
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        resized_column, _start_width = found

        if self._is_double_click(resized_column):
            self._reset_column_from_line(resized_column)
            return

        widths = self._get_allocated_widths()

        # The elastic columns keep exactly the width they have now, so what one column gains, the other loses
        for column, width in widths.items():
            if column.get_expand():
                column.set_fixed_width(width)

        # The line is a splitter between the two columns beside it, like the line between two panes: one gains what the
        # other gives, and nothing else moves. Only when one of them is at its minimum does the next one on that side
        # give room, so the line follows the pointer while there is any room left. Moving every column on the right as
        # a block from the start made widening File carry Size and Quality along and cut Status and Speed
        self._resize_column = resized_column
        self._resize_left = self._get_resize_sizes(
            [resized_column, *self._get_resizable_columns_before(resized_column)], widths)
        self._resize_right = self._get_resize_sizes(self._get_resizable_columns_after(resized_column), widths)

        for column, start_width, _min_width in self._resize_left + self._resize_right:
            column.set_fixed_width(start_width)

    def _get_resize_sizes(self, columns, widths):
        return [(column, widths[column], self._get_column_min_width(column)) for column in columns]

    @staticmethod
    def _get_resized_widths(offset, left, right):
        """Widths of the columns when the line between left and right moves by offset. Both are lists of
        (column, start width, minimum width), the nearest to the line first."""

        gaining, giving = (left, right) if offset > 0 else (right, left)
        widths = {column: start_width for column, start_width, _min_width in left + right}

        if not gaining or not giving:
            return widths

        remaining = abs(offset)

        for column, start_width, min_width in giving:
            given = min(remaining, max(start_width - min_width, 0))
            widths[column] -= given
            remaining -= given

        widths[gaining[0][0]] += abs(offset) - remaining
        return widths

    def on_resize_update(self, _gesture, offset_x, _offset_y):

        if self._resize_column is None:
            return

        for column, width in self._get_resized_widths(
                round(offset_x), self._resize_left, self._resize_right).items():
            column.set_fixed_width(width)

    def _restore_elastic_widths(self):
        """The elastic columns go back to their usual minimum (or less, if they have less room now), so they
        keep filling the view when the window changes size."""

        for column in self._view_columns.values():
            if column.get_expand():
                default_width = self._default_widths.get(column.get_id()) or -1
                width = column.get_fixed_width()
                column.set_fixed_width(min(default_width, width) if width > 0 and default_width > 0 else default_width)

    def on_resize_end(self, *_args):

        if self._resize_column is not None:
            # Widths are kept for the next time the window opens
            self._resize_column = None
            self._resize_left = []
            self._resize_right = []
            self._restore_elastic_widths()
            self._keep_shown_widths()
            self.save_columns()

    def _is_double_click(self, column):
        """A second press on the same line within the system's double click time. A separate gesture for it stopped
        the drag."""

        now = time.monotonic()
        last_column, last_time = self._last_resize_press
        self._last_resize_press = (column, now)
        double_click_time = Gtk.Settings.get_default().get_property("gtk-double-click-time") / 1000

        if last_column is column and now - last_time <= double_click_time:
            self._last_resize_press = (None, 0)
            return True

        return False

    def _reset_column_from_line(self, column):
        """Double click on the line between two titles: that column goes back to its default width."""

        if column.get_expand():
            # The File column has no width of its own: the line belongs to the column on its right
            columns_after = self._get_resizable_columns_after(column)
            column = columns_after[0] if columns_after else None

        if column is not None:
            self._reset_column_widths((column,))

    def _reset_column_widths(self, columns):

        for column in columns:
            column.set_fixed_width(self._default_widths.get(column.get_id()) or -1)
            self._wanted_widths[column.get_id()] = column.get_fixed_width()

        self._restore_elastic_widths()
        self._queue_fit_columns()
        self.save_columns()

    def on_reset_column_widths(self, *_args):
        self._reset_column_widths(list(self._view_columns.values()))

    def on_header_motion(self, controller, pos_x, _pos_y):

        header = controller.get_widget()
        on_line = self._resize_column is not None or self._find_resize_column(pos_x) is not None

        # Near the line a press only resizes: GTK would otherwise start moving the column to another place
        if self.widget.get_reorderable() == on_line:
            self.widget.set_reorderable(not on_line)

        self._set_header_cursor(header, "col-resize" if on_line else None)

    @staticmethod
    def _set_header_cursor(header, cursor_name):
        """The ↔ cursor goes on the titles, not on the header: GTK's own header motion handler sets the header's
        cursor back to none on every move when no column is resizable in GTK's way, so the cursor never showed.
        The cursor of the title under the pointer wins over the header's."""

        if cursor_name:
            header.add_css_class("sd-on-resize-line")
        else:
            header.remove_css_class("sd-on-resize-line")

        title = header.get_first_child()

        while title is not None:
            cursor = title.get_cursor()

            if (cursor.get_name() if cursor is not None else None) != cursor_name:
                title.set_cursor_from_name(cursor_name)

            title = title.get_next_sibling()

    def on_header_leave(self, controller):

        if self._resize_column is None:
            self._set_header_cursor(controller.get_widget(), None)

    def _on_map_add_header_infos(self, *_args):
        idle_add(self._add_header_infos)

    def _add_header_infos(self):
        """Adds an info icon after the title ("Quality ⓘ"), with its explanation on hover. GTK has no API for widgets
        in a column title, so it goes inside the title GTK makes; without it, the title stays as is."""

        header = self.widget.get_first_child()

        while header is not None and header.get_css_name() != "header":
            header = header.get_next_sibling()

        if header is None:
            return False

        visible_columns = [column for column in self.widget.get_columns() if column.get_visible()]
        title_widget = header.get_first_child()

        for column in visible_columns:
            if title_widget is None:
                break

            text = self._columns.get(column.get_id(), {}).get("header_info")
            title_box = title_widget.get_first_child()

            if text and title_box is not None and not getattr(title_widget, "sd_has_info", False):
                info_icon = Gtk.Image(icon_name="sd-info-symbolic", margin_start=4)
                add_css_class(info_icon, "sd-header-info")

                if isinstance(title_box, Gtk.Box):
                    title_label = title_box.get_first_child()
                    title_box.insert_child_after(info_icon, title_label)
                    title_widget.set_tooltip_text(text)
                    title_widget.sd_has_info = True

            title_widget = title_widget.get_next_sibling()

        return False

    def _show_column_menu(self, pos_x, pos_y):

        rectangle = Gdk.Rectangle()
        rectangle.x = int(pos_x)
        rectangle.y = int(pos_y)
        rectangle.width = rectangle.height = 1

        for column_id, column in self._view_columns.items():
            # What you see now: a column that stepped aside has no ✓, and one click brings it back
            action = self._column_actions.lookup_action(f"toggle-{column_id}")

            if action is not None:
                action.set_state(GLib.Variant.new_boolean(column.get_visible()))

        # Only parent the popover while it is shown: an extra child inside the
        # ColumnView makes GTK abort when the list grabs focus
        popover = Gtk.PopoverMenu(menu_model=self._column_menu, has_arrow=False, halign=Gtk.Align.START)
        popover.set_parent(self.widget)
        popover.set_pointing_to(rectangle)
        popover.connect("closed", self._on_column_menu_closed)
        self._column_popover = popover
        popover.popup()

    def _on_column_menu_closed(self, popover):
        idle_add(self._unparent_column_menu, popover)

    def _unparent_column_menu(self, popover):

        popover.unparent()

        if self._column_popover is popover:
            self._column_popover = None

        return False

    def _create_column_menu(self):

        action_group = Gio.SimpleActionGroup()
        menu = Gio.Menu()

        for column_id, column in self._view_columns.items():
            title = self._columns[column_id].get("title")

            if not title:
                continue

            action = Gio.SimpleAction.new_stateful(
                f"toggle-{column_id}", None, GLib.Variant.new_boolean(column.get_visible()))
            action.connect("change-state", self.on_toggle_column, column)
            action_group.add_action(action)
            menu.append(title, f"columns.toggle-{column_id}")

        # Back to the default widths, after dragging the lines between the titles
        action = Gio.SimpleAction(name="reset-widths")
        action.connect("activate", self.on_reset_column_widths)
        action_group.add_action(action)

        reset_section = Gio.Menu()
        reset_section.append(_("Default column widths"), "columns.reset-widths")
        menu.append_section(None, reset_section)

        self.widget.insert_action_group("columns", action_group)
        self._column_actions = action_group

        self._column_menu = menu
        self._column_popover = None

    def on_toggle_column(self, action, state, column):

        visible_columns = [i_column for i_column in self._view_columns.values() if i_column.get_visible()]

        if not state.get_boolean() and len(visible_columns) <= 1:
            # Keep at least one column
            return

        action.set_state(state)
        self._compact_hidden.discard(column.get_id())
        column.set_visible(state.get_boolean())

    def on_setup_cell(self, _factory, list_item, column_id, column_data):

        column_type = column_data["column_type"]
        cell = _Cell(self, column_id, column_data)

        if column_type in {"text", "number"}:
            label = Gtk.Label(
                xalign=1 if column_type == "number" else 0,
                ellipsize=column_data.get("ellipsize", Pango.EllipsizeMode.END), single_line_mode=True)

            if column_type == "number" or column_data.get("tabular"):
                add_css_class(label, "numeric")

            if column_type == "number":
                # A right-aligned figure needs more room before the next column, which starts on the left, as File
                # Explorer leaves after Size
                add_css_class(label, "sd-number-cell")
                label.set_halign(Gtk.Align.START)
                # With the room after it (margin-right in the CSS), which GTK counts in the size request
                set_size_request_unscaled(label, self._get_figure_width(column_id) + round(12 * get_ui_scale()), -1)

            cell.label = cell.widget = label
            label_holder = label

            if column_data.get("subtitle_callback"):
                # A second, grey line under the text, as in the two-line rows of a narrow list (the files beside a
                # private chat: "FLAC · 16 bits · 6:08" under the name)
                label_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
                label_holder.append(label)
                cell.subtitle_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, single_line_mode=True,
                                                visible=False)
                add_css_class(cell.subtitle_label, "sd-cell-subtitle")
                label_holder.append(cell.subtitle_label)
                cell.widget = label_holder

            if (column_data.get("start_icon") or column_data.get("start_icon_column")
                    or column_data.get("start_icon_callback")
                    or column_data.get("end_icon_column") or column_data.get("end_icon_callback")
                    or column_data.get("tag_callback")):
                # "🗀 Name 🔒", as in the folder trees
                box = Gtk.Box(spacing=8)

                if column_data.get("start_icon"):
                    start_image = Gtk.Image(icon_name=column_data["start_icon"])
                    add_css_class(start_image, "sd-cell-start-icon")
                    box.append(start_image)

                elif column_data.get("start_icon_column") or column_data.get("start_icon_callback"):
                    cell.start_image = Gtk.Image(visible=False)
                    add_css_class(cell.start_image, "sd-cell-start-icon")
                    box.append(cell.start_image)

                label.set_hexpand(False)
                box.append(label_holder)

                if column_data.get("end_icon_column") or column_data.get("end_icon_callback"):
                    cell.end_image = Gtk.Image(visible=False)
                    add_css_class(cell.end_image, "sd-cell-end-icon")
                    box.append(cell.end_image)

                if column_data.get("tag_callback"):
                    # A small icon and a grey text after the name, without a border
                    cell.tag_image = Gtk.Image(visible=False, valign=Gtk.Align.CENTER)
                    add_css_class(cell.tag_image, "sd-cell-tag-icon")
                    box.append(cell.tag_image)
                    cell.tag_label = Gtk.Label(visible=False, valign=Gtk.Align.CENTER)
                    add_css_class(cell.tag_label, "sd-cell-tag")
                    box.append(cell.tag_label)

                cell.widget = box

        elif column_type == "progress":
            progress_bar = Gtk.ProgressBar(valign=Gtk.Align.CENTER, hexpand=True)
            cell.label = cell.widget = progress_bar

        elif column_type == "icon":
            cell.label = cell.widget = Gtk.Image()

            for css_class in column_data.get("css_classes", ()):
                cell.widget.add_css_class(css_class)

        elif column_type == "button":
            button = Gtk.Button(halign=Gtk.Align.END, valign=Gtk.Align.CENTER,
                                tooltip_text=column_data.get("button_tooltip"))
            add_css_class(button, "sd-row-button")

            for css_class in column_data.get("css_classes", ()):
                add_css_class(button, css_class)

            button_box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
            cell.button_image = Gtk.Image(visible=False)
            cell.button_label = Gtk.Label()
            button_box.append(cell.button_image)
            button_box.append(cell.button_label)
            button.set_child(button_box)

            button.connect("clicked", self.on_cell_button_clicked, cell, column_data["click_callback"])
            cell.label = cell.widget = button

        elif column_type == "toggle":
            check_button = Gtk.CheckButton(halign=Gtk.Align.CENTER)
            check_button.connect("toggled", self.on_toggle_cell, cell, column_data["toggle_callback"])
            cell.label = cell.widget = check_button

        if self.has_tree and column_id == self._expander_column_id:
            cell.expander = Gtk.TreeExpander(child=cell.widget)
            list_item.set_child(cell.expander)
        else:
            list_item.set_child(cell.widget)

        if column_data.get("tooltip_callback") or column_type in {"text", "icon"}:
            cell.widget.set_has_tooltip(True)
            cell.widget.connect("query-tooltip", self.on_cell_tooltip, cell)

        cell.list_item = list_item
        list_item.sd_cell = cell
        cell.widget.sd_cell_ref = cell

        if cell.expander is not None:
            cell.expander.sd_cell_ref = cell

    def on_bind_cell(self, _factory, list_item):

        cell = list_item.sd_cell
        tree_row = list_item.get_item()
        row = tree_row.get_item()

        if cell.expander is not None:
            cell.expander.set_list_row(tree_row)
            is_root = tree_row.get_depth() == 0
            (cell.expander.add_css_class if is_root else cell.expander.remove_css_class)("sd-tree-root")

        cell.row = row
        row.cells.add(cell)
        cell.update()

    def on_unbind_cell(self, _factory, list_item):

        cell = list_item.sd_cell
        row = cell.row

        if row is not None:
            row.cells.discard(cell)

        cell.row = None

        if cell.bar_row is not None:
            cell.bar_row = None
            self.smooth_bars.forget(cell.label)

        if cell.expander is not None:
            cell.expander.set_list_row(None)

    @staticmethod
    def on_teardown_cell(_factory, list_item):
        """The cell and its widgets keep each other through GTK, where Python can't see it: without taking them apart,
        they would never be freed."""

        cell = list_item.sd_cell
        list_item.sd_cell = None
        list_item.set_child(None)
        cell.widget.sd_cell_ref = None

        if cell.expander is not None:
            cell.expander.sd_cell_ref = None
            cell.expander.set_child(None)

        cell.view = cell.widget = cell.label = cell.expander = cell.list_item = None

    def on_cell_button_clicked(self, _button, cell, callback):

        if cell.row is None:
            return

        if cell.column_data.get("pass_widget"):
            # E.g. "···", which opens the row's menu next to the button
            callback(self, cell.row, _button)
            return

        callback(self, cell.row)

    def on_toggle_cell(self, _check_button, cell, callback):

        if cell.row is not None:
            callback(self, cell.row)

    def on_cell_tooltip(self, _widget, _pos_x, _pos_y, _keyboard_mode, tooltip, cell):

        row = cell.row

        if row is None:
            return False

        tooltip_callback = cell.column_data.get("tooltip_callback")
        value = tooltip_callback(self, row) if tooltip_callback else None
        shown_text = cell.label.get_text() if isinstance(cell.label, Gtk.Label) else None

        if shown_text is not None and value in {None, shown_text}:
            # Nothing to add to what the row says: the whole text, and only when it doesn't fit
            value = shown_text if cell.label.get_layout().is_ellipsized() else None

        if value is None:
            if cell.column_id not in self.column_index:
                # A virtual column, such as the "›" of a folder, has no value in the row
                return False

            if shown_text is not None:
                return False

            value = row.values[self.column_index[cell.column_id]]

        if not value or not isinstance(value, str):
            return False

        if cell.column_data["column_type"] == "icon":
            value = TreeView.get_icon_label(_ColumnInfo(cell.column_id), value)

        tooltip.set_text(value)
        return True

    # Sorting #

    @staticmethod
    def _compare_values(value_a, value_b):

        if value_a == value_b:
            return Gtk.Ordering.EQUAL

        if value_a is None:
            return Gtk.Ordering.SMALLER

        if value_b is None:
            return Gtk.Ordering.LARGER

        try:
            if isinstance(value_a, str) and isinstance(value_b, str):
                # "2." before "10.", as Windows Explorer sorts names. The same key for every name: with another one for
                # those without a number, the order of three names could contradict itself
                value_a = natural_sort_key(value_a)
                value_b = natural_sort_key(value_b)

                if value_a == value_b:
                    # Only the case differs
                    return Gtk.Ordering.EQUAL

            return Gtk.Ordering.SMALLER if value_a < value_b else Gtk.Ordering.LARGER

        except TypeError:
            return Gtk.Ordering.EQUAL

    def _compare_rows(self, row_a, row_b, column_index):
        return self._compare_values(row_a.values[column_index], row_b.values[column_index])

    def _on_column_sort_changed(self, sorter, _change):

        old_column, self._sorted_column = self._sorted_column, sorter.get_primary_sort_column()

        if (self._sorted_column is not None and self._sorted_column is old_column
                and old_column.get_id() in self._descending_column_ids
                and sorter.get_primary_sort_order() == Gtk.SortType.ASCENDING):
            # The third click on a title: back to the list's own order. GTK only goes from one direction to the other,
            # and the order is saved, so after one click there was no way back
            self.widget.sort_by_column(None, Gtk.SortType.ASCENDING)
            self._wants_end = True
            self._follow_end()
            return

        self._descending_column_ids.clear()

        self._is_default_order = self._sorted_column is None

        for index in range(sorter.get_n_sort_columns()):
            column, sort_type = sorter.get_nth_sort_column(index)

            if column is not None and sort_type == Gtk.SortType.DESCENDING:
                self._descending_column_ids.add(column.get_id())

    def _compare_shown_rows(self, row_a, row_b, user_data):
        """By what sort_value_callback(view, row, is_descending) says. Rows without a value (None) go last in both
        directions, as an empty cell tells nothing."""

        column_id, sort_value_callback = user_data
        is_descending = column_id in self._descending_column_ids
        value_a = sort_value_callback(self, row_a, is_descending)
        value_b = sort_value_callback(self, row_b, is_descending)

        if (value_a is None) != (value_b is None):
            # GTK turns the result around when descending
            return Gtk.Ordering.LARGER if (value_a is None) != is_descending else Gtk.Ordering.SMALLER

        return self._compare_values(value_a, value_b)

    def _get_order_key(self, row):
        """Its place in the default order, e.g. in Search who will download sooner first. Kept until the whole list is
        sorted again: GTK looks for the place of a new row as if the list was in order, so a key that changed on its own
        would show it far from its place."""

        order_key = row.order_key

        if order_key is not None and order_key[0] == self.sort_round:
            return order_key[1]

        group = self._group_sort_callback(row) if self._group_sort_callback is not None else 0
        value = row.values[self._default_sort_column]
        # pylint: disable-next=not-callable  # pylint only sometimes sees that it isn't None here
        key = (group, self.default_sort_key_callback(row), -value if self._default_sort_descending else value)
        row.order_key = (self.sort_round, key)
        return key

    def get_default_sort_key(self, row):
        """What default_sort_key_callback said of a row, the same until the whole list is sorted again."""

        return self._get_order_key(row)[1]

    def _compare_order(self, row_a, row_b):

        key_a = self._get_order_key(row_a)
        key_b = self._get_order_key(row_b)

        if key_a == key_b:
            return Gtk.Ordering.EQUAL

        return Gtk.Ordering.SMALLER if key_a < key_b else Gtk.Ordering.LARGER

    def _compare_groups(self, row_a, row_b, *_args):

        if self._is_default_order and self.default_sort_key_callback is not None:
            # The whole order in one go: each question GTK asks costs more than its answer
            return self._compare_order(row_a, row_b)

        return self._compare_values(self._group_sort_callback(row_a), self._group_sort_callback(row_b))

    def _compare_default_rows(self, row_a, row_b, *_args):

        if self.default_sort_key_callback is not None:
            return self._compare_order(row_a, row_b)

        if self._default_sort_column is None:
            return Gtk.Ordering.EQUAL

        result = self._compare_values(
            row_a.values[self._default_sort_column], row_b.values[self._default_sort_column])

        if self._default_sort_descending and result != Gtk.Ordering.EQUAL:
            return Gtk.Ordering.LARGER if result == Gtk.Ordering.SMALLER else Gtk.Ordering.SMALLER

        return result

    def _restore_sort(self):

        if not (self._widget_name and self._persistent_sort):
            return

        try:
            column_config = config.sections["columns"][self._widget_name][self._secondary_name]
        except KeyError:
            column_config = config.sections["columns"].get(self._widget_name, {})

        for column_id, properties in column_config.items():
            sort_type = properties.get("sort") if isinstance(properties, dict) else None
            column = self._view_columns.get(column_id)

            if sort_type and column is not None:
                direction = Gtk.SortType.DESCENDING if sort_type == "descending" else Gtk.SortType.ASCENDING
                self.widget.sort_by_column(column, direction)
                break

    def _queue_resort(self):
        """Values changed: sort again, at most once a second."""

        if self._frozen or self._resort_timer_id is not None:
            return

        delay = max(self.RESORT_DELAY - (time.monotonic() - self._last_resort_time), 0)
        self._resort_timer_id = GLib.timeout_add(int(delay * 1000), self._resort)

    def queue_column_resort(self):
        """What a row adds up to changed: sort again if the list goes by a column. Not needed while it's being built
        again, as end_rebuild() sorts it."""

        if (not self._is_rebuilding and self._resort_timer_id is None
                and self.widget.get_sorter().get_primary_sort_column() is not None):
            self._queue_resort()

    def _resort(self):

        self._resort_timer_id = None
        self._last_resort_time = time.monotonic()
        self._follow_end()
        self.sort_round += 1
        self._sorter.changed(Gtk.SorterChange.DIFFERENT)
        return False

    def _on_tree_items_changed(self, tree_model, position, _num_removed, num_added):
        """GTK looks for the place of the rows of a group that opens as if the list was in order. While it waits to be
        sorted again it may not be, and they would show far from their group: sort it before it's drawn."""

        if not num_added or not position or self._resort_timer_id is None or self._resort_idle_id is not None:
            return

        tree_row = tree_model.get_row(position - 1)

        if tree_row is None or not tree_row.get_expanded() or tree_row.get_children().get_n_items() != num_added:
            # Rows that arrive, not a group that opens
            return

        self._resort_idle_id = GLib.idle_add(self._resort_now, priority=GLib.PRIORITY_HIGH)

    def _resort_now(self):

        self._resort_idle_id = None

        if self._resort_timer_id is not None:
            GLib.source_remove(self._resort_timer_id)
            self._resort()

        return False

    def freeze(self):
        self._frozen = True
        self.sort_model.set_sorter(None)

    def unfreeze(self):
        self._frozen = False
        self.sort_round += 1
        self.sort_model.set_sorter(self._row_sorter)

    def set_compact_hidden(self, column_ids, hidden):
        """In a narrow window, less useful columns step aside, as in Windows 11 apps. They come back when there's
        room again, and the saved choice of visible columns doesn't change."""

        for index in range(self.widget.get_columns().get_n_items()):
            column = self.widget.get_columns().get_item(index)
            column_id = column.get_id()

            if column_id not in column_ids:
                continue

            if hidden and column.get_visible():
                self._compact_hidden.add(column_id)
                column.set_visible(False)

            elif not hidden and column_id in self._compact_hidden:
                self._compact_hidden.discard(column_id)
                column.set_visible(True)

    def save_columns(self):

        if not self._widget_name:
            return

        saved_columns = {}
        sorter = self.widget.get_sorter()
        sort_column = sorter.get_primary_sort_column() if isinstance(sorter, Gtk.ColumnViewSorter) else None

        for index in range(self.widget.get_columns().get_n_items()):
            column = self.widget.get_columns().get_item(index)
            column_id = column.get_id()
            width = self._wanted_widths.get(column_id, -1)
            properties = saved_columns[column_id] = {
                "visible": column.get_visible() or column_id in self._compact_hidden}

            if width > 0:
                properties["width"] = width

            if self._persistent_sort and column is sort_column:
                order = sorter.get_primary_sort_order()
                properties["sort"] = "descending" if order == Gtk.SortType.DESCENDING else "ascending"

        column_config = config.sections["columns"]

        if self._secondary_name is not None:
            column_config.setdefault(self._widget_name, {})[self._secondary_name] = saved_columns
        else:
            column_config[self._widget_name] = saved_columns

    # Model #

    def begin_rebuild(self):
        """Empty the list to fill it again, with nothing on screen changing until end_rebuild(). Adding, opening and
        closing rows one by one in the list you see made it sort and draw itself again for each of them: a filter over
        2500 search results froze the program for more than a second."""

        self._drop_pending_removals()
        self._drop_waiting_rows()
        self._apart = None
        self._new_children = (None, [])
        self._stop_reveal()
        self._is_rebuilding = True
        self._replaced_rows += self.iterators.values()
        self.iterators.clear()
        self.hidden_rows.clear()
        self._create_stores()

    def presort(self):
        """Put the rows of a rebuild in the default order here, before any is opened: GTK then only has to check it,
        and doesn't call back to Python for thousands of comparisons."""

        if self.default_sort_key_callback is None or self._held_model.source is self.tree_model:
            return

        if self.widget.get_sorter().get_primary_sort_column() is not None:
            # Sorted by a column
            return

        self.sort_round += 1

        def sort_store(store):
            rows = list(store)
            sorted_rows = sorted(rows, key=self._get_order_key)

            if sorted_rows != rows:
                store.splice(0, len(rows), sorted_rows)

            for row in rows:
                if row.children is not None and row.children.get_n_items() > 0:
                    sort_store(row.children)

        sort_store(self.root_store)

    def end_rebuild(self):
        """Show the new rows, all at once and from the first one."""

        self._is_rebuilding = False

        if self._held_model.source is self.tree_model:
            return

        # From the top already when the rows change, so on_items_changed() keeps it there; otherwise GTK stays by the
        # rows that go away and ends up at the bottom
        self._vadjustment.set_value(0)

        # GTK makes the widgets of every row in the list again. The list is already sorted when its rows go through here
        num_first_rows = self._get_num_first_rows()

        if self.tree_model.get_n_items() > num_first_rows:
            self._reveal_limit = num_first_rows
            self.view_model.set_size(num_first_rows)
            self._reveal_timer_id = GLib.timeout_add(self.REVEAL_PAUSE, self._reveal_more)
        else:
            self.view_model.set_size(self.ALL_ROWS)

        self._update_filter(Gtk.FilterChange.DIFFERENT)
        self._held_model.set_source(self.tree_model)
        self._let_go_rows(self._replaced_rows)
        self._replaced_rows.clear()
        self._queue_scroll_top()

    def _get_num_first_rows(self):

        height = self._vadjustment.get_page_size()

        if height <= 0:
            # Not on screen yet
            return self.FIRST_ROWS

        return min(int(height // self.LOWEST_ROW_HEIGHT) + 2, self.FIRST_ROWS)

    def _reveal_more(self):
        """The next rows of a rebuilt list, a few at a time, so that clicks and drawing go in between."""

        self._reveal_limit += self.REVEAL_ROWS
        is_last = self._reveal_limit >= self.REVEAL_UNTIL
        self._reveal_timer_id = None

        if is_last:
            self._reveal_limit = None

        self.view_model.set_size(self.ALL_ROWS if is_last else self._reveal_limit)

        if self._reveal_limit is not None:
            # The pause counts from now, once these rows are in
            self._reveal_timer_id = GLib.timeout_add(self.REVEAL_PAUSE, self._reveal_more)

        return GLib.SOURCE_REMOVE

    def _stop_reveal(self):

        self._reveal_limit = None

        if self._reveal_timer_id is not None:
            GLib.source_remove(self._reveal_timer_id)
            self._reveal_timer_id = None

    def _finish_reveal(self):
        """Show all the rows now, for whoever needs every one of them."""

        if self._reveal_limit is not None:
            self._stop_reveal()
            self.view_model.set_size(self.ALL_ROWS)

    def set_root_filter(self, callback):
        """Show only the root rows (and their children) for which callback(row) is true.
        None shows everything. Call refilter() when the answer may have changed."""

        self._root_filter_callback = callback
        self.refilter()

    def refilter(self):
        self._update_filter(Gtk.FilterChange.DIFFERENT)

    def _update_filter(self, change):
        """Without anything to hide there's no filter: it was asked about every row each time the list was sorted."""

        is_needed = bool(self.hidden_rows or self._root_filter_callback is not None)
        self._root_answers = {}

        if is_needed != (self._filter_model.get_filter() is not None):
            self._filter_model.set_filter(self._filter if is_needed else None)

        elif is_needed:
            self._filter.changed(change)

        self._root_answers = None

    def set_hidden_rows(self, rows):
        """Hide these rows and their children (e.g. while "Undo" can still bring them back)."""

        self.hidden_rows = set(rows)
        self.refilter()

    def _filter_tree_row(self, tree_row):

        row = tree_row.get_item()

        if self.hidden_rows:
            ancestor = row

            while ancestor is not None:
                if ancestor in self.hidden_rows:
                    return False

                ancestor = ancestor.parent

        if self._root_filter_callback is None:
            return True

        while row.parent is not None:
            row = row.parent

        if self._root_answers is None:
            return self._root_filter_callback(row)

        if row not in self._root_answers:
            self._root_answers[row] = self._root_filter_callback(row)

        return self._root_answers[row]

    @staticmethod
    def _create_child_model(row):
        # GTK asks once if a row can have children, when it comes into view or is opened: they all can, and the expander
        # only shows when it has some
        if row.is_in_tree and row.children is None:
            row.children = Gio.ListStore(item_type=Row)

        ColumnTreeView.load_children(row)
        return row.children

    @staticmethod
    def load_children(row):

        load_children, row.load_children = row.load_children, None

        if load_children is not None:
            load_children(row)

    def _create_stores(self):

        if self.tree_model is not None:
            self.tree_model.disconnect(self._tree_handler_id)

        self.root_store = Gio.ListStore(item_type=Row)
        self.tree_model = Gtk.TreeListModel.new(
            self.root_store, passthrough=False, autoexpand=False, create_func=self._create_child_model)
        self._tree_handler_id = self.tree_model.connect("items-changed", self._on_tree_items_changed)

    def create_model(self):

        self.clear()
        return self.root_store

    def redraw(self):
        # Only needed by GtkTreeView in GTK 3
        pass

    def update_cells(self):
        """Draw the rows on screen again after an option changed how they look, keeping the scroll and what's open.
        The rest are drawn when they come into view."""

        for row in self.iterators.values():
            for cell in tuple(row.cells):
                cell.update()

    @staticmethod
    def update_row_cells(iterator):
        """Draw one row again after something changed that isn't one of its values."""

        for cell in tuple(iterator.cells):
            cell.update()

    def set_show_expanders(self, show):
        # Expanders only show for rows with children
        self.has_tree = show

    def _get_row_tree_list_row(self, row):

        self._add_new_children()
        parent = row.parent

        if parent is None:
            found, position = self.root_store.find(row)
            return self.tree_model.get_child_row(position) if found else None

        parent_tree_row = self._get_row_tree_list_row(parent)

        if parent_tree_row is None or parent.children is None:
            return None

        found, position = parent.children.find(row)
        return parent_tree_row.get_child_row(position) if found else None

    # Many changes at once #

    # From these on, showing the list again costs less than showing each change: more rows in a longer list
    MANY_CHANGES = 50
    MANY_CHANGES_SHARE = 0.03

    def _are_many_changes(self, num_changes):
        return (num_changes > self.MANY_CHANGES
                and num_changes > self.view_model.get_n_items() * self.MANY_CHANGES_SHARE)

    def _count_added_row(self):
        """Every row that's added to a list you see takes GTK more than a millisecond: downloading a folder of 5000
        files stopped the program for 8 seconds."""

        if self._is_rebuilding:
            return

        self._num_round_rows += 1

        if self._round_idle_id is None:
            self._round_idle_id = GLib.idle_add(self._end_round, priority=GLib.PRIORITY_HIGH)

        if self._apart is None and self._are_many_changes(self._num_round_rows):
            self._set_apart()

    def expect_new_rows(self, num_rows):
        """So many are about to be added that the list waits for them all."""

        if self._apart is None and not self._is_rebuilding and self._are_many_changes(num_rows):
            self._set_apart()

            if self._round_idle_id is None:
                self._round_idle_id = GLib.idle_add(self._end_round, priority=GLib.PRIORITY_HIGH)

    def show_new_rows(self):
        """The rows that expect_new_rows() waited for, without waiting for the end of the round."""

        if self._apart is not None and self._resort_timer_id is not None:
            # In the same go: showing the list again is what takes long
            self._resort_now()

        self._put_back()

    def _end_round(self):

        self._round_idle_id = None
        self._num_round_rows = 0
        self._put_back()
        return False

    def _set_apart(self):
        """The list you see lets go of the rows, so they can change without being sorted and drawn each time. What was
        selected and where the list was are kept until _put_back()."""

        if self._apart is not None or self._held_model.source is not self.tree_model:
            return False

        self._apart = {"selected": set(self.get_selected_rows()), "scroll_to": None,
                       "place": self._vadjustment.get_value()}
        self._keeps_place = self._apart["place"] > 0
        self._held_model.hold()
        return True

    def _put_back(self):

        if self._apart is None:
            return

        self._add_new_children()
        apart, self._apart = self._apart, None
        self._held_model.release()
        self._keeps_place = False
        selected = apart["selected"]

        if selected:
            num_items = self.view_model.get_n_items()
            positions = Gtk.Bitset.new_empty()

            for position in range(num_items):
                if self.view_model.get_item(position).get_item() in selected:
                    positions.add(position)

            if isinstance(self.selection, Gtk.MultiSelection):
                self.selection.set_selection(positions, Gtk.Bitset.new_range(0, num_items))

            elif not positions.is_empty():
                self.selection.set_selected(positions.get_minimum())

        if apart["scroll_to"] is not None:
            self.select_row(apart["scroll_to"], expand_rows=False)

        elif apart["place"] > 0 and self._scroll_end_idle_id is None and not (self.follows_end and self._wants_end):
            # Once the list knows again how tall it is
            GLib.idle_add(self._return_to_place, apart["place"])

    def _return_to_place(self, place):

        if self._vadjustment is not None and self._vadjustment.get_value() != place:
            self._vadjustment.set_value(place)

        return False

    def _get_row_position(self, row):
        """Position of a row in the sorted list, or None if it's not shown."""

        self._put_back()

        if self._pending_removals:
            self._flush_removals()

        self._finish_reveal()

        for position in range(self.view_model.get_n_items()):
            if self.view_model.get_item(position).get_item() is row:
                return position

        return None

    def add_row(self, values, select_row=True, parent_iterator=None):

        key = values[self._iterator_key_column]

        if key in self.iterators:
            return None

        self._follow_end()
        row = Row(list(values), parent=parent_iterator)

        row.is_in_tree = self.has_tree

        if parent_iterator is not None and self.has_tree:
            children = parent_iterator.children

            if children is None:
                children = parent_iterator.children = Gio.ListStore(item_type=Row)

            if self._apart is not None:
                # In a group that's open, GTK takes as long to add one row as a whole folder
                if self._new_children[0] is not parent_iterator:
                    self._add_new_children()
                    self._new_children = (parent_iterator, [])

                self._new_children[1].append(row)
            else:
                children.append(row)

                if children.get_n_items() == 1:
                    # The expander appears now that there are children
                    for cell in parent_iterator.cells:
                        cell.update()

        else:
            row.parent = None
            self.root_store.append(row)

        self.iterators[key] = row
        self._count_added_row()

        if select_row:
            self.select_row(row)

        return row

    def _add_new_children(self):

        parent, rows = self._new_children

        if not rows:
            return

        self._new_children = (None, [])
        parent.children.splice(parent.children.get_n_items(), 0, rows)

        for cell in parent.cells:
            cell.update()

    ROWS_AT_ONCE = 1000
    ROWS_PAUSE = 10

    def add_rows(self, keys, create_values, parent_iterator=None, get_load_children=None):
        """Many rows, already in the default order: the first ones now and the rest little by little, as a folder
        can have 150000 inside. create_values: function(key). get_load_children: function(key) that returns the
        function(row) that adds what's inside that row when it comes into view or is opened, or None if nothing is."""

        keys = [key for key in keys if key not in self.iterators and key not in self._waiting_rows]

        for key in keys:
            self._waiting_rows[key] = (create_values, parent_iterator, get_load_children)

        # Not behind the rows of another folder
        self._add_waiting_rows(keys[:self.ROWS_AT_ONCE])
        self._queue_waiting_rows()

    def _queue_waiting_rows(self):
        if self._waiting_rows and self._waiting_timer_id is None:
            self._waiting_timer_id = GLib.timeout_add(self.ROWS_PAUSE, self._on_waiting_rows)

    def _on_waiting_rows(self):

        self._waiting_timer_id = None
        self._keeps_place = True

        try:
            self._add_waiting_rows(list(islice(self._waiting_rows, self.ROWS_AT_ONCE)))
        finally:
            self._keeps_place = False

        self._queue_waiting_rows()
        return False

    def _add_waiting_rows(self, keys):

        rows_by_store = {}

        for key in keys:
            row, store = self._create_waiting_row(key)
            rows_by_store.setdefault(store, []).append(row)

        for store, rows in rows_by_store.items():
            store.splice(store.get_n_items(), 0, rows)

    def _create_waiting_row(self, key):

        create_values, parent, get_load_children = self._waiting_rows.pop(key)
        row = self.iterators[key] = Row(list(create_values(key)), parent=parent)
        row.load_children = get_load_children(key) if get_load_children is not None else None

        if row.load_children is not None:
            row.children = Gio.ListStore(item_type=Row)

        return row, self.root_store if parent is None else parent.children

    def add_all_waiting_rows(self):
        self._add_waiting_rows(list(self._waiting_rows))

    def get_row(self, key):
        """The row with this key, also if it was still waiting to be added, or None."""

        if key in self._waiting_rows:
            row, store = self._create_waiting_row(key)
            store.append(row)

        return self.iterators.get(key)

    def _drop_waiting_rows(self):

        self._waiting_rows.clear()

        if self._waiting_timer_id is not None:
            GLib.source_remove(self._waiting_timer_id)
            self._waiting_timer_id = None

    def get_row_value(self, iterator, column_id):
        return iterator.values[self.column_index[column_id]]

    def set_row_value(self, iterator, column_id, value):
        return self.set_row_values(iterator, (column_id,), (value,))

    def set_row_values(self, iterator, column_ids, values):

        row_values = iterator.values
        column_index = self.column_index
        changed = False

        for column_id, value in zip(column_ids, values):
            index = column_index[column_id]

            if row_values[index] != value:
                row_values[index] = value
                changed = True

        if not changed:
            return

        for cell in iterator.cells:
            cell.update()

        if not self._is_default_order or self._has_new_order_key(iterator):
            # Not each time a speed changes
            self._queue_resort()

    def _has_new_order_key(self, row):

        if self.default_sort_key_callback is None:
            return True

        if row.order_key is None:
            # The list hasn't asked for its place yet
            return False

        old_order_key, row.order_key = row.order_key, None
        is_new = self._get_order_key(row) != old_order_key[1]
        row.order_key = old_order_key  # until the whole list is sorted again
        return is_new

    def remove_row(self, iterator):

        self._add_new_children()

        def forget(row):
            self.iterators.pop(row.values[self._iterator_key_column], None)
            self.hidden_rows.discard(row)

            if row.children is not None:
                for index in range(row.children.get_n_items()):
                    forget(row.children.get_item(index))

        forget(iterator)
        parent = iterator.parent
        store = parent.children if parent is not None else self.root_store

        if store is None:
            return

        # Each removal on its own makes the sorted, filtered tree work out the whole list again (~1.5 ms with 3000
        # rows), so Clear all with 3000 transfers froze the program for 10 s. Removals wait until the end of this round
        # of the main loop and go out store by store.
        pending = self._pending_removals.get(store)

        if pending is None:
            pending = self._pending_removals[store] = (parent, [])

        pending[1].append(iterator)

        if self._removal_idle_id is None:
            self._removal_idle_id = GLib.idle_add(self._flush_removals, priority=GLib.PRIORITY_HIGH)

    BULK_REMOVAL = 50

    def _flush_removals(self):

        if self._removal_idle_id is not None:
            GLib.source_remove(self._removal_idle_id)
            self._removal_idle_id = None

        pending_removals, self._pending_removals = self._pending_removals, {}
        is_apart = self._are_many_changes(sum(len(rows) for _parent, rows in pending_removals.values()))

        if is_apart:
            is_apart = self._set_apart()

        for store, (parent, rows) in pending_removals.items():
            if len(rows) < self.BULK_REMOVAL:
                for row in rows:
                    found, position = store.find(row)

                    if found:
                        store.remove(position)
            else:
                self._remove_runs(store, set(rows))

            if parent is not None and store.get_n_items() <= 0:
                for cell in parent.cells:
                    cell.update()

        if is_apart:
            self._put_back()

        for _parent, rows in pending_removals.values():
            self._let_go_rows(rows)

        return False

    @staticmethod
    def _remove_runs(store, removed):
        """Many rows, each stretch of them in one go and from the end, without looking for each one. The rows that stay
        are never put in again: GTK would take them for new ones, and close the groups that were open."""

        end = None

        for position in range(store.get_n_items() - 1, -2, -1):
            is_removed = position >= 0 and store.get_item(position) in removed

            if is_removed and end is None:
                end = position

            elif not is_removed and end is not None:
                store.splice(position + 1, end - position, ())
                end = None

    def _drop_pending_removals(self):

        for _parent, rows in self._pending_removals.values():
            # The list may still show them for a moment
            self._replaced_rows += rows

        self._pending_removals.clear()

        if self._removal_idle_id is not None:
            GLib.source_remove(self._removal_idle_id)
            self._removal_idle_id = None

    def _let_go_rows(self, rows=None):
        """A row has its children and each child has its parent: they would never be freed on their own."""

        for row in (self.iterators.values() if rows is None else rows):
            row.parent = None
            row.load_children = None

            if row.children is not None and row.children.get_n_items():
                if rows is not None:
                    self._let_go_rows(list(row.children))

                row.children.remove_all()

        if rows is None:
            self.iterators.clear()
            self._let_go_rows(self._replaced_rows)
            self._replaced_rows.clear()

    def clear(self):

        self._drop_pending_removals()
        self._drop_waiting_rows()
        self._stop_reveal()
        self._add_new_children()
        self.root_store.remove_all()
        self.view_model.set_size(self.ALL_ROWS)
        self._let_go_rows()
        self.hidden_rows.clear()
        self._row_to_show = None

        if self._apart is not None:
            self._apart.update(selected=set(), scroll_to=None, place=0)
            self._put_back()

    # Selection #

    def get_selected_rows(self):

        if self._pending_removals:
            self._flush_removals()

        self._put_back()
        bitset = self.selection.get_selection()
        valid, iterator, position = Gtk.BitsetIter.init_first(bitset)

        while valid:
            tree_row = self.view_model.get_item(position)

            if tree_row is not None:
                yield tree_row.get_item()

            valid, position = iterator.next()

    def get_num_selected_rows(self):

        if self._apart is not None:
            return len(self._apart["selected"])

        return self.selection.get_selection().get_size()

    def get_focused_row(self):
        return next(self.get_selected_rows(), None)

    def select_row(self, iterator=None, expand_rows=True, should_scroll=True):

        if self._pending_removals:
            self._flush_removals()

        if iterator is None:
            self._put_back()
            position = 0 if self.view_model.get_n_items() else None
        else:
            if expand_rows:
                parents = []
                parent = iterator.parent

                while parent is not None:
                    parents.append(parent)
                    parent = parent.parent

                # From the outside in: a row can only be expanded once it's shown
                for parent in reversed(parents):
                    self.expand_row(parent)

            if self._apart is not None:
                # When it's back
                self._apart["selected"].add(iterator)

                if should_scroll:
                    self._apart["selected"] = {iterator}
                    self._apart["scroll_to"] = iterator

                return

            position = self._get_row_position(iterator)

        if position is None:
            return

        if should_scroll:
            self._drop_scroll_end()
            self.widget.scroll_to(position, None, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None)

            if not self.selection.is_selected(position):
                # A list that isn't on screen (the tree of someone's folders beside a chat) doesn't scroll nor select
                self.selection.select_item(position, True)

            if self._keep_top_timer_id is not None or not self.widget.get_mapped():
                # Its rows have only just come, or it isn't on screen: it would go back to its top
                self._row_to_show = self.view_model.get_item(position).get_item()

                if self._keep_top_timer_id is not None:
                    GLib.source_remove(self._keep_top_timer_id)
                    self._keep_top_timer_id = None

                self._queue_scroll_top()

            return

        self.selection.select_item(position, False)

    def select_all_rows(self):
        self.add_all_waiting_rows()
        self._put_back()
        self._finish_reveal()
        self.selection.select_all()

    def unselect_all_rows(self):

        if self._apart is not None:
            self._apart["selected"].clear()
            return

        self.selection.unselect_all()

    def is_selection_empty(self):
        return self.get_num_selected_rows() <= 0

    def is_row_selected(self, iterator):

        if self._apart is not None:
            return iterator in self._apart["selected"]

        position = self._get_row_position(iterator)
        return position is not None and self.selection.is_selected(position)

    # Expanding #

    def expand_row(self, iterator):

        if not self.is_row_expandable(iterator):
            return False

        tree_row = self._get_row_tree_list_row(iterator)

        if tree_row is None or not tree_row.is_expandable() or tree_row.get_expanded():
            return False

        tree_row.set_expanded(True)
        return True

    def collapse_row(self, iterator):

        tree_row = self._get_row_tree_list_row(iterator)

        if tree_row is None or not tree_row.get_expanded():
            return False

        tree_row.set_expanded(False)
        return True

    def _set_all_expanded(self, expanded, max_depth=None):

        num_changes = 0

        def visit(store, tree_rows, depth):

            nonlocal num_changes

            for index in range(store.get_n_items()):
                row = store.get_item(index)
                tree_row = tree_rows(index)

                if tree_row is None or row.children is None or (
                        row.load_children is None and row.children.get_n_items() <= 0):
                    continue

                if expanded and self.flatten_single_child_groups and row.children.get_n_items() == 1:
                    continue

                if (max_depth is None or depth < max_depth) and tree_row.get_expanded() != expanded:
                    num_changes += 1

                    if num_changes == self.MANY_CHANGES:
                        # Each group that opens was sorted into the list on its own: 4 seconds with 15000 results
                        self._set_apart()

                    tree_row.set_expanded(expanded)

                if not (tree_row.get_expanded() if expanded else row.children.get_n_items()):
                    continue

                if max_depth is None or depth + 1 < max_depth:
                    visit(row.children, tree_row.get_child_row, depth + 1)

        self._add_new_children()
        was_apart = self._apart is not None
        visit(self.root_store, self.tree_model.get_child_row, 0)

        if not was_apart:
            self._put_back()

    def expand_all_rows(self):
        self._set_all_expanded(True)

    def collapse_all_rows(self):
        self._set_all_expanded(False)

    def expand_root_rows(self):
        self._set_all_expanded(True, max_depth=1)

    def is_any_root_row_expanded(self):
        """Whether a group at the top (an album, a user, a folder) is open."""

        for index in range(self.root_store.get_n_items()):
            tree_row = self.tree_model.get_child_row(index)

            if tree_row is not None and tree_row.get_expanded():
                return True

        return False

    def is_row_expanded(self, iterator):
        tree_row = self._get_row_tree_list_row(iterator)
        return tree_row is not None and tree_row.get_expanded()

    def is_row_expandable(self, iterator):
        """Whether a row is a group that opens and closes."""

        self._add_new_children()

        if iterator.load_children is not None:
            return True

        if iterator.children is None or iterator.children.get_n_items() <= 0:
            return False

        return not (self.flatten_single_child_groups and iterator.children.get_n_items() == 1)

    def get_selected_groups_action(self):
        """What the menu offers for the selected groups: "expand" if one is closed, "collapse" if they are all open,
        or None without any group selected."""

        states = {self.is_row_expanded(row) for row in self.get_selected_rows() if self.is_row_expandable(row)}

        if not states:
            return None

        return "collapse" if states == {True} else "expand"

    def expand_selected_rows(self):
        return any([self.expand_row(row) for row in list(self.get_selected_rows())])

    def collapse_selected_rows(self):
        # The inner groups first, while they are still shown
        return any([self.collapse_row(row) for row in reversed(list(self.get_selected_rows()))])

    # Other #

    def get_focused_column(self):
        return next(self.get_visible_columns(), None)

    def get_visible_columns(self):

        for index in range(self.widget.get_columns().get_n_items()):
            column = self.widget.get_columns().get_item(index)

            if column.get_visible():
                yield column.get_id()

    def is_empty(self):
        return not self.iterators

    def has_focus(self):
        return self.widget.has_focus()

    def grab_focus(self):
        self.widget.grab_focus()

    # Events #

    def on_items_changed(self, *_args):

        if self._keeps_place:
            # More rows at the end, or the same ones again: the list doesn't move, and you can
            return

        if self.follows_end and self._wants_end and self._is_default_order:
            # On its way to the end
            return

        if self._keep_top_timer_id is None and self._vadjustment.get_value() > 0:
            return

        if self._stay_at_top_idle_id is None:
            # After all the changes of this round, but before they are drawn
            self._stay_at_top_idle_id = GLib.idle_add(self._stay_at_top, priority=GLib.PRIORITY_HIGH_IDLE)

        if self._keep_top_timer_id is not None:
            GLib.source_remove(self._keep_top_timer_id)

        self._keep_top_timer_id = GLib.timeout_add(500, self._stop_keeping_top)

    def _stop_keeping_top(self):
        self._keep_top_timer_id = None
        self._queue_scroll_top()
        return False

    def _stay_at_top(self):
        """The rows have just changed. GTK goes on from the row that was first, wherever it is now: until the list was
        laid out again, it was drawn with a gap on top, or empty, and the rows seemed to vanish and come back."""

        self._stay_at_top_idle_id = None

        if (self._vadjustment.get_value() <= 0 and self._row_to_show is None
                and not (self.follows_end and self._wants_end) and self.view_model.get_n_items()):
            self.widget.scroll_to(0, None, Gtk.ListScrollFlags.NONE, None)

        return False

    def _queue_scroll_top(self):

        if self._scroll_top_idle_id is None:
            self._scroll_top_idle_id = idle_add(self._scroll_top)

    def _scroll_top(self):

        self._scroll_top_idle_id = None

        if not self.view_model.get_n_items():
            return False

        position = 0

        if self._row_to_show is not None:
            position = self._get_row_position(self._row_to_show) or 0

            if self.widget.get_mapped() and self.widget.get_height():
                # Shown: from now on it's you who moves the list
                self._row_to_show = None

        if self._vadjustment.get_value() > 0 and not position:
            return False

        # scroll_to() lays the rows out again from the first one; setting the value alone doesn't
        self.widget.scroll_to(position, None, Gtk.ListScrollFlags.NONE, None)
        self.widget.queue_resize()
        return False

    def _is_at_end(self):

        if self._wants_end:
            return True

        # Less than a row away is also the end
        adjustment = self._vadjustment
        return adjustment.get_value() + adjustment.get_page_size() > adjustment.get_upper() - self.LOWEST_ROW_HEIGHT

    def is_following_end(self):
        return self.follows_end and self._is_default_order and self._is_at_end()

    def scroll_to_end(self):
        """After choosing a row that has just come: it's shown, and so is what came below it."""

        self._row_to_show = None
        self._wants_end = True
        self._follow_end()

    def _follow_end(self):
        """Call it before the rows change: if the end is on screen, it will be too afterwards."""

        if (self.follows_end and self._scroll_end_idle_id is None and self._is_default_order
                and self._row_to_show is None and self._is_at_end()):
            self._wants_end = True

            if self._keep_top_timer_id is not None:
                GLib.source_remove(self._keep_top_timer_id)
                self._keep_top_timer_id = None

            self._scroll_end_idle_id = idle_add(self._scroll_end)

    def _drop_scroll_end(self):

        self._wants_end = False

        if self._scroll_end_idle_id is not None:
            GLib.source_remove(self._scroll_end_idle_id)
            self._scroll_end_idle_id = None

    def _scroll_end(self):

        self._put_back()
        num_items = self.view_model.get_n_items()

        if num_items and self.widget.get_mapped() and self.widget.get_height():
            self._wants_end = True
            self.widget.scroll_to(num_items - 1, None, Gtk.ListScrollFlags.NONE, None)
            self.widget.queue_resize()
            self._end_frames = []
            self.widget.add_tick_callback(self._on_end_laid_out, self._end_frames)

        self._scroll_end_idle_id = None
        return False

    def _on_end_laid_out(self, _widget, _frame_clock, frames):
        """The rows that have just come have no height until they're laid out, so the end was one row further down."""

        if frames is not self._end_frames:
            # More rows came meanwhile, and whoever waits for them ends it
            return GLib.SOURCE_REMOVE

        frames.append(True)

        if len(frames) < 3 and self._wants_end:
            return GLib.SOURCE_CONTINUE

        if self._wants_end and self._scroll_end_idle_id is None:
            self._wants_end = False
            self._vadjustment.set_value(self._vadjustment.get_upper() - self._vadjustment.get_page_size())

        return GLib.SOURCE_REMOVE

    def on_map(self, *_args):

        self._follow_end()

        if self._scroll_end_idle_id is None:
            self._queue_scroll_top()

    def on_vadjustment_changed(self, adjustment):

        if self._keep_top_timer_id is not None and adjustment.get_value() > 0:
            adjustment.set_value(0)
            self._queue_scroll_top()

    def on_focus_in(self, _controller, callback):
        # The callback can rebuild the rows. Doing that while GTK is still moving
        # the focus makes it abort (crossing invariants), so wait until it is done.
        idle_add(self._focus_in_idle, callback)

    def _focus_in_idle(self, callback):

        if self in LIVE_COLUMN_VIEWS:
            # Not closed meanwhile
            callback(self)

        return False

    def on_activate(self, _column_view, position):

        if self._activate_row_callback is None:
            return

        tree_row = self.view_model.get_item(position)

        if tree_row is not None:
            self._activate_row_callback(self, tree_row.get_item(), None)

    def on_selection_changed(self, *_args):
        self._select_row_callback(self, self.get_focused_row())

    def on_secondary_click(self, controller, _num_p, pos_x, pos_y):

        widget = self.widget.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        # On the column titles: the menu to show and hide columns, not the row menu
        header_widget = widget

        while header_widget is not None and header_widget is not self.widget:
            if header_widget.get_css_name() == "header" and header_widget.get_parent() is self.widget:
                controller.set_state(Gtk.EventSequenceState.CLAIMED)
                self._show_column_menu(pos_x, pos_y)
                return

            header_widget = header_widget.get_parent()

        self.select_row_at(pos_x, pos_y)

    def get_position_at(self, pos_x, pos_y):
        """The position of the row under the pointer, or None."""

        widget = self.widget.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)
        cell = None

        while widget is not None and widget is not self.widget:
            first_child = widget.get_first_child()
            cell = getattr(widget, "sd_cell_ref", None) or getattr(first_child, "sd_cell_ref", None)

            if cell is not None:
                break

            if widget.get_css_name() == "row":
                # Between two cells of a row (their margins): any cell of the row says which row it is
                cell = self._find_cell_in(widget)
                break

            widget = widget.get_parent()

        if cell is None or cell.list_item is None:
            return None

        position = cell.list_item.get_position()
        return None if position == Gtk.INVALID_LIST_POSITION else position

    @staticmethod
    def _find_cell_in(widget, depth=0):

        cell = getattr(widget, "sd_cell_ref", None)

        if cell is not None or depth > 4:
            return cell

        child = widget.get_first_child()

        while child is not None:
            cell = ColumnTreeView._find_cell_in(child, depth + 1)

            if cell is not None:
                return cell

            child = child.get_next_sibling()

        return None

    def get_row_at(self, pos_x, pos_y):
        """The row under the pointer (its iterator) and whether it's selected, or (None, False)."""

        position = self.get_position_at(pos_x, pos_y)
        tree_row = self.view_model.get_item(position) if position is not None else None

        if tree_row is None:
            return None, False

        return tree_row.get_item(), self.selection.is_selected(position)

    def select_row_at(self, pos_x, pos_y):
        """Selects the row under the pointer, keeping the selection if the row is already in it. The context menu
        calls it too: its click can arrive before ours."""

        position = self.get_position_at(pos_x, pos_y)

        if position is None:
            # On the empty space under the rows, as in File Explorer: nothing stays selected, and the menu (if the list
            # has one for the empty space) only has what acts on the whole list
            self.selection.unselect_all()
            return False

        if not self.selection.is_selected(position):
            self.selection.select_item(position, True)

        return True

    def on_copy_cell_data_accelerator(self, *_args):

        row = self.get_focused_row()
        column_id = self.get_focused_column()

        if row is None or column_id is None:
            return False

        if column_id not in self.column_index:
            return False

        value = row.values[self.column_index[column_id]]

        if value:
            clipboard.copy_text(str(value))

        return True

    def on_collapse_row_accelerator(self, *_args):
        return self.collapse_selected_rows()

    def on_expand_row_accelerator(self, *_args):
        return self.expand_selected_rows()


class _ColumnInfo:
    """Enough of a GtkTreeViewColumn for TreeView.get_icon_label()."""

    __slots__ = ("id",)

    def __init__(self, column_id):
        self.id = column_id


def format_quality(basename, attributes, markup=False):
    """Format and quality: "FLAC 24 bits · 96 kHz", "MP3 320 kbps".

    With markup, "24 bits" (and more) goes in the accent colour. If the other client sends no quality, only the
    format ("FLAC", "JPG"), or "—" without one."""

    _name, dot, extension = basename.rpartition(".")
    file_format = extension.upper() if dot and len(extension) <= 5 else ""
    quality = ""
    high_resolution = False

    if attributes is not None:
        if attributes.bit_depth and attributes.sample_rate:
            high_resolution = attributes.bit_depth >= 24
            quality = _("%(bits)s-bit · %(rate)s kHz") % {
                "bits": attributes.bit_depth,
                "rate": f"{attributes.sample_rate / 1000:g}".replace(".", get_decimal_separator())}

        elif attributes.bitrate:
            if attributes.vbr:
                quality = _("~%(bitrate)s kbps · VBR") % {"bitrate": attributes.bitrate}
            else:
                quality = _("%(bitrate)s kbps") % {"bitrate": attributes.bitrate}

    return _join_quality(file_format, quality, high_resolution, markup)


def describe_quality(basename, attributes, size):
    """The tooltip of a quality: the same words as in the column, and how many kbps a lossless file takes on average,
    which the column doesn't say."""

    quality = format_quality(basename, attributes)

    if attributes.bit_depth and attributes.sample_rate and attributes.length and size:
        quality += " · " + _("%(bitrate)s kbps") % {"bitrate": humanize(round(size * 8 / attributes.length / 1000))}

    return quality


def _join_quality(file_format, quality, high_resolution, markup):

    if not quality:
        return file_format or "—"

    if not markup:
        return f"{file_format} {quality}".strip()

    from pynicotine.gtkgui.widgets.theme import get_souldigger_accent_text_color

    file_format = escape(file_format, quote=False)
    quality = escape(quality, quote=False)

    if high_resolution:
        # "FLAC 24 bits" in the accent colour
        bits, separator, rest = quality.partition(" · ")
        highlighted = f"{file_format} {bits}".strip()
        return f"<span foreground='{get_souldigger_accent_text_color()}'>{highlighted}</span>{separator}{rest}"

    return f"{file_format} {quality}".strip()


def explain_missing_quality(basename, attributes, username=None, is_saved=True, is_missing=False):
    """Why a song doesn't say its quality, or None if it does. username: who it comes from, or None for a file of
    yours. is_saved: False while it hasn't been downloaded. is_missing: downloaded, and not in its place anymore."""

    if not is_song(basename) or has_quality(attributes):
        return None

    if username is None:
        return _("The quality can't be read from the file.")

    if is_missing:
        text = _("%s's program didn't say the quality, and the file isn't there to read it.")

    elif not is_saved:
        text = _("%s's program doesn't say the quality. You'll see it when it has downloaded.")

    else:
        text = _("%s's program doesn't say the quality.")

    return elide_before_name(text % username, username)


def get_quality_sort_value(basename, attributes):
    """Higher is better: lossless before lossy, then more bits, a higher sample rate or a higher bitrate. None when
    nothing is known, and for what isn't a song."""

    if not is_song(basename):
        return None

    bit_depth = sample_rate = bitrate = 0

    if attributes is not None:
        if attributes.bit_depth and attributes.sample_rate:
            bit_depth, sample_rate = attributes.bit_depth, attributes.sample_rate
        else:
            bitrate = attributes.bitrate or 0

    is_lossless = bool(bit_depth) or basename.rpartition(".")[2].lower() in LOSSLESS_EXTENSIONS

    if not is_lossless and not bitrate:
        return None

    return is_lossless, bit_depth, sample_rate, bitrate


def format_album_quality(quality, markup=False):
    """An AlbumQuality in words, the format with most songs first: "MP3 320 kbps · FLAC". Only "MP3" while some of
    its songs don't say theirs, and "FLAC 16–24 bits" when they don't have the same one."""

    if quality.mixed:
        text = _format_mixed_quality(quality, markup)
    else:
        text = format_quality(quality.name, quality.attributes, markup=markup)

    return " · ".join([text, *quality.others])


def _format_range(values):

    lowest, highest = min(values), max(values)
    return f"{lowest:g}" if lowest == highest else f"{lowest:g}–{highest:g}"


def _format_mixed_quality(quality, markup):

    file_format = quality.name.rpartition(".")[2].upper()
    lossless = [key for key in quality.mixed if key[0]]

    if not lossless:
        bitrates = _format_range([bitrate for _bits, bitrate, _is_vbr in quality.mixed])
        are_vbr = [is_vbr for _bits, _bitrate, is_vbr in quality.mixed]

        if all(are_vbr):
            text = _("~%(bitrate)s kbps · VBR") % {"bitrate": bitrates}
        else:
            text = ("~" if any(are_vbr) else "") + _("%(bitrate)s kbps") % {"bitrate": bitrates}

        return _join_quality(file_format, text, False, markup)

    if len(lossless) < len(quality.mixed):
        # Bits for some songs and kbps for others can't be put together
        return file_format

    bit_depths = [bit_depth for bit_depth, _sample_rate in lossless]

    if len(set(bit_depths)) > 1:
        text = _("%(format)s %(bits)s-bit") % {"format": file_format, "bits": _format_range(bit_depths)}
        return escape(text, quote=False) if markup else text

    rates = _format_range([sample_rate / 1000 for _bit_depth, sample_rate in lossless])
    return _join_quality(file_format, _("%(bits)s-bit · %(rate)s kHz") % {
        "bits": bit_depths[0], "rate": rates.replace(".", get_decimal_separator())}, bit_depths[0] >= 24, markup)


def _explain_mixed_quality(quality):
    """One line for each quality, that of most songs first: "FLAC 16 bits · 44.1 kHz: 3 songs"."""

    if len(quality.mixed) > 5:
        # Every song of a VBR album has its own
        return None

    lines = []

    for key, num_songs in sorted(
            quality.mixed.items(), key=lambda item: (item[1], item[0][0] or 0, item[0][1] or 0), reverse=True):
        if key[0]:
            attributes = FileAttributes(bit_depth=key[0], sample_rate=key[1])
        else:
            attributes = FileAttributes(bitrate=key[1], vbr=int(key[2]))

        songs = ngettext("%s song", "%s songs", num_songs) % humanize(num_songs)
        lines.append(f"{format_quality(quality.name, attributes)}: {songs}")

    return "\n".join(lines)


def explain_album_quality(quality):
    """How many songs say theirs, when only some do, or how many have each one. None if there's nothing to add."""

    if quality.mixed:
        return _explain_mixed_quality(quality)

    if not 0 < quality.num_known < quality.num_songs:
        return None

    return _("Quality known for %(num)s of %(total)s songs: %(quality)s") % {
        "num": humanize(quality.num_known), "total": humanize(quality.num_songs),
        "quality": format_quality(quality.name, quality.known_attributes)}


def get_list_view_class():
    """ColumnTreeView with Digsikah's theme in GTK 4, otherwise Nicotine+'s TreeView.
    SOULDIGGER_COLUMNVIEW=0 goes back to TreeView, to compare."""

    import os

    from pynicotine.gtkgui.application import GTK_API_VERSION
    from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED

    if GTK_API_VERSION >= 4 and SOULDIGGER_THEME_ENABLED and os.environ.get("SOULDIGGER_COLUMNVIEW", "1") == "1":
        return ColumnTreeView

    return TreeView
