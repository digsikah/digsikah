# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, searches for a song that people have inside an album, and clicks "Download" on the rows of their
folders: the list of the folder arrives, it doesn't, or it's too long. Then asks for a locked folder, and closes the
window with each choice of Settings. Writes what ended up in Downloads, the marks and buttons of the rows, the notes
and what closing did, as JSON. Run by test_sd_whole_folder.py."""

import json
import os
import sys
import types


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

        def run_safely(function):
            try:
                function()
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

        def check():
            run_safely(check_downloads)
            run_safely(check_closing)
            os._exit(0)  # pylint: disable=protected-access

        def check_downloads():
            from pynicotine.config import config  # pylint: disable=import-outside-toplevel
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.events import events  # pylint: disable=import-outside-toplevel
            from pynicotine.gtkgui.widgets.sdnote import Note  # pylint: disable=import-outside-toplevel
            from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

            requested = []
            type(core.downloads).request_folder = lambda _self, *args: requested.append(list(args))
            Note.current.show = lambda text, *_args, button_label=None, **_kwargs: results["notes"].append(
                [text, button_label])
            results["notes"] = []

            core.search.do_search("blue song", SearchMode.GLOBAL)
            page = window.search.pages[core.search._token]  # pylint: disable=protected-access
            view = page.tree_view

            def get_file(name):
                return SharedFile(1, name, 30_000_000, None, FileAttributes(length=200))

            def answer(username, is_locked=False):
                files = [get_file(f"Music\\{username} - Record\\03 - Blue Song.flac")]
                page.file_search_response(types.SimpleNamespace(
                    username=username, token=page.token, slot_available=True, upload_speed=500000,
                    num_queued_uploads=0, public_files=[] if is_locked else files,
                    private_files=files if is_locked else [],
                    addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))

            def get_row(username):
                return page.folders[f"{username}Music\\{username} - Record"][0]

            def describe(username):
                row = get_row(username)
                return {
                    "folder": [page.get_row_action(view, row)[1],
                               page._get_state_tag(view, row)[0]],  # pylint: disable=protected-access
                    "file": page._get_state_tag(view, row.children[0])[0]  # pylint: disable=protected-access
                }

            def get_icon_only(username):
                row = get_row(username)
                return [page._get_state_tag(view, item)[2]  # pylint: disable=protected-access
                        for item in (row, row.children[0])]

            def get_num_downloads(username):
                return sum(transfer.username == username for transfer in core.downloads.transfers.values())

            def send_list(username, num_files):
                folder_path = f"Music\\{username} - Record"
                names = ["03 - Blue Song.flac", *(f"{number:02d} - Other.flac" for number in range(4, num_files + 3))]
                events.emit("folder-contents-response", types.SimpleNamespace(
                    username=username, folder_path=folder_path,
                    folders=[(folder_path, [get_file(name) for name in names])]))

            for username in ("anna", "bern", "carla", "one-song"):
                answer(username)

            answer("laia", is_locked=True)
            results["before"] = describe("anna")

            for username in ("anna", "bern", "carla"):
                page.on_row_action(view, get_row(username))

            results["requested"] = list(requested)
            results["at_once"] = get_num_downloads("anna")

            core.downloads._requested_folders["anna"]["Music\\anna - Record"] = (  # pylint: disable=protected-access
                types.SimpleNamespace(request_timer_id=None, legacy_attempt=False))
            send_list("anna", 5)
            results["whole"] = get_num_downloads("anna")
            results["whole_marks"] = describe("anna")
            results["icon_only"] = get_icon_only("anna")

            events.emit("folder-contents-failed", "bern", "Music\\bern - Record", False)
            results["failed"] = get_num_downloads("bern")
            results["failed_marks"] = describe("bern")

            # Thousands of songs in one folder: asked first
            config.sections["transfers"]["sd_large_folder_files"] = 100
            asked = []
            events.connect("download-large-folder", lambda *args: asked.append(args[2]))
            core.downloads._requested_folders["carla"]["Music\\carla - Record"] = (  # pylint: disable=protected-access
                types.SimpleNamespace(request_timer_id=None, legacy_attempt=False))
            send_list("carla", 150)
            results["large"] = [asked, get_num_downloads("carla")]

            # One song on its own doesn't take "Download" off its folder
            page.on_row_activated(view, get_row("one-song").children[0], None)
            page.selected_results.clear()
            page.select_result(get_row("one-song").children[0])
            page.on_download_files()
            results["one_song"] = describe("one-song")

            core.users.login_status = UserStatus.ONLINE
            results["locked_before"] = describe("laia")
            page.on_row_action(view, get_row("laia"))
            results["locked"] = describe("laia")
            core.souldigger.db.mark_souldigger("laia")

            from pynicotine.gtkgui.widgets.sdnote import show_access_note  # pylint: disable=import-outside-toplevel
            show_access_note("laia", [True])
            core.users.login_status = UserStatus.OFFLINE

            # Taken off the list: it can be downloaded again
            core.downloads.clear_downloads([
                transfer for transfer in core.downloads.transfers.values() if transfer.username == "anna"])
            results["cleared"] = describe("anna")

        def check_closing():
            from pynicotine.config import config  # pylint: disable=import-outside-toplevel
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel

            done = []
            type(core).quit = lambda _self: done.append("quit")
            type(core).confirm_quit = lambda _self: done.append("ask")
            window.hide = lambda: done.append("tray")
            type(core.notifications).show_notification = lambda *_args, **_kwargs: done.append("told")
            tray_icon = window.application.tray_icon

            def close(stays_in_tray, exit_dialog=1, has_uploads=False, has_tray=True):
                config.sections["ui"]["trayicon"] = stays_in_tray
                config.sections["ui"]["exitdialog"] = exit_dialog
                type(core.uploads).has_active_uploads = lambda _self: has_uploads
                tray_icon.available = has_tray
                tray_icon.implementation = types.SimpleNamespace(unload=lambda *_args: None) if has_tray else None
                done.clear()
                window.on_close_window_request()
                return list(done)

            results["closing"] = {
                "first": close(True), "second": close(True), "while_uploading": close(True, has_uploads=True),
                "off": close(False), "off_uploading": close(False, has_uploads=True),
                "off_uploading_old_choice": close(False, exit_dialog=2, has_uploads=True),
                "off_anyway": close(False, exit_dialog=0, has_uploads=True),
                "no_tray": close(True, has_tray=False)
            }

        GLib.timeout_add(1500, check)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
