"""Location parser tests seeded with real prod formats (sampled 2026-07-15)."""

import pytest

from backend.services.location_parser import (
    fold,
    location_display,
    location_fields,
    location_search_blob,
    location_tag_tokens,
    parse_location_slug,
    parse_locations,
)


def first(raw):
    locs = parse_locations(raw)
    assert locs, f"expected at least one location for {raw!r}"
    return locs[0]


def test_fold_strips_diacritics_and_case():
    assert fold("Kraków") == "krakow"
    assert fold("  Montréal ") == "montreal"
    assert fold("OTTAWA") == "ottawa"


def test_city_region_country_triple():
    loc = first("Ottawa, Ontario, Canada")
    assert (loc.city, loc.region, loc.country) == ("Ottawa", "ON", "Canada")
    assert loc.region_name == "Ontario"


def test_city_code_country_code():
    loc = first("Ottawa, ON, CA")
    assert (loc.city, loc.region, loc.country) == ("Ottawa", "ON", "Canada")


def test_city_code_can():
    loc = first("Ottawa, ON, CAN")
    assert loc.country == "Canada"


def test_us_city_state():
    loc = first("Hawthorne, CA")
    assert (loc.city, loc.region, loc.country) == ("Hawthorne", "CA", "United States")


def test_postal_code_dropped():
    loc = first("Dorval, QC, CAN, H4S 1Y9")
    assert (loc.city, loc.region, loc.country) == ("Dorval", "QC", "Canada")


def test_no_comma_space_run():
    loc = first("CA   ON Ottawa")
    assert loc.city == "Ottawa"
    assert loc.region == "ON"
    assert loc.country == "Canada"


def test_parenthetical_noise_dropped():
    assert first("Ottawa (Downtown) ON").city == "Ottawa"
    assert first("Canada - Ottawa (Bill Leathem)").city == "Ottawa"
    assert first("Ottawa (2 Locations)").city == "Ottawa"


def test_plus_more_suffix_dropped():
    loc = first("Ottawa, ON, Canada (+2 more)")
    assert loc.city == "Ottawa"


def test_metro_area():
    assert first("Greater Ottawa Metropolitan Area").city == "Ottawa"
    assert first("Greater Toronto Area").city == "Toronto"


def test_multi_location_semicolons():
    locs = parse_locations("Ottawa,Ontario,Canada; Kraków,Kraków,Poland; Łódź,Łódź,Poland")
    assert [l.city for l in locs] == ["Ottawa", "Kraków", "Łódź"]
    assert locs[0].country == "Canada"
    assert locs[1].country == "Poland"


def test_junk_title_contamination_keeps_known_city():
    loc = first("Ottawa (Downtown) Platform DevOps Analyst (Cloud Databases) Recent Graduate ON")
    assert loc.city == "Ottawa"
    assert loc.region == "ON"


def test_remote_us():
    loc = first("Remote - US")
    assert loc.city == "Remote"
    assert loc.country == "United States"


def test_country_only():
    loc = first("Canada")
    assert loc.city == ""
    assert loc.country == "Canada"


def test_display_single_and_multi():
    single = parse_locations("Ottawa, Ontario, Canada")
    assert location_display(single) == "Ottawa, ON, Canada"
    multi = parse_locations("Ottawa,Ontario,Canada; Kraków,Kraków,Poland; Łódź,Łódź,Poland")
    assert location_display(multi) == "Ottawa, ON, Canada · +2 more"
    assert location_display([]) == ""


def test_search_blob_token_boundaries():
    blob = location_search_blob(parse_locations("Ottawa, Ontario, Canada"))
    assert "|ottawa|" in blob
    assert "|on|" in blob
    assert "|ontario|" in blob
    assert "|canada|" in blob
    # Toronto must NOT be findable in an Ottawa blob, even as a substring.
    assert "|toronto|" not in blob


def test_search_blob_folds_diacritics():
    blob = location_search_blob(parse_locations("Kraków, Poland"))
    assert "|krakow|" in blob


def test_tag_tokens_plain_city():
    assert location_tag_tokens("Ottawa") == ["ottawa"]


def test_tag_tokens_city_with_region():
    assert location_tag_tokens("Ottawa, ON") == ["ottawa", "on"]
    assert location_tag_tokens("Ottawa, Ontario") == ["ottawa", "on"]


def test_tag_tokens_unparseable_falls_back_to_fold():
    assert location_tag_tokens("kanata") == ["kanata"]


def test_location_fields_shape():
    fields = location_fields("Ottawa, ON, CA")
    assert fields["city"] == "ottawa"
    assert fields["region"] == "ON"
    assert fields["locations_json"][0]["city"] == "Ottawa"
    assert "|ottawa|" in fields["location_search"]


