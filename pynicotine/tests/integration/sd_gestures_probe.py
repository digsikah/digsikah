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

            for step in (try_transfers, try_shares, try_room, try_discover, try_search):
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
