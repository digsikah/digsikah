# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The messages of a conversation, private or in a room, as in Discord: each person's picture, name and time, and their
messages under them, all from the left edge of the box. Messages that follow from the same person within a few minutes
go together, and a line across the box says the day. Only the feed of all public rooms keeps its rows (ChatView).

It answers to what PrivateChat asks of a ChatView, so the rest of the private chat doesn't change. The classes keep the
name of the bubbles they drew before."""

import re
import time
import urllib.parse

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine import sdsafety
from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.gtkgui.widgets.sdkeyboard import ReadingArea
from pynicotine.gtkgui.widgets.textentry import TextSearchBar
from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.sdlinebreaks import add_no_hyphens
from pynicotine.gtkgui.widgets.sdownpicture import own_message_picture
from pynicotine.gtkgui.widgets.sdstate import StateView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.i18n import elide_before_name
from pynicotine.sddates import format_clock
from pynicotine.sddates import format_date_time
from pynicotine.sddates import format_day_heading
from pynicotine.sdfind import strip_accents
from pynicotine.slskmessages import MessageType
from pynicotine.utils import is_only_emoji
from pynicotine.utils import open_uri
from pynicotine.utils import split_reply

# Messages of the same person closer than this go in the same group
GROUP_SECONDS = 300

# Side margin of the conversation: the same as the header above it
SIDE_MARGIN = 16

# Further up than this from the end counts as reading old messages
BOTTOM_MARGIN = 48

# The room for the picture beside a group of messages (a small PersonAvatar), and from it to the text, as in every list
AVATAR_WIDTH = 32
AVATAR_GAP = 12
TEXT_START = AVATAR_WIDTH + AVATAR_GAP

# The text of a message is never wider, as the pages of Help: the box is much wider than a line that reads well
TEXT_WIDTH = 640

# The oldest messages go away beyond this, so a long conversation doesn't slow the window down
MAX_MESSAGES = 1500


def get_links_markup(text):
    """A text from someone as markup, with its links to click."""
    return BubbleChatView._get_markup(text, None)  # pylint: disable=protected-access


class _BubbleList(ReadingArea):
    """The column of messages, at the bottom of the box while they don't fill it. The focus comes here when the menu of
    a message closes, and the conversation has to stay where you were reading, not jump to its start."""

    __gtype_name__ = "DigsikahBubbleList"

    def __init__(self, scrolled):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.END,
                         margin_start=SIDE_MARGIN, margin_end=SIDE_MARGIN)
        self.set_scrolled(scrolled)
        # A frame around all the messages would only be seen as two loose lines
        remove_css_class(self, "sd-reading-area")


class BubbleChatView:

    def __init__(self, parent, message_entry=None, username_event=None):

        self.message_entry = message_entry
        self.username_event = username_event
        self.scrollable = parent
        self.sd_columns = True
        self.sd_last_message = None
        self.auto_scroll = False
        self.status_users = {}

        self.entries = []
        self.transfer_entries = []  # What you sent each other, between the messages
        self.group = None
        self.pressed_bubble = None
        self.pressed_url = None
        self.pressed_person = None
        self.found_bubble = None
        self.empty_state = None
        self.start_widget = None

        self.widget = _BubbleList(parent)
        add_css_class(self.widget, "sd-bubbles")

        # The person's card on top of the conversation, the messages at the bottom
        self.intro_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=SIDE_MARGIN,
                                 margin_end=SIDE_MARGIN)
        self.widget.set_vexpand(True)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.content.append(self.intro_box)
        self.content.append(self.widget)
        parent.set_child(self.content)

        self.adjustment = parent.get_vadjustment()
        self.was_at_bottom = True
        self.scroll_idle_id = None
        self.adjustment.connect("notify::upper", self.on_upper_changed)
        self.adjustment.connect("notify::value", self.on_value_changed)

        # Which bubble is under the pointer when the menu opens (Copy, Copy Link, Reply). The menu asks before it opens:
        # a gesture of our own comes after it, so the menu would be the one of the message clicked before
        self.widget.sd_select_row_at = self.on_menu

        self.link_callback = None

        # Go to the end and @ arrows when you've scrolled up to read
        from pynicotine.gtkgui.widgets.sdchatarrows import ChatArrows  # pylint: disable=import-outside-toplevel
        self.sd_arrows = ChatArrows(self)

    def destroy(self):

        if self.scroll_idle_id:
            GLib.source_remove(self.scroll_idle_id)

        self.__dict__.clear()

    # Scrolling #

    def is_at_bottom(self):

        adjustment = self.adjustment
        return adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - BOTTOM_MARGIN

    def on_value_changed(self, *_args):
        self.was_at_bottom = self.is_at_bottom()

    def on_upper_changed(self, *_args):

        if self.was_at_bottom:
            # Not now: this comes while GTK lays out the bubbles, and a scroll then is not drawn
            if not self.scroll_idle_id:
                self.scroll_idle_id = idle_add(self._scroll_bottom_idle)

    def _scroll_bottom_idle(self):

        self.scroll_idle_id = None

        if self.was_at_bottom:
            self.scroll_bottom()

        return False

    def scroll_bottom(self):

        value = self.adjustment.get_upper() - self.adjustment.get_page_size()

        if self.adjustment.get_value() == value:
            # Already there for the adjustment, but maybe not yet on screen
            self.scrollable.get_child().queue_allocate()

        self.adjustment.set_value(value)
        self.was_at_bottom = True

    def scroll_to_widget(self, widget):

        success, bounds = widget.compute_bounds(self.content)

        if not success:
            return

        page_size = self.adjustment.get_page_size()
        self.adjustment.set_value(max(0, bounds.get_y() - (page_size * 0.3)))

    def grab_focus(self):
        self.widget.grab_focus()

    # Messages #

    # pylint: disable=unused-argument
    def add_line(self, message, prepend=False, timestamp_format=None, message_type=None,
                 timestamp=None, timestamp_string=None, room_name=None, username=None):

        moment = ChatView._sd_get_time(timestamp, timestamp_string)  # pylint: disable=protected-access
        entry = ("message", moment, username, message, message_type)

        if prepend:
            self.entries.insert(0, entry)
            self.rebuild()
            return

        was_at_bottom = prepend or message_type == MessageType.LOCAL or self.is_at_bottom()
        self.was_at_bottom = was_at_bottom
        self.entries.append(entry)
        bubble = self._add_entry(entry)
        self.sd_last_message = (moment, username, message, message_type)

        mentions_you = ChatView._sd_mentions_you(message)  # pylint: disable=protected-access
        mention_widget = bubble if message_type == MessageType.HILITE and mentions_you else None
        self.sd_arrows.message_added(was_at_bottom, mention_widget=mention_widget)

        if len(self.entries) > MAX_MESSAGES:
            del self.entries[:len(self.entries) - (MAX_MESSAGES * 2 // 3)]
            self.remove_start()
            self.rebuild()

    def add_divider(self, text):
        """A While you were away line across the conversation, in the accent colour."""

        entry = ("divider", None, None, text, None)
        self.entries.append(entry)
        self._add_entry(entry)

    def prepend_log_lines(self, log_lines, login_username=None):
        """The old messages of the log, above what's already there."""

        old_entries = []

        for timestamp_string, username, message, message_type in ChatView.decode_log_lines(
                log_lines, login_username=login_username):
            moment = ChatView._sd_get_time(None, timestamp_string)  # pylint: disable=protected-access
            old_entries.append(("message", moment, username, message, message_type))

        if not old_entries:
            return

        is_empty = not self.entries
        self.entries[:0] = old_entries
        self.rebuild()

        if is_empty:
            _kind, moment, username, message, message_type = old_entries[-1]
            self.sd_last_message = (moment, username, message, message_type)

    def add_event(self, text):
        """A line in grey: someone joined the room, and whether you follow them."""

        entry = ("event", time.time(), None, text, None)
        self.entries.append(entry)
        self._add_entry(entry)

    def set_empty_state(self, title, text="", icon_name="sd-chat-symbolic"):
        """What the conversation shows while it has nothing: a room you've just joined, someone you haven't written
        to."""

        self.empty_state = StateView(icon_name, is_large=True)
        self.empty_state.show_empty(title, text)
        self.empty_state.widget.set_vexpand(True)
        self.content.insert_child_after(self.empty_state.widget, self.intro_box)
        self._update_empty_state()

    def set_start(self, start_widget):
        """What goes before the first message, when the history begins there. It sits on top of the messages, which are
        at the bottom while they don't fill the box, and scrolls away with them."""

        start_widget.set_valign(Gtk.Align.END)
        start_widget.set_vexpand(True)
        self.intro_box.set_vexpand(True)
        self.intro_box.append(start_widget)
        self.widget.set_vexpand(False)
        self.start_widget = start_widget

    def remove_start(self):

        if self.start_widget is None:
            return

        self.intro_box.remove(self.start_widget)
        self.intro_box.set_vexpand(False)
        self.widget.set_vexpand(True)
        self.start_widget = None

    def _update_empty_state(self):

        if self.empty_state is None:
            return

        is_empty = not (self.entries or self.transfer_entries)
        self.empty_state.widget.set_visible(is_empty)
        self.widget.set_visible(not is_empty)

    def rebuild(self):

        child = self.widget.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()

            if not isinstance(child, Gtk.Popover):
                # The menus of the right click are here too, and one without its place closes the program
                self.widget.remove(child)

            child = next_child

        self.group = None
        self.found_bubble = None
        transfers = iter(self.transfer_entries)
        transfer = next(transfers, None)

        for entry in self.entries:
            moment = entry[1]

            while transfer is not None and moment is not None and transfer[1] <= moment:
                self._add_entry(transfer)
                transfer = next(transfers, None)

            self._add_entry(entry)

        while transfer is not None:
            self._add_entry(transfer)
            transfer = next(transfers, None)

        self._update_empty_state()

    def clear(self):

        self.entries.clear()
        self.remove_start()  # what was said is only gone from here
        self.rebuild()
        self.sd_arrows.clear()

    def _add_entry(self, entry):

        kind, moment, username, message, message_type = entry
        self._update_empty_state()
        day = time.localtime(moment)[:3] if moment is not None else None

        if day is not None and (self.group is None or self.group[2] != day):
            self.widget.append(self._create_divider(format_day_heading(moment), "sd-bubble-day"))
            self.group = (None, 0, day)

        if kind == "divider":
            self.widget.append(self._create_divider(message, "sd-bubble-away"))
            self.group = (None, 0, self.group[2] if self.group else None)
            return None

        if kind == "event":
            self.widget.append(self._create_note(message))
            self.group = (None, 0, day)
            return None

        if kind == "transfer":
            self.widget.append(self._create_transfer_card(moment, username, *message))
            self.group = (None, 0, day)
            return None

        if message_type in (MessageType.ACTION, MessageType.COMMAND) or not username:
            # "* name does something", and what the program says: a line of its own, in grey
            if message_type == MessageType.ACTION and username:
                message = f"* {username} {message.removeprefix('* ')}"

            self.widget.append(self._create_note(message))
            self.group = (None, 0, day)
            return None

        group = self.group
        is_first = not (group is not None and group[0] == username and moment is not None
                        and moment - group[1] < GROUP_SECONDS)

        links = [match.group() for match in ChatView.URL_REGEX.finditer(message)
                 if match.group().startswith("slsk://")]
        row = self._create_message(moment, username, message, message_type, is_first, links)
        self.widget.append(row)
        self.group = (username, moment or 0, day)
        return row

    def on_link_card_clicked(self, _button, url):

        # The chat can show the folder beside it; if not, Users opens it
        if self.link_callback is None or not self.link_callback(url):  # pylint: disable=not-callable
            open_uri(url)

    @staticmethod
    def _is_own(username, message_type):

        # Before logging in there's no login name yet, and the log is read then: your messages are the LOCAL ones, or
        # the ones with the account name in the configuration
        login_username = core.users.login_username if core.users is not None else None
        return (message_type == MessageType.LOCAL
                or username in {login_username, config.sections["server"]["login"]} - {None, ""})

    def _create_link_card(self, moment, url):
        """A card for a slsk:// link: the folder's name, whose it is, the time and Open."""

        parts = urllib.parse.unquote(url[len("slsk://"):]).split("/")
        owner = parts[0]
        is_folder = url.endswith("/")
        title = next((part for part in reversed(parts[1:]) if part), owner)
        subtitle = elide_before_name((_("%s's folder") if is_folder else _("%s's file")) % owner, owner)

        card = Gtk.Box(spacing=12, halign=Gtk.Align.START)
        add_css_class(card, "sd-bubble-transfer")
        add_css_class(card, "sd-bubble-link")

        icon = Gtk.Image(icon_name="sd-folder-symbolic" if is_folder else "sd-fl-album-symbolic",
                         valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-bubble-transfer-icon")
        card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=48)
        add_css_class(title_label, "sd-bubble-transfer-title")
        texts.append(title_label)
        hour = f" · {format_clock(moment)}" if moment is not None else ""
        subtitle_label = Gtk.Label(label=subtitle + hour, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(subtitle_label, "sd-bubble-transfer-subtitle")
        texts.append(subtitle_label)
        card.append(texts)

        button = Gtk.Button(label=_("Open"), valign=Gtk.Align.CENTER, tooltip_text=url)
        button.connect("clicked", self.on_link_card_clicked, url)
        card.append(button)
        return card

    @staticmethod
    def _create_transfer_card(moment, direction, title, subtitle):
        """A card for what someone downloaded from the other, with the album, the count, the size and a ✓. The arrow
        says who sent it."""

        is_own = (direction == "up")
        card = Gtk.Box(spacing=12, halign=Gtk.Align.START, margin_start=TEXT_START)
        add_css_class(card, "sd-bubble-transfer")

        icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_own else "sd-arrow-download-symbolic",
                         valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-bubble-transfer-icon")
        card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=48)
        add_css_class(title_label, "sd-bubble-transfer-title")
        texts.append(title_label)
        subtitle_label = Gtk.Label(label=f"{subtitle} · {format_clock(moment)}",
                                   xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(subtitle_label, "sd-bubble-transfer-subtitle")
        texts.append(subtitle_label)
        card.append(texts)

        done = Gtk.Image(icon_name="sd-checkmark-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Finished"))
        add_css_class(done, "sd-bubble-transfer-done")
        card.append(done)
        return card

    @staticmethod
    def _create_divider(text, css_class):
        """A line across the conversation, with its text in the middle: a day, or While you were away."""

        row = Gtk.Box(spacing=12)
        add_css_class(row, "sd-bubble-divider")
        add_css_class(row, css_class)

        for position in range(2):
            separator = Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER)
            row.append(separator)

            if position == 0:
                row.append(Gtk.Label(label=text))

        return row

    @classmethod
    def _create_note(cls, text):
        """What isn't a message from anybody, in grey where the messages start."""

        label = cls._create_label(text)
        add_css_class(label, "sd-bubble-note")
        note = Clamp(label, TEXT_WIDTH, start=True)
        note.set_margin_start(TEXT_START)
        return note

    @staticmethod
    def _create_label(text, wrap=True, markup=None):

        label = Gtk.Label(xalign=0, wrap=wrap, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=58)
        add_no_hyphens(label)

        if markup is not None:
            label.set_markup(markup)
        else:
            label.set_text(text)

        return label

    def _create_message(self, moment, username, message, message_type, is_first, links):
        """A message, with the picture, name and time of who says it on the first one of a group."""

        row = Gtk.Box(spacing=AVATAR_GAP)
        row.sd_message = (username, message, moment)
        add_css_class(row, "sd-bubble")

        if moment is not None:
            row.set_tooltip_text(format_date_time(moment))

        mentions_you = ChatView._sd_mentions_you(message)  # pylint: disable=protected-access

        if message_type == MessageType.HILITE and mentions_you:
            add_css_class(row, "sd-bubble-mention")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)

        if is_first:
            add_css_class(row, "sd-bubble-first")
            avatar = PersonAvatar(username, size="small")
            avatar.widget.set_valign(Gtk.Align.START)
            avatar.widget.sd_person = username
            row.append(avatar.widget)

            if self._is_own(username, message_type):
                avatar.widget.add_overlay(own_message_picture(AVATAR_WIDTH))

            header = Gtk.Box(spacing=8)
            name_label = self._create_label(username, wrap=False)
            name_label.set_ellipsize(Pango.EllipsizeMode.END)
            add_css_class(name_label, "sd-bubble-name")
            name_label.sd_person = username
            header.append(name_label)

            if moment is not None:
                time_label = Gtk.Label(label=format_clock(moment), valign=Gtk.Align.BASELINE_FILL)
                add_css_class(time_label, "sd-bubble-time")
                header.append(time_label)

            content.append(header)
        else:
            row.append(Gtk.Box(width_request=AVATAR_WIDTH))

        if len(links) != 1 or message.strip() != links[0]:
            self._add_message_text(content, message, message_type)

        for url in links:
            # A folder or a file someone shares by its link is a card with Open, not only a long address
            content.append(self._create_link_card(moment, url))

        row.append(content)
        return row

    def _add_message_text(self, content, text, message_type):

        reply = split_reply(text)

        if reply is not None:
            # The quote of a reply, in a box above the answer
            quoted_name, quoted_text, text = reply
            quote_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START)
            add_css_class(quote_box, "sd-bubble-quote")

            quoted_name_label = self._create_label(quoted_name, wrap=False)
            quoted_name_label.set_ellipsize(Pango.EllipsizeMode.END)
            add_css_class(quoted_name_label, "sd-bubble-quote-name")
            quote_box.append(quoted_name_label)

            quote_label = self._create_label(quoted_text)
            quote_label.set_lines(3)
            quote_label.set_ellipsize(Pango.EllipsizeMode.END)
            add_css_class(quote_label, "sd-bubble-quote-text")
            quote_box.append(quote_label)
            content.append(quote_box)

        is_automatic = text.startswith(AUTOMATIC_MESSAGE_PREFIX)

        if is_automatic:
            # "[Automatic Message] Hey!...": said in grey, in your language, above the text that was sent
            text = text[len(AUTOMATIC_MESSAGE_PREFIX):]
            automatic_label = self._create_label(_("Automatic message"), wrap=False)
            add_css_class(automatic_label, "sd-bubble-automatic")
            content.append(automatic_label)

        # A label with a whole book in it hangs the window
        text = sdsafety.limit_text(text, sdsafety.MAX_SHOWN_MESSAGE)
        text_label = self._create_label(text, markup=self._get_markup(text, message_type))
        text_label.connect("activate-link", self.on_activate_link)
        add_css_class(text_label, "sd-bubble-text")

        if is_only_emoji(text):
            add_css_class(text_label, "sd-bubble-emoji")

        content.append(Clamp(text_label, TEXT_WIDTH, start=True))

    @staticmethod
    def _get_markup(text, message_type):
        """The text with its links, and the watched words in the accent colour."""

        # pylint: disable=protected-access
        keywords = ChatView._sd_get_keywords() if message_type == MessageType.HILITE else []
        parts = []
        position = 0

        for match in ChatView.URL_REGEX.finditer(text):
            parts.append((text[position:match.start()], None))
            parts.append((match.group(), match.group()))
            position = match.end()

        parts.append((text[position:], None))
        markup = []

        for part, url in parts:
            if not part:
                continue

            if url is not None:
                shown = urllib.parse.unquote(url) if url.lower().startswith("slsk://") else url
                markup.append(
                    f'<a href="{GLib.markup_escape_text(url)}">{GLib.markup_escape_text(shown)}</a>')
                continue

            markup.append(BubbleChatView._mark_keywords(part, keywords))

        return "".join(markup)

    @staticmethod
    def _mark_keywords(text, keywords):

        words = [re.escape(keyword) for keyword in sorted(keywords, key=len, reverse=True) if keyword]

        if not words:
            return GLib.markup_escape_text(text)

        # Looked for in the text and not in its markup, where "amp" is also in "&amp;"
        result = []
        position = 0

        for match in re.finditer(rf"(?<![^\W_])(?:{'|'.join(words)})(?![^\W_])", text, re.IGNORECASE):
            result.append(GLib.markup_escape_text(text[position:match.start()]))
            result.append(f'<span weight="600">{GLib.markup_escape_text(match.group())}</span>')
            position = match.end()

        result.append(GLib.markup_escape_text(text[position:]))
        return "".join(result)

    # Events #

    @staticmethod
    def on_activate_link(_label, url):
        open_uri(url)
        return True

    def _find_pressed(self, pos_x, pos_y):

        self.pressed_bubble = self.pressed_url = self.pressed_person = None
        picked = self.widget.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        while picked is not None and picked is not self.widget:
            if hasattr(picked, "sd_person"):
                self.pressed_person = picked.sd_person

            if hasattr(picked, "sd_message"):
                self.pressed_bubble = picked
                break

            picked = picked.get_parent()

        if self.pressed_bubble is not None:
            message = self.pressed_bubble.sd_message[1]
            match = ChatView.URL_REGEX.search(message)
            self.pressed_url = match.group() if match else None

    def on_menu(self, pos_x, pos_y):
        """On the picture or the name of someone, their menu, as everywhere, instead of the one of the message."""

        self._find_pressed(pos_x, pos_y)

        if not self.pressed_person or self.username_event is None:
            return True

        self.username_event(pos_x, pos_y, self.pressed_person)
        return False

    def get_has_selection(self):
        return self.pressed_bubble is not None

    def get_url_for_current_pos(self):
        return self.pressed_url

    def get_message_for_current_pos(self):
        """(name, message) of the bubble under the pointer of the last click, for Reply."""

        if self.pressed_bubble is None:
            return None, None

        username, message, _moment = self.pressed_bubble.sd_message

        if message.startswith("> ") and "\n" in message:
            message = message.partition("\n")[2]

        return username, message

    def get_text(self):

        lines = []

        for kind, moment, username, message, _message_type in self.entries:
            if kind != "message":
                continue

            hour = time.strftime("%Y-%m-%d %H:%M", time.localtime(moment)) if moment is not None else ""
            lines.append(f"{hour} [{username}] {message}" if username else f"{hour} {message}")

        return "\n".join(lines)

    def on_copy_text(self, *_args):

        if self.pressed_bubble is not None:
            clipboard.copy_text(self.get_message_for_current_pos()[1])

    def on_copy_link(self, *_args):

        if self.pressed_url:
            clipboard.copy_text(self.pressed_url)

    def on_copy_all_text(self, *_args):
        clipboard.copy_text(self.get_text())

    def on_clear_all_text(self, *_args):
        self.clear()

    # Find in the conversation (Ctrl+F) #

    def find(self, query, backwards=False, from_start=False):
        """Marks the next bubble that has the text, and shows it."""

        bubbles = []
        child = self.widget.get_first_child()

        while child is not None:
            if hasattr(child, "sd_message"):
                bubbles.append(child)

            child = child.get_next_sibling()

        if self.found_bubble is not None:
            remove_css_class(self.found_bubble, "sd-bubble-found")

        if not query or not bubbles:
            self.found_bubble = None
            return

        query = strip_accents(query).casefold()
        start = -1 if backwards else 0

        if not from_start and self.found_bubble in bubbles:
            start = bubbles.index(self.found_bubble) + (-1 if backwards else 1)
        elif backwards:
            start = len(bubbles) - 1

        order = list(range(start, -1, -1)) + list(range(len(bubbles) - 1, start, -1)) if backwards else \
            list(range(start, len(bubbles))) + list(range(0, start))

        for index in order:
            if 0 <= index < len(bubbles) and query in strip_accents(bubbles[index].sd_message[1]).casefold():
                self.found_bubble = bubbles[index]
                add_css_class(self.found_bubble, "sd-bubble-found")
                self.was_at_bottom = False
                self.scroll_to_widget(self.found_bubble)
                return

        self.found_bubble = None

    # What ChatView also has #

    def update_user_tag(self, *_args):
        pass

    def update_user_tags(self):
        pass

    def update_tags(self):
        pass


class BubbleSearchBar(TextSearchBar):
    """Ctrl+F in a conversation in bubbles: marks the bubble with the text and goes to it."""

    def __init__(self, chat_view, search_bar, controller_widget=None, focus_widget=None, placeholder_text=None):

        self.chat_view = chat_view
        super().__init__(chat_view.widget, search_bar, controller_widget=controller_widget,
                         focus_widget=focus_widget, placeholder_text=placeholder_text)

    def on_search_match(self, search_type, restarted=False):

        if not self.search_bar.get_search_mode():
            return

        self.chat_view.find(self.entry.get_text(), backwards=(search_type == "previous"),
                            from_start=(search_type == "typing"))

    def set_visible(self, visible):

        self.search_bar.set_search_mode(visible)

        if visible:
            self.entry.grab_focus()
            return

        self.chat_view.find("")

        if self.focus_widget is not None and self.focus_widget.get_sensitive():
            self.focus_widget.grab_focus()
