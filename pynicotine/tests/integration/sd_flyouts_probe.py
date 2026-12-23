# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah with two searches open, and opens and closes every flyout and menu of the main window three times:
some of them only failed when opened again. Also searches from the field and checks where the cursor goes. Writes, as
JSON, the errors and what it saw. Run by test_sd_flyouts.py; also useful by hand:
python3 sd_flyouts_probe.py out.json [args]."""

import json
import os
import sys
import traceback
import types


TIMES = 3


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": [], "opened": {}, "menus": 0, "focus": {}, "person_menu": []}
    original_init = mainwindow.MainWindow.__init__

    def write_results():
        with open(output_path, "w", encoding="utf-8") as file_handle:
            json.dump(results, file_handle)
        os._exit(0)  # pylint: disable=protected-access

    def find_menu_buttons(widget):

        child = widget.get_first_child()

        while child is not None:
            if isinstance(child, Gtk.MenuButton) and child.get_mapped() and child.get_sensitive():
                yield child
            else:
                yield from find_menu_buttons(child)

            child = child.get_next_sibling()

    def find_popover_menus(widget):

        child = widget.get_first_child()

        while child is not None:
            if isinstance(child, Gtk.PopoverMenu):
                yield child

            child = child.get_next_sibling()

    def steps(window):

        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

        from pynicotine.gtkgui.widgets.popupmenu import popup_person_menu  # pylint: disable=import-outside-toplevel

        searches = window.search
        entry = window.search_entry

        def is_in(widget):
            focus = window.widget.get_focus()
            return focus is not None and (focus is widget or focus.is_ancestor(widget))

        def answer(page):
            files = [SharedFile(1, f"@@a\\Papa Gumbo\\{number:02d}.flac", 30_000_000 + number, None,
                                FileAttributes(length=200, sample_rate=44100, bit_depth=16)) for number in range(1, 9)]
            page.file_search_response(types.SimpleNamespace(
                username="first", token=page.token, slot_available=True, upload_speed=500000, num_queued_uploads=0,
                public_files=files, private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))

        def search(text):
            entry.grab_focus()
            entry.set_text(text)
            entry.emit("activate")
            return searches.pages

        def get_open_page():
            return next(page for page in searches.pages.values() if page.container is searches.get_current_page())

        window.change_main_page(window.search_page)
        yield

        search("papa gumbo")
        yield
        first = get_open_page()
        results["focus"]["field after searching"] = is_in(entry)
        answer(first)
        yield
        results["focus"]["list with the first results"] = is_in(first.tree_view.widget)

        search("nothing at all")
        yield
        second = get_open_page()
        results["focus"]["field after a search without results"] = is_in(entry)

        window.change_main_page(window.downloads_page)
        yield
        core.search.do_search("from another section", "global")
        yield
        results["focus"]["field after searching from another section"] = is_in(entry)

        # The flyouts opened by a button that stays pressed
        for name, button, popover, pages in (
            ("filters", searches.sd_filters_button, searches.sd_filters_popover, (first, second, first)),
            ("wishes", searches.sd_wishes_flyout.toggle, searches.sd_wishes_flyout.popover, (first,))
        ):
            opened = results["opened"][name] = []

            for page in pages:
                searches.set_current_page(page.container)
                yield

                for _time in range(TIMES):
                    button.set_active(True)
                    yield
                    opened.append(popover.get_visible())
                    button.set_active(False)
                    yield

        # Every other one, section by section
        for tab in window.tabs.values():
            window.change_main_page(tab.page)
            yield

            for button in list(find_menu_buttons(window.widget)):
                for _time in range(TIMES):
                    button.popup()
                    yield
                    button.popdown()
                    yield

                results["menus"] += 1

        # The person's menu on a name that is only a label, as in Statistics, has room for all its items
        label = Gtk.Label(label="someone")
        line = Gtk.Box()
        line.append(label)
        window.change_main_page(window.search_page)
        window.search_page.append(line)
        yield
        popup_person_menu(window.application, label, "someone", 5, 5)
        yield
        yield
        yield
        popover = [*find_popover_menus(line), *find_popover_menus(label)][0]
        scrolled = popover.get_child()

        while not isinstance(scrolled, Gtk.ScrolledWindow):
            scrolled = scrolled.get_first_child()

        results["person_menu"] = [
            [adjustment.get_upper(), adjustment.get_page_size()]
            for adjustment in (scrolled.get_hadjustment(), scrolled.get_vadjustment())
        ]
        popover.popdown()
        yield

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        def add_error(error_type, value, error_traceback):
            results["errors"].append("".join(traceback.format_exception(error_type, value, error_traceback)))

        def start():
            sys.excepthook = add_error
            generator = steps(self)

            def step():
                try:
                    next(generator)

                except StopIteration:
                    write_results()

                except Exception:  # pylint: disable=broad-except
                    add_error(*sys.exc_info())
                    write_results()

                return True

            GLib.timeout_add(120, step)

        GLib.timeout_add(2500, start)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
