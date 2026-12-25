# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, opens more searches than fit in the row of tabs, repeats one, goes through them all and closes
them. Writes, as JSON, the errors and what the row showed. Run by test_sd_search_tabs.py; also useful by hand:
python3 sd_search_tabs_probe.py out.json [args]."""

import json
import os
import sys
import traceback
import types


TERMS = ["first search", "second", "a very long search text that never fits whole", "fourth one", "fifth", "sixth",
         "seventh", "eighth", "ninth", "tenth"]


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def write_results():
        with open(output_path, "w", encoding="utf-8") as file_handle:
            json.dump(results, file_handle)
        os._exit(0)  # pylint: disable=protected-access

    def excepthook(*args):
        results["errors"].append("".join(traceback.format_exception(*args)))

    sys.excepthook = excepthook

    def steps(window):

        from pynicotine.config import config  # pylint: disable=import-outside-toplevel
        from pynicotine.core import core  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import FileAttributes  # pylint: disable=import-outside-toplevel
        from pynicotine.slskmessages import SharedFile  # pylint: disable=import-outside-toplevel

        searches = window.search

        def answer(page, username, num_files=1):
            page.searches.file_search_response(types.SimpleNamespace(
                username=username, token=page.token, slot_available=True, upload_speed=0, num_queued_uploads=0,
                public_files=[SharedFile(1, f"@@m\\Music\\{username}\\{num} - {page.text}.flac", 30000000, None,
                                         FileAttributes(length=210)) for num in range(num_files)],
                private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None))

        def get_page():
            return next(page for page in searches.pages.values() if page.container is searches.get_current_page())

        def get_rect(widget):
            _success, rect = widget.compute_bounds(window.widget)
            return [round(value) for value in (rect.get_x(), rect.get_y(), rect.get_width(), rect.get_height())]

        def get_row():

            shown = [page for page in searches.get_tab_pages() if page.get_visible()]
            return {
                "shown": [searches.get_tab_label(page).name for page in shown],
                "tabs": [get_rect(searches.get_tab_label(page).container.get_parent()) for page in shown],
                "current": get_page().text,
                "more": searches.sd_more_label.get_text() if searches.pages_button.get_visible() else None,
                "add": get_rect(searches.sd_add_button),
                "wishes": get_rect(searches.sd_wishes_flyout.button),
                "field": get_rect(window.search_entry)
            }

        window.change_main_page(window.search_page)
        yield
        results["add on the start page"] = searches.sd_tabs_end.get_visible()

        for term in TERMS:
            core.search.do_search(term, "global")
            answer(get_page(), "one")
            yield

        pages = {page.text: page for page in searches.pages.values()}
        results["all"] = get_row()

        # A search that is in the menu of "+N"
        hidden = pages[TERMS[0]]
        label = searches.get_tab_label(hidden.container)
        results["hidden before"] = not hidden.container.get_visible()
        core.search.do_search(TERMS[0].upper(), "global")
        yield
        results["repeated"] = {
            "is current": get_page() is hidden, "num searches": len(searches.pages), "row": get_row(),
            "close button": label.end_stack.get_visible_child() is label.close_button
        }
        answer(hidden, "one")
        answer(hidden, "two", num_files=3)
        results["repeated"]["tab"] = label.get_text()
        results["repeated"]["count beside the close button"] = (
            label.open_count_label.get_visible() and label.open_count_label.get_text())
        other = searches.get_tab_label(pages[TERMS[-1]].container)
        results["other"] = [other.open_count_label.get_visible(),
                            other.end_stack.get_visible_child() is other.count_label]
        results["repeated"]["filters here"] = searches.sd_filters_button.is_ancestor(hidden.container)

        # Measured again because a filter changes: the same tabs fit
        for number in (1, 0, 2, 0):
            hidden.sd_filter_choices["filtertype"].dropdown.set_selected(number)
            yield
            yield
            results.setdefault("fitted again", []).append(get_row())

        hidden.sd_filter_choices["filtertype"].dropdown.set_selected(0)
        yield

        # Full: repeating it makes room for more
        config.sections["searches"]["max_displayed_results"] = 4
        answer(hidden, "three")
        full = label.get_text()
        core.search.do_search(TERMS[0], "global")
        answer(hidden, "three")
        results["full"] = [full, label.get_text()]
        config.sections["searches"]["max_displayed_results"] = 2500

        # Ctrl+Tab goes through all of them, also those in the menu
        seen = []

        for _term in TERMS:
            window.on_cycle_tabs(None, None)
            yield
            row = get_row()
            seen.append(row["current"])

            if row["current"] not in row["shown"]:
                results["errors"].append(f"{row['current']} has no tab")

        results["cycled"] = sorted(seen)

        # The menu
        searches.on_pages_button_pressed()
        yield

        for term in reversed(TERMS):
            pages[term].on_close()
            yield

            if term == TERMS[1]:
                results["one left"] = get_row()

        results["closed"] = [len(searches.pages), searches.sd_tabs_end.get_visible(),
                             searches.sd_filters_button.get_parent() is None]
        core.search.do_search("again", "global")
        yield
        results["filters after closing all"] = searches.sd_filters_button.get_mapped()

        # What the empty page says, without a connection and with it
        yield from show_states(window, get_page, answer)

    def show_states(window, get_page, answer):

        # pylint: disable=import-outside-toplevel
        from pynicotine import slskmessages
        from pynicotine.core import core
        from pynicotine.events import events
        from pynicotine.gtkgui.search import Search

        def add_state(name):
            page = get_page()
            results.setdefault("states", {})[name] = [page.text, page.sd_quiet, page._goes_out_on_connect()]

        def log_in():
            events.emit("server-login", slskmessages.Login(
                username="tabstest", password="", major_version=0, minor_version=0, success=True,
                local_address=slskmessages.Address("1.2.3.4", 2234),
                server_address=slskmessages.Address("server.slsknet.org", 2242)))

        # pylint: disable=protected-access
        Search.QUIET_SECONDS = 1
        searches = window.search
        core.search.do_search("without connection", "global")

        for _number in range(10):
            yield

        add_state("offline")
        log_in()
        add_state("connected")

        for _number in range(10):
            yield

        add_state("nobody")
        core.search.do_search("interrupted", "global")
        events.emit("server-disconnect", slskmessages.ServerDisconnect())
        add_state("interrupted")
        log_in()
        add_state("sent again")

        # Without saying whose files
        window.search_entry.set_text("whose")
        searches.on_search_mode(window.lookup_action("search-mode"), GLib.Variant.new_string("user"))
        searches.on_search()
        results["no user"] = [page.text for page in searches.pages.values() if page.text == "whose"]
        searches.on_search_mode(window.lookup_action("search-mode"), GLib.Variant.new_string("global"))

        # Someone whose files the filters hide answers once too
        core.search.do_search("jóga", "global")
        page = get_page()
        answer(page, "one")
        yield
        page.filter_include_combobox.set_text("JOGA")
        page.on_refilter()

        for _number in range(4):
            yield

        results["accents"] = [page.num_results_visible]
        page.filter_include_combobox.set_text("nothing")
        page.on_refilter()

        for _number in range(4):
            yield

        core.search.do_search("jóga", "global")
        answer(page, "one")
        results["accents"] += [page.num_results_visible, page.num_results_found]
        yield

    def init(window, *args, **kwargs):

        original_init(window, *args, **kwargs)
        iterator = steps(window)

        def advance():

            try:
                next(iterator)
            except StopIteration:
                write_results()
            except Exception:  # pylint: disable=broad-except
                results["errors"].append(traceback.format_exc())
                write_results()

            GLib.timeout_add(250, advance)
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(2500, advance)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
