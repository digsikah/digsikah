# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The icon of New message (a bubble with a +) and that of New room (a +), one in the place of the other as you go from
Conversations to Rooms: the + stays and grows or shrinks to its size, and the bubble is drawn or rubbed out around it,
from its tail. It takes longer than the change of page, which doesn't wait for it. Still, it's the Fluent icon; on its
way, this paints it. With the animations of Windows off, it changes at once."""

from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import ICON_DURATION
from pynicotine.gtkgui.widgets.sdslide import ICON_EASE

BUBBLE_ICON = "sd-fl-chat-add-symbolic"
PLUS_ICON = "sd-add-symbolic"

# In a 16 px icon: the middle of their 1 px lines
SIZE = 16
LINE_WIDTH = 1
BUBBLE = Gsk.Path.parse("M 1.5 14.5 L 2.44 11.35 A 6.5 6.5 0 1 1 4.65 13.56 Z")
BUBBLE_PLUS = (8, 3)        # its centre, and how far its arms go
PLAIN_PLUS = (7.83, 5.33)
SPECK = 0.08                # a shorter piece of the bubble than this looks like a speck, and the end of the way is slow


class AddIcon(Gtk.Box):

    __gtype_name__ = "SdAddIcon"

    def __init__(self, has_bubble):

        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, visible=True)
        self.append(Gtk.Image(icon_name=BUBBLE_ICON if has_bubble else PLUS_ICON, visible=True))
        self.has_bubble = has_bubble
        self._motion = Motion(
            self, ICON_DURATION, lambda _progress: self.queue_draw(), self.queue_draw, delays_work=False)

    def is_moving(self):
        return self._motion.is_running()

    def come_from_the_other(self):
        """It was already as it is, but you come from the page of the other one."""

        if self.get_mapped() and animations_enabled():
            self._motion.start(is_ready=True)
            self.queue_draw()

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if not self.is_moving():
            self.snapshot_child(self.get_first_child(), snapshot)
            return

        amount = ICON_EASE(self._motion.progress)

        snapshot.save()
        # As big as the icon, which grows with the size of the text in Windows
        snapshot.scale(self.get_width() / SIZE, self.get_height() / SIZE)
        paint_icon(snapshot, self.get_color(), amount if self.has_bubble else 1 - amount)
        snapshot.restore()


def paint_icon(snapshot, color, bubble):
    """bubble: how much of it there is, from 0 (New room) to 1 (New message)."""

    centre, arm = (plain + (small - plain) * bubble for small, plain in zip(BUBBLE_PLUS, PLAIN_PLUS))

    plus = Gsk.PathBuilder.new()
    plus.move_to(centre - arm, centre)
    plus.line_to(centre + arm, centre)
    plus.move_to(centre, centre - arm)
    plus.line_to(centre, centre + arm)
    snapshot.append_stroke(plus.to_path(), _get_stroke(), color)

    if (shown := (bubble - SPECK) / (1 - SPECK)) > 0:
        # One dash as long as the part that shows, and a gap that never ends
        stroke = _get_stroke()
        length = Gsk.PathMeasure.new(BUBBLE).get_length()

        if shown < 1:
            stroke.set_dash((length * shown, length))

        snapshot.append_stroke(BUBBLE, stroke, color)


def _get_stroke():

    stroke = Gsk.Stroke.new(LINE_WIDTH)
    stroke.set_line_cap(Gsk.LineCap.ROUND)
    stroke.set_line_join(Gsk.LineJoin.ROUND)
    return stroke
