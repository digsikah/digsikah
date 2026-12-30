# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The albums and loose songs of "Your collection", and how they are put together."""

import time

from datetime import date
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch

from pynicotine.sdcollectionitems import CollectionItem
from pynicotine.sdcollectionitems import NAME
from pynicotine.sdcollectionitems import GENRES
from pynicotine.sdcollectionitems import EARLIER
from pynicotine.sdcollectionitems import RECENT
from pynicotine.sdcollectionitems import THIS_MONTH
from pynicotine.sdcollectionitems import THIS_WEEK
from pynicotine.sdcollectionitems import YEARS
from pynicotine.sdcollectionitems import arrange_families
from pynicotine.sdcollectionitems import arrange_items
from pynicotine.sdcollectionitems import count_words
from pynicotine.sdcollectionitems import ListItem
from pynicotine.sdcollectionitems import create_album_songs
from pynicotine.sdcollectionitems import create_artist_items
from pynicotine.sdcollectionitems import create_folder_album
from pynicotine.sdcollectionitems import create_items
from pynicotine.sdcollectionitems import create_piles
from pynicotine.sdcollectionitems import find_artist_appearances
from pynicotine.sdcollectionitems import find_artist_music
from pynicotine.sdcollectionitems import find_items
from pynicotine.sdcollectionitems import find_artist_transfers
from pynicotine.sdcollectionitems import find_same_album
from pynicotine.sdcollectionitems import find_same_genre
from pynicotine.sdcollectionitems import format_artist
from pynicotine.sdcollectionitems import get_family_order
from pynicotine.sdcollectionitems import get_song_artists
from pynicotine.sdcollectionitems import list_artists
from pynicotine.sdcollectionitems import pick_artist
from pynicotine.sdcollectionitems import sort_found
from pynicotine.sdcollectionitems import split_guests
from pynicotine.sdcollectionitems import suggest_query
from pynicotine.sdstats import Album
from pynicotine.sdstats import FileTags


def create_albums(*albums):
    """Each one: (artist, title, year, genre)."""

    groups = []
    tags = {}
    dates = {}

    for index, (artist, title, year, genre) in enumerate(albums):
        file_paths = [f"/m/{index}/1.flac", f"/m/{index}/2.flac"]
        groups.append((f"/m/{index}", file_paths))
        dates.update((file_path, index + 1) for file_path in file_paths)
        tags.update((file_path, FileTags(genre, artist, title, None, year)) for file_path in file_paths)

    return create_items(groups, [], tags, dates)[0]


def get_titles(sections):
    return [(section.name, [item.title for item in section.items]) for section in sections]


