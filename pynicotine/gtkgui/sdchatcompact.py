# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""D-697: the Chat on a small screen (1280×720 or 1366×768 at 125 %). The list of conversations, the conversation
and the user's card don't fit side by side, and the card is always there (D-658): before it hides for lack of
width (D-572), the list becomes a strip of pictures, as Windows' NavigationView goes from «expanded» to «compact».
With room again, the whole list comes back. In a narrower window still, the list and the conversation take turns
(D-579) and the card hides, as before. In a room, the same for the people in it: the list of all rooms goes
behind a 🔍 (D-697)."""

from pynicotine.gtkgui.sdlayout import GAP
from pynicotine.gtkgui.widgets.theme import get_ui_scale


# The pages of Social with a conversation and a column beside it (D-748: Social also holds «userbrowse»)
CONVERSATION_PAGE_IDS = ("private", "chatrooms")


class ChatCompact:

    # Effective px the strip of pictures takes, about: the picture and the air around it
    RAIL_WIDTH = 72
    # Effective px more than when it became a strip, before the whole list comes back: it doesn't flicker
    SLACK = 32

    def __init__(self, sidebar):

        self.sidebar = sidebar
        self.window = sidebar.window
        self.expand_at = 0
        self.expanded_for = None    # 🔍 on the Rooms side: the whole list, until another room is chosen
        self.window.widget.add_tick_callback(self.on_tick)

    def keep_expanded(self):
        self.expanded_for = self.sidebar.get_current_key()

    def _get_card_holder(self):
        """The column on the right that has to stay: the user's card, or the people in the room."""

        current = self.sidebar.get_current_key()

        if current is None:
            return None

        if current[0] == "user":
            page = self.window.privatechat.pages.get(current[1])
            return getattr(page, "sd_person_holder", None)

        page = self.window.chatrooms.pages.get(current[1])
        return getattr(page, "sd_users_holder", None)

    def on_tick(self, *_args):

        width = self.window.widget.get_width()

        if width <= 0:
            return True

        sidebar = self.sidebar
        is_compact = sidebar.is_compact

        page_id = self.window.current_page_id
        current = sidebar.get_current_key()

        if self.expanded_for is not None and current != self.expanded_for:
            self.expanded_for = None

        # D-751: only a conversation or a room has a column beside it that needs the room. On Following, Discover,
        # the rooms' directory or someone's page, the whole list comes back (it stayed a strip, PC review 16-12)
        if (sidebar.narrow.is_collapsed or page_id not in CONVERSATION_PAGE_IDS
                or sidebar.get_active_page_id() != page_id or self.expanded_for is not None
                or self._get_card_holder() is None
                or (page_id == "chatrooms" and getattr(sidebar, "rooms_directory_shown", False))):
            is_compact = False

        elif not is_compact:
            holder = self._get_card_holder()

            if holder is not None and holder.sd_hidden_by_width and holder.get_child().get_visible():
                # Only if the strip leaves the card enough room: otherwise nothing is gained
                parent = holder.get_parent()
                scale = get_ui_scale()
                freed = sidebar.widget.get_width() - round(self.RAIL_WIDTH * scale)
                needed = holder.sd_min_when_hidden + round((_get_conversation_min() + GAP) * scale)

                if parent is not None and freed > 0 and parent.get_width() + freed >= needed:
                    is_compact = True
                    # The whole list and the card fit again when the conversation gets what it lacks now
                    self.expand_at = width + (needed - parent.get_width()) + round(self.SLACK * scale)

        elif width >= self.expand_at:
            is_compact = False

        else:
            holder = self._get_card_holder()

            if holder is not None and holder.sd_hidden_by_width and holder.get_child().get_visible():
                # Made narrower still: the card can't fit even beside the strip, the whole list comes back. Only
                # once the strip is drawn: right after it, the card is still hidden until it gets its room
                parent = holder.get_parent()
                needed = holder.sd_min_when_hidden + round((_get_conversation_min() + GAP) * get_ui_scale())
                is_drawn = sidebar.widget.get_width() <= round((self.RAIL_WIDTH + self.SLACK) * get_ui_scale())

                if is_drawn and parent is not None and 0 < parent.get_width() < needed:
                    is_compact = False

        if is_compact != sidebar.is_compact:
            sidebar.set_compact(is_compact)

        return True


def _get_conversation_min():
    """The same for a private conversation and a room (CONVERSATION_MIN_WIDTH, ROOM_CONVERSATION_MIN_WIDTH)."""

    from pynicotine.gtkgui.sdchatperson import CONVERSATION_MIN_WIDTH  # pylint: disable=import-outside-toplevel
    return CONVERSATION_MIN_WIDTH

