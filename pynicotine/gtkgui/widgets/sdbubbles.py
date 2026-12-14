# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Private conversations in bubbles (D-480), as WhatsApp and the other chats of the phone: yours on the right
with a soft tint of the accent colour (the same as the chosen piece of a segmented control), the other
person's on the left in grey. Messages that follow from the same person within a few minutes go together, and
the hour goes small inside each bubble. Rooms too (D-526), with each person's picture and name in colour on
the first bubble of a group; only the feed of all public rooms keeps its rows (ChatView).

It answers to what PrivateChat asks of a ChatView, so the rest of the private chat doesn't change."""

import re
import time
import urllib.parse

from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from pynicotine.config import config
from pynicotine.core import core
from pynicotine.gtkgui.widgets import clipboard
from pynicotine.gtkgui.widgets.textentry import TextSearchBar
from pynicotine.gtkgui.widgets.textview import AUTOMATIC_MESSAGE_PREFIX
from pynicotine.gtkgui.widgets.textview import ChatView
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.gtkgui.widgets.theme import remove_css_class
from pynicotine.gtkgui.widgets.theme import set_margin_unscaled
from pynicotine.slskmessages import MessageType
from pynicotine.utils import open_uri

# Messages of the same person closer than this go in the same group
GROUP_SECONDS = 300

# Side margin of the conversation: the same as the header above it (D-481)
SIDE_MARGIN = 16

# Further up than this from the end counts as reading old messages
BOTTOM_MARGIN = 48

# Short messages put the hour on the same line, as WhatsApp does
SHORT_MESSAGE = 42

# The room for the picture beside a group of bubbles in a room (D-526): a small PersonAvatar
AVATAR_WIDTH = 32

# The oldest bubbles go away beyond this, so a long conversation doesn't slow the window down
MAX_MESSAGES = 1500

_leecher_patterns = {"message": None, "patterns": []}


def get_automatic_event(message):
    """D-562: what the program sent by itself (the message to someone who doesn't share, an automatic reply)
    is not a bubble of yours: it's a grey line in the middle that says so. None for a message you wrote."""

    if message.startswith(AUTOMATIC_MESSAGE_PREFIX):
        return _("Automatic message: %s") % message[len(AUTOMATIC_MESSAGE_PREFIX):]

    leecher_message = config.sections["souldigger"].get("leecher_message") or ""

    if _leecher_patterns["message"] != leecher_message:
        # Each line goes out as a message of its own, with the number of files in place of %files%
        _leecher_patterns["message"] = leecher_message
        _leecher_patterns["patterns"] = [
            re.compile(re.escape(line.strip()).replace(re.escape("%files%"), r"\d+"))
            for line in leecher_message.splitlines() if line.strip()]

    text = message.strip()

    if any(pattern.fullmatch(text) for pattern in _leecher_patterns["patterns"]):
        return _("Automatic message, because they don't share enough: %s") % text

    return None


class _BubbleList(Gtk.Box):
    """The column of bubbles. It takes margins on screen, as a text view does, so ReadingWidth can centre
    it when the person's card is hidden."""

    def __init__(self):

        super().__init__(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.END, focusable=True)
        self._margins = [0, 0]

    def get_width(self):  # pylint: disable=arguments-differ
        """The width of the conversation, margins included: ReadingWidth changes the margins from it, and the
        list's own width shrinks with them (a text view keeps its margins inside)."""

        parent = self.get_parent()
        return parent.get_width() if parent is not None else super().get_width()

    def get_left_margin(self):
        return self._margins[0]

    def set_left_margin(self, value):
        self._margins[0] = value
        set_margin_unscaled(self, "start", value)

    def set_right_margin(self, value):
        self._margins[1] = value
        set_margin_unscaled(self, "end", value)


