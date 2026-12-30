# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and shows one record, with its covers and a log, in each list that opens a record: Downloads,
Uploads, Search, the folders of a person and Download the folder. Writes, as JSON, the order of the files with the
default order and by size in both directions, and what the Quality of the record says. Run by test_sd_album_files.py;
also useful by hand: python3 sd_album_files_probe.py out.json [args]."""

import json
import os
import sys
import time
import types

FOLDER = "@@a\\Music\\The Band - Record (2001)"
FILES = [("cover.jpg", 900), ("10 - Ten.mp3", 700), ("Folder.jpg", 10), ("2 - Two.mp3", 800), ("rip.log", 5000)]
LONG_NAME = "A very long name " * 40


def get_names(view, column_id):
    """The files in the order they are shown."""

    names = []

    if hasattr(view, "view_model"):
        for position in range(view.view_model.get_n_items()):
            row = view.view_model.get_item(position).get_item()

            if row.parent is not None or not view.has_tree:
                names.append(view.get_row_value(row, column_id))

        return names

    def add_name(model, _path, iterator, *_args):
        if model.iter_depth(iterator):
            names.append(view.get_row_value(iterator, column_id))

    view.model.foreach(add_name)
    return names


def get_name_tooltips(view, column_id):
    """What shows under the pointer over the name of a file: when it fits, and when it's too long for its column."""

    texts = []
    tooltip = types.SimpleNamespace(set_text=texts.append)

    if hasattr(view, "view_model"):
        cell = None

        while cell is None:
            # The rows are drawn a moment after sorting them
            view.expand_all_rows()
            yield
            cell = next((cell for row in view.iterators.values() if row.parent is not None or not view.has_tree
                         for cell in tuple(row.cells) if cell.column_id == column_id), None)

        # Not the names of the record: next to "Downloaded" they may not fit
        for name in ("A", LONG_NAME):
            cell.label.set_text(name)
            yield
            texts.append(f"{name[:1]}{len(name)}:")
            view.on_cell_tooltip(None, 0, 0, False, tooltip, cell)

        cell.update()
        return texts

    column = next(column for column in view.widget.get_columns() if column.id == column_id)
    iterator = next(row.iter for row in view.model if not view.model.iter_has_child(row.iter)) \
        if view.model.iter_n_children() and not view.model.iter_has_child(view.model.get_iter_first()) \
        else view.model.iter_children(view.model.get_iter_first())
    path = view.model.get_path(iterator)
    column_index = view._column_ids[column_id]  # pylint: disable=protected-access
    name = view.model.get_value(iterator, column_index)

    for text in (name, LONG_NAME):
        view.model.set_value(iterator, column_index, text)
        texts.append(view._is_cell_cut(iterator, path, column))  # pylint: disable=protected-access

    view.model.set_value(iterator, column_index, name)
    yield
    return texts