def test_location_fields_empty():
    fields = location_fields("")
    assert fields == {"city": "", "region": "", "locations_json": [], "location_search": ""}


# --- Real prod strings that misparsed on 2026-07-16 --------------------------

def test_lowercase_or_is_a_separator_not_oregon():
    locs = parse_locations("Ottawa or Calgary ON")
    cities = {l.city for l in locs}
    assert "Ottawa" in cities
    assert "Calgary" in cities
    assert all(l.region != "OR" for l in locs), "lowercase 'or' must never be Oregon"


def test_city_token_with_trailing_country_word():
    loc = first("Toronto Canada, San Francisco, Remote in US, Remote in Canada")
    assert loc.city == "Toronto"
    assert loc.country == "Canada"


def test_comma_separated_city_list_yields_multiple_cities():
    locs = parse_locations("Toronto Canada, San Francisco, Remote in US, Remote in Canada")
    cities = {l.city for l in locs}
    assert "Toronto" in cities
    assert "San Francisco" in cities
    # "San Francisco" must NOT be swallowed as a country.
    assert all(l.country != "San Francisco" for l in locs)


def test_remote_colon_country():
    loc = first("Remote: United States")
    assert loc.city == "Remote"
    assert loc.country == "United States"


def test_street_address_junk_stripped():
    loc = first("Calgary   8th Ave SW (4 Locations)")
    assert loc.city == "Calgary"


def test_slash_separated_countries():
    locs = parse_locations("US / Canada")
    countries = {l.country for l in locs}
    assert countries == {"United States", "Canada"}
    assert all(not l.city or l.city == "Remote" for l in locs)


def test_word_path_recognizes_full_state_names():
    loc = first("Remote   Michigan United States (4 Locations)")
    assert loc.city == "Remote"
    assert loc.region == "MI"
    assert loc.country == "United States"


def test_word_path_city_before_state_name():
    loc = first("Holland Michigan United States (4 Locations)")
    assert loc.city == "Holland"
    assert loc.region == "MI"


def test_uppercase_or_with_comma_still_oregon():
    loc = first("Portland, OR")
    assert (loc.city, loc.region) == ("Portland", "OR")


def test_taleo_hyphen_hierarchy():
    # Taleo careersection format: Region-District-Site, no spaces around dashes.
    locs = parse_locations("Ontario-Cochrane-Detour Lake")
    cities = {l.city for l in locs}
    assert "Cochrane" in cities
    assert "Detour Lake" in cities
    assert all(l.region == "ON" for l in locs)


def test_hyphenated_city_names_survive():
    loc = first("Winston-Salem, NC")
    assert (loc.city, loc.region) == ("Winston-Salem", "NC")


def test_workday_location_count_is_not_a_city():
    # Workday lists a multi-location posting as "15 Locations"; parsed
    # word-wise it became the city "15", which the card would show as the place.
    for raw in ("15 Locations", "2 locations", "1 Location"):
        assert parse_locations(raw) == []
        assert location_fields(raw)["city"] == ""
    # Only a whole segment: a real place beside it still parses.
    assert first("Toronto, ON; 3 Locations").city == "Toronto"


def _matches(tag, raw):
    blob = location_fields(raw)["location_search"]
    return all(f"|{token}|" in blob for token in location_tag_tokens(tag))


def test_pipe_separates_locations_like_a_semicolon():
    # Real prod strings (Anthropic, Greenhouse; 2026-09). Read as one
    # comma list they became "San Francisco, DC": the New York City and
    # Seattle postings never matched those cities' filters.
    raw = "San Francisco, CA | New York City, NY | Seattle, WA"
    locs = parse_locations(raw)
    assert [(l.city, l.region) for l in locs] == [
        ("San Francisco", "CA"), ("New York City", "NY"), ("Seattle", "WA")]
    for tag in ("San Francisco", "New York", "Seattle"):
        assert _matches(tag, raw), tag
    assert _matches("New York", "San Francisco, CA | New York City, NY | Washington, DC")
    both = "Remote-Friendly, United States; San Francisco, CA | New York City, NY"
    assert _matches("San Francisco", both) and _matches("New York", both)
    assert [l.city for l in parse_locations("Toronto, ON | Austin, TX")] == ["Toronto", "Austin"]


def test_pipe_inside_parentheses_is_not_a_separator():
    # 1Password's "Remote (United States | Canada)": the alternatives are
    # the parenthetical, which the segment parse drops.
    assert [(l.city, l.country) for l in parse_locations("Remote (United States | Canada)")] == [
        ("Remote", "")]
    assert [(l.city, l.country) for l in parse_locations(
        "Remote-Friendly (Travel-Required) | San Francisco, CA")] == [
        ("Remote", ""), ("San Francisco", "United States")]


