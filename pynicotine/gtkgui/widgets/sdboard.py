# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""A page made of groups of cards, each with its title. All of it is on the same four columns (two in a narrow window,
or one), so the edges of the cards line up from top to bottom. The cards of a group can be hidden, or change places
with each other, dragged by their header onto another one or with their "…" menu, and they always fill their row."""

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
from pynicotine.gtkgui.widgets.sdidle import after_layout
from pynicotine.gtkgui.widgets.sdmenuicons import get_menu_icon
from pynicotine.gtkgui.widgets.sdmotion import LONGEST_FRAME
from pynicotine.gtkgui.widgets.sdoverscroll import notice_wheel
from pynicotine.gtkgui.widgets.sdslide import bezier
from pynicotine.gtkgui.widgets.theme import get_grab_cursor
from pynicotine.gtkgui.widgets.theme import get_ui_scale

GAP = 12
HEADER_HEIGHT = 49          # 48 and its line
GROUP_GAP = 28              # over the title of a group
TITLE_GAP = 12              # under it
LIST_HEIGHT = 272           # five rows, and the next one fading
NUM_COLUMNS = 4
FOUR_COLUMNS_WIDTH = 900    # narrower than this, two columns
TWO_COLUMNS_WIDTH = 604     # narrower than this, one
MIN_WIDTH = 296
DRAG_THRESHOLD = 6
SCROLL_EDGE = 72            # a card dragged this near the edge of the page scrolls it
SLIDE_TIME = 0.36
FADE_TIME = 0.24
EASE = bezier(0.2, 0.8, 0.2, 1)


class CardShape(NamedTuple):
    group: str
    span: int = 1                # how many of the four columns it takes, with all its group shown
    height: int = LIST_HEIGHT
    has_header: bool = True      # without it, it can't be dragged and has no menu


def keep_inside(left, card_width, board_width):
    """Where a dragged card is drawn: never out of the board by its sides, as the page would cut it"""

    return max(0, min(board_width - card_width, left))


def get_num_columns(width):
    """For a width in effective px."""
    return NUM_COLUMNS if width >= FOUR_COLUMNS_WIDTH else 2 if width >= TWO_COLUMNS_WIDTH else 1


def fill_spans(spans, num_columns):
    """The same cards with no hole beside them: alike if they were alike, or else the widest one takes what is left."""

    if len(set(spans)) == 1 and num_columns % len(spans) == 0:
        return [num_columns // len(spans)] * len(spans)

    filled = list(spans)
    filled[spans.index(max(spans))] += num_columns - sum(spans)
    return filled


def arrange(shapes, card_ids, num_columns):
    """The rows for the cards of a group, in order: [[(card id, columns it takes)]]. No row has a hole."""

    if num_columns == 1 or not card_ids:
        return [[(card_id, 1)] for card_id in card_ids]

    if num_columns == NUM_COLUMNS and len(card_ids) > num_columns:
        # Only cards of one column are so many. The rows as alike as possible: three and two, not four and one
        num_rows = -(-len(card_ids) // num_columns)
        num_long, rows = len(card_ids) % num_rows, []

        for index in range(num_rows):
            start = index * (len(card_ids) // num_rows) + min(index, num_long)
            row_ids = card_ids[start:start + len(card_ids) // num_rows + (index < num_long)]
            rows.append(list(zip(row_ids, fill_spans([1] * len(row_ids), num_columns))))

        return rows

    if num_columns == NUM_COLUMNS:
        spans = fill_spans([shapes[card_id].span for card_id in card_ids], num_columns)
        return [list(zip(card_ids, spans))]

    # The cards of one column, by twos; one that is left alone takes its row
    narrow = [card_id for card_id in card_ids if shapes[card_id].span == 1]
    alone = narrow[-1] if len(narrow) % 2 else None
    rows = []
    waiting = None

    for card_id in card_ids:
        if card_id not in narrow or card_id == alone:
            rows.append([(card_id, num_columns)])
        elif waiting is None:
            waiting = [(card_id, 1)]
            rows.append(waiting)
        else:
            waiting.append((card_id, 1))
            waiting = None

    return rows


def swap(shapes, card_ids, card_id, place, from_order=None):
    """card_id goes to a place of the order, and what was there takes its place, if both are of the same group.
    from_order: the order when it began to be dragged, so that of all the cards it goes over only the last one moves."""

    from_order = from_order or card_ids
    other_id = from_order[place]

    if shapes[card_id].group != shapes[other_id].group:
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

        self.header.set_visible(shape.has_header)
        self.can_move = False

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
        self.header.append(self.menu_button)
        self.controls = []
        self._add_control(self.menu_button)

    def _add_control(self, widget):
        """What is pressed in the header doesn't move the card: without the hand, and no drag starts there."""

        widget.set_cursor(Gdk.Cursor.new_from_name("default"))
        self.controls.append(widget)

    def add_controls(self, widget):
        """Buttons of the card's own, before its "…"."""

        self.extras.append(widget)
        self._add_control(widget)

    def set_can_move(self, can_move):
        """The hand says the card can be moved."""

        if can_move != self.can_move:
            self.can_move = can_move
            self.header.set_cursor(get_grab_cursor() if can_move else None)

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


