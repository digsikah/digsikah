# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Photos of an artist: always of the right one, the most known first, and nothing odd from the internet. The network is
replaced by a fake one here."""

import json
import os
import tempfile

from unittest import TestCase
from unittest.mock import Mock
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import unquote

from pynicotine import sdartistsearch
from pynicotine.sdartistpicture import FOUND_PATH
from pynicotine.sdartistpicture import SKIPPED
from pynicotine.sdartistpicture import UNSEEN
from pynicotine.sdartistpicture import ArtistPicture
from pynicotine.sdartistpicture import add_to_list
from pynicotine.sdartistpicture import clear_list
from pynicotine.sdartistpicture import read_list
from pynicotine.sdcollectionitems import ArtistTitles
from pynicotine.sdcovers import FOUND
from pynicotine.sdcovers import NO_CONNECTION
from pynicotine.sdcovers import NOT_FOUND
from pynicotine.sdcovers import REQUEST_LIMITS
from pynicotine.sdcovers import Covers
from pynicotine.sdcovers import NoConnectionError

ARTIST_ID = "1a2b3c4d-0000-4000-8000-000000000001"
OTHER_ID = "1a2b3c4d-0000-4000-8000-000000000002"


def _image(side=600):
    """As little as a JPEG can say: its size."""
    return b"\xff\xd8\xff\xc0\x00\x11\x08" + side.to_bytes(2, "big") * 2 + b"\x03" + bytes(9)


def _releases(*items):
    return {"release-groups": [
        {"title": title, "artist-credit": [{"name": name, "artist": {"id": artist_id, "name": name}}]}
        for title, name, artist_id in items]}


def _artists(*items):
    return {"artists": [{"name": name, "id": artist_id, "score": 100} for name, artist_id in items]}


def _page(name, num_uses=0, width=2000, height=1500, mime="image/jpeg"):

    return {"title": f"File:{name}", "globalusage": [{}] * num_uses, "imageinfo": [{
        "width": width, "height": height, "mime": mime, "thumburl": f"https://thumb.wikimedia.org/{name}?utm=1",
        "extmetadata": {"Artist": {"value": "<a href='x'>Ann &amp; Co</a>"}, "LicenseShortName": {"value": "CC BY 3.0"}}
    }]}


class _Internet:
    """answers: {part of the address: what it answers}"""

    def __init__(self, answers):
        self.answers = answers
        self.urls = []

    def __call__(self, url, *_args):

        self.urls.append(unquote(url))

        for part, answer in self.answers.items():
            if part in unquote(url):
                return answer if answer is None or isinstance(answer, bytes) else json.dumps(answer).encode()

        return _image() if url.endswith(".jpg") else None


class ArtistSearchTest(TestCase):

    def test_same_name_told_by_what_you_have(self):

        fetch = _Internet({
            "release-group": _releases(("Boris", "Someone", OTHER_ID), ("Pink", "Boris", ARTIST_ID)),
            "/artist/": _artists(("Boris", OTHER_ID), ("Boris", ARTIST_ID))})

        self.assertEqual(sdartistsearch.find_artist_id("boris", ["PINK"], [], fetch), ARTIST_ID)
        self.assertEqual(len(fetch.urls), 1)

        # Whatever the edition is, in your files or there
        for title in ("Pink (Special Edition) [CD 1]", "Pink [2005]", "Pink"):
            fetch.urls.clear()
            self.assertEqual(sdartistsearch.find_artist_id("Boris", [title], [], fetch), ARTIST_ID)
            self.assertIn('(releasegroup:"Pink")', fetch.urls[0])

    def test_song_tells_who_it_is(self):

        fetch = _Internet({"recording/": {"recordings": _releases(("Santé", "Stromae", ARTIST_ID))["release-groups"]}})
        self.assertEqual(sdartistsearch.find_artist_id("Stromae", [], ["Santé"], fetch), ARTIST_ID)

    def test_in_doubt_nobody(self):

        two = _Internet({"/artist/": _artists(("Boris", OTHER_ID), ("Boris", ARTIST_ID))})
        self.assertIsNone(sdartistsearch.find_artist_id("Boris", ["Pink"], [], two))

        other = _Internet({"/artist/": _artists(("Boris Brejcha", OTHER_ID))})
        self.assertIsNone(sdartistsearch.find_artist_id("Boris", [], [], other))

        one = _Internet({"/artist/": _artists(("Boris", ARTIST_ID), ("Boris Brejcha", OTHER_ID))})
        self.assertEqual(sdartistsearch.find_artist_id("Boris", [], [], one), ARTIST_ID)

        odd = _Internet({"/artist/": _artists(("Boris", "../../x"))})
        self.assertIsNone(sdartistsearch.find_artist_id("Boris", [], [], odd))
        self.assertIsNone(sdartistsearch.find_artist_id("—", [], [], odd))

    def _find(self, answers):

        fetch = _Internet({"/artist/": _artists(("Manel", ARTIST_ID)), **answers})
        return [photo.credit + "|" + url for photo, url in zip(
            sdartistsearch.find_photos("Manel", [], [], fetch, fetch)[0],
            [url for url in fetch.urls if url.endswith(".jpg") and "api.php" not in url])]

    def test_most_known_first(self):

        claim = {"rank": "normal", "mainsnak": {"datavalue": {"value": "main.jpg"}}}
        category = {"rank": "normal", "mainsnak": {"datavalue": {"value": "Manel (band)"}}}
        photos = self._find({
            "artist-mb.php": {"artists": [{
                "strMusicBrainzID": ARTIST_ID, "strArtistThumb": "https://r2.theaudiodb.com/thumb.jpg",
                "strArtistFanart": "https://r2.theaudiodb.com/fanart.jpg",
                "strArtistFanart2": "http://r2.theaudiodb.com/plain.jpg",
                "strArtistFanart3": "https://evil.com/theaudiodb.com.jpg",
                "strArtistLogo": "https://r2.theaudiodb.com/logo.jpg"}]},
            "haswbstatement": {"query": {"search": [{"title": "Q1"}]}},
            "wbgetentities": {"entities": {"Q1": {"claims": {"P18": [claim], "P373": [category]}}}},
            "titles=File:main.jpg": {"query": {"pages": {"1": _page("main.jpg", 12)}}},
            "Category:Manel (band)": {"query": {"pages": dict(enumerate((
                _page("audience.jpg"), _page("some.jpg", 2), _page("many.jpg", 9), _page("main.jpg", 12),
                _page("logo.png", 5, mime="image/png"), _page("tiny.jpg", 5, 200, 200),
                _page("banner.jpg", 5, 3000, 400))))}}})

        credit = "Ann & Co · CC BY 3.0 · Wikimedia Commons"
        self.assertEqual(photos, [
            "TheAudioDB|https://r2.theaudiodb.com/thumb.jpg", f"{credit}|https://thumb.wikimedia.org/main.jpg",
            "TheAudioDB|https://r2.theaudiodb.com/fanart.jpg", "TheAudioDB|https://r2.theaudiodb.com/plain.jpg",
            f"{credit}|https://thumb.wikimedia.org/many.jpg",
            f"{credit}|https://thumb.wikimedia.org/some.jpg"])

    def test_newest_first(self):
        """After the main one, that is only another one if it's a much newer portrait."""
        # pylint: disable=protected-access

        def fan(url):
            return sdartistsearch._FoundPhoto(url, "", sdartistsearch._get_upload_year(url))

        old, new, unknown = [
            fan(url) for url in ("a/xqqwty1395141888.jpg", "a/nwt4s91631889402.jpg", "a/pla-50db5c1aa0ad0.jpg")]
        self.assertEqual([photo.year for photo in (old, new, unknown)], [2014, 2021, 0])

        def page(width, height, date):
            page = _page("main.jpg", 0, width, height)
            page["imageinfo"][0]["extmetadata"]["DateTimeOriginal"] = {"value": date}
            return sdartistsearch._read_pages(json.dumps({"query": {"pages": {"1": page}}}))[0][2]

        concert = page(2000, 1500, "<span>11 October 2023</span>")
        portrait = page(1500, 2000, "2023-10-11 20:15:02")
        self.assertEqual((concert.year, portrait.year), (2023, 2023))

        for main, expected in ((concert, [old, concert, new, unknown]), (portrait, [portrait, old, new, unknown])):
            self.assertEqual(sdartistsearch._sort_photos([old, unknown, new], [main], []), expected)

        self.assertEqual(sdartistsearch._sort_photos([new], [portrait], [old]), [new, portrait, old])

    def test_only_photos_of_that_artist_and_that_open(self):

        def answer(artist_id):
            return {"artist-mb.php": {"artists": [
                {"strMusicBrainzID": artist_id, "strArtistThumb": "https://r2.theaudiodb.com/thumb.jpg"}]}}

        self.assertEqual(len(self._find(answer(ARTIST_ID))), 1)
        self.assertEqual(self._find(answer(OTHER_ID)), [])
        self.assertEqual(self._find({**answer(ARTIST_ID), "thumb.jpg": b"<html>"}), [])
        self.assertEqual(self._find({**answer(ARTIST_ID), "thumb.jpg": _image(100)}), [])
        self.assertEqual(self._find({"artist-mb.php": b"[1]", "haswbstatement": b"<html>"}), [])

    def test_their_pages(self):

        def link(url, kind="social network", ended=False):
            return {"type": kind, "ended": ended, "url": {"resource": url}}

        fetch = _Internet({
            "inc=url-rels": {"relations": [
                link("https://www.youtube.com/manel"), link("http://manel.bandcamp.com/"),
                link("https://manel.bandcamp.com/music"), link("https://soundcloud.com/old", ended=True),
                link("https://evilinstagram.com/manel"), link("file://instagram.com/x"), link(None),
                link("https://www.wikidata.org/wiki/Q42", "wikidata")]},
            "/artist/": _artists(("Manel", ARTIST_ID))})
        all_details = []
        photos, pages, _is_complete = sdartistsearch.find_photos("Manel", [], [], fetch, fetch, all_details.append)

        self.assertEqual(photos, [])
        self.assertEqual([list(details) for details in all_details], [["relations"]])  # where they are from comes along
        self.assertEqual(pages, (
            ("Bandcamp", "https://manel.bandcamp.com/"), ("YouTube", "https://www.youtube.com/manel")))
        # Known already: Wikidata isn't asked who it is
        self.assertFalse(any("haswbstatement" in url for url in fetch.urls))
        self.assertTrue(any("ids=Q42" in url for url in fetch.urls))

    def test_main_one(self):
        """When nobody chooses: only the main one, and large."""

        def find(answers):
            answers = _Internet(answers)
            photo = sdartistsearch.find_main_photo(ARTIST_ID, answers)
            return photo and photo.credit, answers.urls

        audiodb = {"artist-mb.php": {"artists": [{
            "strMusicBrainzID": ARTIST_ID, "strArtistThumb": "https://r2.theaudiodb.com/thumb.jpg",
            "strArtistFanart": "https://r2.theaudiodb.com/fanart.jpg"}]}}

        found, urls = find(audiodb)
        self.assertEqual((found, len(urls)), ("TheAudioDB", 2))
        self.assertEqual(find({"thumb.jpg": _image(400), **audiodb})[0], None)
        self.assertEqual(find({"artist-mb.php": {"artists": None}})[0], None)

        with self.assertRaises(NoConnectionError):
            sdartistsearch.find_main_photo(ARTIST_ID, Mock(side_effect=NoConnectionError))

    def test_main_ones_of_wikipedia(self):
        """All in three requests, each for whom it is."""

        def entity(artist_id, name):
            return {"claims": {prop: [{"rank": "normal", "mainsnak": {"datavalue": {"value": value}}}]
                               for prop, value in (("P434", artist_id), ("P18", name)) if value}}

        internet = _Internet({
            "haswbstatement": {"query": {"search": [{"title": title} for title in ("Q1", "Q2", "Q3", "x")]}},
            "wbgetentities": {"entities": {
                "Q1": entity(OTHER_ID, "Other.jpg"), "Q2": entity(ARTIST_ID, "One.jpg"), "Q3": entity("else", "No.jpg")
            }},
            "titles=": {"query": {"pages": {"1": _page("One.jpg"), "2": _page("Other.jpg", mime="image/svg+xml")}}}})
        found = sdartistsearch.find_main_links([ARTIST_ID, OTHER_ID], internet)

        self.assertEqual({artist_id: link.url for artist_id, link in found.items()},
                         {ARTIST_ID: "https://thumb.wikimedia.org/One.jpg"})
        self.assertEqual(len(internet.urls), 3)
        self.assertIn(f"P434={ARTIST_ID}|P434={OTHER_ID}", internet.urls[0])
        self.assertIn("ids=Q1|Q2|Q3", internet.urls[1])
        self.assertTrue(internet.urls[2].endswith("titles=File:Other.jpg|File:One.jpg"))

        self.assertEqual(sdartistsearch.find_main_links([ARTIST_ID], _Internet({})), {})

        # Its way to say that it's too busy
        with self.assertRaises(NoConnectionError):
            sdartistsearch.find_main_links([ARTIST_ID], _Internet({"haswbstatement": {"error": {"code": "busy"}}}))

    @staticmethod
    def _identify(artists, fetch_slowly):

        results, places = [], {}

        with (patch("pynicotine.sdartistsearch.core") as core, patch("pynicotine.sdartistsearch.events") as events,
                patch("pynicotine.sdartistsearch.sdartistplaces.save",
                      lambda name, details, *_args: places.update({name: details.get("country")}))):
            core.covers.add_job = lambda function, *args: function(*args)
            core.covers.fetch_slowly = fetch_slowly
            events.invoke_main_thread = lambda function, *args: function(*args)
            sdartistsearch.identify(
                [ArtistTitles(name, set(), albums, songs) for name, albums, songs in artists],
                results.append, lambda: True)

        return results[0], places

    def test_many_at_once(self):
        """In as few requests as possible, only those who surely made what you have, and where they are from."""

        internet = _Internet({
            "release-group": _releases(("Pink", "Boris", ARTIST_ID), ("Bangarang", "Skrillex", OTHER_ID)),
            "/artist/": {"artists": [{"id": ARTIST_ID, "country": "JP"}, {"id": "other", "country": "US"}]}})
        ids, places = self._identify(
            [("Boris", ["Pink"], []), ("Skrillex", ["Bangarang EP"], []), ("Manel", ["Pink"], []),
             ("—", ["Pink"], [])], internet)
        self.assertEqual(ids, {"Boris": ARTIST_ID, "Skrillex": OTHER_ID})
        self.assertEqual(places, {"Boris": "JP"})
        self.assertEqual(len(internet.urls), 3)
        self.assertIn('artist:"Manel" OR alias:"Manel"', internet.urls[1])
        self.assertIn(f"arid:({ARTIST_ID} OR {OTHER_ID})", internet.urls[2])
        self.assertEqual(self._identify([("Boris", ["Pink"], [])], Mock(side_effect=NoConnectionError)),
                         (NO_CONNECTION, {}))

    def test_only_where_they_are_from(self):

        def search(internet):

            answers, places = [], {}

            with (patch("pynicotine.sdartistsearch.core") as core, patch("pynicotine.sdartistsearch.events") as events,
                    patch("pynicotine.sdartistsearch.sdartistplaces.save",
                          lambda name, details, *_args: places.update({name: details.get("country")}))):
                core.covers.add_job = lambda function, *args: function(*args)
                core.covers.fetch_slowly = internet
                events.invoke_main_thread = lambda function, *args: function(*args)
                sdartistsearch.search_places(
                    [ArtistTitles("Boris", set(), ["Pink"], [])], answers.append, lambda: True)

            return answers, places

        known = {"release-group": _releases(("Pink", "Boris", ARTIST_ID)),
                 "/artist/": {"artists": [{"id": ARTIST_ID, "country": "JP"}]}}
        self.assertEqual(search(_Internet(known)), ([True], {"Boris": "JP"}))
        self.assertEqual(search(_Internet({})), ([True], {}))

        # Only the city is known: the country where it is
        city = {**known, "/artist/": {"artists": [{"id": ARTIST_ID, "area": {"id": OTHER_ID, "type": "City"}}]}}
        self.addCleanup(sdartistsearch.sdartistplaces._area_countries.clear)  # pylint: disable=protected-access
        internet = _Internet({**city, "/area/": {"areas": [{"id": OTHER_ID, "iso-3166-2-codes": ["JP-13"]}]}})
        self.assertEqual(search(internet), ([True], {"Boris": "JP"}))
        self.assertTrue(internet.urls[-1].endswith(f"aid:({OTHER_ID})&fmt=json&limit=100"))
        self.assertEqual(search(Mock(side_effect=NoConnectionError)), ([NO_CONNECTION], {}))

    def test_known_by_name(self):
        """When there's no title like yours: the only one called this, or who is known much more than the others."""

        def artist(name, artist_id, *tags, alias=None):
            return {"name": name, "id": artist_id, "tags": [{"name": tag} for tag in tags],
                    "aliases": [{"name": alias}] if alias else []}

        def find(name, genres, *items):
            return sdartistsearch.find_artist_ids(
                [ArtistTitles(name, genres, ["Another title"], [])], _Internet({"/artist/": {"artists": items}}))

        known = artist("Black Eyed Peas", ARTIST_ID, "hip hop", "pop", "dance-pop")
        unknown = artist("The Black Eyed Peas", OTHER_ID)
        name = "The Black Eyed Peas"

        self.assertEqual(find(name, set(), known), {name: ARTIST_ID})
        self.assertEqual(find("BEP", set(), artist("Black Eyed Peas", ARTIST_ID, alias="BEP")), {"BEP": ARTIST_ID})
        self.assertEqual(find("Black", set(), known), {})
        self.assertEqual(find(name, {"Hip-Hop"}, unknown, known), {name: ARTIST_ID})
        self.assertEqual(find(name, {"Techno", None}, unknown, known), {})
        self.assertEqual(find(name, {"Pop"}, artist(name, OTHER_ID, "pop"), known), {name: ARTIST_ID})
        self.assertEqual(find(name, {"Pop"}, artist(name, OTHER_ID, "pop", "rock"), known), {})

        # When you see who it is, the genre doesn't matter
        self.assertEqual(sdartistsearch.find_artist_id(
            name, [], [], _Internet({"/artist/": {"artists": [unknown, known]}})), ARTIST_ID)

    def test_no_room_for_all(self):
        """One with many songs doesn't hide the others, nor one that can't be asked for."""

        songs = {"Many": ARTIST_ID, "Few": OTHER_ID}
        urls = []

        def fetch(url, *_args):

            url = unquote(url)
            urls.append(url)

            if "/artist/" in url or "Odd" in url:
                return None

            asked = [name for name in songs if f'artist:"{name}"' in url]
            answer = _releases(*(("Song", name, songs[name]) for name in asked[:1]))["release-groups"]
            return json.dumps({"count": 150 if len(asked) > 1 else 1, "recordings": answer}).encode()

        artists = [(name, [], ["Song"]) for name in ("Many", "Few", "Odd")]
        self.assertEqual(self._identify(artists, fetch)[0], songs)

        # Too long for one address
        urls.clear()

        with patch("pynicotine.sdartistsearch.MAX_QUERY", 60):
            self.assertEqual(self._identify(artists[:2], fetch)[0], songs)

        self.assertEqual(len([url for url in urls if "Many" in url and "Few" in url]), 0)

    def _search(self, fetch_slowly, fetch):

        results = []

        with (patch("pynicotine.sdartistsearch.core") as core, patch("pynicotine.sdartistsearch.events") as events):
            core.covers.add_job = lambda function, *args: function(*args)
            core.covers.fetch_slowly, core.covers.fetch = fetch_slowly, fetch
            events.invoke_main_thread = lambda function, *args: function(*args)
            sdartistsearch.search("Manel", [], [], results.append)

        return results[0].status

    def test_how_it_ends(self):

        known = _Internet({"/artist/": _artists(("Manel", ARTIST_ID))})
        photos = _Internet({"artist-mb.php": {"artists": [
            {"strMusicBrainzID": ARTIST_ID, "strArtistThumb": "https://r2.theaudiodb.com/thumb.jpg"}]}})

        self.assertEqual(self._search(known, photos), FOUND)
        self.assertEqual(self._search(known, _Internet({"artist-mb.php": {"artists": None}})), NOT_FOUND)
        self.assertEqual(self._search(_Internet({}), photos), NOT_FOUND)
        self.assertEqual(self._search(known, Mock(side_effect=NoConnectionError)), NO_CONNECTION)
        self.assertEqual(self._search(Mock(side_effect=NoConnectionError), photos), NO_CONNECTION)

    def test_one_that_does_not_answer(self):
        """It isn't the same as having none, and the photos of the others are still good."""

        known = _Internet({"/artist/": _artists(("Manel", ARTIST_ID))})
        thumb = {"artists": [{"strMusicBrainzID": ARTIST_ID, "strArtistThumb": "https://r2.theaudiodb.com/thumb.jpg"}]}

        for down, others, expected in (
            ("wikidata", {"artist-mb.php": thumb}, FOUND), ("wikidata", {}, NO_CONNECTION),
            ("artist-mb.php", {}, NO_CONNECTION), ("thumb.jpg", {"artist-mb.php": thumb}, NO_CONNECTION),
            ("nobody", {}, NOT_FOUND)
        ):
            internet = _Internet(others)

            def fetch(url, *_args, down=down, internet=internet):
                if down in url:
                    raise NoConnectionError
                return internet(url)

            self.assertEqual(self._search(known, fetch), expected, down)

    def test_nothing_else_is_sent_once_stopped(self):

        fetch = _Internet({"/artist/": _artists(("Manel", ARTIST_ID))})
        callback = Mock()

        for num_requests in range(3):
            fetch.urls.clear()

            with patch("pynicotine.sdartistsearch.core") as core, patch("pynicotine.sdartistsearch.events"):
                core.covers.add_job = lambda function, *args: function(*args)
                core.covers.fetch_slowly = core.covers.fetch = fetch
                sdartistsearch.search("Manel", [], [], callback, lambda num=num_requests: len(fetch.urls) < num)

            self.assertEqual(len(fetch.urls), num_requests)

        callback.assert_not_called()

    def test_busy_site_says_when_to_ask_again(self):

        now = [100.0]
        answers = []

        def fetch(_url):

            answer = answers.pop(0)

            if isinstance(answer, bytes):
                return answer

            code, wait_time = answer
            raise HTTPError("https://x", code, "", {"Retry-After": wait_time} if wait_time else {}, None)

        with patch("pynicotine.sdcovers.events"), patch("pynicotine.sdcovers.time") as time:
            time.monotonic = lambda: now[0]
            covers = Covers(fetch)
            quitting = patch.object(covers, "_is_quitting")

            with quitting as is_quitting:
                is_quitting.is_set.return_value = False
                is_quitting.wait = lambda seconds: now.__setitem__(0, now[0] + seconds)

                answers[:] = [(429, "20"), b"ok"]
                self.assertEqual(covers.fetch("https://www.wikidata.org/a", 60), b"ok")
                self.assertAlmostEqual(now[0], 120)

                # Too long to wait. Until then, neither this one nor the others with the same limit are asked
                answers[:] = [(429, "20"), b"ok", b"photo"]

                for host in ("www.wikidata.org", "commons.wikimedia.org"):
                    with self.assertRaises(NoConnectionError):
                        covers.fetch(f"https://{host}/a", 5)

                self.assertEqual(covers.fetch("https://upload.wikimedia.org/a.jpg"), b"ok")
                self.assertEqual(answers, [b"photo"])

                # Nobody wants it any more
                with self.assertRaises(NoConnectionError):
                    covers.fetch("https://www.wikidata.org/a", 60, lambda: False)

                self.assertEqual(answers, [b"photo"])

                answers[:] = [(404, None)]
                self.assertIsNone(covers.fetch("https://other.org/a"))

                answers[:] = [(500, None)]
                with self.assertRaises(NoConnectionError):
                    covers.fetch("https://other.org/a", 60)

    def test_no_more_than_a_site_takes_in_a_minute(self):

        now = [100.0]
        site, url = sdartistsearch.AUDIODB_SITE, sdartistsearch.AUDIODB_URL % ARTIST_ID
        limit, num_kept = REQUEST_LIMITS[site], sdartistsearch.NUM_KEPT_REQUESTS

        with patch("pynicotine.sdcovers.events"), patch("pynicotine.sdcovers.time") as time:
            time.monotonic = lambda: now[0]
            covers = Covers(lambda _url: b"ok")

            for index in range(limit):
                # Those that nobody chooses stop before, so there's room for yours
                self.assertEqual(covers.get_wait_time(site, num_kept) > 0, index >= limit - num_kept)
                self.assertEqual(covers.fetch(url), b"ok")
                now[0] += 1

            with self.assertRaises(NoConnectionError):
                covers.fetch(url, 5)

            self.assertEqual(covers.get_wait_time(site), 60 - limit)
            self.assertEqual(covers.get_wait_time(site, num_kept), 60 - limit + num_kept)
            self.assertEqual(covers.fetch("https://r2.theaudiodb.com/a.jpg"), b"ok")

            now[0] += 60 - limit
            self.assertEqual(covers.fetch(url), b"ok")
            self.assertGreater(covers.get_wait_time(site), 0)

    def test_yours_goes_before_a_long_job(self):

        done = []

        with patch("pynicotine.sdcovers.events"), patch("pynicotine.sdcovers.threading"):
            covers = Covers()

        with patch("pynicotine.sdcovers.threading"):
            for number in (1, 2):
                covers.add_job(done.append, number)

            covers.let_others_pass()
            self.assertEqual(done, [1, 2])

            # Quitting is for the thread to see
            covers._queue.put(None)  # pylint: disable=protected-access
            covers.let_others_pass()
            self.assertIsNone(covers._queue.get_nowait())  # pylint: disable=protected-access

    def test_yours_goes_while_a_busy_site_is_asked_again(self):

        now = [0.0]
        done = []
        answers = [HTTPError("https://x", 503, "", {}, None)] * 4 + [b"ok"]

        def fetch(_url):

            answer = answers.pop(0)

            if len(answers) == 3:
                covers.add_job(lambda: done.append(len(answers)))

            if isinstance(answer, bytes):
                return answer

            raise answer

        with (patch("pynicotine.sdcovers.events"), patch("pynicotine.sdcovers.time") as time,
                patch("pynicotine.sdcovers.threading")):
            time.monotonic = lambda: now[0]
            covers = Covers(fetch)

            with patch.object(covers, "_is_quitting") as is_quitting:
                is_quitting.is_set.return_value = False
                is_quitting.wait = lambda seconds: now.__setitem__(0, now[0] + seconds)
                self.assertEqual(covers.fetch_slowly("https://musicbrainz.org/a", True), b"ok")

        self.assertEqual(done, [3])


