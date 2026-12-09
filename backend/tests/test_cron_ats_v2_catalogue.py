"""CRON_ATS_V2_CATALOGUE: what cron-ats crawls and stores.

Off (the default), cron-ats keeps the catalogue it had before scraper v2: the
boards it crawled then (company_registry.load_student_catalogue), entry-level
postings only, and a stored row whose listing is not entry level retires as
off_target. So merging scraper v2 changes nothing about what production
stores. On, it crawls every registry board, the v2 adapters' too, and stores
every experience level. The orphan sweep of cron-freshness follows the same
switch: off, it retires an orphan row for its level and never restores one.
"""

import datetime
import types

import pytest

from backend.data import company_registry
from backend.db.models import ScrapedJob
from backend.ingest import adapters
from backend.routers import github_sources
from backend.services.ats_scraper import ATSJob, ATSScraper
from backend.services.listing_freshness import LISTING_ACTIVE, LISTING_OFF_TARGET

SECRET = "test-cron-secret"
INTERN = "https://boards.greenhouse.io/acme/jobs/1"
SENIOR = "https://boards.greenhouse.io/acme/jobs/2"
BAMBOO = "https://acme.bamboohr.com/careers/7"
REGISTRY = [
    {"company_name": "Acme", "ats_platform": "greenhouse", "board_slug": "acme", "enabled": True},
    {"company_name": "Acme", "ats_platform": "bamboohr", "board_slug": "acme", "enabled": True},
]


@pytest.fixture
def cron(client, monkeypatch):
    """POST cron-ats over a registry of a Greenhouse board that was crawled
    before scraper v2 (an intern and a senior posting) and a BambooHR board
    added with it. Returns (response body, the platforms crawled)."""
    import backend.auth.dependencies as auth_deps

    monkeypatch.setattr(auth_deps, "CRON_SECRET", SECRET)
    monkeypatch.setenv("CRON_ATS_SHARDS", "1")
    monkeypatch.setattr(company_registry, "_load_raw", lambda: REGISTRY)
    monkeypatch.setattr(company_registry, "load_student_catalogue",
                        lambda: frozenset({"greenhouse:acme"}))
    monkeypatch.setattr(company_registry, "load_board_countries", lambda: {})

    async def fetch_greenhouse(self, client, slug, company_name):
        return [ATSJob(title="Software Engineering Intern", company=company_name,
                       location="Toronto, ON", url=INTERN, external_id="1",
                       description="Build internal tools."),
                ATSJob(title="Senior Software Engineer", company=company_name,
                       location="Toronto, ON", url=SENIOR, external_id="2",
                       description="Lead the platform team.")]

    monkeypatch.setattr(ATSScraper, "_fetch_greenhouse", fetch_greenhouse)

    bamboohr = types.ModuleType("fake_bamboohr")
    bamboohr.PLATFORM, bamboohr.TIER, bamboohr.REQUIRED_ENV = "bamboohr", 1, ()
    bamboohr.HOST_PATTERNS = (r"^https?://[\w-]+\.bamboohr\.com/careers/\d+",)

    async def list_jobs(client, slug, company_name, *, config, deadline=None):
        job = ATSJob(title="Payroll Specialist", company=company_name, location="Austin, TX",
                     url=BAMBOO, external_id=f"bamboohr:{slug}:7",
                     description="Run payroll for the US entities.")
        return [job], True, 1

    bamboohr.list_jobs = list_jobs
    monkeypatch.setattr(adapters, "_registry", {"bamboohr": bamboohr})

    crawled = []
    real_scrape_board = ATSScraper.scrape_board

    async def scrape_board(self, client, platform, slug, company_name):
        crawled.append(platform)
        return await real_scrape_board(self, client, platform, slug, company_name)

    monkeypatch.setattr(ATSScraper, "scrape_board", scrape_board)

    def call(flag=None):
        if flag is None:
            monkeypatch.delenv("CRON_ATS_V2_CATALOGUE", raising=False)
        else:
            monkeypatch.setenv("CRON_ATS_V2_CATALOGUE", flag)
        crawled.clear()
        res = client.post("/github-sources/cron-ats", headers={"x-cron-secret": SECRET})
        assert res.status_code == 200, res.text
        return res.json(), sorted(crawled)

    return call


