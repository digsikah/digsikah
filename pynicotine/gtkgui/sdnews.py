# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""What's new after an update, like PowerToys: once, the first time Digsikah opens after an update, a short page with
what changed. It can be turned off (Settings › General › Updates) and opened again from Settings › About.

Each entry has a number. Digsikah remembers the last one you've seen; a new install has seen them all."""

from gi.repository import Gtk

from pynicotine.config import config
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sdclamp import readable_text
from pynicotine.gtkgui.widgets.sddialogrows import DialogRow
from pynicotine.gtkgui.widgets.sddialogrows import DialogRows
from pynicotine.gtkgui.widgets.sddialogrows import dialog_row_icon
from pynicotine.gtkgui.widgets.theme import add_css_class


def get_news():
    """[(number, [(icon, title, text)])], the newest first. Add a new number at the top for each version. The text
    is one sentence of 100 letters at most, two lines: what you can do now and where. The rest is in Help."""

    return [
        (19, [
            ("sd-person-add-symbolic", _("Know who follows you"),
             _("If you both use Digsikah, you get a notice. To follow without telling, go to Settings › Privacy.")),
            ("sd-fl-sign-out-symbolic", _("Switch users"),
             _("Click your initial, at the top right, and choose “Sign out”."))
        ]),
        (18, [
            ("sd-fl-text-bullet-list-symbolic", _("Your lists and your other songs, together"),
             _("In “Your collection”, the Songs tab has both. What you listen to is a button on the right."))
        ]),
        (17, [
            ("sd-headphones-symbolic", _("What you listen to, in “Your collection”"),
             _("The artists, albums and songs you play most, and the last ones, with the “Listened to” button.")),
            ("sd-fl-text-bullet-list-symbolic", _("Fill your lists without leaving them"),
             _("Open a list and click “Add songs”. With “Sort by” you see it by artist, title or year."))
        ]),
        (16, [
            ("sd-fl-album-symbolic", _("All the albums of an artist, with their songs"),
             _("On an artist's page, choose “With their songs”: one album under the other, ready to play.")),
            ("sd-queue-symbolic", _("Change what comes next"),
             _("In the player window, open “Up next” to drag songs or take them out. “Undo” puts them back.")),
            ("sd-fl-document-copy-symbolic", _("From Search to your copy"),
             _("Right-click a song with a ✓ and choose “Open your copy”: it's shown in Shared folders."))
        ]),
        (15, [
            ("sd-fl-music-note-2-symbolic", _("Your collection has its own tab"),
             _("Your music, one click away. If you don't want the tab, hide it in Settings › Appearance.")),
            ("sd-heart-symbolic", _("Your favorite songs and your lists"),
             _("Click the heart of a song. To put it in a list of yours, right-click it.")),
            ("sd-fl-notepad-symbolic", _("What you listen to"),
             _("See it in “Your collection” › Listened to. It's written down only on this computer.")),
            ("sd-waveform-symbolic", _("The player, with the waveform"),
             _("In its window, with a moon that stops the music when you go to sleep.")),
            ("sd-headphones-symbolic", _("Between songs"),
             _("Choose a short pause, no gaps or a crossfade in Settings › Player."))
        ]),
        (14, [
            ("sd-activity-symbolic", _("New music by your artists"),
             _("Turn on the bell on an artist's page, and you'll get a notice when they release something."))
        ]),
        (13, [
            ("sd-search-symbolic", _("Your collection, in one search"),
             _("Type a name in “Your collection”: albums, artists and songs come up together."))
        ]),
        (12, [
            ("sd-person-symbolic", _("Pictures of artists, on their own"),
             _("In “Your collection” › Artists, the picture button can add them for you.")),
            ("sd-fl-contact-card-symbolic", _("More about each artist"),
             _("With a large photo, where they're from, who you got them from and others of the same genre."))
        ]),
        (11, [
            ("sd-person-symbolic", _("Your artists, with their pictures"),
             _("“Your collection” has an Artists tab. Click one to see all you have by them."))
        ]),
        (10, [
            ("sd-person-symbolic", _("Pictures of your artists"),
             _("In “Your collection”, click an artist's circle to search for their picture or paste one.")),
            ("sd-headphones-symbolic", _("Space pauses the song"),
             _("From anywhere, with the player on. While you're writing, use Ctrl+Space."))
        ]),
        # Also replaces the small player of number 1
        (9, [
            ("sd-headphones-symbolic", _("The player, in a window"),
             _("Click its cover to see it large, with an equalizer. Turn it on in Settings › Player.")),
            ("sd-fl-image-symbolic", _("Covers for the albums without one"),
             _("In “Your collection”, “Search for the cover” finds it and can put it inside the songs.")),
            ("sd-fl-tag-symbolic", _("Tags without junk"),
             _("Right-click your songs and choose “Clean the tags…” to remove ads and web addresses."))
        ]),
        # Replaces number 5 (Shared folders in one screen), which had the requests beside the folders
        (8, [
            ("sd-shared-folder-symbolic", _("Shared folders, with covers"),
             _("The pane on the right shows what's inside a folder and who can download it.")),
            ("sd-users-symbolic", _("Users: albums and folders in one place"),
             _("“Folders”, over someone's albums, shows everything they share."))
        ]),
        (7, [
            ("sd-fl-album-symbolic", _("Discover, inside your music"),
             _("Open an album in “Your collection” and click its artist to see the ones you don't have."))
        ]),
        (6, [
            ("sd-chat-symbolic", _("Social: Chat and Users"),
             _("Chat has your conversations and the rooms, and Users the ones you follow.")),
            ("sd-fl-mail-symbolic", _("New messages stay in sight"),
             _("The number on Social is still there after you close Digsikah and open it again."))
        ]),
        # Replaces number 2 (Users and Browse, together), whose sections are gone
        (3, [
            ("sd-person-symbolic", _("Your profile, at the top right"),
             _("Your profile opens from your picture, and History from Transfers."))
        ]),
        (1, [
            ("sd-speaker-symbolic", _("Sounds"),
             _("Choose discreet (your Windows sound), retro or none, in Settings › Notifications.")),
            ("sd-folder-add-symbolic", _("Drag and drop"),
             _("Drag a folder to Shared folders to share it, or search results to Transfers.")),
            ("sd-fl-rename-symbolic", _("Tidy names and covers"),
             _("What you download can get tidy names and its cover: see Settings › Downloads.")),
            ("sd-history-symbolic", _("Lists of offline users"),
             _("A person's Folders show the last list you saw while they're offline, for 30 days."))
        ])
    ]


