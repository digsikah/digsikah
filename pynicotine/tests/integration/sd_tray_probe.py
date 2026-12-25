# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, reads the menu of the tray icon in each status, chooses from it, and opens Settings with the window
hidden in the tray. Then the same with the menu that Digsikah draws itself on Windows, with its keys. Writes what it saw
as JSON. Run by test_sd_tray.py."""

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
                check_quitting()
                check_own_menu()
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        def check_menu():
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.trayicon import BaseImplementation  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

            tray = BaseImplementation(window.application)

            def read():
                tray.update()
                return [("✓ " if item.get("toggled") else "") + item.get("text", "-")
                        for item in tray.menu_items.values() if item["visible"]]

            results["offline"] = read()
            core.users.login_status = UserStatus.ONLINE
            results["online"] = read()
            core.users.login_status = UserStatus.AWAY
            results["away"] = read()
            core.users.login_status = UserStatus.OFFLINE

        def check_settings():
            window.hide()
            results["hidden"] = not window.is_visible()
            window.application.on_preferences()
            results["settings"] = [window.is_visible(), window.sd_chrome.content_stack.get_visible_child_name()]

        def check_quitting():
            """Quit from the tray menu, with the window hidden: what happened, and whether the window ended visible."""

            from pynicotine.config import config  # pylint: disable=import-outside-toplevel
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.window import Window  # pylint: disable=import-outside-toplevel

            done = []
            quit_core, has_active_uploads = type(core).quit, type(core.uploads).has_active_uploads
            request_shutdown = type(core.uploads).request_shutdown
            type(core).quit = lambda _self: done.append("quit")
            type(core.uploads).request_shutdown = lambda _self: done.append("wait")

            def pump():
                for _index in range(100):
                    GLib.MainContext.default().iteration(False)

            def quit_from_tray(has_uploads, exit_dialog=1, answer=None, wait=False):
                type(core.uploads).has_active_uploads = lambda _self: has_uploads
                config.sections["ui"]["exitdialog"] = exit_dialog
                window.hide()
                done.clear()
                window.application.on_quit_request()
                asked = bool(Window.active_dialogs)

                if asked:
                    dialog = Window.active_dialogs[-1]
                    dialog.toggle.set_active(wait)
                    done.append("asked over the window" if window.is_visible() else "asked over nothing")
                    pump()

                    if answer == "Esc":
                        dialog.close()
                    else:
                        dialog._on_button_pressed(None, answer)  # pylint: disable=protected-access

                    pump()

                return [*done, window.is_visible()]

            results["quitting"] = {
                "nobody": quit_from_tray(False), "anyway": quit_from_tray(True, exit_dialog=0),
                "cancel": quit_from_tray(True, answer="cancel"),
                "escape": quit_from_tray(True, answer="Esc"), "quit": quit_from_tray(True, answer="quit")[:2],
                "wait": quit_from_tray(True, answer="quit", wait=True),
                "stay": quit_from_tray(True, answer="run_background")
            }
            type(core).quit, type(core.uploads).has_active_uploads = quit_core, has_active_uploads
            type(core.uploads).request_shutdown = request_shutdown
            window.application.activate()

        def check_own_menu():
            from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
            from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

            application = window.application
            done = []

            for name in ("on_window_hide_unhide", "on_connect", "on_disconnect", "on_quit_request"):
                setattr(application, name, lambda *_args, name=name: done.append(name))

            def read():
                window.sd_chrome.update_me_button()
                application.show_tray_menu(None)
                texts = []

                for row in application.sd_tray_menu.menu:
                    if not isinstance(row, Gtk.Button):
                        texts.append("-")
                        continue

                    _icon, label, *rest = row.get_child()
                    has_check = any(isinstance(widget, Gtk.Switch) and widget.get_active() for widget in rest)
                    texts.append(("✓ " if has_check else "") + label.get_label())

                return texts

            def choose(index):
                """Which row was clicked, and whether the menu closed."""

                read()
                menu = application.sd_tray_menu
                rows = [row for row in menu.menu if isinstance(row, Gtk.Button)]
                done.clear()
                rows[index].emit("clicked")
                return [*done, menu.window.get_visible()]

            core.users.login_status = UserStatus.OFFLINE
            results["own_offline"] = read()
            results["own_offline_chosen"] = [choose(index) for index in range(3)]
            core.users.login_status = UserStatus.AWAY
            results["own_away"] = read()
            core.users.login_status = UserStatus.ONLINE
            results["own_online"] = read()
            results["own_online_chosen"] = [choose(index) for index in (0, 2, 3)]

            read()
            window.sd_chrome.show_status_menu(window.user_status_button)
            results["away_switch"] = []

            for _index in range(2):
                application.sd_tray_menu.away_item.emit("clicked")
                results["away_switch"].append([
                    "away" if core.users.login_status == UserStatus.AWAY else "online",
                    application.sd_tray_menu.window.get_visible(),
                    [item.sd_switch.get_active() for item in window.sd_chrome.away_items]])

            read()
            menu = application.sd_tray_menu
            rows = [row for row in menu.menu if isinstance(row, Gtk.Button)]
            focused = []

            for keyval in (Gdk.KEY_Down, Gdk.KEY_Down, Gdk.KEY_End, Gdk.KEY_Down, Gdk.KEY_Up, Gdk.KEY_Home):
                menu.on_key_pressed(None, keyval, 0, 0)
                focused.append(rows.index(menu.window.get_focus()))

            results["own_keys"] = focused
            menu.on_escape()
            results["own_escape"] = menu.window.get_visible()
            core.users.login_status = UserStatus.OFFLINE

        GLib.timeout_add(1500, check)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
