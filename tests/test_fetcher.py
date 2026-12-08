import asyncio

import httpx
import pytest

from src.fetcher.client import FeedClient, scan_events
from src.fetcher.normalizer import canonical_url, normalize
from src.fetcher.scoring import score_listing
from src.models import Source, UserProfile


def source(kind="greenhouse", name="Acme", **kwargs):
    return Source(id=name, name=name, type=kind, category="Enterprise", slug=name.lower(), **kwargs)


GH = {"jobs": [{"id": 12, "title": "Python Software Intern", "location": {"name": "Remote"}, "absolute_url": "https://jobs.example/12", "content": "<p>Python SQL</p>"}, {"id": 13, "title": "Senior Engineer", "absolute_url": "https://jobs.example/13"}]}


def test_greenhouse_normalization():
    roles = normalize(GH, source())
    assert len(roles) == 1
    assert roles[0].is_remote
    assert roles[0].description == "Python SQL"
    assert "description" not in roles[0].model_dump()


def test_lever_normalization():
    role = normalize([{"id": "1", "text": "Engineering Co-op", "hostedUrl": "https://jobs.example/1", "categories": {"location": "Boston, MA"}, "workplaceType": "hybrid", "descriptionPlain": "CAD", "lists": [{"content": "SolidWorks"}]}], source("lever"))[0]
    assert role.work_mode == "Hybrid"
    assert "SolidWorks" in role.description


def test_ashby_normalization_and_unlisted():
    payload = {"jobs": [{"title": "Summer Engineer", "employmentType": "Intern", "location": "NY", "jobUrl": "https://jobs.example/2", "isRemote": True}, {"title": "Intern", "jobUrl": "https://jobs.example/3", "isListed": False}]}
    roles = normalize(payload, source("ashby"))
    assert len(roles) == 1 and roles[0].is_remote


def test_usajobs_normalization():
    payload = {"SearchResult": {"SearchResultItems": [{"MatchedObjectDescriptor": {"PositionID": "1", "PositionTitle": "Student Trainee (Engineering)", "OrganizationName": "NASA", "PositionURI": "https://www.usajobs.gov/job/1", "PositionLocationDisplay": "Huntsville, AL", "ApplicationCloseDate": "2099-12-31", "QualificationSummary": "MATLAB", "UserArea": {"Details": {"TeleworkEligible": True}}}}]}}
    role = normalize(payload, source("usajobs"))[0]
    assert role.company == "NASA"
    assert role.deadline == "2099-12-31"
    assert not role.is_remote


def test_closed_unsafe_and_non_internships_excluded():
    rows = [{"title": "Intern", "url": "https://jobs.example/1", "active": False}, {"title": "Intern", "url": "javascript:alert(1)"}, {"title": "Senior Engineer", "url": "https://jobs.example/2"}, {"title": "Intern", "url": "https://jobs.example/3", "deadline": "2001-01-01"}, {"title": "Intern", "url": "https://jobs.example/4", "company_name": "A", "locations": ["NY", "Remote"], "active": True}]
    roles = normalize(rows, source("github"))
    assert len(roles) == 1
    assert roles[0].company == "A"
    assert roles[0].locations == ["NY", "Remote"]
    assert roles[0].location == "NY"
    assert canonical_url("https://jobs.example/4?utm_source=github#apply") == "https://jobs.example/4"


def test_explainable_bounded_score():
    role = normalize(GH, source())[0]
    profile = UserProfile(skills=["python", "sql"], fields=["computer_science"])
    scored = score_listing(role, profile)
    assert 75 <= scored.score <= 100 and scored.tier == "strong"
    assert scored.matched_skills == ["python", "sql"]
    empty = score_listing(normalize(GH, source())[0], UserProfile())
    assert empty.matched_keywords == [] and empty.score < scored.score


async def test_concurrent_isolation_dedup_and_completion(monkeypatch):
    monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    async def handle(request):
        await asyncio.sleep(.01)
        if "broken" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, json=GH)
    sources = [source(name="A"), source(name="B"), source(name="broken"), source("usajobs", "USAJobs"), source("portal", "NASA", url="https://nasa.gov")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        events = [event async for event in scan_events(UserProfile(skills=["python"]), sources, [], client)]
    assert sum(event["event"] == "source_ping" for event in events) == 5
    assert sum(event["event"] == "role_found" for event in events) == 1
    assert events[-1]["event"] == "complete"
    assert events[-1]["graphical_abstract"]["unavailable_sources"] == 2
    assert events[-1]["graphical_abstract"]["total_queried"] == 4


async def test_lever_pagination():
    calls = []
    async def handle(request):
        calls.append(request.url.params["skip"])
        return httpx.Response(200, json=[{"text": "Intern", "hostedUrl": "https://jobs.example/" + str(i)} for i in range(100)] if len(calls) == 1 else [])
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        roles, truncated = await FeedClient(client).fetch(source("lever"))
    assert calls == ["0", "100"] and len(roles) == 100 and not truncated


async def test_rate_limit_retries():
    calls = 0
    async def handle(request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "0"}) if calls == 1 else httpx.Response(200, json=GH)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        roles, _ = await FeedClient(client).fetch(source())
    assert calls == 2 and len(roles) == 1


async def test_cancelled_stream_cleans_workers(monkeypatch):
    cancelled = asyncio.Event()
    async def slow_fetch(self, source):
        try:
            await asyncio.sleep(100)
        finally:
            cancelled.set()
    monkeypatch.setattr(FeedClient, "fetch", slow_fetch)
    async with httpx.AsyncClient() as client:
        stream = scan_events(UserProfile(), [source()], [], client)
        assert (await anext(stream))["event"] == "source_ping"
        await stream.aclose()
    assert cancelled.is_set()
