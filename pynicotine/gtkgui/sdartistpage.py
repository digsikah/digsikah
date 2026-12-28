# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The page of an artist of "Your collection": who it is and the albums you don't have at the left, and at the right
what you have by them, also the songs inside of compilations and of albums of others."""

import threading

from collections import Counter

from gi.repository import Gdk
from gi.repository import GdkPixbuf
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from pynicotine.gtkgui.sdartistcell import ArtistCircle
from pynicotine.gtkgui.sdartistphotos import PhotoFinder
from pynicotine.gtkgui.sdcommon import call_from_thread
from pynicotine.gtkgui.sdcommon import new_label
from pynicotine.gtkgui.sdmorealbums import MoreAlbums
from pynicotine.gtkgui.sdmorealbums import create_two_lines
from pynicotine.gtkgui.sdplayer import FailedMark
from pynicotine.gtkgui.sdplayer import format_time
from pynicotine.gtkgui.sdstatspage import Cover
from pynicotine.gtkgui.sdstatspage import set_css_class
from pynicotine.gtkgui.widgets import sdhere
from pynicotine.gtkgui.widgets.popupmenu import add_context_click
from pynicotine.gtkgui.widgets.popupmenu import popup_menu_at
from pynicotine.gtkgui.widgets.sdclamp import AdaptiveWidth
from pynicotine.gtkgui.widgets.sdclamp import Clamp
from pynicotine.gtkgui.widgets.sdclamp import FixedColumn
from pynicotine.gtkgui.widgets.sdkeyboard import set_name
from pynicotine.gtkgui.widgets.sdplayingbars import PlayingBars
from pynicotine.gtkgui.widgets.sdspinner import Spinner
from pynicotine.gtkgui.widgets.sdrelease import release_children
from pynicotine.gtkgui.widgets.theme import add_css_class
from pynicotine.gtkgui.widgets.theme import get_ui_scale
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdcollectionitems import find_artist_music
from pynicotine.sdfind import fold
from pynicotine.utils import humanize

LEFT_WIDTH = 290  # as the card of an album: its cover, 16 px at each side and its border
MARGIN = 16
GAP = 12
MAX_COLUMNS = 4
MIN_COLUMNS = 2
MIN_COVER_SIZE = 140
SONG_HEIGHT = 52
SONG_COVER_SIZE = 32
PICTURE_SIZE = 192
NARROW_PICTURE_SIZE = 128  # beside the texts
INITIAL_SIZE = 96
MAX_SONGS = 50  # the rest, with a click


class ArtistPage:

    def __init__(self, collection_page):

        self.collection_page = collection_page
        self.own_profile = collection_page.own_profile
        self.artist = None
        self.albums = []
        self.songs = []              # [ArtistSong]
        self.is_showing_all = False
        self.album_cells = []
        self.song_rows = {}
        self.picture_button = self.add_button = self.play_icon = self.play_label = None
        self.has_picture = False
        self.is_listening = False
        self.is_stacked = False
        self.width = self.own_profile.CONTENT_WIDTH
        self._read_songs = {}        # path: AlbumSong
        self._shown = None
        self._is_starting = False    # reading the order of the songs, to play them

        self.box = Gtk.Box(spacing=GAP, valign=Gtk.Align.START, hexpand=True)
        adaptive = AdaptiveWidth(self.box, 480, self.on_width)
        self.widget = Gtk.ScrolledWindow(child=Clamp(adaptive, self.own_profile.CONTENT_WIDTH),
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.photo_finder = PhotoFinder(collection_page, lambda: self.artist, self.on_picture_changed)
        self.create_actions(self.widget)
        self.more_albums = MoreAlbums(self.own_profile, self.widget, self._get_own_albums)

    def on_width(self, width):

        num_columns = self._get_num_columns()
        self.width = width / get_ui_scale()
        is_stacked = self.width < self.own_profile.STACKED_WIDTH

        if is_stacked != self.is_stacked or num_columns != self._get_num_columns():
            self.is_stacked = is_stacked

            if self.own_profile.page_id == "artist" and self.artist is not None:
                self._fill()

        for cell in self.album_cells:
            cell.width = self._get_cover_size()
            cell.cell.cover.set_size(cell.width)
            self._show_album(cell, cell.item)

        return GLib.SOURCE_REMOVE

    def refresh(self):

        self._listen()
        page = self.collection_page
        page.load_items()

        if page.artist != self.artist:
            self.artist = page.artist
            self.is_showing_all = False
            self._read_songs.clear()
            self.widget.get_vadjustment().set_value(0)

        shown = (self.artist, id(page.items["albums"]), self.is_stacked)

        if shown != self._shown:
            # Back from an album, it's as you left it
            self._shown = shown
            self.albums, self.songs = find_artist_music(
                self.artist, page.items["albums"], page.items["songs"], page.song_artists)
            self._fill()

        self.more_albums.show_artist(self.artist)

    def find_cover(self, album):
        return next((cell.cell.cover for cell in self.album_cells if cell.item is album), None)

    def _get_own_albums(self, _artist):
        return [(album.title, album.file_paths) for album in self.albums]

    def _get_shown_songs(self):
        return self.songs if self.is_showing_all else self.songs[:MAX_SONGS]

    # What it shows #

    def _fill(self):

        release_children(self.box)
        self.album_cells = []
        self.song_rows = {}
        self.box.set_orientation(Gtk.Orientation.VERTICAL if self.is_stacked else Gtk.Orientation.HORIZONTAL)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, valign=Gtk.Align.START)
        left.append(self._build_card())
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, hexpand=True, valign=Gtk.Align.START)

        if self.albums:
            right.append(self._build_albums())

        if self.songs:
            right.append(self._build_songs())

        if self.is_stacked:
            self.box.append(left)
        else:
            left.set_size_request(LEFT_WIDTH, -1)
            self.box.append(FixedColumn(left))

        self.box.append(right)

        if (parent := self.more_albums.widget.get_parent()) is not None:
            parent.remove(self.more_albums.widget)

        # It comes a while later: at the end, where it moves nothing
        (self.box if self.is_stacked else left).append(self.more_albums.widget)
        self._update_playing()

    def _get_facts(self):

        # The years and the genre are those of the albums; without any, those of the songs
        items = self.albums or [song.item for song in self.songs]
        counts = []

        if self.albums:
            counts.append(ngettext("%(num)s album", "%(num)s albums", len(self.albums)) % {
                "num": humanize(len(self.albums))})

        if self.songs:
            text = (ngettext("%(num)s more song", "%(num)s more songs", len(self.songs)) if self.albums
                    else ngettext("%(num)s song", "%(num)s songs", len(self.songs)))
            counts.append(text % {"num": humanize(len(self.songs))})

        years = [item.year for item in items if item.year]
        genres = Counter(item.genre for item in items if item.genre).most_common(1)
        details = []

        if years:
            first, last = min(years), max(years)
            details.append(str(first) if first == last else f"{first}–{last}")

        if genres:
            details.append(genres[0][0])

        return [line for line in (" · ".join(counts), " · ".join(details)) if line]

    def _build_card(self):

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        add_css_class(card, "sd-card")
        add_css_class(card, "sd-dash-box")
        # In a narrow window, the texts beside the picture: under it, half of the card would be empty
        align = Gtk.Align.START if self.is_stacked else Gtk.Align.CENTER
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if self.is_stacked else Gtk.Orientation.VERTICAL,
                          spacing=MARGIN, margin_start=MARGIN, margin_end=MARGIN, margin_top=MARGIN,
                          margin_bottom=MARGIN)
        card.append(content)

        picture_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        self.picture_button = Gtk.Button(halign=Gtk.Align.CENTER)
        add_css_class(self.picture_button, "flat")
        add_css_class(self.picture_button, "sd-artist-picture")
        self.picture_button.connect("clicked", self.on_picture_clicked)
        picture_box.append(self.picture_button)
        self.add_button = Gtk.Button(label=_("Add a picture"), halign=Gtk.Align.CENTER)
        add_css_class(self.add_button, "flat")
        add_css_class(self.add_button, "sd-link")
        self.add_button.connect("clicked", self.on_picture_clicked)
        picture_box.append(self.add_button)
        self.update_picture()
        content.append(picture_box)

        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        content.append(texts)
        justify, xalign = (Gtk.Justification.LEFT, 0) if self.is_stacked else (Gtk.Justification.CENTER, 0.5)
        lines = [new_label(self.artist, css_classes=("sd-subtitle",), wrap=True, xalign=xalign)]
        lines += [new_label(line, css_classes=("sd-t2", "sd-small"), wrap=True, xalign=xalign)
                  for line in self._get_facts()]

        for index, label in enumerate(lines):
            label.set_justify(justify)
            label.set_margin_top(4 if index else 0)
            texts.append(label)

        play_content = Gtk.Box(spacing=8)
        self.play_icon = Gtk.Image(icon_name="sd-play-filled-symbolic")
        self.play_label = Gtk.Label(label=_("Play"))
        play_content.append(self.play_icon)
        play_content.append(self.play_label)
        play_button = Gtk.Button(child=play_content, halign=align, margin_top=16,
                                 sensitive=bool(self.albums or self.songs))
        add_css_class(play_button, "suggested-action")
        play_button.connect("clicked", self.on_play_clicked)
        texts.append(play_button)
        return card

    def update_picture(self):
        """The one you chose, or the initial of their name on its colour, as the people with no photo: a cover isn't the
        artist."""

        from pynicotine.gtkgui.sdpicturedialog import PictureFrame  # pylint: disable=import-outside-toplevel

        if self.picture_button is None:
            return

        shown_size = NARROW_PICTURE_SIZE if self.is_stacked else PICTURE_SIZE

        if self.photo_finder.is_searching(self.artist):
            spinner = Spinner(size=24, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True, vexpand=True)
            spinner.start()
            # As large as what it takes the place of, so that nothing moves
            size = shown_size if self.has_picture else INITIAL_SIZE
            spinner_box = Gtk.Box(width_request=size, height_request=size)
            spinner_box.append(spinner)
            self.picture_button.set_child(spinner_box)
            self._set_picture_text(_("Searching for pictures…"))
            return

        store = ArtistPicture(self.artist)
        picture_path = store.get_source_path()
        pixbuf = None

        if picture_path is not None:
            size = round(shown_size * get_ui_scale()) * self.box.get_scale_factor()

            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(picture_path, size, size, True)
            except GLib.Error:
                # Damaged: another one can be chosen
                pass

        self.has_picture = pixbuf is not None
        self.add_button.set_visible(not self.has_picture)

        if self.has_picture:
            picture = Gtk.Picture(paintable=Gdk.Texture.new_for_pixbuf(pixbuf), can_shrink=True,
                                  content_fit=Gtk.ContentFit.COVER)
            self.picture_button.set_child(PictureFrame(picture, size=shown_size))
            self._set_picture_text(_("Change the picture…"), store.get_credit())
        else:
            circle = ArtistCircle(INITIAL_SIZE)
            circle.set_initial(self.artist)
            self.picture_button.set_child(circle)
            self._set_picture_text(_("Add a picture"))

    def point_at_picture(self):
        """You asked for the artist that you are looking at."""

        self.widget.get_child().scroll_to(self.picture_button, None)
        sdhere.beat(self.picture_button)

    def _set_picture_text(self, text, credit=""):
        self.picture_button.set_tooltip_text("\n".join(filter(None, (text, credit))))
        set_name(self.picture_button, text)

    def on_picture_changed(self):
        """Also in the list, and in the albums of the artist."""

        if self.photo_finder.is_searching(self.artist):
            self.update_picture()
        else:
            self.collection_page.on_picture_changed()

    def create_actions(self, widget):
        """Of the pictures, for this page and for the menus of the list."""

        group = Gio.SimpleActionGroup()

        for name, callback in (("search", self.on_search_picture), ("choose", self.on_choose_picture),
                               ("edit", self.on_edit_picture)):
            action = Gio.SimpleAction(name=name, parameter_type=GLib.VariantType("s"))
            action.connect("activate", callback)
            group.add_action(action)

        widget.insert_action_group("sdartist", group)

    def append_picture_items(self, menu, artist):

        items = [(_("Choose a file…"), "sdartist.choose")]

        if self.photo_finder.is_available():
            items.insert(0, (_("Search for a picture…"), "sdartist.search"))

        if ArtistPicture(artist).get_source_path() is not None:
            items.insert(0, (_("Edit the picture…"), "sdartist.edit"))

        for text, action in items:
            self.own_profile.append_menu_item(menu, text, artist, action)

    def on_picture_clicked(self, *_args):

        if self.photo_finder.is_searching(self.artist):
            return

        menu = Gio.Menu()
        self.append_picture_items(menu, self.artist)
        popup_menu_at(self.picture_button, menu)

    def on_search_picture(self, _action, parameter):
        """From the list, in their page: it says how the search goes."""

        if self.own_profile.page_id != "artist":
            self.collection_page.show_artist(parameter.get_string())

        self.photo_finder.search(
            self.artist, [album.title for album in self.albums],
            [song.item.title for song in self.songs if song.item.is_song])

    def on_choose_picture(self, _action, parameter):

        from pynicotine.gtkgui.sdpicturedialog import choose_picture  # pylint: disable=import-outside-toplevel

        choose_picture(self.own_profile.users_view.window.application, self.on_picture_changed,
                       ArtistPicture(parameter.get_string()))

    def on_edit_picture(self, _action, parameter):

        from pynicotine.gtkgui.sdpicturedialog import edit_picture  # pylint: disable=import-outside-toplevel

        edit_picture(self.own_profile.users_view.window.application, self.on_picture_changed,
                     ArtistPicture(parameter.get_string()))

    def _get_num_columns(self):

        num_columns = int((self._get_music_width() + GAP) // (MIN_COVER_SIZE + GAP))
        return min(MAX_COLUMNS, max(MIN_COLUMNS, num_columns))

    def _get_music_width(self):
        """Inside of the box of the albums."""
        return self.width - (0 if self.is_stacked else LEFT_WIDTH + GAP) - 2 * MARGIN

    def _get_cover_size(self):

        num_columns = self._get_num_columns()
        return (self._get_music_width() - (num_columns - 1) * GAP) / num_columns

    def _build_albums(self):

        from pynicotine.gtkgui.sdcollectionpage import CollectionCell  # pylint: disable=import-outside-toplevel

        box = self.own_profile.create_dash_box(_("Albums"))
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=GAP, row_spacing=MARGIN, margin_start=MARGIN,
                        margin_end=MARGIN, margin_top=MARGIN, margin_bottom=MARGIN)
        num_columns = self._get_num_columns()

        for index in range(max(num_columns, len(self.albums))):
            row, column = divmod(index, num_columns)

            if index >= len(self.albums):
                grid.attach(Gtk.Box(hexpand=True), column, row, 1, 1)
                continue

            size = self._get_cover_size()
            cell = CollectionCell(size, self.collection_page, width=size)
            self._show_album(cell, self.albums[index])
            self.album_cells.append(cell)
            grid.attach(cell, column, row, 1, 1)

        box.append(grid)
        return box

    def _show_album(self, cell, album):
        """The artist only when there are others too."""

        cell.show_item(album, str(album.year or ""))

        if album.sort_name == fold(self.artist)[0]:
            num_songs = ngettext("%(num)s song", "%(num)s songs", len(album.file_paths)) % {
                "num": humanize(len(album.file_paths))}
            _title_label, label, last_label = cell.cell.labels
            label.set_label(" · ".join(part for part in (str(album.year or ""), num_songs) if part))
            label.set_tooltip_text(None)
            last_label.set_label("")

    def _build_songs(self):

        box = self.own_profile.create_dash_box(_("Other songs") if self.albums else _("Songs"))
        song_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=False)

        for css_class in ("sd-rows", "sd-album-songs", "sd-artist-songs"):
            add_css_class(song_list, css_class)

        set_name(song_list, _("Songs"))
        song_list.connect("row-activated", lambda _song_list, row: self.play_songs(row.sd_file_path, can_pause=True))
        box.append(song_list)

        if not self.is_showing_all and len(self.songs) > MAX_SONGS:
            show_button = Gtk.Button(
                label=_("Show all %s") % humanize(len(self.songs)), halign=Gtk.Align.START, margin_start=MARGIN,
                margin_top=8, margin_bottom=MARGIN)
            show_button.connect("clicked", self.on_show_all)
            box.append(show_button)

        self._read_and_fill(song_list)
        return box

    def on_show_all(self, *_args):
        self.is_showing_all = True
        self._fill()

    def _read_and_fill(self, song_list):
        """The titles and how long they are come from the files, in a thread: the disk may be slow."""

        from pynicotine.gtkgui.sdcollectionpage import read_song  # pylint: disable=import-outside-toplevel

        songs = self._get_shown_songs()
        file_paths = [song.file_path for song in songs if song.file_path not in self._read_songs]
        artist = self.artist

        if not file_paths:
            self._fill_songs(song_list, songs)
            return

        # Their room, so that nothing moves when they come
        song_list.set_size_request(-1, len(songs) * SONG_HEIGHT)

        def on_read(found):

            if artist != self.artist:
                return

            self._read_songs.update(found)

            if song_list.get_root() is not None or song_list.get_parent() is not None:
                song_list.set_size_request(-1, -1)
                self._fill_songs(song_list, songs)
                self._update_playing()

        threading.Thread(
            target=lambda: call_from_thread(on_read, {file_path: read_song(file_path) for file_path in file_paths}),
            name="DigsikahArtistSongs", daemon=True).start()

    def _fill_songs(self, song_list, songs):

        duration_sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)

        for song in songs:
            song_list.append(self._build_song(song, self._read_songs[song.file_path], duration_sizes))

    def _build_song(self, song, read_song, duration_sizes):

        item = song.item
        title = item.title if item.is_song else read_song.title
        content = Gtk.Box(spacing=GAP)
        cover = Cover(SONG_COVER_SIZE)
        cover.set_valign(Gtk.Align.CENTER)
        cover.set_icon_name("sd-music-note-symbolic" if item.is_song else "sd-fl-album-symbolic")
        cover.show_album(item.key, item, self.collection_page.covers)
        content.append(cover)

        # Where it is; of a loose one, who else made it
        place = item.title if not item.is_song else song.artist if item.sort_name != fold(self.artist)[0] else ""
        content.append(create_two_lines(title, " · ".join(part for part in (place, str(item.year or "")) if part)))
        bars = PlayingBars(valign=Gtk.Align.CENTER, visible=False)
        add_css_class(bars, "sd-playing-bars")
        content.append(bars)
        failed_mark = FailedMark()
        content.append(failed_mark)
        duration_label = new_label(format_time(read_song.duration) if read_song.duration else "",
                                   css_classes=("sd-t2", "sd-small"), xalign=1, ellipsize=False)
        duration_sizes.add_widget(duration_label)
        content.append(duration_label)

        row = Gtk.ListBoxRow(child=content)
        row.sd_bars = bars
        row.sd_failed_mark = failed_mark
        row.sd_name = title
        row.sd_file_path = song.file_path
        set_name(row, title)
        add_context_click(row, lambda pos_x, pos_y: self._popup_song_menu(row, song, pos_x, pos_y))
        self.song_rows[song.file_path] = row
        return row

    def _popup_song_menu(self, row, song, pos_x, pos_y):

        row.get_parent().select_row(row)
        menu = Gio.Menu()
        self.own_profile.append_menu_item(menu, _("Play"), song.file_path, "sdcollection.play")
        self.own_profile.append_menu_item(menu, _("Show in Shared folders"), song.file_path, "sdcollection.show")
        popup_menu_at(row, menu, pos_x, pos_y)
        return True

    # Playing #

    def play_songs(self, file_path, can_pause=False):
        """From this song to the end of the list, as in an album."""
        self.collection_page.play_album([song.file_path for song in self.songs], file_path, can_pause)

    def _is_own_song(self, file_path):
        return any(file_path in album.file_paths for album in self.albums) or any(
            song.file_path == file_path for song in self.songs)

    def on_play_clicked(self, *_args):
        """All there is by the artist, as it's on the page, or a pause in the song by them that is in the player."""

        file_path = self.collection_page.get_playing()[0]

        if file_path is not None and self._is_own_song(file_path):
            self.collection_page.get_player().toggle()
            return

        if self._is_starting:
            return

        self._play(self.albums, self.songs)

    def play_artist(self, artist):
        """From the list: all there is by them, as in their page."""

        page = self.collection_page

        if not self._is_starting:
            self._play(*find_artist_music(artist, page.items["albums"], page.items["songs"], page.song_artists))

    def _play(self, albums, songs):

        from pynicotine.gtkgui.sdcollectionpage import get_album_songs  # pylint: disable=import-outside-toplevel

        self._is_starting = True
        last_paths = [song.file_path for song in songs]

        def read():
            file_paths = [song.file_path for album in albums for song in get_album_songs(album)]
            call_from_thread(on_read, file_paths + last_paths)

        def on_read(file_paths):
            self._is_starting = False
            self.collection_page.play_album(file_paths, can_pause=False)

        threading.Thread(target=read, name="DigsikahArtistOrder", daemon=True).start()

    def _listen(self):
        """To mark the song that is playing."""

        player = self.collection_page.get_player()

        if player is not None and not self.is_listening:
            self.is_listening = True
            player.file_callbacks.append(self._update_playing)

    def _update_playing(self):

        if self.play_label is None:
            return

        playing_path, is_playing = self.collection_page.get_playing()

        for file_path, row in self.song_rows.items():
            is_open = file_path == playing_path
            row.sd_bars.set_visible(is_open)
            row.sd_bars.set_playing(is_open and is_playing)
            set_css_class(row, "sd-playing", is_open)
            reason = row.sd_failed_mark.update(self.collection_page.get_player(), file_path)
            set_name(row, ", ".join(filter(None, (row.sd_name, reason))))

        for cell in self.album_cells:
            cell.update_playing()

        is_playing = is_playing and self._is_own_song(playing_path)
        self.play_label.set_label(_("Pause") if is_playing else _("Play"))
        self.play_icon.set_from_icon_name("sd-pause-filled-symbolic" if is_playing else "sd-play-filled-symbolic")
