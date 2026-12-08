"""Fetch full public postings for top title-only matches.

Community feeds give only a title, so their skill evidence is neutral and their
"active" flag is maintainer-reported. For the best-ranked of those listings
whose apply link is a public Greenhouse, Lever, or Ashby posting, this reads the
posting from the employer's public job-board API. That (a) scores the role on
its real requirements and (b) confirms it is still open: a 404, or absence from
the employer's public board, means the posting was taken down.

Requests contain only the public posting identifiers from the feed's URL; no
profile data is sent.
"""
import asyncio
import re

import httpx

from src.fetcher.government import SourceFetchError
from src.fetcher.normalizer import plain, salary_text, split_locations, to_date
from src.models import InternshipListing

GREENHOUSE = re.compile(r"^https://(?:job-)?boards\.greenhouse\.io/([\w-]+)/jobs/(\d+)")
LEVER = re.compile(r"^https://jobs\.lever\.co/([\w.-]+)/([0-9a-f]{8}-[0-9a-f-]{27})")
ASHBY = re.compile(r"^https://jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f]{8}-[0-9a-f-]{27})")
MIN_SCORE = 50
TIME_BUDGET = 45


def detail_target(url: str) -> tuple[str, str, str] | None:
    for kind, pattern in (("greenhouse", GREENHOUSE), ("lever", LEVER), ("ashby", ASHBY)):
        match = pattern.match(url or "")
        if match:
            return kind, match[1], match[2]
    return None


def candidates(listings: list[InternshipListing], limit: int) -> list[InternshipListing]:
    pool = [listing for listing in listings if listing.match_evidence == "title_only" and not listing.is_sample
            and listing.score >= MIN_SCORE and detail_target(listing.url)]
    return sorted(pool, key=lambda listing: (-listing.score, listing.id))[:limit]


def detail_update(kind: str, row: dict, listing: InternshipListing) -> dict:
    if kind == "greenhouse":
        description = plain(row.get("content", ""))
        locations = split_locations((row.get("location") or {}).get("name", ""))
        posted = to_date(row.get("first_published") or row.get("updated_at"))
    elif kind == "lever":
        description = " ".join([row.get("descriptionPlain") or plain(row.get("description", "")),
                                *(plain(item.get("content")) for item in row.get("lists", [])),
                                row.get("additionalPlain") or ""])
        locations = split_locations((row.get("categories") or {}).get("allLocations") or (row.get("categories") or {}).get("location", ""))
        posted = to_date(row.get("createdAt"))
    else:
        description = plain(row.get("descriptionPlain") or row.get("descriptionHtml", ""))
        locations = split_locations([row.get("location", "")] + list(row.get("secondaryLocations") or []))
        posted = to_date(row.get("publishedAt"))
    description = plain(description)[:60000]
    try:
        salary = listing.salary or salary_text(row, kind, description)
    except (ValueError, TypeError, AttributeError):
        salary = listing.salary
    return {"description": description, "salary": salary, "verified_open": True,
            "posted_at": listing.posted_at or posted, "locations": listing.locations or locations}


class Enricher:
    def __init__(self, feeds):
        self.feeds = feeds
        self.boards: dict[str, asyncio.Task] = {}

    async def ashby_board(self, slug: str) -> dict:
        if slug not in self.boards:
            self.boards[slug] = asyncio.create_task(self.feeds.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
        return await self.boards[slug]

    async def check(self, listing: InternshipListing) -> tuple[str, dict | None]:
        """('open', update) | ('closed', None) | ('unknown', None)"""
        kind, slug, job = detail_target(listing.url)
        try:
            if kind == "greenhouse":
                row = await self.feeds.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job}")
            elif kind == "lever":
                row = await self.feeds.get_json(f"https://api.lever.co/v0/postings/{slug}/{job}", params={"mode": "json"})
            else:
                try:
                    board = await self.ashby_board(slug)
                except (httpx.HTTPError, ValueError, SourceFetchError):
                    return "unknown", None  # A missing board says nothing about the posting.
                row = next((item for item in board.get("jobs", []) if item.get("id") == job), None)
                if row is None or row.get("isListed") is False:
                    return "closed", None
        except httpx.HTTPStatusError as exc:
            return ("closed", None) if exc.response.status_code in {404, 410} else ("unknown", None)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, SourceFetchError):
            return "unknown", None
        if not isinstance(row, dict):
            return "unknown", None
        return "open", detail_update(kind, row, listing)

    def close(self):
        for task in self.boards.values():
            task.cancel()