def test_a_slash_inside_parentheses_is_not_a_separator():
    assert _places("Remote (US/Canada)") == [("Remote", "", "")]
    assert _places("Remote (US / Canada)") == [("Remote", "", "")]
    assert _places("Remote (Toronto or Vancouver)") == [("Remote", "", "")]


def test_bare_multiword_country_is_a_country_not_a_city():
    assert [(l.city, l.country) for l in parse_locations("United States | Canada")] == [
        ("", "United States"), ("", "Canada")]


def _places(raw, country=""):
    return [(l.city, l.region, l.country) for l in parse_locations(raw, country)]


@pytest.mark.parametrize("raw, country, places", [
    # PwC's state-city form, on a US board.
    ("CA-San Francisco", "US", [("San Francisco", "CA", "United States")]),
    ("NY-New York", "US", [("New York", "NY", "United States")]),
    ("DC-Washington", "US", [("Washington", "DC", "United States")]),
    ("MO-St. Louis", "US", [("St. Louis", "MO", "United States")]),
    ("NC-Winston-Salem", "US", [("Winston-Salem", "NC", "United States")]),
    # A leading "CA" is Canada when the evidence says Canada.
    # (Its province is the gazetteer's: the string names none.)
    ("CA-Toronto", "CA", [("Toronto", "ON", "Canada")]),
    ("CA-ON - Ontario - Toronto", "CA", [("Toronto", "ON", "Canada")]),
    ("CA-Ontario-Windsor", "CA", [("Windsor", "ON", "Canada")]),
    # Country-prefixed forms (Snowflake, Stripe, CIBC).
    ("US-NY-New York", "US", [("New York", "NY", "United States")]),
    ("US-Alabama-Ozark", "US", [("Ozark", "AL", "United States")]),
    ("US-IL-Chicago-MSO", "US", [("Chicago", "IL", "United States")]),
    ("WI-Milwaukee, 411 E Wisconsin Ave Ste 1850", "US",
     [("Milwaukee", "WI", "United States")]),
    ("US-Chicago, US-New York; Canada-Toronto", "US", [
        ("Chicago", "IL", "United States"), ("New York", "NY", "United States"),
        ("Toronto", "ON", "Canada")]),
    # SoFi: a prefix starts the next place even before a city we don't know.
    ("NY-New York, FL-Jacksonville, UT-Cottonwood Heights", "US", [
        ("New York", "NY", "United States"), ("Jacksonville", "FL", "United States"),
        ("Cottonwood Heights", "UT", "United States")]),
    ("QC-1155 Bl. Rene Levesque-Virtual", "CA", [("", "QC", "Canada")]),  # an address
])
def test_code_prefixed_place(raw, country, places):
    assert _places(raw, country) == places


def test_code_prefix_is_read_only_with_positive_evidence():
    # Without a country (every caller but the crawl's), nothing changes:
    # "IN-Bengaluru" is India, "DE-Berlin" Germany, not Indiana or Delaware.
    assert _places("CA-San Francisco") == [("CA-San Francisco", "", "")]
    assert _places("IN-Bengaluru") == [("IN-Bengaluru", "", "")]
    # "New York, New York" keeps its city: a repeated region name is only
    # skipped when it is not also a city.
    assert _places("New York, New York") == [("New York", "NY", "United States")]
    assert _places("Quebec, Quebec, Canada") == [("Quebec", "QC", "Canada")]


@pytest.mark.parametrize("slug, country, place", [
    ("Toronto-ON", "CA", ("Toronto", "ON")),
    ("Toronto-Ontario-Canada", "CA", ("Toronto", "ON")),
    ("MONTRAL-Quebec-Canada", "CA", ("Montreal", "QC")),  # "Montréal", accent dropped
    ("REMOTETELETRAVAIL-ON-CAN", "CA", ("Remote", "ON")),
    ("AMER---Canada---Ontario---Toronto---University-Ave", "CA", ("Toronto", "ON")),
    ("Toronto---100-Adelaide-St-W", "CA", ("Toronto", "")),
    ("Mountain-View-CA-USA", "US", ("Mountain View", "CA")),
    ("USA---Hazelwood-MO", "US", ("Hazelwood", "MO")),
    ("IL-Rosemont", "US", ("Rosemont", "IL")),
    ("USA-NY-New-York-City", "US", ("New York City", "NY")),
    ("New-York-City-New-York", "US", ("New York City", "NY")),
    ("New-York-NY---225-Liberty-Street", "US", ("New York", "NY")),
    ("Washington-DC", "US", ("Washington", "DC")),
    ("Maryland---Washington-DC-Metro---Remote", "US", ("Washington", "DC")),
    ("California---San-Francisco", "US", ("San Francisco", "CA")),
    ("St-Louis-MO", "US", ("St. Louis", "MO")),
    ("3572-Macon-GA-Home-Office", "US", ("Macon", "GA")),
    ("Texas-Remote", "US", ("Remote", "TX")),
    ("USA---Remote", "US", ("Remote", "")),
    ("Los-Angeles", "US", ("Los Angeles", "")),
    ("New-York", "US", ("", "NY")),
    # BDO Canada's bare "London" is London, Ontario, though it reads foreign.
    ("London", "CA", ("London", "")),
])
def test_workday_slug_names_the_primary_location(slug, country, place):
    loc = parse_location_slug(slug, country)
    assert loc is not None and (loc.city, loc.region) == place


