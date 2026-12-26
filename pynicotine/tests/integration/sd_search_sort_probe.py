# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, searches, and sorts the results by each column in both directions: with the list grouped and not,
while more results arrive, and after building the list again. Writes the rows on screen as JSON. Run by
test_sd_search_sort.py; also useful by hand: python3 sd_search_sort_probe.py out.json [args]."""

import gc
import json
import os
import sys
import types


# (user, speed, folder, [(file, size, length, attributes)])
FIRST_ANSWERS = (
    ("anna", 900, "Gumbo Band - Blue", (
        ("01 Papa Gumbo.flac", 30, 200, {"sample_rate": 44100, "bit_depth": 16}),
        ("02 Papa Gumbo Long.flac", 90, 600, {"sample_rate": 44100, "bit_depth": 16}))),
    ("berta", 800, "Gumbo Band - Red", (
        ("01 Papa Gumbo.mp3", 10, 100, {"bitrate": 320}),)),
    ("carla", 700, "Gumbo Band - Unknown", (
        ("01 Papa Gumbo.mp3", 20, None, {}),)),
    ("dora", 600, "Gumbo Band - Hires", (
        ("01 Papa Gumbo.flac", 200, 300, {"sample_rate": 96000, "bit_depth": 24}),)),
    # The same album from two people: one row with two folders
    ("emma", 500, "Gumbo Band - Shared (1999)", (
        ("01 Papa Gumbo.mp3", 50, 400, {"bitrate": 192}), ("02 Papa Gumbo.mp3", 50, 410, {"bitrate": 192}),
        ("03 Papa Gumbo.mp3", 50, 420, {"bitrate": 192}))),
    ("fina", 400, "Gumbo Band - Shared (1999)", (
        ("01 Papa Gumbo.mp3", 50, 402, {"bitrate": 192}), ("02 Papa Gumbo.mp3", 50, 410, {"bitrate": 192}),
        ("03 Papa Gumbo.mp3", 50, 421, {"bitrate": 192})))
)
LATE_ANSWERS = (
    ("gina", 950, "Gumbo Band - Late", (
        ("01 Papa Gumbo.mp3", 5, 150, {"bitrate": 128}), ("02 Papa Gumbo.mp3", 5, 50, {"bitrate": 128}))),
)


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

    def answer(page, token, answers):

        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

        for username, speed, folder, files in answers:
            page.file_search_response(types.SimpleNamespace(
                username=username, token=token, slot_available=True, upload_speed=speed * 1000,
                num_queued_uploads=0, private_files=[], unknown=None, addr=types.SimpleNamespace(ip="1.2.3.4"),
                public_files=[SharedFile(1, f"@@x\\Music\\{folder}\\{name}", size * 1_000_000, None,
                                         FileAttributes(length=length, **attributes))
                              for name, size, length, attributes in files]))

    def get_rows(view):
        """[level, user, file name] of each row, as on screen."""

        rows = []

        for index in range(view.view_model.get_n_items()):
            item = view.view_model.get_item(index)
            row = item.get_item()
            rows.append([item.get_depth(), view.get_row_value(row, "user"), view.get_row_value(row, "filename")])

        return rows

    def sort(view, column_id, sort_type):
        columns = view.widget.get_columns()
        view.widget.sort_by_column(
            next(column for column in columns if column.get_id() == column_id), sort_type)

    def sort_every_way(view, prefix):

        for column_id in ("filename", "size", "quality", "length", "speed"):
            for name, sort_type in (("up", Gtk.SortType.ASCENDING), ("down", Gtk.SortType.DESCENDING)):
                sort(view, column_id, sort_type)
                yield 100
                results[f"{prefix}_{column_id}_{name}"] = get_rows(view)

    def steps(window):

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel

        core.search.do_search("papa gumbo", SearchMode.GLOBAL)
        token = core.search._token  # pylint: disable=protected-access
        page = window.search.pages.get(token)
        view = page.tree_view
        answer(page, token, FIRST_ANSWERS)
        window.change_main_page(window.search_page)
        window.search.set_current_page(page.container)
        yield 1500

        results["length_texts"] = [
            [bool(view.get_row_value(row, "filename")), page.get_length_text(view, row)]
            for row in view.iterators.values()]
        yield from sort_every_way(view, "grouped")

        # More results while the list is sorted by a column
        sort(view, "length", Gtk.SortType.ASCENDING)
        answer(page, token, LATE_ANSWERS)
        yield 1500
        results["late"] = get_rows(view)

        page._sd_apply_filters()  # pylint: disable=protected-access
        yield 500
        results["rebuilt"] = get_rows(view)

        config.sections["searches"]["group_searches"] = "ungrouped"
        page.grouping_mode = "ungrouped"
        page._sd_apply_filters()  # pylint: disable=protected-access
        yield 500
        yield from sort_every_way(view, "flat")

        from pynicotine.gtkgui.widgets.columnview import _Cell  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.sdsearchtab import SearchTabLabel  # pylint: disable=import-outside-toplevel

        # Whatever others call their files, the order never contradicts itself
        compare = type(view)._compare_values  # pylint: disable=protected-access
        names = ["B", "b", "a10", "a9", "a", "Z1", "z", "10\u00b2 x", "2 x", "", "9" * 6000, "\u0663"]
        order = {(name_a, name_b): int(compare(name_a, name_b)) for name_a in names for name_b in names}
        results["contradictions"] = [
            [name_a[:9], name_b[:9]] for name_a in names for name_b in names
            if order[name_a, name_b] != -order[name_b, name_a]
            or any(order[name_a, name_b] < 0 and order[name_b, other] <= 0 <= order[name_a, other]
                   for other in names)
        ]

        # The tab of a very long search, before the row has had a chance to fit it
        results["long_tab"] = len(SearchTabLabel("w" * 600).label.get_text())

        # Closing it frees its cells: they and their widgets keep each other
        page.on_close()
        yield 1000
        gc.collect()
        results["cells_left"] = sum(isinstance(item, _Cell) and item.view is view for item in gc.get_objects())

    def run_steps(generator):

        try:
            delay = next(generator)

        except StopIteration:
            delay = None

        except Exception as error:  # pylint: disable=broad-except
            results["errors"].append(repr(error))
            delay = None

        if delay is not None:
            GLib.timeout_add(delay, run_steps, generator)
            return False

        with open(output_path, "w", encoding="utf-8") as file_handle:
            json.dump(results, file_handle)
        os._exit(0)  # pylint: disable=protected-access

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        GLib.timeout_add(2500, run_steps, steps(self))

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
