# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words


class Clamp(Gtk.Widget):
    """Content no wider than a readable column. Reading and form pages (Profile, History, Statistics, About) centre
    it; Settings and Help too, in the space beside their menu (next to the menu, the switches ended up far from
    their texts on a wide window). Lists and tables use the whole width. Without it, on a big screen the controls
    end up far away from their text."""

    __gtype_name__ = "DigsikahClamp"

    def __init__(self, child, maximum, start=False, maximum_callback=None, slack=0):

        super().__init__(hexpand=True, vexpand=child.get_vexpand())
        self.child = child
        self.maximum = maximum
        self.start = start
        # With no more than this left over, the whole width: a narrow empty strip looks like a mistake
        self.slack = slack
        # A width that follows another widget (in pixels, already scaled), or None
        self.maximum_callback = maximum_callback
        child.set_parent(self)

    def _get_maximum(self, width=0):

        if self.maximum_callback is not None:
            maximum = self.maximum_callback()

            if maximum:
                return maximum

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        scale = get_ui_scale()
        maximum = int(self.maximum * scale)

        if maximum < width <= maximum + int(self.slack * scale):
            return width

        return maximum

    def do_get_request_mode(self):
        # Without it GTK takes the clamp as constant size, keeps the height measured for another width and cuts the end
        # of long pages
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
            return minimum, max(minimum, min(natural, self._get_maximum(natural))), -1, -1

        if for_size >= 0:
            child_minimum, _natural, _min_baseline, _nat_baseline = self.child.measure(
                Gtk.Orientation.HORIZONTAL, -1)
            for_size = max(child_minimum, min(for_size, self._get_maximum(for_size)))

        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, baseline):

        child_minimum, _natural, _min_baseline, _nat_baseline = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)
        child_width = max(child_minimum, min(width, self._get_maximum(width)))
        position = Graphene.Point()
        position.x = 0 if self.start else (width - child_width) // 2
        position.y = 0
        self.child.allocate(child_width, height, baseline, Gsk.Transform().translate(position))

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class WholeRow(Gtk.Widget):
    """A row that only shows the children that fit whole, from the first one. For shortcuts to something that is also
    elsewhere (the chips of a list that has them all): one cut in half looks like a mistake."""

    __gtype_name__ = "DigsikahWholeRow"

    def __init__(self, spacing=8, **kwargs):
        super().__init__(**kwargs)
        self.spacing = spacing

    def append(self, child):
        child.set_parent(self)

    def remove(self, child):
        child.unparent()

    def _get_children(self):

        child = self.get_first_child()

        while child is not None:
            if child.get_visible():
                yield child

            child = child.get_next_sibling()

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, orientation, _for_size):

        sizes = [child.measure(orientation, -1)[1] for child in self._get_children()]

        if not sizes:
            return 0, 0, -1, -1

        if orientation == Gtk.Orientation.HORIZONTAL:
            from pynicotine.gtkgui.widgets.theme import get_ui_scale
            return 0, sum(sizes) + round(self.spacing * get_ui_scale()) * (len(sizes) - 1), -1, -1

        return max(sizes), max(sizes), -1, -1

    def do_size_allocate(self, width, height, _baseline):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        spacing = round(self.spacing * get_ui_scale())
        position = 0
        fits = True

        for child in self._get_children():
            child_width = child.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            fits = fits and position + child_width <= width
            child.set_child_visible(fits)

            if fits:
                point = Graphene.Point()
                point.x = position
                point.y = 0
                child.allocate(child_width, height, -1, Gsk.Transform().translate(point))
                position += child_width + spacing

    def do_dispose(self):
        while (child := self.get_first_child()) is not None:
            child.unparent()


def readable_text(label, letters=60, centred=False):
    """The label of a text in sentences, in lines of 60 letters at most, the limit of the Windows typography guidelines:
    in longer ones the eye loses the start of the next line. (With the label's own max-width-chars, which counts wide
    letters, the lines came out much longer, and longer still when the row was tall enough for two.)"""

    cache = {}

    def get_maximum():
        layout = label.get_layout().copy()
        key = (layout.get_text(), layout.get_context().get_font_description().to_string(), label.get_scale_factor())

        if key not in cache:
            cache.clear()
            cache[key] = _get_reading_width(layout, letters)

        return cache[key] + label.get_margin_start() + label.get_margin_end()

    clamp = Clamp(tie_label_words(label), 0, start=not centred, maximum_callback=get_maximum)
    # A hidden text takes its place with it, and the space the box leaves around it
    label.bind_property("visible", clamp, "visible", GObject.BindingFlags.SYNC_CREATE)
    return clamp


CARD_TEXT_WIDTH = 540
CARD_TEXT_LAST_LETTERS = 18


