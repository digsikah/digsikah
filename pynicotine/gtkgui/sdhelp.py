# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Help, opened with F1."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.core import core
from pynicotine.gtkgui.widgets import sdkeyboard
from pynicotine.gtkgui.widgets.sdclamp import PageColumn
from pynicotine.gtkgui.widgets.sdfindpage import FindEntry
from pynicotine.gtkgui.widgets.sdfindpage import FindPage
from pynicotine.gtkgui.widgets.sdfindpage import connect_field
from pynicotine.gtkgui.widgets.sdfindpage import show_found
from pynicotine.gtkgui.widgets.sdlinebreaks import tie_label_words
from pynicotine.gtkgui.widgets.sdrelease import release_page
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize
from pynicotine.utils import open_uri


def _get_key_names():
    """The names on the keys, as Windows writes them in each language."""

    return {
        # TRANSLATORS: The Ctrl key, as printed on keyboards in your language
        "Ctrl": _("Ctrl"),
        # TRANSLATORS: The Shift key, as printed on keyboards in your language (short)
        "Shift": _("Shift"),
        # TRANSLATORS: The space bar, as Windows names it in shortcuts
        "Space": _("Space"),
        # As the menus write it
        "Enter": Gtk.accelerator_get_label(Gdk.KEY_Return, 0),
        # TRANSLATORS: The Tab key
        "Tab": _("Tab"),
        # TRANSLATORS: The Delete key, as printed on keyboards in your language (short)
        "Del": _("Del")
    }


def _keycaps(shortcut):
    """A shortcut drawn as keys, one box per key, like PowerToys' ShortcutControl."""

    key_names = _get_key_names()
    box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
    box.set_size_request(160, -1)

    for key in shortcut.split("+"):
        key_label = Gtk.Label(label=key_names.get(key, key))
        add_css_class(key_label, "sd-keycap")
        box.append(key_label)

    return box


def _label(text, css_class=None, wrap=True, **kwargs):

    label = Gtk.Label(label=text, xalign=0, wrap=wrap, max_width_chars=70, **kwargs)

    if wrap:
        tie_label_words(label)

    if css_class:
        add_css_class(label, css_class)

    return label


# An icon for each topic in the sidebar, like the sections of Settings
TOPIC_ICONS = {
    "soulseek": "sd-users-symbolic", "search": "sd-search-symbolic", "locks": "sd-lock-symbolic",
    "quality": "sd-music-note-symbolic", "ports": "sd-config-connection-symbolic",
    "privacy": "sd-config-privacy-symbolic", "shortcuts": "sd-fl-keyboard-symbolic"
}


def _get_minimum():
    return core.leechrules.get_minimum() if core.leechrules is not None else 0


