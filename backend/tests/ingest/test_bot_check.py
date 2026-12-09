"""A site's bot check (Cloudflare's ``cf-mitigated: challenge``) is an answer,
not an error to retry. The request is not repeated, a site that keeps
answering with it is left alone, the boards it kept us from are reported as
blocked rather than failed, and nothing counts against their breaker.

Workday is the case behind this. Each of its tenants has a host of its own on
one network (myworkdayjobs.com), so pacing by host let a crawl ask that
network for 20 boards at once: on 2026-12-08 a listing-only crawl was answered
with the bot check on 611 of its 730 Workday boards, and an hour later single
requests three seconds apart still were."""

import asyncio
import json
import types

import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from backend.data import company_registry
from backend.db.models import ScrapedJob, ScrapeRun, ScrapeTask, SourceHealth
from backend.ingest import adapters, run as runner
from backend.ingest.core import http, pipeline, queue
from backend.services import ats_scraper, listing_freshness
from backend.services.ats_scraper import ATSJob, ATSScraper, BoardSnapshot

CHALLENGE = {"cf-mitigated": "challenge", "server": "cloudflare"}
ACME_CXS = "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/External"
SECRET = "test-cron-secret"


class Clock:
    def __init__(self):
        self.now = 5000.0

    def time(self) -> float:
        return self.now


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """No test starts with a zone another one closed, and none waits."""
    fake = Clock()
    monkeypatch.setattr(http, "_now", fake.time)
    monkeypatch.setattr(http, "_challenges", {})
    monkeypatch.setattr(http, "_blocked_until", {})
    monkeypatch.setattr(ats_scraper, "_HOST_MIN_INTERVAL", 0.0)
    return fake


@pytest.fixture
def acme(monkeypatch):
    monkeypatch.setattr(company_registry, "load_workday_bases", lambda: {"acme": ACME_CXS})
    monkeypatch.setattr(company_registry, "load_board_countries", lambda: {})


def _answer(status: int, headers: dict | None = None,
            url: str = f"{ACME_CXS}/jobs") -> httpx.Response:
    return httpx.Response(status, headers=headers or {}, request=httpx.Request("POST", url))


def _challenge(url: str) -> None:
    with pytest.raises(http.SiteChallenge):
        http.raise_for_challenge(_answer(429, CHALLENGE, url))


# --- zones ----------------------------------------------------------------------------


@pytest.mark.parametrize("url, zone", [
    ("https://bmo.wd3.myworkdayjobs.com/wday/cxs/bmo/External/jobs", "myworkdayjobs.com"),
    ("bmo.wd3.myworkdayjobs.com", "myworkdayjobs.com"),
    ("https://wd5.myworkdaysite.com/wday/cxs/uw/UWHires", "myworkdaysite.com"),
    ("https://boards-api.greenhouse.io/v1/boards/acme/jobs", "boards-api.greenhouse.io"),
    ("https://notmyworkdayjobs.com/jobs", "notmyworkdayjobs.com"),
    ("", ""),
])
def test_a_zone_is_the_site_its_hosts_share(url, zone):
    assert http.zone(url) == zone


# --- the bot check as an answer -------------------------------------------------------


@pytest.mark.parametrize("status", [429, 403])
def test_a_bot_check_raises_whatever_its_status(status):
    with pytest.raises(http.SiteChallenge) as caught:
        http.raise_for_challenge(_answer(status, CHALLENGE))

    assert (caught.value.zone, caught.value.status) == ("myworkdayjobs.com", status)
    assert "bot check" in str(caught.value) and "myworkdayjobs.com" in str(caught.value)


def test_a_plain_429_and_a_page_are_no_bot_check():
    http.raise_for_challenge(_answer(429, {"Retry-After": "5"}))
    http.raise_for_challenge(_answer(200))
    http.raise_for_challenge(_answer(403, {"cf-mitigated": ""}))


