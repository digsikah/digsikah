# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Opens files that are on your computer. The same everywhere you see them: Downloads, Uploads and Shared folders."""

import os

from pynicotine import sdaudio
from pynicotine import sdsafety
from pynicotine.config import config
from pynicotine.gtkgui.widgets.sdnote import INFO_ICON
from pynicotine.gtkgui.widgets.sdnote import open_file
from pynicotine.gtkgui.widgets.sdnote import open_folder
from pynicotine.gtkgui.widgets.sdnote import show_note
from pynicotine.gtkgui.widgets.theme import SOULDIGGER_THEME_ENABLED
from pynicotine.utils import encode_path


def open_files(window, file_paths, can_play=True, queue=(), goes_on=True, step=0):
    """One song goes to the player you chose; the rest, to the program Windows uses for them. queue,
    goes_on and step: as in the small player, play_file()."""

    if can_play and len(file_paths) == 1 and _open_in_player(window, file_paths[0], queue, goes_on, step):
        return

    programs = []

    for file_path in file_paths:
        if sdsafety.is_program(file_path):
            # A program from Soulseek is never run from here
            programs.append(file_path)
            continue

        open_file(file_path)

    if programs:
        _refuse_programs(window, programs)


def pause_playing(window, file_paths):
    """A double click or Enter on the song that is in the player pauses it, or goes on with it, in every list. Its menu
    starts it again. False if it's another one."""

    player = getattr(window, "sd_player", None)

    if player is None or player.file_path is None or list(file_paths) != [player.file_path]:
        return False

    player.toggle()
    return True


def show_in_shares(window, path):
    """A file or a folder of yours, chosen in Shared folders. If it's gone, says so, in the folder where it was if that
    one is still there."""

    if not os.path.isdir(encode_path(os.path.dirname(path))):
        show_note(_("Folder not found: moved, renamed or deleted"), INFO_ICON)
        return

    window.sd_users.own_profile.show_shares(path)

    if not os.path.exists(encode_path(path)):
        show_note(_("File not found: moved, renamed or deleted"), INFO_ICON)


def get_own_album(window, file_paths):
    """The first album of "Your collection" that has one of these files. None if there isn't any."""

    collection_page = window.sd_users.own_profile.collection_page

    if not file_paths or not collection_page.load_items():
        return None

    return next(filter(None, map(collection_page.get_album_with, map(os.path.normpath, file_paths))), None)


def show_own_album(window, album):
    """Its page in "Your collection", that Back leaves for where you were."""
    window.sd_users.show_from_player(lambda page, _is_here: page.show_album(album))


def _open_in_player(window, file_path, queue=(), goes_on=True, step=0):
    """A song asks the first time where to open it, like Windows' How do you want to open this file?, even if the small
    player is off; with Remember it doesn't ask again (Settings › Player). True if the player took it or the
    question is on the screen."""

    if not SOULDIGGER_THEME_ENABLED or getattr(window, "sd_player", None) is None:
        return False

    if not sdaudio.is_available() or not sdaudio.is_audio_file(file_path):
        return False

    if not os.path.isfile(file_path) and not (step and any(os.path.isfile(path) for path in queue)):
        # A whole album is played even if its first song is gone
        return False

    from pynicotine.gtkgui import sdplayer  # pylint: disable=import-outside-toplevel

    mode = config.sections["souldigger"]["player_open"]

    if mode == "system":
        return False

    def play_in_small_player():

        if not config.sections["souldigger"]["player_enabled"]:
            config.sections["souldigger"]["player_enabled"] = True
            config.write_configuration()
            window.sd_player.update_enabled()

        window.sd_player.play_file(file_path, queue, goes_on, step)

    if mode == "player":
        if not sdplayer.is_enabled():
            # You remembered the small player, then turned it off in Settings: Windows opens it
            return False

        play_in_small_player()
        return True

    def on_response(dialog, response_id, _data):

        if dialog.get_option_value():
            config.sections["souldigger"]["player_open"] = response_id
            config.write_configuration()

        if response_id == "player":
            play_in_small_player()
        else:
            open_file(file_path)

    from pynicotine.gtkgui.widgets.dialogs import OptionDialog  # pylint: disable=import-outside-toplevel

    OptionDialog(
        application=window.application,
        title=_("How do you want to open this song?"),
        message=_("In the small player of Digsikah or in the program Windows uses for music. You can change "
                  "it later in Settings › Player."),
        option_label=_("Remember my choice"),
        buttons=[
            ("player", _("Small player")),  # The first one is the main answer
            ("system", _("Windows program"))
        ],
        callback=on_response
    ).present()
    return True


def _refuse_programs(window, file_paths):
    """"song.mp3.exe" is a program, not a song: say so, and offer its folder, where Windows warns before it runs it
    (the download carries the mark of the web)."""

    from pynicotine.gtkgui.widgets.dialogs import MessageDialog  # pylint: disable=import-outside-toplevel

    basename = os.path.basename(file_paths[0])

    def on_response(_dialog, response_id, _data):
        if response_id == "folder":
            open_folder(os.path.dirname(file_paths[0]))

    MessageDialog(
        application=window.application,
        title=_("Digsikah doesn't open programs"),
        message=_("“%(file)s” is a program (.%(extension)s), not music. Programs shared on Soulseek can "
                  "carry viruses, so Digsikah doesn't run them. If you trust it, open it from its "
                  "folder.") % {"file": basename, "extension": sdsafety.get_extension(basename)},
        buttons=[("cancel", _("Close")), ("folder", _("Open folder"))],
        callback=on_response
    ).present()