def _statuses(db):
    db.expire_all()
    return {row.url: row.listing_status for row in db.query(ScrapedJob).all()}


def _stored_senior(db):
    db.add(ScrapedJob(title="Senior Software Engineer", company="Acme", url=SENIOR,
                      location="Toronto, ON", source_platform="ats", board_key="greenhouse:acme",
                      listing_status=LISTING_ACTIVE, experience_level="senior"))
    db.commit()


# --- off: the catalogue cron-ats had before scraper v2 ------------------------


def test_off_by_default_stores_the_entry_level_postings_of_the_old_boards(cron, db_session):
    body, crawled = cron()

    assert crawled == ["greenhouse"]  # the BambooHR board waits for the switch
    assert body["new_jobs"] == 1
    assert _statuses(db_session) == {INTERN: LISTING_ACTIVE}


@pytest.mark.parametrize("flag", ["", " ", "0", "false", "no", "off", "banana"])
def test_anything_but_a_yes_leaves_the_switch_off(cron, db_session, flag):
    body, crawled = cron(flag)

    assert crawled == ["greenhouse"]
    assert set(_statuses(db_session)) == {INTERN}


def test_off_a_stored_row_no_longer_entry_level_retires_as_before(cron, db_session):
    """The off_target level retirement cron-ats did before scraper v2: the
    board still lists the senior posting, but it is not the catalogue's."""
    _stored_senior(db_session)

    body, _crawled = cron()

    assert body["off_target"] == 1
    assert _statuses(db_session) == {INTERN: LISTING_ACTIVE, SENIOR: LISTING_OFF_TARGET}


# --- on: every board and every level ----------------------------------------


@pytest.mark.parametrize("flag", ["1", "true", "TRUE", "yes", "on", " 1 "])
def test_on_every_board_and_every_level_is_stored(cron, db_session, flag):
    body, crawled = cron(flag)

    assert crawled == ["bamboohr", "greenhouse"]
    assert body["new_jobs"] == 3
    assert _statuses(db_session) == {INTERN: LISTING_ACTIVE, SENIOR: LISTING_ACTIVE,
                                     BAMBOO: LISTING_ACTIVE}


def test_on_a_stored_row_of_any_level_stays_active(cron, db_session):
    _stored_senior(db_session)

    body, _crawled = cron("1")

    assert body["off_target"] == 0
    assert _statuses(db_session)[SENIOR] == LISTING_ACTIVE


def test_the_switch_is_read_on_every_call(monkeypatch):
    monkeypatch.delenv("CRON_ATS_V2_CATALOGUE", raising=False)
    assert github_sources.v2_catalogue_enabled() is False
    monkeypatch.setenv("CRON_ATS_V2_CATALOGUE", "on")
    assert github_sources.v2_catalogue_enabled() is True


# --- the orphan sweep of cron-freshness -------------------------------------


