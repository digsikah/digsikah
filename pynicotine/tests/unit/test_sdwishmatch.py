# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Names that people give to what they share, and whether they're what a wish asks for."""

from unittest import TestCase

from pynicotine.sdwishes import is_other_file
from pynicotine.sdwishes import match_folder
from pynicotine.sdwishes import match_other
from pynicotine.sdwishmatch import LIKELY
from pynicotine.sdwishmatch import NO
from pynicotine.sdwishmatch import SURE
from pynicotine.sdwishmatch import match_other_file
from pynicotine.sdwishmatch import match_song

# (artist, title): {path: how sure it is}
SONGS = (
    ("Edward Sharpe", "Home", {
        "Edward Sharpe\\Up From Below\\06 - Home.mp3": SURE,
        "m\\Edward Sharpe & The Magnetic Zeros - Home.mp3": SURE,
        "Edward Sharpe\\x\\Home Alone.mp3": NO,
        "Edward Sharpe\\x\\01 Sweet Home.flac": NO,
        "Edward Sharpe - Going Home.mp3": NO,
        "edward_sharpe-home-2009.mp3": SURE,
        "06-edward_sharpe-home-grp.mp3": SURE,
        "Edward Sharpe - Home (Official Video).mp3": SURE,
        "Edward Sharpe\\Up From Below\\Edward Sharpe - Up From Below - 06 - Home.mp3": SURE,
        "Edward Sharpe\\Home 320kbps.mp3": SURE,
        "Edward Sharpe\\Home Video.mp3": NO,
        "Edward Sharpe\\Home 2.mp3": NO,
        "Karaoke\\Edward Sharpe - Home.mp3": NO,
        "Tribute to Edward Sharpe\\Home.mp3": NO,
        "Edward Sharpe\\Live in Chicago 2010\\Home.flac": LIKELY,
        "Edward Sharpe\\Pulse (Live)\\Home.flac": LIKELY,
        "Edward Sharpe\\Home (Live).flac": NO,
        "Edward Sharpe\\Home (BBC Session).flac": NO,
        "Edward Sharpe\\Home (Someone Remix).flac": NO,
        "Mixes\\Edward Sharpe\\John Doe - Home.mp3": LIKELY,
        "Edward Sharpe\\Home (Radio Edit).mp3": SURE,
        "Edward Sharpe\\Home (feat. Jade).mp3": SURE,
        "Edward Sharpe\\Home [FLAC] (2009).flac": SURE
    }),
    ("Daft Punk", "Discovery", {
        "Daft Punk\\Discovery\\Daft Punk - Discovery - 03 - Digital Love.flac": NO,
        "Daft Punk\\Discovery\\03 Digital Love.flac": NO
    }),
    ("Black Sabbath", "Black Sabbath", {
        "Black Sabbath\\Black Sabbath\\01 - Black Sabbath.flac": SURE,
        "x\\Black Sabbath - Black Sabbath.mp3": SURE,
        "Black Sabbath\\Paranoid\\Black Sabbath - Iron Man.mp3": NO,
        "x\\Iron Man - Black Sabbath.mp3": NO
    }),
    ("Pink Floyd", "Another Brick in the Wall (Part 2)", {
        "Pink Floyd\\The Wall\\05 Another Brick in the Wall, Part 2.flac": SURE,
        "Pink Floyd\\The Wall\\Another Brick in the Wall (Pt. 2).mp3": SURE,
        "Pink Floyd\\The Wall\\03 Another Brick in the Wall (Part 1).mp3": NO,
        "Pink Floyd\\Another Brick In The Wall Part II.mp3": SURE
    }),
    ("Pink Floyd", "Shine On You Crazy Diamond", {
        "Pink Floyd\\WYWH\\Shine On You Crazy Diamond (Parts I-V).flac": LIKELY,
        "Pink Floyd\\WYWH\\Shine On You Crazy Diamond Pts. 1-5.flac": LIKELY
    }),
    ("Pink Floyd", "Time", {
        "Pink Floyd\\DSOTM\\04 - Time.flac": SURE,
        "Pink Floyd\\DSOTM\\The Great Gig.flac": NO,
        "pink floyd time.mp3": SURE,
        "Pink Floyd Tribute Band\\Time.mp3": NO,
        "Pink Floyd\\Time (Reprise).mp3": NO
    }),
    ("Air", "La femme d'argent", {
        "Various On Air\\La femme d'argent.mp3": LIKELY,
        "AIR\\Moon Safari\\01 La Femme d'Argent.flac": SURE
    }),
    ("Hole", "Violet", {
        "Hole\\Live Through This\\01 - Violet.flac": SURE,
        "Hole\\Live Through This\\Hole - Live Through This - 01 - Violet.flac": SURE
    }),
    ("Miles Davis", "So What", {
        "Miles Davis\\Kind of Blue\\Kind of Blue - 01 - So What.flac": SURE,
        "Miles Davis Quintet\\So What.flac": SURE,
        "So What - Miles Davis.mp3": SURE,
        "Miles Davis\\01.So.What.mp3": SURE,
        "Miles Davis\\What So.mp3": NO
    }),
    ("ABBA", "Gimme! Gimme! Gimme! (A Man After Midnight)", {
        "ABBA\\Gimme! Gimme! Gimme! (A Man After Midnight).flac": SURE,
        "ABBA - Gimme Gimme Gimme A Man After Midnight.mp3": SURE,
        "ABBA\\Gimme Gimme Gimme.mp3": SURE
    }),
    ("", "papa gumbo one day", {
        "Papa Gumbo - 03 - One Day.mp3": SURE,
        "Papa Gumbo - One Day.mp3": SURE,
        "Papa Gumbo - One Day Alone.mp3": NO
    }),
    ("Pink Floyd", "Time (Live)", {
        "Pink Floyd\\Time (Live).mp3": SURE,
        "Pink Floyd\\Pulse (Live)\\Time.mp3": SURE,
        "Pink Floyd\\DSOTM\\Time.mp3": NO
    }),
    ("宇多田ヒカル", "First Love", {
        "宇多田ヒカル\\First Love\\04 First Love.flac": SURE,
        "宇多田ヒカル\\First Love\\宇多田ヒカル - First Love - 05 - 甘いワナ.flac": NO
    }),
    ("Jay-Z", "99 Problems", {
        "Jay-Z - 99 Problems.mp3": SURE,
        "jay-z-99_problems.mp3": SURE,
        "Jay-Z\\09 99 Problems.mp3": SURE
    }),
    ("AC/DC", "T.N.T.", {
        "AC-DC\\High Voltage\\05 - T.N.T..mp3": SURE,
        "AC_DC\\High Voltage\\T.N.T..mp3": SURE
    }),
    ("Björk", "Jóga", {
        "bjork-homogenic-02-joga.mp3": SURE,
        "Björk\\Homogenic\\Jóga.flac": SURE
    }),
    ("Queen", "Bohemian Rhapsody", {
        "Queen\\A Night at the Opera\\11 Bohemian Rhapsody.flac": SURE,
        "Panic! at the Disco - Bohemian Rhapsody (Queen cover).mp3": NO,
        "Queen\\The Muppets - Bohemian Rhapsody.mp3": LIKELY,
        "Queen Karaoke\\Bohemian Rhapsody.mp3": NO,
        "Various\\Greatest Rock\\07 Queen - Bohemian Rhapsody.mp3": SURE,
        "Queen\\Queen - Bohemian Rhapsody (2011 Remaster).mp3": SURE,
        "Queen\\Live at Wembley\\Bohemian Rhapsody.mp3": LIKELY,
        "Queen\\Bohemian Rhapsody (Instrumental).mp3": NO
    }),
    ("Four Tet", "Baby", {
        "Artist - Baby (Four Tet Remix).mp3": NO,
        "Four Tet\\Sixteen Oceans\\Baby.flac": SURE,
        "Four Tet\\Baby Blue.flac": NO,
        "Four Tet - Hey Baby.mp3": NO
    }),
    ("Bob Marley", "One Love", {
        "Bob Marley & The Wailers\\Exodus\\10 - One Love.mp3": SURE,
        "Bob Marley and the Wailers - One Love.mp3": SURE
    }),
    ("Billy Joel", "Captain Jack", {
        "Billy Joel\\Piano Man\\Billy Joel - Piano Man - 05 - Captain Jack.mp3": SURE
    }),
    ("U2", "One", {
        "U2\\Achtung Baby\\03 One.mp3": SURE,
        "U2\\One Tree Hill.mp3": NO,
        "U2\\x\\03 One Step Closer.mp3": NO,
        "U2 - Achtung Baby - 03 - One.flac": SURE,
        "U2 & Mary J. Blige - One Love.mp3": NO
    }),
    ("Moby", "Porcelain", {
        "Moby\\Play\\Moby - Play - 03 - Porcelain.mp3": SURE,
        "Moby\\Play\\03. Porcelain [Explicit].m4a": SURE,
        "Moby\\Porcelain (Someone Bootleg).mp3": NO
    }),
    ("Sigur Rós", "Untitled #1", {
        "Sigur Ros\\( )\\01 - Untitled #1.flac": SURE,
        "Sigur Ros\\( )\\02 - Untitled #2.flac": NO
    }),
    ("Fatboy Slim", "Right Here, Right Now", {
        "Fatboy Slim - Right Here, Right Now.mp3": SURE,
        "Fatboy Slim - Right Here Right Now (Radio Edit).mp3": SURE
    }),
    ("Radiohead", "Creep", {
        "Radiohead - Creep (Acoustic).mp3": NO,
        "01 - Creep - Radiohead.mp3": SURE,
        "Radiohead\\Pablo Honey (Collectors Edition)\\02 - Creep.flac": SURE,
        "Radiohead\\1993 - Pablo Honey\\02.Creep.mp3": SURE,
        "Radiohead - Creep [Lyrics].mp3": SURE,
        "Radiohead - Creep (HQ).mp3": SURE,
        "RADIOHEAD_-_Creep.mp3": SURE,
        "Radiohead-Creep.mp3": SURE,
        "Radiohead - The Creeps.mp3": NO,
        "Radiohead - Creep (Explicit Version).mp3": SURE
    }),
    ("Manu Chao", "Me gustas tú", {
        "Manu Chao\\Próxima Estación- Esperanza\\05 Me Gustas Tu.mp3": SURE,
        "Manu Chao - Me Gustas Tu (Video Oficial).mp3": SURE,
        "Manu Chao - Me Gustas Tu (En Directo).mp3": NO
    }),
    ("Txarango", "Compta amb mi", {
        "Txarango\\Benvinguts al llarg viatge\\Txarango - 03 - Compta amb mi.mp3": SURE,
        "Txarango - Compta Amb Mi (Videoclip Oficial).mp3": SURE
    }),
    ("Beethoven", "Symphony No. 9", {
        "Beethoven\\Beethoven - Symphony No. 9.flac": SURE,
        "Beethoven\\Beethoven - Symphony No. 5.flac": NO,
        "Beethoven\\Symphony No.9.flac": SURE
    }),
    ("Guns N' Roses", "Sweet Child O' Mine", {
        "Guns N' Roses\\Appetite\\09 Sweet Child O' Mine.mp3": SURE,
        "Guns N' Roses - Sweet Child O' Mine (2018 Remaster).mp3": SURE
    }),
    ("Eagles", "Hotel California", {
        "Eagles\\Hotel California\\01 - Hotel California.flac": SURE,
        "Eagles\\Hotel California\\Eagles - Hotel California - 02 - New Kid in Town.flac": NO,
        "Eagles\\Hell Freezes Over (Live)\\Hotel California.flac": LIKELY,
        "The Eagles - Hotel California.mp3": SURE
    })
)
# (artist, title): {path: how sure it is}
ALBUMS = (
    ("Led Zeppelin", "Led Zeppelin", {
        "Led Zeppelin\\Led Zeppelin (1969)": SURE,
        "m\\Led Zeppelin - Led Zeppelin [1969]": SURE,
        "Led Zeppelin\\1969 - Led Zeppelin": SURE,
        "Led Zeppelin\\Led Zeppelin II": NO,
        "m\\Led Zeppelin - Houses of the Holy": NO,
        "m\\Led Zeppelin - Led Zeppelin IV": NO,
        "Music\\Led Zeppelin": LIKELY,
        "Led Zeppelin - 1973 - Houses of the Holy": NO
    }),
    ("Pink Floyd", "The Wall", {
        "Pink Floyd\\1979 - The Wall\\CD1": SURE,
        "Pink_Floyd-The_Wall-(Remastered)-2CD-2011-GRP": SURE,
        "Pink Floyd - The Wall 2011 Remaster FLAC": SURE,
        "Pink Floyd - 1979 - The Wall [MFSL] (24-96)": SURE,
        "Pink Floyd\\The Wall Live 1980-81": NO,
        "A Tribute to Pink Floyd - The Wall": NO,
        "Pink Floyd\\Behind The Wall": NO,
        "Pink Floyd\\The Wall (Demos)": NO,
        "Pink Floyd The Wall": SURE,
        "Pink Floyd - The Wall (Immersion Box Set)": SURE
    }),
    ("Cher", "Believe", {
        "Cher\\Believe": SURE,
        "Cher\\Believe (Single)": NO,
        "Cher - Believe (Remixes)": NO,
        "Cher - Believe CDM": NO
    }),
    ("ABBA", "Greatest Hits", {
        "ABBA - Greatest Hits": SURE,
        "ABBA - Greatest Hits Vol. 2": NO,
        "ABBA - Greatest Hits II": NO,
        "ABBA - More Greatest Hits": NO
    }),
    ("Oasis", "(What's the Story) Morning Glory?", {
        "Oasis\\(What's the Story) Morning Glory": SURE,
        "Oasis - What's The Story Morning Glory": SURE,
        "Oasis\\1995 Morning Glory": SURE
    }),
    ("Aphex Twin", "Selected Ambient Works Volume II", {
        "Aphex Twin - Selected Ambient Works Volume II": SURE,
        "Aphex Twin - Selected Ambient Works 85-92": NO
    }),
    ("Aphex Twin", "Selected Ambient Works", {
        "Aphex Twin - Selected Ambient Works Volume II": NO
    }),
    ("Radiohead", "Kid A", {
        "Radiohead\\Kid A": SURE,
        "Radiohead\\Kid A Mnesia": NO,
        "Radiohead - [2000] Kid A": SURE
    }),
    ("Keith Jarrett", "The Köln Concert", {
        "ECM 1064 - Keith Jarrett - The Koln Concert": SURE,
        "Keith Jarrett\\The Köln Concert": SURE
    }),
    ("Miles Davis", "Bitches Brew", {
        "Miles Davis - Bitches Brew (Legacy Edition) (1970)": SURE,
        "Miles Davis - The Complete Bitches Brew Sessions": NO,
        "Miles_Davis-Bitches_Brew-2CD-FLAC-1970-GRP": SURE,
        "Miles Davis\\Bitches Brew - Panthalassa": LIKELY
    }),
    ("Weezer", "Weezer (Blue Album)", {
        "Weezer\\1994 - Weezer (Blue Album)": SURE,
        "Weezer\\Weezer (Green Album)": NO,
        "Weezer - Pinkerton": NO
    }),
    ("Peter Gabriel", "Peter Gabriel 3", {
        "Peter Gabriel\\Peter Gabriel 3": SURE,
        "Peter Gabriel\\Peter Gabriel 4": NO
    }),
    ("Nirvana", "MTV Unplugged in New York", {
        "Nirvana - MTV Unplugged in New York": SURE
    }),
    ("Metallica", "S&M", {
        "Metallica - S&M": SURE,
        "Metallica - S&M 2": NO
    }),
    ("The Beatles", "1", {
        "The Beatles - 1": SURE,
        "The Beatles - Anthology 1": NO,
        "The Beatles - Rubber Soul": NO
    }),
    ("Adele", "25", {
        "Adele - 25 (2015)": SURE,
        "Adele - 21": NO
    }),
    ("The Beatles", "Help!", {
        "Beatles, The\\1965 - Help!": SURE,
        "The Beatles - Help! (Mono)": SURE
    }),
    ("Gorillaz", "Demon Days", {
        "Gorillaz - Demon Days [2005] 320": SURE,
        "Gorillaz - Demon Days Live at the Manchester Opera House": NO,
        "Gorillaz\\Demon Days\\Disc 1": SURE
    }),
    ("Queen", "Greatest Hits", {
        "Queen\\Greatest Hits (1981)": SURE,
        "Queen\\Greatest Hits II": NO,
        "Queen\\Greatest Hits I, II & III": NO,
        "Queen\\Greatest Hits 3": NO
    }),
    ("Moby", "Play", {
        "Moby\\Play": SURE,
        "Moby\\Play - The B Sides": LIKELY,
        "Moby - Play (1999) [V0]": SURE
    }),
    ("Massive Attack", "Mezzanine", {
        "Massive Attack - Mezzanine - 1998 - WEB FLAC": SURE,
        "Massive Attack\\(1998) Mezzanine (Deluxe) [24bit 96kHz]": SURE,
        "Massive Attack\\Mezzanine Remix Tapes": NO
    })
)
# (artist, title): {path: how sure it is}
OTHERS = (
    ("", "Alien", {
        "Alien.1979.1080p.BluRay.x264-GRP.mkv": SURE,
        "Alien.Covenant.2017.1080p.mkv": NO,
        "Alien 3 (1992).avi": NO,
        "Alien Trailer.mp4": NO,
        "Films\\Alien (1979).mkv": SURE,
        "Alien.Directors.Cut.1979.mkv": SURE,
        "Aliens.1986.mkv": NO,
        "Films\\Alien\\sample.mkv": NO
    }),
    ("", "Dune", {
        "Dune.2021.1080p.mkv": SURE,
        "Dune.Part.One.2021.mkv": LIKELY,
        "Dune.Part.Two.2024.mkv": NO,
        "Frank Herbert - Dune.epub": SURE,
        "Frank Herbert - Dune Messiah.epub": NO,
        "Dune 02 - Dune Messiah.epub": NO
    }),
    ("Frank Herbert", "Dune", {
        "Dune - Frank Herbert.epub": SURE,
        "Frank Herbert\\Dune (1965).pdf": SURE,
        "Frank Herbert\\Dune Messiah.epub": NO,
        "Frank Herbert - Dune 2 - El mesias.epub": NO
    }),
    ("", "Purple Rain", {
        "Prince - Purple Rain.mp4": LIKELY,
        "Prince - Purple Rain (Official Video).mp4": NO,
        "Purple.Rain.1984.720p.mkv": SURE
    }),
    ("Prince", "Purple Rain", {
        "Prince - Purple Rain (Official Video).mp4": SURE,
        "Prince - Purple Rain (Live).mp4": LIKELY,
        "Prince - Purple Rain.mp4": SURE
    }),
    ("", "Twin Peaks", {
        "Twin Peaks S01E01.mkv": SURE,
        "Twin.Peaks.S01E02.Traces.to.Nowhere.avi": SURE,
        "Twin Peaks - 1x03 - Zen.mkv": SURE,
        "Twin Peaks Fire Walk with Me.mkv": NO,
        "TV\\Twin Peaks\\Season 1": SURE,
        "TV\\Twin Peaks Complete Series 1080p": SURE,
        "Twin Peaks\\Extras": NO
    }),
    ("", "Toy Story", {
        "Toy Story 2 (1999).mkv": NO,
        "Toy Story (1995).mkv": SURE,
        "Toy.Story.3.2010.mkv": NO
    }),
    ("", "Kill Bill", {
        "Kill Bill Vol 2.mkv": NO
    }),
    ("", "Watchmen", {
        "Watchmen 01.cbz": SURE,
        "Watchmen #3.cbr": SURE,
        "Alan Moore - Watchmen.pdf": SURE
    }),
    ("", "Rocky", {
        "Rocky II.avi": NO,
        "Rocky.1976.avi": SURE
    }),
    ("Yuval Noah Harari", "Sapiens", {
        "Yuval Noah Harari - Sapiens_ A Brief History of Humankind.epub": LIKELY
    }),
    ("", "Naruto", {
        "Naruto 05.mkv": SURE,
        "[HorribleSubs] Naruto - 012 [720p].mkv": SURE,
        "Naruto Shippuden 05.mkv": NO
    }),
    ("", "El viatge de Chihiro", {
        "El viatge de Chihiro (2001) català.mkv": SURE
    }),
    ("", "1984", {
        "George Orwell - 1984.epub": SURE
    }),
    ("George Orwell", "1984", {
        "George Orwell - 1984.epub": SURE,
        "Orwell, George\\1984.pdf": SURE,
        "George Orwell - Animal Farm (1984).epub": NO
    }),
    ("", "Harry Potter", {
        "J.K. Rowling - Harry Potter 01 - The Philosopher Stone.epub": NO
    }),
    ("Hergé", "Tintin al Tibet", {
        "Hergé\\Tintin al Tibet.cbr": SURE,
        "Tintin\\Hergé - 20 - Tintin al Tibet.pdf": SURE
    }),
    ("", "The Matrix", {
        "The.Matrix.1999.2160p.UHD.BluRay.x265-GRP.mkv": SURE,
        "The.Matrix.Reloaded.2003.mkv": NO,
        "The Matrix (1999)": SURE,
        "The Matrix Revolutions (2003)": NO,
        "The Matrix Soundtrack": NO
    }),
    ("", "Breaking Bad", {
        "Breaking.Bad.S05E14.Ozymandias.1080p.WEB-DL.mkv": SURE,
        "Series\\Breaking Bad\\Season 05": SURE
    }),
    ("", "Doom", {
        "Games\\Doom II": NO,
        "Games\\Doom (1993)": SURE,
        "Games\\Doom 3": NO
    }),
    ("Rick Astley", "Never Gonna Give You Up", {
        "Rick Astley - Never Gonna Give You Up.mp4": SURE,
        "Rick Astley - Never Gonna Give You Up [Official Music Video] 1080p.mkv": SURE
    }),
    ("", "El Senyor dels Anells", {
        "El Senyor dels Anells.epub": SURE,
        "J.R.R. Tolkien - El Senyor dels Anells - La Germandat.epub": LIKELY
    }),
    ("", "Interstellar", {
        "Interstellar.2014.IMAX.1080p.mkv": SURE,
        "Interstellar [2014] [Castellano].avi": SURE,
        "Interstellar (2014)\\Interstellar.mp4": SURE,
        "Interstellar - Trailer.mp4": NO,
        "Hans Zimmer - Interstellar Soundtrack": NO,
        "Interstellar OST": NO
    }),
    ("", "Friends", {
        "Friends.S01E01.720p.mkv": SURE,
        "Friends\\Season 3": SURE,
        "Friends with Benefits.mkv": NO
    }),
    ("", "Akira", {
        "Akira v01.cbz": SURE,
        "Akira (1988) [BD 1080p].mkv": SURE,
        "Katsuhiro Otomo - Akira Vol. 3.cbr": SURE,
        "Akira Toriyama - Sand Land.cbz": NO
    }),
    ("Isaac Asimov", "Foundation", {
        "Isaac Asimov\\Foundation and Empire.epub": NO,
        "Isaac Asimov\\Asimov, Isaac - Foundation.epub": SURE,
        "Isaac Asimov\\Foundation 01 - Foundation.epub": SURE
    })
)


class WishMatchTest(TestCase):

    def check(self, wishes, match):
        for artist, title, paths in wishes:
            for path, expected in paths.items():
                with self.subTest(wish=f"{artist} - {title}", path=path):
                    self.assertEqual(match(path, artist, title), expected)

    def test_songs(self):
        self.check(SONGS, match_song)

    def test_albums(self):
        self.check(ALBUMS, lambda path, artist, title: match_folder(path, artist, title, is_album=True))

    def test_what_isnt_music(self):
        self.check(OTHERS, lambda path, artist, title: (
            match_other_file if is_other_file(path) and "." in path[-6:] else match_other)(path, artist, title))

    def test_a_name_that_no_system_allows(self):
        """Made to stop the program: it isn't even looked at."""

        name = "home-" * 1000
        folder_path = f"Edward Sharpe\\{name}"
        self.assertEqual(match_song(f"{folder_path}\\Home.mp3", "Edward Sharpe", "Home"), NO)
        self.assertEqual(match_folder(folder_path, "Edward Sharpe", "Home", is_album=True), NO)
        self.assertEqual(match_other_file(f"{folder_path}.epub", "Edward Sharpe", "Home"), NO)
        self.assertEqual(match_other(folder_path, "Edward Sharpe", "Home"), NO)
