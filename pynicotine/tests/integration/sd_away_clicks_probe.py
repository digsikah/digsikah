# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah on Windows and clicks the "Away" switch with the real pointer, several times in a row, in the menus
of the status bar, the avatar and the tray. Then Esc, and "Show your profile" in the menu of the avatar. Writes what it
saw as JSON. Run by test_sd_away_clicks.py."""

import json
import os
import sys

NUM_CLICKS = 6


def main():

    output_path = sys.argv[1]
    sys.argv = ["digsikah"] + sys.argv[2:]

    from ctypes import byref, windll, wintypes  # pylint: disable=import-outside-toplevel
    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    user32 = windll.user32
    original_init = mainwindow.MainWindow.__init__

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        steps = run_steps(self)

        def run_next():
            try:
                GLib.timeout_add(next(steps), run_next)
                return False
            except StopIteration:
                pass
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(3000, run_next)

    def run_steps(window):
        """Each yield waits that many milliseconds."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

        chrome = window.sd_chrome
        application = window.application
        core.users.login_status = UserStatus.ONLINE
        core.users.login_username = "awaytest"
        window.update_user_status()
        chrome.update_me_button()
        user32.SetForegroundWindow(wintypes.HWND(window.widget.get_surface().get_handle()))
        yield 500

        for name in ("status bar", "avatar", "tray"):
            if name == "status bar":
                chrome.show_status_menu(window.user_status_button)
                menu, item = chrome.status_popover, chrome.status_away_item
            elif name == "avatar":
                chrome.me_button.popup()
                menu, item = chrome.me_button.get_popover(), chrome.me_away_item
            else:
                application.show_tray_menu((500, 500))
                menu, item = application.sd_tray_menu.window, application.sd_tray_menu.away_item

            yield 800

            rect = wintypes.RECT()
            user32.GetWindowRect(wintypes.HWND(menu.get_surface().get_handle()), byref(rect))
            _success, bounds = item.compute_bounds(menu)
            offset_x, offset_y = menu.get_surface_transform()
            user32.SetCursorPos(int(rect.left + offset_x + bounds.get_x() + bounds.get_width() - 30),
                                int(rect.top + offset_y + bounds.get_y() + bounds.get_height() / 2))
            yield 300

            seen = results[name] = []

            for _index in range(NUM_CLICKS):
                user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
                yield 20
                user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
                yield 200
                status = "away" if core.users.login_status == UserStatus.AWAY else "online"
                seen.append(status if menu.get_visible() else "closed")

            user32.keybd_event(0x1B, 0, 0, 0)  # Esc
            user32.keybd_event(0x1B, 0, 0x0002, 0)
            yield 600
            seen.append("closed" if not menu.get_visible() else "still open")
            menu.set_visible(False)
            yield 300

        # The account card on top of the menu of your picture opens your profile
        results["profile"] = seen = []

        for _index in range(3):
            window.change_main_page(window.downloads_page)
            yield 500
            chrome.me_button.popup()
            yield 800
            menu, item = chrome.me_button.get_popover(), chrome.me_header
            user32.GetWindowRect(wintypes.HWND(menu.get_surface().get_handle()), byref(rect))
            _success, bounds = item.compute_bounds(menu)
            offset_x, offset_y = menu.get_surface_transform()
            user32.SetCursorPos(int(rect.left + offset_x + bounds.get_x() + bounds.get_width() / 2),
                                int(rect.top + offset_y + bounds.get_y() + bounds.get_height() / 2))
            yield 300
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            yield 60
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            yield 1000
            seen.append([window.sd_users.own_profile.widget.get_mapped(), menu.get_visible()])

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
