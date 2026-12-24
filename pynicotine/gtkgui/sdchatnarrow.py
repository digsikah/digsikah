# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Chat in a narrow window (half a laptop screen), like Windows' ListDetailsView (Mail, WhatsApp): under
COLLAPSE_WIDTH the list on the left and the conversation take turns. With a conversation or a room open, only it
shows, and ← at the start of the first row goes back to the list; choosing one there shows it again.

Rooms does the same with its own list. Discover takes the whole page, in a window of any width."""

from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import PAGE_MARGIN
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale


class ChatNarrow:

    # Effective px of the window. Wider, the list and the conversation fit side by side (the minimum is 699 px for
    # Messages and 659 for a room)
    COLLAPSE_WIDTH = 800

    def __init__(self, sidebar):

        self.sidebar = sidebar
        self.window = sidebar.window
        self.is_collapsed = False
        self.is_showing_list = False
        self.last_current = None

        self.back_button = Gtk.Button(icon_name="sd-arrow-left-symbolic", valign=Gtk.Align.CENTER, visible=False)
        add_css_class(self.back_button, "sd-back-arrow")  # The arrow narrows while pressed
        add_css_class(self.back_button, "flat")
        add_css_class(self.back_button, "sd-icon-button")
        add_css_class(self.back_button, "sd-narrow-back")
        self.back_button.connect("clicked", self.on_back)

        self.window.widget.add_tick_callback(self.on_tick)

    def place_back_button(self, switcher_row):
        """Before the selector of the section, in the first row of the page that is shown."""

        parent = self.back_button.get_parent()

        if parent is switcher_row:
            return

        if parent is not None:
            parent.remove(self.back_button)

        switcher_row.prepend(self.back_button)

    def on_tick(self, *_args):

        width = self.window.widget.get_width()

        if width <= 0:
            return True

        is_collapsed = width < round(self.COLLAPSE_WIDTH * get_ui_scale())
        current = self.sidebar.get_current_key()
        changed = False

        if is_collapsed != self.is_collapsed:
            self.is_collapsed = is_collapsed
            # Made narrow: what you were reading stays on screen
            self.is_showing_list = False
            changed = True

        if current != self.last_current:
            # A conversation or a room chosen in the list (or opened from elsewhere): it shows
            self.last_current = current
            self.is_showing_list = False
            changed = True

        if changed:
            self.apply()

        return True

    def show_detail(self):

        if self.is_showing_list:
            self.is_showing_list = False
            self.apply()

    def on_back(self, *_args):
        self.is_showing_list = True
        self.apply()

    def show_list(self):
        """Users or Rooms, chosen in the first row: in a narrow window, the list to choose one."""

        self.last_current = self.sidebar.get_current_key()
        self.on_back()

    def update_list(self):
        """The list comes and goes with what you type in Discover and Banned users."""

        if self.sidebar.widget.get_visible() != self.shows_list(self.sidebar.get_active_page_id()):
            self.apply()

    def shows_list(self, page_id):

        if self.sidebar.has_own_list():
            return self.sidebar.shows_results()

        return not self.is_collapsed or self.is_showing_list or not self.has_detail(page_id)

    def shows_rooms_list(self, is_choosing):
        """is_choosing: you're not looking at the conversation of a room."""
        return not self.is_collapsed or self.is_showing_list or is_choosing

    def shows_detail(self, page_id):
        return not self.is_collapsed or not self.shows_list(page_id)

    def apply(self):

        sidebar = self.sidebar
        page_id = sidebar.get_active_page_id()
        show_list = self.shows_list(page_id)

        sidebar.widget.set_visible(show_list)
        # Alone, the list takes the whole width, with the page's air on its right as the conversation had
        is_results = sidebar.has_own_list()
        is_alone = show_list and (self.is_collapsed or (is_results and not sidebar.has_room_for_results()))
        sidebar.widget.set_hexpand(is_alone)
        sidebar.widget.set_margin_end(PAGE_MARGIN if is_alone else 0)

        # The page shown (a conversation, someone's profile) hides while the list shows; Rooms does it by itself
        for box_page_id in ("private", "userbrowse"):
            rows_box = sidebar.get_rows_boxes().get(box_page_id)

            if rows_box is None:
                continue

            child = rows_box.get_first_child()

            while child is not None:
                if child is not sidebar.widget:
                    child.set_visible(self.shows_detail(box_page_id) and not is_alone)

                child = child.get_next_sibling()

        sidebar.update_directory()

        view = sidebar.get_view()
        shows_room = view == "rooms" and not self.is_showing_list and sidebar.get_current_key() != ("nav", "rooms")
        self.back_button.set_visible(self.is_collapsed and (shows_room or (not is_results and not show_list)))
        self.back_button.set_tooltip_text(_("Back to the list"))

    def has_detail(self, _page_id):
        """A conversation or a profile open."""
        return self.sidebar.get_current_key() is not None
