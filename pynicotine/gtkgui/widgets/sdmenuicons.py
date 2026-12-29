# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Icons in the right-click menus, only on the common commands.

As the Windows guide says (learn.microsoft.com › Menus › Icons): an icon only where it is standard or says what
the command does, never a made-up one. A command keeps the same icon as its button elsewhere in the program, and
one icon means one thing. The others go without an icon, with their text in the same column as the rest
(theme.decorate_menu_icons, the CSS in "5. MENÚS").

GTK 4 doesn't draw the icon of a menu item that has text (GtkModelButton), so the icon is kept as the item's
"icon" attribute and drawn by CSS."""

# Items whose label changes with the selection: by their id in PopupMenu
MENU_ICONS_BY_ID = {
    "open_file": "sd-open-external-symbolic",
    "download_files": "sd-arrow-download-symbolic",
    "download_folder": "sd-folder-arrow-down-symbolic",
    "download_folders": "sd-folder-arrow-down-symbolic",
    "upload_files": "sd-arrow-upload-symbolic",
    "upload_folder": "sd-folder-arrow-up-symbolic"
}

# The menu of a text field, which GTK makes: by the action of each item, since GTK translates its texts by itself
FIELD_MENU_ICONS = {
    "clipboard.cut": "sd-fl-cut-symbolic",
    "clipboard.copy": "sd-fl-document-copy-symbolic",
    "clipboard.paste": "sd-fl-clipboard-paste-symbolic",
    "selection.delete": "sd-remove-symbolic",
    "text.undo": "sd-fl-arrow-undo-symbolic",
    "text.redo": "sd-fl-arrow-redo-symbolic",
    "misc.insert-emoji": "sd-emoji-symbolic"
}

# The other items: by the English text, as written in the code (with its _ for the access key)
MENU_ICONS = {
    # Open
    "_Open File": "sd-open-external-symbolic",
    "_Open Files": "sd-open-external-symbolic",
    "Play": "sd-resume-symbolic",  # ▷, as in the player
    "Play next": "sd-play-next-symbolic",  # ▷ before the list; the + comes after it
    "Add to queue": "sd-queue-add-symbolic",
    "Shuffle": "sd-shuffle-symbolic",
    "Add to a list": "sd-fl-text-bullet-list-symbolic",
    "Add to favorites": "sd-heart-symbolic",
    "Remove from favorites": "sd-heart-filled-symbolic",
    "New list…": "sd-add-symbolic",
    "Save as M3U…": "sd-fl-save-symbolic",
    "Delete the list": "sd-remove-symbolic",
    "Move": "sd-fl-arrow-sort-symbolic",
    "View spectrogram": "sd-fl-sound-wave-circle-symbolic",
    "Check the FLACs": "sd-fl-checkmark-circle-symbolic",
    "Check the FLACs again": "sd-fl-checkmark-circle-symbolic",
    "Stop checking": "sd-dismiss-symbolic",
    "Clean the tags…": "sd-fl-tag-symbolic",
    "Put the tags back": "sd-fl-arrow-undo-symbolic",
    "Open folder": "sd-folder-open-symbolic",
    "Open in File _Manager": "sd-folder-open-symbolic",
    "Open in File Manager": "sd-folder-open-symbolic",
    "Open your copy": "sd-shared-folder-symbolic",  # as the section where it takes you
    "Stop sharing this folder…": "sd-fl-folder-prohibited-symbolic",  # no trash can: nothing is deleted

    # A group of a list
    "Expand": "sd-chevron-down-symbolic",
    "Collapse": "sd-chevron-up-symbolic",
    "Collapse All": "sd-collapse-all-symbolic",  # as the button of Search and Transfers

    # A card of Statistics, and the page
    "Customize": "sd-fl-options-symbolic",
    "Export as CSV…": "sd-fl-save-symbolic",
    "Hide this card": "sd-eye-off-symbolic",

    # An album of someone, as its buttons
    "Download record": "sd-arrow-download-symbolic",
    "Download what's missing": "sd-arrow-download-symbolic",
    "Download the folder": "sd-arrow-download-symbolic",
    "Request access": "sd-lock-symbolic",

    # Transfers
    "Pause": "sd-pause-symbolic",
    "Add them paused": "sd-pause-symbolic",
    "Abort": "sd-dismiss-symbolic",
    "Try again": "sd-retry-symbolic",
    "Retry": "sd-retry-symbolic",
    "Search _Again": "sd-search-symbolic",
    "Find another source": "sd-search-symbolic",
    "Why isn't it downloading?": "sd-fl-book-question-mark-symbolic",  # An explanation, like Help
    "Show in their folders": "sd-fl-folder-arrow-right-symbolic",  # as in Properties
    "Show it in its folder": "sd-fl-folder-arrow-right-symbolic",
    "Show in Shared folders": "sd-shared-folder-symbolic",  # as the section where it takes you
    "Embed the cover…": "sd-fl-image-multiple-symbolic",

    # Remove
    "Remove from list": "sd-remove-symbolic",
    "Remove": "sd-remove-symbolic",
    "Delete Chat Log…": "sd-remove-symbolic",
    "Delete Room Log…": "sd-remove-symbolic",
    "Delete Private Room…": "sd-remove-symbolic",

    # Copy
    "Copy Link": "sd-link-symbolic",  # The link under the pointer, in the chat
    "Copy slsk:// link": "sd-link-symbolic",
    "Copy": "sd-fl-document-copy-symbolic",
    "_Copy": "sd-fl-document-copy-symbolic",
    "Copy username": "sd-fl-document-copy-symbolic",
    "Copy Search Term": "sd-fl-document-copy-symbolic",
    "Copy File Path": "sd-fl-document-copy-symbolic",
    "Copy _File Path": "sd-fl-document-copy-symbolic",
    "Copy _Folder Path": "sd-fl-document-copy-symbolic",
    "_Copy Picture": "sd-fl-document-copy-symbolic",

    # A person (the same menu everywhere)
    "Profile and folders": "sd-person-symbolic",
    "Message": "sd-chat-symbolic",
    "_Send Message": "sd-chat-symbolic",
    "Profile": "sd-person-symbolic",
    "Go to album": "sd-fl-album-symbolic",
    "Go to artist": "sd-person-symbolic",
    "View User _Profile": "sd-person-symbolic",
    "Follow": "sd-person-add-symbolic",
    "Stop following": "sd-person-remove-symbolic",
    "Ban…": "sd-prohibited-symbolic",
    "Send them a _folder…": "sd-attach-symbolic",
    "Send them a folder…": "sd-attach-symbolic",
    "_Gift privilege days…": "sd-fl-gift-symbolic",
    "Gift privileges…": "sd-fl-gift-symbolic",
    "Access to locked files…": "sd-key-symbolic",
    "Who has access…": "sd-key-symbolic",

    # ··· of Users
    "Banned users…": "sd-prohibited-symbolic",
    "Open a saved list…": "sd-document-symbolic",  # a file you choose
    "Forget recent names": "sd-fl-history-dismiss-symbolic",  # as "Clear the search history" in Settings

    # The three levels of the lock, as in its button
    "Open to everyone": "sd-lock-open-symbolic",
    "On request": "sd-lock-symbolic",
    "Hidden": "sd-eye-off-symbolic",
    "Add a public note…": "sd-edit-symbolic",
    "Edit the public note…": "sd-edit-symbolic",

    # Who has access to what you locked
    "New group…": "sd-add-symbolic",
    "Automatic rules": "sd-fl-gavel-symbolic",
    "Answered requests": "sd-history-symbolic",

    # Statistics
    "Search for “%s”": "sd-search-symbolic",
    "Find people who like it": "sd-fl-people-search-symbolic",  # as Discover, where it takes you
    "View %s's profile": "sd-person-symbolic",
    "View %s's folders": "sd-browse-symbolic",

    # Chat
    "Reply": "sd-arrow-reply-symbolic",
    "Find…": "sd-search-symbolic",
    "_Find…": "sd-search-symbolic",
    "_Leave Room": "sd-fl-sign-out-symbolic",
    "Leave room": "sd-fl-sign-out-symbolic",
    "Clear Message View": "sd-clear-symbolic",
    "Clear Activity View": "sd-clear-symbolic",
    "Clear Log View": "sd-clear-symbolic",
    "Pin to top": "sd-fl-pin-symbolic",
    "No reply needed": "sd-checkmark-symbolic",
    "Unpin": "sd-fl-pin-symbolic",
    "Archive conversation": "sd-fl-archive-symbolic",

    # Wishes
    "Search now": "sd-search-symbolic",
    "Edit Wish": "sd-edit-symbolic",
    "Remove wish": "sd-remove-symbolic",
    "Not this one, keep searching": "sd-search-symbolic",
    "Tell me when it's unlocked": "sd-star-symbolic",

    # Where Search looks, as in its button
    "_Everyone": "sd-globe-symbolic",
    "_People I follow": "sd-users-symbolic",
    "A _user…": "sd-person-symbolic",

    # The picture of an artist
    "Search for a picture…": "sd-search-symbolic",
    "Search on Google…": "sd-open-external-symbolic",
    "Choose a file…": "sd-fl-image-symbolic",
    "Edit the picture…": "sd-edit-symbolic",
    "Remove the picture": "sd-remove-symbolic",

    # Others
    "Edit…": "sd-edit-symbolic",
    "_Rename…": "sd-fl-rename-symbolic",
    "Properties": "sd-info-symbolic",
    "_Hide Picture": "sd-eye-off-symbolic",
    "_Search for Item": "sd-search-symbolic",
    "Search in this room": "sd-search-symbolic"
}

_translated = {}


def get_menu_icon(label):
    """The icon name for a menu item, by its id or its translated text, or None."""

    icon_name = MENU_ICONS_BY_ID.get(label)

    if icon_name is not None:
        return icon_name

    language = _("Pause")  # The table is rebuilt if the language changes

    if _translated.get(None) != language:
        _translated.clear()
        _translated[None] = language
        _translated.update({_(text): icon for text, icon in MENU_ICONS.items()})

    return _translated.get(label)


def get_css_class(icon_name):
    """sd-pause-symbolic → sd-mi-pause"""
    return "sd-mi-" + icon_name.removeprefix("sd-").removesuffix("-symbolic")
