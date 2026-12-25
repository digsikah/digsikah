# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A page made of cards that can be put in any order, or hidden, as Windows' widgets board. The cards always fill the
rows: three columns (two wide and a narrow one), or one under the other in a narrow window. A card that takes a whole
row stays in the middle, and the others go above or below it: dragged by their header onto another one, or with their
"…" menu, both swap places."""

from math import ceil
from math import hypot
from time import monotonic
from typing import NamedTuple

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Graphene
from gi.repository import Gsk
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.gtkgui.sdlayout import animations_enabled
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdslide import bezier
from pynicotine.gtkgui.widgets.theme import get_grab_cursor
from pynicotine.gtkgui.widgets.theme import get_ui_scale

GAP = 12
HEADER_HEIGHT = 49          # 48 and its line
NARROW_WIDTH = 296
CARD_HEIGHT = 312
LOW_CARD_HEIGHT = 264       # a row where no card is a list
ONE_COLUMN_WIDTH = 900      # narrower than this, one under the other
MIN_WIDTH = 296
CARDS_ABOVE_ROW = 3         # shown over the card that takes a whole row
DRAG_THRESHOLD = 6
SCROLL_EDGE = 72            # a card dragged this near the edge of the page scrolls it
SLIDE_TIME = 0.36
FADE_TIME = 0.24
EASE = bezier(0.2, 0.8, 0.2, 1)


class CardShape(NamedTuple):
    is_row: bool = False         # takes a whole row, always in the middle: it can be hidden, but not moved
    narrow_rank: int = 0         # the higher, the sooner it takes the narrow column
    is_low: bool = False         # its content fits in a low row
    is_never_narrow: bool = False


def keep_inside(left, card_width, board_width):
    """Where a dragged card is drawn: never out of the board by its sides, as the page would cut it"""

    return max(0, min(board_width - card_width, left))


def arrange(shapes, card_ids, is_default):
    """The rows for these cards, in order: [[(card id, width)]], where width is "wide", "narrow" or "rest" (what the
    others leave). No row has a hole. In the original order, each row puts its narrowest card in the narrow column;
    in a chosen order, nothing moves from where it was left, except a card that can't be narrow."""

    rows = []
    waiting = []

    def flush():

        if not waiting:
            return

        num_rows = ceil(len(waiting) / 3)
        sizes = [3] * num_rows

        # The rows with a card less are the last ones
        for index in range(3 * num_rows - len(waiting)):
            sizes[num_rows - 1 - index % num_rows] -= 1

        groups = []
        start = 0

        for size in sizes:
            group = waiting[start:start + size]
            start += size

            if is_default:
                group.sort(key=lambda card_id: shapes[card_id].narrow_rank)

            if len(group) == 3 and shapes[group[2]].is_never_narrow:
                group[1], group[2] = group[2], group[1]

            groups.append(group)

        def is_narrow(card_id):
            return shapes[card_id].narrow_rank > 0

        # With two cards in every row there is no narrow column to line up with
        are_halves = all(len(group) == 2 for group in groups) and not all(
            is_narrow(group[1]) and not is_narrow(group[0]) for group in groups)

        for group in groups:
            if len(group) == 1:
                rows.append([(group[0], "rest")])
            elif len(group) == 3:
                rows.append([(group[0], "wide"), (group[1], "wide"), (group[2], "narrow")])
            elif are_halves:
                rows.append([(group[0], "rest"), (group[1], "rest")])
            elif is_narrow(group[1]):
                rows.append([(group[0], "rest"), (group[1], "narrow")])
            else:
                rows.append([(group[0], "wide"), (group[1], "rest")])

        waiting.clear()

    for card_id in card_ids:
        if shapes[card_id].is_row:
            flush()
            rows.append([(card_id, "rest")])
        else:
            waiting.append(card_id)

    flush()
    return rows


def place_rows(shapes, card_ids, hidden=()):
    """The same order, with the cards that take a whole row after the first three that are shown."""

    others = [card_id for card_id in card_ids if not shapes[card_id].is_row]
    shown = [index for index, card_id in enumerate(others) if card_id not in hidden]
    index = shown[CARDS_ABOVE_ROW - 1] + 1 if len(shown) >= CARDS_ABOVE_ROW else len(others)
    return others[:index] + [card_id for card_id in card_ids if shapes[card_id].is_row] + others[index:]


