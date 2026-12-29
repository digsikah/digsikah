# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Opens every result of the search of Settings, and some of Help, as on a slow computer, and writes, as JSON, whether
what was found is on screen and lit up. Run by test_sd_found.py."""

import json
import os
import sys
import time
import traceback

MAX_ATTEMPTS = 8  # the computer that runs the tests may be busy; what never gets there is still an error


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Graphene  # pylint: disable=import-outside-toplevel
    from pynicotine import sdaudio  # pylint: disable=import-outside-toplevel
    from pynicotine import sdwaveform  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import sdnews  # pylint: disable=import-outside-toplevel

    results = {"cards": [], "opened": [], "help": [], "back": {}}
    original_init = mainwindow.MainWindow.__init__

    def get_place(scrolled, widget):
        """Whether the top of the widget is on screen, and whether it's lit up."""

        is_ok, point = widget.compute_point(scrolled, Graphene.Point())
        return is_ok and widget.get_mapped() and -1 <= point.y < scrolled.get_height() - 20, \
            widget.has_css_class("sd-found")

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        application = self.application
        # Only on Windows. It's off, so most of its results take you to the switch that turns it on
        sdaudio.is_available = sdaudio.has_equalizer = sdwaveform.is_available = lambda: True
        chrome = self.sd_chrome

        def search(page, query):
            page.search_entry.set_text(query)
            page.on_search_changed(page.search_entry)

        def open_result(entry):
            # The computer is busy just after the click, longer than any fixed wait would count on
            entry.callback()
            time.sleep(0.12)

        def steps():

            application.on_preferences()
            yield 500
            settings = application.sd_settings
            query = "a"
            search(settings, query)
            yield 100
            entries = iter(settings._get_find_entries())  # pylint: disable=protected-access

            for section_id, _title, _icon, rows in settings.sections:
                scrolled = settings.section_boxes[section_id]
                next(entries)  # the section itself

                for row in rows:
                    if row.kind in {"note", "custom", "advanced"}:
                        continue

                    entry = next(entries)
                    search(settings, query)

                    if row.opens_from_search:
                        calls = []
                        original_callback, row.callback = row.callback, lambda calls=calls: calls.append(1)
                        entry.callback()
                        row.callback = original_callback
                        results["opened"].append(
                            (row.title, len(calls), settings.stack.get_visible_child_name()))
                        continue

                    open_result(entry)

                    for _attempt in range(MAX_ATTEMPTS):
                        yield 130
                        is_there = row.revealer is None or row.sensitive()
                        place = get_place(scrolled, row.found_widget if is_there else row.parent_card)

                        if all(place):
                            break

                    results["cards"].append((section_id, row.title, *place))

            def is_at_results():
                return [chrome.content_stack.get_visible_child_name(), settings.stack.get_visible_child_name(),
                        settings.search_entry.get_text()]

            # Back from a card, and from a page that a result opened, are the results
            rows = {row.title: row for _section_id, row in settings.all_rows}
            search(settings, query)
            settings.on_open_found("general", rows["Check for new versions"])
            yield 300
            chrome.go_back()
            yield 300
            results["back"]["card"] = is_at_results()
            settings.on_open_found("about", rows["Help and keyboard shortcuts"])
            yield 500
            results["back"]["in_help"] = chrome.content_stack.get_visible_child_name()
            chrome.go_back()
            yield 500
            results["back"]["help"] = is_at_results()
            settings.on_open_found("shares", rows["Shared folders"])
            yield 500
            results["back"]["in_shares"] = self.notebook.get_current_page().id
            chrome.go_back()
            yield 500
            results["back"]["shares"] = is_at_results()

            # What's new opens for real, over the results
            presented = []
            original_present = sdnews.WhatsNewDialog.present
            # With setattr: pylint takes the assignment for the real method, and finds an error in sdnews.py
            setattr(sdnews.WhatsNewDialog, "present",
                    lambda dialog: (presented.append(1), original_present(dialog)))
            settings.on_open_found("general", rows["What's new"])
            yield 300
            results["back"]["news"] = [len(presented), *is_at_results()]

            application.show_help()
            yield 500
            help_page = application.sd_help
            search(help_page, query)
            opened = []
            original_open = help_page.on_open_found
            help_page.on_open_found = lambda *args: (opened.append(args), original_open(*args))

            for entry, *_words in help_page.find_page.index.entries[::12]:
                search(help_page, query)
                open_result(entry)
                topic_id, *item = opened[-1]

                if not item:
                    yield 130
                    continue

                for _attempt in range(MAX_ATTEMPTS):
                    yield 130
                    place = get_place(help_page.pages[topic_id], item[0])

                    if all(place):
                        break

                results["help"].append((entry.title, *place))

        generator = steps()

        def step():
            try:
                delay = next(generator, None)
            except Exception:  # pylint: disable=broad-except
                results["error"] = traceback.format_exc()
                delay = None

            if delay is not None:
                GLib.timeout_add(delay, step)
                return False

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(800, step)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