class BubbleChatView:

    def __init__(self, parent, message_entry=None, username_event=None, show_names=False):

        self.message_entry = message_entry
        self.show_names = show_names   # D-526: in a room, who says what
        self.username_event = username_event
        self.scrollable = parent
        self.sd_columns = True
        self.sd_last_message = None
        self.auto_scroll = False
        self.status_users = {}

        self.entries = []
        self.transfer_entries = []     # D-525: what you sent each other, between the messages
        self.group = None
        self.pressed_bubble = None
        self.pressed_url = None
        self.found_bubble = None

        self.widget = _BubbleList()
        add_css_class(self.widget, "sd-bubbles")
        margin = round(SIDE_MARGIN * get_ui_scale())
        self.widget.set_left_margin(margin)
        self.widget.set_right_margin(margin)

        # D-525: the person's card on top of the conversation, the messages at the bottom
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

        # Which bubble is under the pointer when the menu opens (Copy, Copy Link, Reply)
        gesture = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        gesture.connect("pressed", self.on_pressed)
        self.widget.add_controller(gesture)

        # PC test of e8d6889: the right edge of the bubbles lines up with the end of the box you write in, not
        # with the send arrow beside it (the two columns share an edge, as on a grid)
        self._base_right_margin = margin
        self.link_callback = None
        self.widget.add_tick_callback(self._align_with_entry)

        # D-459: «go to the end» and «@» arrows when you've scrolled up to read
        from pynicotine.gtkgui.widgets.sdchatarrows import ChatArrows  # pylint: disable=import-outside-toplevel
        self.sd_arrows = ChatArrows(self)

    def _align_with_entry(self, *_args):

        entry = getattr(self.message_entry, "widget", self.message_entry)
        scrollable = self.scrollable
        right_margin = self._base_right_margin

        if entry is not None and entry.get_mapped() and scrollable.get_mapped():
            found, bounds = entry.compute_bounds(scrollable)

            if found:
                entry_end = bounds.get_x() + bounds.get_width()
                gap = scrollable.get_width() - entry_end

                # Only when the box is below this conversation (it moves from one conversation to the other)
                if 0 <= gap < scrollable.get_width() // 3:
                    right_margin = max(right_margin, round(gap))

        if right_margin != self.widget.get_margin_end():
            self.widget.set_right_margin(right_margin)

        return True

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
                self.scroll_idle_id = GLib.idle_add(self._scroll_bottom_idle)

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
            self.rebuild()

    def add_divider(self, text):
        """«While you were away» across the conversation, in the accent colour (D-109)."""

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
        """D-526: «kondenado joined the room · You follow them», small in a pill in the middle."""

        entry = ("event", time.time(), None, text, None)
        self.entries.append(entry)
        self._add_entry(entry)

    def set_intro(self, widget):
        """D-525: a card at the top of the conversation (who they are and what they share)."""

        while (child := self.intro_box.get_first_child()) is not None:
            self.intro_box.remove(child)

        if widget is not None:
            self.intro_box.append(widget)

    def set_transfers(self, transfer_entries):
        """D-525: [(moment, direction, title, subtitle)] of what you've sent each other, oldest first. Each
        one shows as a card at its moment, between the messages."""

        entries = [("transfer", moment, direction, (title, subtitle), None)
                   for moment, direction, title, subtitle in transfer_entries if moment]

        if entries == self.transfer_entries:
            return

        self.transfer_entries = entries
        self.rebuild()

    def rebuild(self):

        child = self.widget.get_first_child()

        while child is not None:
            next_child = child.get_next_sibling()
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

    def clear(self):

        self.entries.clear()
        self.rebuild()
        self.sd_arrows.clear()

    def _add_entry(self, entry):

        kind, moment, username, message, message_type = entry
        day = time.localtime(moment)[:3] if moment is not None else None

        if day is not None and (self.group is None or self.group[2] != day):
            label = Gtk.Label(label=ChatView.sd_day_text(moment), halign=Gtk.Align.CENTER)
            add_css_class(label, "sd-bubble-day")
            self.widget.append(label)
            self.group = (None, 0, day)

        if kind == "divider":
            self.widget.append(self._create_divider(message))
            self.group = (None, 0, self.group[2] if self.group else None)
            return None

        if kind == "event":
            label = self._create_label(message, wrap=True)
            label.set_halign(Gtk.Align.CENTER)
            label.set_justify(Gtk.Justification.CENTER)
            add_css_class(label, "sd-bubble-event")
            self.widget.append(label)
            self.group = (None, 0, day)
            return None

        if kind == "transfer":
            self.widget.append(self._create_transfer_card(moment, username, *message))
            self.group = (None, 0, day)
            return None

        automatic_event = get_automatic_event(message) if (
            kind == "message" and username and self._is_own(username, message_type)) else None

        if automatic_event is not None:
            label = self._create_label(automatic_event, wrap=True)
            label.set_halign(Gtk.Align.CENTER)
            label.set_justify(Gtk.Justification.CENTER)
            add_css_class(label, "sd-bubble-event")
            self.widget.append(label)
            self.group = (None, 0, day)
            return label

        if message_type in (MessageType.ACTION, MessageType.COMMAND) or not username:
            # «* name does something», and what the program says: a line of its own, in the middle
            if message_type == MessageType.ACTION and username:
                message = f"* {username} {message.removeprefix('* ')}"

            label = self._create_label(message, wrap=True)
            label.set_halign(Gtk.Align.CENTER)
            label.set_justify(Gtk.Justification.CENTER)
            add_css_class(label, "sd-bubble-note")
            self.widget.append(label)
            self.group = (None, 0, day)
            return None

        group = self.group
        is_first = not (group is not None and group[0] == username and moment is not None
                        and moment - group[1] < GROUP_SECONDS)

        if is_first and group is not None and group[0] is not None:
            # Air between the groups
            spacer = Gtk.Box()
            add_css_class(spacer, "sd-bubble-gap")
            self.widget.append(spacer)

        is_own = self._is_own(username, message_type)
        links = [match.group() for match in ChatView.URL_REGEX.finditer(message)
                 if match.group().startswith("slsk://")]
        only_link = len(links) == 1 and message.strip() == links[0]

        if only_link:
            # D-526: a folder or a file someone shares by its link is a card with «Open», not a long address
            bubble = self._create_link_card(moment, username, message, links[0], is_own)
        else:
            bubble = self._create_bubble(moment, username, message, message_type, is_first)

        if self.show_names and not is_own:
            # Their picture beside the first bubble of a group, and the same room for the rest
            row = Gtk.Box(spacing=8, halign=Gtk.Align.START)

            if is_first:
                from pynicotine.gtkgui.widgets.sdavatar import PersonAvatar  # pylint: disable=import-outside-toplevel
                avatar = PersonAvatar(username, size="small")
                avatar.widget.set_valign(Gtk.Align.START)
                row.append(avatar.widget)
            else:
                row.append(Gtk.Box(width_request=AVATAR_WIDTH))

            row.append(bubble)
            row.sd_bubble = bubble
            self.widget.append(row)
        else:
            self.widget.append(bubble)

        if not only_link:
            for url in links:
                self.widget.append(self._create_link_card(moment, username, message, url, is_own, indent=True))

        self.group = (username, moment or 0, day)
        return bubble

    def on_link_card_clicked(self, _button, url):

        # D-530: the chat can show the folder beside it; if not, Users opens it
        if self.link_callback is None or not self.link_callback(url):
            open_uri(url)

    @staticmethod
    def _is_own(username, message_type):

        # Before logging in there's no login name yet, and the log is read then: your messages are the LOCAL
        # ones, or the ones with the name of the account in the configuration (PC test of 039f7dd)
        login_username = core.users.login_username if core.users is not None else None
        return (message_type == MessageType.LOCAL
                or username in {login_username, config.sections["server"]["login"]} - {None, ""})

    def _create_link_card(self, moment, username, message, url, is_own, indent=False):
        """«Tales of the Inexpressible · eexeen's folder · 04:01  [Open]» for a slsk:// link (D-526)."""

        parts = urllib.parse.unquote(url[len("slsk://"):]).split("/")
        owner = parts[0]
        is_folder = url.endswith("/")
        title = next((part for part in reversed(parts[1:]) if part), owner)
        subtitle = (_("%s's folder") if is_folder else _("%s's file")) % owner

        row = Gtk.Box(halign=Gtk.Align.END if is_own else Gtk.Align.START)

        if indent and self.show_names and not is_own:
            row.set_margin_start(AVATAR_WIDTH + 8)

        card = Gtk.Box(spacing=12)
        add_css_class(card, "sd-bubble-transfer")
        add_css_class(card, "sd-bubble-link")
        card.sd_message = (username, message, moment)

        icon = Gtk.Image(icon_name="sd-folder-symbolic" if is_folder else "sd-fl-album-symbolic",
                         valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-bubble-transfer-icon")
        card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=48)
        add_css_class(title_label, "sd-bubble-transfer-title")
        texts.append(title_label)
        hour = f" · {time.strftime('%H:%M', time.localtime(moment))}" if moment is not None else ""
        subtitle_label = Gtk.Label(label=subtitle + hour, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(subtitle_label, "sd-bubble-transfer-subtitle")
        texts.append(subtitle_label)
        card.append(texts)

        button = Gtk.Button(label=_("Open"), valign=Gtk.Align.CENTER, tooltip_text=url)
        button.connect("clicked", self.on_link_card_clicked, url)
        card.append(button)
        row.append(card)

        if indent:
            return row

        row.sd_message = card.sd_message
        return row

    @staticmethod
    def _create_transfer_card(moment, direction, title, subtitle):
        """D-525: «Bill Evans – Sunday at the Village Vanguard · They downloaded · 7 files · 412 MB ✓», on the
        side of whoever sent it."""

        is_own = (direction == "up")
        row = Gtk.Box(halign=Gtk.Align.END if is_own else Gtk.Align.START)
        card = Gtk.Box(spacing=12)
        add_css_class(card, "sd-bubble-transfer")

        icon = Gtk.Image(icon_name="sd-arrow-upload-symbolic" if is_own else "sd-arrow-download-symbolic",
                         valign=Gtk.Align.CENTER)
        add_css_class(icon, "sd-bubble-transfer-icon")
        card.append(icon)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        title_label = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=48)
        add_css_class(title_label, "sd-bubble-transfer-title")
        texts.append(title_label)
        subtitle_label = Gtk.Label(label=f"{subtitle} · {time.strftime('%H:%M', time.localtime(moment))}",
                                   xalign=0, ellipsize=Pango.EllipsizeMode.END)
        add_css_class(subtitle_label, "sd-bubble-transfer-subtitle")
        texts.append(subtitle_label)
        card.append(texts)

        done = Gtk.Image(icon_name="sd-checkmark-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Finished"))
        add_css_class(done, "sd-bubble-transfer-done")
        card.append(done)
        row.append(card)
        return row

    def _create_divider(self, text):

        row = Gtk.Box(spacing=10)
        add_css_class(row, "sd-bubble-away")

        for position in range(2):
            separator = Gtk.Separator(hexpand=True, valign=Gtk.Align.CENTER)
            row.append(separator)

            if position == 0:
                row.append(Gtk.Label(label=text))

        return row

    @staticmethod
    def _create_label(text, wrap=True, markup=None):

        label = Gtk.Label(xalign=0, wrap=wrap, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=58)

        if markup is not None:
            label.set_markup(markup)
        else:
            label.set_text(text)

        return label

    def _create_bubble(self, moment, username, message, message_type, is_first):

        is_own = self._is_own(username, message_type)
        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.END if is_own else Gtk.Align.START)
        add_css_class(bubble, "sd-bubble")
        add_css_class(bubble, "sd-bubble-own" if is_own else "sd-bubble-other")

        if is_first:
            add_css_class(bubble, "sd-bubble-first")

        mentions_you = ChatView._sd_mentions_you(message)  # pylint: disable=protected-access

        if message_type == MessageType.HILITE and mentions_you:
            add_css_class(bubble, "sd-bubble-mention")

        bubble.sd_message = (username, message, moment)
        text = message
        name_label = None

        if self.show_names and is_first and not is_own and username:
            # D-526: the name in the colour of their picture, as in a group of WhatsApp
            from pynicotine.gtkgui.widgets.sdavatar import get_colour_index  # pylint: disable=import-outside-toplevel

            name_label = self._create_label(username, wrap=False)
            name_label.set_ellipsize(Pango.EllipsizeMode.END)
            add_css_class(name_label, "sd-bubble-name")
            add_css_class(name_label, f"sd-person-name-colour-{get_colour_index(username)}")
            bubble.append(name_label)

        if text.startswith("> ") and "\n" in text:
            # D-108: the quote of a reply, in a box above the answer
            quote, _newline, text = text.partition("\n")
            quoted_name, separator, quoted_text = quote[2:].partition(": ")

            if not separator:
                quoted_name, quoted_text = None, quote[2:]

            quote_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            add_css_class(quote_box, "sd-bubble-quote")

            if quoted_name:
                name_label = self._create_label(quoted_name, wrap=False)
                name_label.set_ellipsize(Pango.EllipsizeMode.END)
                add_css_class(name_label, "sd-bubble-quote-name")
                quote_box.append(name_label)

            quote_label = self._create_label(quoted_text)
            quote_label.set_lines(3)
            quote_label.set_ellipsize(Pango.EllipsizeMode.END)
            add_css_class(quote_label, "sd-bubble-quote-text")
            quote_box.append(quote_label)
            bubble.append(quote_box)

        is_automatic = text.startswith(AUTOMATIC_MESSAGE_PREFIX)

        if is_automatic:
            # «[Automatic Message] Hey!…»: said in grey, in your language, above the text that was sent
            text = text[len(AUTOMATIC_MESSAGE_PREFIX):]
            automatic_label = self._create_label(_("Automatic message"), wrap=False)
            add_css_class(automatic_label, "sd-bubble-automatic")
            bubble.append(automatic_label)

        text_label = self._create_label(text, markup=self._get_markup(text, message_type))
        text_label.connect("activate-link", self.on_activate_link)
        add_css_class(text_label, "sd-bubble-text")

        time_label = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.END)
        add_css_class(time_label, "sd-bubble-time")

        if moment is not None:
            time_label.set_text(time.strftime("%H:%M", time.localtime(moment)))
            bubble.set_tooltip_text(time.strftime("%x %H:%M", time.localtime(moment)))

        if len(text) < SHORT_MESSAGE and "\n" not in text and bubble.get_last_child() in (None, name_label):
            row = Gtk.Box()
            row.append(text_label)
            row.append(time_label)
            bubble.append(row)
        else:
            bubble.append(text_label)
            bubble.append(time_label)

        return bubble

    @staticmethod
    def _get_markup(text, message_type):
        """The text with its links, and the watched words in the accent colour (D-107)."""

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

            escaped = GLib.markup_escape_text(part)

            for keyword in keywords:
                escaped = BubbleChatView._mark_keyword(escaped, GLib.markup_escape_text(keyword))

            markup.append(escaped)

        return "".join(markup)

    @staticmethod
    def _mark_keyword(escaped, keyword):

        lower = escaped.lower()
        result = []
        position = 0
        start = lower.find(keyword.lower())

        while start > -1:
            end = start + len(keyword)
            is_word = ((start == 0 or not lower[start - 1].isalnum())
                       and (end == len(lower) or not lower[end].isalnum()))

            if is_word:
                result.append(escaped[position:start])
                result.append(f'<span weight="600">{escaped[start:end]}</span>')
                position = end

            start = lower.find(keyword.lower(), end)

        result.append(escaped[position:])
        return "".join(result)

    # Events #

    @staticmethod
    def on_activate_link(_label, url):
        open_uri(url)
        return True

    def on_pressed(self, _gesture, _num_pressed, pos_x, pos_y):

        self.pressed_bubble = self.pressed_url = None
        picked = self.widget.pick(pos_x, pos_y, Gtk.PickFlags.DEFAULT)

        while picked is not None and picked is not self.widget:
            if hasattr(picked, "sd_message"):
                self.pressed_bubble = picked
                break

            picked = picked.get_parent()

        if self.pressed_bubble is not None:
            message = self.pressed_bubble.sd_message[1]
            match = ChatView.URL_REGEX.search(message)
            self.pressed_url = match.group() if match else None

    def get_has_selection(self):
        return self.pressed_bubble is not None

    def get_url_for_current_pos(self):
        return self.pressed_url

    def get_message_for_current_pos(self):
        """(name, message) of the bubble under the pointer of the last click, for «Reply» (D-108)."""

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
            bubble = getattr(child, "sd_bubble", child)

            if hasattr(bubble, "sd_message"):
                bubbles.append(bubble)

            child = child.get_next_sibling()

        if self.found_bubble is not None:
            remove_css_class(self.found_bubble, "sd-bubble-found")

        if not query or not bubbles:
            self.found_bubble = None
            return

        query = query.lower()
        start = -1 if backwards else 0

        if not from_start and self.found_bubble in bubbles:
            start = bubbles.index(self.found_bubble) + (-1 if backwards else 1)
        elif backwards:
            start = len(bubbles) - 1

        order = list(range(start, -1, -1)) + list(range(len(bubbles) - 1, start, -1)) if backwards else \
            list(range(start, len(bubbles))) + list(range(0, start))

        for index in order:
            if 0 <= index < len(bubbles) and query in bubbles[index].sd_message[1].lower():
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
