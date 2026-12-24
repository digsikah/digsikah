# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and draws every kind of selector with each of its pieces chosen, writing, as JSON, before which
pieces there's a divider. Run by test_sd_selectors.py; also useful by hand: python3 sd_selectors_probe.py out.json [args]."""

import json
import os
import sys

# (the classes of the bar, the classes of its pieces)
KINDS = {
    "views": (["sd-subtabs", "sd-selector-bar"], ["sd-view-tab"]),
    "options": (["sd-segmented"], []),
    "options-of-a-dialog": (["sd-segmented"], ["sd-view-tab"])
}
PIECES = ("One", "Two", "Three", "Four")


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel

    original_init = mainwindow.MainWindow.__init__

    def create_selector(bar_classes, piece_classes, chosen, hidden=None):

        bar = Gtk.Box(css_classes=bar_classes, halign=Gtk.Align.START)

        for number, text in enumerate(PIECES):
            bar.append(Gtk.ToggleButton(label=text, css_classes=piece_classes, active=number == chosen,
                                        visible=number != hidden))

        return bar

    def get_dividers(window, bar):
        """The pieces, but the chosen one, with a line at their left edge, half their height down."""

        width, height = bar.get_width(), bar.get_height()
        snapshot = Gtk.Snapshot()
        Gtk.WidgetPaintable(widget=bar).snapshot(snapshot, width, height)
        texture = window.get_renderer().render_texture(snapshot.to_node(), None)
        _is_valid, bar_bounds = bar.compute_bounds(bar)
        downloader = Gdk.TextureDownloader.new(texture)
        pixels, stride = downloader.download_bytes()
        pixels = pixels.get_data()
        scale = texture.get_width() / bar_bounds.get_width()
        dividers = []
        piece = bar.get_first_child()

        while piece is not None:
            # The chosen one has a border of its own at that edge
            if piece.get_visible() and not piece.get_active():
                _is_valid, bounds = piece.compute_bounds(bar)
                row = int((bounds.get_y() - bar_bounds.get_y() + bounds.get_height() / 2) * scale) * stride
                left, inside = (
                    row + int((bounds.get_x() - bar_bounds.get_x() + distance) * scale) * 4 for distance in (0.5, 4.5))

                if pixels[left:left + 4] != pixels[inside:inside + 4]:
                    dividers.append(piece.get_label())

            piece = piece.get_next_sibling()

        return dividers

    def init(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        window = Gtk.Window()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        window.set_child(box)
        selectors = {}

        for kind, (bar_classes, piece_classes) in KINDS.items():
            for chosen, text in enumerate(PIECES):
                selectors[f"{kind}-{text}"] = create_selector(bar_classes, piece_classes, chosen)

            selectors[f"{kind}-first-hidden"] = create_selector(bar_classes, piece_classes, 3, hidden=0)

        for bar in selectors.values():
            box.append(bar)

        window.present()

        def record():

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump({name: get_dividers(window, bar) for name, bar in selectors.items()}, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, record)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
