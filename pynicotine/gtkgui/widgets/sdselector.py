# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bar of a selector ("Users | Rooms | Discover", "Light | Dark | System"): its chosen piece slides to the one you
pick. The look of the piece is still the CSS one of the chosen button; while it slides, the bar paints it on its way,
under the texts, and the buttons involved only paint their content. With the animations of Windows off, it jumps.

It answers as you press, not as you let go, like the tabs of a browser, and the piece is on its way in the first frame
after that: waiting for either made it feel slow. The one that is already chosen gives way a little and springs back."""

from time import monotonic

from gi.repository import GLib
from gi.repository import GObject
from gi.repository import Gdk
from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import ChoiceBox
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import KNOCK_DURATION
from pynicotine.gtkgui.widgets.sdslide import bezier
from pynicotine.gtkgui.widgets.sdslide import get_knock
from pynicotine.gtkgui.widgets.sdslide import widget_rect
from pynicotine.gtkgui.widgets.theme import get_ui_scale

DURATION = 0.25                   # seconds, the usual one of Windows' controls
# Not their curve (0.55, 0.55, 0, 1): it covers more than half of the way in three frames, and in something this big it
# looked like a leap. This one is halfway as soon, at an even pace
EASE = bezier(0.25, 0.1, 0.25, 1)
ARRIVED = 3                       # px: with this left, nobody sees it isn't there yet
KNOCK = 2.5               # px that each side of the piece gives way
MOVED_PAGE = 0.2        # the bar of Social is off the screen for a moment when it goes from one page to another
EDGE = 8                 # px outside the bar where a press is still meant for it


class SelectorBar(ChoiceBox):
    """A row of toggle buttons with one chosen, whoever chooses it (a click, a group, the program)."""

    __gtype_name__ = "SdSelectorBar"

    def __init__(self, **kwargs):

        super().__init__(**kwargs)
        self._chosen = None
        self._from_button = None
        self._from_rect = None      # where the piece left from
        self.piece_rect = None      # where it is now, or None when it isn't sliding
        self._unmapped_at = 0
        self._arrival_callback = None
        self._motion = Motion(self, DURATION, self._on_step, self._forget)
        self._knock_motion = Motion(self, KNOCK_DURATION, self._on_knock_step, self._forget_knock, delays_work=False)
        self.connect("unmap", self._on_unmap)

        press = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        press.connect("pressed", self._on_pressed)
        self.add_controller(press)

    def append(self, child):  # pylint: disable=arguments-differ

        super().append(child)
        _reserve_name_room(child)
        child.connect("notify::active", self._on_active_changed)
        child.connect("clicked", self._on_clicked)

        if child.get_active():
            self._chosen = child

    def remove(self, child):  # pylint: disable=arguments-differ

        if child in {self._chosen, self._from_button}:
            self._chosen = None
            self._finish()

        super().remove(child)

    def forget_chosen(self):
        """The next one that is chosen appears in its place."""

        self._chosen = None
        self._finish()

    def set_pace(self, duration=DURATION):
        """For the next slides."""

        self._motion.duration = duration

    def is_sliding(self):
        return self._motion.is_running()

    def slide_from(self, button):
        """The piece comes from this button to the chosen one: for pages with a bar each, where the one you see was
        already as it is."""

        if self._chosen is not None and button is not self._chosen:
            self._start(button, None)

    def call_when_there(self, callback):
        """For what takes a while and would leave the piece frozen, such as painting the whole program in the other
        theme: the piece answers the click at once, and callback() runs as it arrives. Now, if it isn't sliding. Only
        the last one counts, if you choose again on the way."""

        if self.is_sliding():
            self._arrival_callback = callback
        else:
            callback()

    def _on_step(self, _progress):

        self.queue_draw()

        if self._arrival_callback is None or self.piece_rect is None:
            return

        to_rect = widget_rect(self._chosen, self)

        if to_rect is not None and abs(to_rect[0] - self.piece_rect[0]) < ARRIVED:
            # The rest of the way takes 60 ms more, and nobody would see it
            self._finish()

    def _get_buttons(self):

        button = self.get_first_child()

        while button is not None:
            yield button
            button = button.get_next_sibling()

    def _get_button_at(self, x, y):
        """The piece there, or the nearest one: between two of them, or at the edge, it's no miss."""

        def get_distance(button):

            left, top, width, height = widget_rect(button, self)
            return max(left - x, x - left - width, 0) + max(top - y, y - top - height, 0)

        return min((button for button in self._get_buttons() if button.get_visible()), key=get_distance, default=None)

    def _on_pressed(self, gesture, _num_press, x, y):

        if not (-EDGE <= x <= self.get_width() + EDGE and -EDGE <= y <= self.get_height() + EDGE):
            # The mouse jumped here from a control elsewhere, and GTK still thinks that it's over this one
            return

        button = self._get_button_at(x, y)

        if not isinstance(button, Gtk.ToggleButton) or not button.is_sensitive():
            return

        # Letting go does nothing more
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        if button.get_focus_on_click():
            button.grab_focus()

        button.emit("clicked")

    def _on_clicked(self, button):
        """With the mouse or with the keyboard. If it has just been chosen, it's on its way."""

        settings = Gtk.Settings.get_default()

        if settings is not None and not settings.props.gtk_enable_animations:
            return

        is_moving = self.is_sliding() or self._knock_motion.is_running()

        if button is self._chosen and self.get_mapped() and not is_moving:
            self._knock_motion.start(is_ready=True)

    def _on_knock_step(self, progress):

        rect = widget_rect(self._chosen, self) if self._chosen is not None else None

        if rect is None:
            self.piece_rect = None
            return

        # Out of its place it would be over the edge of the bar, so it only goes in
        inset = max(0, KNOCK * get_ui_scale() * get_knock(progress))
        left, top, width, height = rect
        self.piece_rect = (left + inset, top + inset, width - 2 * inset, height - 2 * inset)
        self.queue_draw()

    def _forget_knock(self):
        self.piece_rect = None
        self.queue_draw()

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

        self._knock_motion.stop()
        self._from_button = from_button
        self._from_rect = self.piece_rect = from_rect
        self._motion.start(is_ready=True)
        self.queue_draw()

    def _finish(self):

        self._knock_motion.stop()
        self._motion.stop()
        self._forget()

    def _forget(self):

        self._from_button = self._from_rect = self.piece_rect = None
        self.queue_draw()

        callback, self._arrival_callback = self._arrival_callback, None

        if callback is not None:
            # After the frame with the piece in its place
            idle_add(_call_once, callback)

    def _update_rect(self):
        """Where the piece goes now. The places are asked for in every frame, as a number beside a name can come or go
        meanwhile and move them."""

        to_rect = widget_rect(self._chosen, self)

        if self._from_rect is None:
            self._from_rect = widget_rect(self._from_button, self)

        if to_rect is None or self._from_rect is None:
            self.piece_rect = None
            return

        amount = EASE(self._motion.progress)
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


