"""
Structured parsing of scraped job location strings.

Prod locations are free text in wildly inconsistent formats ("Ottawa, ON, CA",
"CA   ON Ottawa", "Canada - Ottawa (Bill Leathem)", semicolon-joined
multi-city blobs, "(+2 more)" suffixes, even leaked job titles). These pure
functions normalize them into ParsedLocation records that power exact
token-boundary city filtering (location_search) and clean display strings.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from backend.services.na_location import CA_CITIES as NA_CA_CITIES
from backend.services.na_location import FOREIGN, FOREIGN_CODES, region_of
from backend.services.na_location import US_CITIES as NA_US_CITIES

CA_PROVINCES: dict[str, str] = {
    "ON": "Ontario", "QC": "Quebec", "BC": "British Columbia", "AB": "Alberta",
    "MB": "Manitoba", "SK": "Saskatchewan", "NS": "Nova Scotia",
    "NB": "New Brunswick", "NL": "Newfoundland and Labrador",
    "PE": "Prince Edward Island", "NT": "Northwest Territories",
    "YT": "Yukon", "NU": "Nunavut",
}

US_STATES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska",
    "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "DC": "District of Columbia",
}

_REGION_BY_NAME = {name.lower(): code for code, name in CA_PROVINCES.items()}
_REGION_BY_NAME.update({name.lower(): code for code, name in US_STATES.items()})
# What boards write for a province besides its code and its name ("Toronto,
# ONT, Canada", "Calgary, Alta."). Read only after a city, dots dropped.
_REGION_ABBREVIATIONS = {
    "ont": "ON", "que": "QC", "alta": "AB", "sask": "SK", "man": "MB",
    "nfld": "NL", "pei": "PE", "nwt": "NT",
}
# Region names that are also a city's: "New York, NY", "Washington, DC",
# "Québec, QC". Before its own region the name is the city; alone
# ("Washington, United States") it stays the region.
_CITY_NAMED_REGIONS = {"new york", "washington", "quebec"}
# "NY, NY": the city written as its state's code.
_CODE_NAMED_CITIES = {"NY": "New York", "DC": "Washington", "QC": "Quebec"}

# No bare "ca" key on purpose: "CA" is claimed by the region branch
# (California) and a trailing "…, ON, CA" still lands on Canada via
# _finish()'s region inference.
_COUNTRY_ALIASES = {
    "canada": "Canada", "can": "Canada",
    "united states": "United States", "usa": "United States",
    "us": "United States", "u.s.": "United States", "u.s.a.": "United States",
    "u.s": "United States", "u.s.a": "United States",  # a token loses its last dot
    "united states of america": "United States",
}

# Cities we can rescue from comma-less contaminated strings (titles leaked
# into the location field). Mirrors the scraper's NA city vocabulary.
KNOWN_CITIES = {
    "toronto", "vancouver", "montreal", "ottawa", "calgary", "edmonton",
    "winnipeg", "quebec city", "hamilton", "kitchener", "waterloo",
    "mississauga", "brampton", "markham", "london", "victoria", "halifax",
    "burnaby", "richmond", "gatineau", "kanata", "scarborough", "north york",
    "etobicoke", "vaughan", "richmond hill", "oakville", "burlington",
    "guelph", "saskatoon", "regina", "fredericton", "moncton", "kelowna",
    "windsor", "laval", "longueuil", "sherbrooke", "barrie",
    "new york", "san francisco", "los angeles", "chicago", "seattle",
    "austin", "boston", "denver", "atlanta", "dallas", "houston", "miami",
    "philadelphia", "phoenix", "san diego", "san jose", "portland",
    "minneapolis", "detroit", "pittsburgh", "raleigh", "charlotte",
    "nashville", "salt lake city", "washington", "mountain view",
    "palo alto", "sunnyvale", "cupertino", "menlo park", "redmond",
    "bellevue", "irvine", "santa monica", "brooklyn", "manhattan",
}
# Every city name we know: the parser's and the NA filter's.
_NAMED_CITIES = KNOWN_CITIES | set(NA_US_CITIES) | set(NA_CA_CITIES)

_CA_POSTAL = re.compile(r"^[A-Za-z]\d[A-Za-z]\s?\d[A-Za-z]\d$")
_US_ZIP = re.compile(r"^\d{5}(-\d{4})?$")
_PLUS_MORE = re.compile(r"\(\s*\+?\d+\s*more\s*\)", re.IGNORECASE)
# Workday's list payload says "15 Locations" for a multi-location posting. It
# names no place: parsed word-wise it became the city "15", and the feed card
# (labelled from the parsed locations) would show "15" as the job's place. No
# location instead, so the card falls back to the raw "15 Locations" text.
_LOCATION_COUNT = re.compile(r"^\d+\s+locations?$", re.IGNORECASE)
_PARENTHETICAL = re.compile(r"\([^)]*\)")
# "CA-San Francisco", "US-NY-New York", "Canada-Toronto": a country or region
# code joined to the place by a dash (_peel_code_prefix). The short country
# codes count only in capitals.
_CODE_PREFIX = re.compile(r"^([A-Za-z]{2,6})\s*-\s*(?=\S)")
_PREFIX_COUNTRIES = {"US": "US", "USA": "US", "CAN": "CA", "canada": "CA"}
_COUNTRY_NAMES = {"US": "United States", "CA": "Canada"}
_METRO = re.compile(
    r"^(?:greater\s+)?(.+?)\s+(?:metropolitan\s+area|metro\s+area|area)$",
    re.IGNORECASE,
)
# "Calgary   8th Ave SW", a numbered street after the city is address junk.
# The number requirement keeps "St. Louis" (no digits) intact.
# The strip ends at the next comma: "... 47th Avenue, St. Paul, Alberta" keeps
# its city and province.
_STREET_SUFFIX = re.compile(
    r"\s+\d+\w*\s+(?:ave|avenue|street|st|blvd|boulevard|rd|road|dr|drive|way|hwy|highway)\b[^,]*",
    re.IGNORECASE,
)
_NOISE_TOKENS = {
    "downtown", "hybrid", "onsite", "on-site", "flexible", "multiple locations",
    "various", "n/a", "tbd", "hq", "headquarters", "office", "locations",
    # Words for everywhere: "Across Canada", "Nationwide, United States",
    # "Various Locations – Phoenix, AZ".
    "across", "nationwide", "anywhere", "various locations", "select locations", "hub",
    "countrywide", "country-wide", "canada-wide", "wide", "north america",
    "statewide", "state-wide", "provincewide", "province-wide", "worldwide", "global",
    "corporate", "main",
    # "Mars Hill, Town of, Maine".
    "town of", "city of", "village of", "township of", "county of", "municipality of",
}
# A whole segment that names no place.
_NOISE_SEGMENTS = {
    "north america", "various locations", "multiple locations", "select locations",
    "no office location", "no location",
}
# "Anywhere in Canada": what is left of a comma-less segment names nothing.
_FILLER_WORDS = {"in", "within", "the", "of", "all", "any", "and", "&", "region"}
# "Northern NJ", "Southern California", "Upstate New York": part of a region.
_AREA_WORDS = {
    "northern", "southern", "eastern", "western", "central", "north", "south", "east",
    "west", "upstate", "downstate", "greater", "metro", "rural",
}
# Spellings of remote work besides the word itself.
_REMOTE_PHRASES = {"home-based", "home based", "work from home", "telecommute", "wfh", "virtual"}
# What ends a street name, for the city written after it ("9 Myrtle St.
# Ridgetown"). No "place", "court" or "way": they start names too.
_STREET_TYPES = {
    "ave", "avenue", "street", "st", "blvd", "boulevard", "rd", "road", "dr", "drive",
    "hwy", "highway", "pkwy", "parkway", "lane", "ln",
}
_DIRECTIONS = {"n", "s", "e", "w", "ne", "nw", "se", "sw", "north", "south", "east", "west"}
# "San Francisco-HQ".
_SITE_SUFFIX = re.compile(r"\s*-\s*(?:hq|headquarters|head office)$", re.IGNORECASE)
# "Canada/US": countries joined by a slash with no spaces around it.
_COUNTRY_SLASH = re.compile(
    r"(?<![\w/-])(US|USA|Canada|CAN|United States)\s*/\s*(US|USA|Canada|CAN|United States)"
    r"(?![\w/-])(?![^()]*\))",
    re.IGNORECASE,
)
# A street address that runs onto the next line: "... 2395 Ness Avenue\n
# Winnipeg, Manitoba" is one location, where a newline otherwise starts the
# next of a list.
_ADDRESS_LINE_BREAK = re.compile(r"(\d[^\n;|•]*?)\s*\n\s*(?=[^\n;|•]*,)")
# A unit inside a building, or a postal box: never a place.
_UNIT_TOKEN = re.compile(
    r"^(?:suite|ste|unit|floor|fl|bldg|building|room|rm|apt|p\.?\s?o\.?\s*box|box)\b\.?\s*#?\s*\d",
    re.IGNORECASE,
)
# A site, not a city: Workday tenants put the building in the location
# ("Rhode Island Hospital", "Main Campus", "Good Samaritan Medical Ctr
# campus"), and it filled the city filter. "College Station", "State College"
# and "Plant City" are cities.
_FACILITY = re.compile(
    r"\b(?:hospital|campus|clinic|warehouse|building|headquarters|\w+\s+pavill?ion"
    r"|(?:medical|health|med|sports|community|support|distribution|data|service|call"
    r"|shopping|surgery|cancer|care|learning|resource|operations)\s+(?:center|centre|ctr)"
    r"|town\s+hall|city\s+hall|community\s+college|university\s+of)\b"
    r"|\w+\s+university$|\b(?!state\b)\w+\s+college$",
    re.IGNORECASE,
)
_CITY_REGIONS_PATH = Path(__file__).resolve().parent.parent / "data" / "city_regions.json"
# Countries with multi-word names that legitimately trail a "City, Country"
# token; anything else multi-word ("San Francisco") is a city, not a country.
_MULTIWORD_COUNTRIES = {
    "czech republic", "united kingdom", "new zealand", "south korea",
    "south africa", "costa rica", "puerto rico", "hong kong", "saudi arabia",
    "united arab emirates",
}
# Multi-word country aliases, longest first, for stripping segment tails.
_ALIAS_TAILS = sorted(
    (alias.split(" ") for alias in _COUNTRY_ALIASES if " " in alias),
    key=len,
    reverse=True,
)


@dataclass
class ParsedLocation:
    city: str = ""
    region: str = ""        # 2-letter code when known (ON, CA, NY, …)
    region_name: str = ""   # full name when known (Ontario, California, …)
    country: str = ""       # "Canada" / "United States" / other proper name


def fold(value: str) -> str:
    """Diacritic-fold + lowercase + collapse whitespace, for matching."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_ish = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Polish ł does not decompose to l via NFKD; map the stragglers manually.
    ascii_ish = ascii_ish.replace("ł", "l").replace("Ł", "L")
    ascii_ish = ascii_ish.replace("ø", "o").replace("Ø", "O")
    ascii_ish = ascii_ish.replace("æ", "ae").replace("Æ", "AE")
    ascii_ish = ascii_ish.replace("ß", "ss").replace("đ", "d").replace("Đ", "D")
    return re.sub(r"\s+", " ", ascii_ish).strip().lower()


