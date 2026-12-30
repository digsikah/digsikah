# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Picks the albums you recommend in your profile, and writes, as JSON, what the dialog shows and what is saved. Run by
test_sd_album_picker.py."""

import json
import os
import sys
import traceback


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.config import config  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets import filechooser  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.window import Window  # pylint: disable=import-outside-toplevel
    from pynicotine.sdcollectionitems import CollectionItem  # pylint: disable=import-outside-toplevel

    original_init = mainwindow.MainWindow.__init__
    results = {}
    root = os.path.join(os.path.dirname(os.path.realpath(output_path)), "Music")

    def create_album(number):

        folder_path = os.path.join(root, str(number))
        discs = ("CD1", "CD2") if number == 7 else ("",)
        paths = tuple(os.path.join(folder_path, disc, "1.flac") for disc in discs)
        return CollectionItem(paths, folder_path, f"Album {number}", f"Artist {number:02}", False, 2000, "Jazz", number,
                              False, f"artist {number:02}", f"album {number} artist {number:02}")

    def steps(window):

        profile = window.sd_users.own_profile
        summary = {"items": ([create_album(number) for number in range(12)], []), "artists": {}, "song_titles": {}}
        whole = dict(summary)
        waiting = []

        def get_collection(on_read):

            if on_read is not None and "items" not in summary:
                waiting.append(on_read)

            return summary

        profile.get_collection = get_collection
        profile.refresh = lambda: None
        options = config.sections["souldigger"]
        config.sections["transfers"]["shared"] = [("Music", root)]
        books, first_disc = os.path.join(root, "Books"), os.path.join(root, "7", "CD1")
        options["profile_recommended"] = [books, first_disc]
        choosers = []
        filechooser.FolderChooser.present = lambda *_args: choosers.append("folder chooser")

        def open_picker():
            profile.on_add_recommended()
            return Window.active_dialogs[-1] if Window.active_dialogs else None

        def get_saved():
            return [os.path.relpath(path, root).split(os.sep)[0] for path in options["profile_recommended"]]

        def get_choice(picker, title):
            return next(choice for choice in picker.choices if choice.title.endswith(title))

        def is_picked(picker, choice):
            return picker._is_picked(choice)  # pylint: disable=protected-access

        picker = open_picker()
        yield 700
        results["order"] = [[choice.title, is_picked(picker, choice)] for choice in picker.shown[:4]]
        results["opened"] = [picker.count_label.get_text(), picker.save_button.get_sensitive(),
                             picker.widget.get_focus() is not None
                             and picker.widget.get_focus().is_ancestor(picker.entry)]

        first = get_choice(picker, "Album 0")
        picker.view.emit("activate", 2)
        results["picked"] = [picker.count_label.get_text(), picker.save_button.get_sensitive()]
        picker.view.emit("activate", 2)
        results["taken_out"] = [picker.count_label.get_text(), picker.save_button.get_sensitive()]
        discs = get_choice(picker, "Album 7")
        picker.pick(discs)
        results["disc_taken_out"] = not is_picked(picker, discs) and len(picker.picked) == 1

        for title in ("Album 1", "Album 2", "Album 3", "Album 4", "Album 5"):
            picker.pick(get_choice(picker, title))

        results["full"] = [picker.count_label.get_text(), len(picker.picked), picker.folder_button.get_sensitive(),
                           any(list_item.get_activatable() for list_item, choice in picker.cells.items()
                               if not is_picked(picker, choice))]

        for query, name in (("album 3", "search"), ("books", "books")):
            picker.entry.set_text(query)
            yield 400
            results[name] = [choice.title for choice in picker.shown]

        picker._focus_first()  # pylint: disable=protected-access
        yield 200
        results["focus_in_covers"] = picker.widget.get_focus().is_ancestor(picker.view)
        picker.entry.set_text("nothing like this")
        yield 400
        results["nothing"] = [picker.stack.get_visible_child_name(), picker.text_label.get_text()]
        picker.close()
        yield 300
        results["cancelled"] = get_saved()

        # A folder with something else
        picker = open_picker()
        yield 500
        picker.pick(get_choice(picker, "Album 7"))
        picker.on_folder_chosen([os.path.join(root, "Games")], None)
        picker.on_folder_chosen([os.path.join(root, "Games")], None)
        results["folder"] = [[picker.shown[0].title, is_picked(picker, picker.shown[0])],
                             picker.count_label.get_text()]
        picker.close()
        yield 300

        picker = open_picker()
        yield 500
        picker.pick(first)
        picker.save_button.emit("clicked")
        yield 300
        results["saved"] = get_saved()
        results["is_closed"] = not Window.active_dialogs

        # The first time, the tags take a while
        summary.pop("items")
        profile.is_reading_collection = lambda: True
        picker = open_picker()
        yield 400
        results["reading"] = [picker.stack.get_visible_child_name(), picker.text_label.get_text()]
        summary.update(whole)
        waiting[-1]()
        yield 400
        results["read"] = [picker.stack.get_visible_child_name(), len(picker.shown)]
        picker.close()
        yield 300

        # Closed before they are read
        summary.pop("items")
        picker = open_picker()
        yield 300
        picker.close()
        summary.update(whole)
        waiting[-1]()
        results["read_when_closed"] = not picker.is_read
        yield 300

        summary["items"] = ([], [])
        open_picker()
        results["without_albums"] = [*choosers, bool(Window.active_dialogs)]

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)
        generator = steps(self)

        def step():

            try:
                delay = next(generator, None)
            except Exception:  # pylint: disable=broad-exception-caught
                results["error"] = traceback.format_exc()
                delay = None

            if delay is not None:
                GLib.timeout_add(delay, step)
                return GLib.SOURCE_REMOVE

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
