# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The guided tour of 9 stops.

A small bubble per area of the screen, with Skip the Tour, Back and Next. The rest of the window is dimmed and the
area it talks about stays lit (sdspotlight); the bubble points at it with its tail, like WinUI's TeachingTip."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets import sdspace
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import show_focus
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdspotlight import PADDING
from pynicotine.gtkgui.widgets.sdspotlight import Spotlight
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class

BUBBLE_MARGIN = 28     # px at each side of what is inside the bubble


class GuidedTour:

    def __init__(self, window, chrome):

        self.window = window
        self.chrome = chrome
        self.index = 0
        self.targets = []
        self.previous_focus = None
        self._moving = False

        # Discover and the profiles in Users, back and forward, the account menu, the add-on for fake FLACs, the status
        # bar
        self.stops = (
            (self._main_tabs, None, _("The main tabs"),
             _("Here are the sections of the program. Each tab remembers where you left off. To go back to where "
               "you were, press Alt+← or the back button of your mouse.")),
            (self._search_tab, "search", _("Search"),
             _("Search for music on the whole network. If several users have the same album, it shows up in a "
               "single row. Double-click a song or an album to download it. What you can't find, save it as a "
               "wish: we keep searching for it, and “Wishes” shows them all.")),
            (self._transfers_tab, "downloads", _("Your Downloads"),
             _("Downloads are grouped by album. If one doesn't start, right-click it: “Why isn't it "
               "downloading?” tells you the reason, and “Find another source” looks for other users who have the "
               "same album.")),
            (self._people_tabs, None, _("Social"),
             _("At the top, Chat and Users. In Chat you have your conversations and the rooms. In Users, the ones you "
               "follow, with what's new in their folders. “Users like you” finds others with your tastes.")),
            (self._myshares_tab, None, _("My shares"),
             _("The most important one: what you share, the locks for your gems and who has access to them. "
               "Access requests arrive here too.")),
            (self._account, None, _("Your profile"),
             _("Your picture and your status. From here you open your profile, which is what others see of you, "
               "and you switch between connected and away.")),
            (self._bell, None, _("Activity"),
             _("Access requests, wishes found and finished albums. Everything stays here for 30 days.")),
            (self._settings, None, _("Settings"),
             _("Everything can be changed. The most technical options are at the end of each section, under "
               "“Advanced options”, so they don't get in your way.")),
            (self._status_bar, None, _("The status bar"),
             _("On the left, your status: click it to change it. Next to it, how many files you share and how "
               "many are locked. On the right, the download and upload speeds. You can take this tour again from "
               "Help (F1)."))
        )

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

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=300)
        add_css_class(box, "sd-tour")

        header = Gtk.Box(spacing=8)
        self.counter_label = Gtk.Label(xalign=0, hexpand=True)
        add_css_class(self.counter_label, "dim-label")
        close_button = self.close_button = Gtk.Button(icon_name="sd-dismiss-symbolic", tooltip_text=_("Skip the tour"))
        add_css_class(close_button, "flat")
        close_button.connect("clicked", self.on_skip)
        header.append(self.counter_label)
        header.append(close_button)

        self.title_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=36)
        add_css_class(self.title_label, "sd-tour-title")
        self.text_label = Gtk.Label(xalign=0, wrap=True, max_width_chars=36, width_chars=36)
        tie_label_words(self.text_label)

        self.dots_box = Gtk.Box(spacing=4, homogeneous=True)
        self.dots = []

        for _stop in self.stops:
            dot = Gtk.Box(hexpand=True)
            add_css_class(dot, "sd-tour-dot")
            self.dots_box.append(dot)
            self.dots.append(dot)

        footer = Gtk.Box(spacing=8)
        skip_button = self.skip_button = Gtk.Button(label=_("Skip the tour"))
        add_css_class(skip_button, "flat")
        skip_button.connect("clicked", self.on_skip)
        self.back_button = Gtk.Button(label=_("Back"))
        self.back_button.connect("clicked", self.on_back)
        self.next_button = Gtk.Button(label=_("Next"))
        add_css_class(self.next_button, "suggested-action")
        self.next_button.connect("clicked", self.on_next)
        footer.append(skip_button)
        footer.append(Gtk.Box(hexpand=True))
        footer.append(self.back_button)
        footer.append(self.next_button)

        for widget in (header, self.title_label, self.text_label, self.dots_box, footer):
            box.append(widget)

        self.popover.set_child(box)

    # Stops: which widgets each one points at #

    def _main_tabs(self):
        return list(self.chrome.group_buttons.values())

    def _search_tab(self):
        return [self.chrome.group_buttons["search"]]

    def _transfers_tab(self):
        return [self.chrome.group_buttons["transfers"]]

    def _people_tabs(self):
        return [self.chrome.group_buttons["social"]]

    def _myshares_tab(self):
        return [self.chrome.group_buttons["myshares"]]

    def _account(self):
        return [self.chrome.me_button] if self.chrome.me_button is not None else []

    def _bell(self):
        return [self.chrome.bell.button]

    def _settings(self):
        return [self.chrome.settings_button]

    def _status_bar(self):
        return [self.chrome.status_bar]

    # Moving #

    def start(self):
        self.index = 0
        self.previous_focus = self.window.widget.get_focus()
        self.key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.spotlight.show()
        self.show_stop()

    def _clear_targets(self):
        self.targets = []

    def show_stop(self):

        get_targets, page_id, title, text = self.stops[self.index]

        if page_id is not None:
            page = getattr(self.window, f"{page_id}_page", None) or self.window.tabs[page_id].page
            self.window.change_main_page(page)

        self._clear_targets()
        self.targets = [widget for widget in get_targets() if widget.get_visible()]
        self.spotlight.light(self.targets)

        num_stops = len(self.stops)
        self.counter_label.set_label(_("Guided tour · %(num)s of %(total)s") % {
            "num": self.index + 1, "total": num_stops})
        self.title_label.set_label(title)
        self.text_label.set_label(text)
        self.back_button.set_visible(self.index > 0)
        self.next_button.set_label(_("Done") if self.index == num_stops - 1 else _("Next"))

        for index, dot in enumerate(self.dots):
            if index <= self.index:
                add_css_class(dot, "sd-tour-dot-done")
            else:
                remove_css_class(dot, "sd-tour-dot-done")

        self._point_at(self.targets)
        # The page of a stop can take the focus when it shows (Search puts it in its field)
        idle_add(self._focus_next_button)

    def _point_at(self, targets):

        parent = self.window.content
        self._moving = True

        if self.popover.get_parent() is not parent:
            if self.popover.get_parent() is not None:
                self.popover.unparent()

            self.popover.set_parent(parent)

        left = top = right = bottom = None

        for widget in targets:
            success, bounds = widget.compute_bounds(parent)

            if not success:
                continue

            x, y = bounds.get_x(), bounds.get_y()
            width, height = bounds.get_width(), bounds.get_height()
            left = x if left is None else min(left, x)
            top = y if top is None else min(top, y)
            right = x + width if right is None else max(right, x + width)
            bottom = y + height if bottom is None else max(bottom, y + height)

        if left is None:
            left, top, right, bottom = 0, 0, parent.get_width(), 0

        # The tail touches the edge of the lit hole, not the control inside it
        if right > left:
            left, top, right, bottom = left - PADDING, top - PADDING, right + PADDING, bottom + PADDING

        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y = int(left), int(top)
        rectangle.width, rectangle.height = max(1, int(right - left)), max(1, int(bottom - top))

        is_bottom = (top > parent.get_height() / 2)
        self.popover.set_position(Gtk.PositionType.TOP if is_bottom else Gtk.PositionType.BOTTOM)

        # On the right half of the window the bubble grows to the left, so it isn't cut by the window's edge
        # (the account button, the bell, Settings); the tail still points at the middle of what is lit
        middle = (left + right) / 2
        # The bubble itself isn't measured until it shows: its content and its margin
        half_bubble = self.popover.get_child().measure(Gtk.Orientation.HORIZONTAL, -1)[1] / 2 + BUBBLE_MARGIN

        if middle > parent.get_width() * 0.75:
            alignment = Gtk.Align.END
        elif middle < half_bubble:
            # Half a screen wide, the tabs are so close to the left edge that the bubble started out of the window
            alignment = Gtk.Align.START
        else:
            alignment = Gtk.Align.FILL

        self.popover.set_halign(alignment)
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

        buttons = [button for button in (self.close_button, self.skip_button, self.back_button, self.next_button)
                   if button.get_visible()]
        focus_widget = self.window.widget.get_focus()
        index = buttons.index(focus_widget) + step if focus_widget in buttons else -1
        buttons[index % len(buttons)].grab_focus()
        show_focus(self.window.widget)

    def _stop_keys(self):
        self.key_controller.set_propagation_phase(Gtk.PropagationPhase.NONE)

    def finish(self):

        self._stop_keys()
        self._clear_targets()
        self.spotlight.hide()
        self._moving = True
        self.popover.popdown()
        self._moving = False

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
            self.finish()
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
            self._stop_keys()
            self._clear_targets()
            self.spotlight.hide()