def _titleize(value: str) -> str:
    """Display-case a folded/raw city token, preserving already-cased input."""
    value = value.strip()
    if not value:
        return ""
    if value != value.lower() and value != value.upper():
        return value  # already mixed case, keep as-is (e.g. "Kraków")
    return " ".join(w.capitalize() for w in value.split(" "))


@lru_cache(maxsize=1)
def _city_regions() -> dict:
    """data/city_regions.json: {"CA": {city: province}, "US": {city: state},
    "either": the names that mean one place with no country at all}. Keys
    are folded. "counties" maps the county a board writes where the state
    belongs ("Manhasset, Nassau, United States") to that state."""
    data = json.loads(_CITY_REGIONS_PATH.read_text(encoding="utf-8"))
    return {"CA": data["CA"], "US": data["US"], "either": frozenset(data["either"]),
            "counties": data["counties"]}


def _plain(value: str) -> str:
    """fold() without dots: "St. Paul" and "St Paul" are one name."""
    return fold(value).replace(".", "")


def _names_remote(folded: str) -> bool:
    """ "Remote", "Remote in US", "Remote-Friendly", "Home-based"."""
    return folded in _REMOTE_PHRASES or any(
        word == "remote" or word.startswith("remote-") for word in folded.split(" "))


def _region_inside(text: str) -> str:
    """The province or state a facility is named after: "Rhode Island
    Hospital", "HM Texas Medical Center". "" for none, and for the three
    names a city shares (George Washington University Hospital is not in
    Washington state)."""
    words = [fold(word.strip(" .,")) for word in text.split(" ") if word.strip(" .,")]
    for size in (4, 3, 2, 1):
        for at in range(len(words) - size + 1):
            name = " ".join(words[at:at + size])
            if name in _REGION_BY_NAME and name not in _CITY_NAMED_REGIONS:
                return _REGION_BY_NAME[name]
    return ""


def _is_city_name(value: str) -> bool:
    """A city known by name: the parser's, the NA filter's or the gazetteer's."""
    folded = fold(value.strip(" ."))
    table = _city_regions()
    return folded in _NAMED_CITIES or folded in table["CA"] or folded in table["US"]


def _known_regions(city: str) -> set[str]:
    """The provinces and states the gazetteer puts a city name in."""
    table = _city_regions()
    folded = fold(city)
    return {table[country][folded] for country in ("CA", "US") if folded in table[country]}


def _set_region(loc: ParsedLocation, code: str) -> None:
    loc.region = code
    loc.region_name = CA_PROVINCES.get(code) or US_STATES.get(code, "")


def _infer_region(loc: ParsedLocation, country: str = "") -> None:
    """Give a city named alone the province or state it is known for
    (data/city_regions.json): "Toronto" is Ontario, and "Vancouver" British
    Columbia on a Canadian row, Washington on a US one. ``country`` is the
    caller's evidence ("US"/"CA"); the location's own country wins. A name
    two places share with no country to tell them apart gets nothing."""
    if loc.region or not loc.city:
        return
    table = _city_regions()
    city = fold(loc.city)
    if loc.country:
        named = {"Canada": "CA", "United States": "US"}.get(loc.country)
        if named is None:
            return  # the location names another country
    else:
        named = country if country in ("CA", "US") else ""
    code = table[named].get(city) if named else None
    if not code and city in table["either"]:
        # One place whatever the board's country: "San Francisco" on a
        # Canadian board is still California.
        code = table["CA"].get(city) or table["US"].get(city)
    if code:
        _set_region(loc, code)