def test_a_zone_that_keeps_answering_with_its_bot_check_is_left_alone():
    assert http.CHALLENGE_STREAK == 3
    _challenge("https://a.wd1.myworkdayjobs.com/wday/cxs/a/Jobs/jobs")
    _challenge("https://b.wd5.myworkdayjobs.com/wday/cxs/b/Jobs/jobs")
    http.raise_if_blocked("https://c.wd3.myworkdayjobs.com/x")  # two in a row: still asked
    _challenge("https://c.wd3.myworkdayjobs.com/wday/cxs/c/Jobs/jobs")

    with pytest.raises(http.SiteChallenge) as caught:
        http.raise_if_blocked("https://d.wd12.myworkdayjobs.com/wday/cxs/d/Jobs/jobs")
    assert (caught.value.zone, caught.value.status) == ("myworkdayjobs.com", None)
    assert "left alone" in str(caught.value)
    # Another site is another matter.
    http.raise_if_blocked("https://wd5.myworkdaysite.com/wday/cxs/uw/UWHires/jobs")
    http.raise_if_blocked("https://boards-api.greenhouse.io/v1/boards/acme/jobs")


def test_an_answer_in_between_starts_the_count_again():
    url = "https://a.wd1.myworkdayjobs.com/wday/cxs/a/Jobs/jobs"
    _challenge(url)
    _challenge(url)
    http.raise_for_challenge(_answer(200, url="https://b.wd1.myworkdayjobs.com/x"))
    _challenge(url)
    _challenge(url)

    http.raise_if_blocked(url)


def test_the_zone_is_asked_again_once_the_hold_is_over(clock):
    url = "https://a.wd1.myworkdayjobs.com/wday/cxs/a/Jobs/jobs"
    for _ in range(3):
        _challenge(url)
    clock.now += http.CHALLENGE_HOLD_SECONDS - 1
    with pytest.raises(http.SiteChallenge):
        http.raise_if_blocked(url)

    clock.now += 2
    http.raise_if_blocked(url)
    _challenge(url)  # one more refusal is one, not the fourth
    http.raise_if_blocked(url)


# --- Workday --------------------------------------------------------------------------


class Workday(httpx.AsyncBaseTransport):
    """A CxS board of 45 postings that answers with the bot check from request
    number ``challenge_from`` on (1 is the first). Records every request."""

    def __init__(self, challenge_from: int = 0):
        self.challenge_from = challenge_from
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request):
        self.requests.append(request)
        if self.challenge_from and len(self.requests) >= self.challenge_from:
            return httpx.Response(429, headers=CHALLENGE, text="<html>Just a moment...</html>")
        if request.method == "GET":
            return httpx.Response(200, json={"jobPostingInfo": {
                "jobDescription": "<p>Build internal tools.</p>", "timeType": "Full time"}})
        body = json.loads(request.content or b"{}")
        offset = body.get("offset", 0)
        postings = [{"title": f"Analyst {n}", "externalPath": f"/job/Toronto-ON/Analyst_R{n}",
                     "locationsText": "Toronto, ON", "postedOn": "Posted Today"}
                    for n in range(offset, min(45, offset + 20))]
        return httpx.Response(200, json={"total": 45, "jobPostings": postings})


@pytest.mark.asyncio
async def test_a_board_reads_whole_when_no_bot_check_answers(acme):
    transport = Workday()
    async with httpx.AsyncClient(transport=transport) as client:
        snapshot = await ATSScraper(filter_entry_level=False).scrape_board(
            client, "workday", "acme", "Acme")

    assert (len(snapshot.jobs), snapshot.complete, len(transport.requests)) == (45, True, 3)


@pytest.mark.asyncio
@pytest.mark.parametrize("challenge_from", [1, 2])
async def test_a_challenged_list_request_ends_the_board_and_is_not_repeated(acme, challenge_from):
    transport = Workday(challenge_from=challenge_from)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(http.SiteChallenge) as caught:
            await ATSScraper(filter_entry_level=False).scrape_board(
                client, "workday", "acme", "Acme")

    assert caught.value.zone == "myworkdayjobs.com"
    assert len(transport.requests) == challenge_from  # no page after the refusal


@pytest.mark.asyncio
async def test_a_board_on_a_site_left_alone_sends_nothing(acme):
    for _ in range(3):
        _challenge("https://other.wd1.myworkdayjobs.com/wday/cxs/other/Jobs/jobs")
    transport = Workday()

    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(http.SiteChallenge):
            await ATSScraper(filter_entry_level=False).scrape_board(
                client, "workday", "acme", "Acme")

    assert transport.requests == []