def card_width(label):
    """A line of a Settings card, no wider than its texts."""

    label.add_css_class("sd-card-text")
    clamp = Clamp(label, CARD_TEXT_WIDTH, start=True)
    label.bind_property("visible", clamp, "visible", GObject.BindingFlags.SYNC_CREATE)
    return clamp


def card_text(label):
    """The label of a short text in a box: a card of Settings, a note, what a list says when it's empty. It's one or two
    sentences, looked up and not read one after another: at 60 letters it left half of the box empty, and up to the
    control, as in a SettingsCard, it ran too close to it. So it's wider than a text to read, but always leaves free
    space before the control."""

    return card_width(tie_label_words(label, CARD_TEXT_LAST_LETTERS))


def pane_text(label):
    """The same in a side pane, where a line holds some 50 letters: keeping the last words together there leaves a hole
    in the line above. Only the last one never goes alone."""

    return card_width(tie_label_words(label))


def make_texts_readable(box):
    """The same for every text that wraps already inside a box, such as the body of a dialog. Not for the whole text of
    a license, which comes with lines of its own, nor for a path, which isn't read as a sentence."""

    child = box.get_first_child()

    while child is not None:
        next_child = child.get_next_sibling()

        if not isinstance(child, Gtk.Label):
            if not isinstance(child, Clamp):
                make_texts_readable(child)

        elif isinstance(box, Gtk.Box) and child.get_wrap() and child.get_ellipsize() == Pango.EllipsizeMode.NONE \
                and len(child.get_text()) < 2000 and not child.has_css_class("sd-path"):
            previous_child = child.get_prev_sibling()
            box.remove(child)
            box.insert_child_after(readable_text(child, centred=child.get_justify() == Gtk.Justification.CENTER),
                                   previous_child)

        child = next_child


def _get_reading_width(layout, letters):
    """The widest the text can be with no line over that many letters."""

    layout.set_width(-1)
    text = layout.get_text()
    longest = max(len(line) for line in text.split("\n"))
    width = layout.get_size()[0]

    if longest <= letters:
        return width // Pango.SCALE + 2

    letter_width = width // longest
    text = text.encode("utf-8")
    width = letter_width * (letters + 4)

    while width > letter_width * letters // 2:
        layout.set_width(width)
        lines = (layout.get_line_readonly(number) for number in range(layout.get_line_count()))

        if all(len(text[line.start_index:line.start_index + line.length].decode("utf-8").rstrip()) <= letters
               for line in lines):
            break

        width -= letter_width // 2

    return width // Pango.SCALE


FIELD_WIDTH = 360


def form_field(field):
    """What you write in, or a list of it, at the left and as wide as what goes there, never as the room there is
    (Learn, Forms: 400 for a name, 200 for a city). In a narrow card it shrinks."""

    return Clamp(field, FIELD_WIDTH, start=True)


class PageColumn(Clamp):
    """The centred column of the pages of Settings and Help. The widths are those of the cards you see: the margins of
    the page go outside them. On a big screen the cards stop at the maximum, as in Windows 11 Settings; in a smaller
    window they shrink and keep free space on both sides, and only below the comfortable width do they use it."""

    __gtype_name__ = "DigsikahPageColumn"

    COMFORTABLE_WIDTH = 796
    SIDE_SPACE = 144

    def _get_maximum(self, width=0):

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        scale = get_ui_scale()
        cards_width = int(min(self.maximum * scale, max(self.COMFORTABLE_WIDTH * scale,
                                                        width - 2 * self.SIDE_SPACE * scale)))
        return cards_width + self.child.get_margin_start() + self.child.get_margin_end()


