# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, reads the menu of the tray icon in each status, chooses from it, and opens Settings with the window
hidden in the tray. Writes what it saw as JSON. Run by test_sd_tray.py."""

import json
import os
import sys


def main():

    output_path = sys.argv[1]
    sys.argv = ["digsikah"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        window = self

        def check():
            try:
                check_menu()
                check_settings()
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        def check_menu():
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.trayicon import BaseImplementation  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

            chosen = []

            def set_away_mode(is_away, save_state=False):
                chosen.append([is_away, save_state])
                core.users.login_status = UserStatus.AWAY if is_away else UserStatus.ONLINE

            type(core.users).set_away_mode = lambda _self, *args, **kwargs: set_away_mode(*args, **kwargs)
            tray = BaseImplementation(window.application)

            def read():
                tray.update()
                return [("✓ " if item.get("toggled") else "") + item.get("text", "-")
                        for item in tray.menu_items.values() if item["visible"]]

            results["offline"] = read()
            core.users.login_status = UserStatus.ONLINE
            results["online"] = read()
            tray.online_item["callback"]()
            results["same_status"] = list(chosen)
            tray.away_item["callback"]()
            results["away"] = read()
            tray.online_item["callback"]()
            results["back_online"] = read()
            results["chosen"] = chosen
            core.users.login_status = UserStatus.OFFLINE

        def check_settings():
            window.hide()
            results["hidden"] = not window.is_visible()
            window.application.on_preferences()
            results["settings"] = [window.is_visible(), window.sd_chrome.content_stack.get_visible_child_name()]

        GLib.timeout_add(1500, check)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