class CollectionItemsTest(TestCase):

    def test_a_word_with_a_mistake_is_suggested_as_it_is_written(self):

        albums = create_albums(("Beyoncé", "Welcome to the Jungle", 2003, "Pop"), ("Metallica", "Load", 1996, "Metal"),
                               ("Björk", "Post", 1995, "Pop"))
        words = count_words(albums)

        for text, query in (
            ("welcomme", "welcome"),          # one more
            ("wlecome", "welcome"),           # swapped
            ("jungel welcome", "jungle welcome"),
            ("Metalica", "metallica"),
            ("beyonze", "beyoncé"),
            ("metalicca", "metallica"),
            ("lod", None),                    # too short
            ("jungle post", None),            # both are there, but not together
            ("wellcomme metalica", None),     # nor these
            ("xylophone", None)
        ):
            with self.subTest(text=text):
                self.assertEqual(suggest_query(albums, words, text), query)

    def test_artists_of_a_song_only_when_they_say_something_new(self):

        def get(artist, title, album_artist="Mak & Sak", is_compilation=False):
            return get_song_artists(SimpleNamespace(artist=artist, title=title),
                                    SimpleNamespace(artist=album_artist, is_compilation=is_compilation))

        nothing = ("", "")
        self.assertEqual(get("Mak & Sak", "Indecent (feat. Xana)"), nothing)
        self.assertEqual(get("Sak & Mak", "Indecent"), nothing)
        self.assertEqual(get("Mak & Sak, Xana", "Lluitaré (feat. Xana)"), nothing)
        self.assertEqual(get("mak & sak feat. XANA", "Lluitaré (feat. Xana)"), nothing)
        self.assertEqual(get("Mak & Sak, Xana", "Lluitaré"), ("", "Xana"))
        self.assertEqual(get("Mak & Sak, Xana & Ana", "Lluitaré (feat. Xana)"), ("", "Ana"))
        self.assertEqual(get("Mak & Sak, Xana", "Xana"), ("", "Xana"))
        self.assertEqual(get("Mak & Sak, Xana", "Lluitaré - Xana Remix"), nothing)
        self.assertEqual(get("Ana", "Lluitaré (feat. Xana)"), ("Ana", ""))
        self.assertEqual(get("Mak & Ana", "Lluitaré"), ("Mak & Ana", ""))
        self.assertEqual(get(None, "Lluitaré"), nothing)
        self.assertEqual(get("Moby", "Moby - Porcelain", "", is_compilation=True), ("Moby", ""))
        self.assertEqual(get("Moby & Ana", "Porcelain", "Moby", is_compilation=True), ("Moby & Ana", ""))

    def test_guests_are_what_is_left_without_the_main_artist(self):

        for artist, expected in (
            ("Malifeta", ""), ("MALIFETA & Toni S. ZOO", "Toni S. ZOO"), ("Malifeta, Quinto", "Quinto"),
            ("Malifeta feat. Quinto", "Quinto"), ("Malifeta ft Quinto", "Quinto"),
            ("Malifeta (feat. Quinto)", "Quinto"),
            ("Malifeta x Quinto", "Quinto"), ("Malifeta / Quinto", "Quinto"), ("Malifeta/Quinto", "Quinto"),
            ("Malifeta; Quinto", "Quinto"), ("Malifeta & Amadou & Mariam", "Amadou & Mariam"),
            ("Quinto & Malifeta", "Quinto"), ("Ana, Malifeta & Quinto", "Ana, Quinto"),
            ("Malifeta & Ana (feat. Quinto)", "Ana, Quinto"), ("Màlifeta & Ègara (Trio)", "Ègara (Trio)"),
            ("Malifetam & Quinto", None), ("Los Malifeta", None), ("Quinto", None), ("", None), (None, None)
        ):
            self.assertEqual(split_guests(artist, "Malifeta"), expected, artist)

        self.assertEqual(split_guests("Amadou & Mariam feat. Manu Chao", "Amadou & Mariam"), "Manu Chao")
        self.assertIsNone(split_guests("AC/DC", "DC Talk"))
        self.assertIsNone(split_guests("Quinto", ""))

    def test_artists_to_look_for(self):

        def item(title, artist, genre="Dub", num_songs=1, is_song=True, is_compilation=False):
            paths = tuple(f"{title}{num}" for num in range(num_songs))
            return CollectionItem(
                paths, "", title, artist, is_compilation, None, genre, 0, is_song, artist.casefold(), "")

        albums = [item("Dive", "Tycho", "Ambient", 8, False), item("Hits", "Moby", is_compilation=True),
                  item("Fuego", "KOAN Sound & Asa", "Bass", 4, False)]
        songs = [item("Awake", "Tycho"), item("Max Out", "KOAN Sound"), item("80s", "koan sound"), item("Noise", "")]
        song_artists = {1: "KOAN Sound & Asa", 2: "KOAN Sound", 3: "KOAN Sound"}

        self.assertEqual([tuple(artist) for artist in list_artists(albums, songs, song_artists)], [
            ("Tycho", {"Ambient", "Dub"}, ["Dive"], ["Awake"]),
            ("KOAN Sound", {"Bass", "Dub"}, ["Fuego"], ["Max Out", "80s"])])

    def test_artist_of_a_page(self):

        artists = {1: "KOAN Sound", 2: "KOAN Sound", 3: "KOAN Sound & Asa", 4: "Mak & Sak", 5: "Björk", 6: "Moby; Ana"}

        self.assertEqual(pick_artist("KOAN Sound & Asa", artists), "KOAN Sound")
        self.assertEqual(pick_artist("koan sound feat. Someone", artists), "KOAN Sound")
        self.assertEqual(pick_artist("Mak & Sak", artists), "Mak & Sak")
        self.assertEqual(pick_artist("Moby; Ana", artists), "Moby, Ana")
        self.assertEqual(pick_artist("Björk", artists), "Björk")
        self.assertEqual(pick_artist("AC/DC", {}), "AC/DC")

    def test_a_record_with_others_is_of_who_has_more_of_their_own(self):

        def pick(text, alone, num_alone, folders):
            artists = {f"/m/{alone}/{number}.mp3": alone for number in range(num_alone)}
            artists.update({f"/m/{folder}/{number}.mp3": text for folder in folders for number in range(5)})
            return pick_artist(text, artists)

        self.assertEqual(pick("FAENNA & Trozos De Groove", "FAENNA", 2, ["Espabilá"]), "FAENNA")
        self.assertEqual(pick("FAENNA & Trozos De Groove", "FAENNA", 2, ["Espabilá/CD1", "Espabilá/CD2"]), "FAENNA")

        for joiner in (" + ", "+", " x ", " X ", " vs. ", " versus ", " feat. ", ", ", " / ", " meets ", " y ",
                       " and "):
            text = f"Ixindamix{joiner}La Terrorista"
            self.assertEqual(pick(text, "Ixindamix", 2, ["A"]), "Ixindamix", joiner)
            self.assertEqual(split_guests(text, "Ixindamix"), "La Terrorista", joiner)

        self.assertEqual(pick("La Terrorista + Ixindamix", "Ixindamix", 9, ["A"]), "Ixindamix")
        self.assertEqual(pick("Florence and The Machine", "The Machine", 9, ["A"]), "Florence and The Machine")
        self.assertEqual(pick("AC/DC", "AC", 9, ["A"]), "AC/DC")
        # One song says too little, and so do two beside many records
        self.assertEqual(pick("Mak & Sak", "Mak", 1, ["A"]), "Mak & Sak")
        self.assertEqual(pick("Chase & Status", "Chase", 2, ["A", "B"]), "Chase & Status")
        self.assertEqual(pick("Chase & Status", "Status", 3, ["A"]), "Chase & Status")

    def test_music_of_an_artist(self):

        tags = {
            "/m/own/1.flac": FileTags("Dub", "Björk", "Own", None, 1995),
            "/m/both/1.flac": FileTags("Dub", "Bjork & Ana", "Both", None, 2001),
            "/m/mix/1.flac": FileTags("Dub", "Ana", "Mix", None, 2010),
            "/m/mix/2 - Hello.flac": FileTags("Dub", "BJÖRK x Ana", "Mix", None, 2010),
            "/m/mix/3 - Loose.flac": FileTags("Dub", "Björk", "Mix", None, 2010),
            "/m/mix/4.flac": FileTags("Dub", None, "Mix", None, 2010),
            "/m/Loose.flac": FileTags("Dub", "Björk", None, None, 1990),
            "/m/Other.flac": FileTags("Dub", "Björky", None, None, 1990)
        }
        groups = [(folder, [path for path in tags if path.startswith(folder + "/")])
                  for folder in ("/m/own", "/m/both", "/m/mix")]
        albums, songs = create_items(groups, ["/m/Loose.flac", "/m/Other.flac"], tags, {})
        artists = {path: file_tags.artist for path, file_tags in tags.items() if file_tags.artist}

        def find(artist):
            own_albums, own_songs = find_artist_music(artist, albums, songs, artists, {})
            return [album.title for album in own_albums], [(song.title, song.item.title) for song in own_songs]

        # From the first to the latest; the loose song isn't there again for being in the compilation too
        self.assertEqual(find("Björk"), (["Own", "Both"], [("Loose", "Loose"), ("Hello", "Mix")]))
        self.assertEqual(find("Björk & Ana"), (["Both"], []))
        self.assertEqual(find("Nobody"), ([], []))
        self.assertEqual(find(""), ([], []))

    def test_order_of_an_artist(self):
        """From the first to the latest, by title in the same year, and what has no year at the end."""

        years = {"New": 2013, "Zero": None, "b two": 2011, "A two": 2011, "Old": 2007}
        tags = {f"/m/{title}/1.flac": FileTags("Dub", "Orxata", title, None, year) for title, year in years.items()}
        tags.update({f"/v/{title}/{artist}.flac": FileTags("Dub", artist, title, None, year)
                     for title, year in years.items() for artist in ("Orxata", "Ana", "Pau")})
        tags.update({f"/s/{title}.flac": FileTags("Dub", "Orxata", None, None, year) for title, year in years.items()})
        groups = {}

        for path in tags:
            if not path.startswith("/s/"):
                groups.setdefault(path.rpartition("/")[0], []).append(path)

        albums, songs = create_items(list(groups.items()), [path for path in tags if path.startswith("/s/")], tags, {})
        artists = {path: file_tags.artist for path, file_tags in tags.items()}
        own_albums, own_songs = find_artist_music("Orxata", albums, songs, artists, {})
        order = ["Old", "A two", "b two", "New", "Zero"]

        self.assertEqual([album.title for album in own_albums], order)
        self.assertEqual([song.title for song in own_songs if song.item.is_song], order)
        self.assertEqual([album.title for album, _paths in find_artist_appearances("Orxata", albums, artists)], order)

    def test_folder_is_an_album_only_when_everything_in_it_is(self):

        def get(folder_path, *songs):
            tags = {path: FileTags("Drum & Bass", artist, title, None, 2017) for path, artist, title in songs}
            album = create_folder_album(folder_path, sorted(tags), tags)
            return album and (album.title, album.artist, album.is_compilation, album.year, len(album.file_paths))

        tribe = [(f"/m/[2017] Tribe/{number}.flac", "Chase & Status", "Tribe") for number in range(3)]
        self.assertEqual(get("/m/[2017] Tribe", *tribe), ("Tribe", "Chase & Status", False, 2017, 3))
        self.assertEqual(get("/m/[2017] Tribe/", *tribe), ("Tribe", "Chase & Status", False, 2017, 3))
        self.assertIsNone(get("/m", *tribe))  # the folder it's in
        self.assertIsNone(get("/m/[2017] Tribe", *tribe, ("/m/[2017] Tribe/x.flac", "Goldie", "Timeless")))
        self.assertIsNone(get("/m/[2017] Tribe", *tribe, ("/m/[2017] Tribe/x.flac", "Goldie", None)))
        self.assertIsNone(get("/m/a", ("/m/a/1.flac", "A", None), ("/m/a/2.flac", "A", None)))
        self.assertIsNone(create_folder_album("/m/a", ["/m/a/1.flac", "/m/a/2.flac"], {}))

        discs = [(f"/m/New Forms/CD{disc}/{number}.flac", "Roni Size", f"New Forms (Disc {disc})")
                 for disc in (1, 2) for number in range(2)]
        self.assertEqual(get("/m/New Forms", *discs), ("New Forms", "Roni Size", False, 2017, 4))
        self.assertIsNone(get("/m/New Forms/CD1", *discs[:2]))  # both would be called the same

        several = [(f"/m/VA/{number}.flac", artist, "Classics") for number, artist in enumerate("ABC")]
        self.assertEqual(get("/m/VA", *several), ("Classics", "", True, 2017, 3))

    def test_album(self):

        album = create_albums(("Burial", "Untrue", 2007, "Dubstep"))[0]
        self.assertEqual((album.title, album.artist, album.year, album.genre, album.added_at, album.is_song),
                         ("Untrue", "Burial", 2007, "Dubstep", 1, False))

    def test_discs_of_an_album_in_its_title(self):

        tags = {"/m/1.flac": FileTags(album="The Wall (CD 1)", artist="Pink Floyd"),
                "/m/2.flac": FileTags(album="The Wall (CD 2)", artist="Pink Floyd")}
        albums, _songs = create_items([("/m", list(tags))], [], tags, {})
        self.assertEqual([album.title for album in albums], ["The Wall"])

    def test_loose_song_does_not_repeat_its_artist(self):

        tags = {"/m/A, B - Song.flac": FileTags(artist="A; B"), "/m/Nobody.flac": FileTags()}
        _albums, songs = create_items([], list(tags), tags, {})
        self.assertEqual([(song.title, song.artist, song.is_song) for song in songs],
                         [("Song", "A, B", True), ("Nobody", "", True)])

    def test_several_artists_in_a_tag(self):

        for artist, expected in (("A; B", "A, B"), ("A/ B", "A, B"), ("AC/DC", "AC/DC"), (None, "")):
            self.assertEqual(format_artist(artist), expected)

    def test_the_same_album_wherever_it_is(self):

        albums = create_albums(
            ("D12", "World", 2004, None), ("Eurosis", "Mañana", 2001, None), ("A", "Twice", 1, None),
            ("A", "Twice", 2, None))

        def find(title, artist, is_compilation=False):
            return find_same_album(albums, Album(title, artist, is_compilation, ("/d",), "/d/1.flac"))

        self.assertEqual(find("Manana", "EUROSIS").folder_paths, ("/m/1",))
        self.assertIsNone(find("World", "Another"))
        self.assertIsNone(find("World", "", is_compilation=True))
        self.assertIsNone(find("Twice", "A"))

    def test_years_go_by_decades_and_those_without_one_at_the_end(self):

        albums = create_albums(("A", "Old", 1994, ""), ("A", "None", None, ""), ("A", "New", 2009, ""),
                               ("B", "Mid", 2001, ""))
        self.assertEqual(get_titles(arrange_items(albums, YEARS)),
                         [(2000, ["New", "Mid"]), (1990, ["Old"]), (None, ["None"])])

    def test_small_genres_go_together(self):

        albums = create_albums(*(("A", f"Dub {number}", 2000 + number, "Dub") for number in range(3)),
                               ("A", "Jazz", 1990, "Jazz"), ("A", "Rock", 1991, "Rock"))
        self.assertEqual(get_titles(arrange_items(albums, GENRES)),
                         [("Dub", ["Dub 0", "Dub 1", "Dub 2"]), (None, ["Jazz", "Rock"])])

        # Side by side those of the same one, and at the end those without any
        others = create_albums(("A", "1", 2000, "Rock"), ("B", "2", 2000, ""), ("C", "3", 2000, "Èpica"),
                               ("D", "4", 2000, "Rock"))
        self.assertEqual(get_titles(arrange_items(others, GENRES)), [(None, ["3", "1", "4", "2"])])

        # Only one keeps its name
        self.assertEqual([name for name, _titles in get_titles(arrange_items(albums[:4], GENRES))], ["Dub", "Jazz"])

    def test_genres_by_families(self):
        """The same order for albums and artists. In each one, first the genre with more; what has none, at the end."""

        albums = create_albums(("B", "1", 2000, "Punk"), ("A", "2", 2000, "Metal"), ("A", "3", 2000, "Punk"),
                               ("A", "4", 2000, ""), ("A", "5", 2000, "Xyz"), ("A", "6", 2000, "Dub"),
                               ("A", "7", 2000, "Rap"), ("B", "8", 2000, "Rap"))
        order = get_family_order(albums, create_albums(("A", "9", 2000, "Soul"), ("A", "10", 2000, "Dub")))
        self.assertEqual(order, ["rock", "rap", "reggae", "soul"])
        self.assertEqual(get_titles(arrange_families(albums, order)), [
            ("rock", ["3", "1", "2"]), ("rap", ["7", "8"]), ("reggae", ["6"]), (None, ["5"]), ("", ["4"])])

        # Too few of them, and those that nobody knows aren't one more
        self.assertEqual(get_family_order(albums[:2] + albums[3:6], []), [])

    def test_artists_without_case_or_accents(self):

        albums = create_albums(("Zebra", "3", 2000, ""), ("Émile", "2", 2000, ""), ("abba", "1", 2000, ""),
                               (None, "4", 2000, ""))
        self.assertEqual(get_titles(arrange_items(albums, NAME)), [(None, ["1", "2", "3", "4"])])

    def test_transfers_of_an_artist(self):

        transfers = [SimpleNamespace(song=song, artist=artist) for song, artist in (
            ("/m/1.flac", None), ("/old/2.flac", "Mak & Sak"), ("/old/3.flac", "Sak & Mak feat. Xana"),
            ("/old/4.flac", "Makoto"), ("/old/5.flac", None), (None, "Mak & Sak"))]

        # Those you have now, whatever their tags say, and the ones you no longer have. Never a folder
        self.assertEqual([transfer.song for transfer in find_artist_transfers("Mak & Sak", ["/m/1.flac"], transfers)],
                         ["/m/1.flac", "/old/2.flac", "/old/3.flac"])
        self.assertEqual(find_artist_transfers("Someone", [], transfers), [])

    def test_artists_of_the_same_genre(self):

        file_tags = {f"/m/{number}.flac": FileTags(genre, artist, None, None, 2000) for number, (artist, genre) in
                     enumerate((("A", "Dub"), ("B", "Dub"), ("C", "Dub"), ("C", "Dub"), ("D", "Jazz"), ("E", None)))}
        # Not the same title twice, that would be one song
        file_tags = {path: tags._replace(title=path) if hasattr(tags, "title") else tags
                     for path, tags in file_tags.items()}
        albums, songs = create_items([], list(file_tags), file_tags, {})
        artists = create_artist_items(albums, songs, {path: tags.artist for path, tags in file_tags.items()}, {})

        def get(artist):
            return [item.name for item in find_same_genre(artist, artists)]

        self.assertEqual(get("A"), ["C", "B"])
        self.assertEqual(get("a"), ["C", "B"])
        self.assertEqual(get("D"), [])
        self.assertEqual(get("E"), [])
        self.assertEqual(get("Nobody"), [])

    def test_no_same_genre_in_the_ones_that_say_nothing(self):

        for genre, is_shown in (("World", False), ("Folk, World, & Country", False), ("Músiques del món", False),
                                ("Other", False), ("Misc.", False), ("Afro World Beat", True), ("Pop", True)):
            albums = create_albums(("A", "One", 2000, genre), ("B", "Two", 2001, genre))
            artists = create_artist_items(albums, [], {}, {})

            with self.subTest(genre=genre):
                self.assertEqual([item.name for item in find_same_genre("A", artists)], ["B"] if is_shown else [])

    def test_artist_items_count_as_their_pages(self):

        tags = {"/m/1/1.flac": "A feat. B", "/m/1/2.flac": "A", "/m/2/1.flac": "Mak & Sak", "/m/3/1.flac": "C",
                "/m/3/2.flac": "b", "/m/x.flac": "B", "/m/y.flac": "A x B", "/m/z.flac": "!!!", "/m/w.flac": "Mak",
                "/m/v.flac": "The Band and B", "/m/u.flac": "Émile"}
        file_tags = {path: FileTags("Dub", artist, path.split("/")[2] if path.count("/") > 2 else None, None, 2000)
                     for path, artist in tags.items()}
        groups = [(f"/m/{number}", [path for path in tags if path.startswith(f"/m/{number}/")])
                  for number in range(1, 4)]
        albums, songs = create_items(groups, [path for path in tags if path.count("/") == 2], file_tags,
                                     {"/m/y.flac": 5})
        items = create_artist_items(albums, songs, tags, {})
        self.assertIn("B", [item.name.upper() for item in items])
        self.assertIn("!!!", [item.name for item in items])

        for item in items:
            own_albums, own_songs = find_artist_music(item.name, albums, songs, tags, {})
            self.assertEqual((item.num_albums, item.num_songs), (len(own_albums), len(own_songs)), item.name)

        self.assertEqual([item.name for item in items][-1], "The Band and B")
        self.assertEqual(max(items, key=lambda item: item.added_at).added_at, 5)

    def test_the_latest_first(self):

        albums = create_albums(("A", "First", 2000, ""), ("A", "Last", 1990, ""))
        self.assertEqual(get_titles(arrange_items(albums, RECENT)), [(None, ["Last", "First"])])

        # Sunday, 20 December 2026: the week began on Monday 14
        today = date(2026, 12, 20)
        days = {"Today": today, "Monday": date(2026, 12, 14), "Sunday": date(2026, 12, 13),
                "First day": date(2026, 12, 1),
                "November": date(2026, 11, 30), "Unknown": None}
        albums = [item._replace(added_at=time.mktime(days[item.title].timetuple()) if days[item.title] else 0)
                  for item in create_albums(*(("A", title, 2000, "") for title in days))]

        with patch("pynicotine.sdcollectionitems.date", Mock(today=lambda: today)):
            self.assertEqual(get_titles(arrange_items(albums, RECENT)), [
                (THIS_WEEK, ["Today", "Monday"]), (THIS_MONTH, ["Sunday", "First day"]),
                (EARLIER, ["November", "Unknown"])])
            self.assertEqual(get_titles(arrange_items(albums, RECENT, is_flat=True)), [(None, list(days))])
            self.assertEqual(get_titles(arrange_items(albums[:2], RECENT)), [(None, ["Today", "Monday"])])

    def test_find(self):

        albums = create_albums(("Björk", "Homogenic", 1997, "Electronic"), ("Burial", "Untrue", 2007, "Dubstep"))

        for text, expected in (("bjork 1997", ["Homogenic"]), ("DUBSTEP", ["Untrue"]), ("bjork untrue", []),
                               (" ", ["Homogenic", "Untrue"])):
            self.assertEqual([item.title for item in find_items(albums, text)], expected)

        self.assertEqual(get_titles(arrange_items(albums, YEARS, is_flat=True)), [(None, ["Untrue", "Homogenic"])])

    def test_find_with_any_apostrophe(self):

        albums = create_albums(("Gigi D’Agostino", "L'Amour Toujours", 1999, ""))

        for text in ("d'agostino", "D’AGOSTINO", "l’amour"):
            self.assertEqual(len(find_items(albums, text)), 1, text)

    def test_find_the_compilations_by_what_they_are_called(self):
        """However it's written, with other words or not, and before what only has those letters."""

        tags = {}

        for title, artist, genre in (("Vanilla", "A", "House"), ("Hits", None, "House"), ("Nova", "B", "Dub"),
                                     ("Riddims", None, "Dub"), ("Variations", "C", "Jazz")):
            for number in range(3):
                tags[f"/{title}/{number}.flac"] = FileTags(genre, artist or f"Artist {title} {number}", title)

        albums, _songs = create_items(
            [(f"/{title}", [path for path in tags if path.startswith(f"/{title}/")])
             for title in ("Vanilla", "Hits", "Nova", "Riddims", "Variations")], [], tags, {})

        def find(text):
            return [item.title for item in sort_found({"albums": find_items(albums, text)}, text)["albums"]]

        self.assertEqual([item.title for item in albums if item.is_compilation], ["Hits", "Riddims"])

        for text in ("VA", "va", "V.A.", "v.a", " Various Artists ", "Diversos artistes", "varios artistas"):
            with self.subTest(text):
                self.assertEqual(find(text)[:2], ["Hits", "Riddims"])

        self.assertEqual(find("V.A."), ["Hits", "Riddims"])
        self.assertEqual(find("VA house"), ["Hits"])
        self.assertEqual(find("dub v.a."), ["Riddims"])
        self.assertEqual(find("vari"), ["Variations", "Hits", "Riddims"])
        self.assertEqual(find("van"), ["Vanilla"])
        self.assertEqual(find("art"), [])

    def test_songs_inside_the_albums(self):

        file_tags = {"/m/Own/01 - Walk This Land.flac": FileTags("Jungle", "E-Z Rollers", "Own", None, 1999),
                     "/m/Own/02 - Hang On.flac": FileTags("Jungle", None, "Own", "E-Z Rollers", 1999)}
        albums, _songs = create_items([("/m/Own", list(file_tags))], [], file_tags, {})
        songs = create_album_songs(albums, {path: tags.artist for path, tags in file_tags.items() if tags.artist}, {})

        self.assertEqual([(song.title, song.album_title, song.is_song, song.file_paths) for song in songs], [
            ("Walk This Land", "Own", True, ("/m/Own/01 - Walk This Land.flac",)),
            ("Hang On", "Own", True, ("/m/Own/02 - Hang On.flac",))])
        self.assertEqual({song.artist for song in songs}, {albums[0].artist})
        self.assertEqual([song.title for song in find_items(songs, "this walk")], ["Walk This Land"])
        self.assertEqual({song.key for song in songs} & {album.key for album in albums}, set())

    def test_best_found_first(self):

        def sort(albums, text):
            return [item.title for item in sort_found({"albums": find_items(albums, text)}, text)["albums"]]

        albums = create_albums(
            ("Artist", "Chateau", 1990, "Hot"), ("Hot Band", "Other", 1991, ""), ("Artist", "Shot To", 1992, ""),
            ("Artist", "Very Hot To", 1993, ""), ("Artist", "Hot Together", 1994, ""))

        self.assertEqual(sort(albums, "hot to"), ["Very Hot To", "Hot Together", "Shot To"])
        self.assertEqual(sort(albums, "hot"), ["Hot Together", "Other", "Very Hot To", "Shot To"])

        # Whole words before those that only start with it
        ska = create_albums(*(("Artist", title, 1990, "") for title in (
            "Skank In The Air", "Big Skank", "Klub Ska", "Ska Dub", "Ska")))
        self.assertEqual(sort(ska, "ska"), ["Ska", "Ska Dub", "Klub Ska", "Skank In The Air", "Big Skank"])

        # Your lists are found together with all the rest
        found = {"albums": ska, "lists": [ListItem("Ska forever", "", 1, (), ()), ListItem("Skate", "", 2, (), ())]}
        self.assertEqual([item.title for item in sort_found(found, "ska")["lists"]], ["Ska forever", "Skate"])

        # In brackets, after all of them
        ska = create_albums(*(("Artist", title, 1990, "") for title in ("Hey (Ska Remix)", "Big Skank", "Ska (Live)")))
        self.assertEqual(sort(ska, "ska"), ["Ska (Live)", "Big Skank", "Hey (Ska Remix)"])

        # All those of who you typed, from the first one to the last, also the one with their name
        ska = create_albums(("Ska-P", "Gozos", 2008, ""), ("Ska-P", "Ska-P", 1994, ""), ("Ska-P", "Eurosis", 1998, ""))
        self.assertEqual(sort(ska, "ska-p"), ["Ska-P", "Eurosis", "Gozos"])
        self.assertEqual(sort(ska, "sk"), ["Ska-P", "Eurosis", "Gozos"])

        # By the genre or the year, only when no name has it
        self.assertEqual(sort(albums, "1990"), ["Chateau"])
        self.assertEqual(sort(albums, "hot 1990"), ["Chateau"])

    def test_piles_of_loose_songs(self):

        file_tags = {f"/m/{number}.flac": FileTags(genre, artist, None, None, year)
                     for number, (artist, genre, year) in enumerate((
                         ("A", "Dub", 1991), ("A", "Dub", 1995), ("B", "Dub", 2001), ("C", "Jazz", 1999),
                         ("D", None, None)))}
        _albums, songs = create_items([], list(file_tags), file_tags, {})

        def get_piles(grouping, items=None):
            return create_piles(songs if items is None else items, grouping, lambda name, _items: str(name))

        self.assertEqual([(pile.title, len(pile.songs)) for pile in get_piles(GENRES)], [("Dub", 3), ("None", 2)])
        self.assertEqual([(pile.title, len(pile.file_paths)) for pile in get_piles(YEARS)],
                         [("2000", 1), ("1990", 3), ("None", 1)])

        # Its cover: one of each artist before another one by the same
        dub = get_piles(GENRES)[0]
        self.assertEqual([song.artist for song in dub.cover_songs], ["A", "B", "A"])
        self.assertIn(dub.file_path, dub.file_paths)

        # By date they are a list, and so are those that would all be in one pile
        self.assertEqual(get_piles(RECENT), [])
        self.assertEqual(get_piles(GENRES, songs[:3]), [])
        self.assertEqual(get_piles(GENRES, []), [])

    def test_where_an_artist_appears(self):

        tags = {"/m/1/1.flac": "A", "/m/2/1.flac": "A", "/m/2/2.flac": "B", "/m/2/3.flac": "C feat. A",
                "/m/3/1.flac": "D", "/m/3/2.flac": "D & A", "/m/3/3.flac": "D", "/m/x.flac": "A"}
        file_tags = {path: FileTags("Dub", artist, path.split("/")[2] if path.count("/") > 2 else None, None, 2000)
                     for path, artist in tags.items()}
        groups = [(f"/m/{number}", [path for path in tags if path.startswith(f"/m/{number}/")])
                  for number in range(1, 4)]
        albums, _songs = create_items(groups, ["/m/x.flac"], file_tags, {})

        # A compilation and an album of someone else, never their own one
        self.assertEqual([(album.title, paths) for album, paths in find_artist_appearances("A", albums, tags)],
                         [("2", ["/m/2/1.flac", "/m/2/3.flac"]), ("3", ["/m/3/2.flac"])])
        self.assertEqual(find_artist_appearances("D", albums, tags), [])

    def test_the_name_of_an_artist_as_most_songs_say_it(self):

        artists = {f"/m/{number}.mp3": name for number, name in enumerate(
            ["Björk", "Björk", "björk", "Bjork", "BJÖRK", "moby", "Moby", "MOBY", "MØ"])}

        for name in ("björk", "BJÖRK", "Bjork"):
            self.assertEqual(pick_artist(name, artists), "Björk")

        # As many of each
        self.assertEqual(pick_artist("moby", artists), "Moby")
        self.assertEqual(pick_artist("MØ", artists), "MØ")
        self.assertEqual(pick_artist("k.d. lang", {}), "k.d. lang")

    def test_signs_before_a_name(self):

        names = ("Zed", "(Sandy) Alex G", "...And You Will Know Us", "Salt", "¥€$", "Abba", "“Weird Al” Yankovic")
        albums = create_albums(*((name, "Title", 2000, "Pop") for name in names))
        items = arrange_items(albums, NAME)[0].items

        # Beside the letter that each one is found with
        self.assertEqual([item.artist for item in items], [
            "¥€$", "Abba", "...And You Will Know Us", "Salt", "(Sandy) Alex G", "“Weird Al” Yankovic", "Zed"])

    def test_songs_are_called_as_their_tags_say(self):

        tags = {"/m/Mix/pista07.mp3": FileTags("Pop", "Jeff", "Mix", None, 1994, "Hallelujah"),
                "/m/Mix/pista08.mp3": FileTags("Pop", "Ana", "Mix", None, 1994, "Track 08"),
                "/m/x1.mp3": FileTags("Pop", "Jeff", None, None, 1994, "Lover - Live"),
                "/m/x2.mp3": FileTags("Pop", "Jeff", None, None, 1995, "Hallelujah")}
        artists = {path: file_tags.artist for path, file_tags in tags.items()}
        titles = {path: file_tags.title for path, file_tags in tags.items()}
        albums, songs = create_items([("/m/Mix", list(tags)[:2])], list(tags)[2:], tags, {})

        self.assertEqual([song.title for song in songs], ["Lover - Live", "Hallelujah"])
        inside = create_album_songs(albums, artists, titles)
        self.assertEqual([song.title for song in inside], ["Hallelujah", "pista08"])
        self.assertEqual(len(find_items(songs + inside, "hallelujah")), 2)

        # The same song, loose and in the compilation, once: also in the number under their name
        _own_albums, own_songs = find_artist_music("Jeff", albums, songs, artists, titles)
        self.assertEqual(sorted(song.title for song in own_songs), ["Hallelujah", "Lover - Live"])
        jeff = next(item for item in create_artist_items(albums, songs, artists, titles) if item.name == "Jeff")
        self.assertEqual(jeff.num_songs, 2)
