# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with files in Downloads, Uploads and Search, and writes, as JSON, how far each column title and its
texts are from the line on their left: at the start, with File narrower and with File wider. Run by
test_sd_column_lines.py; also useful by hand: python3 sd_column_lines_probe.py out.json [args]."""

import json
import os
import sys
import types

FILES = [("One", 900), ("Two", 5_200_000), ("Three", 29_300_000), ("Four", 1_040_000_000)]


def get_distances(view):
    """{column id: [distance from the line to the title, [distance from the line to each text]]}"""

    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel

    def find_label(widget):
        if isinstance(widget, Gtk.Label):
            return widget

        child = widget.get_first_child()

        while child is not None:
            label = find_label(child)

            if label is not None:
                return label

            child = child.get_next_sibling()

        return None

    def get_text_x(label):
        _success, bounds = label.compute_bounds(view.widget)
        return bounds.get_x() + label.get_layout_offsets()[0]

    titles = view._get_visible_titles()  # pylint: disable=protected-access
    distances = {}

    for index, (column, title) in enumerate(titles):
        if view._get_line_owner(titles, index) is None:  # pylint: disable=protected-access
            continue

        _success, bounds = title.compute_bounds(view.widget)
        _success, previous_bounds = titles[index - 1][1].compute_bounds(view.widget)
        line_x = (previous_bounds.get_x() + previous_bounds.get_width() + bounds.get_x()) / 2
        labels = [cell.label for row in view.iterators.values() for cell in row.cells
                  if cell.column_id == column.get_id() and isinstance(cell.label, Gtk.Label)]

        distances[column.get_id()] = [
            round(get_text_x(find_label(title)) - line_x),
            [round(get_text_x(label) - line_x) for label in labels if label.get_text() and label.get_mapped()]]

    return distances


def drag_first_line(view, offset):

    # pylint: disable=protected-access
    header = view._get_header()
    first_title, second_title = [title for _column, title in view._get_visible_titles()[:2]]
    _success, bounds = first_title.compute_bounds(header)
    _success, next_bounds = second_title.compute_bounds(header)
    line_x = (bounds.get_x() + bounds.get_width() + next_bounds.get_x()) / 2

    view.on_resize_begin(types.SimpleNamespace(set_state=lambda _state: None), line_x, 0)
    view.on_resize_update(None, offset, 0)
    view.on_resize_end()


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {}
    original_init = mainwindow.MainWindow.__init__

    def steps(window):
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel
        from pynicotine.transfers import Transfer  # pylint: disable=import-outside-toplevel
        from pynicotine.transfers import TransferStatus  # pylint: disable=import-outside-toplevel

        attributes = FileAttributes(length=200, sample_rate=44100, bit_depth=16)

        for transfers, view in ((core.downloads, window.downloads), (core.uploads, window.uploads)):
            for name, size in FILES:
                transfer = Transfer("someone", f"Music\\Record\\{name}.flac", "/tmp", size, attributes)
                transfer.status = TransferStatus.TRANSFERRING
                transfer.speed = size // 100 + 1
                transfers._append_transfer(transfer)  # pylint: disable=protected-access
                view.update_model(transfer)

        core.search.do_search("record", SearchMode.GLOBAL)
        token = core.search._token  # pylint: disable=protected-access
        page = window.search.pages.get(token)
        page.file_search_response(types.SimpleNamespace(
            username="someone", token=token, slot_available=True, upload_speed=500000, num_queued_uploads=0,
            public_files=[SharedFile(1, f"Music\\Record\\{name}.flac", size, None, attributes) for name, size in FILES],
            private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))

        for name, main_page, view in (
            ("downloads", window.downloads_page, window.downloads.tree_view),
            ("uploads", window.uploads_page, window.uploads.tree_view),
            ("search", window.search_page, page.tree_view)
        ):
            window.change_main_page(main_page)

            if name == "search":
                window.search.set_current_page(page.container)

            yield 1200
            view.expand_all_rows()
            yield 300
            results[name] = {"start": get_distances(view)}

            for state, offset in (("narrow_file", -150), ("wide_file", 220)):
                drag_first_line(view, offset)
                yield 300
                results[name][state] = get_distances(view)

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        generator = steps(self)

        def run_step():
            try:
                delay = next(generator)
            except StopIteration:
                with open(output_path, "w", encoding="utf-8") as file_handle:
                    json.dump(results, file_handle)
                os._exit(0)  # pylint: disable=protected-access
            except Exception as error:  # pylint: disable=broad-except
                print(repr(error), file=sys.stderr)
                os._exit(1)  # pylint: disable=protected-access

            GLib.timeout_add(delay, run_step)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(2000, run_step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