_POSTAL_TAIL = re.compile(r"\s+(?:\d{5}(?:-\d{4})?|[A-Za-z]\d[A-Za-z]\s?\d[A-Za-z]\d)$")


def _read_region(token: str, after_city: bool = True) -> tuple[str, str] | None:
    """(region code, country name or "") when a comma token names a province
    or state: its code ("ON", "B.C."), its name, an abbreviation after a
    city ("Ont."), and any of those with the country, a postal code or a
    site word behind it ("CA United States", "AZ 85260", "ON Hub"). None
    for anything else."""
    text = _POSTAL_TAIL.sub("", token.strip(" ."))
    words = [word for word in text.split(" ") if word]
    while len(words) > 1 and fold(words[-1].strip(" .")) in _NOISE_TOKENS:
        words.pop()
    country = ""
    for size in (4, 3, 2, 1):
        tail = fold(" ".join(words[-size:]))
        if len(words) > size and tail in _COUNTRY_ALIASES:
            country = _COUNTRY_ALIASES[tail]
            words = words[:-size]
            break
    while (len(words) > 1 and fold(words[0]) in _AREA_WORDS
           and fold(" ".join(words)) not in _REGION_BY_NAME):
        words = words[1:]  # "Northern NJ", "Southern California"
    head = " ".join(words).strip(" .")
    if not head:
        return None
    compact = head.replace(".", "")
    if compact.upper() in CA_PROVINCES or compact.upper() in US_STATES:
        return compact.upper(), country
    if fold(head) in _REGION_BY_NAME:
        return _REGION_BY_NAME[fold(head)], country
    if after_city and compact.lower() in _REGION_ABBREVIATIONS:
        return _REGION_ABBREVIATIONS[compact.lower()], country
    return None


def _without_site_words(city: str) -> str:
    """"San Francisco HQ" -> "San Francisco": a site word after the city."""
    words = city.split(" ")
    while len(words) > 1 and fold(words[-1].strip(" .")) in (
            "hq", "hub", "office", "headquarters", "hybrid", "onsite", "on-site", "shop"):
        words.pop()
    return " ".join(words)


def _classify_token(token: str, loc: ParsedLocation) -> None:
    """Assign one comma-separated token to city/region/country on a ParsedLocation."""
    stripped = token.strip(" .")
    if not stripped:
        return
    folded = fold(stripped)
    if folded in _NOISE_TOKENS or _CA_POSTAL.match(stripped) or _US_ZIP.match(stripped):
        return

    upper = stripped.upper()
    is_region_code = upper in CA_PROVINCES or upper in US_STATES

    if folded in _COUNTRY_ALIASES:
        if not loc.country:
            loc.country = _COUNTRY_ALIASES[folded]
        return

    if _plain(stripped) == "washington dc" and not loc.city and not loc.region:
        loc.city = "Washington"
        _set_region(loc, "DC")
        return

    named = _read_region(stripped, after_city=bool(loc.city))
    if named and not loc.region:
        _set_region(loc, named[0])
        if named[1] and not loc.country:
            loc.country = named[1]
        return
    if (folded in _REGION_BY_NAME and _REGION_BY_NAME[folded] == loc.region
            and folded not in _NAMED_CITIES):
        # "CA-ON - Ontario - Toronto": the region again, not a city ("New
        # York, New York" and "Quebec, Quebec" name one).
        return

    folded_words = folded.split(" ")
    if _names_remote(folded):
        # "Remote", "Remote in US", "Remote in Canada"
        if not loc.city:
            loc.city = "Remote"
        for extra in folded_words:
            if extra in _COUNTRY_ALIASES and not loc.country:
                loc.country = _COUNTRY_ALIASES[extra]
        return

    if loc.city and folded == fold(loc.city):
        return  # "Kraków, Kraków, Poland", duplicated city token

    if not loc.city:
        # "Toronto Canada" as ONE comma token: peel a trailing country word.
        words = stripped.split(" ")
        if len(words) >= 2 and fold(words[-1]) in _COUNTRY_ALIASES:
            loc.city = _titleize(" ".join(words[:-1]))
            if not loc.country:
                loc.country = _COUNTRY_ALIASES[fold(words[-1])]
            return
        loc.city = _titleize(_without_site_words(stripped))
    elif not loc.country and not is_region_code and len(stripped) > 3:
        # Trailing-token country guess ("Kraków, Kraków, Poland"). Only a
        # single proper word or a known multi-word country qualifies,
        # "San Francisco" in a comma city-list must not become a country.
        if (" " not in stripped and folded not in KNOWN_CITIES) or folded in _MULTIWORD_COUNTRIES:
            loc.country = _titleize(stripped)


def _finish(loc: ParsedLocation) -> ParsedLocation:
    if not loc.country and loc.region:
        loc.country = "Canada" if loc.region in CA_PROVINCES else "United States"
    return loc


def _peel_code_prefix(segment: str, country: str) -> tuple[ParsedLocation | None, str]:
    """Split a code-prefixed place ("CA-San Francisco", PwC's state-city
    form; "US-NY-New York"; "Canada-Toronto") into its prefix, as a seed
    ParsedLocation, and the rest. ``country`` ("US"/"CA") is what positive
    evidence says the place is in, and decides whether a leading "CA" is
    California or Canada ("IN" alone could be Indiana or India, so nothing
    is peeled without it). (None, segment) when there is no prefix."""
    seed = ParsedLocation()
    rest = segment
    while True:
        m = _CODE_PREFIX.match(rest)
        if not m:
            break
        word = m.group(1)
        named = _PREFIX_COUNTRIES.get(word) or _PREFIX_COUNTRIES.get(word.lower())
        if word == "CA" and country == "CA":
            named = "CA"
        codes = US_STATES if country == "US" else CA_PROVINCES if country == "CA" else {}
        if named and seed.country in ("", _COUNTRY_NAMES[named]):
            country, seed.country = named, _COUNTRY_NAMES[named]  # "US-USA-Remote"
        elif word.isupper() and word in codes and not seed.region:
            seed.region, seed.region_name = word, codes[word]
        else:
            break
        rest = rest[m.end():]
    if rest == segment:
        return None, segment
    return seed, rest


def _fill_from(loc: ParsedLocation, seed: ParsedLocation) -> None:
    """Give ``loc`` the region and country a code prefix named, where empty."""
    if not loc.region and seed.region:
        loc.region, loc.region_name = seed.region, seed.region_name
    loc.country = loc.country or seed.country


def _classify_prefixed(rest: str, loc: ParsedLocation) -> None:
    """The place after a code prefix: a city even when it shares a state's
    name ("US-New York", "DC-Washington"); an address ("ON-81 Bay Street")
    is not one."""
    place = rest.strip(" .")
    if place[:1].isdigit():
        return
    if not loc.city and fold(place) in KNOWN_CITIES:
        loc.city = _titleize(place)
        return
    _classify_token(rest, loc)