@pytest.fixture
def freshness(client, db_session, monkeypatch):
    """POST cron-freshness over two orphan rows no board crawl reaches (board
    key 'unknown'): a Senior Software Engineer that is active, and a Cleaner
    that production's sweep retired for its level before scraper v2. Returns
    (the orphan sweep's stats, the two rows' statuses)."""
    import backend.auth.dependencies as auth_deps
    from backend.services import listing_freshness

    monkeypatch.setattr(auth_deps, "CRON_SECRET", SECRET)

    async def no_probe(db, client_, limit=0, now=None, *, deadline=None, cache=None, **kw):
        return {"checked": 0}

    for name in ("verify_stale_listings", "verify_unconfirmed_active_listings",
                 "verify_recent_aggregator_listings"):
        monkeypatch.setattr(listing_freshness, name, no_probe)

    def make(n, title, status):
        db_session.add(ScrapedJob(
            title=title, company="Acme", url=f"https://jobs.nokia.com/{n}",
            location="Toronto, ON", source_platform="ats", board_key="unknown",
            listing_status=status, experience_level="new_grad",
            first_seen_at=datetime.datetime.utcnow(), last_seen_at=datetime.datetime.utcnow(),
            scraped_at=datetime.datetime.utcnow()))
        db_session.commit()

    make(1, "Senior Software Engineer", LISTING_ACTIVE)
    make(2, "Cleaner", LISTING_OFF_TARGET)

    def call(flag=None):
        if flag is None:
            monkeypatch.delenv("CRON_ATS_V2_CATALOGUE", raising=False)
        else:
            monkeypatch.setenv("CRON_ATS_V2_CATALOGUE", flag)
        res = client.post("/jobs/cron-freshness", headers={"x-cron-secret": SECRET})
        assert res.status_code == 200, res.text
        db_session.expire_all()
        statuses = {row.title: row.listing_status for row in db_session.query(ScrapedJob).all()}
        return res.json()["orphans_off_target"], statuses

    return call


def test_off_the_orphan_sweep_retires_for_the_level_and_restores_nothing(freshness):
    """Production retired orphan rows for their level before scraper v2. Left
    on the every-level rule, the sweep brought them back hourly after the
    merge: the Cleaner into the default feed, the rest into the level list."""
    stats, statuses = freshness()

    assert statuses == {"Senior Software Engineer": LISTING_OFF_TARGET,
                        "Cleaner": LISTING_OFF_TARGET}
    assert (stats["level"], stats["off_target"], stats.get("restored", 0)) == (1, 1, 0)


@pytest.mark.parametrize("flag", ["1", "true", "yes", "on"])
def test_on_the_orphan_sweep_keeps_every_level_and_restores_what_the_level_hid(freshness, flag):
    stats, statuses = freshness(flag)

    assert statuses == {"Senior Software Engineer": LISTING_ACTIVE, "Cleaner": LISTING_ACTIVE}
    assert (stats["level"], stats["off_target"], stats["restored"]) == (0, 0, 1)


# --- the boards crawled before scraper v2 -----------------------------------


def test_the_student_catalogue_is_the_registry_cron_ats_crawled_before_v2():
    """The 252 boards origin/main crawled, every one still enabled here: off,
    cron-ats crawls exactly them, all on the five built-in platforms."""
    catalogue = company_registry.load_student_catalogue()
    boards = company_registry.load_companies(student_catalogue=True)
    keys = {f"{platform}:{slug}" for platform, slug, _name in boards}

    assert len(catalogue) == 252
    assert keys == catalogue
    assert {platform for platform, _slug, _name in boards} <= company_registry.SUPPORTED_PLATFORMS
    assert keys < {f"{platform}:{slug}" for platform, slug, _name in company_registry.load_companies()}