def get_latest_number():
    return get_news()[0][0]


def is_enabled():
    return bool(config.sections["souldigger"].get("whats_new_enabled", True))


def get_unseen():
    """The entries you haven't seen yet, or [] (also on a new install, which has seen them all)."""

    seen = config.sections["souldigger"].get("whats_new_seen", 0)
    is_new_install = not config.sections["server"]["login"]

    if is_new_install:
        mark_seen()
        return []

    return [items for number, items in get_news() if number > seen]


def mark_seen():
    config.sections["souldigger"]["whats_new_seen"] = get_latest_number()


def show_if_updated(application):
    """At startup: the page, if there's something new and it isn't turned off."""

    unseen = get_unseen()

    if not unseen or not is_enabled():
        mark_seen()
        return

    WhatsNewDialog(application, [item for items in unseen for item in items]).present()
    mark_seen()
    config.write_configuration()  # Seen even if Digsikah doesn't close normally


class WhatsNewDialog(Dialog):

    def __init__(self, application, items=None):

        if items is None:
            items = [item for _number, entry_items in get_news() for item in entry_items]

        # The same rows as the other dialogs: an icon that says what it's about, its name and a sentence
        rows = DialogRows()

        for icon_name, title, text in items:
            text_label = Gtk.Label(label=text, xalign=0, wrap=True)
            add_css_class(text_label, "dim-label")
            rows.append(DialogRow(dialog_row_icon(icon_name), None, title, readable_text(text_label)))

        # In the band below, so it stays in sight however long the list is
        self.show_check = Gtk.CheckButton(label=_("Show after updating"), active=is_enabled(),
                                          valign=Gtk.Align.CENTER)
        self.show_check.connect("toggled", self.on_show_toggled)

        ok_button = Gtk.Button(label=_("Got it"))
        add_css_class(ok_button, "suggested-action")
        ok_button.connect("clicked", lambda *_args: self.close())

        content = sd_content_dialog_box(
            _("What's new in Digsikah"), rows.widget, (ok_button,), start_buttons=(self.show_check,))
        content.sd_body_scrolled.set_max_content_height(480)

        super().__init__(
            application=application,
            content_box=content,
            default_button=ok_button,
            title=_("What's new in Digsikah"),
            width=400,
            resizable=False
        )
        sd_content_dialog_finish(self)

    @staticmethod
    def on_show_toggled(check_button):
        config.sections["souldigger"]["whats_new_enabled"] = check_button.get_active()
