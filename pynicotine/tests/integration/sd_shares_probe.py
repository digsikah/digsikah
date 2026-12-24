# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, goes through the views of Shared folders (Folders, Requests, Users) and does everything a group
allows from Users, writing, as JSON, what each step leaves on screen. Run by test_sd_shares.py; also useful by hand:
python3 sd_shares_probe.py out.json music-folder [args]."""

import json
import os
import sys


def main():

    output_path, music_path = sys.argv[1:3]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {}
    original_init = mainwindow.MainWindow.__init__

    class Answer:
        """A dialog closed with this text in its field"""

        def __init__(self, text):
            self.text = text

        def get_entry_value(self):
            return self.text

    def run_steps(window):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        shares = window.myshares
        database = core.souldigger.db
        locked_path = os.path.join(music_path, "Locked")
        window.change_main_page(window.myshares_ui.page)
        shares.refresh()

        def view():
            chosen = [view_id for view_id, button in shares.view_buttons.items() if button.get_active()]
            return [chosen, shares.tree_card.get_visible(), shares.folder_search_entry.get_visible()]

        def group():
            return next(([group["name"], group["members"], len(group["grants"])] for group in shares.access_groups
                         if group["id"] == shares.selected_group_id), None)

        for view_id in ("requests", "people", "people", "files"):
            shares.view_buttons[view_id].emit("clicked")
            results.setdefault("views", []).append(view())

        shares.show_access_view("requests")
        shares.on_folder_search_accelerator()
        results["search"] = view()

        shares.show_access_view("people")
        results["no-groups"] = shares.groups_header.get_visible()

        groups = shares.groups_list
        groups.on_new_group_response(Answer("Friends"))
        group_id = shares.selected_group_id
        results["new"] = [view()[0], shares.is_group_selected, shares.groups_header.get_visible(), group()]

        groups.on_rename_response(Answer("Close friends"), None, group_id)
        groups.on_add_member_response(Answer("someone"), None, group_id)
        database.grant(locked_path, group_id=group_id)
        shares.refresh_access()
        results["filled"] = [group(), "someone" in shares.access_people]

        shares.people_list.select_row(shares.people_list.get_row_at_index(0))
        results["user-chosen"] = [shares.is_group_selected, shares.group_list.get_selected_row() is None]

        shares.show_files_view()
        shares.show_groups(group_id)
        results["group-chosen"] = [view()[0], shares.is_group_selected,
                                   shares.people_list.get_selected_row() is None]

        groups.on_revoke(next(group for group in shares.access_groups if group["id"] == group_id)["grants"][0]["id"])
        groups.on_remove_member(group_id, "someone")
        results["emptied"] = group()

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def finish():
            try:
                run_steps(self)
            except Exception as error:  # pylint: disable=broad-except
                results["error"] = repr(error)

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, finish)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
