import hashlib
import html
import re
from collections import Counter
from datetime import date, datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from src.geo import place_info
from src.models import InternshipListing, Source

INTERN = re.compile(r"\b(intern(?:ship)?s?|co[ -]?op|student trainee|working student|apprentice(?:ship)?|summer analyst|summer associate|fellowship)\b", re.I)
# Community internship feeds sometimes omit "intern" from titles; exclude only clear seniority.
SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|manager|director|head of|vp|vice president|new grad|full[- ]time)\b", re.I)
SEASON = re.compile(r"\b(winter|spring|summer|fall|autumn)\b[^,\d]{0,24}?(?:'(\d{2})\b|\b(20\d{2})\b)", re.I)
SEASON_START = {"winter": 1, "spring": 1, "summer": 5, "fall": 8, "autumn": 8}
DEGREE_CUES = [("PhD", re.compile(r"\bph\.?\s?d\b|\bdoctoral\b", re.I)), ("MBA", re.compile(r"\bmba\b", re.I)),
               ("Master's", re.compile(r"\bmaster'?s\b|\bgraduate (?:students?|intern(?:ship)?s?|research)\b|\bms\b(?=\s*(?:/|student|candidate))", re.I)),
               ("Bachelor's", re.compile(r"\bundergrad(?:uate)?s?\b|\bbachelor'?s\b", re.I))]
DEGREE_NAMES = {"phd": "PhD", "doctorate": "PhD", "master's": "Master's", "masters": "Master's", "mba": "MBA",
                "bachelor's": "Bachelor's", "bachelors": "Bachelor's", "associate's": "Associate's", "associates": "Associate's",
                "high school": "High School"}
COMPANY_NOISE = re.compile(r"\b(inc|llc|ltd|limited|corp|corporation|co|company|technologies|technology|group|holdings|the|"
                           r"international|industries|usa|us|plc|gmbh|lp|llp|labs?)\b")
TITLE_NOISE = re.compile(r"\b(20\d{2}|intern(?:ship)?s?|co[\s-]?ops?|summer|fall|spring|winter|autumn|program)\b")


def plain(value) -> str:
    text = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


def safe_url(value) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return None
        return value
    except ValueError:
        return None


def canonical_url(url: str) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_") and k not in {"gh_src", "source", "ref"}]
    path = re.sub(r"/(?:apply|application)/?$", "", parts.path.rstrip("/"))
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(sorted(query)), ""))


def expired(deadline: str | None) -> bool:
    if not deadline:
        return False
    try:
        closing = datetime.fromisoformat(deadline.replace("Z", "+00:00"))
        return closing.date() < datetime.now(timezone.utc).date()
    except (ValueError, TypeError):
        return False


def to_date(value) -> str | None:
    """ISO date from ISO strings, epoch seconds, or epoch milliseconds."""
    try:
        if isinstance(value, (int, float)) and value > 0:
            seconds = value / 1000 if value > 10_000_000_000 else value
            return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()
        if isinstance(value, str) and value.strip():
            return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).date().isoformat()
    except (ValueError, OverflowError, OSError):
        return None
    return None


def parse_terms(values, title: str = "") -> list[str]:
    """Canonical 'Summer 2027' terms from feed metadata and the title."""
    found = []
    for text in [*(values or []), title]:
        for match in SEASON.finditer(str(text or "")):
            year = int(match[3] or ("20" + match[2]))
            season = "Fall" if match[1].lower() == "autumn" else match[1].title()
            term = f"{season} {year}"
            if term not in found:
                found.append(term)
    return found


def term_start(term: str) -> tuple[int, int] | None:
    match = SEASON.match(term or "")
    if not match:
        return None
    return int(match[3] or ("20" + match[2])), SEASON_START[match[1].lower()]


def all_terms_past(terms: list[str], today: date | None = None) -> bool:
    today = today or date.today()
    starts = [start for start in map(term_start, terms) if start]
    return bool(starts) and all(start < (today.year, today.month) for start in starts)


def degree_levels(values, title: str) -> list[str]:
    cues = [label for label, pattern in DEGREE_CUES if pattern.search(title or "")]
    if cues:
        return cues
    levels = []
    for value in values or []:
        label = DEGREE_NAMES.get(str(value).strip().lower())
        if label and label not in levels:
            levels.append(label)
    return levels


def listing_key(company: str, title: str) -> str:
    name = COMPANY_NOISE.sub(" ", re.sub(r"[^a-z0-9 ]", " ", (company or "").lower()))
    role = TITLE_NOISE.sub(" ", SEASON.sub(" ", (title or "").lower()))
    return "".join(name.split()) + "|" + " ".join(re.sub(r"[^a-z0-9+#]+", " ", role).split())