@pytest.mark.parametrize("slug, country", [
    ("TELUS-CAN-BC-510-W-Georgia-St", "CA"),  # a company and an address
    ("Hawkesbury", "CA"),                     # no region, not a city we know
    ("Bangalore", ""),                        # no North American evidence
    # A foreign place is not read with a one-country board's country.
    ("IN-Bengaluru", "US"),                   # not Bengaluru, Indiana
    ("PRAGUE-DC", "US"),                      # P&G: not Prague, DC
    ("IE-Dublin-CA", "US"),                   # the code prefix names Ireland
    ("San-Pedro-Garza-Garcia-NL-MX", "CA"),   # Mexico's Nuevo Leon, not Newfoundland
    ("London---United-Kingdom", "CA"),        # the known city is not the evidence
    ("London-UK", "CA"),
    ("United-Kingdom---Remote", "US"),
])
def test_workday_slug_it_cannot_trust(slug, country):
    assert parse_location_slug(slug, country) is None


@pytest.mark.parametrize("slug, country, place", [
    # Real hint gaps (2026-09 crawl dump).
    ("VILLE-DE-QUEBEC-QC-CAN", "CA", ("Quebec City", "QC")),  # BMO, in French
    ("VILLE-DE-QUBEC-QC-CAN", "CA", ("Quebec City", "QC")),   # accent dropped
    ("Virtual-IL-USA", "US", ("Remote", "IL")),               # BMO
    ("Virtual-USA", "US", ("Remote", "")),
    # Lumentum's sites after a city we know, once the country and region
    # have come first.
    ("USA---CA---San-Jose-Ridder", "US", ("San Jose", "CA")),
    ("USA---CA---San-Jose-Rose", "US", ("San Jose", "CA")),
    ("Canada---Ottawa-Bill-Leathem", "CA", ("Ottawa", "")),
    # A word that goes on naming the place keeps the whole name.
    ("USA---IL---Chicago-Heights", "US", ("Chicago Heights", "IL")),
    ("USA---IL---Arlington-Heights", "US", ("Arlington Heights", "IL")),
    ("Arlington-Heights-IL", "US", ("Arlington Heights", "IL")),
    ("USA---FL---Miami-Beach", "US", ("Miami Beach", "FL")),
    # Without the country or region first, a city is never cut short.
    ("San-Jose-Ridder-CA", "US", ("San Jose Ridder", "CA")),
])
def test_workday_slug_hint_gaps(slug, country, place):
    loc = parse_location_slug(slug, country)
    assert loc is not None and (loc.city, loc.region) == place


def test_hint_gap_slugs_are_found_by_their_city_filters():
    from backend.services.location_parser import hint_location_fields

    blob = hint_location_fields("VILLE-DE-QUEBEC-QC-CAN", "CA")["location_search"]
    assert all(f"|{token}|" in blob for token in location_tag_tokens("Quebec City, QC"))
    blob = hint_location_fields("USA---CA---San-Jose-Ridder", "US")["location_search"]
    assert all(f"|{token}|" in blob for token in location_tag_tokens("San Jose, CA"))


# ─── Real strings from the 2026-12 inventory crawl (251,676 postings) ────────


@pytest.mark.parametrize("raw, place", [
    # production filed New York under a city called "Ny" and Washington, DC
    # under "Dc" in Washington state.
    ("New York, NY", ("New York", "NY", "United States")),
    ("New York, NY, United States", ("New York", "NY", "United States")),
    ("New York, NY (Hybrid)", ("New York", "NY", "United States")),
    ("NY, NY", ("New York", "NY", "United States")),
    ("Washington, DC", ("Washington", "DC", "United States")),
    ("Washington, D.C.", ("Washington", "DC", "United States")),
    ("Washington DC", ("Washington", "DC", "United States")),
    ("Washington, DC, United States", ("Washington", "DC", "United States")),
    ("Washington, District of Columbia, United States", ("Washington", "DC", "United States")),
    ("Québec, QC", ("Québec", "QC", "Canada")),
    ("Quebec, QC, Canada", ("Quebec", "QC", "Canada")),
])
def test_a_city_named_like_a_region_is_the_city_when_its_region_follows(raw, place):
    assert _places(raw) == [place]