@pytest.mark.asyncio
async def test_a_challenged_detail_request_raises_the_bot_check(acme):
    transport = Workday(challenge_from=1)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(http.SiteChallenge):
            await ats_scraper.fetch_workday_detail(client, "acme", "/job/Toronto-ON/Analyst_R1")

    assert len(transport.requests) == 1


@pytest.mark.asyncio
async def test_three_boards_meet_the_bot_check_and_the_rest_send_nothing(monkeypatch):
    bases = {f"t{n}": f"https://t{n}.wd1.myworkdayjobs.com/wday/cxs/t{n}/Jobs" for n in range(8)}
    monkeypatch.setattr(company_registry, "load_workday_bases", lambda: bases)
    monkeypatch.setattr(company_registry, "load_board_countries", lambda: {})
    transport = Workday(challenge_from=1)
    scraper = ATSScraper(filter_entry_level=False)
    boards = [("workday", slug, slug.upper()) for slug in bases]

    async with httpx.AsyncClient(transport=transport) as client:
        results = [item async for item in pipeline.crawl_boards(scraper, client, boards, 2,
                                                                per_zone=2)]

    assert len(results) == 8
    assert all(isinstance(error, http.SiteChallenge) for _board, _snap, error in results)
    assert len(transport.requests) == 3  # CHALLENGE_STREAK, then the site is left alone


# --- descriptions ---------------------------------------------------------------------


def _new_jobs(count: int) -> list[ATSJob]:
    return [ATSJob(title=f"Analyst {n}", company="Acme", location="Toronto, ON",
                   url=f"https://acme.wd3.myworkdayjobs.com/External/job/Toronto-ON/Analyst_R{n}",
                   detail_ref=f"/job/Toronto-ON/Analyst_R{n}")
            for n in range(count)]


@pytest.mark.asyncio
async def test_a_posting_whose_description_met_the_bot_check_waits_for_the_next_crawl(
        db_session, monkeypatch):
    """Stored now it would be a row with no description for good: only a new
    posting gets a detail request."""
    asked = []

    async def detail(client, slug, detail_ref):
        asked.append(detail_ref)
        if detail_ref.endswith("R0"):
            return {"description": "Build internal tools.", "employment_type": "Full time"}
        if detail_ref.endswith("R1"):
            raise RuntimeError("HTTP 500")
        raise http.SiteChallenge("myworkdayjobs.com", 429)

    monkeypatch.setattr(ats_scraper, "fetch_workday_detail", detail)
    ctx = pipeline.new_context(db_session, ["Acme"])
    jobs = _new_jobs(4)
    snapshot = BoardSnapshot(platform="workday", slug="acme", company="Acme", jobs=jobs)

    kept = await pipeline._fill_descriptions(None, snapshot, jobs, ctx)

    # The failed request is stored without its description, as before.
    assert [(job.title, job.description) for job in kept] == [
        ("Analyst 0", "Build internal tools."), ("Analyst 1", "")]
    assert ctx.caps["detail_blocked"] == 2
    assert len(asked) == 4


# --- the scheduler --------------------------------------------------------------------


class Recorder:
    """Stands in for ATSScraper: counts the boards in flight per zone."""

    def __init__(self):
        self.in_flight: dict[str, int] = {}
        self.most: dict[str, int] = {}
        self.most_at_once = 0

    def _out_of_time(self) -> bool:
        return False

    async def scrape_board(self, client, platform, slug, company_name):
        zone = http.zone(ats_scraper.board_host(platform, slug))
        self.in_flight[zone] = self.in_flight.get(zone, 0) + 1
        self.most[zone] = max(self.most.get(zone, 0), self.in_flight[zone])
        self.most_at_once = max(self.most_at_once, sum(self.in_flight.values()))
        try:
            await asyncio.sleep(0.01)
            return BoardSnapshot(platform=platform, slug=slug, company=company_name)
        finally:
            self.in_flight[zone] -= 1


@pytest.fixture
def tenants(monkeypatch):
    bases = {f"t{n}": f"https://t{n}.wd{1 + n % 3}.myworkdayjobs.com/wday/cxs/t{n}/Jobs"
             for n in range(12)}
    monkeypatch.setattr(company_registry, "load_workday_bases", lambda: bases)
    monkeypatch.setattr(company_registry, "load_board_config",
                        lambda platform, slug: {"host": f"{slug}.example"})
    return ([("workday", slug, slug.upper()) for slug in bases]
            + [("jibe", f"site{n}", f"Site {n}") for n in range(6)])