def split_locations(value) -> list[str]:
    if isinstance(value, list):
        items = [plain(item.get("location") if isinstance(item, dict) else item) for item in value]
    else:
        items = [plain(part) for part in re.split(r"\s*[;|•·]\s*", plain(value))]
    unique = []
    for item in items:
        if item and item not in unique:
            unique.append(item)
    return unique


def salary_text(row: dict, kind: str, description: str) -> str | None:
    """Use explicit pay fields first; otherwise require currency and a pay period."""
    if kind == "usajobs":
        pay = row.get("PositionRemuneration") or []
        if pay and isinstance(pay[0], dict):
            item = pay[0]
            low, high = item.get("MinimumRange"), item.get("MaximumRange")
            if low is not None:
                amount = f"${float(low):,.2f}"
                if high is not None and float(high) != float(low):
                    amount += f" – ${float(high):,.2f}"
                return amount + (f" / {item['Description'].lower()}" if item.get("Description") else "")
    if kind == "ashby":
        compensation = row.get("compensation") or {}
        summary = compensation.get("scrapeableCompensationSalarySummary") or compensation.get("compensationTierSummary")
        if summary:
            return plain(summary)[:300]
    if kind == "lever" and isinstance(row.get("salaryRange"), dict):
        pay = row["salaryRange"]
        low, high = pay.get("min"), pay.get("max")
        if low is not None:
            currency = pay.get("currency", "")
            amount = f"{currency} {float(low):,.2f}".strip()
            if high is not None and float(high) != float(low):
                amount += f" – {float(high):,.2f}"
            return amount + (f" / {pay['interval']}" if pay.get("interval") else "")
    if isinstance(row.get("salary"), str) and row["salary"].strip():
        return plain(row["salary"])[:300]
    money = r"(?:\$|USD\s*)\s*\d[\d,]*(?:\.\d{1,2})?(?:[kK])?"
    match = re.search(money + r"(?:\s*(?:-|–|—|to)\s*(?:(?:\$|USD)\s*)?\d[\d,]*(?:\.\d{1,2})?[kK]?)?\s*(?:/|per\s+|a\s+|an\s+)?(?:hours?|hr|years?|yr|months?|weeks?|annually|hourly)\b", description, re.I)
    if match:
        return match[0].strip()
    stipend = re.search(r"\bstipend\s*(?:of|:)?\s*(" + money + r")", description, re.I)
    return f"Stipend {stipend[1]}" if stipend else None


def work_mode_of(mode: str, locations: list[str]) -> str:
    work = (mode + " " + " ".join(locations)).lower()
    if "hybrid" in work:
        return "Hybrid"
    if "remote" in work:
        return "Remote"
    if "onsite" in work or "on-site" in work or "on site" in work or "in office" in work:
        return "Onsite"
    return "Unspecified"


def normalize(payload, source: Source, stats: Counter | None = None) -> list[InternshipListing]:
    """Map one provider payload to listings. `stats` counts skipped rows by reason."""
    stats = stats if stats is not None else Counter()
    kind = source.type
    if kind in {"greenhouse", "ashby"}:
        rows = payload["jobs"]
    elif kind == "usajobs":
        rows = [row["MatchedObjectDescriptor"] for row in payload["SearchResult"]["SearchResultItems"]]
    elif kind == "github":
        rows = payload if isinstance(payload, list) else payload["listings"]
    else:
        rows = payload
    if not isinstance(rows, list):
        raise ValueError("Unexpected source schema")
    results = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            listing = normalize_row(row, source, stats)
            if listing:
                results.append(listing)
        except (TypeError, AttributeError, ValueError):
            # One malformed upstream row must not discard a healthy source.
            stats["malformed"] += 1
            continue
    return results