def test_a_board_that_moved_is_followed_and_one_that_is_gone_or_barred_is_off():
    """Each checked against its own API on 2026-12-08. Anyscale and Iterable
    moved to Ashby, and Axiom's Ashby board was renamed: the catalogue follows
    them, as it followed HubSpot. A board that answers 404 or cannot be read,
    and one whose robots.txt bars its job search, is off with the reason, so
    it is not asked every run, and not switched on with the boards the storage
    budget holds."""
    entries = {f"{entry['ats_platform']}:{entry['board_slug']}": entry
               for entry in company_registry._load_raw()}
    catalogue = company_registry.load_student_catalogue()

    for old, new in (("lever:anyscale", "ashby:anyscale"),
                     ("greenhouse:iterable", "ashby:iterable"),
                     ("ashby:axiom", "ashby:axiom-co"),
                     # These three still answered, with an empty list: the
                     # employer had moved its postings to another platform.
                     ("ashby:mercury", "greenhouse:mercury"),
                     ("greenhouse:thinkific", "ashby:thinkific"),
                     ("greenhouse:webflow", "ashby:webflow"),
                     ("lever:shieldai", "ashby:shield"),
                     ("lever:textnow", "greenhouse:textnowinc")):
        assert old not in entries and old not in catalogue
        assert entries[new]["enabled"] and new in catalogue
        assert "2026-12-08" in entries[new]["notes"]

    # Nasdaq left Workday for Greenhouse too. It was held for the storage
    # budget and still is, so it comes on with the other held boards.
    assert "workday:nasdaq" not in entries
    nasdaq = entries["greenhouse:nasdaq"]
    assert not nasdaq["enabled"] and "workday_url_template" not in nasdaq
    assert nasdaq["disabled_reason"].startswith("held: storage budget")
    assert "2026-12-08" in nasdaq["notes"]

    off = {"ashby:cursor": "404", "greenhouse:xai": "404",
           "icims:careers-oregonlottery": "job search page",
           "icims:careers-kimley-horn": "robots.txt", "icims:career-schwab": "robots.txt",
           "icims:careers-biorad": "robots.txt", "icims:careers-ice": "robots.txt",
           "icims:careers-sig": "robots.txt", "icims:uscareers-pepsico": "robots.txt"}
    for key, why in off.items():
        reason = entries[key]["disabled_reason"]
        assert not entries[key]["enabled"], key
        assert why in reason and "2026-12-08" in reason, key
        assert not reason.startswith("held: storage budget"), key


def test_a_board_that_posts_outside_its_country_carries_no_registry_country():
    """A registry ``country`` files every posting of the board under it and
    switches the location filter off, so it belongs on a board that posts in
    one country only. These did not: their own postings (the crawl of
    2026-12-08) or the research note on the entry name other countries, and
    Cencora's Cork, McKesson's Mississauga and Hinge Health's Bengaluru jobs
    were stored as US ones. Without it the location decides, as on every
    other multinational board. Bon Secours' site is the Irish hospital group:
    every posting is in Ireland, so the board is off."""
    entries = {f"{entry['ats_platform']}:{entry['board_slug']}": entry
               for entry in company_registry._load_raw()}
    countries = company_registry.load_board_countries()

    for key, home in (("workday:mckesson", "US"), ("workday:myhrabc", "US"),
                      ("workday:henryschein", "US"), ("ashby:hinge-health", "US"),
                      ("ashby:openloophealth", "US"), ("greenhouse:prenuvo", "CA"),
                      ("bamboohr:profoundmedical", "CA"), ("workday:isc", "CA")):
        assert key not in countries, key
        assert "country" not in entries[key], key
        assert entries[key]["hq_country"] == home, key
        assert "2026-12-08" in entries[key]["notes"], key

    gone = entries["workday:easyservice-bon_secours_careers"]
    assert not gone["enabled"]
    assert "Ireland" in gone["disabled_reason"] and "2026-12-08" in gone["disabled_reason"]
    assert not gone["disabled_reason"].startswith("held: storage budget")
    # A hospital system that names its sites by building still needs its country.
    assert countries["workday:hcahealthcare"] == "US"