def _clean_token(token: str) -> str:
    """A comma token without its street address. The known city at the end
    of one is kept ("9003 E Shea Blvd Scottsdale" is Scottsdale), and so is
    what stood before a numbered street ("Calgary 8th Ave SW" is Calgary);
    an address alone ("3000 Steeles Avenue East", "Suite 400") is no place."""
    text = token.strip(" .")
    if not text or not any(ch.isdigit() for ch in text):
        return text
    if (_CA_POSTAL.match(text) or _US_ZIP.match(text) or _is_city_name(text)
            or _read_region(text) is not None):
        return text
    words = text.split(" ")
    for size in (3, 2, 1):
        tail = " ".join(words[-size:]).strip(" .")
        if len(words) > size and _is_city_name(tail):
            return tail
    if _UNIT_TOKEN.match(text):
        return ""
    if text[0].isdigit():
        # "9 Myrtle St. Ridgetown": what follows the street is the city.
        lowered = [word.strip(".,").lower() for word in words]
        street = max((k for k, word in enumerate(lowered) if word in _STREET_TYPES), default=0)
        after = words[street + 1:] if street else []
        while after and after[0].strip(".").lower() in _DIRECTIONS:
            after = after[1:]
        if (after and len(after) <= 3 and all(word[:1].isupper() for word in after)
                and not any(ch.isdigit() for ch in "".join(after))):
            return " ".join(after)
        return ""
    return _STREET_SUFFIX.sub(" ", text).strip()


def _city_part(text: str) -> str:
    """The city words of a place token: "Toronto Canada" is Toronto."""
    words = text.strip(" .").split(" ")
    if len(words) >= 2 and fold(words[-1]) in _COUNTRY_ALIASES:
        words = words[:-1]
    return _without_site_words(" ".join(words))


def _read_place(text: str, loc: ParsedLocation) -> None:
    """Fill ``loc`` from a token known to name a place: the city, less the
    country ("Toronto Canada"), state code ("Washington DC") or site word
    ("San Francisco HQ") written after it."""
    if _FACILITY.search(text):
        # A site, not a city; the state it is named after still counts.
        inside = _region_inside(text)
        if inside and not loc.region:
            _set_region(loc, inside)
        return
    words = [word for word in text.strip(" .").split(" ") if word]
    if len(words) >= 2 and fold(words[-1]) in _COUNTRY_ALIASES:
        loc.country = loc.country or _COUNTRY_ALIASES[fold(words[-1])]
        words = words[:-1]
    if len(words) >= 2:
        code = words[-1].replace(".", "")
        if code.isupper() and (code in CA_PROVINCES or code in US_STATES):
            if not loc.region:
                _set_region(loc, code)
            words = words[:-1]
    loc.city = _titleize(_without_site_words(" ".join(words)))


def _guessable_country(text: str) -> bool:
    """A trailing token read as a country nobody listed ("Kraków, Poland"):
    one proper word, or a known multi-word country. "San Francisco" in a
    comma city-list must not become one."""
    stripped = text.strip(" .")
    folded = fold(stripped)
    if len(stripped) <= 3:
        return False
    return (" " not in stripped and folded not in KNOWN_CITIES) or folded in _MULTIWORD_COUNTRIES


def _ca_is_canada(city: str, country: str) -> bool:
    """Whether a bare "CA" after ``city`` is Canada, not California:
    "Toronto, CA", and "Vancouver, CA" on a Canadian board. A city we know
    in California ("San Francisco, CA") or do not know at all keeps the
    state."""
    table = _city_regions()
    name = fold(city)
    if table["US"].get(name) == "CA" or name not in table["CA"]:
        return False
    return country == "CA" or name in table["either"]