def _call_once(callback):
    callback()
    return GLib.SOURCE_REMOVE


def _reserve_name_room(button):
    """The name of the chosen piece is in semibold, which usually is wider: each one always has the room that its name
    needs in both weights, so it's never cut and the pieces don't move when you go from one to another. With the widths
    of the letters rounded to whole pixels, as Windows does, the normal weight can be the wide one."""

    content = button.get_child()
    label = content if isinstance(content, Gtk.Label) else content.get_first_child()

    if not isinstance(label, Gtk.Label):
        return

    overlay = Gtk.Overlay(child=_new_room_label(label, "sd-semibold"))
    normal_label = _new_room_label(label, "sd-normal")
    overlay.add_overlay(normal_label)
    overlay.set_measure_overlay(normal_label, True)

    if content is label:
        button.set_child(overlay)
    else:
        content.remove(label)
        content.prepend(overlay)

    overlay.add_overlay(label)
    label.bind_property("visible", overlay, "visible", GObject.BindingFlags.SYNC_CREATE)


def _new_room_label(label, weight_class):
    """The same name in one of the weights. Nobody sees it: it only takes the room."""

    room_label = Gtk.Label(accessible_role=Gtk.AccessibleRole.PRESENTATION, can_target=False)
    room_label.add_css_class("sd-selector-room")
    room_label.add_css_class(weight_class)

    for name in ("label", "ellipsize", "max-width-chars"):
        label.bind_property(name, room_label, name, GObject.BindingFlags.SYNC_CREATE)

    return room_label
