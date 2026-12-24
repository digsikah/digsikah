# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and does what once made it close: adds an album to Albums I recommend as the folder chooser gives
it, writes a long profile, bans someone from History, and gets someone's list in the background while only their
profile is open. Writes, as JSON, the errors and the heights. Run by test_sd_profile.py."""

import json
import os
import sys
import traceback


def main():

    output_path = sys.argv[1]
    shared_path = sys.argv[2]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    class Entry:
        def __init__(self, value):
            self.value = value

        def get_entry_value(self):
            return self.value

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFileListResponse  # pylint: disable=import-outside-toplevel

        users = self.sd_users

        def on_error(exc_type, exc_value, exc_traceback):
            results["errors"].append("".join(traceback.format_exception(exc_type, exc_value, exc_traceback)))

        def run():
            sys.excepthook = on_error

            try:
                album_path = os.path.join(shared_path, "Artista", "Ñandú & «L'Àlbum» 🎵")
                config.sections["transfers"]["shared"] = [("Música", shared_path)]
                users.show_own_profile()
                own = users.own_profile

                # The folder chooser gives a list
                own.on_recommended_folder_selected([album_path], None)
                results["recommended"] = list(config.sections["souldigger"]["profile_recommended"])

                # A long profile: the left card is as tall as it needs
                own.on_about_saved(Entry(" ".join(["Paraula"] * 600)))
                own.on_rules_saved(Entry("\n".join(f"Regla {number}" for number in range(15))))
                column = own.profile_box.get_first_child()
                results["column_height"] = column.measure(Gtk.Orientation.VERTICAL, column.get_width())[0]
                results["box_height"] = own.profile_box.measure(
                    Gtk.Orientation.VERTICAL, max(own.profile_box.get_width(), 1000))[0]

                # Banned from History: the name goes red and back on the row that is there
                database = core.souldigger.db
                database.add_transfer("up", "leecher", "Music\\Album\\01.flac", "denied", reason="no_share")
                own.show("history")

                def marked():
                    return [label.sd_username for label in own._ban_signs if label.has_css_class("sd-red")]

                marks = []
                results["ban_marks"] = marks

                while not any(label.sd_username for label in own._ban_signs) and GLib.MainContext.default().iteration():
                    pass

                marks.append(marked())
                core.network_filter.ban_user("leecher")
                marks.append(marked())
                core.network_filter.unban_user("leecher")
                marks.append(marked())
                own.show("profile")

                # Four tiles in a row need more than half a screen: in two rows of two, the page fits in it
                results["wide_columns"] = own.dash_grids[0].sd_columns
                own._on_profile_squeezed(True)  # pylint: disable=protected-access
                results["squeezed_columns"] = [grid.sd_columns for grid in own.dash_grids]
                results["squeezed_width"] = own.widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
                own._on_profile_squeezed(False)  # pylint: disable=protected-access

                # Their profile open, their list asked for in the background (Discover...)
                users.show_user("someone")
                msg = SharedFileListResponse()
                msg.username = "someone"
                msg.public_folders = [("Music\\Album", [])]
                msg.private_folders = []
                msg.permission_level = None
                msg.sd_from_disk = False
                msg.sd_saved_time = None
                results["browsed"] = "someone" in core.userbrowse.users
                events.emit("shared-file-list-response", msg)

            except Exception:  # pylint: disable=broad-except
                results["errors"].append(traceback.format_exc())

            GLib.timeout_add(500, finish)
            return False

        def finish():
            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)
            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, run)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