def _parse_comma_segment(segment: str, country: str) -> list[ParsedLocation]:
    """ "City, Region, Country"; the same after a venue or an address
    ("MaRS Centre, Toronto, Ontario"); and the comma city-LISTS aggregators
    emit ("Toronto Canada, New York, San Francisco", "US-Chicago,
    US-Atlanta", "San Francisco, CA, Sacramento, CA")."""
    tokens: list[tuple[str, ParsedLocation | None]] = []
    for raw in segment.split(","):
        seed, text = _peel_code_prefix(raw.strip(), country) if country else (None, raw)
        if seed is None:
            text = _clean_token(text)
            if (not text or fold(text) in _NOISE_TOKENS
                    or _CA_POSTAL.match(text) or _US_ZIP.match(text)):
                continue
        tokens.append((text, seed))
    count = len(tokens)
    locs: list[ParsedLocation] = []
    current = ParsedLocation()
    guessed = False  # current.country is a guess ("Poland"), not an alias

    def close() -> None:
        nonlocal current, guessed
        if current.city or current.region or current.country:
            locs.append(_finish(current))
        current, guessed = ParsedLocation(), False

    def region_at(index: int) -> tuple[str, str] | None:
        """What the token at ``index`` names as a region, after a place."""
        if index >= count or tokens[index][1] is not None:
            return None
        return _read_region(tokens[index][0])

    def is_place(index: int) -> bool:
        """A token that can only be a place: no prefix, no region, no
        country and no mode word."""
        if index >= count or tokens[index][1] is not None:
            return False
        folded = fold(tokens[index][0])
        return (folded not in _COUNTRY_ALIASES and not _names_remote(folded)
                and _read_region(tokens[index][0]) is None)

    def is_region_of(index: int, place: str) -> bool:
        """Whether the region-like token at ``index`` is the region of the
        place before it. A state named like a city ("New York",
        "Washington") is the next city of a list when the place is known to
        be elsewhere ("Boston, New York") or more places follow it."""
        named = region_at(index)
        if named is None:
            return False
        if fold(tokens[index][0].strip(" .")) not in _CITY_NAMED_REGIONS:
            return True
        known = _known_regions(_city_part(place))
        if known and named[0] not in known:
            return False
        return not is_place(index + 1)

    def city_at(index: int) -> str:
        """The city a region-like token names at the start of a location:
        "New York, NY", "Washington, DC", "Delaware, OH" and "Ontario, CA"
        are a city and its state, "NY, NY" is New York. "" when the token
        is the region ("Washington, United States", "British Columbia,
        BC", and "Alberta, CA", which is Canada)."""
        after = region_at(index + 1)
        if after is None:
            return ""
        text = tokens[index][0].strip(" .")
        following = tokens[index + 1][0].strip(" .")
        name = fold(text)
        if name not in _REGION_BY_NAME:
            code = text.replace(".", "").upper()
            if code in _CODE_NAMED_CITIES and following.replace(".", "").upper() == code:
                return _CODE_NAMED_CITIES[code]
            return ""
        code = _REGION_BY_NAME[name]
        if name == "district of columbia":
            return ""
        if (following.upper() == "CA" and code in CA_PROVINCES
                and (country == "CA" or name != "ontario")):
            return ""
        if after[0] == code and name not in _CITY_NAMED_REGIONS:
            return ""
        if code in CA_PROVINCES and after[0] in CA_PROVINCES and after[0] != code:
            return ""  # "Ontario, Quebec": two provinces
        if fold(following) in _REGION_BY_NAME:
            third = region_at(index + 2)
            if third is not None and fold(tokens[index + 2][0].strip(" .")) in _REGION_BY_NAME:
                return ""  # "Alabama, Arkansas, Georgia": a list of states
        return text

    i = 0
    while i < count:
        text, seed = tokens[i]
        if seed is not None:
            # A code-prefixed token ("US-Chicago, US-Atlanta") starts a location.
            if current.city:
                close()
            _fill_from(current, seed)
            _classify_prefixed(text, current)
            i += 1
            continue
        folded = fold(text)
        if folded in _COUNTRY_ALIASES:
            if not current.country or guessed:
                current.country, guessed = _COUNTRY_ALIASES[folded], False
            i += 1
            continue
        if _names_remote(folded):
            _classify_token(text, current)
            i += 1
            continue

        named = _read_region(text, after_city=bool(current.city))
        if named is not None:
            code = named[0]
            name = fold(text.strip(" ."))
            city = city_at(i)
            if city and current.region and not current.city and name not in _CITY_NAMED_REGIONS:
                city = ""  # the next state of a list: "Alabama, Arkansas, Georgia"
            if current.city and current.region:
                if not city and not (name in _CITY_NAMED_REGIONS and code != current.region):
                    i += 1  # "Toronto, ON, CA": the country code, or the region again
                    continue
                close()  # "Seattle, WA, New York, NY": the next location
                city = city or text.strip(" .")
            if current.city:
                if text.strip(" .").upper() == "CA" and _ca_is_canada(current.city, country):
                    if not current.country or guessed:
                        current.country, guessed = "Canada", False
                    i += 1
                    continue
                if is_region_of(i, current.city):
                    _set_region(current, code)
                    if named[1] and (not current.country or guessed):
                        current.country, guessed = named[1], False
                    i += 1
                    continue
                close()  # "US-Chicago, New York": another city
                city = city or text.strip(" .")
            elif not city:
                if not current.region:
                    _set_region(current, code)
                    if named[1] and not current.country:
                        current.country = named[1]
                    i += 1
                    continue
                if not (name in _CITY_NAMED_REGIONS and code != current.region):
                    canada = text.strip(" .").upper() == "CA" and current.region in CA_PROVINCES
                    if code != current.region and not canada:
                        close()  # the next region of a list
                        _set_region(current, code)
                        current.country = named[1]
                    i += 1  # else "Texas, TX", or "Ontario, CA" on a Canadian board
                    continue
                city = text.strip(" .")  # "District of Columbia, Washington"
            text = city

        # A place. After a location that is already whole it starts the next
        # one of a list, or is a site in it ("Mississauga, ON, Canada, Head
        # Office").
        if current.city:
            whole = bool(current.region) or (bool(current.country) and not guessed)
            if (current.city == "Remote" or _is_city_name(_city_part(text))
                    or region_at(i + 1) is not None):
                close()
            else:
                if not whole and not current.country and _guessable_country(text):
                    current.country, guessed = _titleize(text.strip(" .")), True
                i += 1
                continue

        # The run of places from here: one city, or a venue and an address
        # before it, or the cities of a list.
        run = [text]
        j = i + 1
        while j < count:
            if is_place(j) or (region_at(j) is not None and not is_region_of(j, run[-1])):
                run.append(tokens[j][0])
                j += 1
            else:
                break
        region = region_at(j)
        if region is not None and region[0] == "CA" and tokens[j][0].strip(" .").upper() == "CA" \
                and _ca_is_canada(_city_part(run[-1]), country):
            region = None  # "Toronto, CA": Canada, read as the country below

        if region is None:
            # No region follows: the first is the city, a known city after it
            # the next of a list, and a last proper word the country. A
            # venue before a city we know is dropped ("Park Royal, West
            # Vancouver"), and a county before "United States" names the
            # state ("Manhasset, Nassau, United States").
            counties = _city_regions()["counties"]["US"]
            in_us = (j < count and tokens[j][1] is None
                     and _COUNTRY_ALIASES.get(fold(tokens[j][0])) == "United States")
            known_at = [k for k, place in enumerate(run)
                        if _is_city_name(_city_part(place))
                        and not (k and in_us and fold(_city_part(place)) in counties)]
            start = known_at[0] if known_at else 0
            _read_place(run[start], current)
            for place in run[start + 1:]:
                part = _city_part(place)
                if _plain(part) == _plain(current.city):
                    continue  # "Kraków, Kraków, Poland"
                if in_us and fold(part) in counties:
                    elsewhere = _known_regions(current.city)
                    if not current.region and (not elsewhere or counties[fold(part)] in elsewhere):
                        _set_region(current, counties[fold(part)])
                    continue
                if in_us:
                    continue  # the country is named: nothing to guess
                if _is_city_name(part):
                    close()
                    _read_place(place, current)
                elif not current.country and _guessable_country(place):
                    current.country, guessed = _titleize(place.strip(" .")), True
            if j < count and tokens[j][1] is None and tokens[j][0].strip(" .").upper() == "CA" \
                    and region_at(j) is not None:
                current.country, guessed = "Canada", False
                j += 1
            i = j
            continue

        # "Venue, Address, City, Region": the place next to the region is
        # the city, unless only an earlier one is a city we know ("Calgary,
        # Quarry Park, AB") and nothing puts it elsewhere.
        known_at = [k for k, place in enumerate(run) if _is_city_name(_city_part(place))]
        chosen = len(run) - 1
        if known_at and known_at[-1] != chosen:
            elsewhere = _known_regions(_city_part(run[known_at[-1]]))
            if not elsewhere or region[0] in elsewhere:
                chosen = known_at[-1]
        for k in known_at:
            if k >= chosen or _plain(_city_part(run[k])) == _plain(_city_part(run[chosen])):
                continue
            # "Toronto, Ottawa, ON": an earlier city of the list.
            earlier = ParsedLocation()
            _read_place(run[k], earlier)
            elsewhere = _known_regions(earlier.city)
            if not earlier.region and (not elsewhere or region[0] in elsewhere):
                _set_region(earlier, region[0])
            locs.append(_finish(earlier))
        _read_place(run[chosen], current)
        if not current.region:
            _set_region(current, region[0])
        if region[1] and (not current.country or guessed):
            current.country, guessed = region[1], False
        i = j + 1
    close()
    return locs


