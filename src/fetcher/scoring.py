"""Explainable match score: where to look first, not a prediction of eligibility or hiring.

score = 40 skills + 35 role relevance + 10 location + 10 degree level + 5 timing

* Skills: the share of the listing's recognized requirements the student has
  (IDF-weighted, with a Bayesian prior so one matching keyword is not "100%").
  Title-only feeds get a fixed, clearly labeled neutral value.
* Role relevance: whether the role belongs to the student's field, from the
  title, the feed's role category, and the description, with partial credit for
  related fields (e.g. computer science <-> data science).
* Location, degree level, and timing use only stated listing facts.
"""
from datetime import date

from src.config import FIELDS
from src.fetcher.normalizer import term_start
from src.geo import place_info
from src.models import InternshipListing, UserProfile
from src.taxonomy import affinity, description_fields, find_skills, skill_weight, title_fields

WEIGHTS = {"skills": 40, "relevance": 35, "location": 10, "level": 10, "timing": 5}
TIERS = ((75, "strong"), (55, "promising"), (0, "explore"))
SCORE_BASIS = ("40% skill evidence + 35% role relevance + 10% location + 10% degree level + 5% timing, "
               "minus penalties for likely dealbreakers (outside the US, below the required degree, after graduation).")
PENALTIES = {"international": 15.0, "degree_level": 10.0, "after_graduation": 10.0}
SUPPORT_WEIGHT, MIN_SUPPORT = 9.0, 6.0  # ~4 and ~2.5 field-specific skills of matched evidence
TITLE_ONLY_SKILLS = 0.35  # Neutral: the feed gave no requirements to compare against.
LEVEL_RANK = {"High School": 0, "Associate's": 1, "Bachelor's": 2, "Master's": 3, "MBA": 3, "PhD": 4}
USER_LEVEL = {"Associate": "Associate's", "Bachelor's": "Bachelor's", "Master's": "Master's", "Doctorate": "PhD"}


def tier_for(score: int) -> str:
    return next(name for floor, name in TIERS if score >= floor)


def note(tone: str, text: str) -> dict[str, str]:
    return {"tone": tone, "text": text}


def skill_fit(user: set[str], listing_skills: set[str], title_skills: set[str], full: bool, notes: list) -> float:
    """Coverage of the listing's requirements, discounted until there is enough
    matched evidence (about four specific skills) to trust it."""
    if not user:
        notes.append(note("info", "Add skills to personalize this score"))
        return 0.5
    title_bonus = 0.1 if title_skills & user else 0.0
    if not full:
        return TITLE_ONLY_SKILLS + title_bonus
    if not listing_skills:
        return 0.45 + title_bonus
    have = sum(skill_weight(skill) for skill in listing_skills & user)
    total = sum(skill_weight(skill) for skill in listing_skills)
    # Small postings need less evidence, but never less than ~2-3 specific skills.
    support = min(1.0, have / min(SUPPORT_WEIGHT, max(total, MIN_SUPPORT)))
    return min(1.0, (have / total) * (0.35 + 0.65 * support) + title_bonus / 2)


def listing_fields(listing: InternshipListing) -> dict[str, float]:
    strengths = dict(title_fields(listing.title))
    for index, field in enumerate(listing.feed_fields):
        strengths[field] = max(strengths.get(field, 0.0), 0.9 if index == 0 else 0.75)
    for field, value in description_fields(listing.description).items():
        strengths[field] = max(strengths.get(field, 0.0), value)
    return strengths


def relevance_fit(profile: UserProfile, strengths: dict[str, float], notes: list) -> float:
    if not profile.fields:
        return 0.5
    if not strengths or max(strengths.values()) < 0.2:
        notes.append(note("info", "Role type unclear from the listing"))
        return 0.4
    best, best_field = 0.0, None
    for rank, user_field in enumerate(profile.fields):
        weight = 1.0 if rank == 0 else 0.85
        for field, strength in strengths.items():
            value = weight * affinity(user_field, field) * strength
            if value > best:
                best, best_field = value, field
    if best >= 0.6 and best_field:
        notes.append(note("good", f"{FIELDS[best_field]['short']} role"))
    elif best < 0.3:
        top = max(strengths, key=strengths.get)
        notes.append(note("warn", f"Outside your field: {FIELDS[top]['short'].lower()} role"))
    return best


