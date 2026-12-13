# SPDX-FileCopyrightText: 2026 Souldigger Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The arrows of a chat (D-459), as Unigram does: when you've scrolled up to read, a round arrow at the bottom
right takes you back to the end, with the number of new messages; if someone mentions you meanwhile, a second
one with «@» takes you to that message."""

from gi.repository import Gtk

from pynicotine.gtkgui.widgets.theme import add_css_class

# Further up than this from the end counts as reading old messages
BOTTOM_MARGIN = 48


class ChatArrows:

    def __init__(self, chat_view):

        self.chat_view = chat_view
        self.num_new = 0
        self.mention_mark = None

        scrollable = chat_view.scrollable
        parent = scrollable.get_parent()
        previous = scrollable.get_prev_sibling()

        # The arrows float over the messages: the scrolled window goes inside an overlay, where it was
        self.overlay = Gtk.Overlay(hexpand=scrollable.get_hexpand(), vexpand=scrollable.get_vexpand())

        for css_class in scrollable.get_css_classes():
            add_css_class(self.overlay, css_class)

        parent.remove(scrollable)
        self.overlay.set_child(scrollable)

        if isinstance(parent, Gtk.Box):
            parent.insert_child_after(self.overlay, previous)
        else:
            parent.set_child(self.overlay)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.END,
                      valign=Gtk.Align.END, margin_end=20, margin_bottom=12)

        self.mention_button = self._create_button(_("Go to the message that mentions you"))
        self.mention_button.set_child(Gtk.Label(label="@"))
        self.mention_button.connect("clicked", self.on_mention)

        self.bottom_button = self._create_button(_("Go to the newest messages"))
        bottom_content = Gtk.Overlay(child=Gtk.Image(icon_name="sd-arrow-down-symbolic"))
        self.count_label = Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START, visible=False, can_target=False)
        add_css_class(self.count_label, "sd-chat-arrow-count")
        bottom_content.add_overlay(self.count_label)
        self.bottom_button.set_child(bottom_content)
        self.bottom_button.connect("clicked", self.on_bottom)

        box.append(self.mention_button)
        box.append(self.bottom_button)
        self.overlay.add_overlay(box)

        self.adjustment = scrollable.get_vadjustment()
        self.adjustment.connect("notify::value", self.update)
        self.adjustment.connect("notify::page-size", self.update)

    @staticmethod
    def _create_button(tooltip_text):

        button = Gtk.Button(tooltip_text=tooltip_text, visible=False, can_focus=False)
        add_css_class(button, "circular")
        add_css_class(button, "sd-chat-arrow")
        return button

    def is_at_bottom(self):

        adjustment = self.adjustment
        return adjustment.get_value() >= adjustment.get_upper() - adjustment.get_page_size() - BOTTOM_MARGIN

    def message_added(self, was_at_bottom, mention_line=None, mention_widget=None):
        """A new message arrived (not an old one from the log). The message that mentions you is a line of
        a text view (rooms) or a bubble (private chats, D-480)."""

        if was_at_bottom:
            return

        self.num_new += 1

        if mention_widget is not None and self.mention_mark is None:
            self.mention_mark = mention_widget

        elif mention_line is not None and self.mention_mark is None:
            text_buffer = self.chat_view.textbuffer
            self.mention_mark = text_buffer.create_mark(
                None, self.chat_view.get_iter_at_line(mention_line), True)

        self.update()

    def update(self, *_args):

        if self.is_at_bottom():
            self.num_new = 0
            self._clear_mention()

        self.bottom_button.set_visible(not self.is_at_bottom())
        self.count_label.set_label(str(self.num_new) if self.num_new < 100 else "99+")
        self.count_label.set_visible(self.num_new > 0)
        self.mention_button.set_visible(self.mention_mark is not None)

    def _clear_mention(self):

        if self.mention_mark is not None:
            if isinstance(self.mention_mark, Gtk.TextMark):
                self.chat_view.textbuffer.delete_mark(self.mention_mark)

            self.mention_mark = None

    def clear(self):
        self.num_new = 0
        self._clear_mention()
        self.update()

    def on_bottom(self, *_args):
        self.chat_view.scroll_bottom()

    def on_mention(self, *_args):

        if isinstance(self.mention_mark, Gtk.Widget):
            self.chat_view.scroll_to_widget(self.mention_mark)
            self._clear_mention()

        elif self.mention_mark is not None:
            self.chat_view.widget.scroll_to_mark(self.mention_mark, 0, True, 0, 0.3)
            self._clear_mention()

        self.update()