@pytest.mark.parametrize("raw, place", [
    ("Washington, United States", ("", "WA", "United States")),
    ("New York, United States", ("", "NY", "United States")),
    ("Quebec, Canada", ("", "QC", "Canada")),
])
def test_a_region_name_with_no_region_after_it_is_still_the_region(raw, place):
    assert _places(raw) == [place]


@pytest.mark.parametrize("raw, place", [
    ("Seattle, Washington, United States", ("Seattle", "WA", "United States")),
    ("Kent, Washington", ("Kent", "WA", "United States")),
    ("Marcy, New York", ("Marcy", "NY", "United States")),
    ("Albany, New York, us", ("Albany", "NY", "United States")),
    ("Brooklyn, New York", ("Brooklyn", "NY", "United States")),
    ("New York City, New York, United States", ("New York City", "NY", "United States")),
])
def test_a_state_named_like_a_city_is_the_state_after_a_city(raw, place):
    # Read as a second city, the state left the first one without a region.
    assert _places(raw) == [place]


def test_a_city_list_still_splits_at_a_city_named_like_a_state():
    assert [l.city for l in parse_locations("Toronto Canada, New York, San Francisco")] == [
        "Toronto", "New York", "San Francisco"]
    # Boston is in Massachusetts, so "New York" beside it is another city.
    assert [(l.city, l.region) for l in parse_locations("Boston, New York")] == [
        ("Boston", "MA"), ("New York", "NY")]


@pytest.mark.parametrize("raw, place", [
    ("San Mateo, CA United States", ("San Mateo", "CA", "United States")),
    ("Cambridge, MA USA", ("Cambridge", "MA", "United States")),
    ("Toronto, ON Canada", ("Toronto", "ON", "Canada")),
    ("Scottsdale, AZ 85260", ("Scottsdale", "AZ", "United States")),
    ("Toronto, ON M5V 2T6", ("Toronto", "ON", "Canada")),
    ("Toronto, ON Hub", ("Toronto", "ON", "Canada")),
])
def test_a_region_code_may_carry_its_country_postal_code_or_a_site_word(raw, place):
    assert _places(raw) == [place]


@pytest.mark.parametrize("raw, place", [
    ("Toronto, ONT, Canada", ("Toronto", "ON", "Canada")),
    ("Montreal, QUE, Canada", ("Montreal", "QC", "Canada")),
    ("Vancouver, B.C.", ("Vancouver", "BC", "Canada")),
    ("Calgary, Alta.", ("Calgary", "AB", "Canada")),
    ("Regina, Sask.", ("Regina", "SK", "Canada")),
    ("Charlottetown, PEI", ("Charlottetown", "PE", "Canada")),
])
def test_province_abbreviations_name_the_province(raw, place):
    assert _places(raw) == [place]


def test_the_street_strip_keeps_the_city_and_region_after_the_address():
    # The strip ran to the end of the string and took ", St. Paul, Alberta".
    assert _places("LTC - St Paul - 4614 - 47th Avenue, St. Paul, Alberta") == [
        ("St. Paul", "AB", "Canada")]


@pytest.mark.parametrize("raw, place", [
    ("Portland Community College, Portland, OR", ("Portland", "OR", "United States")),
    ("MaRS Centre, Toronto, Ontario", ("Toronto", "ON", "Canada")),
    ("3000 Steeles Avenue East, Suite 400, Markham, Ontario", ("Markham", "ON", "Canada")),
    ("Assist - Lakeside LTC  - 550 Cummer Avenue, Toronto, Ontario",
     ("Toronto", "ON", "Canada")),
    ("Various Locations – Phoenix, AZ", ("Phoenix", "AZ", "United States")),
])
def test_a_venue_or_address_before_the_city_and_region_is_not_a_place(raw, place):
    assert _places(raw) == [place]


def test_cities_listed_before_a_region_stay_cities():
    assert [l.city for l in parse_locations("Toronto, Ottawa, ON")] == ["Toronto", "Ottawa"]


def test_slash_alternatives_share_the_region_that_follows_them():
    assert _places("Maple Ridge / Pitt Meadows, British Columbia, Canada") == [
        ("Maple Ridge", "BC", "Canada"), ("Pitt Meadows", "BC", "Canada")]
    assert _places("Waterloo / Ontario") == [("Waterloo", "ON", "Canada")]


