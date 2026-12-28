# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, searches, and gets results from two people: the second sends, in one message, many folders that
make up albums (the same disc in two folders of theirs). Each file can then take three rows (the album, its folder
and itself), and the ids saved for the message ran out: two rows shared one id and the program closed. Then more
people answer once the list no longer moves by itself. Writes, as JSON, the error if there is one, how many rows the
list has, how many show a flag, the counts shown before and after "Show new results", and how the list changes when a
filter is clicked. Run by test_sd_search_rows.py; also useful by
hand: python3 sd_search_rows_probe.py out.json [args]."""

import json
import os
import sys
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

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        window = self

        def search_and_answer():
            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel

            core.search.do_search("papa gumbo", SearchMode.GLOBAL)
            token = core.search._token  # pylint: disable=protected-access
            page = window.search.pages.get(token)

            def answer(username, folders):
                files = [
                    SharedFile(1, f"{folder}\\{number:02d} - Papa Gumbo.flac", 30_000_000 + number, None,
                               FileAttributes(length=200 + number, sample_rate=44100, bit_depth=16))
                    for folder in folders for number in range(1, 2)
                ]
                msg = types.SimpleNamespace(
                    username=username, token=token, slot_available=True, upload_speed=500000,
                    num_queued_uploads=0, public_files=files, private_files=[],
                    addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None)
                page.file_search_response(msg)

            try:
                answer("first", ["@@a\\Music\\Single Artist - Lone Record (2001)"])
                # Each disc twice (a copy in another folder): every folder joins an album row
                answer("second", [f"@@b\\{place}\\Papa Gumbo Band - Record {disc} (19{70 + disc})"
                                  for disc in range(40) for place in ("Music", "Backup")])
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            try:
                view = page.tree_view
                results["files"] = sum(1 for iterator in view.iterators.values()
                                       if view.get_row_value(iterator, "filename"))
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            results["albums"] = len(page.sd_album_rows)

            def get_counts():
                return {
                    "tab": window.search.tab_labels[page.container].get_text(),
                    "summary": page.sd_summary_label.get_text(),
                    "in_list": page.num_results_visible
                }

            try:
                page._on_start_holding()  # pylint: disable=protected-access

                for username in ("third", "fourth", "third"):
                    answer(username, [f"@@c\\Music\\Papa Gumbo Band - Late {disc}" for disc in range(10)])

                results["held"] = get_counts()
                page.on_show_new_results()
                results["shown"] = get_counts()
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            window.change_main_page(window.search_page)
            window.search.set_current_page(page.container)
            GLib.timeout_add(1500, count_flags, page)

        def count_flags(page):
            """How many user rows on screen show a flag: as the program starts, with the option on, and off again."""

            from pynicotine.config import config  # pylint: disable=import-outside-toplevel

            view = page.tree_view

            def get_num_flags():
                return sum(cell.start_image.get_visible() for row in view.iterators.values() for cell in row.cells
                           if cell.start_image is not None)

            results["flags"] = [get_num_flags()]

            for show in (True, False):
                config.sections["searches"]["sd_show_flags"] = show
                view.update_cells()
                results["flags"].append(get_num_flags())

            # A filter that changes nothing in this list: the same rows, built again
            results["rows_before_filter"] = get_names(view)
            view.widget.get_vadjustment().set_value(400)
            changes = []
            view.view_model.connect("items-changed", lambda *_args: changes.append(True))
            page.filter_slot_available_button.set_active(not page.filter_slot_available_button.get_active())
            results["changes_in_click"] = len(changes)
            GLib.timeout_add(1500, check_filtered, page, changes)

        def get_names(view):

            rows = [view.view_model.get_item(index).get_item() for index in range(view.view_model.get_n_items())]
            return [[view.get_row_value(row, column_id) for column_id in ("user", "folder", "filename")]
                    for row in rows]

        def search_for_a_book():
            """What the empty page says while files that aren't music arrive, with another filter too, after its
            button, and when there's a song that another filter hides."""

            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

            core.search.do_search("some book", SearchMode.GLOBAL)
            token = core.search._token  # pylint: disable=protected-access
            page = window.search.pages[token]
            texts = []

            def answer(username, basenames, slot_available=True):
                page.file_search_response(types.SimpleNamespace(
                    username=username, token=token, slot_available=slot_available, upload_speed=500000,
                    num_queued_uploads=0 if slot_available else 5, private_files=[], unknown=None,
                    public_files=[SharedFile(1, f"@@d\\Some Book\\{basename}", 1000, None, FileAttributes())
                                  for basename in basenames], addr=types.SimpleNamespace(ip="1.2.3.4")))
                note()

            def note():
                state = page.sd_state
                texts.append([state.title.get_text(), state.button.get_label(), page.num_results_visible])

            answer("reader", ["some book.epub"])
            answer("other", ["some book.pdf", "cover.jpg"], slot_available=False)
            page.filter_slot_available_button.set_active(True)
            page._sd_apply_filters()  # pylint: disable=protected-access
            note()
            page.on_show_other_files()
            page._sd_apply_filters()  # pylint: disable=protected-access
            texts.append([page.sd_chips["music_only"].get_active(), page.filter_slot_available_button.get_active(),
                          page.num_results_visible])
            page.sd_chips["music_only"].set_active(True)
            page._sd_apply_filters()  # pylint: disable=protected-access
            answer("listener", ["some book.mp3"], slot_available=False)
            return texts

        def search_with_accents():
            """Someone with names written both ways answers twice: files in the list, and songs of the shared folder."""

            from pynicotine.core import core  # pylint: disable=import-outside-toplevel
            from pynicotine.search import SearchMode  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
            from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

            core.search.do_search("Sigur Rós", SearchMode.GLOBAL)
            token = core.search._token  # pylint: disable=protected-access
            page = window.search.pages[token]
            counts = []

            for paths in (["Sigur Rós - Takk\\1 Takk.mp3", "Music\\Sigur Rós - Glósóli.mp3"],
                          ["Sigur Rós - Takk\\1 Takk.mp3", "Music\\Sigur Ros - Hoppipolla.mp3",
                           "Sigur Ros - Von\\1 Von.mp3", "Something else\\1.mp3"],
                          ["Sigur Ros - Von\\1 Von.mp3"]):
                page.file_search_response(types.SimpleNamespace(
                    username="someone", token=token, slot_available=True, upload_speed=500000, num_queued_uploads=0,
                    private_files=[], unknown=None, addr=types.SimpleNamespace(ip="1.2.3.4"),
                    public_files=[SharedFile(1, f"@@d\\{path}", 1000, None, FileAttributes()) for path in paths]))
                counts.append([page.num_results_found, page.num_results_visible, len(page.folders)])

            return counts

        def check_filtered(page, changes):

            view = page.tree_view
            results["filtered_rows"] = get_names(view)
            results["changes"] = len(changes)
            results["scroll"] = view.widget.get_vadjustment().get_value()

            # Without presort(), GTK sorts the rows by itself
            view.presort = lambda: None
            page._sd_apply_filters()  # pylint: disable=protected-access
            view._finish_reveal()  # pylint: disable=protected-access
            results["rows_sorted_by_gtk"] = get_names(view)

            try:
                results["other_files"] = search_for_a_book()
                results["accents"] = search_with_accents()
            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)
            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, search_and_answer)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
