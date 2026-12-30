# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, goes through the views of Shared folders and what its pane on the right opens (requests, users
and groups), writing, as JSON, what each step leaves on screen. Run by test_sd_shares.py; also useful by hand:
python3 sd_shares_probe.py out.json music-folder [args]."""

import json
import os
import shutil
import sys

from types import SimpleNamespace
from unittest.mock import patch


def main():

    output_path, music_path = sys.argv[1:3]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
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
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import UserStatus  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import myshares  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import sddetails  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sddetails import SharedSongs  # pylint: disable=import-outside-toplevel
        from pynicotine.sddb import PathMode  # pylint: disable=import-outside-toplevel
        from pynicotine.sdstats import FileTags  # pylint: disable=import-outside-toplevel

        shares = window.myshares
        database = core.souldigger.db
        locked_path = os.path.join(music_path, "Locked")
        window.change_main_page(window.myshares_ui.page)

        # Something to show in it (an album of Statistics…) before the section has ever been open: its folder, and not
        # the first one
        results["first-item"] = [bool(shares.folder_paths)]
        shares.show_item(locked_path)
        results["first-item"] += [os.path.basename(shares.current_folder or ""),
                                  [os.path.basename(row["path"]) for row in shares.file_rows]]
        shares.refresh()

        def view():
            line = shares.locked_button
            return [line.get_visible(), line.get_active(), shares.files_title.get_text()]

        def pane():
            kind = shares.pane_view[0] if shares.pane_view is not None else None
            return [kind, shares.details_pane.get_visible_child_name()]

        def group():
            return next(([group["name"], group["members"], len(group["grants"])] for group in shares.access_groups
                         if group["id"] == group_id), None)

        # With nothing locked its list says so, and the pane has how locks work; the pane of a folder is about it
        folder_name = os.path.basename(music_path)
        shares.open_folder(music_path)
        results["open-folder"] = [shares.details_title.get_text(), shares.details_paths == [music_path],
                                  shares.details_menu_button.get_visible(), shares.access_menu_button.get_visible()]
        shares.show_locked()
        results["no-locks"] = [view()[:2], shares.file_list_stack.get_visible_child_name(),
                               shares.details_title.get_text(), shares.details_menu_button.get_visible(),
                               shares.access_menu_button.get_visible()]
        shares.open_folder(music_path)
        database.set_path_mode(locked_path, PathMode.LOCKED)
        shares.refresh()
        results["views"] = [view()[:2]]

        for _index in range(2):  # a click on the chosen one leaves it chosen
            shares.locked_button.emit("clicked")
            results["views"].append(view()[:2] + [shares.files_title.get_text() != folder_name,
                                                  shares.locked_count_label.get_text() == (
                                                      str(len(core.shares.share_dbs.get("buddy_files") or {}) or ""))])

        # Without its last lock the list stays, empty
        database.set_path_mode(locked_path, PathMode.PUBLIC)
        shares.refresh()
        results["last-lock"] = [view()[:2], shares.file_list_stack.get_visible_child_name()]

        # Each part of the path is a folder; the last one is where you are
        shares.open_folder(locked_path)
        results["path"] = [os.path.basename(path) for path, _separator, _button in shares.crumbs] == [
            folder_name, "Locked"]
        shares.crumbs[0][2].emit("clicked")
        results["path-click"] = shares.current_folder == music_path

        # A group: created, renamed, with a user and something it opens
        groups = shares.groups_list
        groups.on_new_group_response(Answer("Friends"))
        group_id = shares.pane_view[1]
        results["new"] = [pane(), group()]
        groups.on_rename_response(Answer("Close friends"), None, group_id)
        groups.on_add_member_response(Answer("someone"), None, group_id)
        database.set_path_mode(locked_path, PathMode.LOCKED)
        database.grant(locked_path, group_id=group_id)
        shares.refresh()
        results["filled"] = [pane(), group(), "someone" in shares.access_people]
        shares.locked_button.emit("clicked")
        results["locked"] = [view()[:2], [row["name"] for row in shares.file_rows], pane()[0]]
        scanned = core.shares.share_dbs.get("buddy_files")
        core.shares.share_dbs["buddy_files"] = {
            os.path.join(locked_path, "CD 1", "1.mp3"): ["1.mp3", 7, None, None],
            os.path.join(locked_path, "2.mp3"): ["2.mp3", 5, None, None]}
        shares.folder_sizes.forget()
        shares.refresh_files()
        results["locked-size"] = [row["size"] for row in shares.file_rows]
        core.shares.share_dbs["buddy_files"] = scanned
        shares.folder_sizes.forget()
        shares.refresh_files()

        # Back in the pane, a row of it, and Back again
        shares.close_pane_view()
        results["overview"] = [pane(), sorted(shares.access_lists)]
        # The dot of someone nobody else asks for shows when the server says whether they're online, and goes with it
        avatar = next(avatar for avatar in shares._avatars  # pylint: disable=protected-access
                      if avatar.username == "someone" and avatar.widget.get_mapped())
        results["access-dot"] = [avatar.dot.get_visible()]
        core.users.statuses["someone"] = UserStatus.ONLINE
        events.emit("user-status", SimpleNamespace(username="someone", status=UserStatus.ONLINE, privileged=False))
        results["access-dot"].append(avatar.dot.get_visible())
        core.users.statuses.clear()
        events.emit("server-disconnect", SimpleNamespace(manual_disconnect=True))
        results["access-dot"].append(avatar.dot.get_visible())
        shares.access_lists["people"].emit("row-activated", shares.access_lists["people"].get_row_at_index(0))
        results["person"] = pane()

        # Under their name, in words, whatever has the focus
        status_label = shares.person_status_label
        results["person-status"] = [status_label.get_text()]
        core.users.login_status = UserStatus.ONLINE
        core.users.statuses["someone"] = UserStatus.ONLINE
        events.emit("user-status", SimpleNamespace(username="someone", status=UserStatus.ONLINE, privileged=False))
        results["person-status"].append(status_label.get_text())
        core.users.statuses.clear()
        core.users.login_status = UserStatus.OFFLINE
        events.emit("server-disconnect", SimpleNamespace(manual_disconnect=True))
        results["person-status"].append(status_label.get_text())
        results["back"] = [shares.sd_leave_subview(), pane(), shares.locked_only]

        # What you select in the list goes before what was open in the pane
        shares.show_groups(group_id)
        shares.file_selection.select_item(0, True)
        results["selected"] = pane()
        results["bar"] = [shares.action_bar_holder.get_visible()]
        shares.file_selection.unselect_all()
        results["unselected"] = pane()
        results["bar"].append(shares.action_bar_holder.get_visible())

        # A request: what you're writing stays while the rest refreshes, and once answered it's gone. In a folder only
        # its number shows, beside "With a lock" and in the tab
        database.add_access_request("other", [locked_path])
        shares.open_folder(music_path)
        shares.refresh_requests()
        window.sd_chrome.update_counts()
        badge = window.sd_chrome.group_badges["myshares"]
        results["request-number"] = [shares.locked_badge.get_visible(), shares.locked_badge.get_text(),
                                     badge.get_visible(), badge.get_text(), pane()[0]]
        shares.show_requests()
        shares.reply_view.get_buffer().set_text("Hello")
        shares.refresh()
        results["request"] = [pane(), shares._get_reply()]  # pylint: disable=protected-access
        # What they ask for opens in the list, and the request stays with what you were writing
        shares.on_open_requested(None, locked_path)
        results["requested"] = [pane(), shares._get_reply(),  # pylint: disable=protected-access
                                shares.current_folder == locked_path]
        # On Windows the paths are stored without case: the real one is found from the shared folders down
        database.case_insensitive_paths = True
        results["real-path"] = (
            shares._real_path(database.normalize_path(locked_path)) == locked_path)  # pylint: disable=protected-access
        database.case_insensitive_paths = False
        database.answer_access_request(shares.pane_view[1], [])
        shares.refresh_requests()
        results["answered"] = pane()

        # With no room for the pane, a button in the header opens it and says how many requests wait
        holder = shares.details_holder

        def pane_buttons():
            return [holder.get_visible(), shares.details_button.get_visible(), shares.details_count_label.get_visible(),
                    shares.action_bar_holder.get_visible()]

        def give_room():
            holder.sd_hidden_by_width = False
            holder.set_visible(True)
            shares.on_pane_fits_changed(False)

        database.add_access_request("other", [locked_path])
        holder.sd_hide_until_it_fits()
        shares.refresh_requests()
        shares.set_locked_only(True)
        results["no-room"] = [pane_buttons()]
        shares.open_folder(locked_path)
        results["no-room"].append(pane_buttons())
        give_room()
        results["room"] = pane_buttons()[:2]

        # The dialog of the files of the list, from the menu or with Alt+Enter; a folder has the pane instead
        shares.open_folder(music_path)
        for name in ("Locked", "cover.jpg"):
            shares.file_selection.unselect_all()
            shares.file_selection.select_item(next(
                index for index, row in enumerate(shares.file_rows) if row["name"] == name), True)
            is_shown = shares.on_file_properties()
            results.setdefault("properties", []).append(
                [is_shown, shares.file_properties.properties[0]["file_path"] if is_shown else None])

        shares.file_properties.close()

        # A name of any length doesn't widen the pane: it's cut
        shares.file_selection.unselect_all()
        long_path = os.path.join(music_path, "A long name " * 12)
        database.add_access_request("other", [long_path])
        database.set_path_mode(long_path, PathMode.LOCKED)
        database.grant(long_path, username="friend")
        shares.close_pane_view()
        shares.refresh()
        results["pane-width"] = [  # what it asks for and the fixed width
            shares.details_pane.measure(Gtk.Orientation.HORIZONTAL, -1)[0], shares.details_pane.get_size_request()[0]]

        groups.on_revoke(next(group for group in shares.access_groups if group["id"] == group_id)["grants"][0]["id"])
        groups.on_remove_member(group_id, "someone")
        results["emptied"] = group()

        # A name another group has: it isn't changed
        other_id = database.get_or_create_group("Others")
        groups.on_rename_response(Answer("Others"), None, group_id)
        results["taken-name"] = [group()[0], database.get_group_id("Others") == other_id]

        # A folder deeper than what the tree shows stays open, and so does one that's gone, which says it
        def current():
            return [os.path.relpath(shares.current_folder, music_path), shares.file_list_stack.get_visible_child_name()]

        deep_path = os.path.join(music_path, "Björk", *"abcdefg")
        os.makedirs(deep_path)
        os.symlink(os.path.join(music_path, "nothing"), os.path.join(music_path, "a link to nothing"))
        shares.open_folder(deep_path)
        shares.refresh()
        results["deep"] = current()
        os.rmdir(deep_path)
        shares.refresh()
        results["gone"] = current()

        # The line about the scan is there only when it failed
        results["scan"] = [shares.tree_footer.get_visible()]
        for is_ready in (False, True):
            shares._shares_ready(is_ready)  # pylint: disable=protected-access
            results["scan"].append(shares.tree_footer.get_visible())

        # A broken link doesn't hide what comes after it
        shares.open_folder(music_path)
        results["broken-link"] = [row["name"] for row in shares.file_rows]

        # A search in everything that's shared, without typing the accents or the whole path, in place of the folder
        song_path = os.path.join(music_path, "Björk", "Homogenic", "01 - Jóga.mp3")
        scanned = core.shares.share_dbs.get("public_files")
        core.shares.share_dbs["public_files"] = {song_path: ["01 - Jóga.mp3", 0, None, None]}
        os.makedirs(os.path.dirname(song_path))
        with open(song_path, "wb"):
            pass
        shares._search_index = shares._num_root_files = None  # pylint: disable=protected-access
        results["num-files"] = list(shares._get_num_root_files().values())  # pylint: disable=protected-access

        def wait():
            """Until the list has placed its rows."""
            loop = GLib.MainLoop()
            GLib.timeout_add(300, loop.quit)
            loop.run()

        def search(text):
            shares.search_entry.set_text(text)
            shares.on_search_changed()
            return [row["name"] for row in shares.file_rows]

        results["found"] = [search("bjork"), search("bjork joga"), search("homogenic"), search("homogenic nothing")]
        results["not-found"] = shares.file_list_stack.get_visible_child_name()
        search("joga")
        results["found-where"] = [shares.file_rows[0]["where"].endswith("Björk › Homogenic"),
                                  shares.file_columns["where"].get_visible(), shares.crumb_box.get_visible()]
        shares.go_to_path(song_path)
        results["found-open"] = [shares.current_folder == os.path.dirname(song_path), shares.search_entry.get_text(),
                                 shares.crumb_box.get_visible(), shares.file_columns["where"].get_visible()]
        shares.open_folder(music_path)
        search("joga")
        shares.leave_search()
        results["found-left"] = [shares.search_entry.get_text(), [row["name"] for row in shares.file_rows]]

        # Started in "With a lock", it goes back there; choosing a folder meanwhile, to the folder
        results["found-from-locked"] = []

        for leave in (shares.leave_search, lambda: shares.folder_selection.set_selected(0)):
            shares.set_locked_only(True)
            shares.search_entry.set_text("cover")
            shares.on_search_changed()
            during = shares.locked_only
            leave()
            results["found-from-locked"].append([during, shares.locked_only, shares.locked_button.get_active()])

        # Each new search starts from the top, wherever the list was
        core.shares.share_dbs["public_files"] = {
            os.path.join(music_path, "Björk", f"{number:03} - Jóga.mp3"): ["Jóga.mp3", 0, None, None]
            for number in range(200)}

        for path in core.shares.share_dbs["public_files"]:
            with open(path, "wb"):
                pass

        shares._search_index = None  # pylint: disable=protected-access
        wait()
        search("jog")
        wait()
        position = shares.file_view.get_vadjustment()
        shares.file_view.scroll_to(len(shares.file_rows) - 1, None, Gtk.ListScrollFlags.NONE, None)
        wait()
        results["found-scrolled"] = [position.get_value() > 0]
        search("joga")
        wait()
        results["found-scrolled"].append(position.get_value())
        shares.leave_search()

        for path in core.shares.share_dbs["public_files"]:
            os.remove(path)

        core.shares.share_dbs["public_files"] = scanned
        shares._search_index = shares._num_root_files = None  # pylint: disable=protected-access
        shutil.rmtree(os.path.dirname(song_path))

        # From a long list to a short one with something downloaded: its column shows once the list has its new rows
        many_path, few_path = os.path.join(music_path, "Long"), os.path.join(music_path, "Short")
        for path, num_files in ((many_path, 12), (few_path, 1)):
            os.makedirs(path)
            for number in range(num_files):
                with open(os.path.join(path, f"{number}.mp3"), "wb"):
                    pass
        shares.open_folder(many_path)
        describe_origin = shares._describe_origin  # pylint: disable=protected-access
        shares._describe_origin = lambda *_args: "someone"  # pylint: disable=protected-access
        num_bound = []
        origin_column = shares.file_columns["origin"]
        handler_id = origin_column.connect(
            "notify::visible", lambda *_args: num_bound.append(shares.file_store.get_n_items()))
        shares.open_folder(few_path)
        origin_column.disconnect(handler_id)
        results["origin-column"] = [origin_column.get_visible(), num_bound]
        shares._describe_origin = describe_origin  # pylint: disable=protected-access
        shutil.rmtree(many_path)
        shutil.rmtree(few_path)
        shares.open_folder(music_path)

        # Several folders open to everyone, one with a lock inside: the pane says it as with that folder alone
        folder_paths = [os.path.join(music_path, name) for name in ("Closed", "Open")]
        locked_inside_path = os.path.join(folder_paths[0], "Inside")
        os.makedirs(locked_inside_path)
        os.makedirs(folder_paths[1])
        database.set_path_mode(locked_inside_path, PathMode.LOCKED)
        shares.open_folder(music_path)
        shares.file_selection.unselect_all()

        for index, row in enumerate(shares.file_rows):
            if row["path"] in folder_paths:
                shares.file_selection.select_item(index, False)

        def find_button(widget, css_class):
            if isinstance(widget, Gtk.Button) and widget.has_css_class(css_class):
                return widget
            child = widget.get_first_child()
            while child is not None:
                if (button := find_button(child, css_class)) is not None:
                    return button
                child = child.get_next_sibling()
            return None

        def get_labels(widget):
            labels = [widget.get_text().replace("\u00a0", " ")] if isinstance(widget, Gtk.Label) else []
            child = widget.get_first_child()
            while child is not None:
                labels += get_labels(child)
                child = child.get_next_sibling()
            return labels

        labels = get_labels(shares.details_content)
        results["several-locked-inside"] = [
            shares.details_title.get_text(), "2 folders" in labels,
            "Everyone can download it, except what has a lock inside." in labels,
            "0 locked files" in labels]

        # In files, in the row of the folder and over all of them, without the ones of a folder with a longer name
        locked_files = core.shares.share_dbs["buddy_files"]
        core.shares.share_dbs["buddy_files"] = {
            os.path.join(*names): (names[1], 1, None, None) for names in (
                (locked_inside_path, "1.mp3"), (locked_inside_path, "2.mp3"), (folder_paths[0] + " 2", "1.mp3"))}
        shares.refresh_files()
        results["locked-files"] = [
            {row["name"]: row.get("locked_inside") for row in shares.file_rows if row["path"] in folder_paths},
            shares.files_facts.get_text().rpartition(" · ")[2]]
        core.shares.share_dbs["buddy_files"] = locked_files
        shares.file_selection.unselect_all()
        database.remove_path_rule(locked_inside_path)

        for path in folder_paths:
            shutil.rmtree(path)

        shares.open_folder(music_path)

        # Several things: the pane is about all of them, and says it when their locks differ
        cover_path = os.path.join(music_path, "cover.jpg")
        database.set_path_mode(cover_path, PathMode.INVISIBLE)
        shares.open_folder(music_path)

        def accents():
            return [button.has_css_class("suggested-action") for button in (
                shares.add_folder_button, shares.lock_button)]

        # One accent button: "Add", unless the lock of the bar or what's open in the pane has it
        shares.close_pane_view()
        shares.file_selection.unselect_all()
        results["accent"] = [accents()]
        holder.sd_hide_until_it_fits()
        shares.file_selection.select_all()
        results["accent"].append(accents())
        results["bar"].append(shares.action_bar_holder.get_visible())
        give_room()
        num_selected = len(shares.file_rows)
        results["several"] = [pane(), any(label.startswith(f"{num_selected} ")
                                          for label in get_labels(shares.details_content)),
                              shares.details_lock.get_selected_item().get_string()]
        # What you're writing stays while the pane is filled again, and it's given to all of them
        shares.show_access_panel()
        shares.details_entries["access"].set_text("friend")
        shares.refresh_details()
        entry = shares.details_entries["access"]
        results["writing"] = entry.get_text()
        entry.emit("activate")
        paths = [row["path"] for row in shares.file_rows]
        access = shares._selected_access(paths)  # pylint: disable=protected-access
        results["given"] = [
            [num_paths == num_selected for grants, num_paths in access
             if grants[0]["username"] == "friend"],
            list(shares.details_entries)]

        for grant in database.get_grants():
            if grant["username"] == "friend":
                database.revoke_grant(grant["id"])

        # Open to everyone there's nobody to add, and "Who has access…" goes to the lock instead
        shares._set_lock_mode(PathMode.PUBLIC)  # pylint: disable=protected-access
        shares.show_access_panel()
        results["public"] = [shares.details_lock.get_selected_item().get_string(), list(shares.details_entries)]
        shares.details_lock.get_last_child().popdown()

        # A lock chosen in the pane is for all of them
        shares._set_lock_mode(PathMode.LOCKED)  # pylint: disable=protected-access
        results["same-lock"] = shares.details_lock.get_selected_item().get_string()
        core.shares.set_locked_paths([cover_path], None, rescan=False)

        # The public note isn't offered, even if there's one from before
        def says_note(menu):
            for index in range(menu.get_n_items()):
                label = menu.get_item_attribute_value(index, "label", None)
                section = menu.get_item_link(index, "section")

                if (label is not None and "note" in label.get_string()) or (section and says_note(section)):
                    return True
            return False

        shares.file_selection.unselect_all()
        shares.file_selection.select_item(0, True)
        database.set_public_note(paths[0], "From before")
        shares._write_in_details("note")  # pylint: disable=protected-access
        results["note-offered"] = [
            says_note(shares._create_open_folder_menu(os.path.dirname(paths[0]))),  # pylint: disable=protected-access
            shares.note_button.get_parent() is not None, "note" in shares.details_entries]
        shares.details_writing.pop("note", None)
        database.set_public_note(paths[0], None)

        # When it is, it's written in the pane
        myshares.PUBLIC_NOTES_SHOWN = True
        shares.file_selection.unselect_all()
        shares.file_selection.select_item(0, True)
        shares.on_note_clicked()
        shares.details_entries["note"].set_text("My own rip")
        shares.details_entries["note"].emit("activate")
        results["note"] = [database.get_public_note(paths[0]), list(shares.details_writing)]
        database.set_public_note(paths[0], None)
        myshares.PUBLIC_NOTES_SHOWN = False
        shares.file_selection.unselect_all()
        shares.refresh()

        # What the pane says of a song, and who downloaded it in its place: Back closes it, and another selection too
        song_path = os.path.join(music_path, "01 - Untagged.mp3")

        with open(song_path, "wb") as file_handle:
            file_handle.write(b"x")

        database.add_transfer("up", "friend", "x", "done", local_path=song_path)
        shares.open_folder(music_path)
        song_index = next(index for index, row in enumerate(shares.file_rows) if row["path"] == song_path)
        shares.file_selection.select_item(song_index, True)
        labels = get_labels(shares.details_content)
        results["song"] = [shares.details_title.get_text(), "01 - Untagged" in labels, "1 user downloaded it" in labels]
        shares.details_downloaders_button.emit("clicked")
        results["downloaders"] = [pane(), "friend" in get_labels(shares.downloaders_content),
                                  shares.sd_leave_subview(), pane()]
        shares.details_downloaders_button.emit("clicked")
        shares.file_selection.select_item(0 if song_index else 1, True)
        results["downloaders"].append(pane())
        shares.file_selection.unselect_all()

        # Of a folder, which songs each one downloaded: the first ones and, if you ask, the rest
        folder_path = os.path.join(music_path, "Downloaded")
        os.mkdir(folder_path)

        for number in range(1, 7):
            database.add_transfer(
                "up", "friend", "x", "done", local_path=os.path.join(folder_path, f"0{number} - Song {number}.mp3"))

        shares.open_folder(music_path)
        folder_index = next(index for index, row in enumerate(shares.file_rows) if row["path"] == folder_path)
        shares.file_selection.select_item(folder_index, True)
        shares.details_downloaders_button.emit("clicked")

        def get_downloaded():
            return [label for label in get_labels(shares.downloaders_content)
                    if "Song" in label or "more" in label or "less" in label]

        results["downloaded"] = [get_downloaded()]
        more_button = find_button(shares.downloaders_content, "sd-downloaded-more")
        more_button.emit("clicked")
        shares.refresh_details()  # what you opened stays open when the pane is filled again
        results["downloaded"].append(get_downloaded())
        shares.file_selection.unselect_all()
        os.rmdir(folder_path)
        os.remove(song_path)
        shares.open_folder(music_path)

        # A list of the health of the collection from the one with everything with a lock; neither is what others see
        shares.set_locked_only(True)
        shares.set_health_view("untagged")
        results["health"] = [shares.health_view, view()[1]]
        shares.set_health_view(None)
        shares.health = {"unrecognized": [], "untagged": [music_path], "confusing": [], "total": 1}
        shares.set_locked_only(True)
        results["health-strip"] = [shares.health_banner.get_visible()]
        shares.set_locked_only(False)
        results["health-strip"].append(shares.health_banner.get_visible())
        shares.on_preview_clicked()
        shares.set_locked_only(True)
        results["preview"] = [shares.preview_as, shares.preview_bar.get_visible()]

        # A folder you add goes to its place by name, not to the end, and it's the one chosen, in sight, also from the
        # list of what has a lock and once the scan has ended. The order they're saved in is the one you added them in
        parent_path = os.path.join(os.path.dirname(music_path), "more")
        names = [f"{number}. Folder" for number in range(60, 0, -1)] + ["Zouk", "\u00c8tnica"]
        shared = core.shares.get_shared_folders()[0]
        for name in names + ["Breaks"]:
            os.makedirs(os.path.join(parent_path, name))
        for name in names:
            shared.append((name, os.path.join(parent_path, name)))
        shares.refresh()
        shares.set_locked_only(True)
        wait()
        shares._add_shared_folders([os.path.join(parent_path, "Breaks")])  # pylint: disable=protected-access

        def added():
            position = shares.folder_selection.get_selected()
            scroll = shares.folder_list.get_vadjustment()
            row_height = scroll.get_upper() / shares.folder_store.get_n_items()
            return [os.path.basename(shares.folder_paths[position][1]), os.path.basename(shares.current_folder),
                    shares.locked_only,
                    scroll.get_value() <= position * row_height <= scroll.get_value() + scroll.get_page_size()]

        wait()
        results["added"] = [added()]
        shares._shares_ready(True)  # pylint: disable=protected-access
        wait()
        results["added"].append(added())
        tree_names = [os.path.basename(path) for depth, path, _mode in shares.folder_paths if depth == 0]
        shares.open_folder(locked_path)
        wait()
        weights = set()
        row = shares.folder_list.get_first_child()
        while row is not None:
            if row.get_mapped():
                label = list(row.get_first_child())[2]
                weights.add((label.get_text() in tree_names,
                             int(label.get_pango_context().get_font_description().get_weight())))
            row = row.get_next_sibling()
        results["weights"] = sorted(weights)
        results["collapsed"] = [bool(shares.expanded_paths)]
        results["collapse-button"] = [shares.collapse_button.get_visible()]
        shares.collapse_button.emit("clicked")
        results["collapse-button"].append(shares.collapse_button.get_visible())
        results["collapsed"] += [sorted(shares.expanded_paths), shares.current_folder == music_path,
                                 all(depth == 0 for depth, _path, _mode in shares.folder_paths)]
        results["tree-order"] = [tree_names[:3], tree_names[59:], shared[-1][0]]

        # A folder that is an album says which one and whose, not only the name of the folder; with other songs, not
        def album_texts():
            texts = []

            def visit(widget):
                if isinstance(widget, Gtk.Label):
                    texts.append(widget.get_text().replace("\u00a0", " "))
                child = widget.get_first_child()
                while child is not None:
                    visit(child)
                    child = child.get_next_sibling()

            visit(shares.details_content)
            return [shares.details_title.get_text()] + texts[:3]

        album_path = os.path.join(music_path, "[2017] Tribe")
        os.makedirs(album_path)
        song_paths = [os.path.join(album_path, f"{number}.mp3") for number in range(3)]
        for path in song_paths:
            with open(path, "wb"):
                pass
        core.shares.share_dbs["public_files"] = {
            path: [os.path.basename(path), 1, None, 600] for path in song_paths}
        shares.shared_songs = SharedSongs()
        shares.folder_sizes.forget()
        results["album"] = []

        for titles in (("Tribe", "Tribe", "Tribe"), ("Tribe", "Tribe", "Timeless")):
            database.set_file_tags({path: (FileTags("Drum & Bass", "Chase & Status", title, None, 2017),
                                           int(os.stat(path).st_mtime)) for path, title in zip(song_paths, titles)})
            shares.folder_albums.forget()
            shares.open_folder(music_path)
            shares.file_selection.unselect_all()
            shares.file_selection.select_item(next(
                index for index, row in enumerate(shares.file_rows) if row["path"] == album_path), True)
            wait()
            shares.refresh_details()
            results["album"].append(album_texts())

            if titles[2] == "Tribe":
                # Its songs, with how long they are and their size, and a click goes to one
                texts = get_labels(shares.details_content)
                results["album-songs"] = [text for text in texts if "song" in text or "min" in text or text == "Tribe"]
                find_button(shares.details_content, "sd-details-song").emit("clicked")
                results["album-song-click"] = [
                    shares.current_folder == album_path,
                    shares._get_selected_paths() == [song_paths[0]]]  # pylint: disable=protected-access
                # Its ← goes back to the album, and once more to where the album was selected, as Esc and Alt+Left do

                def place():
                    return [shares.details_title.get_text(), shares.details_back_button.get_visible(),
                            os.path.basename(shares.current_folder),
                            [os.path.basename(path)
                             for path in shares._get_selected_paths()]]  # pylint: disable=protected-access

                give_room()
                results["album-song-back"] = [place()]
                shares.details_back_button.emit("clicked")
                results["album-song-back"].append(place())
                results["album-song-back"] += [shares.sd_leave_subview(stay=True), place()]
                shares.sd_leave_subview(stay=True)
                results["album-song-back"] += [place(), shares.sd_leave_subview(stay=True)]
                shares.file_selection.select_item(next(
                    index for index, row in enumerate(shares.file_rows) if row["path"] == album_path), True)
                # With the small player on, its first button plays it whole
                played = []

                def get_buttons():
                    buttons = shares._create_details_buttons(  # pylint: disable=protected-access
                        album_path, True, shares.folder_albums.get_album(album_path, song_paths, None))
                    return buttons.get_first_child()

                def get_text(button):
                    return button.get_child().get_last_child().get_text()

                results["album-play"] = [get_text(get_buttons())]
                with patch.object(sdplayer, "is_enabled", return_value=True), \
                        patch.object(window.sd_player, "play_file",
                                     lambda path, queue, played=played: played.append((path, queue))):
                    button = get_buttons()
                    results["album-play"].append(get_text(button))
                    button.emit("clicked")
                results["album-play"].append(played == [(song_paths[0], tuple(song_paths))])
                # The albums of a folder say what order they're in, unless they're all of one artist
                item = shares.folder_albums.get_album(album_path, song_paths, None)
                results["albums-order"] = []
                for artists in (("Chase & Status", "Pulp"), ("Pulp", "Pulp")):
                    albums = tuple(item._replace(artist=artist) for artist in artists)
                    shares._fill_details_inside(  # pylint: disable=protected-access
                        music_path, None, albums, (), "")
                    results["albums-order"].append(
                        get_labels(shares.details_content.get_last_child())[:4])
                shares.refresh_details()
                # A folder with the name of the artist of most of its songs has their picture, if there's one
                tags = SimpleNamespace(artist="AC/DC", album_artist="")
                results["folder-artist"] = []
                for name, has_picture in (("AC-DC", True), ("AC-DC", False), ("Rock", True)):
                    with patch.object(sddetails, "_with_folder_tags",
                                      lambda paths, _, tags=tags: dict.fromkeys(paths, tags)), \
                            patch.object(sddetails.ArtistPicture, "get_source_path",
                                         lambda _self, has_picture=has_picture: "x.jpg" if has_picture else None):
                        results["folder-artist"].append(
                            sddetails.get_pictured_artist(os.path.join(music_path, name), song_paths))
                from pynicotine.gtkgui import myshares as myshares_module  # pylint: disable=import-outside-toplevel

                # That of the compilations, an icon, even with only one inside; the album in it, its cover
                results["folder-compilations"] = []
                for name in ("V.A", "Rock"):
                    with patch.object(myshares_module, "_real_name", lambda _path, name=name: name), \
                            patch.object(shares.folder_albums, "get_album", lambda *_args: None):
                        shares.refresh_details()
                        cover = shares.details_cover
                        results["folder-compilations"].append(
                            (bool(cover.albums), cover.tile._icon_name))  # pylint: disable=protected-access
                shares.refresh_details()

    def run_list_steps(window):
        """The ways out of a list, and what the pane says of who has access."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui import myshares as myshares_module  # pylint: disable=import-outside-toplevel
        from pynicotine.sddb import DAY  # pylint: disable=import-outside-toplevel
        from pynicotine.sddb import PathMode  # pylint: disable=import-outside-toplevel

        shares = window.myshares
        database = core.souldigger.db
        inner_path = os.path.join(music_path, "Lists", "Album")
        hidden_path = os.path.join(inner_path, ".DS_Store")
        parent_folder_path = os.path.join(os.path.dirname(music_path), "more")
        os.makedirs(inner_path, exist_ok=True)

        for name in ("Book.epub", ".DS_Store"):
            with open(os.path.join(inner_path, name), "wb") as file_handle:
                file_handle.write(b"x")

        def go_in():
            shares.open_folder(music_path)
            shares.open_folder(os.path.dirname(inner_path))
            shares.open_folder(inner_path)

        def search():
            shares.search_entry.set_text("cover")
            shares.on_search_changed()

        def place():
            return [os.path.basename(shares.current_folder),
                    bool(shares.search_query), shares.locked_only, shares.health_view]

        # Back and up from a list go to the folder that was behind it, not to one you left before
        results["leave-list"] = []

        for enter in (search, lambda: shares.locked_button.emit("clicked"),
                      lambda: shares.set_health_view("confusing")):
            for leave in (shares.sd_local_back, shares.on_up):
                go_in()
                enter()
                is_left = shares._is_in_list()  # pylint: disable=protected-access
                results["leave-list"].append([is_left, leave(), place()])

        # What was open in the pane of "With a lock" doesn't stay beside the results of a search
        shares.show_access(("answers", None))
        search()
        results["pane-of-search"] = shares.pane_view
        shares.leave_search()

        # Files that aren't in the list aren't counted beside it either
        go_in()
        results["hidden"] = [os.path.exists(hidden_path), len(shares.file_rows),
                             shares._get_details_facts([inner_path], [], [])[0]]  # pylint: disable=protected-access

        # The same given twice to the same user is one access, the longest; what was used is none
        now = int(myshares_module.GLib.get_real_time() / 1000000)
        database.set_path_mode(inner_path, PathMode.LOCKED)
        database.grant(inner_path, username="week", expires_at=now + 7 * DAY)
        results["expiry"] = [myshares_module._format_expiry(  # pylint: disable=protected-access
            database.get_grants(inner_path)[0])]
        database.grant(inner_path, username="week")
        database.grant(inner_path, username="used", single_use=True)
        database.use_grant("used", inner_path)
        shares.refresh()
        results["who"] = shares._describe_who(inner_path, database)[1]  # pylint: disable=protected-access
        results["expiry"] += [
            myshares_module._format_expiry(grant)  # pylint: disable=protected-access
            for grant in shares.access_people["week"]]

        # Until when comes first, and where it is last: that's what is cut when it doesn't fit
        shares.show_access(("person", "week"))
        thing_row = shares.person_content.get_first_child().get_last_child().get_first_child()
        results["thing"] = thing_row.get_first_child().get_next_sibling().get_last_child().get_text()

        # What you're writing in a group stays when the pane is filled again
        group_id = database.create_group("Writing")
        database.set_path_mode(os.path.dirname(inner_path), PathMode.LOCKED)
        shares.refresh()
        shares.show_groups(group_id)
        shares.group_member_entry.set_text("some")
        shares.refresh_details()
        results["group-writing"] = [shares.group_member_entry.get_text()]
        shares.group_member_entry.set_text("somebody")
        shares.group_member_entry.emit("activate")
        results["group-writing"] += [shares.group_member_entry.get_text(), database.get_group_members(group_id)]

        # A folder you already share isn't added again: it says so, and takes you to it
        new_path = os.path.join(parent_folder_path, "Brand new")
        os.makedirs(new_path, exist_ok=True)
        results["again"] = []

        with patch.object(myshares_module, "OptionDialog") as dialog, \
                patch.object(type(core.shares), "rescan_shares"):
            for folder_paths in ([inner_path], [music_path], [inner_path, music_path], [inner_path, new_path]):
                shares.open_folder(music_path)
                num_shared = len(core.shares.get_shared_folders()[0])
                shares._add_shared_folders(folder_paths)  # pylint: disable=protected-access
                options = dialog.call_args.kwargs
                results["again"].append([
                    len(core.shares.get_shared_folders()[0]) - num_shared, options["title"], options["message"],
                    [response for response, _label in options["buttons"]], os.path.basename(shares.current_folder)])
                options["callback"]()
                results["again"][-1].append(shares.current_folder == folder_paths[0])

            # One that contains a folder you share: once you say yes, the one inside isn't apart any more
            outer_path = os.path.join(parent_folder_path, "Outer")
            apart_path = os.path.join(outer_path, "Apart")
            os.makedirs(apart_path, exist_ok=True)
            core.shares.add_share(apart_path)
            results["contains"] = []
            shares._add_shared_folders([outer_path])  # pylint: disable=protected-access
            options = dialog.call_args.kwargs
            results["contains"] += [
                options["title"], options["message"], [label for _response, label in options["buttons"]]]

            for answer in (None, options["callback"]):
                if answer is not None:
                    answer()

                shared_paths = [share[1] for share in core.shares.get_shared_folders()[0]]
                results["contains"].append([path in shared_paths for path in (outer_path, apart_path)])

            # The same in the assistant of the first time, where the list is right there
            from pynicotine.gtkgui.sdwizard import SouldiggerWizard  # pylint: disable=import-outside-toplevel
            wizard = SouldiggerWizard(window.application)
            results["again-wizard"] = []

            for name in ("Newer", "Newer"):
                num_shared = len(core.shares.get_shared_folders()[0])
                folder_path = os.path.join(parent_folder_path, name)
                os.makedirs(folder_path, exist_ok=True)
                wizard.on_add_share_selected([inner_path, folder_path], None)
                options = dialog.call_args.kwargs
                results["again-wizard"].append([
                    len(core.shares.get_shared_folders()[0]) - num_shared, options["title"],
                    [response for response, _label in options["buttons"]]])

        # A folder you stop sharing goes away at once, not when the scan ends
        with patch.object(myshares_module, "OptionDialog") as dialog, \
                patch.object(type(core.shares), "rescan_shares"):
            shares.on_stop_sharing_action(None, GLib.Variant("s", music_path))
            dialog.call_args.kwargs["callback"]()

        results["stopped"] = [music_path in shares.root_paths, len(shares.folder_paths)]

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def finish():
            try:
                run_steps(self)
                run_list_steps(self)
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
