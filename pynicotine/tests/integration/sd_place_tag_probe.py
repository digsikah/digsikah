# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and changes where two artists are from: one whose region is known, and one whose isn't. Writes what
it says each time as JSON. Run by test_sd_place_tag.py; also useful by hand: python3 sd_place_tag_probe.py out.json
[args]."""

import json
import os
import sys


def main():

    # pylint: disable=import-outside-toplevel,protected-access

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib
    from pynicotine.gtkgui import mainwindow

    results = {"errors": []}
    original_init = mainwindow.MainWindow.__init__

    def steps(window):

        from gi.repository import Gtk
        from pynicotine.config import config
        from pynicotine.core import core
        from pynicotine.gtkgui.sdplacetag import get_place_text
        from pynicotine.gtkgui.sdplacetag import PlaceTag
        from pynicotine.sdartistplaces import ArtistPlace
        from pynicotine.sdartistplaces import get_places

        database = core.souldigger.db
        database.set_artist_place("known", "ES", None, ("ES-B", "ES-CT"))
        database.set_artist_place("unknown", "ES", None, ())
        box = window.application.sd_test_box = Gtk.Window()
        box.present()
        tags = {}

        def show(artist):

            tag = tags[artist] = PlaceTag(artist, get_places()[artist], lambda: show(artist))
            box.set_child(tag.widget)

        def see(name, artist):
            """What it says, whether it has the menu, and what is chosen for all of them."""

            tag = tags[artist]
            results[name] = [tag.widget.get_child().get_first_child().get_label(),
                             tag.widget.get_menu_model() is not None,
                             list(config.sections["souldigger"]["artist_territories"])]

        def choose(artist, code):
            tags[artist].widget.activate_action("place.shown", GLib.Variant("s", code))

        def get_rows(artist):

            list_box, index, rows = tags[artist].picker.list_box, 0, []

            while (row := list_box.get_row_at_index(index)) is not None:
                rows.append(row)
                index += 1

            return rows

        def pick(artist, code):
            row = next(row for row in get_rows(artist) if row.sd_code == code)
            row.get_parent().emit("row-activated", row)

        show("known")
        yield
        see("at first", "known")

        for name, code in (("set", "PPCC"), ("region", "ES-CT"), ("state", "state"), ("region again", "ES-CT")):
            choose("known", code)
            yield
            see(name, "known")

        # Only for this one, from the menu; closed without choosing, the menu is back
        tags["known"].widget.activate_action("place.own", None)
        yield
        yield
        results["list"] = tags["known"].widget.get_popover() is tags["known"].picker.popover
        tags["known"].widget.popdown()
        yield
        see("closed", "known")

        show("unknown")
        yield
        see("unknown", "unknown")
        tags["unknown"].widget.popup()
        yield
        results["rows"] = [[row.sd_group, row.sd_code] for row in get_rows("unknown")[:3]]
        tags["unknown"].picker.entry.set_text("zzz")
        yield
        yield
        results["nothing"] = len(get_rows("unknown"))
        tags["unknown"].picker.entry.set_text("euskal")
        yield
        yield
        pick("unknown", "EH")
        yield
        see("own", "unknown")
        results["saved"] = database.get_artist_territories()
        tags["unknown"].widget.popup()
        yield
        pick("unknown", "")
        yield
        see("own no more", "unknown")

        # Its city: in two lines when it doesn't fit in one
        place = ArtistPlace("ES", "l'Hospitalet de Llobregat", ("ES-B", "ES-CT"), None, "PPCC")
        results["lines"] = []

        for line_width in (None, 2000, 200):
            tag = PlaceTag("known", place, lambda: None, line_width)
            line = Gtk.Box()
            line.append(tag.widget)
            box.set_child(line)
            yield
            results["lines"].append(tag.label.get_label())

        results["texts"] = [get_place_text(place) for place in (
            ArtistPlace("LU", "Luxembourg"), ArtistPlace("ES", "Madrid", ("ES-MD",), None, "ES-MD"), ArtistPlace("ES"))]

    def run(window):

        iterator = steps(window)

        def advance():

            try:
                next(iterator)
                return True

            except StopIteration:
                pass

            except Exception as error:  # pylint: disable=broad-except
                results["errors"].append(repr(error))

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)

        GLib.timeout_add(400, advance)

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        GLib.timeout_add(1500, run, self)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run as run_program
    run_program()


if __name__ == "__main__":
    main()
