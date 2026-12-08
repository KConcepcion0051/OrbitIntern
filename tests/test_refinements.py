import json
import math

import httpx
import pytest

from src.config import load_environment
from src.fetcher.client import FeedClient, scan_events
from src.fetcher.government import SourceFetchError, public_search_token, rss_rows
from src.fetcher.normalizer import normalize
from src.fetcher.scoring import score_listing
from src.models import Source, UserProfile

GOV = Source(id="usajobs", name="USAJobs", type="usajobs", category=".gov", url="https://www.usajobs.gov/Search/Results?hp=student")
HTML = '<html><head><meta name="request-verification-token" content="public-test-token"></head></html>'
PUBLIC = {"Jobs": [{"Title": "Student Trainee (Software)", "Agency": "Example Agency", "PositionURI": "https://www.usajobs.gov/job/123",
    "LocationDisplay": "Washington, DC", "PositionEndDate": "2099-12-31", "SalaryDisplay": "Starting at $40,000 Per year", "WorkType": "Internships"}],
    "Pager": {"HasNextPage": False}}


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig'])
def test_dotenv_loading_and_environment_precedence(tmp_path, monkeypatch, encoding):
    monkeypatch.delenv("USAJOBS_EMAIL", raising=False)
    monkeypatch.setenv("USAJOBS_API_KEY", "environment-key")
    path = tmp_path / ".env"
    path.write_text('USAJOBS_API_KEY=file-key\nUSAJOBS_EMAIL="registered@example.test"\n', encoding=encoding)
    load_environment(path)
    import os
    assert os.getenv("USAJOBS_API_KEY") == "environment-key"
    assert os.getenv("USAJOBS_EMAIL") == "registered@example.test"


@pytest.mark.parametrize("key", [None, "rejected-secret"])
async def test_keyless_fallback_and_rejected_key_recovery(key, monkeypatch):
    if key:
        monkeypatch.setenv("USAJOBS_API_KEY", key)
    else:
        monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    monkeypatch.setenv("USAJOBS_EMAIL", "registered@example.test")
    requests = []
    async def handle(request):
        requests.append(request)
        if request.url.host == "data.usajobs.gov":
            assert request.headers['Authorization-Key'] == key
            assert request.headers['User-Agent'] == 'registered@example.test'
            return httpx.Response(403)
        assert 'Authorization-Key' not in request.headers
        if request.method == 'GET':
            return httpx.Response(200, text=HTML, headers={'Content-Type': 'text/html', 'Set-Cookie': 'csrf=synthetic; Path=/'})
        assert request.headers['RequestVerificationToken'] == 'public-test-token'
        assert 'csrf=synthetic' in request.headers['Cookie']
        assert json.loads(request.content)['HiringPath'] == ['student']
        return httpx.Response(200, json=PUBLIC)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        events = [event async for event in scan_events(UserProfile(), [GOV], [], client)]
    assert any(event['event'] == 'source_fallback' for event in events)
    role = next(event for event in events if event['event'] == 'role_found')
    assert role['source_type'] == 'usajobs_public'
    assert role['category'] == '.gov'
    assert role['salary'] == 'Starting at $40,000 Per year'
    assert role['deadline'] == '2099-12-31'
    assert role['application_type'] == 'External'
    assert role['match_evidence'] == 'title_only'
    assert events[-1]['graphical_abstract']['unavailable_sources'] == 0
    assert events[-1]['graphical_abstract']['successful_sources'] == 1
    assert 'rejected-secret' not in json.dumps(events)
    assert len(requests) == (3 if key else 2)