def show_finished_again(window, results):
    """Someone asks again for a small file they already had: it finishes before its album row notices. The albums go
    by when they finished, and the files of the one you open, under it."""

    # pylint: disable=import-outside-toplevel
    from pynicotine.core import core
    from pynicotine.transfers import Transfer
    from pynicotine.transfers import TransferStatus

    for page, component, tab in (
        (window.downloads, core.downloads, window.downloads_page),
        (window.uploads, core.uploads, window.uploads_page)
    ):
        window.change_main_page(tab)
        view = page.tree_view
        component.transfers.clear()
        view.clear()
        page.clear_model()
        transfers = {}

        for hours in (5, 4, 3, 2):
            virtual_path = f"Music\\{hours} hours\\{hours}.mp3"
            transfer = Transfer(
                username="someone", virtual_path=virtual_path, folder_path=f"/tmp/{hours}", size=1000,
                status=TransferStatus.FINISHED, current_byte_offset=1000)
            transfers[hours] = component.transfers["someone" + virtual_path] = transfer
            page.get_database().add_transfer(
                page.type[:-4], "someone", virtual_path, "done", finished_at=int(time.time()) - hours * 3600)

        page._finished_cache = None  # pylint: disable=protected-access
        page.transfer_list = component.transfers.values()
        page.update_model()

        # Until everything is sorted and at rest
        for _ in range(8):
            yield

        view.collapse_all_rows()
        again = transfers[5]
        again.start_time = time.monotonic()
        again.status = TransferStatus.TRANSFERRING
        again.time_elapsed = 0.1
        again.current_byte_offset = 500
        page.update_model(again)
        yield
        again.status = TransferStatus.FINISHED
        again.time_elapsed = 0.4
        again.current_byte_offset = 1000
        page.update_model(again)

        for _ in range(8):
            yield

        view.collapse_all_rows()

        for row in tuple(view.iterators.values()):
            if row.parent is None and view.get_row_value(row, "transfer_data").folder_path.endswith("3 hours"):
                view.expand_row(row)

        yield
        results[f"{page.type} finished again"] = [
            view.get_row_value(row, "transfer_data").virtual_path if row.parent is not None
            else view.get_row_value(row, "transfer_data").folder_path.rpartition("\\")[2]
            for row in (view.view_model.get_item(position).get_item()
                        for position in range(view.view_model.get_n_items()))]


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def sort_by_size(view, sort_type):

        if hasattr(view, "view_model"):
            columns = view.widget.get_columns()
            column = next(column for column in columns if column.get_id() == "size")
            view.widget.sort_by_column(column, sort_type)
            return

        view.model.set_sort_column_id(view._column_ids["size_data"], sort_type)  # pylint: disable=protected-access

    def add_orders(name, view, column_id):

        orders = [get_names(view, column_id)]

        for sort_type in (Gtk.SortType.ASCENDING, Gtk.SortType.DESCENDING):
            sort_by_size(view, sort_type)
            yield
            orders.append(get_names(view, column_id))

        results[name] = orders
        results[f"{name} tooltips"] = yield from get_name_tooltips(view, column_id)

    def format_albums():
        """Songs with different qualities, whose best one isn't that of the album."""

        # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.columnview import format_album_quality
        from pynicotine.sdsongs import get_album_quality
        from pynicotine.slskmessages import FileAttributes

        results["mixed"] = [
            format_album_quality(get_album_quality([
                (f"{number}.{extension}", FileAttributes(**attributes)) for number, attributes in enumerate(songs)]))
            for extension, *songs in (
                ("flac", {"bit_depth": 16, "sample_rate": 44100}, {"bit_depth": 24, "sample_rate": 96000}),
                ("flac", {"bit_depth": 24, "sample_rate": 44100}, {"bit_depth": 24, "sample_rate": 96000}),
                ("flac", {"bit_depth": 24, "sample_rate": 44100}, {"bitrate": 900}),
                ("mp3", {"bitrate": 245, "vbr": 1}, {"bitrate": 251, "vbr": 1}),
                ("mp3", {"bitrate": 245, "vbr": 1}, {"bitrate": 320})
            )]

    def show_transfers(window):

        # pylint: disable=import-outside-toplevel
        from pynicotine.core import core
        from pynicotine.slskmessages import FileAttributes
        from pynicotine.gtkgui.widgets.theme import set_dark_mode
        from pynicotine.transfers import Transfer
        from pynicotine.transfers import TransferStatus

        for page, component, tab in (
            (window.downloads, core.downloads, window.downloads_page),
            (window.uploads, core.uploads, window.uploads_page)
        ):
            window.change_main_page(tab)
            yield

            for basename, size in FILES:
                virtual_path = f"{FOLDER}\\{basename}"
                transfer = Transfer(
                    username="someone", virtual_path=virtual_path, folder_path="/tmp/Record", size=size,
                    status=TransferStatus.FINISHED, current_byte_offset=size,
                    file_attributes=FileAttributes(bitrate=320 if basename == "2 - Two.mp3" else None))
                component.transfers["someone" + virtual_path] = transfer
                page.transfer_list = component.transfers.values()
                page.update_model(transfer)

            yield
            page.tree_view.expand_all_rows()
            yield
            # Uploads folds an album once when it finishes
            page.tree_view.expand_all_rows()
            yield

            view = page.tree_view
            album = next(row for row in view.iterators.values() if row.parent is None)
            results[f"{page.type} partial"] = [
                page.get_quality_markup(view, album),
                page._get_quality_tooltip(view, album)]  # pylint: disable=protected-access

            # The quality of the other song arrives later
            component.transfers[f"someone{FOLDER}\\10 - Ten.mp3"].file_attributes = FileAttributes(bitrate=192)
            page.update_model(component.transfers[f"someone{FOLDER}\\10 - Ten.mp3"])
            results[f"{page.type} quality"] = [
                page.get_quality_markup(view, album),
                page._get_quality_tooltip(view, album)]  # pylint: disable=protected-access
            results[f"{page.type} qualities"] = sorted(
                view.get_row_value(row, "quality") for row in view.iterators.values() if row.parent is not None)
            yield from add_orders(page.type, view, "filename")

        # A colour written in the text of a row follows the theme with the window open
        failed = component.transfers[f"someone{FOLDER}\\10 - Ten.mp3"]
        failed.status = "File not shared."
        page.update_model(failed)

        for is_dark in (True, False):
            set_dark_mode(is_dark)
            yield
            results["dark status" if is_dark else "light status"] = [
                cell.label.get_label() for row in view.iterators.values() for cell in tuple(row.cells)
                if cell.column_id == "status" and "foreground" in cell.label.get_label()]

    def show_order(window):
        yield from show_finished_again(window, results)

    def show_search(window):

        # pylint: disable=import-outside-toplevel
        from pynicotine.config import config
        from pynicotine.core import core
        from pynicotine.search import SearchMode
        from pynicotine.slskmessages import FileAttributes
        from pynicotine.slskmessages import SharedFile

        config.sections["searches"]["sd_music_only"] = False
        core.search.do_search("the band", SearchMode.GLOBAL)
        token = core.search._token  # pylint: disable=protected-access
        page = window.search.pages[token]
        page.file_search_response(types.SimpleNamespace(
            username="someone", token=token, slot_available=True, upload_speed=500000, num_queued_uploads=0,
            public_files=[SharedFile(1, f"{FOLDER}\\{basename}", size, None, FileAttributes(
                bitrate=320 if basename == "2 - Two.mp3" else None))
                          for basename, size in FILES],
            private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))
        window.change_main_page(window.search_page)
        window.search.set_current_page(page.container)
        yield
        page.tree_view.expand_all_rows()
        yield
        # Built again, as after a filter
        page.clear_model()
        page.update_model()
        yield
        page.tree_view.expand_all_rows()
        yield
        folder = next(row for row in page.tree_view.iterators.values()
                      if page.get_row_quality(row, page.tree_view.get_row_value(row, "file_data")) is not None)
        results["search partial"] = [
            page.get_quality_text(page.tree_view, folder), page.on_quality_tooltip(page.tree_view, folder)]
        yield from add_orders("search", page.tree_view, "filename")
        results["search"] = [[name for name in order if name] for order in results["search"]]

    def show_folders(window):

        from pynicotine import slskmessages  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.events import events  # pylint: disable=import-outside-toplevel

        core.userbrowse.browse_user("someone")
        response = slskmessages.SharedFileListResponse(public_folders=[(FOLDER, [
            slskmessages.SharedFile(1, basename, size, None, slskmessages.FileAttributes())
            for basename, size in FILES])], private_folders=[])
        response.username = "someone"
        events.emit("shared-file-list-response", response)
        yield
        page = window.userbrowse.pages["someone"]
        window.change_main_page(window.userbrowse_page)
        page.set_active_folder(FOLDER)
        yield
        yield from add_orders("folders", page.file_list_view, "filename")

    def show_dialog(window):

        from pynicotine.gtkgui.dialogs.download import Download  # pylint: disable=import-outside-toplevel

        dialog = Download(window.application)
        dialog.update_files([("someone", f"{FOLDER}\\{basename}", size, None, True, FOLDER)
                             for basename, size in FILES], partial_files=False)
        dialog.present()
        yield
        results["dialog"] = [(file.number, file.title) for file in dialog.list_store]

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def run_steps():

            format_albums()

            for step in (show_transfers, show_order, show_search, show_folders, show_dialog):
                try:
                    yield from step(self)
                except Exception as error:  # pylint: disable=broad-except
                    results["errors"].append(f"{step.__name__}: {error!r}")

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)
            os._exit(0)  # pylint: disable=protected-access

        steps = run_steps()
        GLib.timeout_add(2500, lambda: GLib.timeout_add(400, lambda: next(steps, True) is None) and False)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
