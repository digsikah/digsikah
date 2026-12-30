# SPDX-FileCopyrightText: 2026 Digsikah Contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""The name of the place where a band began, as people say it: "Barcelona", and not "province of Barcelona". Wikidata
puts what it is in the name when a city and its province are called the same."""

import re

# What it is, before its name. A state, an island or a city keep it: "State of Mexico" isn't Mexico
KINDS = {
    "ca": (r"prov[ií]ncia|comtat|districte|departament|regi[oó]|municipi|[oó]blast|raion|krai|prefectura|governaci[oó]"
           r"|cant[oó]|parr[oò]quia|voivodat|divisi[oó]|comarca|comunitat|unitat perif[eè]rica|unitat regional"
           r"|borough londinenc|municipi londinenc|municipi metropolit[aà]"
           r"|ciutat metropolitana"),
    "es": (r"provincia|condado|distrito|departamento|regi[oó]n|municipio|municipalidad|[oó]blast|rai[oó]n|krai"
           r"|prefectura|gobernaci[oó]n|cant[oó]n|parroquia|voivodato|divisi[oó]n|comarca|comunidad|periferia"
           r"|unidad perif[eé]rica|municipio londinense"
           r"|municipio metropolitano|distrito metropolitano|ciudad metropolitana|unidad metropolitana"),
    "fr": (r"province|comt[eé]|district|d[eé]partement|r[eé]gion|municipalit[eé]|v?oblast|ra[iï]on|kra[iï]"
           r"|pr[eé]fecture|gouvernorat|canton|paroisse|vo[iï]vodie|wilaya|communaut[eé]|nome|district r[eé]gional"
           r"|district m[eé]tropolitain|borough londonien"
           r"|borough|ville m[eé]tropolitaine|unit[eé] p[eé]riph[eé]rique|p[eé]riph[eé]rie"),
    "it": (r"provincia|contea|distretto|dipartimento|regione|comune|municipalit[aà]|oblast['’]?|kraj|prefettura"
           r"|governatorato|cantone|parrocchia|voivodato|divisione|comunit[aà]|borgo londinese|quartiere"
           r"|citt[aà] metropolitana|unit[aà] periferica|periferia"),
    "de": (r"Provinz|County|Bezirk|Departamento|Département|Gemeinde|Okres|Kreis|Landkreis|Region|Oblast|Präfektur"
           r"|Gouvernement|Gouvernorat|Gespanschaft|Kanton|Komitat|Distrikt|Opština|Rajon|Okrug|Woiwodschaft"
           r"|Regionalbezirk|Autonome Gemeinschaft|Bezirksgemeinde|Stadtgemeinde"
           r"|(?:(?:London|Metropolitan) )?Borough of"),
    "en": (r"County|(?:province|county|district|department|region|municipality|canton|parish|community) of"
           r"|(?:(?:London|Metropolitan) )?Borough of")
}
# The same, after it
LAST_KINDS = {
    "en": (r"Province|County|District|Department|Region|Municipality|Prefecture|Governorate|Oblast|Krai|Canton|Parish"
           r"|Voivodeship|Regional Unit"),
    "de": r"County|Province|District|Parish",
    "eu": (r"probintzia|konderria|eskualdea|udalerria|oblasta|barrutia|departamendua|gobernazioa|voivoderria"
           r"|kantonamendua|kraia|prefektura|gobernantzia|erkidegoa")
}
# Between both. The article is kept where the place is also called with it: "la Corunya"
LINKS = {
    "ca": r"(?:de (?=(?:la|les|els?) |l['’])|(?P<el>del) |(?P<els>dels) |de |d['’])",
    "es": r"(?:del |de )",
    "fr": r"(?:du |des |de la |de l['’]|de |d['’])",
    "it": r"(?:del |della |dello |dell['’]|delle |degli |dei |di |d['’])",
    "de": "",
    "en": ""
}
# What is left when that wasn't its name: "Northern Province", "Regió del Nord", "District of Columbia"
NOT_NAMES = re.compile(
    r"^(?:(?:el |els |la |les |las |los |l['’])?(?:"
    r"nord|sud|est|oest|nord-est|nord-oest|sud-est|sud-oest|centre|centre-nord|centre-sud|capital|altiplà|llacs"
    r"|muntanyes"
    r"|norte|sur|este|oeste|noreste|noroeste|sureste|suroeste|centro|central|lagos|montañas|lago|litoral|llanos"
    r"|ouest|nord-ouest|sud-ouest|plateaux?|lacs|montagnes|savanes|centrale|hauts-bassins"
    r"|ovest|nord-ovest|sud-ovest|laghi|montagne"
    r"|(?:north|south|east|west)(?:ern)?|(?:north|south)[- ]?(?:east|west)(?:ern)?|(?:north|south|east|west) central"
    r"|upper|lower|midlands?|lakes?|peak|rivers?|coast|coastal|mountain|capitale?|cent(?:er|re)|metropolitan|special"
    r"|autonomous|federal|national|norden|süden|osten|westen|zentrum|col[uú]mbia|kolumbien|colombia|kolunbia(?:ko)?"
    r"|(?:.* )?(?:hego|ipar|eki|mendeb|erdi)-?\w*aldeko|erdiko|hiriburuko)|\W*|[\d ]+)$", re.IGNORECASE)

# "Orange County" is how people call it, in any language, and "Orange" would be another place
LOUD_COUNTY_COUNTRIES = ("US",)


def _remove_kind(name, language):

    if language in LAST_KINDS:
        found = re.match(rf"(.+?) (?:{LAST_KINDS[language]})$", name, re.IGNORECASE)

        if found:
            return found.group(1)

    if language in KINDS:
        found = re.match(rf"(?i:{KINDS[language]}) {LINKS[language]}(.*)$", name)

        if found:
            groups = found.groupdict()
            return "".join(f"{article} " for article in ("el", "els") if groups.get(article)) + found.groups()[-1]

    return name


def _remove_genitive(name, others):
    """"Bartzelona" of "Bartzelonako", in Basque. others: how it's called in other languages, that tell whether the "e"
    is of the name: "Corkeko", "Edirneko"."""

    if name in others or not name.endswith(("ko", "ngo", "lgo")):
        return name

    base = name[:-2]

    if base.endswith("e") and base not in others and (base[:-1] in others or base[-2:-1].lower() not in "aeiou"):
        return base[:-1]

    return base


def get_short_name(names, language, country):
    """names: {language: name} of a city, or of the province or county when nothing smaller is known. "" when it has
    none in this language."""

    name = names.get(language, "")
    english_name = names.get("en", "")

    if not name:
        return ""

    if country in LOUD_COUNTY_COUNTRIES and re.search(r" County$", english_name):
        return english_name

    name = re.sub(r"\s*\([^()]*\)$", "", name) or name
    short_name = _remove_kind(name, language)

    if NOT_NAMES.match(short_name):
        return name

    if short_name != name and language == "eu":
        short_name = _remove_genitive(short_name, {
            _remove_kind(other, code) for code, other in names.items() if code != "eu"})

    return short_name


def start_with_capital(name):
    """"El Vendrell", where a line starts with it. "eThekwini" stays."""
    return name if name[1:2].isupper() else name[:1].upper() + name[1:]
