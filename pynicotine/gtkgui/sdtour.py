# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The guided tour: what you can do with Digsikah, in the order you would do it. Search, download, listen, share, meet
the others, and what is at the top right.

Each stop opens its section and lights two things: its tab, so you know where it is, and the part the bubble talks
about (sdspotlight). A sentence or two on what isn't obvious; what each button does is in its tooltip and in Help."""

import re

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdidle import on_every_frame
from pynicotine.gtkgui.widgets.sdkeyboard import show_focus
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdspotlight import PADDING
from pynicotine.gtkgui.widgets.sdspotlight import Spotlight
from pynicotine.gtkgui.widgets.sdteachingtip import set_paused
from pynicotine.gtkgui.widgets.sdtourart import TourArt
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class

WIDTH = 334            # 336 with its edge, the widest of a TeachingTip
TEXT_CHARS = 38
TAB_PADDING = -1       # Not to the lines that separate the tabs
QUOTE_START = re.compile(r"([«„“]\u202f?[^\s»“”]+) ")   # No line ends with the first word of a name in quotes
ROWS_TOP = 55          # The bubble beside the folders points at the first ones
ROW_MIDDLE = 16        # or at the last one, if there are fewer


class GuidedTour:

    def __init__(self, window, chrome):

        self.window = window
        self.chrome = chrome
        self.index = 0
        self.targets = []
        self.previous_focus = None
        self.visit = None            # What you had open before
        self.is_first_time = False
        self._moving = False

        # (section, what the bubble points at, drawing, title, text)
        self.all_stops = (
            ("search", self._search_field, "search", _("Search for whatever you want"),
             _("Type its name and double-click a result to download it. If you can't find it, save it in “Wishes” "
               "and Digsikah will keep searching for it.")),
            ("transfers", self._transfers_selector, "transfers", _("Follow your downloads"),
             _("If one doesn't start, right-click it and choose “Why isn't it downloading?”. In “Uploads”, what "
               "others take from you.")),
            ("collection", self._collection_selector, "collection", _("Listen to your music"),
             _("All you have, by album, artist and song. This is where you listen to it: what you share is chosen "
               "in Shared folders.")),
            ("myshares", self._folders_box, "myshares", _("Choose what you share"),
             _("These are the folders others can download from. Put a lock on one, and only the people you choose "
               "will get in.")),
            ("social", self._social_selector, "social", _("Meet the others"),
             _("In “Chat”, your conversations and the rooms. In “Users”, the people you follow and what's new in "
               "their folders.")),
            (None, self._top_right, "you", _("And up here, what's yours"),
             _("Your notices, Settings, and your profile in your picture. To take the tour again, open Help with "
               "F1."))
        )
        self.stops = self.all_stops

        self.spotlight = Spotlight(window.widget, titlebar=getattr(chrome, "header_bar", None))
        self._create_popover()

        # The keys are the tour's wherever the focus is: the page of a stop can take it (Search puts it in its field)
        self.key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.NONE)
        self.key_controller.connect("key-pressed", self.on_key_pressed)
        window.widget.add_controller(self.key_controller)

        # With the focus in the bubble, which is a surface of its own, the window doesn't get them
        popover_key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        popover_key_controller.connect("key-pressed", self.on_key_pressed)
        self.popover.add_controller(popover_key_controller)
        sdspace.keep_for(self.popover, lambda: True)
        sdspace.keep_for(window.widget, self.has_keys)

    def destroy(self):

        self.window.widget.remove_controller(self.key_controller)
        self._clear_targets()
        self.spotlight.hide()

        if self.popover.get_parent() is not None:
            self.popover.unparent()

    # Bubble #

    def _create_popover(self):

        self.popover = Gtk.Popover(autohide=False, has_arrow=True)
        add_css_class(self.popover, "sd-tour-popover")
        self.popover.connect("closed", self.on_closed)

        # Edge to edge at the top, like the hero content of a TeachingTip
        self.art = TourArt()
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(text_box, "sd-tour")

        header = Gtk.Box(spacing=8)
        self.title_label = Gtk.Label(xalign=0, hexpand=True, wrap=True, max_width_chars=30)
        add_css_class(self.title_label, "sd-tour-title")
        close_button = self.close_button = Gtk.Button(icon_name="sd-caption-close-symbolic", valign=Gtk.Align.START,
                                                      tooltip_text=_("Skip the tour"))
        add_css_class(close_button, "flat")
        add_css_class(close_button, "sd-tip-close")
        close_button.connect("clicked", self.on_skip)
        header.append(self.title_label)
        header.append(close_button)

        self.text_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=TEXT_CHARS, width_chars=TEXT_CHARS)
        add_css_class(self.text_label, "sd-tour-text")
        tie_label_words(self.text_label)

        footer = Gtk.Box(spacing=8)
        add_css_class(footer, "sd-tour-footer")
        self.counter_label = Gtk.Label(xalign=0, hexpand=True, valign=Gtk.Align.CENTER)
        add_css_class(self.counter_label, "sd-tour-counter")
        self.back_button = Gtk.Button(label=_("Back"))
        self.back_button.connect("clicked", self.on_back)
        self.next_button = Gtk.Button(label=_("Next"))
        add_css_class(self.next_button, "suggested-action")
        self.next_button.connect("clicked", self.on_next)
        footer.append(self.counter_label)
        footer.append(self.back_button)
        footer.append(self.next_button)

        for widget in (header, self.text_label, footer):
            text_box.append(widget)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=WIDTH)
        box.append(self.art)
        box.append(text_box)
        self.popover.set_child(box)

    # Stops: which widgets each one points at #

    def _search_field(self):
        return [self.window.search_entry]

    def _transfers_selector(self):

        button, _count_label = self.chrome.sub_buttons[self.window.current_page_id][self.window.current_page_id]
        return [button.get_parent()]

    def _collection_selector(self):
        return [self.window.sd_users.own_profile.collection_page.kind_box]

    def _folders_box(self):
        """The panel from "Add" to the last folder in sight, not the empty space under it."""

        scroll = self.window.myshares.folder_scroll
        widgets = []

        for widget in self.window.myshares.tree_card:
            if widget is scroll:
                break

            widgets.append(widget)

        for row in self.window.myshares.folder_list:
            success, bounds = row.compute_bounds(scroll)

            if success and 0 <= bounds.get_y() <= scroll.get_height() - bounds.get_height():
                widgets.append(row)

        return widgets

    def _social_selector(self):
        return [self.chrome.chat_sidebar.view_selector]

    def _top_right(self):
        return [widget for widget in (self.chrome.bell.button, self.chrome.settings_button, self.chrome.me_button)
                if widget is not None]

    def _open_section(self, section):

        self.chrome.visit_section(section)

        if section == "search" and not self.window.search_title.get_mapped():
            # The start of Search, not the results of a search
            self.window.search.on_new_search_tab()

    # Moving #

    def start(self, is_first_time=False):
        """is_first_time: from the welcome. It ends in Search, ready for the first one, instead of where you were."""

        if self.visit is not None:
            return

        self.index = 0
        self.is_first_time = is_first_time
        self.visit = self.chrome.start_visit()
        # The tab of your collection can be hidden in Settings
        groups = [group[0] for group in self.chrome.get_ordered_groups()]
        self.stops = tuple(stop for stop in self.all_stops if stop[0] in (None, *groups))
        self.previous_focus = self.window.widget.get_focus()
        self.key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        set_paused(True)
        self.spotlight.show()
        self.show_stop()
        on_every_frame(self.spotlight.overlay, self._on_frame)

    def _clear_targets(self):
        self.targets = []

    def show_stop(self):

        section, _get_targets, art_id, title, text = self.stops[self.index]

        if section is not None:
            self._open_section(section)

        num_stops = len(self.stops)
        self.counter_label.set_label(_("%(num)s of %(total)s") % {"num": self.index + 1, "total": num_stops})
        self.title_label.set_label(title)
        self.text_label.set_label(QUOTE_START.sub("\\1\u00a0", text))
        self.art.show_drawing(art_id)
        self.back_button.set_visible(self.index > 0)
        self.next_button.set_label(_("Done") if self.index == num_stops - 1 else _("Next"))
        self._light()
        self._point_at(self.targets)
        # The page of a stop can take the focus when it shows (Search puts it in its field)
        idle_add(self._focus_next_button)

    def _light(self):

        section, get_targets = self.stops[self.index][:2]
        tab = [self.chrome.group_buttons[section]] if section is not None else []
        # In a narrow window some parts are hidden: the tab is enough
        self.targets = [widget for widget in get_targets() if widget.get_mapped()] or tab
        # What the text names somewhere else in the section
        others = []

        if section == "search":
            others = [self.window.search.sd_wishes_flyout.button]

        elif section == "myshares":
            lock_button = self.window.myshares.lock_button
            # Off, with nothing chosen or an empty folder, it's too pale to be lit
            others = [lock_button] if lock_button.get_mapped() and lock_button.is_sensitive() else []

        return self.spotlight.light((tab, TAB_PADDING), (self.targets, PADDING), (others, PADDING))

    def _on_frame(self, *_args):
        """A section that has just been shown takes a few frames to have its parts in their place, and the window can
        change its size."""

        if self.visit is None:
            return False

        if self._light():
            self._point_at(self.targets)

        return True

    def _point_at(self, targets):

        # Not the content of a section, which hides under your collection and would take the bubble with it
        parent = self.spotlight.overlay
        self._moving = True

        if self.popover.get_parent() is not parent:
            if self.popover.get_parent() is not None:
                self.popover.unparent()

            self.popover.set_parent(parent)

        left = top = right = bottom = None

        for widget in targets:
            success, bounds = widget.compute_bounds(parent)

            if not success or not bounds.get_width():
                continue

            x, y = bounds.get_x(), bounds.get_y()
            width, height = bounds.get_width(), bounds.get_height()
            left = x if left is None else min(left, x)
            top = y if top is None else min(top, y)
            right = x + width if right is None else max(right, x + width)
            bottom = y + height if bottom is None else max(bottom, y + height)

        if left is None:
            # Not in its place yet: _on_frame() comes back
            self._moving = False
            return

        # The tail touches the edge of the lit hole, not the control inside it
        if right > left:
            left, top, right, bottom = left - PADDING, top - PADDING, right + PADDING, bottom + PADDING

        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y = int(left), int(top)
        rectangle.width, rectangle.height = max(1, int(right - left)), max(1, int(bottom - top))

        scroll = self.window.myshares.folder_scroll

        if self.stops[self.index][0] == "myshares" and scroll.get_mapped():
            # A whole panel: beside it, at the height of its first folders
            scale = get_ui_scale()
            _success, bounds = scroll.compute_bounds(parent)
            rectangle.y = int(min(bounds.get_y() + ROWS_TOP * scale, bottom - PADDING - ROW_MIDDLE * scale))
            rectangle.height = 1
            remove_css_class(self.popover, "sd-on-art")
            self.popover.set_position(Gtk.PositionType.RIGHT)
            self.popover.set_halign(Gtk.Align.FILL)
            self._show_popover(rectangle)
            return

        self.popover.set_position(Gtk.PositionType.BOTTOM)
        add_css_class(self.popover, "sd-on-art")

        # On the right half of the window the bubble grows to the left, so it isn't cut by the window's edge
        # (the account button, the bell, Settings); the tail still points at the middle of what is lit
        middle = (left + right) / 2

        if middle > parent.get_width() * 0.75:
            alignment = Gtk.Align.END
            # Between two icons it would point at neither: at the one in the middle, up to the same edge
            _success, bounds = self.targets[len(self.targets) // 2].compute_bounds(parent)
            middle = bounds.get_x() + bounds.get_width() / 2
            rectangle.x = int(2 * middle - right)
            rectangle.width = max(1, int(2 * (right - middle)))
        else:
            alignment = Gtk.Align.START

        self.popover.set_halign(alignment)
        self._show_popover(rectangle)

    def _show_popover(self, rectangle):

        self.popover.set_pointing_to(rectangle)
        self.popover.popup()
        self.next_button.grab_focus()
        self._moving = False

    def _focus_next_button(self):

        if self.has_keys():
            self.next_button.grab_focus()

        return False

    def _move_focus(self, step):
        """Round the buttons of the bubble: GTK went on from the last one to the program behind it"""

        buttons = [button for button in (self.close_button, self.back_button, self.next_button)
                   if button.get_visible()]
        focus_widget = self.window.widget.get_focus()
        index = buttons.index(focus_widget) + step if focus_widget in buttons else -1
        buttons[index % len(buttons)].grab_focus()
        show_focus(self.window.widget)

    def _stop_keys(self):
        self.key_controller.set_propagation_phase(Gtk.PropagationPhase.NONE)

    def finish(self, is_done=False):

        if self.visit is None:
            return

        visit, self.visit = self.visit, None
        self._stop_keys()
        self._clear_targets()
        self.spotlight.hide()
        self._moving = True
        self.popover.popdown()
        self.popover.unparent()  # Its parent goes away with the dim
        self._moving = False
        set_paused(False)

        if is_done and self.is_first_time:
            self._open_section("search")
            self.window.search_entry.grab_focus()
            return

        self.chrome.end_visit(visit)
        previous_focus, self.previous_focus = self.previous_focus, None

        if previous_focus is not None and previous_focus.get_mapped():
            previous_focus.grab_focus()
        else:
            # The next Tab starts at the top of the window, not at the last thing the tour pointed at
            self.window.widget.set_focus(None)

    # Events #

    def has_keys(self):
        return self.key_controller.get_propagation_phase() != Gtk.PropagationPhase.NONE

    def on_key_pressed(self, _controller, keyval, _keycode, state):
        """Return and → go on, ← goes back, Escape skips the tour, and Tab moves between its buttons. Nothing else
        reaches the program under it: Ctrl+2 would change the section and leave the bubble pointing at another."""

        if keyval == Gdk.KEY_Escape:
            self.finish()

        elif keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            focus_widget = self.window.widget.get_focus()

            if isinstance(focus_widget, Gtk.Button) and focus_widget.is_ancestor(self.popover):
                return False

            self.on_next()

        elif keyval == Gdk.KEY_Right:
            self.on_next()

        elif keyval == Gdk.KEY_Left:
            self.on_back()

        elif keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            is_backward = keyval == Gdk.KEY_ISO_Left_Tab or state & Gdk.ModifierType.SHIFT_MASK
            self._move_focus(-1 if is_backward else 1)

        elif keyval == Gdk.KEY_F4 and state & Gdk.ModifierType.ALT_MASK:
            return False

        return True

    def on_next(self, *_args):

        if self.index >= len(self.stops) - 1:
            self.finish(is_done=True)
            return

        self.index += 1
        self.show_stop()

    def on_back(self, *_args):

        if self.index > 0:
            self.index -= 1
            self.show_stop()

    def on_skip(self, *_args):
        self.finish()

    def on_closed(self, *_args):

        # Escape closes the bubble: that's skipping the tour
        if not self._moving:
            self.finish()
