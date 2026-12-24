# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Other words people type to find an option of Settings ("dark" for the theme, "speed" for a limit).

Only where the title isn't enough, and never words without a meaning of their own ("someone", "when"). Each
translation has the words of its language, not a word for word version."""


def get_option_keywords():
    """{title of the option: its words}, in the current language."""

    return {
        _("Start with Windows"): _("startup, boot, log in, autostart, automatically"),
        _("Start screen"): _("open, home, launch, first page"),
        _("When you close the window, stay in the tray"): _("minimize, background, exit, quit, notification area"),
        _("Open hidden in the tray"): _("startup, minimized, background, silent"),
        _("Language"): _("translation, Catalan, Spanish, English"),
        _("Check for new versions"): _("update, upgrade"),
        _("What's new"): _("changes, news, history"),
        _("Theme"): _("dark, light, mode, night, black, white"),
        _("Accent color"): _("highlight, tone, appearance"),
        _("Font size"): _("letter, zoom, scale, bigger, smaller, read"),
        _("Tab order"): _("sections, menu, move, reorder"),
        _("Do not disturb"): _("silence, mute, quiet, notifications"),
        _("Sounds"): _("audio, volume, mute, beep"),
        _("Shared folders"): _("share, lock, music, library, add"),
        _("Minimum shared files to download"): _("leechers, ratio, rules, require"),
        _("Grace period to get started"): _("days, minimum, beginner"),
        _("Rescan shares every day"): _("refresh, update, index"),
        _("Slow down anyone who downloads a lot without sharing anything"): _("leechers, throttle, limit, speed"),
        _("Download folder"): _("save, location, path, destination, disk"),
        _("Clear finished ones automatically"): _("remove, delete, list, completed"),
        _("Folder for files being downloaded"): _("incomplete, temporary, partial, path"),
        _("Folder for files you're sent"): _("receive, received, inbox, path"),
        _("Download limit"): _("speed, bandwidth, slow, throttle"),
        _("Skip junk files when you download a folder"): _("hidden, system, Thumbs.db, desktop.ini"),
        _("Check the files when they finish"): _("FLAC, fake, damaged, corrupt, quality"),
        _("Clean up the names of what you download"): _("rename, tags, metadata, tidy"),
        _("Add the cover of an album if it's missing"): _("artwork, picture, image, MusicBrainz"),
        _("Upload limit"): _("speed, bandwidth, slow, throttle, maximum"),
        _("Queue order"): _("priority, turn, wait, privileged"),
        _("On a schedule"): _("time, hours, night, limit, speed"),
        _("In full screen"): _("games, video, movie, limit"),
        _("On battery"): _("laptop, power, plugged, limit"),
        _("Upload slots per user"): _("simultaneous, connections, same time"),
        _("Start with “Only music” on"): _("filter, audio, videos, images"),
        _("Mark what you already have"): _("duplicates, repeated, owned, library"),
        _("Put the same album together"): _("group, duplicates, results"),
        _("Show country flags"): _("search, results, users, nationality"),
        _("Set me as away automatically"): _("absent, idle, inactive, status, lock"),
        _("Automatic reply when you're away"): _("message, answer, absent"),
        _("Watched words"): _("keywords, mentions, highlight, notify"),
        _("Filtered words"): _("censor, block, swear, insults"),
        _("Hide junk in rooms"): _("spam, ASCII, flood"),
        _("Separate messages from strangers"): _("requests, spam, unknown, block"),
        _("How it works"): _("privacy, data, encryption, IP address"),
        _("About me, my rules and who sees them"): _("profile, description, bio"),
        _("Show my picture"): _("photo, avatar, profile"),
        _("Who can send you folders"): _("receive, files, accept"),
        _("Username"): _("account, name, login, nickname"),
        _("Password"): _("account, change, security"),
        _("Session"): _("sign out, log out, disconnect, account"),
        _("Can others connect to you?"): _("port, firewall, router, test, connection"),
        _("Open the port automatically (UPnP)"): _("router, firewall, NAT, forwarding"),
        _("Connect only through"): _("VPN, interface, network, adapter"),
        _("Port"): _("router, firewall, listen, NAT, number"),
        _("Make a backup every week"): _("copy, save, restore, export"),
        _("Backup folder"): _("cloud, OneDrive, Google Drive, Dropbox"),
        _("Save private chats"): _("log, conversations, messages"),
        _("Save an error log"): _("debug, crash, bug, problem"),
        _("Import data from another program"): _("migrate, move, SoulseekQt"),
        _("Delete my data"): _("erase, remove, uninstall, privacy"),
        _("Reset window and column sizes"): _("default, width, restore"),
        _("FLAC Detective"): _("add-on, plugin, fake, quality, spectrum"),
        _("Become privileged"): _("donate, donation, money, support"),
        _("Help and keyboard shortcuts"): _("guide, guided tour, manual, hotkeys, keys"),
        _("Something doesn't work?"): _("error, report, problem, bug, crash")
    }