def swap(shapes, card_ids, card_id, place, from_order=None):
    """card_id goes to a place of the order, and what was there takes its place. from_order: the order when it began to
    be dragged, so that of all the cards it goes over only the last one moves."""

    from_order = from_order or card_ids
    other_id = from_order[place]

    if shapes[card_id].is_row or shapes[other_id].is_row:
        return list(card_ids)

    swapped = {card_id: other_id, other_id: card_id}
    return [swapped.get(known_id, known_id) for known_id in from_order]


class BoardCard(Gtk.Box):
    """A card with its 48 px header (title, what the card adds, "…") and its content."""

    __gtype_name__ = "SdBoardCard"

    def __init__(self, card_id, shape, content, get_height=None):
        """get_height(width): for a card whose height depends on its width."""

        super().__init__(orientation=Gtk.Orientation.VERTICAL, overflow=Gtk.Overflow.HIDDEN)
        self.add_css_class("sd-card")
        self.add_css_class("sd-board-card")
        self.card_id = card_id
        self.shape = shape
        self.get_height_for = get_height
        self.on_size_changed = None  # called with the new width and height, for a card that shows less when it's small
        self.titles = ("", "")
        self.size = (0, 0)

        self.header = Gtk.Box(spacing=8)
        self.header.add_css_class("sd-board-header")

        if not shape.is_row:
            # The hand says the card can be moved
            self.header.set_cursor(get_grab_cursor())

        self.title_label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END,
                                     accessible_role=Gtk.AccessibleRole.HEADING)
        self.title_label.add_css_class("sd-box-title")
        self.header.append(self.title_label)
        self.extras = Gtk.Box(spacing=8, hexpand=True)
        self.header.append(self.extras)
        self.append(self.header)

        content.set_vexpand(True)
        self.append(content)

        self.menu_button = Gtk.MenuButton(icon_name="sd-more-symbolic", valign=Gtk.Align.CENTER,
                                          tooltip_text=_("Card options"))
        self.menu_button.add_css_class("sd-icon-button")
        self.menu_button.add_css_class("sd-board-menu")
        self.menu_button.set_cursor(Gdk.Cursor.new_from_name("default"))
        self.header.append(self.menu_button)

    @property
    def title(self):
        return self.titles[0]

    def set_titles(self, title, short_title=None):
        """short_title: for when the card is too narrow for the title."""

        self.titles = (title, short_title or title)
        self.menu_button.update_property([Gtk.AccessibleProperty.LABEL], [f"{_('Card options')}: {title}"])
        self._choose_title()

    def set_size(self, width, height):

        if (width, height) == self.size:
            return

        self.size = (width, height)
        self._choose_title()

        if self.on_size_changed is not None:
            self.on_size_changed(width, height)

    def _choose_title(self):

        title, short_title = self.titles

        width = self.size[0]

        if width and title != short_title:
            taken = round(64 * get_ui_scale()) + self.extras.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            layout = self.title_label.create_pango_layout(title)

            if layout.get_pixel_size()[0] > width - taken:
                title = short_title

        self.title_label.set_label(title)