def normalize_row(row: dict, source: Source, stats: Counter) -> InternshipListing | None:
    kind = source.type
    title, description, locations, url, deadline = "", "", [], None, None
    company, mode, commitment, posted, terms, degrees, sponsorship, feed_fields = source.name, "", "", None, [], [], None, []
    if kind == "greenhouse":
        title, description = row.get("title"), row.get("content", "")
        locations = split_locations((row.get("location") or {}).get("name", ""))
        url, posted = row.get("absolute_url"), to_date(row.get("first_published") or row.get("updated_at"))
    elif kind == "lever":
        categories = row.get("categories") or {}
        title = row.get("text")
        description = row.get("descriptionPlain") or row.get("description", "")
        description += " " + " ".join(plain(item.get("content")) for item in row.get("lists", []))
        description += " " + plain(row.get("additionalPlain") or row.get("additional", ""))
        locations = split_locations(categories.get("allLocations") or categories.get("location", ""))
        url, posted = row.get("hostedUrl") or row.get("applyUrl"), to_date(row.get("createdAt"))
        mode, commitment = row.get("workplaceType", ""), categories.get("commitment", "")
    elif kind == "ashby":
        if row.get("isListed") is False:
            stats["unlisted"] += 1
            return None
        title, description = row.get("title"), row.get("descriptionPlain") or row.get("descriptionHtml", "")
        locations = split_locations([row.get("location", "")] + [item for item in row.get("secondaryLocations") or []])
        url, posted = row.get("jobUrl") or row.get("applyUrl"), to_date(row.get("publishedAt"))
        mode = row.get("workplaceType") or ("remote" if row.get("isRemote") else "")
        commitment = row.get("employmentType", "")
    elif kind == "usajobs":
        title, company = row.get("PositionTitle"), row.get("OrganizationName") or "Federal agency"
        details = (row.get("UserArea") or {}).get("Details") or {}
        description = " ".join(plain(row.get(key)) for key in ["QualificationSummary", "PositionSummary"])
        description += " " + plain(details.get("JobSummary")) + " " + plain(details.get("MajorDuties"))
        locations = split_locations(row.get("PositionLocationDisplay", ""))
        url, deadline = row.get("PositionURI"), row.get("ApplicationCloseDate")
        posted = to_date(row.get("PublicationStartDate"))
        # TeleworkEligible alone does not establish a remote job.
    elif kind == "github":
        if row.get("active") is False or row.get("is_active") is False or row.get("is_visible") is False \
                or str(row.get("status", "")).lower() in {"closed", "inactive"}:
            stats["closed"] += 1
            return None
        title, company = row.get("title") or row.get("role"), row.get("company_name") or row.get("company") or source.name
        locations = split_locations(row.get("locations") or row.get("location") or "")
        url, description = row.get("url") or row.get("application_url"), row.get("description", "")
        deadline, posted = row.get("deadline"), to_date(row.get("date_posted"))
        terms, degrees = row.get("terms") or [], row.get("degrees") or []
        if str(row.get("sponsorship") or "").strip() not in {"", "Other"}:
            sponsorship = plain(row["sponsorship"])
        feed_fields = list(source.category_fields.get(str(row.get("category") or ""), []))
    elif kind in {"usajobs_public", "usajobs_rss"}:
        title, company = row.get("title"), row.get("company") or "Federal agency"
        locations, url = split_locations(row.get("location", "")), row.get("url")
        description, deadline = row.get("description", ""), row.get("deadline")
        commitment = row.get("commitment", "")
    if kind.startswith("usajobs"):
        sponsorship = "U.S. citizenship typically required"
    title, description = plain(title), plain(description)[:60000]
    try:
        salary = salary_text(row, kind, description)
    except (ValueError, TypeError, AttributeError):
        salary = None  # Malformed optional pay must not discard an otherwise valid job.
    url = safe_url(url)
    if not title or not url:
        stats["invalid"] += 1
        return None
    if expired(deadline):
        stats["expired"] += 1
        return None
    is_intern = INTERN.search(title + " " + commitment)
    if not is_intern and (kind != "github" or SENIOR.search(title)):
        stats["not_internship"] += 1
        return None
    terms = parse_terms(terms, title)
    if all_terms_past(terms):
        stats["past_term"] += 1
        return None
    flags = [place_info(location) for location in locations]
    international = bool(flags) and all(intl for *_, intl in flags)
    work_mode = work_mode_of(str(mode or ""), locations)
    identity = hashlib.sha256(canonical_url(url).encode()).hexdigest()[:20]
    company = plain(company)
    return InternshipListing(
        id=identity, title=title, company=company, category=source.category,
        location=locations[0] if locations else "Location not listed", locations=locations,
        is_remote=work_mode == "Remote", is_international=international, work_mode=work_mode, url=url, deadline=deadline, salary=salary,
        posted_at=posted, terms=terms, degrees=degree_levels(degrees, title), sponsorship=sponsorship,
        application_type="Direct ATS" if kind in {"greenhouse", "lever", "ashby"} else "External",
        source_type=kind, source_name=source.name, description=description, feed_fields=feed_fields,
        # Read live from the employer's or agency's own listing system during this scan.
        verified_open=kind in {"greenhouse", "lever", "ashby", "usajobs", "usajobs_public", "usajobs_rss"},
        dedupe_key=listing_key(company, title))
