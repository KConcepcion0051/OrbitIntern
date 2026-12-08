import asyncio
import json
import os
import time
from collections import Counter, defaultdict

import httpx

from src.config import ENRICH_LIMIT, USAJOBS
from src.models import Source, UserProfile
from src.fetcher.book import ListingBook
from src.fetcher.enrich import TIME_BUDGET, Enricher, candidates
from src.fetcher.government import SourceFetchError, public_rows, public_search_token, rss_rows
from src.fetcher.normalizer import normalize
from src.fetcher.sample import sample_listings

MAX_RESPONSE = 64 * 1024 * 1024
MAX_PAGES = 10


def failure_reason(exc: Exception) -> str:
    if isinstance(exc, SourceFetchError):
        return str(exc)
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        reasons = {401: "authentication was rejected", 403: "access was denied", 404: "the endpoint was not found", 429: "the source rate limit was reached"}
        return f"HTTP {status}: {reasons.get(status, 'the source returned an unsuccessful response')}."
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        return "The source exceeded its request time limit."
    if isinstance(exc, httpx.ConnectError):
        return "Could not connect to the source. Check network access, DNS, or TLS configuration."
    if isinstance(exc, httpx.HTTPError):
        return "The source connection was interrupted."
    return "The source returned invalid data or an unsupported response format."