def get_topics():
    """(topic id, title, intro, [(heading or None, [(title, text)])])."""

    # Short on purpose: what the program can't say where it happens. The rest goes in the place where it's used
    minimum = _get_minimum()
    minimum_text = (
        _("Users who share fewer than %s files can't download from you, unless they're in one of your groups. "
          "You can change it in Settings.") % humanize(minimum)
        if minimum else
        _("Anyone can download from you. You can ask for a minimum of shared files in Settings."))

    return [
        ("soulseek", _("How Soulseek works"), None, [
            (None, [
                (_("You download straight from other users"),
                 _("If someone disconnects, the download stops until they come back.")),
                (_("Everyone shares here"),
                 minimum_text),
                (_("Queues are normal"),
                 _("In yours, the ones who have donated to Soulseek go first (they have “privileges”), then "
                   "your groups, and then everyone else.")),
                (_("If a download doesn't start"),
                 _("Right-click it and choose “Why isn't it downloading?” or “Find another source”.")),
                (_("Good manners"),
                 _("Don't download someone's whole collection in one go without telling them, and say thank "
                   "you.")),
                (_("Never charge or pay"),
                 _("On Soulseek you share, you don't sell. Those who sell access are often scammers.")),
                # People often don't know where to report it
                (_("If you find illegal content"),
                 _("Don't download it, not even to check. If it's child sexual abuse material, report it to the "
                   "hotline in your country (inhope.org); you can do it anonymously. For anything else, go to "
                   "the police. You can also tell Soulseek's administrators: their names are in the rules at "
                   "slsknet.org."))
            ])
        ]),
        ("search", _("How to Search"), None, [
            (None, [
                ("stereolab dots",
                 _("All the words, in any order.")),
                ('"dots and loops"',
                 _("The words together and in that order.")),
                ("stereolab -live",
                 _("Without the word that has the hyphen.")),
                # Other programs only answer when there's a whole word too
                ("*lab dots",
                 _("Words that end like that, such as “Stereolab”. It needs a whole word beside it.")),
                (_("If an artist gives no results"),
                 _("The Soulseek server hides some names. Search for the title of a song or an album."))
            ])
        ]),
        ("locks", _("Locks"),
         _("Everything you share is open to everyone, except what you lock in Shared folders. There are two "
           "kinds of lock:"), [
            (None, [
                (_("On request"),
                 _("Everyone can see it, but they have to ask you for access to download it.")),
                (_("Hidden"),
                 _("Only the ones with access can see it. For everyone else, it doesn't show up in searches "
                   "either.")),
                (_("Following someone doesn't open any lock"),
                 _("It only shows them the parts of your profile that you've set to “Those you follow”. You "
                   "give access in Shared folders."))
            ])
        ]),
        ("quality", _("Sound quality"), None, [
            (None, [
                (_("Lossless: FLAC, ALAC, WAV, AIFF"),
                 _("They sound identical to the original and take up more space.")),
                (_("Lossy: MP3, AAC, Ogg, Opus"),
                 _("They throw away part of the sound to take up less space. In an MP3 at 320 kbps or V0, most "
                   "people don't notice.")),
                (_("Converting an MP3 to FLAC doesn't improve it"),
                 _("It takes up more space and sounds the same. It's what is known as a fake FLAC.")),
                (_("What “suspicious” means"),
                 _("The file is missing its high notes, as in an MP3. It isn't always fake: many old recordings "
                   "are missing them too."))
            ])
        ]),
        ("ports", _("Ports and connection"),
         _("The port is how others connect to you."), [
            (None, [
                (_("If it's closed"),
                 _("You can't connect with those who also have it closed. With everyone else, you can.")),
                (_("How to open it"),
                 _("Digsikah asks your router automatically (UPnP). If that doesn't work, open it in the router "
                   "yourself: the number is in Settings › Connection.")),
                # Many people are behind CGNAT and don't know why the port stays closed
                (_("If it's still closed"),
                 _("Your provider may share one IP address among several customers (CGNAT). Ask them for a "
                   "public IP address of your own, or use a VPN that opens ports.")),
                # The port the VPN gives isn't read automatically yet, so it has to be typed in by hand
                (_("With a VPN that opens ports"),
                 _("Copy the number the VPN gives you to “Port”, in Settings › Connection, and turn off “Open "
                   "the port automatically (UPnP)”. If the number changes, do it again."))
            ])
        ]),
        ("privacy", _("Privacy and data"),
         _("Digsikah doesn't collect anything about you: no usage statistics, no ads, no account with us."), [
            (_("What leaves your computer"), [
                (_("To the Soulseek server"),
                 _("Your username and password, your IP address, what you search for, your messages, whether "
                   "you're connected and how many files you share. As with any Soulseek program.")),
                (_("To other users"),
                 _("Your IP address, what you share (except what's hidden), your profile, the searches that "
                   "reach them and which program you use.")),
                (_("Your “Likes”"),
                 _("The 10 artists you share most are added automatically, and everyone can see them. You can "
                   "remove them in “Edit profile”.")),
                (_("What others may notice"),
                 _("Once a day, we look at the folders of those you follow. “Users like you” and the artists of "
                   "“Your collection” also search on their own. And if you both use Digsikah, whoever you "
                   "start following gets a notice (you can turn it off in Settings › Privacy).")),
                (_("Covers, pictures and new music"),
                 _("Only if you turn it on or ask for it. MusicBrainz, the Internet Archive, Wikimedia and "
                   "TheAudioDB get your IP address and names of artists, albums or songs, but never your "
                   "username or your files.")),
                (_("New versions, port and donations"),
                 _("Once a day, GitHub gets your IP address and sees that you use Digsikah (you can turn it off "
                   "in Settings › General). slsknet.org gets your IP address when the port is checked, and "
                   "your username if you open its donations page."))
            ]),
            # Common worries on r/Soulseek: viruses, and private documents shared by mistake
            (_("To stay safe"), [
                (_("Soulseek is not encrypted"),
                 _("Use a password you don't use anywhere else. Whoever controls the network you connect "
                   "through could see it, and your messages too.")),
                (_("Share only your music"),
                 _("Never your whole drive or your user folder. Others can download what you share, but they "
                   "can't change or delete it.")),
                (_("Don't open programs you've downloaded"),
                 _("Nor links from strangers in chats."))
            ]),
            (_("What stays here"), [
                (_("Chats, history and what you listen to"),
                 _("They're saved only on this computer. You can delete it all in Settings › Tools.")),
                (_("Your password"),
                 _("It's saved without encryption in the settings file: keep your Windows account safe.")),
                (_("To move to another computer"),
                 _("Take your latest backup there and choose “Digsikah backup” when the program opens for the "
                   "first time. Your password, your music and your pending downloads aren't in it."))
            ])
        ]),
        ("shortcuts", _("Keyboard Shortcuts"), None, [(None, [
            ("F1", _("This help")),
            ("Ctrl+,", _("Settings")),
            ("Ctrl+Shift+P", _("Command palette: type what you want to do")),
            ("Ctrl+1–5", _("Go to a tab at the top, in the order you see them")),
            ("Alt+←", _("Back to where you were (also the mouse's back button)")),
            ("Alt+→", _("Forward again, after going back (also the mouse's forward button)")),
            ("Esc", _("Clear what you wrote in the search. If nothing, close what is open on top: a menu, Settings, "
                      "this help…")),
            ("Ctrl+F", _("Search inside the list you have open")),
            ("Ctrl+T", _("New Search")),
            ("Ctrl+Shift+W", _("Wishes")),
            ("Ctrl+W", _("Close the search or the conversation, or leave the room")),
            ("Ctrl+Tab", _("Next tab: searches, people in Social, conversations")),
            ("Ctrl+Shift+Tab", _("Previous tab")),
            ("Enter", _("Open your song, or download the one you've selected. The same as a double click")),
            ("Alt+Enter", _("Properties of the file you've selected")),
            ("Shift+F10", _("The right-click menu of what you've selected")),
            ("Del", _("Remove what you've selected from the list (Transfers)")),
            ("Ctrl+Z", _("Undo what you just removed (Transfers)")),
            ("Space", _("Play or pause (if you have the small player on)")),
            ("Ctrl+Space", _("Play or pause, also while you're writing")),
            ("←", _("5 seconds back, in the window of the player")),
            ("→", _("5 seconds forward, in the window of the player")),
            ("Ctrl+Shift+A", _("Switch between away and online")),
            ("Ctrl+Shift+R", _("Rescan your shares now (it usually happens automatically)")),
            ("Ctrl+Q", _("Quit Digsikah"))
        ])])
    ]


