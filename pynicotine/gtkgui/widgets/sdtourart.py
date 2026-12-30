# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The drawings of the guided tour (sdtour): what each section looks like once you use it, since the first day it's
still empty. Made of the program's own icons and pieces, with grey lines instead of names, so there's nothing to
translate and they follow the theme and the accent."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class

HEIGHT = 124


def _box(*children, css=(), vertical=False, spacing=0, **kwargs):

    kwargs.setdefault("hexpand", False)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                  spacing=spacing, **kwargs)

    for css_class in css:
        add_css_class(box, css_class)

    for child in children:
        box.append(child)

    return box


def _line(width, is_strong=False):
    """A text."""
    return _box(css=("sd-art-line", "sd-art-strong") if is_strong else ("sd-art-line",), width_request=width,
                height_request=6, valign=Gtk.Align.CENTER, halign=Gtk.Align.START)


def _icon(name, size=16, css=(), is_centered=False):

    icon = Gtk.Image(icon_name=name, pixel_size=size, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER,
                     hexpand=is_centered)

    for css_class in css:
        add_css_class(icon, css_class)

    return icon


def _cover(tone, size):
    return _box(css=("sd-art-cover", f"sd-art-tone-{tone}"), width_request=size, height_request=size,
                valign=Gtk.Align.CENTER)


def _bar(width, part):

    bar = _box(css=("sd-art-bar",), width_request=width, height_request=4, valign=Gtk.Align.CENTER)
    bar.append(_box(css=("sd-art-bar-done", "sd-art-bar-full") if part == 1 else ("sd-art-bar-done",),
                    width_request=int(width * part)))
    return bar


def _row(*children, is_chosen=False):
    return _box(*children, css=("sd-art-row", "sd-art-chosen") if is_chosen else ("sd-art-row",), spacing=12)


def _filler():
    return Gtk.Box(hexpand=True)


def _search():
    """A list of results, with the album you double-click"""

    rows = [_row(_cover(tone, 20), _line(width, True), _filler(), _line(28), _icon("sd-arrow-download-symbolic"),
                 is_chosen=index == 1)
            for index, (tone, width) in enumerate(((1, 96), (2, 128), (3, 80)))]
    drawing = Gtk.Overlay(child=_box(*rows, vertical=True, spacing=4, width_request=272))
    pointer = _icon("sd-fl-cursor-symbolic", 20, css=("sd-art-pointer",))
    pointer.set_halign(Gtk.Align.START)
    pointer.set_valign(Gtk.Align.START)
    pointer.set_margin_start(124)
    pointer.set_margin_top(46)
    drawing.add_overlay(pointer)
    return drawing


def _transfers():

    rows = []

    for tone, width, part in ((2, 104, 1), (4, 80, 0.62), (1, 120, 0.18)):
        is_done = part == 1
        rows.append(_row(
            _cover(tone, 20), _line(width, True), _filler(), _bar(88, part),
            _icon("sd-checkmark-symbolic" if is_done else "sd-arrow-download-symbolic",
                  css=("sd-art-done",) if is_done else ())))

    return _box(*rows, vertical=True, spacing=4, width_request=272)


def _collection():
    """Covers, and one that sounds"""

    covers = []

    for tone in (3, 1, 2, 4):
        cover = Gtk.Overlay(child=_cover(tone, 56))

        if tone == 1:
            cover.add_overlay(_box(_icon("sd-play-filled-symbolic", 14, is_centered=True), css=("sd-art-play",),
                                   width_request=28, height_request=28, halign=Gtk.Align.CENTER,
                                   valign=Gtk.Align.CENTER))

        covers.append(_box(cover, _line(44, tone == 1), vertical=True, spacing=8))

    return _box(*covers, spacing=16)


def _myshares():
    """The rows of the folder tree, with how many files each has: one has a lock"""

    rows = []

    for width, is_locked in ((112, False), (80, True), (96, False)):
        lock = [_icon("sd-lock-symbolic", css=("sd-art-accent",))] if is_locked else []
        rows.append(_row(_icon("sd-folder-symbolic"), _line(width, True), _filler(), *lock, _line(28),
                         is_chosen=is_locked))

    return _box(*rows, vertical=True, spacing=4, width_request=272)


def _social():
    """A conversation"""

    theirs = _box(_box(_icon("sd-person-symbolic", is_centered=True), css=("sd-art-person",), width_request=28,
                       height_request=28),
                  _box(_line(128, True), css=("sd-art-bubble",)), spacing=8)
    mine = _box(_box(_line(88, True), css=("sd-art-bubble", "sd-art-mine")), halign=Gtk.Align.END)
    return _box(theirs, mine, vertical=True, spacing=8, width_request=240)


def _you():
    """The bell, Settings and your picture, as they are at the top right"""

    pieces = []

    for icon_name, css in (("sd-activity-symbolic", ()), ("sd-settings-symbolic", ()),
                           ("sd-person-symbolic", ("sd-art-me",))):
        circle = _box(_icon(icon_name, 20, is_centered=True), css=("sd-art-person", *css), width_request=48,
                      height_request=48, halign=Gtk.Align.CENTER)
        line = _line(56, True)
        line.set_halign(Gtk.Align.CENTER)
        pieces.append(_box(circle, line, vertical=True, spacing=12))

    return _box(*pieces, spacing=32)


class TourArt(Gtk.Box):
    """The background stays while a drawing goes and the next one comes (set_drawing_opacity)."""

    __gtype_name__ = "SdTourArt"

    def __init__(self):

        super().__init__(height_request=HEIGHT, overflow=Gtk.Overflow.HIDDEN,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION, can_target=False)
        add_css_class(self, "sd-tour-art")
        self.stack = Gtk.Stack(hhomogeneous=True, hexpand=True, vexpand=True)
        self.append(self.stack)

        for art_id, create in (("search", _search), ("transfers", _transfers), ("collection", _collection),
                               ("myshares", _myshares), ("social", _social), ("you", _you)):
            drawing = create()
            drawing.set_halign(Gtk.Align.CENTER)
            drawing.set_valign(Gtk.Align.CENTER)
            self.stack.add_named(drawing, art_id)

    def show_drawing(self, art_id):
        self.stack.set_visible_child_name(art_id)

    def set_drawing_opacity(self, opacity):
        self.stack.set_opacity(opacity)