class FeedClient:
    def __init__(self, client: httpx.AsyncClient, on_event=None):
        self.client = client
        self.on_event = on_event
        self.transports = {}
        self.skipped = defaultdict(Counter)
        self.semaphore = asyncio.Semaphore(4)
        self.rate_lock = asyncio.Lock()
        self.last_request = 0.0

    async def request_body(self, method, url, **kwargs):
        async with self.semaphore:
            # Global 5 requests/sec for this scan, including retries and pages.
            for attempt in range(2):
                async with self.rate_lock:
                    await asyncio.sleep(max(0, .2 - (time.monotonic() - self.last_request)))
                    self.last_request = time.monotonic()
                async with self.client.stream(method, url, **kwargs) as response:
                    if response.status_code in {429, 502, 503, 504} and attempt == 0:
                        retry = response.headers.get("retry-after", "1")
                        await asyncio.sleep(min(3, max(0, float(retry))) if retry.isdigit() else 1)
                        continue
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_RESPONSE:
                            raise SourceFetchError("Source response exceeds the 64 MiB memory limit.")
                        body.extend(chunk)
                    return bytes(body), response.headers.get("content-type", "")

    async def get_json(self, url, **kwargs):
        body, _ = await self.request_body("GET", url, **kwargs)
        return json.loads(body)

    async def fallback_notice(self, source, reason):
        if self.on_event:
            await self.on_event({"event": "source_fallback", "source": source.name, "status": "fallback",
                "message": reason + " Trying USAJobs public search without API credentials."})

    async def public_usajobs(self, source):
        # Credentials are request-local on the API call and never passed here.
        body, content_type = await self.request_body("GET", USAJOBS["search_url"], headers={"Accept": "application/rss+xml, application/atom+xml, text/html", "User-Agent": "OrbitIntern"})
        if "xml" in content_type or body.lstrip().startswith((b"<?xml", b"<rss", b"<feed")):
            self.transports[source.id] = "public RSS/Atom feed"
            return normalize(rss_rows(body), source.model_copy(update={"type": "usajobs_rss"}), self.skipped[source.id]), False
        token = public_search_token(body)
        rows = []
        self.transports[source.id] = "keyless public search (title-only skill evidence)"
        for page in range(1, USAJOBS["max_pages"] + 1):
            body, _ = await self.request_body("POST", USAJOBS["public_search_url"],
                headers={**({"RequestVerificationToken": token} if token else {}), "Accept": "application/json", "User-Agent": "OrbitIntern"},
                json={**USAJOBS["public_params"], "Page": page}, follow_redirects=False)
            items, more = public_rows(json.loads(body))
            rows.extend(normalize(items, source.model_copy(update={"type": "usajobs_public"}), self.skipped[source.id]))
            if not more:
                return rows, False
        return rows, True

    async def usajobs(self, source):
        key = os.getenv("USAJOBS_API_KEY", "").strip()
        if key:
            try:
                rows = []
                for page in range(1, USAJOBS["max_pages"] + 1):
                    data = await self.get_json(USAJOBS["api_url"], params={**USAJOBS["api_params"], "Page": page},
                        headers={"Host": "data.usajobs.gov", "User-Agent": os.getenv("USAJOBS_EMAIL", "").strip() or "OrbitIntern", "Authorization-Key": key},
                        follow_redirects=False)
                    rows.extend(normalize(data, source, self.skipped[source.id]))
                    result = data["SearchResult"]
                    if page * USAJOBS["api_params"]["ResultsPerPage"] >= int(result["SearchResultCountAll"]):
                        self.transports[source.id] = "authenticated USAJobs API"
                        return rows, False
                self.transports[source.id] = "authenticated USAJobs API"
                return rows, True
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                reason = "USAJobs API: " + failure_reason(exc)
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {401, 403}:
                    reason += " Check USAJOBS_API_KEY and the registered USAJOBS_EMAIL in .env."
        else:
            reason = "No USAJOBS_API_KEY configured."
        await self.fallback_notice(source, reason)
        try:
            return await self.public_usajobs(source)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise SourceFetchError(reason + " Public fallback failed: " + failure_reason(exc)) from None

    async def fetch(self, source: Source):
        kind, slug = source.type, source.slug
        if kind == "usajobs":
            return await self.usajobs(source)
        if kind == "greenhouse":
            data = await self.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", params={"content": "true"})
            return normalize(data, source, self.skipped[source.id]), False
        if kind == "ashby":
            data = await self.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"})
            return normalize(data, source, self.skipped[source.id]), False
        if kind == "github":
            return normalize(await self.get_json(source.url), source, self.skipped[source.id]), False
        rows = []
        for page in range(MAX_PAGES):
            if kind == "lever":
                data = await self.get_json(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json", "limit": 100, "skip": page * 100})
                done = len(data) < 100
            else:
                raise ValueError("Unsupported source")
            rows.extend(normalize(data, source, self.skipped[source.id]))
            if done:
                return rows, False
        return rows, True


SKIP_LABELS = {"past_term": "past-season", "closed": "closed", "expired": "expired", "not_internship": "non-internship"}


def source_message(count: int, merged: int, skipped: Counter) -> str:
    message = f"{count} new internship listings"
    details = []
    if merged:
        details.append(f"{merged} merged with other locations or feeds")
    skips = [f"{skipped[key]} {label}" for key, label in SKIP_LABELS.items() if skipped.get(key)]
    if skips:
        details.append(", ".join(skips) + " postings skipped")
    return message + (f" ({'; '.join(details)})." if details else ".")


async def scan_events(profile: UserProfile, sources: list[Source], leaders: list[str], client=None, *, sample=False):
    queue = asyncio.Queue(maxsize=256)
    statuses = {}
    book = ListingBook(profile)
    owned = not sample and client is None
    if owned:
        client = httpx.AsyncClient(timeout=httpx.Timeout(18, connect=8), follow_redirects=True,
                                   headers={"User-Agent": "OrbitIntern/1.0", "Accept": "application/json"})
    feeds = FeedClient(client, on_event=queue.put) if not sample else None
    enricher = Enricher(feeds) if feeds else None
    enrichment = {"checked": 0, "updated": 0, "closed": 0}

    async def worker(source):
        await queue.put({"event": "source_ping", "source": source.name, "source_id": source.id, "status": "querying"})
        if source.type == "portal":
            await queue.put({"event": "source_status", "source": source.name, "status": "portal", "message": "Open this portal to browse; no public listing API is configured.", "url": source.url})
            return
        try:
            if sample:
                roles, truncated = list(sample_listings(source)), False
            else:
                async with asyncio.timeout(65):
                    roles, truncated = await feeds.fetch(source)
            count = merged = 0
            for index, role in enumerate(roles):
                if index % 250 == 0:
                    await queue.put({"event": "candidate_evaluated", "source": source.name, "title": role.title})
                kind, listing = book.add(role)
                if kind == "role_found":
                    count += 1
                else:
                    merged += 1
                if kind:
                    await queue.put({"event": kind, **listing.model_dump()})
                if index % 500 == 499:
                    await asyncio.sleep(0)  # Keep heartbeats and other feeds responsive during large feeds.
            status = "complete"
            message = source_message(count, merged, feeds.skipped[source.id] if feeds else Counter())
            if sample:
                status, message = "sample", f"{count} sample listings."
            elif truncated:
                status, message = "partial", message[:-1] + "; page limit reached, results are partial."
            if feeds and source.id in feeds.transports:
                message += f" Via {feeds.transports[source.id]}."
            await queue.put({"event": "source_status", "source": source.name, "status": status,
                             "count": count, "message": message})
        except (httpx.HTTPError, ValueError, KeyError, TypeError, TimeoutError) as exc:
            await queue.put({"event": "source_status", "source": source.name, "status": "error", "message": failure_reason(exc), "url": source.url})

    async def enrich_one(listing):
        state, update = await enricher.check(listing)
        enrichment["checked"] += 1
        current = book.listings.get(listing.id)
        if current is None:
            return
        if state == "closed":
            book.remove(listing.id)
            enrichment["closed"] += 1
            await queue.put({"event": "role_removed", "id": listing.id, "reason": "The employer no longer lists this posting."})
        elif state == "open":
            enrichment["updated"] += 1
            updated = book.replace(current.model_copy(update=update))
            await queue.put({"event": "role_updated", **updated.model_dump()})

    async def enrich_all():
        targets = candidates(book.values(), ENRICH_LIMIT)
        if not targets:
            return
        await queue.put({"event": "enrichment", "status": "querying", "message": f"Checking {len(targets)} top title-only matches against the employers' public postings."})
        try:
            async with asyncio.timeout(TIME_BUDGET):
                await asyncio.gather(*(enrich_one(listing) for listing in targets))
            timed_out = False
        except TimeoutError:
            timed_out = True
        message = (f"Checked {enrichment['checked']} top title-only matches: {enrichment['updated']} scored on full descriptions, "
                   f"{enrichment['closed']} removed as no longer posted.") + (" Time limit reached." if timed_out else "")
        await queue.put({"event": "enrichment", "status": "complete", **enrichment, "message": message})

    async def drain(tasks):
        while any(not task.done() for task in tasks) or not queue.empty():
            if queue.empty():
                # Wake on the next event or when the last task finishes, whichever is first.
                getter = asyncio.ensure_future(queue.get())
                pending = [task for task in tasks if not task.done()]
                done, _ = await asyncio.wait([getter, *pending], timeout=10, return_when=asyncio.FIRST_COMPLETED)
                if getter not in done:
                    getter.cancel()
                    try:
                        await getter
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise  # The scan itself is being cancelled.
                    else:
                        done = {getter}  # An item arrived while cancelling; keep it.
                if getter not in done:
                    if not done:
                        yield {"event": "heartbeat"}
                    continue
                event = getter.result()
            else:
                event = queue.get_nowait()
            if event["event"] == "source_status":
                statuses[event["source"]] = event["status"]
            yield event
        # Propagate unexpected programmer errors after all workers are cleaned up.
        await asyncio.gather(*tasks)

    tasks = [asyncio.create_task(worker(source)) for source in sources]
    try:
        async for event in drain(tasks):
            yield event
        if enricher and ENRICH_LIMIT:
            tasks = [asyncio.create_task(enrich_all())]
            async for event in drain(tasks):
                yield event
        listings = book.values()
        distribution = Counter(role.category for role in listings)
        tiers = Counter(role.tier for role in listings)
        queried = sum(value in {"complete", "partial", "error"} for value in statuses.values())
        yield {"event": "complete", "total_found": len(listings), "graphical_abstract": {
            "skills": profile.skills, "fields": profile.fields, "leaders": leaders, "is_sample": sample,
            "entities": [source.name for source in sources if source.type != "portal"],
            "total_queried": queried, "successful_sources": sum(value in {"complete", "partial"} for value in statuses.values()),
            "unavailable_sources": sum(value in {"error", "unconfigured"} for value in statuses.values()),
            "active_openings": len(listings), "average_score": round(sum(role.score for role in listings) / len(listings)) if listings else 0,
            "verified_open": sum(role.verified_open for role in listings), "merged_duplicates": book.merged,
            "enrichment": enrichment,
            "distribution": dict(distribution), "tiers": {key: tiers.get(key, 0) for key in ("strong", "promising", "explore")},
            "source_statuses": statuses}}
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if enricher:
            enricher.close()
        if owned:
            await client.aclose()
        book.clear()
