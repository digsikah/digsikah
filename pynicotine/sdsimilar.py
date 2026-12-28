# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Who shares your artists: what the background searches of Discover found, added up from one round to the next. Ten
artists alone tell little: almost everyone shares one of them. After a few rounds, whoever has tastes like yours stands
out from someone who only has one famous artist.

It's kept for 30 days in the data folder, on this computer only, and Delete my data takes it too. Without GTK, so it can
be tested on its own."""

import json
import math
import os
import re
import time

from collections import Counter

from pynicotine.config import config
from pynicotine.sdtastes import is_album_name
from pynicotine.sdtastes import is_artist_name
from pynicotine.sdtastes import like_key
from pynicotine.utils import encode_path
from pynicotine.utils import load_file
from pynicotine.utils import write_file_and_backup

KEEP_DAYS = 30
MAX_KEPT_PEOPLE = 5000

ARTIST_FOLDER = 1.0   # a folder of theirs is of the artist
ONE_SONG = 0.35       # only songs in other folders, such as one in a compilation

# Up to this many people, an artist is as rare as it gets: one person more or less says nothing
RAREST = 10
# An artist folder of an artist 30 people share is worth this much
USUAL_POINTS = 10
USUAL_PEOPLE = 30
# People this close in points are equally good, and take turns by artist in the list
POINTS_PER_STEP = 5

_JOINERS = r"(?:feat|ft|featuring|vs|versus|and|with|x|y|i|et|und|pres|presents)"
_BEFORE = rf"(?:^|[-–—,;&+(\[{{]\s*|\b{_JOINERS}\b\.?\s+|^[\s\d.()\[\]-]+)"
_AFTER = (rf"(?=\s*(?:$|[-–—,;&+()\[\]{{}}]|\.\w+$|{_JOINERS}\b|remix|rmx|mix\b|edit\b|bootleg|vip\b|discograph|"
          r"discograf|collection|flac\b|mp3\b|(?:19|20)\d{2}\b))")
_LEADING_NUMBER = re.compile(r"^\s*(?:[\[(]?\s*\d+\s*[\])]?\s*[-–.]?\s*)?")


def _tidy(name):
    return " ".join(name.replace("_", " ").split())


def get_artist_pattern(like):
    """The artist's name on its own, however it's written: "Chase and Status" is "Chase & Status", but "Cher Lloyd"
    isn't "Cher" and "Aaron Taos" isn't "Taos"."""

    words = [r"(?:&|and)" if word == "&" else re.escape(word) for word in re.findall(r"&|[^\W_]+", like.casefold())]

    if not words:
        return None

    return re.compile(_BEFORE + "(?P<name>" + r"[^\w&]*".join(words) + ")" + _AFTER, re.IGNORECASE)


def get_match_strength(like, file_paths, pattern=None):
    """How much someone has of an artist, from the files they answered a search with: ARTIST_FOLDER, ONE_SONG, or 0 when
    the words were in something else. Soulseek searches words anywhere in the path."""

    if not is_artist_name(like):
        # A genre you added by hand ("Trip-hop"): any place where they wrote it counts
        return ONE_SONG if file_paths else 0

    pattern = pattern or get_artist_pattern(like)

    if pattern is None:
        return 0

    strength = 0
    seen_folders = set()

    for file_path in file_paths:
        folder_path, _separator, file_name = file_path.replace("/", "\\").rpartition("\\")

        if folder_path not in seen_folders:
            seen_folders.add(folder_path)

            for name in folder_path.split("\\"):
                name = _tidy(name)
                match = pattern.search(name)

                if match is None:
                    continue

                strength = ONE_SONG

                if (match.start("name") <= _LEADING_NUMBER.match(name).end()
                        and (" - " in name[match.end():] or name[match.end():].startswith("-")
                             or not is_album_name(name))):
                    # "Aqua", "[1997] Aqua - Aquarium", "Aqua-Aquarium-CD-1997"; not "September (2010)", which is a record
                    return ARTIST_FOLDER

        if not strength and pattern.search(_tidy(file_name)):
            strength = ONE_SONG

    return strength


def get_rarity(num_people):
    """What sharing an artist says about someone, as in the Adamic–Adar index of networks: the fewer people share it,
    the more it says, without a rare one being worth more than several others."""
    return 1 / math.log2(2 + max(num_people, RAREST))


class SimilarPeople:

    def __init__(self):

        self.matches = {}         # username: {like: strength}
        self.artist_people = {}   # like: people who shared it the last time it was searched
        self._days = {}           # username: day they last answered

    @staticmethod
    def get_path():
        return os.path.join(config.data_folder_path, "discover-people.json")

    @staticmethod
    def _get_today():
        return int(time.time() // 86400)

    def load(self):

        if not os.path.exists(encode_path(self.get_path())):
            return

        def read(path):
            with open(encode_path(path), encoding="utf-8") as file_handle:
                data = json.load(file_handle)

            artists = {str(like): int(num_people) for like, num_people in data["artists"].items()}
            people = {str(username): (int(day), {str(like): float(strength) for like, strength in matches.items()})
                      for username, (day, matches) in data["people"].items()}
            return artists, people

        loaded = load_file(self.get_path(), read)

        if loaded is None:
            return

        self.artist_people, people = loaded
        oldest = self._get_today() - KEEP_DAYS

        for username, (day, matches) in people.items():
            if day >= oldest and matches:
                self.matches[username] = matches
                self._days[username] = day

    def save(self):

        self._forget_old()
        data = {
            "artists": self.artist_people,
            "people": {username: (self._days[username], matches) for username, matches in self.matches.items()}
        }
        write_file_and_backup(self.get_path(), lambda file_handle: json.dump(data, file_handle, ensure_ascii=False))

    def _forget_old(self):

        oldest = self._get_today() - KEEP_DAYS

        for username in [username for username, day in self._days.items() if day < oldest]:
            self._forget(username)

        if len(self.matches) > MAX_KEPT_PEOPLE:
            points = self.get_points()

            for username in sorted(points, key=points.get, reverse=True)[MAX_KEPT_PEOPLE:]:
                self._forget(username)

    def _forget(self, username):
        self.matches.pop(username, None)
        self._days.pop(username, None)

    def add(self, username, like, strength):

        matches = self.matches.setdefault(username, {})
        matches[like] = max(strength, matches.get(like, 0))
        self._days[username] = self._get_today()

    def remove_like(self, like):

        for username in [username for username, matches in self.matches.items() if like in matches]:
            del self.matches[username][like]

            if not self.matches[username]:
                self._forget(username)

    def _count_people(self):
        """How many people share each artist: those of its last search, or everyone found since if they're more."""

        num_people = Counter(like for matches in self.matches.values() for like in matches)
        return {like: max(number, self.artist_people.get(like, 0)) for like, number in num_people.items()}

    def get_points(self):
        """{username: points}: each artist of yours they share adds up, more if it's rare and they have its folders."""

        usual = get_rarity(USUAL_PEOPLE)
        rarity = {like: USUAL_POINTS * get_rarity(number) / usual for like, number in self._count_people().items()}
        return {username: sum(strength * rarity[like] for like, strength in matches.items())
                for username, matches in self.matches.items()}

    def get_rarest_first(self):
        """{username: your artists they share, those they have folders of first, and of those the rarest}, for the grey
        line of each row."""

        num_people = self._count_people()
        return {username: sorted(matches, key=lambda like, matches=matches: (-matches[like], num_people[like]))
                for username, matches in self.matches.items()}


def split_joint_artists(names):
    """The names to search: "Gabry Ponte feat. Miani" is Gabry Ponte, "DJ Antoine vs Timati" is both, and "A, B, C" goes
    when you also have one of them alone. The rest stay as they are ("Chase & Status")."""

    keys = {like_key(name) for name in names}
    found = {}

    for name in names:
        name = re.split(r"\s+(?:feat|ft|featuring)\b\.?", name, maxsplit=1, flags=re.IGNORECASE)[0]

        for part in re.split(r"\s+(?:vs|versus)\b\.?\s*", name, flags=re.IGNORECASE):
            part = part.strip()
            pieces = part.split(",")

            if not part or (len(pieces) > 1 and any(like_key(piece) in keys for piece in pieces)):
                continue

            found.setdefault(like_key(part), part)

    return list(found.values())
