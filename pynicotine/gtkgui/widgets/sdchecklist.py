# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A list with a check box on each row, with the two ways of selecting of Windows. With no box ticked, a click on a row
picks that row alone, as in File Explorer. Once there are ticks, it's the "multiple" mode of WinUI: a click anywhere on
a row adds it or takes it away, and a click outside doesn't undo it; Esc or the box of the header does. The boxes only
show when they're of use: on the row where you are, or on all of them once there are ticks."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.columnview import show_focus_among_selected
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.theme import add_css_class

PAGE_ROWS = 10


class CheckList:

    def __init__(self, view, selection, column, activate):

        self.view = view
        self.selection = selection
        self.column = column
        self.activate = activate
        self.is_marking = False  # there are ticks, and not only a row picked with a click
        self.anchor = None       # where Shift + click starts
        self.checks = {}
        self.header_check = None
        self._is_updating = False

        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._setup)
        factory.connect("bind", self._bind)
        factory.connect("unbind", self._unbind)
        column.set_factory(factory)

        click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._on_pressed)
        view.add_controller(click)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key_pressed)
        view.add_controller(keys)

        sdspace.keep_for(view, column.get_visible, only_keyboard=True)
        show_focus_among_selected(view, selection)
        add_css_class(view, "sd-check-list")
        view.connect("map", lambda *_args: idle_add(self._add_header_check))

    # Rows #

    def _setup(self, _factory, list_item):

        # The keyboard is on the row, never on its box too: Space ticks it
        check = Gtk.CheckButton(valign=Gtk.Align.CENTER, focusable=False)
        check.add_css_class("sd-row-check")  # 16 px, with room above and below in a 24 px row
        check.connect("toggled", self._on_check_toggled, list_item)
        list_item.set_child(check)
        self.add_cell(list_item)

    def _bind(self, _factory, list_item):

        position = list_item.get_position()
        self.checks[position] = list_item.get_child()
        self._set_active(self.checks[position], self.is_marking and self.selection.is_selected(position))

    def _unbind(self, _factory, list_item):

        if self.checks.get(list_item.get_position()) is list_item.get_child():
            del self.checks[list_item.get_position()]

    @staticmethod
    def add_cell(list_item):
        """To call for each cell of the other columns, once it has its child: a click finds its row by it."""
        list_item.get_child().sd_list_item = list_item

    @staticmethod
    def _get_cell_position(cell):

        child = cell.get_first_child() if cell is not None else None
        list_item = getattr(child, "sd_list_item", None)
        position = list_item.get_position() if list_item is not None else Gtk.INVALID_LIST_POSITION

        return position if position != Gtk.INVALID_LIST_POSITION else None

    def get_position_at(self, pos_x, pos_y):
        """The row under a point of the list, or None, and whether it's on the cell or the box to tick."""

        widget = self.view.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        while widget is not None and widget is not self.view and widget.get_css_name() != "cell":
            widget = widget.get_parent()

        if widget is None or widget is self.view:
            return None, False

        return self._get_cell_position(widget), isinstance(widget.get_first_child(), Gtk.CheckButton)

    def _get_focused_position(self):

        root = self.view.get_root()
        widget = root.get_focus() if root is not None else None

        while widget is not None and widget is not self.view:
            if widget.get_css_name() == "row":
                return self._get_cell_position(widget.get_first_child())

            widget = widget.get_parent()

        return None

    # Selection #

    def _set_active(self, check, is_active, is_inconsistent=False):

        self._is_updating = True
        check.set_active(is_active)
        check.set_inconsistent(is_inconsistent)
        self._is_updating = False

    def update(self):
        """After any change of the selection or of the rows."""

        num_selected = self.selection.get_selection().get_size()

        if not num_selected:
            self.is_marking = False
            self.anchor = None

        elif num_selected == 1 and not self.is_marking:
            self.anchor = self.selection.get_selection().get_nth(0)

        elif num_selected > 1 and self.column.get_visible():
            # Also with Ctrl, Shift or dragging
            self.is_marking = True

        if self.is_marking:
            add_css_class(self.view, "sd-marking")
        else:
            self.view.remove_css_class("sd-marking")

        for position, check in self.checks.items():
            self._set_active(check, self.is_marking and self.selection.is_selected(position))

        if self.header_check is None:
            return

        num_rows = self.selection.get_n_items()
        is_all = self.is_marking and num_selected == num_rows
        self._set_active(self.header_check, is_all, self.is_marking and not is_all)
        self.header_check.set_sensitive(num_rows > 0)
        self.header_check.set_tooltip_text(_("Deselect All") if is_all else _("Select All"))
        sdkeyboard.set_name(self.header_check, _("Select All"))

    def _mark(self, position, is_marked):

        self.is_marking = True
        self.anchor = position

        if is_marked:
            self.selection.select_item(position, False)
        else:
            self.selection.unselect_item(position)

        self.update()

    def _mark_range(self, position):
        """From the last row you marked to this one, on top of what was marked."""

        anchor = self.anchor if self.anchor is not None else position
        self.is_marking = True
        self.selection.select_range(min(anchor, position), abs(anchor - position) + 1, False)
        self.update()

    def _focus(self, position):
        self.view.scroll_to(position, None, Gtk.ListScrollFlags.FOCUS, None)

    def pick(self, position):
        """A row to jump to: picked, or with something marked only with the focus, so the marks aren't lost."""

        self.view.scroll_to(
            position, None,
            Gtk.ListScrollFlags.FOCUS | (Gtk.ListScrollFlags(0) if self.is_marking else Gtk.ListScrollFlags.SELECT),
            None)

    def _on_check_toggled(self, check, list_item):

        if not self._is_updating:
            self._mark(list_item.get_position(), check.get_active())

    def _on_pressed(self, gesture, num_press, pos_x, pos_y):

        position, is_check_cell = self.get_position_at(pos_x, pos_y)
        state = gesture.get_current_event_state()

        if self._is_on_header_check(pos_x, pos_y):
            # The title takes the press before the box; the whole title answers, as the cells below
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            self.header_check.set_active(not self.header_check.get_active())
            return

        if position is None:
            if self.is_marking and pos_y > self._get_header_height():
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)  # dragging from there would replace the marks
            return

        if not self.is_marking and not is_check_cell:
            return

        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        if state & Gdk.ModifierType.SHIFT_MASK:
            self._mark_range(position)
        else:
            self._mark(position, not (self.is_marking and self.selection.is_selected(position)))

        self._focus(position)

        if num_press == 2 and not is_check_cell and not state & (
                Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
            # The two clicks left the row as it was
            self.activate(self.view, position)

    def _on_key_pressed(self, _controller, keyval, _keycode, state):

        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False

        if keyval == Gdk.KEY_Escape and self.is_marking:
            self.selection.unselect_all()
            return True

        position = self._get_focused_position()

        if position is None:
            return False

        if keyval in {Gdk.KEY_space, Gdk.KEY_KP_Space}:
            if self.column.get_visible():
                self._mark(position, not (self.is_marking and self.selection.is_selected(position)))
                return True

            return False

        if not self.is_marking:
            return False

        last = self.selection.get_n_items() - 1
        target = {
            Gdk.KEY_Up: position - 1, Gdk.KEY_Down: position + 1, Gdk.KEY_Home: 0, Gdk.KEY_End: last,
            Gdk.KEY_Page_Up: position - PAGE_ROWS, Gdk.KEY_Page_Down: position + PAGE_ROWS
        }.get(keyval)

        if target is None:
            return False

        target = max(0, min(target, last))

        if state & Gdk.ModifierType.SHIFT_MASK:
            self.selection.select_range(min(position, target), abs(position - target) + 1, False)

        self._focus(target)
        return True

    # Header #

    def _get_header(self):

        header = self.view.get_first_child()

        while header is not None and header.get_css_name() != "header":
            header = header.get_next_sibling()

        return header

    def _get_header_height(self):

        header = self._get_header()
        return header.get_height() if header is not None else 0

    def _is_on_header_check(self, pos_x, pos_y):

        if self.header_check is None or not self.header_check.get_sensitive():
            return False

        title = self._get_header().get_first_child()
        success, bounds = title.compute_bounds(self.view)

        return success and (bounds.get_x() <= pos_x < bounds.get_x() + bounds.get_width()
                            and bounds.get_y() <= pos_y < bounds.get_y() + bounds.get_height())

    def _add_header_check(self):
        """GTK has no API to put something in the title of a column, so it goes in the title GTK makes."""

        header = self._get_header()
        title = header.get_first_child() if header is not None else None
        content = title.get_first_child() if title is not None else None

        if self.header_check is not None or not isinstance(content, Gtk.Box):
            return

        self.header_check = Gtk.CheckButton(valign=Gtk.Align.CENTER)
        self.header_check.add_css_class("sd-row-check")
        self.header_check.connect("toggled", self._on_header_toggled)
        content.prepend(self.header_check)
        self.update()

    def _on_header_toggled(self, check):

        if self._is_updating:
            return

        if check.get_active():
            self.is_marking = True
            self.selection.select_all()
        else:
            self.selection.unselect_all()

        self.update()