class FieldWidth(Gtk.Widget):
    """The main field of a bar (search, username...), like Windows' AutoSuggestBox: it grows with the window up to a
    readable width and then stops, and the buttons stay right after it. Otherwise it stretches from edge to edge
    on a big screen. In a narrow window it shrinks."""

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
    """A column as wide as its child's minimum (its size request), whatever the height of the page: a box of columns
    measures each one's width for the page's height, and a column with long wrapped text then grew wider to be
    shorter."""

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

        # The height is always the one at the column's own width. The box of columns can ask for the height at a wider
        # width than it then gives, and the end of a long card was cut off and couldn't be scrolled to
        width, _natural, _min_baseline, _nat_baseline = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)
        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, width)
        return minimum, max(minimum, natural), -1, -1

    def do_size_allocate(self, width, height, baseline):
        self.child.allocate(width, height, baseline, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class StickyColumn(Gtk.Widget):
    """A column that is shorter than what it has beside it, and goes down with the page to stay in sight until its end,
    as position: sticky on the web."""

    __gtype_name__ = "DigsikahStickyColumn"

    def __init__(self, child, scrolled):
        """child: its size request is the width of the column. scrolled: the Gtk.ScrolledWindow of the page."""

        super().__init__(hexpand=False)
        self.child = child
        self.adjustment = scrolled.get_vadjustment()
        self.scrolled = scrolled
        self.hidden_height = 0  # what has gone by over the window
        self._handlers = ()
        child.set_parent(self)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, *_args):
        self._handlers = [self.adjustment.connect(signal, self._on_scrolled) for signal in ("value-changed", "changed")]
        self._on_scrolled()

    def _on_unmap(self, *_args):

        for handler in self._handlers:
            self.adjustment.disconnect(handler)

        self._handlers = ()

    def _on_scrolled(self, *_args):

        content = self.scrolled.get_child()
        content = content.get_child() if isinstance(content, Gtk.Viewport) else content
        is_known, point = self.compute_point(content, Graphene.Point())

        if not is_known:
            return

        hidden_height = max(0, round(self.adjustment.get_value() - point.y))

        if hidden_height != self.hidden_height:
            old_top = self._get_top(self.get_height())
            self.hidden_height = hidden_height

            if self._get_top(self.get_height()) != old_top:
                self.queue_allocate()

    def _get_child_height(self):
        width = self.child.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        return self.child.measure(Gtk.Orientation.VERTICAL, width)[1]

    def _get_top(self, height):

        child_height = self._get_child_height()

        if child_height > self.adjustment.get_page_size():
            # Its end would never be seen while the songs go by
            return 0

        return max(0, min(self.hidden_height, height - child_height))

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, _for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            width = self.child.measure(orientation, -1)[0]
            return width, width, -1, -1

        height = self._get_child_height()
        return height, height, -1, -1

    def do_size_allocate(self, width, height, _baseline):
        self.child.allocate(width, self._get_child_height(), -1, Gsk.Transform().translate(
            Graphene.Point().init(0, self._get_top(height))))

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class AdaptiveWidth(Gtk.Widget):
    """Says how wide it is, on_width(width), so its content is arranged for that width. What it holds now never sets the
    minimum width of the window: a page opened in a narrow window would make it wider before it could adapt."""

    __gtype_name__ = "DigsikahAdaptiveWidth"

    def __init__(self, child, minimum, on_width):

        super().__init__(hexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.child = child
        self.minimum = minimum
        self.on_width = on_width
        self.width = 0
        child.set_parent(self)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _get_child_width(self, width):
        return max(width, self.child.measure(Gtk.Orientation.HORIZONTAL, -1)[0])

    def do_measure(self, orientation, for_size):

        if orientation == Gtk.Orientation.HORIZONTAL:
            from pynicotine.gtkgui.widgets.theme import get_ui_scale  # pylint: disable=import-outside-toplevel
            minimum = round(self.minimum * get_ui_scale())
            return minimum, max(minimum, self.child.measure(orientation, -1)[1]), -1, -1

        if for_size >= 0:
            for_size = self._get_child_width(for_size)

        minimum, natural, _min_baseline, _nat_baseline = self.child.measure(orientation, for_size)
        return minimum, natural, -1, -1

    def do_size_allocate(self, width, height, _baseline):

        if width != self.width:
            self.width = width
            # The content can't change while it's being given its place
            after_layout(self, self.on_width, width)

        child_width = self._get_child_width(width)
        self.child.allocate(child_width, max(height, self.child.measure(Gtk.Orientation.VERTICAL, child_width)[0]),
                            -1, None)

    def do_dispose(self):

        if self.child is not None:
            self.child.unparent()
            self.child = None


class ShrinkableWidth(Gtk.Widget):
    """A column of a fixed width that can still shrink in a narrow window: its natural width is `width`, its minimum
    `minimum`. All the rows of a list shrink the same, so they stay lined up; a fixed width request made the
    window wider than a 1366 px screen."""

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
        self._cancel_check = None
        child.set_parent(self)
        # Hiding the child (Following without anyone picked) hides the watcher too, with its box spacing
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

        if is_narrow != self.is_narrow and self._cancel_check is None:
            self._cancel_check = after_layout(self, self._check_width)

    def _check_width(self):

        self._cancel_check = None
        width = self.get_width()

        if width <= 0:
            return

        from pynicotine.gtkgui.widgets.theme import get_ui_scale
        is_narrow = width < int(self.threshold * get_ui_scale())

        if is_narrow != self.is_narrow:
            self.is_narrow = is_narrow
            self.callback(is_narrow)

    def do_dispose(self):

        if self._cancel_check is not None:
            self._cancel_check()
            self._cancel_check = None

        if self.child is not None:
            self.child.unparent()
            self.child = None