@pytest.mark.asyncio
async def test_a_zone_has_at_most_per_zone_boards_in_flight(tenants):
    scraper = Recorder()

    results = [item async for item in pipeline.crawl_boards(scraper, None, tenants, 10,
                                                            per_zone=2)]

    assert len(results) == 18 and not any(error for _b, _s, error in results)
    assert scraper.most["myworkdayjobs.com"] == 2
    assert scraper.most_at_once > 2  # the other sites fill the slots the zone leaves


@pytest.mark.asyncio
async def test_without_per_zone_every_tenant_is_a_host_of_its_own(tenants):
    """cron-ats keeps its 6 boards at once, Workday tenants included: what it
    has crawled Workday with since before scraper v2."""
    scraper = Recorder()

    results = [item async for item in pipeline.crawl_boards(scraper, None, tenants, 10)]

    assert len(results) == 18
    assert scraper.most["myworkdayjobs.com"] > 2


@pytest.mark.asyncio
async def test_cron_ats_caps_a_zone_once_the_owner_sets_the_cap(tenants, monkeypatch):
    """CRON_ATS_PER_ZONE, a Vercel variable, is the lever for the day cron-ats
    starts reporting boards_blocked. Unset, cron-ats crawls as it always has."""
    from backend.routers import github_sources

    scraper = Recorder()
    results = [item async for item in github_sources._crawl_boards(scraper, None, tenants, 10)]
    assert len(results) == 18 and scraper.most["myworkdayjobs.com"] > 2

    monkeypatch.setattr(github_sources, "CRON_ATS_PER_ZONE", 2)
    scraper = Recorder()
    results = [item async for item in github_sources._crawl_boards(scraper, None, tenants, 10)]
    assert len(results) == 18 and not any(error for _b, _s, error in results)
    assert scraper.most["myworkdayjobs.com"] == 2
    assert scraper.most_at_once > 2  # the other sites still fill the slots


@pytest.mark.parametrize("value, cap", [
    ("2", 2), (" 3 ", 3), (None, None), ("", None), ("0", None), ("-1", None),
    ("two", None), ("1.5", None),
])
def test_the_cron_ats_zone_cap_is_a_positive_whole_number_or_no_cap(value, cap):
    """A typo in the variable must not stop the router from loading."""
    from backend.routers import github_sources

    assert github_sources._zone_cap(value) == cap


def test_the_runner_asks_a_zone_for_two_boards_at_once():
    assert runner.parse_args([]).per_zone == 2
    assert runner.parse_args(["--per-zone", "1"]).per_zone == 1


# --- the queue ------------------------------------------------------------------------


def test_a_task_can_fail_without_another_attempt(db_session):
    run = ScrapeRun(trigger="manual")
    db_session.add(run)
    db_session.commit()
    queue.enqueue(db_session, run.id, "list",
                  [{"platform": "workday", "slug": "acme", "company": "Acme"}])
    (task,) = queue.claim(db_session, run.id, limit=1, lease_seconds=60)

    status = queue.finish(task, ok=False, error="a bot check", retry=False)

    assert (status, task.status, task.attempts) == (queue.FAILED, queue.FAILED, 1)
    assert task.last_error == "a bot check" and task.finished_at is not None
    assert queue.claim(db_session, run.id, limit=1, lease_seconds=60) == []


# --- the runner -----------------------------------------------------------------------


