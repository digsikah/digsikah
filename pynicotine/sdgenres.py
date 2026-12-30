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
           r"garage (?:rock|punk)|dance punk|(?:indie|dream|noise|power|brit) ?pop|pop ?(?:punk|rock)|roots rock|"
           r"jazz rock|dungeon synth|kraut ?rock|kosmische"),
    (CLASSICAL, r"neo ?classical|(?:video ?)?game (?:music|score)|musique concrete|electroacoustic"),
    (CHILL, r"trip ?hop|down ?tempo|ambient|chill ?(?:out|wave|hop)?|lounge|lo ?fi(?! house)|idm|new age|"
            r"easy listening|psy ?(?:bient|dub|chill)|drone|illbient|vapor ?wave|balearic|meditat\w+|"
            r"field recordings?|hauntology"),
    (DANCE, r"euro ?(?:dance|house|disco|beat|pop)|italo ?(?:disco|dance|house)?|hands up|(?:synth|"
            r"electro|dance) ?pop|synthwave|hi nrg|nu disco|edm|big ?room|dancefloor|nightcore|"
            r"(?:retro|out)(?:wave|run)|darksynth|melbourne bounce"),
    (HOUSE, r"happy hardcore|makina|bakalao|hard ?bass|electro ?house|ghetto ?tech|ragga ?tek"),
    (ELECTRO, r"electro ?swing|glitch(?: ?hop)?|big ?beat|electro ?clash|break ?beats?|breaks|ebm|elektro|"
              r"electro(?! (?:latino|cumbia|industrial))|folktronica|indietronica|nu ?breaks?|chip ?tune|8 ?bit|"
              r"broken beat|new ?beat|leftfield|complextro|plunderphonics|mash ?ups?"),
    (BASS, r"drum ?(?:and|n) ?bass|d ?(?:n|and) ?b|(?:\w+ ?)?jungle|breakcore|dubstep|brostep|neuro ?(?:funk|hop)?|"
           r"\w+ ?(?:step|stepper)|crossbreed|jump up|drumfunk|moombahcore|uk funky|(?:jersey|baltimore) club|"
           r"garage(?! house)|2 ?step|ukg|grime|footwork|juke|moombahton|gqom|bassline|bass|liquid funk|halftime"),
    (RAP, r"(?:\w+ ?)?rap|(?:\w+ ?)?hip ?hop|trap|boom ?bap|g ?funk|drill|phonk|crunk|turntablism|gangsta|"
          r"horrorcore|scratch"),
    (HOUSE, r"(?:\w+ )?house|techno|(?:\w+)?trance|hard ?core|hard ?style|gabber|minimal(?! wave)|goa|donk|schranz|"
            r"rominimal|microhouse|jump ?style|rave|dark ?psy|full on|extratone|dub techno|acid(?:core)?(?! jazz)|"
            r"(?:hard ?)?tek(?:no)?|tribe(?:core)?|(?:speed|french|terror|mental)core"),
    (REGGAE, r"reggae|dub|digi ?dub|ska(?: ?punk)?|2 ?tone|two tone|raggamuffin|steppas?|mento|rock ?steady|"
             r"dance ?hall|ragga|roots|lovers rock|riddim|steppers"),
    (LATIN, r"latin[oa]?|cumbia|salsa|rumba|merengue|bachata|reggaeton|flamenco|bossa ?(?:nova)?|samba|mambo|tango|"
            r"afro ?(?:beats?|cuban)?|african|balkan|world|celtic|klezmer|kuduro|baile|funk carioca|mpb|tropical|"
            r"bolero|ranchera|mariachi|corridos?|son cubano|gypsy|copla|arabic|indian|bollywood|forro|zouk|soca|"
            r"calypso|fado|chicha|mestizaje|mestissatge|patxanka|patchanka|bhangra|desi|qawwali|raga|filmi|"
            r"hindustani|carnatic|asian underground|amapiano|kizomba|kwaito|highlife|juju|soukous|mbalax|rai|chaabi|"
            r"gnawa|tuareg|azonto|semba|morna|funana|coupe decale|cha cha(?: cha)?|guaracha|guajira|guaguanco|"
            r"boogaloo|pachanga|charanga|porro|vallenato|champeta|huayno|andina|tecnocumbia|dembow|perreo|bouyon|"
            r"tejano|nortena|norteno|duranguense|sertanejo|pagode|axe|choro|frevo|baiao|tropicalia|brega|turbofolk|"
            r"rebetiko|turkish|persian|gipsy|manouche|kompa|konpa|taarab|gamelan|ethnic|etnica|irish|basque|sardana|"
            r"nueva cancion|trova|enka|polka|native american"),
    (ROCK, r"(?:\w+ )?rock|punk|(?:\w+)?metal|grunge|shoegaze|(?:new|no|cold|dark|minimal) ?wave|goth(?:ic)?|emo|oi|"
           r"indie|alternativ[eoa]?|folk|country|industrial|psychedelic|prog(?:ressive)?|screamo|metalcore|"
           r"grindcore|noise|singer songwriter|acoustic|americana|bluegrass|surf|hardcore|rockabilly|psychobilly|"
           r"skiffle|crust|d ?beat|powerviolence|deathcore|easycore|djent|doom|sludge|stoner|thrash|slowcore|"
           r"sadcore|batcave|neofolk|glam|aor|honky tonk|cantautor[ae]?s?|canco(?: d autor)?|nova canco|jam band"),
    (SOUL, r"soul|funk|jazz|blues|r and b|rnb|rhythm and blues|gospel|boogie|swing|bebop|big band|popcorn|fusion|"
           r"motown|doo ?wop|quiet storm|rare groove|(?:hard|post) bop|dixieland|ragtime|free improvisation|"
           r"jazzdance"),
    (CLASSICAL, r"class?ic[ao]l?|classique|klassik|baroque|opera|orchestral|symphony|soundtracks?|score|ost|film|"
                r"musicals?|bso|bandas? sonoras?|chamber(?: music)?|choral|renaissance|medieval|gregorian|sonatas?|"
                r"showtunes|minimalism"),
    (DANCE, r"pop|\w+ ?pop|disco|dance|schlager|chanson|variete francaise|top 40|bubblegum|new romantic"),
    (ELECTRO, r"electroni\w+")
)]


@lru_cache(maxsize=1000)
def get_family(genre):
    """One of FAMILIES, or None for a genre that isn't known."""

    name = " ".join(re.sub(r"[\W_]+", " ", fold(genre or "")[0].replace("&", " and ")).split())
    return next((family for family, pattern in _RULES if pattern.search(name)), None)


def group_genres(genres, order=()):
    """[(family or None, [genre, ...])], from {genre: how many}: first the family and the genre with more, and at the
    end the ones that nobody knows. order: the families that go first, whatever they have."""

    families = {}

    for genre in sorted(genres, key=lambda genre: (-genres[genre], fold(genre)[0])):
        families.setdefault(get_family(genre), []).append(genre)

    return sorted(families.items(), key=lambda found: (
        found[0] is None, order.index(found[0]) if found[0] in order else len(order),
        -sum(genres[genre] for genre in found[1]), FAMILIES.index(found[0]) if found[0] else 0))


def split_columns(heights, num_columns):
    """The column of each group, one after another, always in the shortest one: the first ones stay on top."""

    columns, totals = [], [0] * num_columns

    for height in heights:
        column = totals.index(min(totals))
        totals[column] += height
        columns.append(column)

    return columns
