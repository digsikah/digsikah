# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Command palette, like the CommandPalette of Windows Terminal and PowerToys Run: Ctrl+Shift+P opens a box at the
top of the window; you type part of what you want to do ("away", "pause", "downloads folder") and press Enter. It
only does what a button elsewhere already does; with no match, it offers to look for the words in Settings."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import is_collection_shown
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.sdfind import get_words
from pynicotine.sdfind import has_words
from pynicotine.slskmessages import UserStatus

MAX_HEIGHT = 384  # 12 rows; the rest, scrolling
WIDTH = 560


class CommandPalette:

    def __init__(self, window):

        self.window = window
        self.commands = []
        self.previous_focus = None

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, width_request=WIDTH)
        add_css_class(content, "sd-palette")

        self.entry = Gtk.SearchEntry(placeholder_text=_("Type a command"), hexpand=True)
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], [_("Command palette")])
        self.entry.connect("search-changed", self.on_search_changed)
        self.entry.connect("activate", self.on_entry_activate)
        self.entry.connect("stop-search", self.on_escape)

        key_controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self.on_key_pressed)
        self.entry.add_controller(key_controller)

        self.list_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        add_css_class(self.list_box, "sd-palette-list")
        self.list_box.connect("row-activated", self.on_row_activated)

        content.append(self.entry)
        self.scrolled = Gtk.ScrolledWindow(child=self.list_box, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           propagate_natural_height=True, max_content_height=MAX_HEIGHT)
        content.append(self.scrolled)

        # Under the tabs, in the middle of the window. Its parent is chosen each time (_place)
        self.popover = Gtk.Popover(child=content, has_arrow=False, position=Gtk.PositionType.BOTTOM)
        add_css_class(self.popover, "sd-palette-popover")

    def destroy(self):
        if self.popover.get_parent() is not None:
            self.popover.unparent()

    # Commands #

    def _get_commands(self):
        """(title, icon, shortcut, extra words to find it, callback), in the order they are shown."""

        chrome = self.window.sd_chrome
        application = self.window.application
        commands = []

        for index, (group_id, label, icon_name, _page_ids, _sub_labels) in enumerate(chrome.get_ordered_groups()):
            # Ctrl+1…6, in the order of the tabs, as Help says
            commands.append((_("Go to %s") % label, icon_name, f"Ctrl+{index + 1}" if index < 9 else None,
                             _("Albums") if group_id == "collection" else "",
                             lambda group_id=group_id: self._go_to_group(group_id)))

        login_status = core.users.login_status

        if login_status == UserStatus.OFFLINE:
            commands.append((_("Connect"), "sd-fl-plug-connected-symbolic", "Ctrl+Shift+C", "",
                             lambda: application.lookup_action("connect").activate()))
        else:
            away = (login_status == UserStatus.AWAY)
            # The person with a ✓ is someone you follow
            away_icon = "sd-fl-person-arrow-back-symbolic" if away else "sd-fl-person-clock-symbolic"
            commands.append((_("Back online") if away else _("Away"), away_icon, "Ctrl+Shift+A", "",
                             application.on_away))
            commands.append((_("Disconnect"), "sd-fl-plug-disconnected-symbolic", "Ctrl+Shift+D", "",
                             lambda: application.lookup_action("disconnect").activate()))

        commands += [
            (_("Pause downloads"), "sd-pause-symbolic", None, _("Downloads"), self._pause_downloads),
        ]

        from pynicotine.gtkgui.sdstatus import has_paused_downloads  # pylint: disable=import-outside-toplevel

        if has_paused_downloads():
            # What you pause here, you can resume here
            commands.append((_("Resume downloads"), "sd-resume-symbolic", None, _("Downloads"),
                             self._resume_downloads))

        commands += [
            (_("Open the downloads folder"), "sd-folder-open-symbolic", None, "", chrome.on_open_downloads_folder),
            (_("Go to %s") % _("Wishes"), "sd-star-symbolic", "Ctrl+Shift+W", "", self.window.search.show_wishes),
            # Your own pages, the same as the avatar's menu
            (_("Go to your profile"), "sd-person-symbolic", None, "",
             lambda: chrome.on_show_own_page(None, None, "profile")),
            # Among the sections, unless its tab is hidden
            *([] if is_collection_shown() else [
                (_("Go to %s") % _("Your collection"), "sd-fl-music-note-2-symbolic", None, _("Albums"),
                 lambda: chrome.on_show_own_page(None, None, "collection"))]),
            (_("Go to %s") % _("History"), "sd-history-symbolic", None, _("Downloads") + " " + _("Uploads"),
             lambda: chrome.on_show_own_page(None, None, "history")),
            (_("Go to %s") % _("Statistics"), "sd-fl-data-histogram-symbolic", None,
             _("Downloads") + " " + _("Uploads"),
             lambda: chrome.on_show_own_page(None, None, "stats")),
            (_("Go to %s") % _("Activity"), "sd-activity-symbolic", None, _("Notifications"), chrome.bell.show_page),
            (_("Rescan shares"), "sd-fl-folder-sync-symbolic", "Ctrl+Shift+R", _("My shares"),
             lambda: application.lookup_action("rescan-shares").activate()),
            # "Light mode" or "Dark mode", as the button at the top says
            (chrome.theme_button.get_tooltip_text() or _("Dark mode"), chrome.theme_button.get_icon_name(), None,
             "", chrome.on_toggle_theme),
            (_("Settings"), "sd-settings-symbolic", "Ctrl+,", "", application.on_preferences),
            (_("Help and shortcuts"), "sd-fl-book-question-mark-symbolic", "F1", "",
             lambda: application.lookup_action("keyboard-shortcuts").activate()),
            (_("See what's new"), "sd-fl-news-symbolic", None, "", self._show_whats_new),
            (_("About Digsikah"), "sd-info-symbolic", None, "", application.on_about)
        ]
        return commands

    def _go_to_group(self, group_id):

        chrome = self.window.sd_chrome
        chrome.hide_settings()
        button = chrome.group_buttons[group_id]

        if button.get_active():
            chrome.on_group_toggled(button, group_id)
        else:
            button.set_active(True)

    @staticmethod
    def _pause_downloads():
        from pynicotine.gtkgui.sdstatus import pause_downloads  # pylint: disable=import-outside-toplevel
        pause_downloads()

    @staticmethod
    def _resume_downloads():
        from pynicotine.gtkgui.sdstatus import resume_downloads  # pylint: disable=import-outside-toplevel
        resume_downloads()

    def _show_whats_new(self):
        from pynicotine.gtkgui.sdnews import WhatsNewDialog  # pylint: disable=import-outside-toplevel
        WhatsNewDialog(self.window.application).present()

    def _search_settings(self, text):

        application = self.window.application
        application.on_preferences()

        if application.sd_settings is not None:
            application.sd_settings.search_entry.set_text(text)
            application.sd_settings.search_entry.grab_focus()

    # Showing #

    def _place(self):
        """Settings, Help and your own pages cover the tabs. A popover of something that isn't on the screen opens, but
        in Windows it isn't painted: there it belongs to the box of those pages, at the same place."""

        chrome = self.window.sd_chrome
        parent = chrome.tab_row if chrome.tab_row.get_mapped() else chrome.overlay_box

        if self.popover.get_parent() is not parent:
            if self.popover.get_parent() is not None:
                self.popover.unparent()

            self.popover.set_parent(parent)

        rectangle = Gdk.Rectangle()
        rectangle.x = parent.get_width() // 2
        rectangle.y = chrome.tab_row.get_height()
        rectangle.width = rectangle.height = 1
        self.popover.set_pointing_to(rectangle)

    def present(self):

        self.previous_focus = self.window.widget.get_focus()
        self.commands = self._get_commands()
        self.entry.set_text("")
        self._fill("")

        self._place()
        self.popover.popup()
        self.entry.grab_focus()

    def on_escape(self, *_args):
        """Nothing chosen: back to where you were writing"""

        self.popover.popdown()

        if self.previous_focus is not None and self.previous_focus.get_mapped():
            self.previous_focus.grab_focus()

        self.previous_focus = None

    def _create_row(self, title, icon_name, shortcut, callback):

        box = Gtk.Box(spacing=12, margin_start=12, margin_end=8)
        box.append(Gtk.Image(icon_name=icon_name))
        box.append(Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=3))  # Pango.EllipsizeMode.END

        if shortcut:
            from pynicotine.gtkgui.sdhelp import _keycaps  # pylint: disable=import-outside-toplevel
            keys = _keycaps(shortcut)
            keys.set_size_request(-1, -1)
            keys.set_halign(Gtk.Align.END)
            box.append(keys)

        row = Gtk.ListBoxRow(child=box)
        add_css_class(row, "sd-palette-row")
        row.update_property([Gtk.AccessibleProperty.LABEL], [title])
        row.sd_callback = callback
        return row

    def _fill(self, text):

        while (row := self.list_box.get_row_at_index(0)) is not None:
            self.list_box.remove(row)

        words = get_words(text)
        for title, icon_name, shortcut, keywords, callback in self.commands:
            if words and not has_words(words, get_words(f"{title} {keywords}")):
                continue

            self.list_box.append(self._create_row(title, icon_name, shortcut, callback))

        if words:
            # Always last: the same words in Settings, where every option can be found
            self.list_box.append(self._create_row(
                _("Search Settings for “%s”") % text.strip(), "sd-search-symbolic", None,
                lambda: self._search_settings(text.strip())))

        self.list_box.select_row(self.list_box.get_row_at_index(0))

    # Events #

    def on_search_changed(self, entry):
        self._fill(entry.get_text())

    def _run(self, row):

        if row is None:
            return

        callback = row.sd_callback
        self.popover.popdown()
        callback()

    def on_entry_activate(self, *_args):
        self._run(self.list_box.get_selected_row())

    def on_row_activated(self, _list_box, row):
        self._run(row)

    def _scroll_to(self, row):
        """Keeps the selected row in sight while going down a long list (the focus stays in the field)."""

        is_valid, bounds = row.compute_bounds(self.list_box)

        if not is_valid:
            return

        adjustment = self.scrolled.get_vadjustment()
        top = bounds.get_y()
        bottom = top + bounds.get_height()

        if top < adjustment.get_value():
            adjustment.set_value(top)

        elif bottom > adjustment.get_value() + adjustment.get_page_size():
            adjustment.set_value(bottom - adjustment.get_page_size())

    def on_key_pressed(self, _controller, keyval, _keycode, _state):

        if keyval not in {Gdk.KEY_Up, Gdk.KEY_Down}:
            return False

        selected_row = self.list_box.get_selected_row()
        index = selected_row.get_index() if selected_row is not None else -1
        index += 1 if keyval == Gdk.KEY_Down else -1
        row = self.list_box.get_row_at_index(index)

        if row is not None:
            self.list_box.select_row(row)
            self._scroll_to(row)

        return True
