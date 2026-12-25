# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Your recent searches, in a list under the search field when you click it before typing, from any tab. Once you type,
the suggestions take its place (widgets/combobox.py). The keyboard stays in the field, as with the suggestions."""

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdwishideas
from pynicotine.config import config
from pynicotine.gtkgui.sdcommon import clear_box
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.sdlayout import with_shortcut
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.theme import FIELD_LIST_GAP
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import set_flyout_gap
from pynicotine.gtkgui.widgets.theme import set_size_request_unscaled
from pynicotine.sdrecentsearches import get_recent_searches
from pynicotine.sdrecentsearches import is_same_search


class RecentSearchesFlyout:

    def __init__(self, searches):

        self.searches = searches
        self.combobox = searches.search_combobox
        self.entry = searches.window.search_entry
        self.typed_text = None  # what the field had before the arrows
        self.is_updating_entry = False

        # It doesn't take the keyboard or close by itself, so you can type at any time
        self.popover = Gtk.Popover(has_arrow=False, autohide=False, position=Gtk.PositionType.BOTTOM, can_focus=False)
        set_flyout_gap(self.popover, FIELD_LIST_GAP)
        add_css_class(self.popover, "sd-recent-flyout")
        set_name(self.popover, _("Recent searches"))
        self.popover.set_parent(self.entry)

        box = self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Gtk.Box(spacing=8)
        add_css_class(header, "sd-recent-header")
        header.append(new_label(_("Recent searches"), css_classes=("sd-t2", "sd-caption"), hexpand=True))
        self.clear_button = Gtk.Button(label=_("Delete them all"), valign=Gtk.Align.CENTER, focusable=False,
                                       tooltip_text=_("Forget your search history"))
        add_css_class(self.clear_button, "flat")
        add_css_class(self.clear_button, "sd-link")
        self.clear_button.connect("clicked", self.on_clear)
        header.append(self.clear_button)
        box.append(header)

        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True)
        add_css_class(self.list, "sd-recent-list")
        self.list.connect("row-activated", self.on_row_activated)
        box.append(self.list)
        self.popover.set_child(box)
        self.popover.connect("closed", self.on_closed)

        # Kept here because contains_pointer() stays true on Windows once the list closes under the pointer
        self.is_pointer_inside = False
        pointer_controller = Gtk.EventControllerMotion()
        pointer_controller.connect("enter", self.on_pointer_move)
        pointer_controller.connect("motion", self.on_pointer_move)
        pointer_controller.connect("leave", self.on_pointer_leave)
        self.popover.add_controller(pointer_controller)

        self.focus_controller = Gtk.EventControllerFocus()
        self.focus_controller.connect("leave", self.on_focus_leave)
        self.entry.add_controller(self.focus_controller)

        # Before the shortcuts of the field, which are for its suggestions
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key_pressed)
        self.combobox.widget.add_controller(keys)

        self.entry.connect("changed", self.on_text_changed)
        self.entry.connect("unmap", self.close)
        self.entry.connect("activate", self.on_enter)

    # Open and close #

    def is_open(self):
        return self.popover.get_visible()

    def is_field_untouched(self):
        """Empty, or with the search of its tab, not something being typed."""

        text = self.entry.get_text()
        page = self.searches.sd_filters_tab
        return not text or (page is not None and text == page.text)

    def open(self):
        """Does nothing without recent searches: an empty list would only be in the way."""

        if not self.entry.get_mapped() or not self.is_field_untouched() or not self.refresh():
            return False

        if not self.is_open():
            # As wide as the field with its padding, less the border of the list (measured: already scaled)
            _is_computed, bounds = self.entry.compute_bounds(self.entry)
            set_size_request_unscaled(self.box, round(bounds.get_width()) - 2, -1)
            self.popover.popup()

        return True

    def close(self, *_args):
        self.popover.popdown()

    def on_closed(self, *_args):
        self.is_pointer_inside = False
        self._restore_typed_text()

    def on_enter(self, *_args):
        # Enter searches what the field shows, the row of the arrows too
        self.typed_text = None
        self.close()

    def on_text_changed(self, *_args):

        if self.is_updating_entry:
            return

        self.typed_text = None

        if (not self.entry.get_text() and self.focus_controller.contains_focus()
                and not self.combobox.is_updating_entry()):
            # Everything deleted: the recent ones again
            self.open()
            return

        self.close()

    def on_focus_leave(self, *_args):
        # On Windows, a click on the list takes the focus of the window: closing now would lose the click
        if not self.is_pointer_inside:
            self.close()

    def on_pointer_move(self, *_args):
        self.is_pointer_inside = True

    def on_pointer_leave(self, *_args):

        self.is_pointer_inside = False

        if not self.focus_controller.contains_focus():
            self.close()

    # Rows #

    def get_terms(self):

        if not config.sections["searches"]["enable_history"]:
            return []

        return get_recent_searches(config.sections["searches"]["history"],
                                   open_terms=[page.text for page in self.searches.pages.values() if page.show_page])

    def _get_wish_ideas(self):
        """{search in lower case: why it's an idea for a wish}."""

        wishes_data = self.searches.wishes_data
        return sdwishideas.get_ideas(wishes_data.get_wishes()) if wishes_data is not None else {}

    def refresh(self):

        clear_box(self.list)
        terms = self.get_terms()
        ideas = self._get_wish_ideas() if terms else {}

        for term in terms:
            self.list.append(self._create_row(term, ideas.get(" ".join(term.lower().split()))))

        self.list.unselect_all()
        return bool(terms)

    def _create_row(self, term, idea):

        row = Gtk.ListBoxRow(focusable=False)
        row.sd_term = term
        line = Gtk.Box(spacing=4)
        label = full_text_when_cut(new_label(term, hexpand=True))
        label.set_max_width_chars(1)  # as wide as the field, not as its text
        line.append(label)

        if idea is not None:
            # It found nothing, or only locked files: a ☆ to wish for it
            reason = _("Only locked files") if idea == sdwishideas.LOCKED else _("No results")
            line.append(self._create_button("sd-star-symbolic", "sd-recent-wish", self.on_wish, term, idea,
                                            tooltip=reason + "\n" + _("Save as wish: we'll keep searching for it")))

        line.append(self._create_button("sd-dismiss-symbolic", "sd-recent-remove", self.on_remove, term,
                                        tooltip=with_shortcut(_("Remove from history"), _("Del"))))
        row.set_child(line)
        set_name(row, term)
        return row

    @staticmethod
    def _create_button(icon_name, css_class, callback, *args, tooltip):

        button = Gtk.Button(icon_name=icon_name, valign=Gtk.Align.CENTER, tooltip_text=tooltip, focusable=False)
        add_css_class(button, "flat")
        add_css_class(button, css_class)
        button.connect("clicked", lambda _button: callback(*args))
        return button

    # Keyboard #

    def on_key_pressed(self, _controller, keyval, _keycode, state):

        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK):
            return False

        if not self.is_open():
            # Down opens it, as in the search box of Windows; with suggestions open, the key is theirs
            return (keyval in {Gdk.KEY_Down, Gdk.KEY_KP_Down} and not self.combobox.is_list_open()
                    and self.open())

        if keyval in {Gdk.KEY_Down, Gdk.KEY_KP_Down}:
            self._move(1)
            return True

        if keyval in {Gdk.KEY_Up, Gdk.KEY_KP_Up}:
            self._move(-1)
            return True

        if keyval == Gdk.KEY_Escape:
            self.close()
            return True

        row = self.list.get_selected_row()

        if row is not None and keyval in {Gdk.KEY_Delete, Gdk.KEY_KP_Delete}:
            self.on_remove(row.sd_term)
            return True

        if keyval in {Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab}:
            self.close()

        return False

    def _move(self, step):
        """The field shows the marked search; past either end, what it had is back (WinUI's AutoSuggestBox)."""

        row = self.list.get_selected_row()

        if row is not None:
            position = row.get_index() + step
        else:
            position = 0 if step > 0 else self._get_num_rows() - 1

        new_row = self.list.get_row_at_index(position) if position >= 0 else None

        if new_row is None:
            self.list.unselect_all()
            self._restore_typed_text()
            return

        self.list.select_row(new_row)

        if self.typed_text is None:
            self.typed_text = self.entry.get_text()

        self._set_entry_text(new_row.sd_term)

    def _get_num_rows(self):
        return len(list(self.list))

    def _set_entry_text(self, text):

        self.is_updating_entry = True

        try:
            self.combobox.set_text(text)
        finally:
            self.is_updating_entry = False

        self.entry.set_position(-1)

    def _restore_typed_text(self):

        if self.typed_text is not None:
            text, self.typed_text = self.typed_text, None
            self._set_entry_text(text)

    # Actions #

    def on_row_activated(self, _list, row):

        self.typed_text = None
        self._set_entry_text(row.sd_term)
        self.close()
        self.searches.on_search()

    def on_wish(self, term, reason):

        self.close()
        # The wish dialog, to say what album it is
        from pynicotine.gtkgui.sdwishdialog import open_for_text  # pylint: disable=import-outside-toplevel
        open_for_text(self.searches.window, term, search_text=term, unlocked_only=reason == sdwishideas.LOCKED)

    def on_remove(self, term):

        history = config.sections["searches"]["history"]

        # Written with other symbols it's the same one, and it would take the place of the one just removed
        for other_term in [other_term for other_term in history if is_same_search(str(other_term), term)]:
            history.remove(other_term)
            self.combobox.remove_id(str(other_term))

        config.write_configuration()
        self._restore_typed_text()

        if self.searches.sd_search_home is not None:
            self.searches.sd_search_home.refresh()

        self._refresh_after_change()

    def on_clear(self, *_args):
        self.typed_text = None
        self.close()
        self.searches.clear_search_history()

    def _refresh_after_change(self):

        if not self.refresh():
            self.close()

        # On Windows, the click took the focus of the window
        GLib.idle_add(self._focus_field_idle)

    def _focus_field_idle(self):

        if self.entry.get_mapped() and not self.focus_controller.contains_focus():
            self.entry.grab_focus_without_selecting()

        return False
