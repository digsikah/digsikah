# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A jump inside a long list, as a movement. The list goes at once to its new place, and this widget, over it, slides
what was in sight away and the new part in, together. Close by, it's what scrolling there looks like. Further away, the
way there is one page: the old part and the new one go by side by side, without the hundreds of rows between them."""

from gi.repository import Graphene
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdmotion import Motion
from pynicotine.gtkgui.widgets.sdpagemotion import flatten
from pynicotine.gtkgui.widgets.sdselector import DURATION  # its piece slides at the same time: they go together
from pynicotine.gtkgui.widgets.sdselector import EASE


class JumpMotion(Gtk.Widget):
    """Over the Gtk.ScrolledWindow, which it hides while it moves: hold(), move the list, and go() once it's there."""

    __gtype_name__ = "DigsikahJumpMotion"

    def __init__(self, scrolled):

        super().__init__(can_target=False, overflow=Gtk.Overflow.HIDDEN, visible=False,
                         accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.scrolled = scrolled
        self.is_held = False      # from hold() until it ends
        self._old_part = None
        self._new_part = None
        self._distance = 0        # how far the content goes: up when it's over 0
        self._motion = Motion(self, DURATION, self._on_step, self._on_end)
        # Off the screen there are no frames: the list would stay hidden
        self.connect("unmap", lambda *_args: self.finish())

    def hold(self):
        """What is in sight stays there while the list moves. Halfway through another jump, it goes on from there."""

        snapshot = Gtk.Snapshot()

        if self.is_held:
            self._paint_parts(snapshot)
        else:
            self._paint_list(snapshot)

        old_part = snapshot.to_node()
        self._stop()
        self._old_part = old_part
        self._new_part = None
        self._distance = 0
        self.is_held = True
        self.scrolled.set_opacity(0)
        self.set_visible(True)
        self.queue_draw()

    def go(self, distance):

        page = self.scrolled.get_height()
        self._distance = max(-page, min(page, distance))

        if abs(self._distance) < 1:
            self.finish()
            return

        self._old_part = flatten(self, self._old_part)
        self._motion.start(is_ready=True)
        self.queue_draw()

    def is_moving(self):
        return self._motion.is_running()

    def finish(self):
        """Straight to the end."""

        if self.is_held:
            self._stop()
            self._show_list()

    def _stop(self):
        self.is_held = False
        self._motion.stop()

    def _on_step(self, _progress):
        self.queue_draw()

    def _on_end(self):
        if self.is_held:
            self._show_list()

    def _show_list(self):

        self.is_held = False
        self._old_part = self._new_part = None
        self.scrolled.set_opacity(1)
        self.set_visible(False)

    def _paint_list(self, snapshot):
        self.scrolled.snapshot_child(self.scrolled.get_child(), snapshot)

    def _paint_parts(self, snapshot):

        width, page = self.scrolled.get_width(), self.scrolled.get_height()
        moved = self._distance * EASE(self._motion.progress) if self._distance else 0

        for part, top in ((self._old_part, -moved), (self._new_part, self._distance - moved)):
            if part is None:
                continue

            snapshot.save()
            snapshot.translate(Graphene.Point().init(0, top))
            snapshot.push_clip(Graphene.Rect().init(0, 0, width, page))
            snapshot.append_node(part)
            snapshot.pop()
            snapshot.restore()

    def _keep_new_part(self):
        """One image, as the old part. With the covers painted again in every frame, half of the frames came late. A
        cover that is still being read is there when it ends."""

        snapshot = Gtk.Snapshot()
        self._paint_list(snapshot)
        self._new_part = flatten(self, snapshot.to_node())

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        if self._distance and self._new_part is None:
            # Not before: the rows get their place in this frame
            self._keep_new_part()
            # It leaves now: the time that the image took isn't a part of the way
            self._motion.start(is_ready=True)

        snapshot.push_clip(Graphene.Rect().init(0, 0, self.get_width(), self.get_height()))
        self._paint_parts(snapshot)
        snapshot.pop()
        self.scrolled.snapshot_child(self.scrolled.get_vscrollbar(), snapshot)