def location_fit(listing: InternshipListing, state: str | None, notes: list) -> tuple[float, str, float]:
    places = listing.locations or ([listing.location] if listing.location and listing.location != "Location not listed" else [])
    display = places[0] if places else "Location not listed"
    if not places:
        return (0.5 if state else 0.7), display, 0.0
    infos = [(place, *place_info(place)) for place in places]
    local = [place for place, states, *_ in infos if state and state in states]
    remote = any(is_remote and not intl for _, _, is_remote, _, intl in infos) or listing.work_mode == "Remote"
    international = all(intl for *_, intl in infos)
    ranked = sorted(infos, key=lambda info: (not (state and state in info[1]), not (info[2] and not info[4]), info[4]))
    display = ranked[0][0]
    extra = len(places) - 1
    if extra > 0:
        display += f" +{extra} more"
    if international:
        notes.append(note("warn", "Outside the US"))
        return (0.05 if state else 0.2), display, PENALTIES["international"]
    if local:
        notes.append(note("good", f"In {state}"))
        return 1.0, display, 0.0
    if remote:
        notes.append(note("good", "Remote option"))
        return (0.85 if state else 0.8), display, 0.0
    return (0.45 if state else 0.7), display, 0.0


def level_fit(profile: UserProfile, listing: InternshipListing, notes: list, penalties: dict) -> float:
    levels = [level for level in listing.degrees if level in LEVEL_RANK]
    if not levels:
        return 0.8
    user = USER_LEVEL.get(profile.degree_level or "")
    ranks = [LEVEL_RANK[level] for level in levels]
    if user is None:
        if min(ranks) <= LEVEL_RANK["Bachelor's"]:
            return 0.8
        notes.append(note("warn", f"{'/'.join(levels)} students"))
        return 0.45
    rank = LEVEL_RANK[user]
    if user in levels or (user == "Master's" and "MBA" in levels):
        notes.append(note("good", f"Open to {user} students"))
        return 1.0
    if rank < min(ranks):
        notes.append(note("warn", f"{'/'.join(levels)}-level role"))
        penalties["degree_level"] = PENALTIES["degree_level"]
        return 0.1
    if rank > max(ranks):
        notes.append(note("info", f"Aimed at {'/'.join(levels)} students"))
        return 0.55
    return 0.7


def timing_fit(profile: UserProfile, listing: InternshipListing, notes: list, today: date, penalties: dict) -> float:
    starts = [start for start in map(term_start, listing.terms) if start]
    value = 0.7
    if starts:
        months = [(year - today.year) * 12 + month - today.month for year, month in starts]
        graduation = profile.graduation_year
        if graduation and all(start >= (graduation, 5) for start in starts):
            notes.append(note("warn", f"Starts after your expected {graduation} graduation"))
            value = 0.15
            penalties["after_graduation"] = PENALTIES["after_graduation"]
        elif any(0 <= gap <= 15 for gap in months):
            value = 1.0
    if listing.posted_at and not listing.verified_open:
        try:
            age = (today - date.fromisoformat(listing.posted_at)).days
        except ValueError:
            age = 0
        if age > 150:
            notes.append(note("info", f"Posted {age // 30} months ago"))
            value *= 0.6
    return value


def score_listing(listing: InternshipListing, profile: UserProfile, today: date | None = None) -> InternshipListing:
    today = today or date.today()
    notes: list[dict[str, str]] = []
    full = bool(listing.description.strip())
    user = set(profile.skills)
    title_skills = find_skills(listing.title)
    listing_skills = find_skills(listing.title + "\n" + listing.description)
    matched = user & listing_skills
    strengths = listing_fields(listing)
    location_value, display, international = location_fit(listing, profile.location, notes)
    penalties = {"international": international} if international else {}
    values = {
        "skills": skill_fit(user, listing_skills, title_skills, full, notes),
        "relevance": relevance_fit(profile, strengths, notes),
        "location": location_value,
        "level": level_fit(profile, listing, notes, penalties),
        "timing": timing_fit(profile, listing, notes, today, penalties),
    }
    points = {key: round(WEIGHTS[key] * min(1.0, max(0.0, value)), 2) for key, value in values.items()}
    # Likely dealbreakers subtract points so they cannot ride on strong skill overlap.
    points.update({f"penalty_{key}": -value for key, value in penalties.items()})
    listing.score = max(0, min(100, round(sum(points.values()))))
    listing.tier = tier_for(listing.score)
    listing.score_breakdown = points
    listing.location = display
    listing.matched_skills = sorted(matched)
    listing.matched_keywords = sorted(matched)
    listing.missing_skills = sorted(listing_skills - user, key=lambda skill: (-skill_weight(skill), skill))[:6] if full and user else []
    listing.role_fields = [field for field, value in sorted(strengths.items(), key=lambda item: -item[1]) if value >= 0.6]
    listing.match_evidence = "title_and_description" if full else "title_only"
    listing.score_basis = SCORE_BASIS + ("" if full else " Limited evidence: title only, so skill evidence is neutral.")
    tone_order = {"good": 0, "warn": 1, "info": 2}
    listing.fit_notes = sorted(notes, key=lambda item: tone_order[item["tone"]])
    return listing
