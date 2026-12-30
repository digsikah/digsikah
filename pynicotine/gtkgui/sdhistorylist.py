# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The list of History: every transfer of a period, with the files of an album folded in one row."""

import os

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import is_banned
from pynicotine.gtkgui.sdcommon import show_ban_moment
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdopen import get_own_album
from pynicotine.gtkgui.sdopen import show_in_shares
from pynicotine.gtkgui.sdopen import show_own_album
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import set_css_class
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled
from pynicotine.sddates import as_line_start
from pynicotine.sdhistory import get_group_title
from pynicotine.sdhistory import group_history
from pynicotine.sdstats import DONE_RESULTS
from pynicotine.sdstats import REFUSED_RESULTS
from pynicotine.utils import human_size
from pynicotine.utils import humanize
from pynicotine.utils import natural_sort_key


class HistoryItem(GObject.Object):
    """A row of the list: a file, or the files of an album. num_files: how many the album had, more than the rows shown
    when it's searched by a song."""

    __gtype_name__ = "SdHistoryItem"

    def __init__(self, rows, num_files=1, is_child=False):
        super().__init__()
        self.rows = rows
        self.num_files = num_files
        self.is_child = is_child

    @property
    def is_group(self):
        return self.num_files > 1 and not self.is_child


class HistoryList(Gtk.Box):

    __gtype_name__ = "SdHistoryList"

    WIDTHS = {"when": 130, "user": 140}
    FONT_SIZE = 12
    CELL_PADDING = 8
    ICON_SIZE = 16
    ICON_GAP = 8
    FIGURE_MARGIN = 12
    END_MARGIN = 24  # after the last column, clear of the scrollbar
    COLOUR_CLASSES = {"ok": "sd-ok", "red": "sd-red", "accent": "sd-accent", "dim": "sd-t2"}

    def __init__(self, application, rows, is_up, describe_result, format_when, get_file_text, setup_name):
        """setup_name(label) prepares the label of a username, which has its name in sd_username."""

        super().__init__(vexpand=True)

        self.application = application
        self.rows = rows
        self.is_up = is_up
        self.describe_result = describe_result
        self.format_when = format_when
        self.get_file_text = get_file_text
        self.setup_name = setup_name
        self._is_searching = False
        self._dims_denied = False
        self._open_groups = set()
        self._labels = []  # of the cells there are, which the rows share as they scroll
        self._figure_width = self._measure("999,9 MB")

        self.store = Gio.ListStore(item_type=HistoryItem)
        self.tree_model = Gtk.TreeListModel.new(self.store, False, False, self._create_children)
        # One click opens an album: there's nothing else to do with a row, so nothing is selected
        self.view = Gtk.ColumnView(
            model=Gtk.NoSelection(model=self.tree_model), show_column_separators=False, show_row_separators=False,
            reorderable=False, single_click_activate=True)
        add_css_class(self.view, "sd-profile-history-view")
        add_css_class(self.view, "sd-unsorted")
        self.view.connect("activate", self.on_activate)

        key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self.on_key_pressed)
        self.view.add_controller(key_controller)

        for title, key in (
            (_("When"), "when"), (_("User"), "user"), (_("File"), "file"), (_("Size"), "size"), (_("Result"), "result")
        ):
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self._setup_cell, key)
            factory.connect("bind", self._bind_cell, key)
            factory.connect("teardown", self._teardown_cell)
            column = Gtk.ColumnViewColumn(title=title, factory=factory, expand=(key == "file"), resizable=True)

            if key != "file":
                column.set_fixed_width(self._get_column_width(key, title))

            self.view.append_column(column)

        self.append(Gtk.ScrolledWindow(
            child=self.view, hexpand=True, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))

    # Columns #

    def _measure(self, text):
        # With the font of the window: the list isn't in it yet
        layout = self.application.window.widget.create_pango_layout(text)
        font = layout.get_context().get_font_description().copy()
        font.set_absolute_size(self.FONT_SIZE * get_ui_scale() * Pango.SCALE)
        layout.set_font_description(font)
        return layout.get_pixel_size()[0]

    def _get_column_width(self, key, title):

        scale = get_ui_scale()

        if key in self.WIDTHS:
            return round(self.WIDTHS[key] * scale)

        if key == "size":
            return (max(self._figure_width, self._measure(title))
                    + round((2 * self.CELL_PADDING + self.FIGURE_MARGIN) * scale))

        # Every reason in full, in any language
        texts = {self.describe_result(row)[0] for row in self.rows} | {title, self._get_partial_text(99, 100)}
        return max(self._measure(text) for text in texts) + round(
            (self.CELL_PADDING + self.ICON_SIZE + self.ICON_GAP + self.END_MARGIN) * scale)

    # Rows #

    @staticmethod
    def _create_children(item):

        if not item.is_group:
            return None

        # In the order of the record, not in the one they arrived
        rows = sorted(item.rows, key=lambda row: natural_sort_key(row["virtual_path"]))
        children = Gio.ListStore(item_type=HistoryItem)
        children.splice(0, 0, [HistoryItem([row], is_child=True) for row in rows])
        return children

    @staticmethod
    def _get_group_key(item):
        # By its oldest file: a group grows at the other end
        row = item.rows[-1]
        return row["username"], row["virtual_path"], row["finished_at"]

    def update(self, is_shown, matches, is_searching):
        """is_shown(row): whether a row counts at all ("Only denied"). matches(row): whether it's what is searched for.
        An album found by some of its songs opens with only those."""

        if not self._is_searching:
            self._open_groups = {self._get_group_key(item) for _index, item, tree_row in self._get_groups()
                                 if tree_row.get_expanded()}

        self._is_searching = is_searching
        items = []

        for group in group_history(row for row in self.rows if is_shown(row)):
            found = [row for row in group if matches(row)] if is_searching else group

            if found:
                items.append(HistoryItem(found, num_files=len(group)))

        # The denied ones step back so that what did arrive stands out. With nothing else in the list they are what
        # you came to read
        self._dims_denied = any(row["result"] not in REFUSED_RESULTS for item in items for row in item.rows)
        self.store.splice(0, self.store.get_n_items(), items)

        # From the end, so that what opens doesn't move what is left
        for _index, item, tree_row in reversed(list(self._get_groups())):
            if (len(item.rows) < item.num_files if is_searching else self._get_group_key(item) in self._open_groups):
                tree_row.set_expanded(True)

    def _get_groups(self):

        for index, item in enumerate(list(self.store)):
            if item.is_group:
                yield index, item, self.tree_model.get_child_row(index)

    # Cells #

    def _setup_cell(self, _factory, list_item, key):

        label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        label.sd_username = None
        label.sd_tree_row = None
        label.sd_ban_mark = None
        list_item.sd_label = label
        self._labels.append(label)

        if key == "file":
            full_text_when_cut(label)
            list_item.sd_num_files = Gtk.Label()
            add_css_class(list_item.sd_num_files, "sd-t2")
            box = Gtk.Box(spacing=12)
            box.append(label)
            box.append(list_item.sd_num_files)
            list_item.set_child(Gtk.TreeExpander(child=box))
        elif key == "user":
            # After the name, so that all the names start at the same place
            label.sd_ban_mark = Gtk.Image(
                icon_name="sd-prohibited-symbolic", valign=Gtk.Align.CENTER, visible=False)
            add_css_class(label.sd_ban_mark, "sd-banned-mark")
            box = Gtk.Box(spacing=8)
            box.append(label)
            box.append(label.sd_ban_mark)
            list_item.set_child(box)
        elif key == "result":
            list_item.sd_icon = Gtk.Image(valign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.PRESENTATION)
            box = Gtk.Box(spacing=self.ICON_GAP)
            box.append(list_item.sd_icon)
            box.append(label)
            list_item.set_child(box)
        else:
            list_item.set_child(label)

        if key == "user":
            self.setup_name(label)

        elif key == "size":
            # The figures end at the same place, in a room that starts where the column starts
            label.set_xalign(1)
            label.set_halign(Gtk.Align.START)
            add_css_class(label, "numeric")
            set_size_request_unscaled(label, self._figure_width, -1)

        # The same menu on any cell of the row, as in every list with names
        cell = label.sd_cell_child = list_item.get_child()
        add_context_click(cell, lambda pos_x, pos_y: self._popup_menu(cell, label, pos_x, pos_y))

    def _teardown_cell(self, _factory, list_item):
        """The menu of a cell knows its cell: left whole, no row of a History you close would ever be freed."""

        label = list_item.sd_label
        list_item.sd_label = list_item.sd_num_files = list_item.sd_icon = None
        self._labels.remove(label)
        cell = label.sd_cell_child
        label.sd_cell_child = label.sd_tree_row = label.sd_ban_mark = None
        release_page(cell)

    def _bind_cell(self, _factory, list_item, key):

        label = list_item.sd_label
        tree_row = list_item.get_item()
        item = tree_row.get_item()
        row = item.rows[0]
        label.sd_username = row["username"]
        label.sd_tree_row = tree_row

        # The style goes on the cells: the row can't be marked from code without GTK crashing
        cell = list_item.get_child().get_parent()

        if cell is not None:
            set_css_class(cell, "sd-group-row", item.is_group)
            set_css_class(cell, "sd-denied-row",
                          self._dims_denied and all(row["result"] == "denied" for row in item.rows))

        if key == "when":
            # When and who are already on the row of the album
            label.set_label("" if item.is_child else as_line_start(self.format_when(row["finished_at"])))
            add_css_class(label, "sd-t2")
            add_css_class(label, "sd-history-when")

        elif key == "user":
            label.set_label("" if item.is_child else row["username"])

        elif key == "file":
            self._bind_file(list_item, tree_row, item)

        elif key == "size":
            size = sum(row["size"] or 0 for row in item.rows)
            label.set_label(human_size(size) if size else "—")

        else:
            text, colour, icon_name = self._describe(item)
            label.set_label(text)
            list_item.sd_icon.set_from_icon_name(icon_name)

            # What arrived has a green tick, even beside a plain text: that is where the eye finds it
            icon_colour = "ok" if colour is None else colour

            for name, css_class in self.COLOUR_CLASSES.items():
                set_css_class(label, css_class, name == colour)
                set_css_class(list_item.sd_icon, css_class, name == icon_colour)

        self._show_ban(label)

    @staticmethod
    def _show_ban(label):
        """All the row of someone you banned steps back to grey, with a ⊘ after the name."""

        from pynicotine.gtkgui.sdusers import update_banned_mark  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdusers import update_banned_name  # pylint: disable=import-outside-toplevel

        username = label.sd_username
        cell = label.sd_cell_child.get_parent()

        if cell is not None:
            set_css_class(cell, "sd-banned-row", is_banned(username))

        if label.sd_ban_mark is None:
            return

        update_banned_name(label, username)

        if label.get_label():
            update_banned_mark(label.sd_ban_mark, username)
        else:
            label.sd_ban_mark.set_visible(False)

    def update_ban(self, username):
        """In place, so the list keeps its scroll position."""

        show_ban_moment(self.view)

        for label in self._labels:
            if label.sd_username == username:
                if label.sd_ban_mark is not None:
                    show_ban_moment(label.sd_ban_mark)

                self._show_ban(label)

    def _bind_file(self, list_item, tree_row, item):

        label = list_item.sd_label
        virtual_path = item.rows[0]["virtual_path"]
        list_item.get_child().set_list_row(tree_row)
        list_item.sd_num_files.set_visible(item.is_group)
        set_css_class(label, "sd-history-album", item.is_group)

        if item.is_group:
            label.set_label(get_group_title(virtual_path, self.is_up))
            list_item.sd_num_files.set_label(self._get_num_files_text(item))
            return

        label.set_label(virtual_path.rpartition("\\")[2] if item.is_child else self.get_file_text(virtual_path))

    @staticmethod
    def _get_num_files_text(item):

        if len(item.rows) < item.num_files:
            return ngettext("%(num)s of %(total)s file", "%(num)s of %(total)s files", item.num_files) % {
                "num": humanize(len(item.rows)), "total": humanize(item.num_files)}

        return ngettext("%(num)s file", "%(num)s files", item.num_files) % {"num": humanize(item.num_files)}

    @staticmethod
    def _get_partial_text(num_done, num_files):
        return ngettext("%(num)s of %(total)s done", "%(num)s of %(total)s done", num_files) % {
            "num": humanize(num_done), "total": humanize(num_files)}

    def _describe(self, item):
        """The result of a file, or the one all the files of an album share: its text, colour and icon. If they differ,
        how many were done, with the icon of what is missing: a failure before anything else."""

        results = {self.describe_result(row) for row in item.rows}

        if len(results) == 1:
            return results.pop()

        num_done = sum(1 for row in item.rows if row["result"] in DONE_RESULTS)
        missing = [self.describe_result(row) for row in item.rows if row["result"] not in DONE_RESULTS]
        _text, _colour, icon_name = next(
            (result for result in missing if result[1] == "red"), missing[0] if missing else next(iter(results)))
        return self._get_partial_text(num_done, len(item.rows)), "dim", icon_name

    # Opening and closing #

    @staticmethod
    def _toggle(tree_row):

        if tree_row is None or not tree_row.is_expandable():
            return False

        tree_row.set_expanded(not tree_row.get_expanded())
        return True

    def on_activate(self, _view, position):
        self._toggle(self.tree_model.get_item(position))

    def on_key_pressed(self, _controller, keyval, _keycode, state):
        """→ opens an album and ← closes it, as in Transfers."""

        if keyval not in {Gdk.KEY_Left, Gdk.KEY_Right} or state & Gtk.accelerator_get_default_mod_mask():
            return False

        tree_row = self._find_tree_row(self.get_root().get_focus())

        if tree_row is None or not tree_row.is_expandable() or tree_row.get_expanded() == (keyval == Gdk.KEY_Right):
            return False

        return self._toggle(tree_row)

    def _find_tree_row(self, widget):
        """Of the row that has the focus: GTK doesn't say which one it is."""

        if widget is None or not widget.is_ancestor(self.view):
            return None

        tree_row = getattr(widget, "sd_tree_row", None)
        child = widget.get_first_child()

        while tree_row is None and child is not None:
            tree_row = self._find_tree_row(child)
            child = child.get_next_sibling()

        return tree_row

    def _get_shared_path(self, history_item):
        """Where an upload, or the folder of an album, is on your computer. None if you don't share it any more: the
        history only keeps the path that others see. Of a download it keeps the one of the other person."""

        if not self.is_up:
            return None

        from pynicotine.gtkgui.sdprofile import is_in_shares  # pylint: disable=import-outside-toplevel

        path = core.shares.virtual2real(history_item.rows[0]["virtual_path"])

        if not is_in_shares(path):
            return None

        return os.path.dirname(path) if history_item.is_group else path

    def _get_own_album(self, history_item):
        """The one in your collection with what went up or came down, if it did."""

        rows = [row for row in history_item.rows if row["result"] == "done"]
        file_paths = [core.shares.virtual2real(row["virtual_path"]) if self.is_up else row["local_path"]
                      for row in rows]
        return get_own_album(self.application.window, [file_path for file_path in file_paths if file_path])

    def _create_row_menu(self, tree_row):
        """What is about the row itself. The path shows nowhere else in History, so it can be copied."""

        history_item = tree_row.get_item()
        path = history_item.rows[0]["virtual_path"]
        copy_text = _("Copy _File Path")

        if history_item.is_group:
            path = path.rpartition("\\")[0]
            copy_text = _("Copy _Folder Path")

        group = Gio.SimpleActionGroup()
        menu = Gio.Menu()

        def add_item(name, text, callback, accelerator=None):

            action = Gio.SimpleAction(name=name)
            action.connect("activate", lambda *_args: callback())
            group.add_action(action)

            item = Gio.MenuItem.new(text, f"sdhistory.{name}")
            item.set_icon(Gio.ThemedIcon.new(get_menu_icon(text)))

            if accelerator:
                item.set_attribute_value("accel", GLib.Variant("s", accelerator))

            menu.append_item(item)

        if tree_row.is_expandable():
            text, accelerator = (_("Collapse"), "Left") if tree_row.get_expanded() else (_("Expand"), "Right")
            add_item("toggle", text, lambda: self._toggle(tree_row), accelerator)

        album = self._get_own_album(history_item)

        if album is not None:
            add_item("album", _("Go to album"), lambda: show_own_album(self.application.window, album))

        shared_path = self._get_shared_path(history_item)

        if shared_path is not None:
            add_item("show-shares", _("Show in Shared folders"),
                     lambda: show_in_shares(self.application.window, shared_path))

        add_item("copy-path", copy_text, lambda: clipboard.copy_text(path))
        self.insert_action_group("sdhistory", group)
        return menu

    def _popup_menu(self, cell, label, pos_x, pos_y):

        tree_row = label.sd_tree_row

        if tree_row is None:
            return False

        popup_person_menu(self.application, cell, label.sd_username, pos_x, pos_y,
                          first_section=self._create_row_menu(tree_row))
        return True
