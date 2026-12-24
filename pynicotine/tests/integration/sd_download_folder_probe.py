# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, searches, and downloads the folder of a result from its context menu; then the folder of a user
whose files are open; hovers the folders of a user; and then lets a conversation with only an automatic message
archive itself. Each of them closed the program. Writes, as JSON, the errors and what was seen. Run by
test_sd_download_folder.py; also useful by hand: python3 sd_download_folder_probe.py out.json [args]."""

import json
import os
import sys
import time
import types


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def search_folder(window):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

        core.search.do_search("papa gumbo", SearchMode.GLOBAL)
        token = core.search._token  # pylint: disable=protected-access
        page = window.search.pages[token]
        folder = "@@a\\Music\\Papa Gumbo Band - Lone Record (2001)"
        page.file_search_response(types.SimpleNamespace(
            username="first", token=token, slot_available=True, upload_speed=500000, num_queued_uploads=0,
            public_files=[SharedFile(1, f"{folder}\\{number:02d} - Papa Gumbo.flac", 30_000_000 + number, None,
                                     FileAttributes(length=200, sample_rate=44100, bit_depth=16))
                          for number in range(1, 4)],
            private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))

        view = page.tree_view
        iterator = next(iterator for iterator in view.iterators.values() if view.get_row_value(iterator, "filename"))
        page.selected_results = {view.get_row_value(iterator, "id_data"): iterator}
        page.popup_menu.actions["download_folders"].activate(None)

        yield

        dialog = window.search.download_dialog
        results["search"] = {
            "visible": dialog.is_visible(),
            "files": sum(folders[folder] for folders in dialog.num_files.values()),
            "folder button": dialog.download_folder_button.chooser_button.get_mapped(),
            "folder": bool(dialog.download_folder_button.get_path())
        }
        dialog.download()
        yield

        results["search"]["downloads"] = len(core.downloads.transfers)
        results["search"]["visible after"] = dialog.is_visible()

    def browse_folder(window):

        from pynicotine.gtkgui.dialogs.download import Download  # pylint: disable=import-outside-toplevel

        dialog = Download(window.application)
        dialog.update_files([("second", "@@b\\Music\\Disc\\1.flac", 1000, None, True, "@@b\\Music\\Disc")],
                            partial_files=False)
        dialog.present()
        yield

        results["browse"] = {"visible": dialog.is_visible(), "files": dialog.num_files["second"]["@@b\\Music\\Disc"]}
        dialog.close()

    def hover_folders(window):
        """The pointer over every cell of the folders of a user, whose "›" has no value in the row."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFileListResponse  # pylint: disable=import-outside-toplevel

        songs = [SharedFile(1, "1 - Song.flac", 30_000_000, "flac",
                            FileAttributes(length=300, sample_rate=44100, bit_depth=16))]
        response = SharedFileListResponse(
            public_folders=[("Music\\Band\\First", songs), ("Music\\Band\\Second", songs)], private_folders=[])
        response.username = "third"
        core.userbrowse.browse_user("third")
        events.emit("shared-file-list-response", response)
        yield

        page = window.userbrowse.pages["third"]
        page.folder_tree_view.select_row(page.folder_tree_view.iterators["Music\\Band"])
        yield

        view = page.file_list_view
        results["hovered"] = set()

        for row in view.iterators.values():
            for cell in row.cells:
                view.on_cell_tooltip(cell.widget, 0, 0, False, types.SimpleNamespace(set_text=lambda text: None), cell)
                results["hovered"].add(cell.column_id)

        results["hovered"] = sorted(results["hovered"])

    def other_dialogs(window):
        """The rest of the windows with buttons at the bottom open too."""

        from pynicotine.gtkgui.dialogs.ban import BanDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.dialogs.fileproperties import FileProperties  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sddata import DeleteDataDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sddata import ReportErrorDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdimportdialog import ImportDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlegaldialog import LicenseTextDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlegaldialog import ThirdPartyDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdnews import WhatsNewDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdwishdialog import WishDialog  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdwizard import SouldiggerWizard  # pylint: disable=import-outside-toplevel

        application = window.application

        for create in (
            FileProperties, DeleteDataDialog, ReportErrorDialog, ImportDialog, LicenseTextDialog, ThirdPartyDialog,
            WhatsNewDialog, SouldiggerWizard, lambda _application: BanDialog(application, "someone"),
            lambda _application: WishDialog(window)
        ):
            create(application)
            yield

        application.on_room_list()
        application.on_chat_history()

    def archive(window):

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        core.users.login_username = "me"
        now = time.time()

        for username, days in (("old", 60), ("recent", 0)):
            core.privatechat.show_user(username, switch_page=False)
            config.sections["souldigger"]["messaged_leechers"].append(username)
            view = window.privatechat.pages[username].chat_view
            view.entries = [("message", now - days * 86400, "me", "Please share", "local")]
            view.sd_last_message = (now - days * 86400, "me", "Please share", "local")

        window.privatechat.unread_pages.clear()
        config.sections["souldigger"]["chat_auto_archive_days"] = 7
        window.sd_chrome.chat_sidebar._auto_archive_checked = 0  # pylint: disable=protected-access
        window.sd_chrome.chat_sidebar._auto_archive()  # pylint: disable=protected-access
        results["conversations left"] = sorted(window.privatechat.pages)

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def run_steps():
            """Each yield lets the program draw what was just opened."""

            for step in (search_folder, browse_folder, hover_folders, other_dialogs, archive):
                try:
                    yield from step(self) or ()
                except Exception as error:  # pylint: disable=broad-except
                    results["errors"].append(f"{step.__name__}: {error!r}")

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)
            os._exit(0)  # pylint: disable=protected-access

        steps = run_steps()
        GLib.timeout_add(2500, lambda: GLib.timeout_add(300, lambda: next(steps, True) is None) and False)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