class HelpDialog:
    """F1, inside the main window like Settings: ← in the title bar or Esc go back. Suggest a change and Report an
    error at the foot of every page; the guided tour inside the first page."""

    # The text fills the column, up to the end of the lines between the points. At the 60 letters of a text to read it
    # took less than half of the column of Settings and looked squeezed to the left
    CONTENT_WIDTH = 640

    def __init__(self, application):

        from pynicotine.gtkgui.sdlayout import EDGE  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import GAP  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.widgets.accelerator import Accelerator  # pylint: disable=import-outside-toplevel

        self.application = application
        self.pages = {}
        self.pending_topic = None

        content = Gtk.Box(vexpand=True)
        add_css_class(content, "sd-settings")
        add_css_class(content, "sd-help")

        # The same sidebar as Settings, 20 px from the window edges and from the page, so the title of a topic starts
        # where the title of a section of Settings does
        nav = Gtk.Box(css_classes=["sd-settings-nav"], orientation=Gtk.Orientation.VERTICAL, spacing=8,
                      width_request=240, margin_start=EDGE, margin_end=EDGE, margin_top=GAP, margin_bottom=GAP)
        # The same search field as Settings on top of the menu, so a word ("CGNAT", "fake FLAC") is found without
        # knowing its topic, and both menus start at the same height
        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search help"))
        magnifier = self.search_entry.get_first_child()

        if magnifier is not None:
            magnifier.set_margin_end(10)  # As in Settings

        self.search_entry.connect("search-changed", self.on_search_changed)
        nav.append(self.search_entry)

        self.sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        add_css_class(self.sidebar, "sd-settings-sidebar")
        self.sidebar.connect("row-selected", self.on_topic_selected)
        nav.append(Gtk.ScrolledWindow(child=self.sidebar, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True,
                                      propagate_natural_height=True))
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)

        # The results, as the results of Settings: the paragraphs under the name of their topic
        self.find_page = FindPage(
            self.CONTENT_WIDTH, lambda query: _("Results for “%s”") % query,
            lambda count: ngettext("%s result", "%s results", count) % humanize(count),
            lambda query: (_("Nothing in Help matches “%s”") % query, _("Try another word or a shorter one.")),
            always_text=True)
        self.found_query = None  # What you had typed when you opened a result: back returns to the results
        self.found_topic_id = None  # its page doesn't go to the top: show_found() takes it to the paragraph
        self.current_row = None
        connect_field(self.search_entry, self.find_page)

        content.append(nav)
        content.append(self.stack)

        # In a narrow window the topics go behind a ☰ button over the page, as in Settings
        from pynicotine.gtkgui.sdnavmenu import NavMenu  # pylint: disable=import-outside-toplevel
        self.nav_menu = NavMenu(content, nav, self.sidebar)
        self.widget = self.nav_menu.widget
        Accelerator("Escape", content, self.on_escape)

    def present(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            # Coming back from Settings, the tour and so on returns to the same topic of Help
            chrome.register_overlay_place("help", _("Help"), self._get_place_state, self._show_place_state)
            self.found_query = None
            chrome.settings_back_handlers["help"] = self.go_back_to_results
            chrome.settings_escape_handlers["help"] = self.on_escape
            chrome.settings_search_handlers["help"] = self.focus_search
            chrome.settings_back_texts["help"] = lambda: _("Back") if self.found_query else None
            chrome.show_settings(self.widget, name="help")

        self.on_show()

    def _get_place_state(self):

        return self.current_row.topic_id if self.current_row is not None else None

    def _show_place_state(self, topic_id):
        self.application.show_help(topic_id)

    def close(self):

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            chrome.hide_settings()

    def is_visible(self):
        return self.widget.get_mapped()

    def destroy(self):
        """Nothing to do: the main window takes it away."""

    def focus_search(self):
        """Ctrl+F. In a narrow window the field is in a menu."""
        return self.search_entry.get_mapped() and self.search_entry.grab_focus()

    def on_escape(self, *_args):

        if sdkeyboard.clear_text(self.search_entry):
            # First the search, then the page
            return True

        chrome = getattr(self.application.window, "sd_chrome", None)

        if chrome is not None:
            # Esc goes back to where you were before Help
            chrome.go_back()
        else:
            self.close()

        return True

    def _build(self):

        from pynicotine.gtkgui.sdlayout import EDGE  # pylint: disable=import-outside-toplevel
        from pynicotine.gtkgui.sdlayout import GAP  # pylint: disable=import-outside-toplevel

        while (row := self.sidebar.get_row_at_index(0)) is not None:
            self.sidebar.remove(row)

        for page in list(self.pages.values()):
            self.stack.remove(page)
            release_page(page)

        self.pages.clear()
        entries = []

        if self.find_page.widget.get_parent() is None:
            self.stack.add_named(self.find_page.widget, "search-results")

        for topic_id, title, intro, sections in get_topics():
            entries.append(FindEntry(title, title, intro or "", icon_name=TOPIC_ICONS.get(topic_id),
                                     callback=lambda topic_id=topic_id: self.on_open_found(topic_id)))
            # The same rows as the sidebar of Settings: icon and title
            label_box = Gtk.Box(spacing=12, margin_start=12)  # The row is 36 px (CSS)
            label_box.append(Gtk.Image(icon_name=TOPIC_ICONS.get(topic_id, "sd-info-symbolic")))
            label_box.append(_label(title, wrap=False))
            row_overlay = Gtk.Overlay(child=label_box)
            row_overlay.add_overlay(Gtk.Box(css_classes=["sd-pill"], halign=Gtk.Align.START, valign=Gtk.Align.CENTER,
                                            can_target=False))
            row = Gtk.ListBoxRow(child=row_overlay)
            row.topic_id = topic_id
            self.sidebar.append(row)

            # Like the pages of Settings: 24 px after the sidebar, EDGE at the right, GAP above and below
            page = sdkeyboard.ReadingArea(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=GAP,
                                          margin_bottom=GAP, margin_start=24, margin_end=EDGE)
            add_css_class(page, "sd-help-page")  # Text to read: Body, 14 px
            # As in Settings: 12 px under the title, or its sentence close to it
            page.append(_label(title, "sd-wizard-title", margin_bottom=0 if intro else 4))

            if intro:
                page.append(_label(intro))

            if topic_id == "soulseek":
                # The guided tour goes inside the page, not in a bar at the top
                tour_box = self._support_box(
                    _("New to Digsikah?"), _("A short tour shows you what you can do, section by section."),
                    _("Take the guided tour"), self.on_tour)
                tour_box.set_margin_top(0)  # right under the title
                page.append(tour_box)

            for heading, items in sections:
                if heading:
                    page.append(_label(heading, "sd-help-heading", margin_top=8))

                for item_title, item_text in items:
                    item = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    add_css_class(item, "sd-help-item")

                    if topic_id == "shortcuts":
                        item = Gtk.Box(spacing=12)
                        add_css_class(item, "sd-help-item")
                        item.append(_keycaps(item_title))
                        item.append(_label(item_text, hexpand=True))
                    else:
                        item.append(_label(item_title, "sd-wizard-field-title"))
                        item.append(_label(item_text))

                    page.append(item)
                    # In Keyboard shortcuts the title is the keys: the text says what they do
                    is_shortcut = topic_id == "shortcuts"
                    entries.append(FindEntry(
                        title, item_text if is_shortcut else item_title, "" if is_shortcut else item_text,
                        item_title if is_shortcut else "", TOPIC_ICONS.get(topic_id),
                        lambda topic_id=topic_id, item=item: self.on_open_found(topic_id, item)))

            if topic_id == "soulseek":
                page.append(self._support_boxes())

            page.append(self._footer())
            scrolled = Gtk.ScrolledWindow(child=PageColumn(page, self.CONTENT_WIDTH),  # Centred, like Settings
                                          hscrollbar_policy=Gtk.PolicyType.NEVER)
            page.set_scrolled(scrolled)
            self.stack.add_named(scrolled, topic_id)
            self.pages[topic_id] = scrolled

        self.find_page.set_entries(entries)

    def _footer(self):
        """At the foot of every page: Suggest a change and Report an error."""

        footer = Gtk.Box(spacing=8, margin_top=24)
        add_css_class(footer, "sd-help-footer")
        # The question wraps in a narrow window instead of making it wider
        question = _label(_("Something missing or wrong in this page?"), "sd-t2", wrap=True)
        add_css_class(question, "sd-small")  # as big as its links
        footer.append(question)

        for label, callback in ((_("Suggest a change"), self.on_suggest),
                                (_("Report an error"), self.on_report_error)):
            button = Gtk.Button(label=label)
            add_css_class(button, "flat")
            add_css_class(button, "sd-link")
            button.connect("clicked", callback)
            footer.append(button)

        return footer

    def _support_box(self, title, text, button_label, callback):

        box = Gtk.Box(spacing=12, margin_top=8)
        add_css_class(box, "sd-wizard-note")
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        text_box.append(_label(title, "sd-wizard-field-title"))
        text_box.append(_label(text))
        button = Gtk.Button(label=button_label, valign=Gtk.Align.CENTER)
        button.connect("clicked", callback)
        box.append(text_box)
        box.append(button)
        return box

    def _support_boxes(self):

        from pynicotine.sdprivacy import DONATION_URL

        boxes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, margin_top=8)
        boxes.append(self._support_box(
            _("Support Soulseek"),
            _("Soulseek is free and runs on donations. If you donate, you get “privileges” for a while: you go first "
              "in everyone's queues. It's done on the official website, and Digsikah gets nothing from it."),
            _("Open slsknet.org"),
            lambda *_args: core.users.request_check_privileges(should_open_url=True)))

        # Only when there's a donation link
        if DONATION_URL:
            boxes.append(self._support_box(
                _("Support Digsikah"),
                _("Digsikah is free and open source. If it's useful to you, you can make a donation. It doesn't "
                  "put you ahead in any queue: it's just a way of saying thank you."),
                _("Open GitHub Sponsors"),
                lambda *_args: open_uri(DONATION_URL)))

        return boxes

    def show_topic(self, topic_id):

        index = 0

        while (row := self.sidebar.get_row_at_index(index)) is not None:
            if row.topic_id == topic_id:
                self.sidebar.select_row(row)
                sdkeyboard.follow_selection(self.sidebar)
                return

            index += 1

    def on_show(self, *_args):

        topic_id = self.pending_topic or self._get_place_state() or "soulseek"
        self.pending_topic = None
        self._build()
        self.show_topic(topic_id)

    def on_topic_selected(self, _list_box, row):

        if row is not None:
            is_forward = self.current_row is None or row.get_index() > self.current_row.get_index()
            self.application.window.sd_chrome.turn_part(self.stack, is_forward, is_vertical=True)
            self.current_row = row
            self.found_query = self.found_topic_id = None
            self.search_entry.set_text("")
            self.stack.set_visible_child_name(row.topic_id)
            # Always from the top: the focus going to the links at the bottom scrolled the page down
            idle_add(self._scroll_to_top, row.topic_id)

    def on_search_changed(self, entry):

        query = entry.get_text().strip()

        if not query:
            if self.sidebar.get_selected_row() is None:
                self.sidebar.select_row(self.current_row)
            return

        self.found_query = None
        self.find_page.find(query)
        # The results are of every topic: none is the chosen one
        self.sidebar.unselect_all()
        self.stack.set_visible_child_name("search-results")

    def on_open_found(self, topic_id, item=None):

        query = self.search_entry.get_text()
        self.show_topic(topic_id)
        self.found_query = query

        if item is not None:
            self.found_topic_id = topic_id
            show_found(self.pages[topic_id], item)

    def go_back_to_results(self):
        """Back from a paragraph you opened from the results returns to them."""

        if not self.found_query:
            return False

        self.search_entry.set_text(self.found_query)
        self.on_search_changed(self.search_entry)
        return True

    def _scroll_to_top(self, topic_id):

        scrolled = self.pages.get(topic_id)

        if scrolled is not None and topic_id != self.found_topic_id:
            scrolled.get_vadjustment().set_value(0)

        return False

    @staticmethod
    def on_suggest(*_args):

        from pynicotine.sdprivacy import DISCUSSIONS_URL
        open_uri(DISCUSSIONS_URL)

    def on_report_error(self, *_args):
        # The dialog opens over the Help, which stays where it was (closing it first left the dialog over the
        # section you were in before)
        self.application.show_report_error()

    def on_tour(self, *_args):
        self.application.start_tour()