def _parse_segment(segment: str, country: str = "") -> list[ParsedLocation]:
    segment = _PLUS_MORE.sub(" ", segment)
    segment = _PARENTHETICAL.sub(" ", segment)
    # A colon after a mode word is a separator: "Remote: United States".
    segment = segment.replace(":", ", ")
    segment = segment.replace(" - ", ", ").replace(" – ", ", ")
    segment = re.sub(r"\s+", " ", segment).strip(" ,;-")
    segment = _SITE_SUFFIX.sub("", segment)
    if not segment or _LOCATION_COUNT.match(segment) or fold(segment) in _NOISE_SEGMENTS:
        return []

    if country and "," not in segment:
        seed, rest = _peel_code_prefix(segment, country)
        if seed is not None:
            head = rest.split("-", 1)[0].strip()
            if fold(head) in KNOWN_CITIES:
                rest = head  # "US-IL-Chicago-MSO": the office after the city
            if "-" in rest and not rest[:1].isdigit():
                # "US-Alabama-Ozark": the usual parse of "Alabama-Ozark",
                # the prefix filling what it left empty.
                locs = _parse_segment(rest) or [ParsedLocation()]
                _fill_from(locs[0], seed)
                locs[0] = _finish(locs[0])
                return locs if (locs[0].city or locs[0].region or locs[0].country) else []
            # The rest is the place itself, read with the prefix's region
            # already set, so "DC-Washington" is a city, not a state.
            _classify_prefixed(rest, seed)
            return [_finish(seed)]

    # "FXF-US/USA/FXFMKE/Milwaukee": a site hierarchy, the place last.
    if segment.count("/") >= 2 and " / " not in segment and "," not in segment:
        parts = [part.strip() for part in segment.split("/") if part.strip()]
        locs = _parse_segment(parts[-1], country) if parts else []
        named = next((_COUNTRY_ALIASES[fold(part)] for part in parts[:-1]
                      if fold(part) in _COUNTRY_ALIASES), "")
        for loc in locs:
            loc.country = loc.country or named
        return locs

    metro = _METRO.match(segment)
    if metro:
        return [_finish(ParsedLocation(city=_titleize(metro.group(1))))]

    # Taleo hierarchy format "Ontario-Cochrane-Detour Lake" (Region-District-
    # Site, no spaces around dashes). Only when the FIRST dash part is a known
    # region, hyphenated city names (Winston-Salem) must survive.
    if "," not in segment and "-" in segment and " - " not in segment:
        dash_parts = [p.strip() for p in segment.split("-") if p.strip()]
        if len(dash_parts) >= 2 and fold(dash_parts[0]) in _REGION_BY_NAME:
            code = _REGION_BY_NAME[fold(dash_parts[0])]
            region_name = CA_PROVINCES.get(code) or US_STATES.get(code, "")
            return [
                _finish(ParsedLocation(
                    city=_titleize(part), region=code, region_name=region_name,
                ))
                for part in dash_parts[1:]
            ]

    if "," in segment:
        return _parse_comma_segment(segment, country)

    # "Calgary 8th Ave SW": the street after the city is address junk.
    segment = _clean_token(segment)
    words = [w for w in segment.split(" ") if w.strip()]

    # Peel a trailing multi-word country name ("… United States") so the
    # word-wise pass doesn't scatter it ("United" city, "States" dropped),
    # or file a bare "United States" (one alternative of "United States |
    # Canada") as a city.
    tail_country = ""
    for alias_words in _ALIAS_TAILS:
        n = len(alias_words)
        if len(words) >= n and [fold(w) for w in words[-n:]] == alias_words:
            tail_country = _COUNTRY_ALIASES[" ".join(alias_words)]
            words = words[:-n]
            break

    if len(words) > 4:
        # Likely contaminated (a title leaked into the field). Rescue a
        # known city + any region code; drop the rest.
        loc = ParsedLocation(country=tail_country)
        folded_seg = fold(" ".join(words))
        for city in sorted(KNOWN_CITIES, key=len, reverse=True):
            if re.search(rf"(?:^|[^a-z]){re.escape(city)}(?:[^a-z]|$)", folded_seg):
                loc.city = _titleize(city)
                break
        for word in words:
            cleaned = word.strip(" .")
            if (cleaned.isupper() and not loc.region
                    and (cleaned in CA_PROVINCES or cleaned in US_STATES)):
                loc.region = cleaned
                loc.region_name = CA_PROVINCES.get(cleaned) or US_STATES.get(cleaned, "")
        if not loc.region and _FACILITY.search(segment):
            inside = _region_inside(segment)  # "Banner North Colorado Medical Center"
            if inside:
                _set_region(loc, inside)
        if not loc.city and not loc.region:
            return []
        return [_finish(loc)]

    # "Washington DC", "Quebec QC": a city named like a region, then its
    # code. Read word-wise, the name took the region slot and the code
    # became the city ("Dc", in Washington state).
    if len(words) >= 2:
        code = words[-1].replace(".", "")
        head = fold(" ".join(words[:-1]))
        if (code.isupper() and (code in CA_PROVINCES or code in US_STATES)
                and head in _CITY_NAMED_REGIONS):
            loc = ParsedLocation(city=_titleize(" ".join(words[:-1])), country=tail_country)
            _set_region(loc, code)
            return [_finish(loc)]

    # Short comma-less segment ("CA ON Ottawa", "New York", "Remote"):
    # classify word-wise. Two-letter region codes must be UPPERCASE in the
    # source, lowercase "or"/"on"/"in" are English words, not Oregon/Ontario/
    # Indiana. A bare "CA" with a real province elsewhere is Canada.
    loc = ParsedLocation(country=tail_country)
    # A name of several words anywhere in the segment: a region ("British
    # Columbia", "Halifax Nova Scotia") or the country ("United States
    # Virtual"). Not "New York", which alone is the city.
    for size in (4, 3, 2):
        for at in range(len(words) - size + 1):
            name = fold(" ".join(word.strip(" .,") for word in words[at:at + size]))
            if not loc.region and name in _REGION_BY_NAME and name not in _CITY_NAMED_REGIONS:
                _set_region(loc, _REGION_BY_NAME[name])
            elif not loc.country and name in _COUNTRY_ALIASES:
                loc.country = _COUNTRY_ALIASES[name]
            else:
                continue
            words = words[:at] + words[at + size:]
            break
    rest: list[str] = []
    for word in words:
        cleaned = word.strip(" .")
        folded_word = fold(cleaned)
        if folded_word in _NOISE_TOKENS or _CA_POSTAL.match(cleaned) or _US_ZIP.match(cleaned):
            continue
        if cleaned == "CA" and any(
            w.strip(" .").upper() in CA_PROVINCES and w.strip(" .").isupper()
            for w in words if w is not word
        ):
            loc.country = loc.country or "Canada"
        elif (cleaned.isupper() and not loc.region
                and (cleaned in CA_PROVINCES or cleaned in US_STATES)):
            loc.region = cleaned
            loc.region_name = CA_PROVINCES.get(cleaned) or US_STATES.get(cleaned, "")
        elif folded_word in _REGION_BY_NAME and not loc.region:
            code = _REGION_BY_NAME[folded_word]
            loc.region = code
            loc.region_name = CA_PROVINCES.get(code) or US_STATES.get(code, "")
        elif folded_word in _COUNTRY_ALIASES:
            loc.country = loc.country or _COUNTRY_ALIASES[folded_word]  # "Remote US & Canada"
        elif _names_remote(folded_word) and not rest:
            loc.city = "Remote"
        elif cleaned.isupper() and (cleaned in CA_PROVINCES or cleaned in US_STATES):
            continue  # a second code: "Ontario CA" on a Canadian board
        else:
            rest.append(word)
    if rest and all(fold(word.strip(" .")) in _FILLER_WORDS | _AREA_WORDS for word in rest):
        rest = []  # "Anywhere in Canada", "Northern NJ"
    if rest and _FACILITY.search(segment):
        rest = []  # "Rhode Island Hospital": the state, and no city
    if rest:
        loc.city = _titleize(_without_site_words(" ".join(rest)))
    if not loc.city and not loc.region and not loc.country:
        return []
    return [_finish(loc)]


def _share_region(group: list[list[ParsedLocation]]) -> None:
    """Alternatives joined by " / " or " or " share the region written after
    the last: "Maple Ridge / Pitt Meadows, British Columbia" are both in
    BC, and "Waterloo / Ontario" is Waterloo, Ontario. Not a city known to
    be elsewhere ("New York / San Francisco, CA")."""
    if len(group) < 2 or not group[-1] or not group[-1][0].region:
        return
    donor = group[-1][0]
    took = False
    for alternative in group[:-1]:
        for loc in alternative:
            if not loc.city or loc.city == "Remote" or loc.region:
                continue
            if loc.country and loc.country != donor.country:
                continue
            elsewhere = _known_regions(loc.city)
            if elsewhere and donor.region not in elsewhere:
                continue
            _set_region(loc, donor.region)
            loc.country = donor.country
            took = True
    if took and not donor.city:
        group[-1].remove(donor)  # it was the region of the others, not a place


