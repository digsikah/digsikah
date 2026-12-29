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
                check_dot()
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

            # From the taskbar, with the window open: asked twice, there's one question
            type(core.uploads).has_active_uploads = lambda _self: True
            window.application.activate()
            pump()
            window.application.on_quit_request()
            window.application.on_quit_request()
            results["questions"] = len(Window.active_dialogs)
            pump()
            Window.active_dialogs[-1].close()
            pump()
            results["questions_after"] = [len(Window.active_dialogs), window.is_visible()]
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

        def check_dot():
            """The dot of the tray icon, and what Social says at that moment: (dot, conversations with a badge, rooms
            with a dot)."""

            import time  # pylint: disable=import-outside-toplevel
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.trayicon import BaseImplementation  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import MentionType  # pylint: disable=import-outside-toplevel

            tray = BaseImplementation(window.application)
            icon_names = []
            tray._set_icon_name = icon_names.append  # pylint: disable=protected-access
            chats, rooms = window.privatechat, window.chatrooms
            active = [True]
            window.is_active = lambda: active[0]
            results["dot"] = {}

            def note(name):
                # Opening a conversation takes its badge away a moment later
                end_time = time.monotonic() + 0.4

                while time.monotonic() < end_time:
                    GLib.MainContext.default().iteration(False)

                tray.update()
                results["dot"][name] = [icon_names[-1].endswith("-msg"), len(chats.unread_pages),
                                        sum(1 for is_mention in rooms.unread_pages.values() if is_mention)]

            def set_active(is_active):
                active[0] = is_active
                window.on_window_active_changed()

            def write_in_room(page_name, mention_type, room_name=None):
                rooms.pages[page_name]._show_notification(  # pylint: disable=protected-access
                    room_name or page_name, "ann", "hello", mention_type, None)

            def write_in_private(username):
                chats.pages[username]._show_notification(  # pylint: disable=protected-access
                    "hello", MentionType.NONE, None)

            feed_name = core.chatrooms.GLOBAL_ROOM_NAME

            for room_name in ("indie", "jazz", feed_name):
                core.chatrooms.show_room(room_name, switch_page=False)

            for username in ("ann", "bob"):
                chats.show_user(username, switch_page=False)

            window.change_main_page(window.search_page)
            note("nothing")
            write_in_room("jazz", MentionType.NONE)
            note("ordinary message in a room")
            write_in_room("jazz", MentionType.SELF)
            note("mention in a room")
            rooms.show_room("jazz")
            note("room opened")
            write_in_room("indie", MentionType.SELF)
            rooms.remove_room("indie")
            note("room closed without reading it")
            write_in_room(feed_name, MentionType.SELF, "elsewhere")
            note("mention in the feed of all rooms")
            rooms.show_room(feed_name)
            note("feed opened")

            write_in_private("ann")
            note("private message")
            chats.show_user("ann")
            note("conversation opened")
            write_in_private("ann")
            note("message in the open conversation")
            write_in_private("bob")
            chats.remove_user("bob")
            note("conversation closed without reading it")

            set_active(False)
            write_in_private("ann")
            note("message with the window in the tray")
            set_active(True)
            note("window back")

            chats.show_user("bob", switch_page=False)
            set_active(False)
            write_in_private("ann")
            chats.show_user("bob")
            set_active(True)
            note("window back in another conversation")
            chats.show_user("ann")
            note("the one with the message opened")

        GLib.timeout_add(1500, check)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
