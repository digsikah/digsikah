# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk


class Clamp(Gtk.Widget):
    """Content no wider than a readable column (D-338, D-345). Reading and form pages (Profile, History,
    Statistics, About) centre it; Settings and the Help too, in the space beside their menu (Víctor, 17-12,
    D-816: next to the menu, the switches ended up far from their texts on a wide window).
    Lists and tables use the whole width.
    Without it, on a big screen the controls ended up far away from their text."""

    __gtype_name__ = "DigsikahClamp"

    def __init__(self, child, maximum, start=False, maximum_callback=None):

        super().__init__(hexpand=True, vexpand=child.get_vexpand())
        self.child = child
        self.maximum = maximum
        self.start = start
        # Recorregut dd554e3 (4): a width that follows another widget (in pixels, already scaled), or None
        self.maximum_callback = maximum_callback
        child.set_parent(self)

    def _get_maximum(self):

        if self.maximum_callback is not None:
            maximum = self.maximum_callback()

            if maximum:
                return maximum

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        return int(self.maximum * get_ui_scale())

    def do_get_request_mode(self):
        # Without it GTK takes the clamp as constant size, keeps the height measured for another width and
        # cuts the end of long pages (D-410; Víctor, 12-12: the last card of Settings touched the bottom edge)
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
            return minimum, max(minimum, min(natural, self._get_maximum())), -1, -1

        if for_size >= 0:
            child_minimum, _natural, _min_baseline, _nat_baseline = self.child.measure(
                Gtk.Orientation.HORIZONTAL, -1)
            for_size = max(child_minimum, min(for_size, self._get_maximum()))

        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, baseline):

        child_minimum, _natural, _min_baseline, _nat_baseline = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)
        child_width = max(child_minimum, min(width, self._get_maximum()))
        position = Graphene.Point()
        position.x = 0 if self.start else (width - child_width) // 2
        position.y = 0
        self.child.allocate(child_width, height, baseline, Gsk.Transform().translate(position))

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class FieldWidth(Gtk.Widget):
    """The main field of a bar (search, username…), as Windows' AutoSuggestBox: it grows with the window up
    to a readable width and then stops, and the buttons stay right after it. It used to stretch from edge
    to edge on a big screen (Víctor, 12-12, Browse at 2560 px). In a narrow window it shrinks as before."""

    __gtype_name__ = "DigsikahFieldWidth"

    def __init__(self, child, maximum):

        super().__init__(hexpand=False, valign=child.get_valign())
        self.child = child
        self.maximum = maximum
        child.set_hexpand(False)
        child.set_parent(self)

    def _get_maximum(self):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        return int(self.maximum * get_ui_scale())

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, for_size):

        minimum, natural, min_baseline, nat_baseline = self.child.measure(orientation, for_size)

        if orientation == Gtk.Orientation.HORIZONTAL:
            return minimum, max(minimum, self._get_maximum()), -1, -1

        return minimum, natural, min_baseline, nat_baseline

    def do_size_allocate(self, width, height, baseline):
        self.child.allocate(width, height, baseline, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


def cap_field_width(widget, maximum=480):
    """Puts the field in a FieldWidth in the same place of its parent box."""

    parent = widget.get_parent()
    previous = widget.get_prev_sibling()
    parent.remove(widget)
    wrapper = FieldWidth(widget, maximum)
    parent.insert_child_after(wrapper, previous)
    return wrapper


class FixedColumn(Gtk.Widget):
    """A column as wide as its child's minimum (its size request), whatever the height of the page: a box of
    columns measures each one's width for the page's height, and a column with long wrapped text then grew
    wider to be shorter (D-529, the card on the left of the profiles)."""

    __gtype_name__ = "DigsikahFixedColumn"

    def __init__(self, child):

        super().__init__(hexpand=False, valign=Gtk.Align.START)
        self.child = child
        child.set_parent(self)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            minimum, _natural, _min_baseline, _nat_baseline = self.child.measure(orientation, -1)
            return minimum, minimum, -1, -1

        # The height is always the one at the column's own width. The box of columns can ask for the height at a
        # wider width than it then gives, and the end of a long card was cut off and couldn't be scrolled to
        # (D-600: long «About me» or many rules hid «More about me»)
        width, _natural, _min_baseline, _nat_baseline = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)
        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, width)
        return minimum, max(minimum, natural), -1, -1

    def do_size_allocate(self, width, height, baseline):
        self.child.allocate(width, height, baseline, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class FlexColumn(Gtk.Widget):
    """The column that takes the rest of a row of columns, measured for its width alone. A box of columns
    measures each one's width for the page's height, and a column of boxes then asked for its natural width as
    its minimum: beside Social's list someone's page was 1137 px wide in 944 and its boxes went off the window's
    edge (repàs b3942a4, 1366×768). The width a column asks for doesn't depend on the height it's given."""

    __gtype_name__ = "DigsikahFlexColumn"

    def __init__(self, child):

        super().__init__(hexpand=True, vexpand=True, valign=Gtk.Align.FILL)
        self.child = child
        child.set_parent(self)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, -1)
            return minimum, natural, -1, -1

        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, baseline):
        self.child.allocate(width, height, baseline, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class ShrinkableWidth(Gtk.Widget):
    """A column of a fixed width that can still shrink in a narrow window: its natural width is `width`, its
    minimum `minimum`. All the rows of a list shrink the same, so they stay lined up (D-569); a fixed width
    request made the window wider than a 1366 px screen (recorregut dd554e3, Discover with a list open)."""

    __gtype_name__ = "DigsikahShrinkableWidth"

    def __init__(self, child, width, minimum):

        super().__init__(hexpand=False, valign=child.get_valign())
        self.child = child
        self.width = width
        self.minimum = minimum
        child.set_parent(self)

    def _scaled(self, value):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        return int(value * get_ui_scale())

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            child_minimum, _natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
            minimum = max(child_minimum, self._scaled(self.minimum))
            return minimum, max(minimum, self._scaled(self.width)), -1, -1

        return self.child.measure(orientation, for_size)

    def do_size_allocate(self, width, height, baseline):
        self.child.allocate(width, height, baseline, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class WidthWatcher(Gtk.Widget):
    """Says when its child gets narrower or wider than `threshold` (px at 100 %), for a layout that changes with
    the room it has and not with the window (the window can be wide and the card narrow, as Discover at 1366 px).
    The callback runs after the allocation, never inside it (GTK warns about a resize during an allocation)."""

    __gtype_name__ = "DigsikahWidthWatcher"

    def __init__(self, child, threshold, callback):

        super().__init__(hexpand=child.get_hexpand(), vexpand=child.get_vexpand())
        self.child = child
        self.threshold = threshold
        self.callback = callback
        self.is_narrow = None
        self._idle_id = None
        child.set_parent(self)
        # Hiding the child (Following without anyone picked) hides the watcher too, with its box spacing
        from gi.repository import GObject
        child.bind_property("visible", self, "visible", GObject.BindingFlags.SYNC_CREATE)

    def do_get_request_mode(self):
        return self.child.get_request_mode()

    def do_measure(self, orientation, for_size):
        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, baseline):

        self.child.allocate(width, height, baseline, None)

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        is_narrow = width < int(self.threshold * get_ui_scale())

        if is_narrow != self.is_narrow and self._idle_id is None:
            from gi.repository import GLib
            self._idle_id = GLib.idle_add(self._on_idle)

    def _on_idle(self):

        self._idle_id = None
        width = self.get_width()

        if width <= 0:
            return False

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        is_narrow = width < int(self.threshold * get_ui_scale())

        if is_narrow != self.is_narrow:
            self.is_narrow = is_narrow
            self.callback(is_narrow)

        return False

    def do_dispose(self):

        if self._idle_id is not None:
            from gi.repository import GLib
            GLib.source_remove(self._idle_id)
            self._idle_id = None

        if self.child is not None:
            self.child.unparent()
            self.child = None