class PictureTest(TestCase):

    def test_skipped_ones_are_remembered(self):

        with (tempfile.TemporaryDirectory() as folder_path,
              patch("pynicotine.sdartistpicture.config", data_folder_path=folder_path)):
            self.assertEqual(read_list(SKIPPED), set())

            for name in ("Manel", "Antònia Font", "manel"):
                add_to_list(SKIPPED, ArtistPicture(name).file_name)

            self.assertEqual(read_list(SKIPPED), {
                ArtistPicture("Manel").file_name, ArtistPicture("Antonia Font").file_name})

    def test_added_without_you(self):
        """It waits to be seen until you change it, remove it or say that all are fine."""

        with (tempfile.TemporaryDirectory() as folder_path,
              patch("pynicotine.sdartistpicture.config", data_folder_path=folder_path)):
            for name in ("Manel", "Boris", "Mishima"):
                store = ArtistPicture(name, "Ann", is_automatic=True)
                store.set_picture(store.get_saved_path("jpg"), FOUND_PATH)

            self.assertEqual(len(read_list(UNSEEN)), 3)

            store = ArtistPicture("Manel")
            store.set_picture(store.get_saved_path("jpg"), "/photo.jpg")
            self.assertNotIn(store.file_name, read_list(UNSEEN))
            self.assertEqual(read_list(SKIPPED), set())

            # The one you remove doesn't come back
            store = ArtistPicture("Boris")
            store.remove_picture()
            self.assertEqual(read_list(UNSEEN), {ArtistPicture("Mishima").file_name})
            self.assertEqual(read_list(SKIPPED), {store.file_name})

            clear_list(UNSEEN)
            self.assertEqual(read_list(UNSEEN), set())

    def test_kept_with_the_picture(self):

        with (tempfile.TemporaryDirectory() as folder_path,
              patch("pynicotine.sdartistpicture.config", data_folder_path=folder_path)):

            path = ArtistPicture("Manel").get_saved_path("jpg")
            os.makedirs(os.path.dirname(path))

            with open(path, "wb"):
                pass

            ArtistPicture("Manel", "Ann · CC BY").set_picture(path, FOUND_PATH)
            self.assertEqual(ArtistPicture("Manel").get_credit(), "Ann · CC BY")

            # Moved in its circle
            ArtistPicture("Manel").set_picture(path, path)
            self.assertEqual(ArtistPicture("Manel").get_credit(), "Ann · CC BY")

            # Another one, of yours
            ArtistPicture("Manel").set_picture(path, "/photos/manel.jpg")
            self.assertEqual(ArtistPicture("Manel").get_credit(), "")

            ArtistPicture("Manel", "Ann").set_picture(path, FOUND_PATH)
            ArtistPicture("Manel").remove_picture()
            self.assertEqual(os.listdir(os.path.dirname(path)), [SKIPPED])