@pytest.fixture
def walled(monkeypatch):
    """Three boards of a fake adapter: one lists, one is broken, and one sits
    behind a bot check."""
    calls: list[str] = []
    module = types.ModuleType("fake_adapter")
    module.PLATFORM, module.REQUIRED_ENV = "fakeats", ()

    async def list_jobs(client, slug, company_name, *, config, deadline=None):
        calls.append(slug)
        if slug == "walled":
            raise http.SiteChallenge("fakeats.test", 429)
        if slug == "broken":
            raise RuntimeError("HTTP 503")
        jobs = [ATSJob(title=f"Engineer {n}", company="Acme", location="Toronto, ON",
                       url=f"https://jobs.fakeats.test/acme/{n}", description=f"Role {n}.",
                       external_id=f"fakeats:acme:{n}") for n in range(2)]
        return jobs, True, len(jobs)

    module.list_jobs = list_jobs
    monkeypatch.setattr(adapters, "_registry", {"fakeats": module})
    monkeypatch.setattr(company_registry, "_load_raw", lambda: [
        {"company_name": slug.title(), "ats_platform": "fakeats", "board_slug": slug,
         "enabled": True} for slug in ("acme", "broken", "walled")])
    monkeypatch.setattr(company_registry, "load_board_countries", lambda: {})

    async def no_checks(client, urls, **kwargs):
        return {}

    monkeypatch.setattr(listing_freshness, "check_listings", no_checks)
    return calls


def test_a_run_reports_a_challenged_board_as_blocked_not_failed(db_session, walled, capsys):
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False)
    summary = asyncio.run(runner.run(runner.parse_args([]), session_factory=factory,
                                     lock_url=None, ensure=False))
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    db_session.expire_all()

    # Asked once: the bot check is not a failure another attempt could mend.
    assert (walled.count("walled"), walled.count("broken")) == (1, 3)
    tasks = {task.payload["slug"]: task for task in db_session.query(ScrapeTask)}
    assert (tasks["walled"].status, tasks["walled"].attempts) == ("failed", 1)
    assert "bot check" in tasks["walled"].last_error

    # The board's breaker counts boards that are broken, and this one is not.
    health = {row.board_key: row for row in db_session.query(SourceHealth)}
    assert "fakeats:walled" not in health
    assert health["fakeats:broken"].consecutive_failures == 1

    run = db_session.query(ScrapeRun).one()
    assert (run.tasks_total, run.tasks_ok, run.tasks_failed) == (3, 1, 1)
    assert (summary["boards_ok"], summary["boards_failed"], summary["boards_blocked"]) == (1, 1, 1)
    assert summary["blocked"] == {"fakeats.test": 1}
    assert summary["platforms"]["fakeats"]["blocked"] == 1
    assert "1 board not crawled: fakeats.test answered with a bot check" in run.notes
    blocked = [line for line in lines if line.get("status") == "blocked"]
    assert [(line["board"], line["attempt"]) for line in blocked] == [("fakeats:walled", 1)]
    assert db_session.query(ScrapedJob).count() == 2


def test_a_run_alerts_when_a_site_blocks_it(db_session, walled, capsys, monkeypatch):
    posted = []
    monkeypatch.setattr(runner, "post_alert",
                        lambda warnings, run_id: posted.append(list(warnings)) or True)
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False)

    asyncio.run(runner.run(runner.parse_args([]), session_factory=factory,
                           lock_url=None, ensure=False))
    capsys.readouterr()

    (warnings,) = posted
    assert [(w["board"], w["message"]) for w in warnings] == [
        ("fakeats.test", "1 board not crawled: fakeats.test answered with a bot check")]


# --- cron-ats -------------------------------------------------------------------------


def test_cron_ats_counts_a_challenged_board_as_blocked_and_spares_its_breaker(
        client, db_session, monkeypatch):
    import backend.auth.dependencies as auth_deps

    monkeypatch.setattr(auth_deps, "CRON_SECRET", SECRET)
    monkeypatch.setenv("CRON_ATS_SHARDS", "1")
    monkeypatch.setattr(company_registry, "load_companies",
                        lambda **kw: [("workday", "acme", "Acme"), ("greenhouse", "gone", "Gone")])

    async def scrape_board(self, client, platform, slug, company_name):
        if platform == "workday":
            raise http.SiteChallenge("myworkdayjobs.com", 429)
        raise RuntimeError("board renamed")

    monkeypatch.setattr(ATSScraper, "scrape_board", scrape_board)

    res = client.post("/github-sources/cron-ats", headers={"x-cron-secret": SECRET})

    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["boards_blocked"], body["boards_failed"]) == (1, 1)
    health = {row.board_key: row for row in db_session.query(SourceHealth)}
    assert "workday:acme" not in health
    assert health["greenhouse:gone"].consecutive_failures == 1
