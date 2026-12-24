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
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {}
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        window = self
        sidebar = window.sd_chrome.chat_sidebar

        def choose(view_id):
            sidebar.view_buttons[view_id].emit("clicked")

        def search(text):
            sidebar.search_entry.set_text(text)

        # (name, what to do); what it leaves on screen is written after a moment
        steps = [
            ("start", lambda: (core.privatechat.show_user("someone"),
                               window.change_main_page(window.private_page))),
            ("discover", lambda: choose("discover")),
            ("discover-again", lambda: choose("discover")),
            ("discover-search", lambda: search("some")),
            ("discover-search-cleared", lambda: search("")),
            ("rooms", lambda: choose("rooms")),
            ("back-to-chat", lambda: choose("users")),
            ("person", lambda: window.userbrowse.sd_open_person("other")),
            ("rooms-from-person", lambda: choose("rooms")),
            ("back-to-person", lambda: choose("users")),
            ("banned", window.sd_users.on_show_banned),
            ("back-from-banned", lambda: choose("users"))
        ]

        def record(name):
            current = sidebar.get_current_key()
            results[name] = [
                [view_id for view_id, button in sidebar.view_buttons.items() if button.get_active()],
                sidebar.widget.get_mapped(), sidebar.narrow.back_button.get_mapped(),
                list(current) if current is not None else None]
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