@pytest.mark.parametrize("raw, place", [
    ("Across Canada", ("", "", "Canada")),
    ("Nationwide, United States", ("", "", "United States")),
    ("Anywhere in Canada", ("", "", "Canada")),
])
def test_a_word_for_everywhere_is_not_a_city(raw, place):
    assert _places(raw) == [place]


def test_north_america_names_no_city():
    assert parse_locations("North America") == []
    assert location_fields("North America")["city"] == ""


@pytest.mark.parametrize("raw", [
    "Rhode Island Hospital",
    "Main Campus",
    "Good Samaritan Medical Ctr campus",
    "Children's National Hospital (Main Campus)",
    "Banner Desert Med Ctr (1400 S Dobson Rd)",
    "Milton Sports Centre",
    "Town Hall",
])
def test_a_facility_name_is_not_a_city(raw):
    # Workday tenants put the site in the location; it filled the city list.
    assert location_fields(raw, "US")["city"] == ""


def test_a_city_before_a_facility_word_is_kept():
    assert first("Calgary - Downtown Campus").city == "Calgary"
    assert first("Plant City, FL").city == "Plant City"
    assert first("College Station, TX").city == "College Station"


@pytest.mark.parametrize("raw, country, place", [
    ("Toronto", "", ("Toronto", "ON", "Canada")),
    ("San Francisco", "", ("San Francisco", "CA", "United States")),
    ("New York City", "", ("New York City", "NY", "United States")),
    ("Montréal", "", ("Montréal", "QC", "Canada")),
    ("Toronto, Canada", "", ("Toronto", "ON", "Canada")),
    ("Los Angeles, USA", "", ("Los Angeles", "CA", "United States")),
    ("San Francisco HQ", "", ("San Francisco", "CA", "United States")),
    ("Las Vegas, us", "", ("Las Vegas", "NV", "United States")),
    ("Powell River", "CA", ("Powell River", "BC", "Canada")),
    ("Vancouver", "CA", ("Vancouver", "BC", "Canada")),
    ("Vancouver", "US", ("Vancouver", "WA", "United States")),
    ("London", "CA", ("London", "ON", "Canada")),
    ("Richmond", "CA", ("Richmond", "BC", "Canada")),
])
def test_a_well_known_city_named_alone_gets_its_region(raw, country, place):
    assert _places(raw, country) == [place]


@pytest.mark.parametrize("raw", ["London", "Vancouver", "Richmond", "Springfield", "Columbus"])
def test_a_city_name_two_places_share_gets_no_region_without_a_country(raw):
    assert first(raw).region == ""


def test_a_named_region_is_never_replaced_by_the_gazetteer():
    assert _places("Portland, ME") == [("Portland", "ME", "United States")]
    assert _places("Vancouver, WA", "CA") == [("Vancouver", "WA", "United States")]


def test_a_filter_tag_is_read_as_typed():
    # A tag's tokens must all be in a row's search blob. Rows stored before
    # the gazetteer carry no region for a bare city, so the tag "Toronto"
    # must not start asking for "on".
    assert location_tag_tokens("Toronto") == ["toronto"]
    assert location_tag_tokens("San Francisco") == ["san francisco"]
    assert location_tag_tokens("Toronto, ON") == ["toronto", "on"]


def test_a_bare_city_is_found_by_its_region_qualified_tag():
    assert _matches("Toronto, ON", "Toronto")
    assert _matches("Toronto", "Toronto, Canada")
    assert _matches("New York", "New York, NY")
    assert _matches("Washington, DC", "Washington, DC")


@pytest.mark.parametrize("raw, country, place", [
    ("Toronto, CA", "", ("Toronto", "ON", "Canada")),
    ("Vancouver, ca", "CA", ("Vancouver", "BC", "Canada")),
    ("Moncton, ca", "CA", ("Moncton", "NB", "Canada")),
    # California for a city known there, and with nothing to say otherwise.
    ("San Francisco, CA", "CA", ("San Francisco", "CA", "United States")),
    ("Hawthorne, CA", "CA", ("Hawthorne", "CA", "United States")),
    ("Richmond, CA", "", ("Richmond", "CA", "United States")),
])
def test_a_bare_ca_after_a_canadian_city_is_canada(raw, country, place):
    assert _places(raw, country) == [place]


@pytest.mark.parametrize("raw, country, place", [
    ("Ontario, CA", "", ("Ontario", "CA", "United States")),
    ("ONTARIO, California, United States", "US", ("Ontario", "CA", "United States")),
    ("Ontario, CA", "CA", ("", "ON", "Canada")),
    ("Alberta, CA", "", ("", "AB", "Canada")),
    ("British Columbia, BC", "", ("", "BC", "Canada")),
    ("Delaware, OH, United States", "", ("Delaware", "OH", "United States")),
    ("Washington, PA", "", ("Washington", "PA", "United States")),
    ("New Brunswick, New Jersey, USA", "", ("New Brunswick", "NJ", "United States")),
    ("District of Columbia, Washington, DC, United States", "",
     ("Washington", "DC", "United States")),
])
def test_a_place_named_like_a_region_is_a_city_before_another_region(raw, country, place):
    assert _places(raw, country) == [place]