async def test_api_key_only_and_pagination(monkeypatch):
    monkeypatch.setenv('USAJOBS_API_KEY', 'test-key')
    monkeypatch.delenv('USAJOBS_EMAIL', raising=False)
    pages = []
    async def handle(request):
        assert request.headers['User-Agent'] == 'OrbitIntern'
        assert request.headers['Authorization-Key'] == 'test-key'
        pages.append(request.url.params['Page'])
        return httpx.Response(200, json={'SearchResult': {'SearchResultItems': [], 'SearchResultCountAll': 101}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        roles, partial = await FeedClient(client).fetch(GOV)
    assert not partial and not roles and pages == ['1', '2']


async def test_public_pagination(monkeypatch):
    monkeypatch.delenv('USAJOBS_API_KEY', raising=False)
    pages = []
    async def handle(request):
        if request.method == 'GET':
            return httpx.Response(200, text=HTML)
        page = json.loads(request.content)['Page']
        pages.append(page)
        return httpx.Response(200, json={**PUBLIC, 'Pager': {'HasNextPage': page < 2}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        _, partial = await FeedClient(client).fetch(GOV)
    assert pages == [1, 2] and not partial


async def test_fallback_failure_is_explained(monkeypatch):
    monkeypatch.delenv('USAJOBS_API_KEY', raising=False)
    async def handle(request):
        return httpx.Response(200, text='<html>No search token</html>')
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        events = [event async for event in scan_events(UserProfile(), [GOV], [], client)]
    error = next(event for event in events if event.get('status') == 'error')
    assert 'No USAJOBS_API_KEY' in error['message']
    assert 'search token' in error['message']
    assert error['url'] == GOV.url
    assert events[-1]['graphical_abstract']['unavailable_sources'] == 1


async def test_real_rss_response(monkeypatch):
    monkeypatch.delenv('USAJOBS_API_KEY', raising=False)
    rss = b'<rss><channel><item><title>Python Intern</title><link>https://www.usajobs.gov/job/123</link><description>Python SQL</description><pubDate>2026-01-01</pubDate></item></channel></rss>'
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, content=rss, headers={'Content-Type': 'application/rss+xml'}))) as client:
        roles, _ = await FeedClient(client).fetch(GOV)
    assert len(roles) == 1 and roles[0].source_type == 'usajobs_rss'
    assert roles[0].deadline is None
    assert roles[0].description == 'Python SQL'


def test_atom_and_xml_entity_rejection():
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Intern</title><link href="https://www.usajobs.gov/job/123"/><summary>Python</summary></entry></feed>'
    assert rss_rows(atom)[0]['url'] == 'https://www.usajobs.gov/job/123'
    with pytest.raises(SourceFetchError):
        rss_rows(b'<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///secret">]><rss><channel><item><title>&x;</title></item></channel></rss>')
    with pytest.raises(SourceFetchError):
        rss_rows(b'<html>Not a feed</html>')


async def test_anonymous_public_page_without_token(monkeypatch):
    monkeypatch.delenv('USAJOBS_API_KEY', raising=False)
    body = b'<html><div id="search-results"></div><script src="/js/searchmain.js"></script></html>'
    assert public_search_token(body) is None
    async def handle(request):
        if request.method == 'GET':
            return httpx.Response(200, content=body)
        assert 'RequestVerificationToken' not in request.headers
        return httpx.Response(200, json=PUBLIC)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        roles, _ = await FeedClient(client).fetch(GOV)
    assert len(roles) == 1


@pytest.mark.parametrize('kind,row,expected', [
    ('greenhouse', {'title': 'Python Intern', 'absolute_url': 'https://jobs.example/1', 'content': 'Pay range $25 - $35 per hour.'}, '$25 - $35 per hour'),
    ('lever', {'text': 'Intern', 'hostedUrl': 'https://jobs.example/2', 'salaryRange': {'min': 20, 'max': 25, 'currency': 'USD', 'interval': 'per-hour'}}, 'USD 20.00 – 25.00 / per-hour'),
    ('ashby', {'title': 'Intern', 'jobUrl': 'https://jobs.example/3', 'compensation': {'scrapeableCompensationSalarySummary': '$40 / hour'}}, '$40 / hour'),
    ('usajobs', {'PositionTitle': 'Intern', 'PositionURI': 'https://www.usajobs.gov/job/4', 'PositionRemuneration': [{'MinimumRange': '42000', 'MaximumRange': '55000', 'Description': 'Per Year'}]}, '$42,000.00 – $55,000.00 / per year'),
    ('greenhouse', {'title': 'Intern', 'absolute_url': 'https://jobs.example/5', 'content': 'We raised $5,000,000 in funding.'}, None),
])
def test_pay_extraction(kind, row, expected):
    source = Source(id=kind, name='Example', type=kind, category='Enterprise')
    payload = {'jobs': [row]} if kind in {'greenhouse', 'ashby'} else {'SearchResult': {'SearchResultItems': [{'MatchedObjectDescriptor': row}]}} if kind == 'usajobs' else [row]
    role = normalize(payload, source)[0]
    assert role.salary == expected


def test_matched_keywords_and_math():
    source = Source(id='a', name='A', type='greenhouse', category='Enterprise')
    role = normalize({'jobs': [{'title': 'Python Software Intern', 'absolute_url': 'https://jobs.example/1', 'content': 'Python SQL JavaScript'}]}, source)[0]
    profile = UserProfile(skills=['python', 'sql', 'java'], fields=['computer_science'])
    role = score_listing(role, profile)
    assert role.matched_keywords == ['python', 'sql']
    assert role.matched_keywords == role.matched_skills
    assert role.match_evidence == 'title_and_description'
    assert math.isclose(sum(role.score_breakdown.values()), role.score, abs_tol=.51)
    assert score_listing(role, UserProfile()).matched_keywords == []


def test_malformed_optional_pay_keeps_listing():
    source = Source(id='a', name='A', type='lever', category='Enterprise')
    roles = normalize([{'text': 'Intern', 'hostedUrl': 'https://jobs.example/1', 'salaryRange': {'min': 'n/a'}}], source)
    assert len(roles) == 1 and roles[0].salary is None
