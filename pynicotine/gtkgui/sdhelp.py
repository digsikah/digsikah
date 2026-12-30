# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Help, opened with F1."""

from gi.repository import Gdk
from gi.repository import Gtk

from pynicotine.gtkgui.widgets.sdidle import idle_add
from pynicotine.shares import LOCK_LIMIT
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
from pynicotine.utils import human_percent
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
    "soulseek": "sd-users-symbolic", "manners": "sd-person-symbolic", "locks": "sd-lock-symbolic",
    "search": "sd-search-symbolic", "formats": "sd-music-note-symbolic", "bitrate": "sd-headphones-symbolic",
    "fakeflac": "sd-checkmark-symbolic", "tags": "sd-edit-symbolic", "ports": "sd-config-connection-symbolic",
    "privacy": "sd-config-privacy-symbolic", "artists": "sd-heart-symbolic", "shortcuts": "sd-fl-keyboard-symbolic",
    "glossary": "sd-document-symbolic"
}


def _get_minimum():
    return core.leechrules.get_minimum() if core.leechrules is not None else 0


def get_topics():
    """(topic id, title, intro, [(heading or None, [(title, text)])])."""

    minimum = _get_minimum()
    minimum_text = (
        _("By default, Digsikah asks people to share at least %s files before they can download from you, and you "
          "can change this. It's Soulseek's original idea: everyone contributes something.") % humanize(minimum)
        if minimum else
        _("Anyone can download from you, as in Soulseek. You can ask for a minimum of shared files in Settings. It's "
          "Soulseek's original idea: everyone contributes something."))

    privacy_sections = [
        (_("To make Soulseek work"), [
            (_("To the Soulseek server"),
             _("Your username and password, your IP address, what you search for, private and room messages, whether "
               "you're connected or away, and how many files you share. It's the same as any Soulseek program sends.")),
            (_("To other users"),
             _("Your IP address (the server gives it to whoever asks, so they can connect to you), the list of what "
               "you share (except what's hidden) and your profile. Searches also go through other users: that's how "
               "Soulseek shares the work.")),
            (_("Soulseek is not encrypted"),
             _("It's a system from 2001. Whoever controls the network you connect through (public Wi-Fi, for "
               "example) could see what you send, including your password and messages. Use a password you don't use "
               "anywhere else. If you want to hide your IP address, you can use a VPN (Settings › Connection).")),
            # A common worry on r/Soulseek: fear of viruses, and private documents shared by mistake
            (_("Nobody can put anything on your computer"),
             _("Others can only download what you share; they can't change or delete your files. The danger is "
               "what you open: don't run programs you've downloaded, and don't click links from strangers in "
               "chats.")),
            (_("Share only your music"),
             _("Never your whole drive or your user folder: people have shared their tax returns by mistake. "
               "Digsikah warns you if a folder you add has documents."))
        ]),
        (_("Only between Digsikah users"), [
            (_("The mark"),
             _("An invisible mark tells other Digsikah users that you use Digsikah, so a small icon shows up "
               "next to your name. The mark never gives access to anything."))
        ]),
        # What goes out without you doing anything, said plainly
        (_("Done on its own, so you know"), [
            (_("Which program you use"),
             _("If someone asks, they get “Digsikah” and its version. If your profile is empty, others read “I use "
               "Digsikah, a client for the Soulseek network.” You can turn off both in Settings › Privacy.")),
            (_("News from people you follow"),
             _("Once a day, we look at the folders of each user you follow, to show you what's new. They may see "
               "that you looked, as when you open their folders yourself.")),
            (_("Your tastes, and “Users like you”"),
             _("When you connect, the 10 artists you share most become your Soulseek “Likes”, which everyone can "
               "see, and they change when your folders change. The ones you add yourself stay. “Users like you”, in "
               "Social, also searches the other artists you share, a few each time, and those aren't added to your "
               "“Likes”. With the ✕ of an artist, it stops looking for users by them, and they're no longer a “Like” "
               "either. You have them all in your profile, under Edit profile.")),
            (_("Albums you don't have"),
             _("When you open an artist in “Your collection”, we search for them once, to show you the albums you "
               "don't have. It's a search like yours: other users can see it. Click an album to search for it."))
        ]),
        (_("Other connections: few, and out in the open"), [
            (_("New versions"),
             _("Once a day, we ask GitHub for the latest version. GitHub sees your IP address and that you use "
               "Digsikah. You can turn it off in Settings › General.")),
            (_("Check the connection"),
             _("The Soulseek website (slsknet.org) checks if your port is open: in the setup assistant and when you "
               "click the button. UPnP only talks to your router.")),
            (_("Album covers"),
             _("Only if you turn it on (Settings › Downloads) or click “Search for the cover”. We send the artist and "
               "the album to MusicBrainz, and the picture comes from the Internet Archive. Both see your IP address, "
               "but not your username or your files. Embedding a cover in the songs sends nothing.")),
            (_("Pictures of artists"),
             _("Only when you search for one, or for all of them if you turn it on (Settings › Downloads). We send "
               "their name and the titles of a few albums or songs you have by them to MusicBrainz, to know who it "
               "is, and the pictures come from Wikimedia and TheAudioDB. They see your IP address, but not your "
               "username or your files. The answer also says where they are from, and Digsikah keeps it on this "
               "computer, for their page and Statistics. If you turn it on, those that already had a picture are "
               "also asked about, once.")),
            (_("Covers of the albums you don't have"),
             _("Only if the pictures of artists are on (Settings › Downloads). When you open an artist, we send only "
               "their name to MusicBrainz, and the covers come from the Internet Archive, which sees which albums "
               "they are of. Both see your IP address, but not your username or your files.")),
            (_("New music by your artists"),
             _("Only for the artists whose bell you turn on. Once a day, we ask MusicBrainz what they have released. "
               "The first time, we send their name and the titles of a few albums or songs you have by them, to know "
               "who it is. It sees your IP address and which artists you ask about, but not your username or your "
               "files.")),
            (_("Links"),
             _("GitHub and slsknet.org open in the browser: nothing is sent from the program. The page for "
               "becoming privileged gets your username in its address."))
        ]),
        (_("What never leaves your computer"), [
            (_("It stays on this computer"),
             _("The database (groups, permissions, notes, bans, wishes and history), saved chats, logs "
               "and backups. We get each user's country from a list that comes with the program "
               "(IP2Location), without asking anyone. And an error is only sent if you send it, after "
               "reading it.")),
            (_("What's saved, and how"),
             _("Chats are saved unless you turn that off (Settings › Tools). The last folders you saw of each user "
               "are kept for 30 days, so you can see them when they're offline. “Users like you” also keeps, for 30 "
               "days, which of your artists each user shares. Your Soulseek password is saved "
               "without encryption in the settings file: keep your Windows account safe.")),
            (_("What you listen to"),
             _("The player writes down which songs you've listened to, and when. Nobody else sees it. You can turn it "
               "off or clear it in Settings › Player.")),
            (_("To use another username"),
             _("Click your initial, at the top right, and choose “Sign out”. The password is deleted from this "
               "computer. Your chats, the people you follow and your pending downloads stay, and whoever signs in next "
               "will see them. If there are two of you, use two Windows accounts.")),
            (_("To move to another computer"),
             _("Take your latest backup there (Settings › Tools › Backup) and choose “Restore a backup” when Digsikah "
               "opens for the first time. Your groups, locks, wishes, history and settings come back; your password "
               "and pending downloads don't. Copy your music yourself.")),
            (_("To delete it all from this computer"), _("Settings › Tools › Delete my data."))
        ])
    ]

    return [
        ("soulseek", _("How Soulseek works"), None, [(None, [
            (_("Soulseek is people, not a server"),
             _("You download directly from other users' computers, and they from yours. If someone "
               "disconnects, the download stops until they come back.")),
            (_("To download, you have to share"), minimum_text),
            (_("Queues are normal"),
             _("Each person has their own upload queue. People with Soulseek privileges go first. In Digsikah, the "
               "people in your groups go next, followed by everyone else. Within each level, it takes turns: one "
               "file from each person (you can change this in Settings).")),
            (_("Be kind"),
             _("If someone lets you download a lot, thank them. Don't download someone's entire collection in one go "
               "without saying anything.")),
            # No trades, as r/Soulseek's moderators ask
            (_("Locks"),
             _("Locked items can be seen but not downloaded. Ask for access with a message and say who you "
               "are.")),
            (_("If a download doesn't start"),
             _("Right-click it in Transfers and choose “Why isn't it downloading?”: it tells you the reason in plain "
               "words. With “Find another source” you see the other users who have the same album, with the same "
               "quality or better, and you switch with one click. It never changes on its own.")),
            (_("Your users and your chats"),
             _("Your conversations are in Social › Chat, the latest messages first, with the profile of the one you're "
               "writing to beside them. The ones you follow are in Social › Users: who's online, who has new albums "
               "and, when you pick one, their albums: the new ones, what you downloaded from them and the rest. "
               "“Folders” opens everything they share. The banned ones are in ··· › Banned users.")),
            (_("Chat rooms"),
             _("While you're in a room you'll get all its messages, even if you're looking at something else. When "
               "you leave it, you'll stop getting them. To leave, right-click the room in the list on the left, or "
               "use the ✕ that appears when you hover over it. If a room is too busy, you can mute it: you stay in "
               "it, but it only notifies you when someone mentions your name.")),
            # People often don't know where to report it
            (_("If you find illegal content"),
             _("Don't download it, not even to check. If it's child sexual abuse material, report it to the hotline "
               "in your country, which you'll find at inhope.org; you can do it anonymously. For anything else, go to "
               "the police. You can also tell Soulseek's administrators with a private message: their names are in "
               "the rules at slsknet.org."))
        ])]),
        ("manners", _("Soulseek etiquette"),
         _("Soulseek has worked since 2001 thanks to some unwritten rules. These are the most common:"), [(None, [
             (_("Share"), _("It's the foundation of everything. Tidy, well-tagged folders are best.")),
             # r/Soulseek, moderators' etiquette post: people search by words, so the names carry the music
             (_("Name your folders well"),
              _("A clear tree, like Music › Artist › Album (Year), and names that say what's inside, format "
                "included. People search by words: if the name doesn't say it, nobody will find it.")),
             (_("Don't take everything at once"),
              _("Choose what you want instead of queueing someone's whole collection. If you do, tell them.")),
             # A common complaint: asking for access and getting a link to a price list
             (_("Never charge"),
              _("On Soulseek you share, you don't sell. Asking for money for access is the worst thing you can do "
                "there: most people will ban you.")),
             (_("Patience with queues"),
              _("If someone's slots are full, wait for your turn. Don't overwhelm them with messages.")),
             (_("Read the rules in their profile"),
              _("Many people explain what they ask for there: sharing a minimum, saying hello first, not "
                "downloading from some folders…")),
             (_("Say hello and thank you"),
              _("A short message when you download a lot from someone is always appreciated.")),
             # r/Soulseek "Sharing question": beginners think they must share 24/7
             (_("Share while you're on"),
              _("Nobody expects you to have it on all day: what matters is that you share while you download. "
                "If you close it, anyone downloading from you is left halfway, so Digsikah stays in the tray."))
         ])]),
        ("locks", _("Locks"),
         _("With locks, you can share everything but keep your gems for whoever you choose."), [(None, [
             (_("What others see"),
              _("Locked files can be seen, but they can't be downloaded without permission. Next to them is the "
                "“Request access” button.")),
             # The lock has three degrees, and access is given in Who has access...
             (_("Three degrees of lock"),
              _("“Open to everyone”: as always in Soulseek. “On request”: everyone sees it and asks you for it. "
                "“Hidden”: only people with access see it, and it doesn't show up in searches for anyone else. "
                "Then, in “Who has access…”, add people or one of your groups: they download it without asking.")),
             # Locking everything is widely disliked in the community
             (_("How much you can lock"),
              _("At most %(limit)s of what you share, by size, can have a lock. Your gems stay protected, but "
                "most of your music stays open to everyone, as Soulseek has always been.")
              % {"limit": human_percent(round(LOCK_LIMIT * 100))}),
             (_("When someone asks you for access"),
              _("They can leave you a message. With one click, you give them access for the same time as last time "
                "(7 days by default). Use the small arrow to change it: once, 7 days, 30 days or forever.")),
             (_("Following, giving access and banning"),
              _("They are three different things. Following keeps you up to date and opens nothing, except the "
                "parts of your profile you show to “Those you follow”. Giving access opens the locks to a person or "
                "a group. Banning means someone sees nothing of yours. If you both use Digsikah, whoever "
                "you start following gets a notice, unless you click “Don't tell them” or turn it off in Settings › "
                "Privacy. Nobody else knows who you follow.")),
             (_("Who has access"),
              _("In Shared folders, click “With a lock”, over your folders: on the right you have what others ask you "
                "for, everyone who has access and your groups. When someone is waiting for your answer, a number says "
                "it there and in the tab. You can take access away whenever you want. The automatic rules are in "
                "Settings › Shared folders.")),
             (_("Your music as covers"),
              _("“Your collection” shows your albums, your artists and your other songs. Its search finds all of them "
                "at once, and also the songs inside the albums. It's a place to look and listen: the files are managed "
                "in Shared folders. You can hide its tab in Settings › Appearance and open it from your profile, "
                "with a click on its title.")),
             (_("Your favorite songs"),
              _("Click the heart of a song to keep it in Favorites, the first of your lists. An artist with more than "
                "one album has them on their page too. Only you can see them.")),
             (_("Your lists of songs"),
              _("In your collection, right-click a song or an album and choose “Add to a list”. Or open the "
                "list and click “Add songs”. Your lists are under Songs, above your other songs, and can be saved as "
                "M3U files for other players. No file is moved, copied or shared because of them.")),
             (_("If you say no"),
              _("You can give access to only part of what they ask for. What you deny can't be asked for "
                "again for 7 days.")),
             # People selling access are often scams
             (_("If someone asks you for money"),
              _("Don't pay. On Soulseek, access is asked for with a message, never bought. Those who sell access "
                "or a “DJ pool” are often scams."))
         ])]),
        ("search", _("How to Search"),
         _("A few tricks to find exactly what you're looking for:"), [(None, [
             ("stereolab dots", _("Separate words: finds the files that have all the words, in any order.")),
             ('"dots and loops"', _("Exact phrase: in quotes, finds the words together and in that order.")),
             ("stereolab -live", _("Leave a word out: a hyphen in front of the word you don't want.")),
             # Other programs only answer when there's a whole word too
             ("*lab dots", _("The end of a word: an asterisk in front also finds longer words that end like that, "
                             "such as “Stereolab”. It needs at least one whole word beside it.")),
             (_("They can be combined"),
              _('For example: "tender buttons" -live. The Soulseek network only understands separate words '
                "and the hyphen; Digsikah does the exact phrase by filtering the results.")),
             (_("To download what you find"),
              _("Double-click a song, or an album to get it whole. You can also right-click it, or drag it to "
                "Transfers. It arrives in your downloads folder.")),
             (_("The same album from several users"),
              _("It shows up in a single row, with how many users have it and who will give it to you first. Open the "
                "row to choose a user. When you download it, it picks the best-quality copy and then the one that "
                "arrives first. If the edition or the number of tracks changes, it stays apart. You can turn it off in "
                "Settings › Search.")),
             # The most common beginner question: how to actually find music
             (_("If an artist gives no results"),
              _("The Soulseek server hides some names. Search for the title of a song or an album and open the "
                "folders of whoever has it. Digsikah tells you when this happens.")),
             (_("If nobody has it, or only locked"),
              _("Save the search as a wish: Digsikah repeats it on its own every so often and lets you know when "
                "someone has it. For something locked, right-click it and choose “Tell me when it's unlocked”. The "
                "people online change throughout the day.")),
             (_("To know when an artist releases something"),
              _("Click their name in “Your collection” and turn on the bell. When there's a new album or EP on "
                "MusicBrainz, you'll see it in Activity: click it to search for it. Nothing downloads on its "
                "own, and it can take some days, because people add them by hand."))
         ])]),
        ("formats", _("Audio formats"),
         _("“Lossy” means the format throws away part of the sound to take less space; it can't be recovered. "
           "“Lossless” means that, when played, the sound is identical to the original. Sizes are per minute of "
           "stereo."), [
             (None, [
                 (_("MP3 · .mp3 · lossy · 2.4 MB/min at 320 kbps"),
                  _("Plays on any device. At 320 kbps or V0, most people can't tell it from the original. Created at "
                    "the Fraunhofer Institute (Germany); a standard since 1993. It made Napster and the first "
                    "Soulseek possible.")),
                 (_("AAC · .m4a, .aac · lossy · 1.9 MB/min at 256 kbps"),
                  _("Sounds a bit better than MP3 at the same size. It's the format of Apple Music and YouTube. "
                    "The successor of MP3, a standard since 1997.")),
                 (_("Ogg Vorbis · .ogg · lossy · 1.4 MB/min at about 192 kbps"),
                  _("A free alternative to MP3, without patents. Today Opus has overtaken it. Created by the "
                    "Xiph.Org Foundation; version 1.0 in 2002.")),
                 (_("Opus · .opus · lossy · 1 MB/min at 128 kbps"),
                  _("The best sound at small sizes. Ideal for your phone or if you're short on space. An internet "
                    "standard since 2012, widely used for voice and streaming.")),
                 (_("FLAC · .flac · lossless · 5 to 7 MB/min (CD quality)"),
                  _("To archive and collect: identical to the original and half the size of a WAV. It supports "
                    "tags and covers. Created by Josh Coalson; version 1.0 in 2001. Free and open.")),
                 (_("ALAC · .m4a · lossless · similar to FLAC"),
                  _("Like FLAC, but for Apple's world. Careful: it uses the same extension as AAC. From Apple, "
                    "2004; its code has been open since 2011.")),
                 (_("WAV · .wav · lossless, uncompressed · about 10 MB/min (CD quality)"),
                  _("For editing, or for DJ equipment that doesn't read FLAC. Tag support is poor. From Microsoft "
                    "and IBM, 1991.")),
                 (_("AIFF · .aif, .aiff · lossless, uncompressed · about 10 MB/min (CD quality)"),
                  _("The WAV of Apple's world. Very common in DJ and production programs. From Apple, 1988."))
             ]),
             (_("When converting makes sense"), [
                 (_("Lossless → lossless (FLAC ↔ WAV, AIFF or ALAC)"),
                  _("Yes, when needed. Nothing is lost: the sound is identical. For example, if your DJ "
                    "equipment doesn't read FLAC.")),
                 (_("Lossless → lossy (FLAC → MP3, AAC or Opus)"),
                  _("Yes, to save space, for example on your phone. Always keep the original.")),
                 (_("Lossy → lossy (MP3 → AAC, MP3 → Opus…)"),
                  _("Better not. Each conversion loses a bit more. Only if a device can't play the original.")),
                 (_("Lossy → lossless (MP3 → FLAC or WAV)"),
                  _("Never. The file takes more space, but it sounds the same as the MP3: what was lost doesn't "
                    "come back. That's where the fake FLACs we warn you about come from.")),
                 (_("Raising the kbps (MP3 128 → MP3 320)"),
                  _("Never, for the same reason: more size and the same quality."))
             ])
         ]),
        ("bitrate", _("Bitrate and quality"),
         _("The bitrate is the amount of data per second of music, in kbps. In lossy formats, the more kbps, the "
           "less sound is thrown away and the more space the file takes."), [(None, [
             (_("128 kbps"),
              _("The typical quality of the early years of MP3. With good headphones you can hear flaws, especially "
                "in cymbals and high notes.")),
             (_("192 kbps"), _("Fine for listening on the go or on a small speaker.")),
             (_("320 kbps (CBR)"),
              _("The maximum MP3 allows. CBR means the bitrate is the same all the time.")),
             (_("V0 (VBR)"),
              _("Variable bitrate: the encoder uses more in complicated passages and less in simple ones. On "
                "average it's around 220–260 kbps, and it's usually considered as good as 320 while taking "
                "less space.")),
             (_("16-bit / 44.1 kHz"), _("The quality of a CD. It's what most FLACs have.")),
             (_("24-bit / 96 kHz"),
              _("High resolution. It takes much more space. Whether you can hear the difference is an open "
                "debate.")),
             (_("In lossless formats"),
              _("The bitrate only says how much space it takes: it doesn't mean more or less quality."))
         ])]),
        ("fakeflac", _("How to spot a fake FLAC"),
         _("A fake FLAC is an MP3 (or another lossy format) converted to FLAC. It takes the space of a FLAC, "
           "but it sounds like the MP3 it comes from."), [
             (None, [
                 (_("How to tell"),
                  _("With a spectrogram, which draws the frequencies of the sound over the course of the song. MP3 "
                    "encoders usually cut the high frequencies: a 128 kbps MP3 is usually cut at about 16 kHz, and a "
                    "320 one at about 20 kHz. A FLAC taken from a CD usually reaches about 22 kHz.")),
                 (_("A cut doesn't always mean fake"),
                  _("Many old recordings, from tape or vinyl, and some masterings, don't really have high "
                    "frequencies. That's why Digsikah says “suspicious” and not “fake”, and the decision is yours.")),
                 (_("Look at the whole album"),
                  _("If all the tracks are cut at exactly the same frequency, like a wall, it's more suspicious "
                    "than if it changes from song to song."))
             ]),
             (_("Programs to check it yourself"), [
                 (_("Spek"),
                  _("Free and open source, for Windows, Mac and Linux. Drag a file onto it and it shows the "
                    "spectrogram.")),
                 (_("Audacity"), _("The free audio editor also has a spectrogram view.")),
                 (_("Fakin' The Funk?"), _("Paid. It analyzes whole folders and marks the suspicious files.")),
                 (_("Digsikah"),
                  _("With the FLAC Detective add-on (Settings › Tools › Add-ons), it runs this check automatically "
                    "when each download finishes, if “Check the files when they finish” is on in Settings › "
                    "Downloads. Without the add-on, it only checks that no file is cut off. "
                    "It also checks the FLACs you already have: right-click them in Downloads or in Shared "
                    "folders."))
             ])
         ]),
        ("tags", _("Tags and covers"),
         _("Tags are data saved inside the file: artist, album, year, track number, genre and, often, the "
           "cover."), [
             (None, [
                 (_("Why they matter"),
                  _("They're what players use to sort everything. If you share well-tagged folders, whoever "
                    "downloads from you will thank you.")),
                 (_("Each format has its own system"),
                  _("MP3 uses ID3; FLAC and Ogg, “Vorbis comments”; AAC and ALAC, MP4 tags. Good programs handle "
                    "them all the same way for you.")),
                 (_("Covers"),
                  _("They can go inside each file or as an image in the folder (often cover.jpg or folder.jpg). If "
                    "you share them, a good resolution is best.")),
                 (_("If an album has no cover"),
                  _("Open it in “Your collection” and click “Search for the cover”. Digsikah looks for it on "
                    "MusicBrainz, asks you if it's the right one and can put it inside the songs too, so that phones "
                    "and cars show it. The sound stays the same.")),
                 (_("If the tags have junk"),
                  _("Some songs come with ads in the comments, web addresses in the titles or the name of whoever "
                    "encoded them. Right-click them in Downloads or in Shared folders and choose “Clean the tags…”: "
                    "you'll see what goes before anything changes, and you can put it back."))
             ]),
             (_("Programs to fix them"), [
                 (_("MusicBrainz Picard"),
                  _("Free and open source. It recognizes albums and fills in the tags with the MusicBrainz "
                    "database.")),
                 (_("Mp3tag"), _("Free, for Windows. Very handy for editing many tags at once.")),
                 (_("foobar2000"), _("A free player for Windows that also edits tags."))
             ])
         ]),
        ("ports", _("Ports and connection"),
         _("For others to be able to download from you, your computer has to accept incoming connections "
           "through a port, a kind of numbered door."), [(None, [
             (_("If the port is open"),
              _("Everything works: you can download from everyone and everyone can download from you.")),
             (_("If it's closed"),
              _("You can still download from people who have it open, but you can't connect with people who also "
                "have it closed. It's better for the network if it's open.")),
             (_("UPnP: automatic"),
              _("Digsikah asks the router to open the port automatically. It works with most home routers "
                "and it's on by default.")),
             (_("If it doesn't work"),
              _("You have to open the port manually in the router settings (“port forwarding”). The number is in "
                "Settings › Connection. There you can also check if it's open.")),
             # Many people are behind CGNAT and don't know why the port stays closed
             (_("If it's still closed"),
              _("Your internet provider may share one IP address among several customers (it's called CGNAT, and "
                "it's common on mobile and some fiber connections). Then no router setting will open the port. You "
                "can ask your provider for your own public IP address, or use a VPN that lets you open ports.")),
             # The port the VPN gives isn't read automatically yet, so it has to be typed in by hand
             (_("With a VPN that opens ports"),
              _("The VPN gives you a port number, and Digsikah has to use the same one. Look it up in the VPN app, "
                "type it in “Port” in Settings › Connection and turn off “Open the port automatically (UPnP)”. "
                "The number usually changes when you reconnect to the VPN: then you have to type in the new one. If "
                "you stop using the VPN, turn UPnP back on.")),
             (_("If another program is using the port"),
              _("If another Soulseek program is open with the same port, Digsikah tells you in the strip at the "
                "top and connects through the next free port."))
         ])]),  # noqa: E122
        ("privacy", _("Privacy and data"),
         _("Digsikah doesn't collect anything about you: no usage statistics, no ads, no account with us. "
           "What leaves your computer is what Soulseek needs to work, or what you ask for."), privacy_sections),
        ("artists", _("Support the artists"),
         _("Sharing files is the heart of Soulseek, and we celebrate it. But artists make a living from music, and "
           "what you download took someone a lot of work. If you really like a record, here are ways to give "
           "something back:"), [(None, [
             (_("Bandcamp"),
              _("You buy directly from the artist or the label, digital (often in FLAC) or physical. Most of "
                "what you pay reaches them.")),
             (_("Discogs"),
              _("The big second-hand marketplace for records, vinyl and CDs from all over the world. Ideal for "
                "finding that edition you've been looking for for years.")),
             (_("Your local record shops"),
              _("You'll get advice no algorithm will give you, and you help them stay open.")),
             (_("Concerts"), _("Going to see them live is often what helps them most.")),
             (_("T-shirts and merchandise"),
              _("A T-shirt or a poster bought at the concert or in their shop also helps them a lot.")),
             (_("An honest note"),
              _("What you buy second-hand doesn't reach the artist, but it keeps physical records and shops alive. A "
                "mix of all of these is best."))
         ])]),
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
        ])]),
        ("glossary", _("Glossary"), None, [(None, [
            (_("Bitrate"), _("Data per second of an audio file, in kbps.")),
            (_("Lock"), _("A mark you put on a folder or file: everyone can see it, but only people with access can "
                          "download it.")),
            (_("Shared folders"), _("The folders you let others download.")),
            (_("Queue"), _("The waiting list to download from someone.")),
            (_("Wishes"), _("An album, a song, a book or anything else you can't download yet: nobody has it, or "
                           "only locked. Digsikah keeps searching for it on its own and tells you when someone has it "
                           "as you asked.")),
            (_("Spectrogram"), _("A drawing of the frequencies of a sound. It helps spot fake FLACs.")),
            (_("Tags"), _("Data inside the file: artist, album, year…")),
            (_("Fake FLAC"), _("A lossy file converted to FLAC.")),
            (_("Leecher"), _("Someone who downloads but doesn't share. Here, anyone who shares less than the minimum "
                             "you set.")),
            (_("Slots"), _("How many files each person can download from you at once.")),
            (_("Privileges"), _("A perk Soulseek gives to people who donate: they go first in queues. You can give "
                                "some of your days to someone.")),
            (_("Room"), _("A public chat about a topic.")),
            (_("Lossless"), _("A format that keeps the sound exactly the same as the original.")),
            (_("UPnP"), _("A system that lets the program open the router's port automatically.")),
            (_("Ban"), _("A restriction on a user: you don't see their messages, they can't download anything from "
                         "you, or both. It can have an end date.")),
            (_("Follow"), _("Keeping a user in your list to find them easily and see their new albums (and, if you "
                            "want, when they connect). It gives them access to nothing, and nobody knows who you "
                            "follow.")),
            (_("Group"), _("A list of users you give access to together. The people in your groups also go ahead "
                           "in your upload queue.")),
            (_("Add-on"), _("An extra part of Digsikah that you install with one click from Settings › Tools, "
                            "like FLAC Detective."))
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
        footer.append(_label(_("Something missing or wrong in this page?"), "sd-t2", wrap=True))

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