def test_a_list_of_states_names_no_city():
    locs = parse_locations("Alabama, Arkansas, Georgia, Kentucky, Tennessee")
    assert [(l.city, l.region) for l in locs] == [
        ("", "AL"), ("", "AR"), ("", "GA"), ("", "KY"), ("", "TN")]


@pytest.mark.parametrize("raw, place", [
    ("Shea Medical Center - 9003 E Shea Blvd Scottsdale, AZ 85260",
     ("Scottsdale", "AZ", "United States")),
    ("Deer Valley - 19829 N 27th Ave Phoenix, AZ 85027", ("Phoenix", "AZ", "United States")),
    ("10777 Westheimer Road, Suite 400, Houston, Texas 77042",
     ("Houston", "TX", "United States")),
    ("LTC - Summit Place - 850 4th Street East Owen Sound, Ontario",
     ("Owen Sound", "ON", "Canada")),
    ("LTC - Village on the Ridge - 9 Myrtle St. Ridgetown, Ontario",
     ("Ridgetown", "ON", "Canada")),
    ("Complete Care - 16575 W Waddell Rd Surprise, AZ 85388",
     ("Surprise", "AZ", "United States")),
    ("700 North Pearl Street, Suite 2100 Dallas, Texas 75201", ("Dallas", "TX", "United States")),
    ("VA543: 22270 Pacific Boulevard, Sterling, VA", ("Sterling", "VA", "United States")),
    ("Mars Hill, Town of, Maine, United States", ("Mars Hill", "ME", "United States")),
    # The address runs onto a second line.
    ("LTC - Oakview Place (Ness Ave.) 2395 Ness Avenue \nWinnipeg, Manitoba",
     ("Winnipeg", "MB", "Canada")),
])
def test_the_city_is_found_behind_a_street_address(raw, place):
    assert _places(raw) == [place]


def test_lines_of_a_list_stay_separate_locations():
    assert _places("Toronto, ON\nVancouver, BC") == [
        ("Toronto", "ON", "Canada"), ("Vancouver", "BC", "Canada")]


def test_a_city_list_with_a_state_after_each_city():
    us = "United States"
    assert _places("San Francisco, CA, Sacramento, CA") == [
        ("San Francisco", "CA", us), ("Sacramento", "CA", us)]
    assert _places("Frisco, TX, United States, Plano, Texas, United States") == [
        ("Frisco", "TX", us), ("Plano", "TX", us)]
    assert _places("Seattle, WA, New York, NY") == [("Seattle", "WA", us), ("New York", "NY", us)]
    assert _places("Washington DC, Boston, MA") == [("Washington", "DC", us), ("Boston", "MA", us)]


def test_a_site_after_the_city_is_not_another_place():
    assert _places("Calgary, Quarry Park, AB") == [("Calgary", "AB", "Canada")]
    assert _places("Mississauga, ON, Canada, Head Office") == [("Mississauga", "ON", "Canada")]


def test_a_venue_before_a_city_named_with_no_region():
    assert _places("Park Royal, West Vancouver", "CA") == [("West Vancouver", "BC", "Canada")]
    assert _places("Square One, Mississauga") == [("Mississauga", "ON", "Canada")]
    assert _places("Office Based - Toronto, Canada") == [("Toronto", "ON", "Canada")]


@pytest.mark.parametrize("raw, place", [
    # Northwell: "City, County, United States".
    ("Manhasset, Nassau, United States", ("Manhasset", "NY", "United States")),
    ("New Hyde Park, Queens, United States", ("New Hyde Park", "NY", "United States")),
    ("Danbury, Fairfield, United States", ("Danbury", "CT", "United States")),
    # A county name two states share does not move a city we know.
    ("Boston, Suffolk, United States", ("Boston", "MA", "United States")),
])
def test_a_county_between_the_city_and_the_country_names_the_state(raw, place):
    assert _places(raw) == [place]


def test_an_unknown_word_before_a_named_country_is_not_the_country():
    assert _places("Smallville, Somewhere, United States") == [
        ("Smallville", "", "United States")]


def test_remote_is_closed_by_the_city_after_it():
    assert _places("Remote, Smallville, KS") == [
        ("Remote", "", ""), ("Smallville", "KS", "United States")]


