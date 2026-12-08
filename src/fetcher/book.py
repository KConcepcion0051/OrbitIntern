"""In-memory, per-scan registry that scores listings and merges duplicates.

The same role often appears once per city (Palantir posts each office
separately) and again in community feeds. Those are merged into one card that
keeps the richest evidence: a direct ATS description beats a title-only row,
while community metadata (terms, degree levels) is kept.
"""
from src.fetcher.normalizer import listing_key
from src.fetcher.scoring import score_listing
from src.models import InternshipListing, UserProfile

MAX_LOCATIONS = 30


def _unique(*groups):
    seen = []
    for group in groups:
        for item in group or []:
            if item and item not in seen:
                seen.append(item)
    return seen


def _evidence(listing: InternshipListing):
    return bool(listing.description.strip()), listing.application_type == "Direct ATS", len(listing.description)


def merge(current: InternshipListing, other: InternshipListing) -> InternshipListing:
    rich, poor = (other, current) if _evidence(other) > _evidence(current) else (current, other)
    locations = _unique(rich.locations or [rich.location], poor.locations or [poor.location])
    locations = [place for place in locations if place != "Location not listed"][:MAX_LOCATIONS]
    work_mode = rich.work_mode if rich.work_mode != "Unspecified" else poor.work_mode
    return rich.model_copy(update={
        "id": current.id, "dedupe_key": current.dedupe_key, "locations": locations,
        "location": locations[0] if locations else "Location not listed",
        "deadline": rich.deadline or poor.deadline, "salary": rich.salary or poor.salary,
        "posted_at": rich.posted_at or poor.posted_at, "terms": _unique(rich.terms, poor.terms),
        "degrees": rich.degrees or poor.degrees, "sponsorship": rich.sponsorship or poor.sponsorship,
        "feed_fields": _unique(rich.feed_fields, poor.feed_fields), "work_mode": work_mode,
        "is_remote": work_mode == "Remote", "is_international": rich.is_international and poor.is_international,
        "verified_open": rich.verified_open or poor.verified_open,
    })


class ListingBook:
    def __init__(self, profile: UserProfile):
        self.profile = profile
        self.listings: dict[str, InternshipListing] = {}
        self.by_key: dict[str, str] = {}
        self.by_url: dict[str, str] = {}
        self.removed: set[str] = set()
        self.merged = 0

    def add(self, role: InternshipListing) -> tuple[str | None, InternshipListing | None]:
        """Returns ('role_found' | 'role_updated' | None, listing)."""
        key = role.dedupe_key or listing_key(role.company, role.title)
        existing = self.by_url.get(role.id) or self.by_key.get(key)
        if existing in self.removed:
            return None, None
        if existing is None:
            role.dedupe_key = key
            scored = score_listing(role, self.profile)
            self.listings[scored.id] = scored
            self.by_key[key] = self.by_url[role.id] = scored.id
            return "role_found", scored
        self.by_url[role.id] = existing
        self.merged += 1
        current = self.listings[existing]
        before = current.model_dump()
        combined = score_listing(merge(current, role), self.profile)
        self.listings[existing] = combined
        return ("role_updated", combined) if combined.model_dump() != before else (None, None)

    def replace(self, listing: InternshipListing) -> InternshipListing:
        scored = score_listing(listing, self.profile)
        self.listings[scored.id] = scored
        return scored

    def remove(self, listing_id: str) -> None:
        self.listings.pop(listing_id, None)
        self.removed.add(listing_id)

    def values(self) -> list[InternshipListing]:
        return list(self.listings.values())

    def clear(self) -> None:
        self.listings.clear()
        self.by_key.clear()
        self.by_url.clear()
        self.removed.clear()
