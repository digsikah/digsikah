# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Clean the tags of the songs chosen in Downloads or in Shared folders: the dialog that says what there is to delete,
before anything changes, and the notes that say how it went."""

from gi.repository import GLib
from gi.repository import Gtk

from pynicotine import sdembed
from pynicotine import sdtags
from pynicotine.core import core
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdlayout import full_text_when_cut
from pynicotine.gtkgui.widgets.dialogs import Dialog
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_box
from pynicotine.gtkgui.widgets.dialogs import sd_content_dialog_finish
from pynicotine.gtkgui.widgets.sddialogrows import DialogRows
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdnote import ACTION_TIME
from pynicotine.gtkgui.widgets.sdnote import CHECK_ICON
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import Note
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.utils import humanize

WARNING_ICON = "dialog-warning-symbolic"
DIALOG_WIDTH = 480
MAX_BODY_HEIGHT = 560    # with a long list open: the rest, scrolling
MAX_LINES = 200          # nobody reads more, and each is a widget
SLOW_READING_TIME = 600  # ms until it says that it's reading


def can_clean(file_paths):
    return core.tags is not None and any(map(sdembed.can_embed, file_paths))


def _get_kind_title(kind):

    return {
        sdtags.NAMES: _("Web addresses in titles"),
        sdtags.ADS: _("Comments with advertising"),
        sdtags.LINKS: _("Links to websites"),
        sdtags.ENCODED_BY: _("Who encoded it"),
        sdtags.BUYER: _("Who bought it"),
        sdtags.COMMENTS: _("Other comments")
    }[kind]


def _join_lines(text):
    return " ".join(text.split())


def _get_removed_markup(text, clean_text):
    """The name as it is, with what goes struck through."""

    start = 0

    while start < min(len(text), len(clean_text)) and text[start] == clean_text[start]:
        start += 1

    end = 0

    while end < len(clean_text) - start and text[-1 - end] == clean_text[-1 - end]:
        end += 1

    parts = (text[:start], text[start:len(text) - end], text[len(text) - end:])
    before, removed, after = (GLib.markup_escape_text(part) for part in parts)
    space = removed[:len(removed) - len(removed.lstrip())]
    return f'{before}{space}<span alpha="65%"><s>{removed.lstrip()}</s></span>{after}'


class KindRow:
    """One kind of junk: whether it goes, what it says and in how many songs, if it isn't in all of them."""

    def __init__(self, kind, songs, num_songs, callback):

        self.kind = kind
        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=8, margin_bottom=8)
        found = [junk for song in songs for junk in song.junk if junk.kind == kind]
        self.lines = self._get_lines(found)
        num_found = sum(any(junk.kind == kind for junk in song.junk) for song in songs)

        line = Gtk.Box(spacing=8)
        self.widget.append(line)
        self.check = Gtk.CheckButton(active=kind in sdtags.SURE_KINDS, valign=Gtk.Align.START)
        self.check.connect("toggled", callback)
        line.append(self.check)

        title = _get_kind_title(kind)
        text = self._get_text(found)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        texts.append(new_label(title))
        text_label = full_text_when_cut(new_label(text, css_classes=("sd-t2", "sd-small")))
        text_label.set_margin_top(4)
        texts.append(text_label)
        line.append(texts)
        set_name(self.check, f"{title}: {text}")

        # The words are part of the check box, as in any other
        click = Gtk.GestureClick()
        click.connect("released", lambda *_args: self.check.set_active(not self.check.get_active()))
        texts.add_controller(click)

        if num_found < num_songs:
            count_label = new_label(ngettext("%(num)s song", "%(num)s songs", num_found) % {"num": humanize(num_found)},
                                    css_classes=("sd-t2", "sd-small"), ellipsize=False)
            count_label.set_valign(Gtk.Align.CENTER)
            line.append(count_label)

        self.revealed_lines = None
        self.open_button = None

        if kind == sdtags.NAMES or len(self.lines) > 1:
            self.open_button = Gtk.Button(icon_name="sd-chevron-down-symbolic", valign=Gtk.Align.CENTER,
                                          tooltip_text=_("Show them all"))
            add_css_class(self.open_button, "flat")
            add_css_class(self.open_button, "sd-row-more")
            set_name(self.open_button, f"{title}: " + _("Show them all"))
            self.open_button.connect("clicked", self.on_open)
            line.append(self.open_button)

    @staticmethod
    def _get_lines(found):
        """What it says, as markup, once each."""

        lines = {}

        for junk in found:
            for index, text in enumerate(junk.texts):
                clean_text = junk.clean_texts[index] if junk.clean_texts else None

                if text.strip() and text != clean_text:
                    lines[GLib.markup_escape_text(_join_lines(text)) if clean_text is None
                          else _get_removed_markup(text, clean_text)] = None

        return list(lines)

    def _get_text(self, found):

        if self.kind == sdtags.NAMES:
            return _("Only the address goes, the title stays")

        text = _("“%s”") % _join_lines(sdtags.get_common(" ".join(junk.texts) for junk in found))

        if self.kind == sdtags.COMMENTS:
            return _("You may want to keep it: %s") % text  # a long one is cut, and this has to be seen

        return text

    def on_open(self, *_args):

        if self.revealed_lines is None:
            # Scrolls with the rest of the dialog
            self.revealed_lines = box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=24,
                                                margin_top=8, visible=False)

            for markup in self.lines[:MAX_LINES]:
                label = new_label(css_classes=("sd-small",))
                label.set_markup(markup)
                box.append(full_text_when_cut(label))

            if len(self.lines) > MAX_LINES:
                box.append(new_label(_("And %s more") % humanize(len(self.lines) - MAX_LINES),
                                     css_classes=("sd-t2", "sd-small")))

            self.widget.append(box)

        is_open = not self.revealed_lines.get_visible()
        self.revealed_lines.set_visible(is_open)
        text = _("Hide them") if is_open else _("Show them all")
        self.open_button.set_icon_name("sd-chevron-up-symbolic" if is_open else "sd-chevron-down-symbolic")
        self.open_button.set_tooltip_text(text)
        set_name(self.open_button, f"{_get_kind_title(self.kind)}: {text}")