@pytest.mark.parametrize("raw, place", [
    ("Remote U.S.", ("Remote", "", "United States")),
    ("Remote US & Canada", ("Remote", "", "United States")),
    ("Remote in the United States", ("Remote", "", "United States")),
    ("Remote-Friendly (Travel Required)", ("Remote", "", "")),
    ("Home-based: Canada", ("Remote", "", "Canada")),
    ("Virtual, New York, United States", ("Remote", "NY", "United States")),
    ("United States Virtual", ("Remote", "", "United States")),
    ("Virtual Arizona", ("Remote", "AZ", "United States")),
])
def test_remote_spellings(raw, place):
    assert _places(raw)[0] == place


@pytest.mark.parametrize("raw", [
    "Corporate", "No Office Location", "593 Eddy Street - Main", "Global",
    "3 Odell Plaza", "111 East 210th Street",
])
def test_a_string_that_names_no_place_yields_no_location(raw):
    assert parse_locations(raw) == []


def test_statewide_is_the_state():
    assert _places("Statewide, Washington, United States") == [("", "WA", "United States")]


@pytest.mark.parametrize("raw, country, place", [
    ("San Francisco-HQ", "", ("San Francisco", "CA", "United States")),
    ("San Francisco Bay Area", "", ("San Francisco Bay", "CA", "United States")),
    ("Vancouver Hybrid, Remote", "CA", ("Vancouver", "BC", "Canada")),
    ("Northern NJ - Hoboken", "", ("Hoboken", "NJ", "United States")),
])
def test_a_site_or_area_word_is_not_part_of_the_city(raw, country, place):
    assert _places(raw, country)[0] == place


def test_a_city_list_after_a_headquarters():
    assert [l.city for l in parse_locations("South San Francisco HQ, New York, Remote US")] == [
        "South San Francisco", "New York"]


@pytest.mark.parametrize("raw, place", [
    # FedEx Freight: company, country, terminal code, then the place.
    ("FXF-US/USA/FXFMKE/Milwaukee", ("Milwaukee", "WI", "United States")),
    ("FXF-US/USA/FXFGVN/Greenville NC", ("Greenville", "NC", "United States")),
    ("FXF-US/USA/FXFDTRSHOP/Detroit Shop", ("Detroit", "MI", "United States")),
])
def test_a_site_hierarchy_names_its_place_last(raw, place):
    assert _places(raw) == [place]


def test_a_slash_between_countries_needs_no_spaces():
    assert {l.country for l in parse_locations("Canada/US")} == {"Canada", "United States"}
    locs = parse_locations("US/Canada - Remote")
    assert {l.country for l in locs} == {"Canada", "United States"}
    assert all(l.city in ("", "Remote") for l in locs)


@pytest.mark.parametrize("raw, place", [
    ("British Columbia", ("", "BC", "Canada")),
    ("Nova Scotia", ("", "NS", "Canada")),
    ("New Brunswick", ("", "NB", "Canada")),
    ("Rhode Island", ("", "RI", "United States")),
    ("Halifax Nova Scotia", ("Halifax", "NS", "Canada")),
    ("Remote North Carolina", ("Remote", "NC", "United States")),
])
def test_word_path_reads_a_region_name_of_several_words(raw, place):
    assert _places(raw) == [place]


@pytest.mark.parametrize("raw, place", [
    ("Rhode Island Hospital", ("", "RI", "United States")),
    ("HM Texas Medical Center - Main Tower", ("", "TX", "United States")),
    ("Banner North Colorado Medical Center (1801 16th St)", ("", "CO", "United States")),
])
def test_a_facility_named_after_a_state_keeps_the_state(raw, place):
    assert _places(raw) == [place]


def test_a_town_named_university_or_college_is_a_city():
    assert first("University, MS").city == "University"
    assert first("College, AK").city == "College"
    assert first("State College, PA").city == "State College"
    assert location_fields("Ball State University", "US")["city"] == ""
    assert location_fields("Boston College", "US")["city"] == ""


def test_a_city_that_means_one_place_keeps_its_region_on_any_board():
    # Evidence says Canada, and San Francisco is still California.
    assert _places("San Francisco", "CA") == [("San Francisco", "CA", "United States")]
    assert _places("Toronto", "US") == [("Toronto", "ON", "Canada")]


def test_a_slug_hint_gets_the_region_of_a_city_named_alone():
    from backend.services.location_parser import hint_location_fields

    fields = hint_location_fields("Toronto", "CA")
    assert (fields["city"], fields["region"]) == ("toronto", "ON")
    assert "|on|" in fields["location_search"]
    assert hint_location_fields("Dallas", "US")["region"] == "TX"
    # What the slug itself names is unchanged.
    assert parse_location_slug("Toronto", "CA").region == ""