class Board(Gtk.Widget):

    __gtype_name__ = "SdBoard"

    def __init__(self, on_changed, on_hidden):
        """on_changed(): another order, or other cards hidden. on_hidden(card): hidden from its own menu."""

        super().__init__(hexpand=True)
        self.add_css_class("sd-board")
        self.on_changed = on_changed
        self.on_hidden = on_hidden
        self.cards = {}
        self.order = []
        self.hidden = set()
        self.default_order = ()
        self.is_one_column = False
        self._places = {}          # card id: where it is now (x, y)
        self._from_places = {}     # where it leaves from
        self._appeared_at = {}
        self._moved_at = 0
        self._tick_id = None
        self._drag = None          # {"card_id", "x", "y", "start_x", "start_y", "width", "height", "order", "over"}
        self._pressed_id = None

        self._slot = Gtk.Box(visible=False, can_target=False)  # where the dragged card will fall
        self._slot.add_css_class("sd-board-slot")
        self._slot.set_parent(self)

        # On the board and not on each card: a moving card would carry the coordinates of its own gesture with it
        drag = Gtk.GestureDrag(button=Gdk.BUTTON_PRIMARY)
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        drag.connect("cancel", lambda *_args: self.cancel_drag())
        self.add_controller(drag)
        self._gesture = drag

        self._actions = Gio.SimpleActionGroup()

        for name, callback in (("before", self._on_move_before), ("after", self._on_move_after),
                               ("hide", self._on_hide)):
            action = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType("s"))
            action.connect("activate", callback)
            self._actions.add_action(action)

        self.insert_action_group("sdboard", self._actions)

    # Cards #

    def add_card(self, card):

        self.cards[card.card_id] = card
        self.order.append(card.card_id)
        self.default_order = tuple(self.order)
        card.set_parent(self)
        card.menu_button.set_create_popup_func(self._fill_menu, card.card_id)

    def set_state(self, order, hidden):
        """The saved order and hidden cards; what isn't known is ignored, and new cards go where they are by default."""

        known = [card_id for card_id in order if card_id in self.cards]

        for index, card_id in enumerate(self.default_order):
            if card_id not in known:
                known.insert(index, card_id)

        self.hidden = {card_id for card_id in hidden if card_id in self.cards}
        self.order = place_rows(self._shapes, known, self.hidden)
        self._update_children()
        self.queue_resize()

    @property
    def _shapes(self):
        return {card_id: card.shape for card_id, card in self.cards.items()}

    @property
    def visible_order(self):
        return [card_id for card_id in self.order if card_id not in self.hidden]

    @property
    def is_default(self):
        """Without the one in the middle, that may be elsewhere only because others are hidden."""

        return place_rows(self._shapes, self.order) == place_rows(self._shapes, self.default_order)

    def _update_children(self):

        for card_id, card in self.cards.items():
            card.set_visible(card_id not in self.hidden)

    def _change(self, order=None, hidden=None):
        """Goes to a new order or other cards, with the cards sliding."""

        self._from_places = dict(self._places)

        if order is not None:
            self.order = order

        if hidden is not None:
            for card_id in self.hidden - hidden:
                self._places.pop(card_id, None)
                self._from_places.pop(card_id, None)
                self._appeared_at[card_id] = monotonic()

            self.hidden = hidden
            self.order = place_rows(self._shapes, self.order, hidden)
            self._update_children()

        self._moved_at = monotonic()
        self._start_ticking()
        self.queue_resize()

    def reset(self):
        self._change(list(self.default_order), set())
        self.on_changed()

    def set_card_shown(self, card_id, is_shown):

        hidden = set(self.hidden)

        if is_shown:
            hidden.discard(card_id)
        else:
            hidden.add(card_id)

        self._change(hidden=hidden)
        self.on_changed()

    def _move(self, card_id, other_id, from_order=None):
        """card_id and what was in the place of other_id swap places."""

        order = swap(self._shapes, self.order, card_id, self.order.index(other_id), from_order)

        if order != self.order:
            self._change(order)

    def _get_neighbour(self, card_id, step):

        movable = [known_id for known_id in self.visible_order if not self.cards[known_id].shape.is_row]
        index = movable.index(card_id) + step
        return movable[index] if 0 <= index < len(movable) else None

    # Menu #

    def _fill_menu(self, menu_button, card_id):

        menu = Gio.Menu()
        section = Gio.Menu()
        rows = () if self.cards[card_id].shape.is_row else (
            (_("Move before"), "before", self._get_neighbour(card_id, -1) is not None),
            (_("Move after"), "after", self._get_neighbour(card_id, 1) is not None)
        )

        for label, action, is_enabled in rows:
            item = Gio.MenuItem.new(label, None)
            # An item with an action that doesn't exist is greyed out
            item.set_action_and_target_value(f"sdboard.{action}" if is_enabled else "sdboard.none",
                                             GLib.Variant("s", card_id))
            icon_name = get_menu_icon(label)

            if icon_name:
                item.set_icon(Gio.ThemedIcon.new(icon_name))

            section.append_item(item)

        menu.append_section(None, section)
        section = Gio.Menu()
        item = Gio.MenuItem.new(_("Hide this card"), None)
        item.set_action_and_target_value("sdboard.hide", GLib.Variant("s", card_id))
        item.set_icon(Gio.ThemedIcon.new(get_menu_icon(_("Hide this card"))))
        section.append_item(item)
        menu.append_section(None, section)
        menu_button.set_menu_model(menu)

    def _on_move_before(self, _action, parameter):
        self._move_step(parameter.get_string(), -1)

    def _on_move_after(self, _action, parameter):
        self._move_step(parameter.get_string(), 1)

    def _move_step(self, card_id, step):

        other_id = self._get_neighbour(card_id, step)

        if other_id is None:
            return

        self._move(card_id, other_id)
        self.on_changed()
        # The keyboard stays on the card, which is seen again if it left the page
        self.cards[card_id].menu_button.grab_focus()

    def _on_hide(self, _action, parameter):

        card_id = parameter.get_string()
        self.set_card_shown(card_id, False)
        self.on_hidden(self.cards[card_id])

    # Places #

    def _get_rects(self, width):
        """Where each card goes: {card id: (x, y, width, height)}, and the height of it all."""

        scale = get_ui_scale()
        gap = round(GAP * scale)
        narrow = round(NARROW_WIDTH * scale)
        wide = (width - narrow - 2 * gap) // 2
        rects = {}
        top = 0
        shapes = self._shapes

        if width < round(ONE_COLUMN_WIDTH * scale):
            rows = [[(card_id, "rest")] for card_id in self.visible_order]
        else:
            rows = arrange(shapes, self.visible_order, self.is_default)

        for row in rows:
            free = width - gap * (len(row) - 1) - sum(
                {"wide": wide, "narrow": narrow, "rest": 0}[size] for _card_id, size in row)
            num_rest = sum(1 for _card_id, size in row if size == "rest")
            left = 0
            is_low = all(shapes[card_id].is_low for card_id, _size in row)
            height = round((LOW_CARD_HEIGHT if is_low else CARD_HEIGHT) * scale)

            for index, (card_id, size) in enumerate(row):
                is_last = index == len(row) - 1
                card_width = {"wide": wide, "narrow": narrow, "rest": free // max(1, num_rest)}[size]

                if is_last:
                    card_width = width - left  # whatever rounding left over

                get_height = self.cards[card_id].get_height_for

                if get_height is not None:
                    height = get_height(card_width)

                rects[card_id] = (left, top, card_width, height)
                left += card_width + gap

            top += height + gap

        return rects, max(0, top - gap)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):

        minimum = round(MIN_WIDTH * get_ui_scale())

        if orientation == Gtk.Orientation.HORIZONTAL:
            return minimum, max(minimum, round(1288 * get_ui_scale())), -1, -1

        _rects, height = self._get_rects(max(minimum, for_size) if for_size > 0 else round(1288 * get_ui_scale()))
        return height, height, -1, -1

    def do_size_allocate(self, width, _height, _baseline):

        rects, _total_height = self._get_rects(width)
        self.is_one_column = width < round(ONE_COLUMN_WIDTH * get_ui_scale())
        progress = self._get_progress()

        for card_id, (goal_x, goal_y, card_width, card_height) in rects.items():
            card = self.cards[card_id]
            from_x, from_y = self._from_places.get(card_id, (goal_x, goal_y))
            pos_x = from_x + (goal_x - from_x) * progress
            pos_y = from_y + (goal_y - from_y) * progress

            if self._drag is not None and self._drag["card_id"] == card_id:
                pos_x = keep_inside(self._drag["x"], self._drag["width"], width)
                pos_y = self._drag["y"]
                _place(self._slot, goal_x, goal_y, card_width, card_height)
                card_width, card_height = self._drag["width"], self._drag["height"]

            self._places[card_id] = (pos_x, pos_y)
            _place(card, pos_x, pos_y, card_width, card_height)

            if card.size != (card_width, card_height):
                # Not now: a card that hides a column can't do it in the middle of getting its place
                GLib.idle_add(card.set_size, card_width, card_height)

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        dragged = self.cards[self._drag["card_id"]] if self._drag is not None else None

        if dragged is not None:
            self.snapshot_child(self._slot, snapshot)

        for card in self.cards.values():
            if card is not dragged and card.get_visible():
                self.snapshot_child(card, snapshot)

        if dragged is not None:
            # Over the others
            self.snapshot_child(dragged, snapshot)

    # Movement #

    def _get_progress(self):

        if not animations_enabled():
            return 1.0

        return EASE(max(0.0, min(1.0, (monotonic() - self._moved_at) / SLIDE_TIME)))

    def _start_ticking(self):

        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_tick)

    def _on_tick(self, *_args):

        now = monotonic()

        for card_id, appeared_at in list(self._appeared_at.items()):
            progress = min(1.0, (now - appeared_at) / FADE_TIME) if animations_enabled() else 1.0
            self.cards[card_id].set_opacity(progress)

            if progress >= 1:
                del self._appeared_at[card_id]

        if self._drag is not None:
            self._scroll_while_dragging()

        self.queue_allocate()

        if self._drag is None and not self._appeared_at and now - self._moved_at > SLIDE_TIME + 0.05:
            self._from_places = {}
            self._tick_id = None
            return GLib.SOURCE_REMOVE

        return GLib.SOURCE_CONTINUE

    # Dragging #

    def _get_card_at(self, pos_x, pos_y):

        rects, _height = self._get_rects(self.get_width())

        for card_id, (left, top, width, height) in rects.items():
            if left <= pos_x < left + width and top <= pos_y < top + height:
                return card_id

        return None

    def _is_on_button(self, pos_x, pos_y):
        """A press on a button of the header is a click, also when the pointer moves a little before it's released."""

        widget = self.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)
        return widget is not None and (
            isinstance(widget, (Gtk.Button, Gtk.DropDown))
            or widget.get_ancestor(Gtk.Button) is not None or widget.get_ancestor(Gtk.DropDown) is not None)

    def _on_drag_begin(self, gesture, pos_x, pos_y):

        card_id = self._get_card_at(pos_x, pos_y)
        self._pressed_id = None

        if card_id is not None and not self.cards[card_id].shape.is_row:
            _left, top = self._places.get(card_id, (0, 0))

            if pos_y - top < round(HEADER_HEIGHT * get_ui_scale()) and not self._is_on_button(pos_x, pos_y):
                self._pressed_id = card_id
                return

        gesture.set_state(Gtk.EventSequenceState.DENIED)

    def _on_drag_update(self, gesture, offset_x, offset_y):

        card_id = self._pressed_id

        if card_id is None:
            return

        if self._drag is None:
            if hypot(offset_x, offset_y) < DRAG_THRESHOLD:
                return

            gesture.set_state(Gtk.EventSequenceState.CLAIMED)
            card = self.cards[card_id]
            left, top = self._places[card_id]
            self._drag = {
                "card_id": card_id, "x": left, "y": top, "start_x": left, "start_y": top,
                "width": card.get_width(), "height": card.get_height(), "order": list(self.order), "over": None
            }
            self._slot.set_visible(True)
            card.add_css_class("sd-lifted")
            card.header.set_cursor(get_grab_cursor(is_grabbing=True))
            self._start_ticking()

        self._drag["x"] = self._drag["start_x"] + offset_x
        self._drag["y"] = self._drag["start_y"] + offset_y
        _success, start_x, start_y = gesture.get_start_point()
        self._pass_over(start_x + offset_x, start_y + offset_y)

    def _pass_over(self, pos_x, pos_y):

        over = self._get_card_at(pos_x, pos_y)
        card_id = self._drag["card_id"]

        if over == card_id or over is None:
            self._drag["over"] = None

        elif over != self._drag["over"]:
            # Once for each card it goes over: after the change another one may be under the pointer, and they would
            # swap back and forth
            self._drag["over"] = over
            self._move(card_id, over, self._drag["order"])

    def _get_page(self):
        return self.get_ancestor(Gtk.ScrolledWindow)

    def _scroll_while_dragging(self):

        page = self._get_page()

        if page is None:
            return

        success, offset_x, offset_y = self._gesture.get_offset()
        start_success, start_x, start_y = self._gesture.get_start_point()

        if not success or not start_success:
            return

        found, point = self.compute_point(page, Graphene.Point().init(start_x + offset_x, start_y + offset_y))

        if not found:
            return

        edge = round(SCROLL_EDGE * get_ui_scale())
        distance = min(0, point.y - edge) + max(0, point.y - page.get_height() + edge)

        if distance:
            adjustment = page.get_vadjustment()
            adjustment.set_value(adjustment.get_value() + max(-edge, min(edge, distance)) / 5)

    def _on_drag_end(self, *_args):

        self._pressed_id = None

        if self._drag is None:
            return

        has_moved = self._drag["order"] != self.order
        self._drop()

        if has_moved:
            self.on_changed()

    def cancel_drag(self):
        """Back to the order there was. True if something was being dragged."""

        self._pressed_id = None

        if self._drag is None:
            return False

        order = self._drag["order"]
        self._drop()
        self._change(order)
        self._gesture.set_state(Gtk.EventSequenceState.DENIED)
        return True

    def _drop(self):
        """The card slides from the pointer to its place."""

        card = self.cards[self._drag["card_id"]]
        card.remove_css_class("sd-lifted")
        card.header.set_cursor(get_grab_cursor())
        self._drag = None
        self._slot.set_visible(False)
        self._change()

    def do_dispose(self):

        for card in self.cards.values():
            card.unparent()

        self.cards = {}

        if self._slot is not None:
            self._slot.unparent()
            self._slot = None


