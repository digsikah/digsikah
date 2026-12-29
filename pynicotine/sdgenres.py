# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The family of each genre, to put a hundred of them in groups. Tags say it in many ways ("Hip-Hop", "hip hop"), and
new ones come all the time: what is looked for are the words inside them. It only sorts what is on the screen; the tags
of the files are never changed. Without GTK, so it can be tested on its own."""

import re

from functools import lru_cache

from pynicotine.sdfind import fold

RAP, REGGAE, ROCK, DANCE, ELECTRO, BASS, HOUSE, CHILL, SOUL, LATIN, CLASSICAL = FAMILIES = (
    "rap", "reggae", "rock", "dance", "electro", "bass", "house", "chill", "soul", "latin", "classical")

# In order: the first one that is in the name says its family. The names have no accents, and only spaces between words
_RULES = [(family, re.compile(rf"\b(?:{words})\b")) for family, words in (
    # What another word would send somewhere else
    (ROCK, r"(?:rap|funk|nu|industrial|folk) ?(?:metal|rock)|rapcore|(?:post|melodic) hardcore|hardcore punk|"
           r"garage (?:rock|punk)|dance punk|(?:indie|dream|noise|power|brit) ?pop|pop ?(?:punk|rock)|roots rock"),
    (CHILL, r"trip ?hop|down ?tempo|ambient|chill ?(?:out|wave|hop)?|lounge|lo ?fi(?! house)|idm|new age|"
            r"easy listening|psy ?(?:bient|dub|chill)|drone"),
    (DANCE, r"euro ?(?:dance|house|disco|beat|pop)|italo ?(?:disco|dance|house)?|happy hardcore|hands up|"
            r"(?:synth|electro|dance) ?pop|synthwave|hi nrg|makina|bakalao|nu disco"),
    (ELECTRO, r"electro ?swing|glitch(?: ?hop)?|big ?beat|electro ?clash|break ?beats?|breaks|ebm|elektro|"
              r"electro(?! (?:latino|cumbia|industrial))"),
    (BASS, r"drum ?(?:and|n) ?bass|d ?(?:n|and) ?b|(?:\w+ ?)?jungle|breakcore|dubstep|brostep|neuro ?(?:funk|hop)?|"
           r"garage(?! house)|2 ?step|ukg|grime|footwork|juke|moombahton|gqom|bassline|bass|liquid funk|halftime"),
    (RAP, r"(?:\w+ ?)?rap|(?:\w+ ?)?hip ?hop|trap|boom ?bap|g ?funk|drill|phonk|crunk|turntablism"),
    (HOUSE, r"(?:\w+ )?house|techno|(?:\w+)?trance|hard ?core|hard ?style|gabber|minimal(?! wave)|goa|"
            r"acid(?:core)?(?! jazz)|(?:hard ?)?tek(?:no)?|tribe(?:core)?|(?:speed|french|terror|mental)core"),
    (REGGAE, r"reggae|dub|ska(?: ?punk)?|rock ?steady|dance ?hall|ragga|roots|lovers rock|riddim|steppers"),
    (LATIN, r"latin[oa]?|cumbia|salsa|rumba|merengue|bachata|reggaeton|flamenco|bossa ?(?:nova)?|samba|mambo|tango|"
            r"afro ?(?:beats?|cuban)?|african|balkan|world|celtic|klezmer|kuduro|baile|funk carioca|mpb|tropical|"
            r"bolero|ranchera|mariachi|corridos?|son cubano|gypsy|copla|arabic|indian|bollywood|forro|zouk|soca|"
            r"calypso|fado|chicha|mestizaje|mestissatge"),
    (ROCK, r"(?:\w+ )?rock|punk|(?:\w+)?metal|grunge|shoegaze|(?:new|no|cold|dark|minimal) ?wave|goth(?:ic)?|emo|oi|"
           r"indie|alternativ[eoa]?|folk|country|industrial|psychedelic|prog(?:ressive)?|screamo|metalcore|grindcore|"
           r"noise|singer songwriter|acoustic|americana|bluegrass|surf|hardcore"),
    (SOUL, r"soul|funk|jazz|blues|r and b|rnb|rhythm and blues|gospel|boogie|swing|bebop|big band|popcorn|fusion"),
    (CLASSICAL, r"class?ic[ao]l?|classique|klassik|baroque|opera|orchestral|symphony|soundtracks?|score|ost|"
                r"film|musicals?|bso"),
    (DANCE, r"pop|\w+ ?pop|disco|dance"),
    (ELECTRO, r"electroni\w+")
)]


@lru_cache(maxsize=1000)
def get_family(genre):
    """One of FAMILIES, or None for a genre that isn't known."""

    name = " ".join(re.sub(r"[\W_]+", " ", fold(genre or "")[0].replace("&", " and ")).split())
    return next((family for family, pattern in _RULES if pattern.search(name)), None)


def group_genres(genres):
    """[(family or None, [genre, ...])], from {genre: how many}: first the family and the genre with more, and at the
    end the ones that nobody knows."""

    families = {}

    for genre in sorted(genres, key=lambda genre: (-genres[genre], fold(genre)[0])):
        families.setdefault(get_family(genre), []).append(genre)

    return sorted(families.items(), key=lambda found: (
        found[0] is None, -sum(genres[genre] for genre in found[1]), FAMILIES.index(found[0]) if found[0] else 0))


def split_columns(heights, num_columns):
    """The column of each group, one after another, always in the shortest one: the first ones stay on top."""

    columns, totals = [], [0] * num_columns

    for height in heights:
        column = totals.index(min(totals))
        totals[column] += height
        columns.append(column)

    return columns