def parse_locations(raw: str, country: str = "", *,
                    infer_region: bool = True) -> list[ParsedLocation]:
    """Parse a raw scraped location string into structured locations.
    ``country`` ("US"/"CA", only from positive evidence: a one-country
    board, na_location's reading) lets a code-prefixed place read as its
    region and city ("CA-San Francisco" is California on a US row), and
    picks the province or state of a city named alone (``infer_region``:
    "Vancouver" is British Columbia on a Canadian row)."""
    if not raw or not raw.strip():
        return []
    # "|" joins a board's multi-location list ("San Francisco, CA | New York
    # City, NY") like ";" does, except inside parentheses: "Remote (United
    # States | Canada)" keeps its pipe, and the segment parse drops the
    # parenthetical whole. Within one of those, " / " and lowercase " or "
    # separate alternatives ("US / Canada", "Ottawa or Calgary ON").
    # Lowercase-only: uppercase "OR" is Oregon. (Yes, this would split
    # "Truth or Consequences, NM"; the trade is worth it.)
    raw = _ADDRESS_LINE_BREAK.sub(r"\1, ", _COUNTRY_SLASH.sub(r"\1 / \2", raw))
    out: list[ParsedLocation] = []
    seen: set[tuple[str, str, str]] = set()
    for chunk in re.split(r"[;\n•]+|\|(?![^()]*\))", raw):
        group = [_parse_segment(segment, country)
                 for segment in re.split(r"(?:\s+/\s+|\s+or\s+)(?![^()]*\))", chunk)]
        _share_region(group)
        for loc in (loc for alternative in group for loc in alternative):
            if loc.city and _FACILITY.search(loc.city):
                loc.city = ""  # "Rhode Island Hospital": a site, not a city
            if infer_region:
                _infer_region(loc, country)
                _finish(loc)
            if not (loc.city or loc.region or loc.country):
                continue
            key = (fold(loc.city), loc.region, fold(loc.country))
            if key in seen:
                continue
            seen.add(key)
            out.append(loc)
    return out


def location_display(locations: list[ParsedLocation]) -> str:
    """Human display: 'Ottawa, ON, Canada' or 'Ottawa, ON, Canada · +2 more'."""
    if not locations:
        return ""
    head = locations[0]
    parts = [p for p in (head.city, head.region or head.region_name, head.country) if p]
    label = ", ".join(parts)
    extra = len(locations) - 1
    return f"{label} · +{extra} more" if extra > 0 else label


def location_search_blob(locations: list[ParsedLocation]) -> str:
    """Pipe-delimited folded tokens for exact token-boundary LIKE matching."""
    chunks: list[str] = []
    for loc in locations:
        tokens: list[str] = []
        for value in (loc.city, loc.region, loc.region_name, loc.country):
            folded = fold(value)
            if folded and folded not in tokens:
                tokens.append(folded)
        if tokens:
            chunks.append("|" + "|".join(tokens) + "|")
    return "".join(chunks)


def location_tag_tokens(tag: str) -> list[str]:
    """Tokens a user filter tag must ALL match ('Ottawa, ON' → city + region)."""
    tag = (tag or "").strip()
    if not tag:
        return []
    # Read as typed: a row stored before a bare city got its province carries
    # no region token, so the tag "Toronto" must not ask for "on".
    locs = parse_locations(tag, infer_region=False)
    if not locs or not locs[0].city:
        folded = fold(tag)
        return [folded] if folded else []
    tokens = [fold(locs[0].city)]
    if locs[0].region:
        tokens.append(fold(locs[0].region))
    return [t for t in tokens if t]


def is_location_count(raw: str) -> bool:
    """Whether a location is only Workday's count of places ("10 Locations")."""
    return bool(_LOCATION_COUNT.match((raw or "").strip()))


def location_fields(raw: str, country: str = "") -> dict:
    """Column values for ScrapedJob(**fields), shared by every ingest path.
    ``country`` as for parse_locations."""
    locs = parse_locations(raw or "", country)
    if not locs:
        return {"city": "", "region": "", "locations_json": [], "location_search": ""}
    return {
        "city": fold(locs[0].city),
        "region": locs[0].region,
        "locations_json": [asdict(l) for l in locs],
        "location_search": location_search_blob(locs),
    }


# ─── Workday path slugs ──────────────────────────────────────────────────────
# A Workday posting listed as "3 Locations" names its primary location only
# in its path, every space and separator turned into a dash: "Toronto-ON",
# "Mountain-View-CA-USA", "USA---Hazelwood-MO", "IL-Rosemont",
# "New-York-NY---225-Liberty-Street". A run of dashes starts a new part; a
# single dash is a space inside a name or a separator, told apart by the
# region codes and names around it.

_SLUG_PARTS = re.compile(r"-{2,}")
# A whole part that is only a sales region: "AMER---Canada---Ontario---...".
_SLUG_AREA_PARTS = {"amer", "americas", "emea", "apac", "latam", "noram"}
# Trailing words naming a site, not the city: "Chicago-Metro", "DALLAS-OFFICE",
# Autodesk's "Colorado---OffsiteHome".
_SLUG_SITE_WORDS = {"metro", "area", "office", "campus", "hq", "plant", "site", "offsitehome"}
# Workday drops non-ASCII letters: "Montréal" -> "Montral".
_SLUG_FIXUPS = {"montral": "Montreal", "qubec": "Quebec"}
# Names spelled out in another form: BMO's "VILLE-DE-QUEBEC-QC-CAN".
_SLUG_PHRASES = {("ville", "de", "quebec"): ("Quebec", "City")}
# A word that goes on naming the place after a city we know ("Chicago-
# Heights", "Miami-Beach"), where any other word names a site in it:
# Lumentum's "USA---CA---San-Jose-Ridder" is its Ridder Park site in San Jose.
_PLACE_NAME_WORDS = {
    "bay", "beach", "center", "centre", "city", "court", "creek", "crossing",
    "estates", "falls", "gardens", "grove", "hall", "harbor", "harbour",
    "heights", "hill", "hills", "island", "junction", "lake", "lakes",
    "locks", "mill", "mills", "park", "ridge", "shores", "springs",
    "station", "township", "twp", "valley", "village",
}
# ((folded words), value) entries, longest first.
_SLUG_COUNTRY_WORDS = {
    "US": ((("united", "states", "of", "america"), "US"), (("united", "states"), "US"),
           (("usa",), "US"), (("us",), "US")),
    "CA": ((("canada",), "CA"), (("can",), "CA"), (("ca",), "CA")),
}
_SLUG_REGION_NAMES = {
    country: sorted(((tuple(name.lower().split()), code) for code, name in codes.items()),
                    key=lambda entry: len(entry[0]), reverse=True)
    for country, codes in (("US", US_STATES), ("CA", CA_PROVINCES))
}
# Cities a slug may name with no region ("Los-Angeles", "Ottawa-Canada").
_SLUG_KNOWN_CITIES = _NAMED_CITIES | {"remote"}


def _slug_match(words: list[str], at: int, entries) -> tuple[int, str]:
    """(length, value) of the longest entry starting at ``words[at]``,
    (0, "") for none."""
    for entry, value in entries:
        if tuple(w.lower() for w in words[at:at + len(entry)]) == entry:
            return len(entry), value
    return 0, ""


