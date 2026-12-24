# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bar of a selector ("Users | Rooms | Discover", "Light | Dark | System"): its chosen piece slides to the one you
pick. The look of the piece is still the CSS one of the chosen button; while it slides, the bar paints it on its way,
under the texts, and the buttons involved only paint their content. With the animations of Windows off, it jumps."""

from time import monotonic

from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdslide import bezier
from pynicotine.gtkgui.widgets.sdslide import widget_rect

DURATION = 0.333                   # seconds, the longest of Windows' point to point movements
EASE = bezier(0.55, 0.55, 0, 1)   # and their curve: it leaves at once and slows down for a long time
MAX_FRAME = 0.034       # a page that takes long to paint makes the piece wait, not skip a part of the way
MAX_WAIT = 1.5          # the bar went off the screen halfway: nothing left to slide when it's back
MOVED_PAGE = 0.2        # the bar of Social is off the screen for a moment when it goes from one page to another


class SelectorBar(Gtk.Box):
    """A row of toggle buttons with one chosen, whoever chooses it (a click, a group, the program)."""

    __gtype_name__ = "SdSelectorBar"

    def __init__(self, **kwargs):

        super().__init__(**kwargs)
        self._chosen = None
        self._from_button = None
        self._from_rect = None      # where the piece left from
        self.piece_rect = None           # where it is now, or None when it isn't sliding
        self._progress = 0
        self._last_frame_time = None
        self._started_at = 0
        self._unmapped_at = 0
        self._tick_id = None
        self.connect("unmap", self._on_unmap)

    def append(self, child):  # pylint: disable=arguments-differ

        super().append(child)
        _reserve_semibold_room(child)
        child.connect("notify::active", self._on_active_changed)

        if child.get_active():
            self._chosen = child

    def is_sliding(self):
        return self._tick_id is not None

    def slide_from(self, button):
        """The piece comes from this button to the chosen one: for pages with a bar each, where the one you see was
        already as it is."""

        if self._chosen is not None and button is not self._chosen:
            self._start(button, None)

    def _get_buttons(self):

        button = self.get_first_child()

        while button is not None:
            yield button
            button = button.get_next_sibling()

    def _on_unmap(self, *_args):
        self._unmapped_at = monotonic()

    def _on_active_changed(self, *_args):

        # Halfway through a change there are two chosen, or none
        chosen = [button for button in self._get_buttons() if button.get_active()]

        if len(chosen) != 1 or chosen[0] is self._chosen:
            return

        previous, self._chosen = self._chosen, chosen[0]

        if previous is None or not previous.get_visible():
            self._finish()
            return

        if not self.get_mapped() and monotonic() - self._unmapped_at > MOVED_PAGE:
            self._finish()
            return

        self._start(previous, self.piece_rect or widget_rect(previous, self))

    def _start(self, from_button, from_rect):

        settings = Gtk.Settings.get_default()

        if settings is not None and not settings.props.gtk_enable_animations:
            self._finish()
            return

        self._from_button = from_button
        self._from_rect = self.piece_rect = from_rect
        self._progress = 0
        self._last_frame_time = None
        self._started_at = monotonic()

        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_tick)

        self.queue_draw()

    def _on_tick(self, _widget, frame_clock):

        now = frame_clock.get_frame_time() / 1_000_000

        if self._last_frame_time is not None:
            self._progress += min(now - self._last_frame_time, MAX_FRAME) / DURATION

        self._last_frame_time = now

        if self._progress >= 1 or monotonic() - self._started_at > MAX_WAIT:
            self._tick_id = None
            self._finish()
            return GLib.SOURCE_REMOVE

        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _finish(self):

        if self._tick_id is not None:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = None

        self._from_button = self._from_rect = self.piece_rect = None
        self.queue_draw()

    def _update_rect(self):
        """Where the piece goes now. The places are asked for in every frame, as a number beside a name can come or go
        meanwhile and move them."""

        to_rect = widget_rect(self._chosen, self)

        if self._from_rect is None:
            self._from_rect = widget_rect(self._from_button, self)

        if to_rect is None or self._from_rect is None:
            self.piece_rect = None
            return

        amount = EASE(self._progress)
        self.piece_rect = tuple(start + (end - start) * amount for start, end in zip(self._from_rect, to_rect))

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self.is_sliding():
            self._update_rect()

        if self.piece_rect is None:
            for button in self._get_buttons():
                self.snapshot_child(button, snapshot)
            return

        left, top, width, height = self.piece_rect

        # The fill, border and shadow of the chosen button, in another place
        snapshot.render_background(  # pylint: disable=no-member
            self._chosen.get_style_context(), left, top, width, height)

        for button in self._get_buttons():
            if not button.get_visible():
                continue

            rect = widget_rect(button, self)
            is_under = rect is not None and rect[0] < left + width and rect[0] + rect[2] > left

            if button in {self._chosen, self._from_button} or is_under:
                # Without its background: the divider at its edge would be over the piece
                self._snapshot_content(button, snapshot)
            else:
                self.snapshot_child(button, snapshot)

    def _snapshot_content(self, button, snapshot):

        content = button.get_child()
        is_valid, point = button.compute_point(self, Graphene.Point())

        if content is None or not is_valid:
            return

        snapshot.save()
        snapshot.translate(point)
        button.snapshot_child(content, snapshot)
        snapshot.restore()


def _reserve_semibold_room(button):
    """The name of the chosen piece is in semibold, which is wider: each one always has the room of its semibold name,
    so the pieces don't move when you go from one to another."""

    content = button.get_child()
    label = content if isinstance(content, Gtk.Label) else content.get_first_child()

    if not isinstance(label, Gtk.Label):
        return

    room_label = Gtk.Label(accessible_role=Gtk.AccessibleRole.PRESENTATION)
    room_label.add_css_class("sd-selector-room")
    label.bind_property("label", room_label, "label", GObject.BindingFlags.SYNC_CREATE)
    overlay = Gtk.Overlay(child=room_label)

    if content is label:
        button.set_child(overlay)
    else:
        content.remove(label)
        content.prepend(overlay)

    overlay.add_overlay(label)
    label.bind_property("visible", overlay, "visible", GObject.BindingFlags.SYNC_CREATE)