def _place(widget, left, top, width, height):

    if not widget.get_visible():
        return

    # GTK complains about a widget that is given a size without having been asked for it
    minimum = widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    width = max(width, minimum)
    widget.measure(Gtk.Orientation.VERTICAL, width)
    widget.allocate(width, height, -1, Gsk.Transform().translate(Graphene.Point().init(round(left), round(top))))


def _scroll_page(page, controller, delta_y):

    adjustment = page.get_vadjustment()
    # The same step as GTK's
    step = 1 if controller.get_unit() == Gdk.ScrollUnit.SURFACE else adjustment.get_page_size() ** (2 / 3)
    adjustment.set_value(adjustment.get_value() + delta_y * step)


def ignore_wheel(widget):
    """The wheel over a bar or a number field doesn't change its value. The page under it, if any, scrolls instead."""

    for controller in widget.observe_controllers():
        if isinstance(controller, Gtk.EventControllerScroll):
            controller.set_propagation_phase(Gtk.PropagationPhase.NONE)


def scroll_beside(side, page):
    """The wheel over "side", a column next to the page, scrolls the page while the column fits whole: there is nothing
    else to move, and the wheel seemed broken there. A column that doesn't fit scrolls by itself."""

    def on_scroll(controller, _delta_x, delta_y):

        adjustment = side.get_vadjustment()

        if adjustment.get_upper() > adjustment.get_page_size() + 1:
            return Gdk.EVENT_PROPAGATE

        _scroll_page(page, controller, delta_y)
        return Gdk.EVENT_STOP

    scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                       propagation_phase=Gtk.PropagationPhase.CAPTURE)
    scroll.connect("scroll", on_scroll)
    side.add_controller(scroll)