def _slug_country_run(words: list[str], at: int, countries) -> int:
    """Where the run of country words starting at ``at`` ends."""
    while at < len(words):
        k, _ = _slug_match(words, at, countries)
        if not k:
            break
        at += k
    return at


def _scan_slug_part(words: list[str], country: str, first: bool) -> tuple[list[str], str]:
    """(city words, region code) of one part of a slug."""
    codes = US_STATES if country == "US" else CA_PROVINCES
    countries = _SLUG_COUNTRY_WORDS[country]
    names = _SLUG_REGION_NAMES[country]

    def is_code(word: str) -> bool:
        return word in codes and word.isupper()

    i, region = 0, ""
    # Leading country words and region codes ("USA-IL-Chicago", "IL-Rosemont"),
    # and a site number at the very start ("3572-Macon-GA").
    while i < len(words):
        k, _ = _slug_match(words, i, countries)
        if k:
            i += k
        elif is_code(words[i]) and not region:
            region, i = words[i], i + 1
        elif first and i == 0 and words[i].isdigit():
            i += 1
        else:
            break
    # A region name, then nothing but country words ("California---San-
    # Francisco") or a remote marker ("Texas-Remote").
    k, code = _slug_match(words, i, names)
    if k:
        rest = words[_slug_country_run(words, i + k, countries):]
        if not rest:
            return [], region or code
        if len(rest) == 1 and rest[0].lower().startswith("remote"):
            return ["Remote"], region or code
    city: list[str] = []
    while i < len(words) and not words[i][:1].isdigit():
        if city:
            if is_code(words[i]):
                return city, region or words[i]
            k, code = _slug_match(words, i, names)
            if k:
                return city, region or code
            if _slug_match(words, i, countries)[0]:
                break
        city.append(words[i])
        i += 1
    return city, region


def _slug_words(part: str) -> list[str]:
    """The words of one slug part, with Workday's spellings fixed up."""
    words = [_SLUG_FIXUPS.get(w.lower(), w) for w in part.split("-") if w]
    out: list[str] = []
    i = 0
    while i < len(words):
        for phrase, name in _SLUG_PHRASES.items():
            if tuple(w.lower() for w in words[i:i + len(phrase)]) == phrase:
                out.extend(name)
                i += len(phrase)
                break
        else:
            out.append(words[i])
            i += 1
    return out


def _known_city_head(city: list[str]) -> list[str]:
    """A city we know at the head of ``city`` when the words after it name a
    site, not more of the place ("San Jose Ridder" is San Jose; "Chicago
    Heights" stays whole). ``city`` itself when there is none."""
    for k in range(len(city) - 1, 0, -1):
        if (fold(" ".join(city[:k])) in _NAMED_CITIES
                and city[k].lower() not in _PLACE_NAME_WORDS):
            return city[:k]
    return city


def _slug_names_foreign_place(slug: str, city: str) -> bool:
    """Whether a slug names a place outside the US and Canada, read as
    na_location.hint_region reads one: foreign as written or with dashes as
    spaces, or ending in a foreign code. A city we know here is set aside
    first, so BDO Canada's bare "London" is London, Ontario, while
    "London-UK" and "London---United-Kingdom" stay foreign."""
    rest = slug or ""
    if fold(city) in _SLUG_KNOWN_CITIES:
        words = r"[-\s]+".join(re.escape(word) for word in fold(city).split())
        rest = re.sub(rf"(?<![A-Za-z]){words}(?![A-Za-z])", "-", rest, count=1,
                      flags=re.IGNORECASE)
    spaced = rest.replace("-", " ")
    tokens = spaced.split()
    if tokens and tokens[-1] in FOREIGN_CODES:
        return True
    return FOREIGN in (region_of(rest), region_of(spaced))


def parse_location_slug(slug: str, country: str) -> ParsedLocation | None:
    """The primary location a Workday path slug names, or None when it names
    none we can trust. ``country`` ("US"/"CA", from positive evidence: the
    slug's own na_location reading, a one-country board) decides which
    region codes and names count ("CA" is California on a US slug, Canada
    on a Canadian one); the caller has none for a slug that names no North
    American place ("Sailauf-DE"), so that one is never read as Delaware.
    Nor is a slug that names a foreign place read with a one-country
    board's registry country: "IN-Bengaluru" on a US board is not Indiana,
    "PRAGUE-DC" not Washington. A city with no region must be one we know
    ("Los-Angeles", "Remote-USA"), so a company or site name
    ("TELUS-CAN-BC-510-...") never becomes one."""
    if country not in _SLUG_COUNTRY_WORDS:
        return None
    city: list[str] = []
    region = ""
    placed = False           # a part before this one named the country or region
    site_may_follow = False  # the city's part came after such a part
    for index, part in enumerate(_SLUG_PARTS.split(slug or "")):
        words = _slug_words(part)
        if not words or (not city and len(words) == 1 and words[0].lower() in _SLUG_AREA_PARTS):
            continue
        if index and words[0][:1].isdigit():
            break  # "Toronto---100-Adelaide-St-W": the address
        part_city, part_region = _scan_slug_part(words, country, first=index == 0)
        if city and part_city:
            break  # a site after the city: "Toronto---Bay-St"
        if part_city:
            # The city's own region beats an earlier part's:
            # "Maryland---Washington-DC-Metro" is Washington, DC.
            city, region = part_city, part_region or region
            site_may_follow = placed
        else:
            region = region or part_region
            placed = True
    while city and city[-1].lower() in _SLUG_SITE_WORDS:
        city.pop()
    if site_may_follow and fold(" ".join(city)) not in _SLUG_KNOWN_CITIES:
        # "USA---CA---San-Jose-Ridder", "Canada---Ottawa-Bill-Leathem": the
        # country and region come first, then the city and its site.
        city = _known_city_head(city)
    if len(city) == 1 and (city[0].lower().startswith("remote") or city[0].lower() == "virtual"):
        city = ["Remote"]  # "REMOTETELETRAVAIL-ON-CAN", BMO's "Virtual-IL-USA"
    if city and city[0] == "St":
        city[0] = "St."  # "St-Louis-MO", as "St. Louis, MO" parses
    name = _titleize(" ".join(city))
    if name and not region and fold(name) not in _SLUG_KNOWN_CITIES:
        return None
    if not name and not region:
        return None
    if _slug_names_foreign_place(slug, name):
        return None  # a board's country is no reason to read it as one of ours
    loc = ParsedLocation(city=name, region=region,
                         region_name=US_STATES.get(region) or CA_PROVINCES.get(region, ""))
    if not region:
        loc.country = _COUNTRY_NAMES[country]
    return _finish(loc)


def hint_location_fields(slug: str, country: str) -> dict:
    """city/region/location_search from a Workday path slug, for a row whose
    own location names no place ("3 Locations"), so the city filter can find
    it; {} when the slug names none we can trust (parse_location_slug). No
    locations_json: the card keeps its "3 Locations" text rather than pass
    the primary location off as the only one."""
    loc = parse_location_slug(slug, country)
    if loc is None:
        return {}
    _infer_region(loc, country)  # "Toronto": the slug names no province
    if loc.region:
        loc.country = "Canada" if loc.region in CA_PROVINCES else "United States"
    return {"city": fold(loc.city), "region": loc.region,
            "location_search": location_search_blob([loc])}
