# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The icon of the button to follow someone: a person with a +, and once you follow them the same person with a ✓, in
the accent color. As you click, the two lines of the + turn into the two of the ✓. Still, it's an icon of Fluent; on its
way, this paints it. With the animations of Windows off, it changes at once."""

from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdslide import ICON_DURATION
from pynicotine.gtkgui.widgets.sdslide import ICON_EASE
from pynicotine.gtkgui.widgets.theme import add_css_class

FOLLOW_ICON = "sd-person-add-symbolic"
FOLLOWING_ICON = "sd-person-check-symbolic"

# In a 16 px icon
SIZE = 16
LINE_WIDTH = 1
PERSON = Gsk.Path.parse(
    "M6.22 13.96C3.55 13.66 2 11.8 2 10v-.5C2 8.67 2.67 8 3.5 8h2.1q-.24.48-.4 1H3.5a.5.5 0 0 0-.5.5v.5"
    "c0 1.13.88 2.33 2.5 2.8q.3.63.72 1.16m3.4-8.9a2.75 2.75 0 1 0-3.3 1.86q.48-.56 1.08-.97a1.76 1.76 0 0 1-2.15-1.7 "
    "1.75 1.75 0 1 1 3 1.23q.65-.3 1.38-.41")
DISC = Gsk.Path.parse("M10.5 15a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9z")
PLUS_LINES = (((8.5, 10.5), (12.5, 10.5)), ((10.5, 12.5), (10.5, 8.5)))
CHECK_LINES = (((8.5, 11), (9.5, 12)), ((9.5, 12), (12.5, 9)))


class FollowIcon(Gtk.Box):

    __gtype_name__ = "SdFollowIcon"

    def __init__(self, is_followed, has_changed=False):
        """has_changed: you have just clicked, and it comes from the other icon."""

        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, visible=True)
        self.append(Gtk.Image(icon_name=FOLLOWING_ICON if is_followed else FOLLOW_ICON, visible=True))
        self.is_followed = is_followed
        self._has_changed = has_changed
        self._motion = Motion(self, ICON_DURATION, lambda _progress: self.queue_draw(), self.queue_draw)
        add_css_class(self, "sd-follow-icon")

        if is_followed:
            add_css_class(self, "sd-following")

        self.connect("map", self._on_map)

    def is_moving(self):
        return self._motion.is_running()

    def _on_map(self, *_args):

        if self._has_changed and animations_enabled():
            self._motion.start()

        self._has_changed = False

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if not self.is_moving():
            self.snapshot_child(self.get_first_child(), snapshot)
            return

        amount = ICON_EASE(self._motion.progress)

        snapshot.save()
        # As big as the icon, which grows with the size of the text in Windows
        snapshot.scale(self.get_width() / SIZE, self.get_height() / SIZE)
        paint_icon(snapshot, self.get_color(), amount if self.is_followed else 1 - amount)
        snapshot.restore()


def paint_icon(snapshot, color, check):
    """check: from 0 (the +) to 1 (the ✓)."""

    snapshot.append_fill(PERSON, Gsk.FillRule.WINDING, color)

    # The mark is a hole in the disc
    snapshot.push_mask(Gsk.MaskMode.INVERTED_ALPHA)
    mark = Gsk.PathBuilder.new()

    for plus_line, check_line in zip(PLUS_LINES, CHECK_LINES):
        (start_x, start_y), (end_x, end_y) = (
            tuple(plus + (tick - plus) * check for plus, tick in zip(plus_point, check_point))
            for plus_point, check_point in zip(plus_line, check_line))
        mark.move_to(start_x, start_y)
        mark.line_to(end_x, end_y)

    stroke = Gsk.Stroke.new(LINE_WIDTH)
    stroke.set_line_cap(Gsk.LineCap.ROUND)
    stroke.set_line_join(Gsk.LineJoin.ROUND)
    snapshot.append_stroke(mark.to_path(), stroke, color)
    snapshot.pop()

    snapshot.push_fill(DISC, Gsk.FillRule.WINDING)
    snapshot.append_color(color, Graphene.Rect().init(0, 0, SIZE, SIZE))
    snapshot.pop()
    snapshot.pop()