def keep_page_scrolling(page):
    """The wheel goes on scrolling the page when a list inside it passes under the pointer, and only enters a list
    after the page has been still for a moment, as in web browsers. A list that can't go further gives it back."""

    state = {"scrolled_at": 0.0, "x": 0.0, "y": 0.0}

    motion = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)

    def on_motion(_controller, pos_x, pos_y):
        state["x"], state["y"] = pos_x, pos_y

    motion.connect("enter", on_motion)
    motion.connect("motion", on_motion)
    page.add_controller(motion)

    def get_list_under_pointer():

        widget = page.pick(state["x"], state["y"], Gtk.PickFlags.DEFAULT)

        while widget is not None and widget is not page:
            if isinstance(widget, Gtk.ScrolledWindow):
                adjustment = widget.get_vadjustment()

                if adjustment.get_upper() > adjustment.get_page_size() + 1:
                    return adjustment

            widget = widget.get_parent()

        return None

    def on_scroll(controller, _delta_x, delta_y):

        inner = get_list_under_pointer()
        now = monotonic()

        if inner is None:
            # The page does it by itself
            state["scrolled_at"] = now
            return Gdk.EVENT_PROPAGATE

        value = inner.get_value()
        is_at_end = (delta_y < 0 and value <= inner.get_lower() + 1) or (
            delta_y > 0 and value >= inner.get_upper() - inner.get_page_size() - 1)

        if now - state["scrolled_at"] > 0.5 and not is_at_end:
            return Gdk.EVENT_PROPAGATE

        _scroll_page(page, controller, delta_y)
        state["scrolled_at"] = now
        return Gdk.EVENT_STOP

    scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL,
                                       propagation_phase=Gtk.PropagationPhase.CAPTURE)
    scroll.connect("scroll", on_scroll)
    page.add_controller(scroll)
