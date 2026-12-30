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
            "files": dialog.get_num_files()[1],
            "folder button": dialog.download_folder_button.widget.get_mapped(),
            "folder": bool(dialog.download_folder_button.get_path())
        }
        dialog.download()
        yield

        results["search"]["downloads"] = len(core.downloads.transfers)
        results["search"]["visible after"] = dialog.is_visible()
        note = window.sd_chrome.note
        results["search"]["note"] = note.label.get_label()

        # The same again: nothing is added, and it says so
        page.on_download_files()
        results["search"]["note again"] = note.label.get_label()
        note.fade_out()
        yield
        results["search"]["note after"] = note.popover.get_visible()

    def browse_folder(window):

        from pynicotine.gtkgui.dialogs.download import Download  # pylint: disable=import-outside-toplevel

        dialog = Download(window.application)
        dialog.update_files([("second", "@@b\\Music\\Disc\\1.flac", 1000, None, True, "@@b\\Music\\Disc")],
                            partial_files=False)
        dialog.present()
        yield

        results["browse"] = {"visible": dialog.is_visible(), "files": dialog.get_num_files()[1]}
        dialog.close()
        yield

    def choose_files(window):
        """The rest of a folder arrives; then none, all and only the ones from Search."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.dialogs.download import Download  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel

        folder = "@@c\\Music\\Another disc"
        core.users.login_status = UserStatus.ONLINE
        dialog = Download(window.application)
        dialog.update_files([("third", f"{folder}\\1.flac", 1000, None, True, None)])
        dialog.present()
        yield

        states = [("waiting", dialog.is_in_progress)]
        dialog.folder_contents_response(types.SimpleNamespace(username="third", folder_path=folder, folders=[(folder, [
            types.SimpleNamespace(path=f"{number}.flac", size=1000, attributes=None) for number in range(1, 5)])]))
        states.append(("waiting", dialog.is_in_progress))

        def add_state():
            check = dialog.select_all_check
            states.append((dialog.get_num_files()[0], check.get_active(), check.get_inconsistent(),
                           dialog.download_button.get_sensitive()))

        add_state()
        dialog.select_all_check.activate()
        add_state()
        dialog.on_reset_selection()
        add_state()
        dialog.select_all_check.activate()
        add_state()
        dialog.close()
        core.users.login_status = UserStatus.OFFLINE
        results["choose"] = states
        yield

    def folder_list(window):
        """Two folders inside another: a click, the space bar, folding one and a new name."""

        from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
        from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.dialogs.download import Download  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.dialogs.download import ListFolder  # pylint: disable=import-outside-toplevel

        root = "@@d\\Music\\Some Band"
        dialog = Download(window.application)
        dialog.update_files([
            ("fourth", f"{root}\\{folder}\\{number:02d} - Some Band - Song {number}.flac", 1000, None, True, root)
            for folder in ("First", "Second") for number in (1, 2, 10)], partial_files=False)
        dialog.present()
        yield

        states = []

        def add_state():
            shown = {row.item: row for row in dialog.rows if row.item is not None}
            states.append([
                (shown[item].title.get_label(), shown[item].number.get_label(), shown[item].check.get_active(),
                 shown[item].check.get_inconsistent()) if isinstance(item, ListFolder)
                else (item.title, item.number, item.is_selected) for item in dialog.list_store if item in shown])

        add_state()
        dialog.list_view.emit("activate", 1)
        dialog.list_view.scroll_to(2, Gtk.ListScrollFlags.FOCUS, None)
        dialog.list_view.grab_focus()
        yield
        dialog.on_list_key_pressed(None, Gdk.KEY_space, 0, Gdk.ModifierType(0))
        add_state()

        height = dialog.widget.get_height()
        dialog.list_view.emit("activate", 0)
        yield
        yield
        add_state()
        results["list"] = states
        focus = dialog.widget.get_focus()
        results["list focus"] = focus.get_first_child().item is dialog.list_store[0]
        results["list is shorter"] = dialog.widget.get_height() < height

        folder = dialog.list_store[0]
        dialog.on_rename_response(types.SimpleNamespace(get_entry_value=lambda: "Other name"), None, folder)
        results["list names"] = [dialog.title_label.get_label(), folder.name,
                                 os.path.basename(dialog.download_folder_button.widget.get_tooltip_text()) ==
                                 os.path.basename(dialog.download_folder_button.get_path())]
        dialog.close()
        yield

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

    def room_wall(window):
        """A note on the wall: written, posted, deleted, and a click on the name of someone else."""

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine.core import core
        from pynicotine.events import events
        from pynicotine.slskmessages import JoinRoom, RoomType, UserStats, UserStatus

        core.users.login_username = "me"
        core.users.login_status = UserStatus.ONLINE
        core.chatrooms.show_room("Jazz")
        events.emit("join-room", JoinRoom(room_name="Jazz", room_type=RoomType.PUBLIC, owner=None, users=[
            UserStats(username=username, status=2, upload_speed=1, num_files=1, num_folders=1, country_code="ES")
            for username in ("someone",)]))
        yield

        sent = []
        type(core.chatrooms).request_update_ticker = lambda _self, room, message: sent.append((room, message))
        page = window.chatrooms.pages["Jazz"]
        wall = window.chatrooms.room_wall
        states = [wall.room_name]

        def add_state():
            rows = list(wall.list_box)
            states.append([wall.stack.get_visible_child_name(), len(rows), wall.post_button.get_sensitive(),
                           wall.remove_button.get_visible()])

        page.room_wall_button.popup()
        yield
        add_state()
        wall.message_entry.set_text("Hello")
        add_state()
        wall.on_post()
        add_state()
        core.chatrooms.joined_rooms["Jazz"].tickers["someone"] = "Hi slsk://someone/Music/"
        wall.update_list()
        add_state()
        wall.on_remove()
        add_state()
        wall.on_name_clicked(None, "someone")
        yield
        states.append([wall.is_visible(), page.sd_member_view is not None])
        results["wall"] = states
        results["wall sent"] = sent
        core.users.login_status = UserStatus.OFFLINE
        core.users.login_username = None

    def properties(window):
        """The arrows go round, and what is not known is not shown."""

        # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.dialogs.fileproperties import FileProperties
        from pynicotine.slskmessages import FileAttributes

        dialog = FileProperties(window.application)
        files = {number: {
            "user": "someone", "basename": f"{number}.flac", "size": 1000, "virtual_folder_path": "Music",
            "file_attributes": FileAttributes(), "speed": number * 1000} for number in range(3)}
        dialog.update_properties(files, 3000, 0)
        dialog.present()
        yield

        seen = []

        for move in (lambda: None, dialog.on_previous, dialog.on_next, dialog.on_next):
            move()
            seen.append([dialog.name_label.get_text(), dialog.user_row.text_label.get_visible(),
                         dialog.computer_row.widget.get_parent().get_visible()])

        dialog.update_properties({0: files[0]})
        seen.append(dialog.pager.get_visible())

        # A song without quality says why, and a path that isn't there anymore isn't shown as if it were
        real_path = os.path.join(os.sep, "nowhere", "01 - Song.flac")
        dialog.update_properties({0: {
            **files[0], "real_folder_path": os.path.dirname(real_path), "real_path": real_path, "is_missing": True}})
        seen.append([dialog.quality_note.get_text().replace("\u00a0", " "), dialog.computer_row.title_label.get_text(),
                     real_path in dialog.computer_row.text,
                     dialog.computer_row.button.get_visible() and dialog.computer_row.button.get_sensitive()])
        dialog.close()
        results["properties"] = seen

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
        # The user whose folders were open is there too: looking at someone opens their conversation
        results["conversations left"] = sorted({"old", "recent"} & set(window.privatechat.pages))

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def run_steps():
            """Each yield lets the program draw what was just opened."""

            for step in (search_folder, browse_folder, hover_folders, choose_files, folder_list,
                         other_dialogs, room_wall, properties, archive):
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
