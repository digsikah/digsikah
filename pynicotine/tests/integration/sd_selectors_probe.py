# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starts Digsikah and draws every kind of selector with each of its pieces chosen, writing, as JSON, before which
pieces there's a divider, and where the chosen piece goes when you pick another one. Run by
test_sd_selectors.py; also useful by hand: python3 sd_selectors_probe.py out.json [args]."""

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
DECADES = ("2020–2029", "2010–2019", "2000–2009", "1990–1999")

# Fonts where one weight is wider than the other: with whole pixels, in Windows either can be
WIDE_WEIGHTS = {
    "normal": ("button:not(:checked) .decade", ".sd-selector-room.sd-normal"),
    "semibold": ("button:checked .decade", ".sd-selector-room.sd-semibold")
}


def main():

    output_path = sys.argv[1]
    sys.argv = ["souldigger"] + sys.argv[2:]

    import gi  # pylint: disable=import-outside-toplevel
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk  # pylint: disable=import-outside-toplevel
    from gi.repository import GLib  # pylint: disable=import-outside-toplevel
    from gi.repository import Gtk  # pylint: disable=import-outside-toplevel
    from gi.repository import Pango  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui import mainwindow  # pylint: disable=import-outside-toplevel
    from pynicotine.gtkgui.widgets.sdselector import SelectorBar  # pylint: disable=import-outside-toplevel

    original_init = mainwindow.MainWindow.__init__

    def create_selector(bar_classes, piece_classes, chosen, hidden=None):

        bar = SelectorBar(css_classes=bar_classes, halign=Gtk.Align.START)

        for number, text in enumerate(PIECES):
            bar.append(Gtk.ToggleButton(label=text, name=text, css_classes=piece_classes, active=number == chosen,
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
                    dividers.append(piece.get_name())

            piece = piece.get_next_sibling()

        return dividers

    def create_decades(weight, chosen):
        """Names that are cut when there isn't room for them, as the ones of the collection."""

        bar = SelectorBar(css_classes=["sd-segmented", f"wide-{weight}"], halign=Gtk.Align.START)

        for number, text in enumerate(DECADES):
            label = Gtk.Label(label=text, ellipsize=Pango.EllipsizeMode.END, css_classes=["decade"])
            bar.append(Gtk.ToggleButton(child=label, active=number == chosen))

        return bar

    def get_cut_names(bar):

        names = []

        for piece in list(bar):
            label = piece.get_child().get_last_child()

            if label.get_layout().is_ellipsized():
                names.append(label.get_label())

        return names

    def get_widths(bar):
        return [piece.get_width() for piece in list(bar)]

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

        provider = Gtk.CssProvider()
        provider.load_from_string("".join(
            f".wide-{weight} {selector} {{ font-size: 1.1em; }}"
            for weight, selectors in WIDE_WEIGHTS.items() for selector in selectors))
        Gtk.StyleContext.add_provider_for_display(
            window.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 10)
        decades = {weight: [create_decades(weight, chosen) for chosen in (0, 1)] for weight in WIDE_WEIGHTS}

        for bars in decades.values():
            for bar in bars:
                box.append(bar)

        window.present()

        results = {}

        def choose(bar, name):
            for piece in list(bar):
                piece.set_active(piece.get_name() == name)

        def record():

            results["dividers"] = {name: get_dividers(window, bar) for name, bar in selectors.items()}

            results["cut_names"] = {weight: [get_cut_names(bar) for bar in bars] for weight, bars in decades.items()}
            results["widths"] = {weight: [get_widths(bar) for bar in bars] for weight, bars in decades.items()}

            # From the first piece to the last, writing down the left edge of the one that slides in every frame
            bar = selectors["views-One"]
            pieces = list(bar)
            results["edges"] = [piece.compute_bounds(bar)[1].get_x() for piece in (pieces[0], pieces[-1])]
            results["places"] = places = []
            choose(bar, "Four")

            def on_tick(*_args):

                if bar.is_sliding():
                    if bar.piece_rect is not None:
                        places.append(bar.piece_rect[0])
                    return GLib.SOURCE_CONTINUE

                record_still()
                return GLib.SOURCE_REMOVE

            bar.add_tick_callback(on_tick)

        def record_still():

            results["edges_after"] = [
                piece.compute_bounds(selectors["views-One"])[1].get_x()
                for piece in list(selectors["views-One"])[::len(PIECES) - 1]]
            results["dividers_after"] = get_dividers(window, selectors["views-One"])

            # With the animations of Windows off
            Gtk.Settings.get_default().props.gtk_enable_animations = False
            choose(selectors["views-Two"], "Four")
            results["slides_without_animations"] = selectors["views-Two"].is_sliding()

            with open(output_path, "w", encoding="utf-8") as file_handle:
                json.dump(results, file_handle)

            os._exit(0)  # pylint: disable=protected-access

        GLib.timeout_add(2500, record)

    mainwindow.MainWindow.__init__ = init

    from pynicotine import run  # pylint: disable=import-outside-toplevel
    run()


if __name__ == "__main__":
    main()