class CleanTagsDialog(Dialog):

    def __init__(self, application, songs, callback):
        """songs: [SongTags]. callback({kind}), with what you chose."""

        self.callback = callback
        kinds = [kind for kind in sdtags.KINDS if any(junk.kind == kind for song in songs for junk in song.junk)]
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        subtitle = full_text_when_cut(new_label(self._get_subtitle(songs), css_classes=("sd-t2", "sd-small")))
        subtitle.set_margin_bottom(12)
        body.append(subtitle)

        rows = DialogRows()
        self.rows = [KindRow(kind, songs, len(songs), self.on_toggled) for kind in kinds]

        for row in self.rows:
            rows.append(row)

        body.append(rows.widget)
        foot = new_label(_("The sound, the cover and the other tags aren't touched."), css_classes=("sd-t2", "sd-small"),
                         wrap=True)
        foot.set_margin_top(12)
        body.append(foot)

        title = _("Clean the tags")
        self.clean_button = Gtk.Button(label=_("Clean"))
        add_css_class(self.clean_button, "suggested-action")
        self.clean_button.connect("clicked", self.on_clean)
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda *_args: self.close())
        self.on_toggled()

        content = sd_content_dialog_box(title, body, (self.clean_button, cancel_button))
        content.sd_body_scrolled.set_max_content_height(MAX_BODY_HEIGHT)
        super().__init__(application=application, content_box=content, default_button=self.clean_button,
                         title=title, width=DIALOG_WIDTH, resizable=False)
        sd_content_dialog_finish(self)

    @staticmethod
    def _get_subtitle(songs):
        """Whose album it is, if it's only one, and how many songs. Without the addresses that are about to go."""

        num_songs = ngettext("%(num)s song", "%(num)s songs", len(songs)) % {"num": humanize(len(songs))}

        if len(songs) == 1:
            return " · ".join(filter(None, (
                sdtags.strip_webs(songs[0].artist), sdtags.strip_webs(songs[0].title))))

        albums = {sdtags.strip_webs(song.album) for song in songs}
        artists = {sdtags.strip_webs(song.artist) for song in songs}
        return " · ".join(filter(None, (
            artists.pop() if len(artists) == 1 else "", albums.pop() if len(albums) == 1 else "", num_songs)))

    def on_toggled(self, *_args):
        self.clean_button.set_sensitive(any(row.check.get_active() for row in self.rows))

    def on_clean(self, *_args):

        kinds = {row.kind for row in self.rows if row.check.get_active()}
        self.close()
        self.callback(kinds)


