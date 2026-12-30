# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah on Windows, puts a song in the player and closes it. Writes as JSON what the taskbar was given, and
what failed on the way: the program goes on without it and doesn't say so. Run by test_sd_taskbar.py."""

import json
import os
import sys


def main():

    output_path, song_path = sys.argv[1:3]
    sys.argv = ["digsikah"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import sdtaskbar  # pylint: disable=import-outside-toplevel
    from pynicotine.logfacility import log  # pylint: disable=import-outside-toplevel

    results = {"errors": [], "pictures": []}
    original_init = mainwindow.MainWindow.__init__
    original_add_debug = type(log).add_debug

    def add_debug(self, message, *args, **kwargs):

        if "taskbar" in message:
            results["errors"].append(message % args[0] if args else message)

        original_add_debug(self, message, *args, **kwargs)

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

        from ctypes import WinDLL, c_ssize_t, c_void_p, wintypes  # pylint: disable=import-outside-toplevel

        player = window.sd_player
        player.play_file(song_path)
        yield 1500

        taskbar = player.taskbar
        results["with a song"] = [taskbar.is_open, taskbar.has_buttons, taskbar.song[0]]

        # What Windows asks for when the pointer is over the icon
        send_message = WinDLL("user32").SendMessageW
        send_message.argtypes = (c_void_p, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        send_message.restype = c_ssize_t
        original_send = taskbar.send_picture

        def send_picture(width, height):
            original_send(width, height)
            results["pictures"].append([width, height])

        taskbar.send_picture = send_picture
        send_message(window.widget.get_surface().get_handle(), sdtaskbar.WM_DWMSENDICONICTHUMBNAIL, 0, 200 << 16 | 141)
        yield 300

        player.close()
        yield 300
        results["closed"] = taskbar.is_open

    type(log).add_debug = add_debug
    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    sys.exit(run())


if __name__ == "__main__":
    main()
