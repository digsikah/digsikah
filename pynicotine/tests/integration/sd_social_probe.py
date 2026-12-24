# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and goes through the views of Social (Users, Discover, Rooms), writing, as JSON,
what each one shows. Run by test_sd_social.py; also useful by hand: python3 sd_social_probe.py out.json [args]."""

import json
import os
import sys


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.events import events  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.slskmessages import MessageUser  # pylint: disable=import-outside-toplevel

    minimum = [0, 0]
    results = {"minimum": minimum}
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel

        window = self
        sidebar = window.sd_chrome.chat_sidebar

        def choose(view_id):
            sidebar.view_buttons[view_id].emit("clicked")

        def search(text):
            sidebar.search_entry.set_text(text)

        def get_field_place():
            """The list that has the field on top, and what the field says; None when it isn't on screen"""

            entry = sidebar.search_entry
            cards = {"users": sidebar.users_card, "rooms": sidebar.rooms_card,
                     "banned": window.sd_users.banned_page.list_card}

            for name, card in cards.items():
                if entry.get_mapped() and entry.is_ancestor(card.widget):
                    return [name, entry.get_text()]

            return None

        def get_row_menu(row_list, is_row):
            """Whether the menu key opens the menu of the row with the focus, and the buttons in that row"""

            row = row_list.get_first_child()

            while not is_row(row):
                row = row.get_next_sibling()

            row.grab_focus()
            controller = row if hasattr(row, "shortcut_controller") else row_list
            controller.shortcut_controller.get_item(1).get_action().activate(Gtk.ShortcutActionFlags(0), row, None)
            children, num_buttons, has_menu = [row], 0, False

            while children:
                for child in children.pop():
                    is_menu = isinstance(child, Gtk.Popover)
                    has_menu = has_menu or is_menu
                    num_buttons += isinstance(child, Gtk.Button)

                    if is_menu:
                        child.popdown()
                    else:
                        children.append(child)

            return [has_menu, num_buttons]

        def receive_message():
            config.sections["souldigger"]["separate_strangers"] = False
            events.emit("message-user", MessageUser(
                username="other", message="hi", message_id=1, timestamp=1, is_new_message=True), queued_message=True)

        def get_columns(page, list_card):
            """Whether the list of the page, the chosen person and ← show"""
            return [list_card.get_mapped(), page.person_column.get_mapped(), sidebar.narrow.back_button.get_mapped()]

        def show_three_columns():
            window.widget.set_default_size(round(1800 * get_ui_scale()), 720)
            choose("discover")
            window.sd_users.discover_page.record_songs.widget.set_visible(True)
            # As with someone's records in it
            window.sd_users.discover_page.person_main.set_size_request(440, -1)

        def make_narrower_elsewhere():
            window.change_main_page(window.search_page)
            window.widget.set_default_size(round(1024 * get_ui_scale()), 720)

        # (name, what to do); what it leaves on screen is written after a moment
        steps = [
            ("start", lambda: (core.privatechat.show_user("someone"),
                               window.change_main_page(window.private_page))),
            ("row-menu", lambda: None),
            ("discover", lambda: choose("discover")),
            ("discover-again", lambda: choose("discover")),
            # Choosing someone, and ← to go back to the list
            ("discover-person", lambda: window.sd_users.discover_page.on_person_activated()),
            ("discover-list", lambda: sidebar.narrow.back_button.emit("clicked")),
            ("rooms", lambda: choose("rooms")),
            ("rooms-search", lambda: search("jazz")),
            ("back-to-chat", lambda: choose("users")),
            ("person", lambda: window.userbrowse.sd_open_person("other")),
            ("card-at-full-width", lambda: window.userbrowse.sd_open_person("other", is_full=True)),
            # The chat is hidden: a message is new until you go back to it
            ("message-while-hidden", receive_message),
            ("chat-again", lambda: window.privatechat.pages["other"].sd_person_pane.on_leave_full()),
            ("rooms-from-person", lambda: choose("rooms")),
            ("back-to-person", lambda: choose("users")),
            ("banned", window.sd_users.on_show_banned),
            ("banned-person", sidebar.narrow.show_detail),
            ("banned-list", lambda: sidebar.narrow.back_button.emit("clicked")),
            ("back-from-banned", lambda: choose("users")),
            # Discover with its three columns, then the window made narrower in another section
            ("three-columns", show_three_columns),
            ("narrower-elsewhere", make_narrower_elsewhere),
            ("discover-in-a-narrower-window", lambda: (window.change_main_page(window.private_page),
                                                       choose("discover")))
        ]

        def record(name):
            current = sidebar.get_current_key()
            results[name] = [
                [view_id for view_id, button in sidebar.view_buttons.items() if button.get_active()],
                sidebar.widget.get_mapped(), sidebar.narrow.back_button.get_mapped(),
                list(current) if current is not None else None, get_field_place()]

            if name == "row-menu":
                results[name] = get_row_menu(sidebar.private_list, lambda row: row.sd_key == ("user", "someone"))

            if name in {"discover-person", "discover-list"}:
                page = window.sd_users.discover_page
                results[name] = get_columns(page, page.people_card)

            if name in {"banned-person", "banned-list"}:
                page = window.sd_users.banned_page
                results[name] = get_columns(page, page.list_card.widget)

            if name in {"three-columns", "narrower-elsewhere", "discover-in-a-narrower-window"}:
                # Whether the songs show, and whether the window is as narrow as it was made
                results[name] = [window.sd_users.discover_page.beside_holder.get_visible(),
                                 window.widget.get_width() <= round(1024 * get_ui_scale())]
                GLib.timeout_add(50, step)
                return False

            # The smallest window that holds every step
            for index, orientation in enumerate((Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL)):
                minimum[index] = max(minimum[index], window.widget.measure(orientation, -1)[0])

            if name in {"card-at-full-width", "message-while-hidden", "chat-again"}:
                results[name] = [window.privatechat.pages["other"].sd_is_person_full,
                                 len(window.privatechat.unread_pages)]

            GLib.timeout_add(50, step)
            return False

        def step():

            if not steps:
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)

                os._exit(0)  # pylint: disable=protected-access

            name, action = steps.pop(0)
            action()
            GLib.timeout_add(500, record, name)
            return False

        GLib.timeout_add(2500, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
