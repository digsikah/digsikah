# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah, opens more searches than fit in the row of tabs, repeats one, goes through them all and closes
them. Writes, as JSON, the errors and what the row showed. Run by test_sd_search_tabs.py; also useful by hand:
python3 sd_search_tabs_probe.py out.json [args]."""

import json
import os
import random
import sys
import time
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
            "close button": label.close_button.get_mapped()
        }
        answer(hidden, "one")
        answer(hidden, "two", num_files=3)
        results["repeated"]["tab"] = label.get_text()
        results["repeated"]["count beside the close button"] = (
            label.count_label.get_mapped() and label.count_label.get_text())
        other = searches.get_tab_label(pages[TERMS[-1]].container)
        results["other"] = [other.count_label.get_mapped(), other.close_button.get_mapped()]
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

            if term == TERMS[0]:
                # Before the next frame: the start is already there, and the first row never goes
                results["closed at once"] = [
                    searches.get_n_pages(), searches.get_current_page() is searches.sd_new_search_page,
                    searches.parent.get_visible(), window.search_entry.get_text()]

            yield

            if term == TERMS[1]:
                results["one left"] = get_row()

        results["closed"] = [len(searches.pages), searches.sd_tabs_end.get_visible(),
                             searches.sd_filters_button.get_parent() is None]

        # With the start open in its own tab, closing the only search leaves the start without a tab, at once too
        core.search.do_search("beside the start", "global")
        yield
        searches.on_new_search_tab()
        yield
        start_tab = searches._sd_get_tab_widget(searches.sd_new_search_page)  # pylint: disable=protected-access
        results["start tab"] = [start_tab.get_visible()]
        list(searches.pages.values())[0].on_close()
        results["start tab"].append(start_tab.get_visible())
        yield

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

        yield from add_in_steps(window, get_page)

    def add_in_steps(window, get_page):
        """Answers as they come from the network: a few files between frames, and "+" always next to its tab."""

        # pylint: disable=import-outside-toplevel, protected-access
        from pynicotine.core import core
        from pynicotine.events import events
        from pynicotine.slskmessages import FileAttributes
        from pynicotine.slskmessages import SharedFile

        searches = window.search

        def get_messages(page, has_many_albums=False):

            def get_album(num, file_num):
                return num * 12 + file_num if has_many_albums else num % 7

            return [types.SimpleNamespace(
                username=f"user{num}", token=page.token, slot_available=True, upload_speed=0, num_queued_uploads=0,
                public_files=[SharedFile(1, f"@@m\\Music\\Album {get_album(num, file_num)}\\"
                                         f"{file_num:02} - {page.text}.flac",
                                         30000000, None, FileAttributes(length=210)) for file_num in range(12)],
                private_files=[], addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None) for num in range(40)]

        def get_rows(page):

            view = page.tree_view
            rows = []

            def add_rows(store, level):
                for index in range(store.get_n_items()):
                    row = store.get_item(index)
                    rows.append((level, view.get_row_value(row, "user"), view.get_row_value(row, "filename")))

                    if row.children is not None:
                        add_rows(row.children, level + 1)

            add_rows(view.root_store, 0)
            return sorted(rows), len(view.iterators) == len(rows)

        gaps = set()

        def note_gap(*_args):

            tab = searches._sd_get_tab_widget(searches.get_tab_pages()[-1])

            if searches.sd_tabs_end.get_mapped() and tab.get_mapped():
                _success, tab_rect = tab.compute_bounds(window.widget)
                _success, rect = searches.sd_tabs_end.compute_bounds(window.widget)
                gaps.add(round(rect.get_x() - tab_rect.get_x() - tab_rect.get_width()))

        core.search.do_search("in steps", "global")
        page = get_page()
        page.HOLD_AFTER_SECONDS = 60
        clock = window.widget.get_frame_clock()
        handler_id = clock.connect("after-paint", note_gap)

        for msg in get_messages(page):
            events.emit("file-search-response", msg)

        results["in steps"] = {"at once": page.num_results_found}

        # The list is built again halfway through an answer: its ids start from zero
        for msg in get_messages(page)[:1]:
            searches.sd_responding_page = page
            page.sd_start_response(msg)
            page.sd_continue_response()
            page.sd_continue_response()

        page.clear_model()
        page.update_model()
        results["in steps"]["halfway"] = page.num_results_visible

        while searches.sd_responses_source_id is not None or searches.sd_count_timer_id is not None:
            yield

        clock.disconnect(handler_id)
        results["in steps"].update({
            "all": [page.num_results_found, page.num_results_visible,
                    searches.get_tab_label(page.container).get_text()],
            "gaps": sorted(gaps)
        })
        stepped_rows = get_rows(page)

        core.search.do_search("in steps", "buddies", users=["someone"])
        other_page = get_page()
        other_page.text = page.text
        other_page.HOLD_AFTER_SECONDS = 60

        for msg in get_messages(other_page):
            searches.file_search_response(msg)

        page.clear_model()
        page.update_model()
        other_page.clear_model()
        other_page.update_model()
        results["in steps"]["same rows"] = get_rows(page) == get_rows(other_page)
        results["in steps"]["unique ids"] = stepped_rows[1]

        # Closed while its answers go in
        for msg in get_messages(page):
            msg.username += " again"
            events.emit("file-search-response", msg)

        # And halfway through one of them
        searches.sd_responding_page = page
        page.sd_start_response(searches.sd_responses.popleft())
        page.sd_continue_response()
        searches.sd_is_adding_responses = True
        searches.sd_count_later(page)
        searches.sd_is_adding_responses = False
        page.on_close()

        while searches.sd_responses_source_id is not None:
            yield

        results["in steps"]["closed"] = [len(searches.sd_responses), searches.sd_responding_page is None]

        # The list stops taking late results while some that came in time still wait for their turn
        core.search.do_search("in time", "global")
        page = get_page()
        page.HOLD_AFTER_SECONDS = 60

        for msg in get_messages(page):
            events.emit("file-search-response", msg)

        page._on_start_holding()
        results["in time"] = {"holds at once": page.sd_holding}

        while searches.sd_responses_source_id is not None or not page.sd_holding:
            yield

        results["in time"]["shown"] = [page.num_results_visible, len(page.sd_held_rows)]

        for msg in get_messages(page)[:1]:
            msg.username += " late"
            events.emit("file-search-response", msg)

        while searches.sd_responses_source_id is not None:
            yield

        results["in time"]["late"] = [page.num_results_visible, len(page.sd_held_rows) > 0]
        page.on_close()

        # Many people answer in a couple of seconds, with better results each time: where the rows on screen begin, in
        # every frame
        core.search.do_search("many people", "global")
        page = get_page()
        page.HOLD_AFTER_SECONDS = 60
        tops = []

        def note_top(*_args):

            view = page.tree_view
            places = []

            for row in view.iterators.values():
                cell = next((cell for cell in row.cells if cell.widget is not None and cell.widget.get_mapped()), None)

                if cell is not None:
                    place = cell.widget.compute_bounds(view.widget)[1].get_y()

                    if -5 < place < view.widget.get_height():
                        places.append(place)

            if page.num_results_visible:
                tops.append(min(places, default=None))

        handler_id = clock.connect("after-paint", note_top)
        chance = random.Random(7)

        for number in range(300):
            album = chance.randrange(12)
            events.emit("file-search-response", types.SimpleNamespace(
                username=f"person{number}", token=page.token, slot_available=number % 3 != 2,
                upload_speed=chance.randrange(100000, 900000), num_queued_uploads=number % 50, private_files=[],
                addr=types.SimpleNamespace(ip="1.2.3.4"), unknown=None, public_files=[
                    SharedFile(1, f"@@m\\many people\\Album {album}\\{track:02d} many people.flac", 9000000 + track, None,
                               FileAttributes(length=200, sample_rate=44100, bit_depth=16))
                    for track in range(chance.choice([1, 1, 2, 3, 8 + album % 7]))]))

            if number % 15 == 14:
                yield

        while searches.sd_responses_source_id is not None:
            yield

        clock.disconnect(handler_id)
        results["tops"] = tops
        page.on_close()

        # As on Windows while "Searching…" pulses: there is always something to draw, and nothing is ever idle
        def draw():
            time.sleep(0.002)
            return GLib.SOURCE_CONTINUE

        source_id = GLib.idle_add(draw, priority=GLib.PRIORITY_HIGH_IDLE + 20)
        core.search.do_search("always drawing", "global")
        page = get_page()

        for msg in get_messages(page, has_many_albums=True):
            events.emit("file-search-response", msg)

        for _number in range(20):
            yield

        results["in steps"]["always drawing"] = page.num_results_found

        # A filter makes the list again, that shows its rows a few at a time
        page.clear_model()
        page.update_model()

        for _number in range(4):
            yield

        view = page.tree_view
        results["in steps"]["rows left out"] = view.tree_model.get_n_items() - view.view_model.get_n_items()
        GLib.source_remove(source_id)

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