def test_successfactors_and_taleo_boards_name_the_site_their_adapter_reads():
    """Neither adapter had a board to read: a SuccessFactors entry named SAP's
    robots-barred back end or the employer's own home page, and no Taleo entry
    named its career section in a config. On 2026-12-08 each of these was
    listed through its adapter. The Canadian employers and the US public
    institutions are on; the US private-sector ones wait with the other
    boards the storage budget holds."""
    from backend.ingest.adapters import successfactors, taleo

    raw = company_registry._load_raw()
    entries = {f"{entry['ats_platform']}:{entry['board_slug']}": entry for entry in raw}
    sites = [entry for entry in raw if entry["ats_platform"] == "successfactors" and entry.get("config")]
    on = [entry for entry in sites if entry["enabled"]]
    held = [entry for entry in sites if not entry["enabled"]]

    assert (len(on), len(held)) == (49, 37)
    assert all(entry.get("config") for entry in raw
               if entry["ats_platform"] in ("successfactors", "taleo") and entry["enabled"])
    for entry in sites:
        host = successfactors._host(entry["board_slug"], entry["config"])  # raises on SAP's back end
        assert entry["careers_url"] == f"https://{host}/search/", entry["board_slug"]  # the page the adapter reads
        assert entry["open_postings_at_verify"] > 0, entry["board_slug"]
    assert len({entry["config"]["host"] for entry in sites}) == len(sites)  # one site, one board
    for entry in on:
        assert entry["hq_country"] == "CA" or entry["sector"] in ("government", "education"), entry["board_slug"]
        assert "disabled_reason" not in entry and "2026-12-08" in entry["notes"], entry["board_slug"]
    for entry in held:
        assert entry["hq_country"] == "US", entry["board_slug"]
        assert entry["disabled_reason"].startswith("held: storage budget"), entry["board_slug"]
        assert "2026-12-08" in entry["disabled_reason"], entry["board_slug"]

    for key, host in (("successfactors:jobs.canadapost.ca", "jobs.canadapost.ca"),
                      ("successfactors:jobs.toronto.ca", "jobs.toronto.ca"),
                      ("successfactors:novascotiahealth", "jobs.nshealth.ca"),
                      ("successfactors:28745P", "jobs.hydroone.com"),
                      ("successfactors:duke", "careers.duke.edu")):
        assert entries[key]["enabled"] and entries[key]["config"] == {"host": host}, key
    # An older list had filed these four Canadian employers as US technology firms.
    for key, sector in (("successfactors:rogers", "telecom_media"), ("successfactors:telus", "telecom_media"),
                        ("successfactors:bell", "telecom_media"), ("successfactors:scotiabank", "finance_banking")):
        assert entries[key]["enabled"], key
        assert (entries[key]["hq_country"], entries[key]["sector"]) == ("CA", sector), key
    # A tile that names no place needs the board's country to be kept at all.
    for key in ("successfactors:ieso", "successfactors:jobs.bctransit.com", "successfactors:jobs.toronto.ca",
                "successfactors:jobs-emplois.ottawa.ca"):
        assert entries[key]["country"] == "CA", key
    # One site entered twice is one board.
    twin = entries["successfactors:cmhcschl"]
    assert not twin["enabled"] and "config" not in twin
    assert "successfactors:careers.cmhc-schl.gc.ca" in twin["disabled_reason"]
    assert entries["successfactors:careers.cmhc-schl.gc.ca"]["enabled"]
    # A site that answers the crawler 429, and one whose robots.txt bars the search, stay off.
    for key, why in (("successfactors:cn", "429"), ("successfactors:ametek", "429"),
                     ("successfactors:freeportmcmoran", "robots.txt"), ("successfactors:newyorklife", "robots.txt")):
        reason = entries[key]["disabled_reason"]
        assert not entries[key]["enabled"] and "config" not in entries[key], key
        assert why in reason and "2026-12-08" in reason, key
        assert not reason.startswith("held: storage budget"), key

    sections = {"taleo:bayshore": ("bayshore.taleo.net", "bs_ex"), "taleo:edmonton-1": ("edmonton.taleo.net", "1"),
                "taleo:edmonton-epl-ext": ("edmonton.taleo.net", "epl-ext"), "taleo:humber": ("humber.taleo.net", "hbr_ex")}
    assert {key for key, entry in entries.items() if key.startswith("taleo:") and entry["enabled"]} == set(sections)
    for key, section in sections.items():
        entry = entries[key]
        assert taleo._board(entry["board_slug"], entry["config"])[:2] == section, key
        assert entry["country"] == "CA" and "2026-12-08" in entry["notes"], key
        assert "disabled_reason" not in entry, key
    # The older career section layout has no JSON search for the adapter to ask.
    for key in ("taleo:hhsc", "taleo:albertahs-ahs", "taleo:albertahs-covenant"):
        assert not entries[key]["enabled"] and "2026-12-08" in entries[key]["disabled_reason"], key
