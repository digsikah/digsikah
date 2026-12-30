# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and does the same with a double click, Enter and the menu key in several lists, writing what
happened as JSON. Run by test_sd_gestures.py; also useful by hand: python3 sd_gestures_probe.py out.json music_folder
[args]."""

import json
import os
import sys
import types

FOLDER = "Music\\The Band\\Record (1999)"


def main():

    output_path, music_folder_path = sys.argv[1:3]
    sys.argv = ["souldigger"] + sys.argv[3:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": [], "opened": []}
    original_init = mainwindow.MainWindow.__init__

    def get_items(model):
        """[label, shortcut] of each item, and "-" between sections."""

        items = []

        for index in range(model.get_n_items()):
            section = model.get_item_link(index, "section")

            if section is not None:
                items += (["-"] if items else []) + get_items(section)
                continue

            values = [model.get_item_attribute_value(index, name, GLib.VariantType("s")) for name in ("label", "accel")]
            items.append([value.get_string() if value is not None else None for value in values])

        return items

    def get_open_menu(widget):

        if isinstance(widget, Gtk.PopoverMenu) and widget.get_visible():
            return widget

        child = widget.get_first_child()

        while child is not None:
            menu = get_open_menu(child)

            if menu is not None:
                return menu

            child = child.get_next_sibling()

        return None

    def press_menu_key(window, name):

        from pynicotine.gtkgui.widgets.popupmenu import popup_focused_menu  # pylint: disable=import-outside-toplevel

        was_opened = popup_focused_menu(window.widget)
        menu = get_open_menu(window.widget)
        results[name] = [was_opened, get_items(menu.get_menu_model()) if menu is not None else None]

        if menu is not None:
            menu.popdown()

    def try_transfers(window):

        # pylint: disable=import-outside-toplevel
        from pynicotine.core import core
        from pynicotine.slskmessages import FileAttributes
        from pynicotine.transfers import Transfer
        from pynicotine.transfers import TransferStatus

        for page, component, tab, basename, status in (
            (window.downloads, core.downloads, window.downloads_page, "1 - One.mp3", TransferStatus.FINISHED),
            (window.downloads, core.downloads, window.downloads_page, "3 - Three.mp3", TransferStatus.PAUSED),
            (window.uploads, core.uploads, window.uploads_page, "1 - One.mp3", TransferStatus.FINISHED)
        ):
            window.change_main_page(tab)
            yield
            virtual_path = f"{FOLDER}\\{basename}"
            transfer = Transfer(
                username="someone", virtual_path=virtual_path, folder_path=music_folder_path, size=10,
                status=status, file_attributes=FileAttributes())
            component.transfers["someone" + virtual_path] = transfer
            page.transfer_list = component.transfers.values()
            page.update_model(transfer)
            yield
            view = page.tree_view
            view.expand_all_rows()
            yield

            name = f"{page.type} {status}"
            results["opened"].clear()
            view.unselect_all_rows()
            view.select_row(transfer.iterator)
            page.on_popup_menu(page.popup_menu, None)
            results[f"{name} menu"] = get_items(page.popup_menu.model)
            page.on_row_activated(view, transfer.iterator, None)
            results[f"{name} opened"] = list(results["opened"])

            view.selection.unselect_all()
            view.selection.select_item(0, True)
            page.on_popup_menu(page.popup_menu, None)
            results[f"{name} album menu"] = get_items(page.popup_menu.model)

    def try_show_in_shares(window):
        """From Uploads, Downloads and History to the song in Shared folders, and back."""

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        chrome, shares = window.sd_chrome, window.myshares
        label = "Show in Shared folders"

        def get_place():
            rows = shares.file_rows
            selected = [row["name"] for index, row in enumerate(rows) if shares.file_selection.is_selected(index)]
            return [window.current_page_id, os.path.relpath(shares.current_folder, music_folder_path), selected]

        for page, tab in ((window.uploads, window.uploads_page), (window.downloads, window.downloads_page)):
            window.change_main_page(tab)
            yield
            view = page.tree_view
            view.expand_all_rows()
            yield
            transfer = next(transfer for transfer in page.transfer_list if transfer.status == "Finished")
            folder_path = transfer.folder_path

            for name, new_folder_path in (
                ("shared", os.path.join(music_folder_path, "Record")),
                ("gone", os.path.join(music_folder_path, "Gone")),
                ("outside", os.path.dirname(music_folder_path))
            ):
                transfer.folder_path = new_folder_path

                if page.type == "download":
                    page.get_selected_paths = lambda path=new_folder_path: [os.path.join(path, "1 - One.mp3")]

                view.unselect_all_rows()
                view.select_row(transfer.iterator)
                page.on_popup_menu(page.popup_menu, None)
                action = page.popup_menu.actions[label]
                states = results.setdefault(f"{page.type} show", {})
                states[name] = [action.get_enabled()]

                if not action.get_enabled():
                    continue

                action.activate(None)
                yield
                yield
                states[name].append(get_place() if window.current_page_id == "myshares" else window.current_page_id)

                if window.current_page_id == "myshares":
                    chrome.on_back_shortcut()
                    yield
                    states[name].append(window.current_page_id)

            transfer.folder_path = folder_path

            if page.type == "download":
                del page.get_selected_paths

        core.souldigger.db.add_transfer("up", "someone", "Music\\Record\\1 - One.mp3", "done", size=10)
        core.souldigger.db.add_transfer("up", "someone", "Old\\Record\\1 - One.mp3", "done", size=10)
        window.sd_users.show_own_profile("history")
        own_profile = window.sd_users.own_profile
        own_profile.show("history", direction="up")
        yield
        history = own_profile.history_list
        found = results["history show"] = []

        for position in range(history.tree_model.get_n_items()):
            tree_row = history.tree_model.get_item(position)
            path = tree_row.get_item().rows[0]["virtual_path"]
            menu = history._create_row_menu(tree_row)  # pylint: disable=protected-access
            labels = [item[0] for item in get_items(menu)]
            found.append([path, label in labels])

        found.sort()
        tree_row = next(history.tree_model.get_item(position) for position in range(len(found))
                        if history.tree_model.get_item(position).get_item().rows[0]["virtual_path"].startswith("Music"))
        history._create_row_menu(tree_row)  # pylint: disable=protected-access
        history.activate_action("sdhistory.show-shares", None)
        yield
        yield
        found.append(get_place())
        chrome.on_back_shortcut()
        yield
        found.append([own_profile.page_id, own_profile.widget.get_mapped()])
        window.sd_users.hide_own_profile()
        yield

    def try_go_to_album(window):
        """From Downloads, History and Activity to the album in your collection, and back."""

        # pylint: disable=import-outside-toplevel,protected-access
        from pynicotine.core import core
        from pynicotine.sdcollectionitems import create_items
        from pynicotine.sdstats import FileTags

        chrome, own_profile, page = window.sd_chrome, window.sd_users.own_profile, window.downloads
        folder_path = os.path.join(music_folder_path, "Record")
        file_paths = [os.path.join(folder_path, name) for name in ("1 - One.mp3", "2 - Two.mp3")]
        items = create_items([(folder_path, file_paths)], [], {
            file_path: FileTags("Dub", "The Band", "Record", None, 1999) for file_path in file_paths}, {})
        own_profile.get_collection = lambda *_args: {"items": items}
        found = results["go to album"] = {}

        def check(name, go):
            go()
            yield
            yield
            found[name] = [own_profile.page_id, own_profile.widget.get_mapped()]
            chrome.on_back_shortcut()
            yield
            yield

        window.change_main_page(window.downloads_page)
        yield
        transfer = next(transfer for transfer in page.transfer_list if transfer.status == "Finished")
        page.tree_view.unselect_all_rows()
        page.tree_view.select_row(transfer.iterator)
        action = page.popup_menu.actions["Go to album"]
        states = []

        for path in (os.path.join(music_folder_path, "Other", "1 - One.mp3"), file_paths[0]):
            page.get_selected_paths = lambda path=path: [path]
            page.on_popup_menu(page.popup_menu, None)
            states.append(action.get_enabled())

        yield from check("downloads", lambda: action.activate(None))
        found["downloads"] += [window.current_page_id, own_profile.widget.get_mapped(), states]
        del page.get_selected_paths

        core.souldigger.db.add_transfer("down", "someone", "x\\1 - One.mp3", "done", local_path=file_paths[0], size=10)
        window.sd_users.show_own_profile("history")
        own_profile.show("history", direction="down")
        yield
        history = own_profile.history_list
        history._create_row_menu(history.tree_model.get_item(0))
        yield from check("history", lambda: history.activate_action("sdhistory.album", None))
        found["history"].append(own_profile.page_id)

        core.activity.add("done", path=folder_path, num_songs=2, is_album=True, title="Record")
        chrome.bell.show_page()
        yield
        activity = chrome.bell.page
        row = next(iter(activity._get_rows()))
        found["activity menu"] = [activity._popup_album_menu(row, path, 0, 0)
                                  for path in (music_folder_path, folder_path)]
        yield from check("activity", lambda: row.activate_action("sdactivity.album", None))
        found["activity"].append(activity.widget.get_mapped())
        del own_profile.get_collection
        chrome.hide_settings()
        yield

    def try_shares(window):

        shares = window.myshares
        window.change_main_page(window.myshares_ui.page)
        shares.refresh()
        yield

        with open(os.path.join(music_folder_path, "notes.txt"), "w", encoding="utf-8"):
            pass  # a second row

        shares.open_folder(music_folder_path)
        yield
        yield
        position = next(index for index, row in enumerate(shares.file_rows) if row["name"] == "1 - One.mp3")
        results["opened"].clear()
        shares.file_view.emit("activate", position)
        results["shares opened"] = list(results["opened"])

        shares.file_view.scroll_to(position, None, Gtk.ListScrollFlags.FOCUS | Gtk.ListScrollFlags.SELECT, None)
        shares.file_view.grab_focus()
        yield
        press_menu_key(window, "shares key")
        yield

        # With no ticks a row is picked alone; with one, the box of the header says so and Esc takes them all away
        checks = shares.file_checks

        def get_state():
            header = checks.header_check
            return [shares.file_selection.get_selection().get_size(),
                    sum(check.get_active() for check in checks.checks.values()),
                    "some" if header.get_inconsistent() else "all" if header.get_active() else "none"]

        shares.file_selection.select_item(position, True)
        results["shares ticks"] = [get_state()]
        checks.checks[position].activate()
        results["shares ticks"].append(get_state())
        checks.header_check.activate()
        results["shares ticks"].append(get_state())
        shares.refresh_files()
        yield
        results["shares ticks"].append(get_state())
        results["shares ticks kept"] = checks.is_marking
        checks.header_check.activate()
        results["shares ticks"].append(get_state())
        results["shares rows"] = len(shares.file_rows)

        # Ctrl or Shift + click on "Who can download it" only selects, as in the rest of the row
        results["shares who"] = []
        original, shares.show_access_panel = shares.show_access_panel, lambda: results["shares who"].append("access")
        cell = types.SimpleNamespace(sd_is_who=True)
        list_item = types.SimpleNamespace(get_position=lambda: position)

        for state in (Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType(0)):
            shares.file_selection.unselect_all()
            gesture = types.SimpleNamespace(get_widget=lambda: cell, get_current_event_state=lambda state=state: state)
            shares.on_who_cell_clicked(gesture, 1, 0, 0, list_item)
            yield
            results["shares who"].append(shares.file_selection.is_selected(position))

        shares.show_access_panel = original

    def try_room(window):

        from pynicotine.gtkgui.sdchat import create_room_menu  # pylint: disable=import-outside-toplevel

        sidebar = window.sd_chrome.chat_sidebar
        window.change_main_page(window.chatrooms_page)
        yield

        row = Gtk.ListBoxRow(child=Gtk.Label(label="Jazz"))
        row.sd_room = ("Jazz", False)
        row.sd_group, row.sd_search, row.sd_is_joined = "all", "jazz", False
        sidebar.directory_list.set_sort_func(None)
        sidebar.directory_list.set_filter_func(None)
        sidebar.directory_list.set_header_func(None)
        sidebar.directory_list.append(row)

        for name in ("room", "joined room"):
            sidebar._show_room_menu(row, 0, 0)  # pylint: disable=protected-access
            menu = get_open_menu(row)
            results[name] = get_items(menu.get_menu_model())
            menu.popdown()
            yield
            window.chatrooms.pages["Jazz"] = None

        results["conversation room"] = get_items(create_room_menu("Jazz"))
        del window.chatrooms.pages["Jazz"]

    def try_discover(window):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        window.sd_users.show_discover()
        yield
        page = window.sd_users.discover_page
        opened = []
        type(core.privatechat).show_user = lambda _self, username: opened.append(username)
        window.sd_chrome.chat_sidebar.narrow.show_detail = lambda: opened.append("shown in place of the list")
        row = Gtk.ListBoxRow()
        row.sd_username = "someone"

        for shows_detail in (True, False):
            page.show_columns(True, shows_detail)
            is_single_click = page.people_list.get_activate_on_single_click()
            page.on_person_activated(page.people_list, row)
            results.setdefault("discover", []).append([is_single_click, list(opened)])
            opened.clear()

        yield

    def try_search(window):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel

        core.search.do_search("the band", "global")
        yield
        page = next(iter(window.search.pages.values()))
        results["search menu"] = get_items(page.popup_menu.model)

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        # pylint: disable-next=import-outside-toplevel
        from pynicotine.gtkgui import sdopen, transfers, downloads, uploads

        def run_steps():

            sdopen.open_file = results["opened"].append
            sdopen._open_in_player = lambda *_args: False  # pylint: disable=protected-access

            for module in (transfers, downloads, uploads):
                module.open_folder = lambda *_args: results["opened"].append("folder")

            for step in (try_transfers, try_show_in_shares, try_go_to_album, try_shares, try_room, try_discover,
                         try_search):
                try:
                    yield from step(self)
                except Exception as error:  # pylint: disable=broad-except
                    import traceback  # pylint: disable=import-outside-toplevel
                    results["errors"].append(f"{step.__name__}: {error!r} {traceback.format_exc()[-400:]}")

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