def clean_tags(application, file_paths):
    """What there is to clean in these songs, and it's you who says what goes."""

    file_paths = [file_path for file_path in file_paths if sdembed.can_embed(file_path)]
    timer_id = GLib.timeout_add(SLOW_READING_TIME, lambda: show_note(_("Reading the tags…"), INFO_ICON) and False)

    def on_read(songs):

        source = GLib.MainContext.default().find_source_by_id(timer_id)

        if source is not None:
            source.destroy()

        if not songs:
            show_note(_("The tags can't be read"), WARNING_ICON)
            return

        if not any(song.junk for song in songs):
            show_note(_("These tags are clean already"))
            return

        CleanTagsDialog(application, songs, lambda kinds: _clean(songs, kinds)).present()

    core.tags.read(file_paths, on_read)


def _clean(songs, kinds):

    file_paths = [song.path for song in songs if any(junk.kind in kinds for junk in song.junk)]
    core.tags.clean(file_paths, kinds, lambda batch: _say_cleaned(batch, file_paths))


def _get_song_problem(batch):
    """(icon, text) when it was only one song and it isn't done."""

    if batch.count(sdembed.BUSY):
        return INFO_ICON, _("This song is in use. It'll be done when it's free")

    return WARNING_ICON, _("This song can't be changed")


def _say_cleaned(batch, file_paths):

    num_total = len(batch.results)
    num_done = batch.count(sdembed.DONE) + batch.count(sdtags.NOTHING)
    numbers = {"num": humanize(num_done), "total": humanize(num_total)}
    icon_name = CHECK_ICON

    if num_total == 1 and not num_done:
        icon_name, text = _get_song_problem(batch)
    elif num_done == num_total:
        text = ngettext("Tags cleaned in %(num)s song", "Tags cleaned in %(num)s songs", num_done) % numbers
    elif batch.count(sdembed.BUSY):
        icon_name = INFO_ICON
        text = _("Tags cleaned in %(num)s of %(total)s songs. Those in use will be when they're free") % numbers
    else:
        icon_name = WARNING_ICON
        text = _("Tags cleaned in %(num)s of %(total)s songs. The others can't be changed") % numbers

    if Note.current is None:
        return

    if num_done or batch.count(sdembed.BUSY):
        Note.current.show(text, icon_name, show_time=ACTION_TIME, button_label=_("Undo"),
                          callback=lambda: restore_tags(file_paths))
    else:
        show_note(text, icon_name)


def restore_tags(file_paths):

    def on_restored(batch):

        num_total = len(batch.results)
        num_done = batch.count(sdembed.DONE) + batch.count(sdtags.NOTHING)
        numbers = {"num": humanize(num_done), "total": humanize(num_total)}

        if num_total == 1 and not num_done:
            icon_name, text = _get_song_problem(batch)
            show_note(text, icon_name)
        elif num_done == num_total:
            show_note(_("The tags are as they were"))
        elif batch.count(sdembed.BUSY):
            show_note(_("Tags put back in %(num)s of %(total)s songs. Those in use will be when they're free")
                      % numbers, INFO_ICON)
        else:
            show_note(_("Tags put back in %(num)s of %(total)s songs. The others can't be changed") % numbers,
                      WARNING_ICON)

    core.tags.restore(file_paths, on_restored)