class GroupTitle(Gtk.Box):
    """The title over the cards of a group and, in grey, what sums it up."""

    __gtype_name__ = "SdBoardGroup"

    def __init__(self):

        super().__init__(spacing=12, can_target=False)
        self.title_label = Gtk.Label(xalign=0, valign=Gtk.Align.BASELINE_FILL,
                                     accessible_role=Gtk.AccessibleRole.HEADING)
        self.title_label.add_css_class("sd-board-group")
        self.append(self.title_label)
        self.detail_label = Gtk.Label(xalign=0, valign=Gtk.Align.BASELINE_FILL, ellipsize=Pango.EllipsizeMode.END)
        self.detail_label.add_css_class("sd-t2")
        self.append(self.detail_label)

    def add_button(self, button):
        """Beside the title, without making its line taller."""

        self.set_can_target(True)
        button.set_valign(Gtk.Align.CENTER)
        button.add_css_class("sd-board-group-button")
        self.insert_child_after(button, self.title_label)

    @property
    def has_title(self):
        return bool(self.title_label.get_label())

    def set_texts(self, title, detail=""):
        self.title_label.set_label(title)
        self.detail_label.set_label(detail)


class Board(Gtk.Widget):

    __gtype_name__ = "SdBoard"

    def __init__(self, group_ids, on_changed, on_hidden):
        """group_ids: in order. on_changed(): another order, or other cards hidden. on_hidden(card): hidden from its
        own menu."""

        super().__init__(hexpand=True)
        self.add_css_class("sd-board")
        self.on_changed = on_changed
        self.on_hidden = on_hidden
        self.cards = {}
        self.order = []
        self.hidden = set()
        self.default_order = ()
        self.default_hidden = frozenset()
        self.withheld = frozenset()  # not shown for now, whatever was chosen: there's too little to say in them
        self.groups = {}
        self._places = {}          # card id, or title of a group: where it is now (x, y)
        self._from_places = {}     # where it leaves from
        self._appeared_at = {}
        self._moved_at = 0
        self._frame_time = None    # the same for all that moves in a frame
        self._tick_id = None
        self._drag = None          # {"card_id", "x", "y", "start_x", "start_y", "width", "height", "order", "over"}
        self._pressed_id = None
        self._pressed = None       # what was under the pointer. While it's held, GTK only looks at the cursor of this
        self._menu_popover = None  # the last menu opened
        self._menu_place = None    # (card id, its right edge and top when it began to move, offset of the menu)

        for group_id in group_ids:
            self.groups[group_id] = title = GroupTitle()
            title.set_parent(self)

        self._all_groups = dict(self.groups)  # with those of the other subjects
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

        action = Gio.SimpleAction(name="hide", parameter_type=GLib.VariantType("s"))
        action.connect("activate", self._on_hide)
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

        known = [card_id for card_id in order if card_id in self.default_order]

        for index, card_id in enumerate(self.default_order):
            if card_id not in known:
                known.insert(index, card_id)

        self.hidden = {card_id for card_id in hidden if card_id in self.default_order}
        self.order = self._sort_by_group(known)
        self._update_children()
        self.queue_resize()

    def set_layout(self, group_ids, shapes, order, hidden, default_hidden=()):
        """The same cards for another subject, at once: in other groups, {card id: CardShape} in their order. The cards
        that aren't in shapes aren't part of it."""

        self.cancel_drag()

        for title in self.groups.values():
            title.set_visible(False)

        self.groups = {group_id: self._all_groups.setdefault(group_id, GroupTitle()) for group_id in group_ids}

        for title in self.groups.values():
            if title.get_parent() is None:
                title.set_parent(self)

        for card_id, shape in shapes.items():
            self.cards[card_id].shape = shape

        self.default_order = tuple(shapes)
        self.default_hidden = frozenset(default_hidden)
        self._places = {}
        self._from_places = {}
        self.set_state(order, hidden)

    def set_group_order(self, group_ids):
        """The same groups in another order, at once. The order of the cards in each one stays."""

        if list(group_ids) == list(self.groups):
            return

        self.cancel_drag()
        self.groups = {group_id: self.groups[group_id] for group_id in group_ids}
        self.order = self._sort_by_group(self.order)
        self._from_places = {}
        self.queue_resize()

    def get_group_top(self, group_id):
        """Where the title of a group goes, or None if it isn't shown."""

        rects, _height = self._get_rects(max(self.get_width(), round(MIN_WIDTH * get_ui_scale())))
        rect = rects.get(("group", group_id))
        return rect[1] if rect is not None else None

    def _sort_by_group(self, card_ids):

        group_ids = list(self.groups)
        return sorted(card_ids, key=lambda card_id: group_ids.index(self.cards[card_id].shape.group))

    @property
    def _shapes(self):
        return {card_id: card.shape for card_id, card in self.cards.items()}

    @property
    def visible_order(self):
        return [card_id for card_id in self.order if card_id not in self.hidden and card_id not in self.withheld]

    @property
    def is_default(self):
        """Whether the cards are in their original order."""
        return self.order == self._sort_by_group(self.default_order)

    def set_withheld(self, card_ids):

        card_ids = frozenset(card_ids)

        if card_ids != self.withheld:
            self.withheld = card_ids
            self._update_children()
            self.queue_resize()

    def set_group_texts(self, texts):
        """{group id: (title, detail)}. A group with no title is only its cards."""

        for group_id, title in self.groups.items():
            title.set_texts(*texts.get(group_id, ("", "")))

        self._update_children()
        self.queue_resize()

    def get_group_cards(self, group_id, card_ids=None):
        """The cards of a group that are shown, or of these ones."""

        return [card_id for card_id in (self.visible_order if card_ids is None else card_ids)
                if self.cards[card_id].shape.group == group_id]

    def _update_children(self):

        visible = set(self.visible_order)

        for card_id, card in self.cards.items():
            card.set_visible(card_id in visible)

        for group_id, title in self.groups.items():
            shown = self.get_group_cards(group_id)
            title.set_visible(bool(shown) and title.has_title)

            for card_id in shown:
                self.cards[card_id].set_can_move(len(shown) > 1 and self.cards[card_id].shape.has_header)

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
            self._update_children()

        self._moved_at = monotonic()
        self._start_ticking()
        self.queue_resize()

    def reset(self):
        self._change(self._sort_by_group(self.default_order), set(self.default_hidden))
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

        movable = self.get_group_cards(self.cards[card_id].shape.group)
        index = movable.index(card_id) + step
        return movable[index] if 0 <= index < len(movable) else None

    # Menu #

    def _fill_menu(self, menu_button, card_id):

        menu = Gio.Menu()
        can_move = self.cards[card_id].can_move

        if can_move:
            section = Gio.Menu()
            item = Gio.MenuItem.new(None, None)
            item.set_attribute_value("custom", GLib.Variant("s", "move"))
            section.append_item(item)
            menu.append_section(None, section)

        section = Gio.Menu()
        item = Gio.MenuItem.new(_("Hide this card"), None)
        item.set_action_and_target_value("sdboard.hide", GLib.Variant("s", card_id))
        item.set_icon(Gio.ThemedIcon.new(get_menu_icon(_("Hide this card"))))
        section.append_item(item)
        menu.append_section(None, section)
        menu_button.set_menu_model(menu)
        self._menu_popover = menu_button.get_popover()
        self._menu_place = None

        if can_move:
            self._menu_popover.add_child(self._create_move_row(card_id), "move")

    def _create_move_row(self, card_id):
        """"Move", with an arrow for each side. The menu stays open: a card can go more than one place."""

        row = Gtk.Box(spacing=4)
        row.add_css_class("sd-board-move")
        row.append(Gtk.Label(label=_("Move"), xalign=0, hexpand=True))
        buttons = {}

        for step in (-1, 1):
            buttons[step] = button = Gtk.Button()
            button.add_css_class("flat")
            button.add_css_class("sd-icon-button")
            button.connect("clicked", self._on_move_clicked, card_id, step, buttons)
            row.append(button)

        self._update_move_buttons(card_id, buttons)
        return row

    def _hold_menu(self):
        """The menu stays where it was while its card goes away: the arrow is still under the pointer, to press it
        again."""

        if self._menu_place is None:
            return

        card_id, start_right, start_top, (offset_x, offset_y) = self._menu_place
        rects, _height = self._get_rects(self.get_width())

        if card_id not in rects:
            return

        pos_x, pos_y = self._get_place(card_id, rects[card_id])
        self._menu_popover.set_offset(
            round(offset_x + start_right - pos_x - rects[card_id][2]), round(offset_y + start_top - pos_y))

    def _update_move_buttons(self, card_id, buttons):

        for step, button in buttons.items():
            icon_name, text = {
                "left": ("sd-arrow-left-symbolic", _("Move left")),
                "right": ("sd-arrow-right-symbolic", _("Move right")),
                "up": ("sd-arrow-up-symbolic", _("Move Up")), "down": ("sd-arrow-down-symbolic", _("Move Down"))
            }[self._get_direction(card_id, step)]
            button.set_icon_name(icon_name)
            button.set_tooltip_text(text)
            button.update_property([Gtk.AccessibleProperty.LABEL], [text])
            button.set_sensitive(self._get_neighbour(card_id, step) is not None)

    def _get_direction(self, card_id, step):
        """Where the card goes on the screen: the next one can be beside it, or in another row."""

        rects, _height = self._get_rects(max(self.get_width(), round(MIN_WIDTH * get_ui_scale())))
        other_id = self._get_neighbour(card_id, step)
        tops = [rects[other][1] for other in self.get_group_cards(self.cards[card_id].shape.group)]

        if other_id is not None:
            is_beside = rects[other_id][1] == rects[card_id][1]
        else:
            is_beside = len(set(tops)) < len(tops)

        if is_beside:
            return "left" if step < 0 else "right"

        return "up" if step < 0 else "down"

    def _on_move_clicked(self, button, card_id, step, buttons):

        other_id = self._get_neighbour(card_id, step)

        if other_id is None:
            return

        if self._menu_place is None:
            left, top = self._places[card_id]
            card_width = self._get_rects(self.get_width())[0][card_id][2]
            self._menu_place = (card_id, left + card_width, top, self._menu_popover.get_offset())

        self._move(card_id, other_id)
        self.on_changed()
        had_focus = button.has_focus()
        self._update_move_buttons(card_id, buttons)

        if had_focus and not button.get_sensitive():
            # At the end: the keyboard goes to the other arrow, not out of the menu
            buttons[-step].grab_focus()

    def _on_hide(self, _action, parameter):

        card_id = parameter.get_string()
        self.set_card_shown(card_id, False)
        self.on_hidden(self.cards[card_id])

    # Places #

    def _get_rects(self, width):
        """Where each card, and the title of each group, goes: {id: (x, y, width, height)}, and the height of it all."""

        scale = get_ui_scale()
        gap = round(GAP * scale)
        num_columns = get_num_columns(width / scale)
        column_width = (width - gap * (num_columns - 1)) / num_columns
        rects = {}
        top = 0

        for group_id, title in self.groups.items():
            card_ids = self.get_group_cards(group_id)

            if not card_ids:
                continue

            if top:
                top += round(GROUP_GAP * scale) - gap

            if title.has_title:
                title.measure(Gtk.Orientation.HORIZONTAL, -1)
                title_height = title.measure(Gtk.Orientation.VERTICAL, width)[1]
                rects["group", group_id] = (0, top, width, title_height)
                top += title_height + round(TITLE_GAP * scale)

            for row in arrange(self._shapes, card_ids, num_columns):
                column = 0
                places = []

                for card_id, span in row:
                    left = round(column * (column_width + gap))
                    column += span
                    places.append((card_id, left, round(column * (column_width + gap)) - gap - left))

                height = max(self._get_card_height(card_id, card_width) for card_id, _left, card_width in places)

                for card_id, left, card_width in places:
                    rects[card_id] = (left, top, card_width, height)

                top += height + gap

        return rects, max(0, top - gap)

    def _get_card_height(self, card_id, width):

        card = self.cards[card_id]
        return card.get_height_for(width) if card.get_height_for is not None else round(
            card.shape.height * get_ui_scale())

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

        for card_id, rect in rects.items():
            goal_x, goal_y, card_width, card_height = rect
            pos_x, pos_y = self._get_place(card_id, rect)

            if card_id not in self.cards:
                self._places[card_id] = (pos_x, pos_y)
                _place(self.groups[card_id[1]], pos_x, pos_y, card_width, card_height)
                continue

            card = self.cards[card_id]

            if self._drag is not None and self._drag["card_id"] == card_id:
                pos_x = keep_inside(self._drag["x"], self._drag["width"], width)
                pos_y = self._drag["y"]
                _place(self._slot, goal_x, goal_y, card_width, card_height)
                card_width, card_height = self._drag["width"], self._drag["height"]

            self._places[card_id] = (pos_x, pos_y)
            _place(card, pos_x, pos_y, card_width, card_height)

            if card.size != (card_width, card_height):
                # Not now: a card that hides a column can't do it in the middle of getting its place
                after_layout(card, card.set_size, card_width, card_height)

    def _get_place(self, card_id, rect):
        """Where it is now, on its way to its place."""

        goal_x, goal_y, _width, _height = rect
        from_x, from_y = self._from_places.get(card_id, (goal_x, goal_y))
        progress = self._get_progress()
        return from_x + (goal_x - from_x) * progress, from_y + (goal_y - from_y) * progress

    def do_snapshot(self, snapshot):  # pylint: disable=arguments-differ

        dragged = self.cards[self._drag["card_id"]] if self._drag is not None else None

        if dragged is not None:
            self.snapshot_child(self._slot, snapshot)

        for child in (*self.groups.values(), *self.cards.values()):
            if child is not dragged and child.get_visible():
                self.snapshot_child(child, snapshot)

        if dragged is not None:
            # Over the others
            self.snapshot_child(dragged, snapshot)

    # Movement #

    def _get_progress(self):

        if not animations_enabled():
            return 1.0

        return EASE(max(0.0, min(1.0, ((self._frame_time or monotonic()) - self._moved_at) / SLIDE_TIME)))

    def _start_ticking(self):

        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_tick)

    def _on_tick(self, _widget, frame_clock):

        now = frame_clock.get_frame_time() / 1000000
        lost_time = max(0, now - self._frame_time - LONGEST_FRAME) if self._frame_time is not None else 0
        self._frame_time = now

        if lost_time:
            # After a long frame everything goes on from where it was, instead of skipping a part of the way
            self._moved_at = min(now, self._moved_at + lost_time)
            self._appeared_at = {
                card_id: min(now, time + lost_time) for card_id, time in self._appeared_at.items()}

        for card_id, appeared_at in list(self._appeared_at.items()):
            progress = min(1.0, (now - appeared_at) / FADE_TIME) if animations_enabled() else 1.0
            self.cards[card_id].set_opacity(progress)

            if progress >= 1:
                del self._appeared_at[card_id]

        if self._drag is not None:
            self._scroll_while_dragging()

        self.queue_allocate()

        self._hold_menu()

        if self._drag is None and not self._appeared_at and now - self._moved_at > SLIDE_TIME + 0.05:
            self._from_places = {}
            self._frame_time = None
            self._tick_id = None
            return GLib.SOURCE_REMOVE

        return GLib.SOURCE_CONTINUE

    # Dragging #

    def _get_card_at(self, pos_x, pos_y):

        rects, _height = self._get_rects(self.get_width())

        for card_id, (left, top, width, height) in rects.items():
            if card_id in self.cards and left <= pos_x < left + width and top <= pos_y < top + height:
                return card_id

        return None

    def _is_on_control(self, card, pos_x, pos_y):
        """A press on a button of the header is a click, also when the pointer moves a little before it's released, or
        when the button is greyed out."""

        widget = self.pick(pos_x, pos_y, Gtk.PickFlags.INSENSITIVE)
        return widget is not None and any(
            widget == control or widget.is_ancestor(control) for control in card.controls)

    def _on_drag_begin(self, gesture, pos_x, pos_y):

        card_id = self._get_card_at(pos_x, pos_y)
        self._pressed_id = None

        if card_id is not None and self.cards[card_id].can_move:
            _left, top = self._places.get(card_id, (0, 0))

            if pos_y - top < round(HEADER_HEIGHT * get_ui_scale()) and not self._is_on_control(
                    self.cards[card_id], pos_x, pos_y):
                self._pressed_id = card_id
                self._pressed = self.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)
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

            if self._pressed is not None:
                self._pressed.set_cursor(get_grab_cursor(is_grabbing=True))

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

        if self._pressed is not None:
            self._pressed.set_cursor(None)
            self._pressed = None

        card.header.set_cursor(get_grab_cursor())
        self._drag = None
        self._slot.set_visible(False)
        self._change()

    def do_dispose(self):

        for child in (*self.cards.values(), *self._all_groups.values()):
            child.unparent()

        self.cards = {}
        self.groups = self._all_groups = {}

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

    notice_wheel(page, delta_y, controller.get_unit())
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
