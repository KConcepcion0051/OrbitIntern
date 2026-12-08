"""US state and work-location evidence from free text and listing locations."""
import re
from functools import lru_cache

STATES = dict(pair.split(":") for pair in (
    "AL:Alabama|AK:Alaska|AZ:Arizona|AR:Arkansas|CA:California|CO:Colorado|CT:Connecticut|DE:Delaware|DC:District of Columbia|FL:Florida|GA:Georgia|HI:Hawaii|ID:Idaho|IL:Illinois|IN:Indiana|IA:Iowa|KS:Kansas|KY:Kentucky|LA:Louisiana|ME:Maine|MD:Maryland|MA:Massachusetts|MI:Michigan|MN:Minnesota|MS:Mississippi|MO:Missouri|MT:Montana|NE:Nebraska|NV:Nevada|NH:New Hampshire|NJ:New Jersey|NM:New Mexico|NY:New York|NC:North Carolina|ND:North Dakota|OH:Ohio|OK:Oklahoma|OR:Oregon|PA:Pennsylvania|RI:Rhode Island|SC:South Carolina|SD:South Dakota|TN:Tennessee|TX:Texas|UT:Utah|VT:Vermont|VA:Virginia|WA:Washington|WV:West Virginia|WI:Wisconsin|WY:Wyoming"
).split("|"))
NAMES = {name.lower(): code for code, name in STATES.items()}
# Longest first so "West Virginia" wins over "Virginia".
NAME_PATTERN = re.compile(r"\b(" + "|".join(re.escape(name) for name in sorted(STATES.values(), key=len, reverse=True)) + r")\b", re.I)
DC_PATTERN = re.compile(r"\bwashington,?\s*d\.?\s?c\b\.?|\bdistrict of columbia\b", re.I)
# "Hartford, CT", "Hartford, CT 06103", "Hartford, CT." Two capitals after a comma.
CODE_PATTERN = re.compile(r",\s*([A-Z]{2})(?:\s+\d{5}(?:-\d{4})?)?(?=$|[\s,;.)|/])")
CITIES = {
    "nyc": "NY", "new york city": "NY", "manhattan": "NY", "brooklyn": "NY", "sf": "CA", "south sf": "CA",
    "san francisco": "CA", "bay area": "CA", "los angeles": "CA", "san jose": "CA", "san diego": "CA", "palo alto": "CA",
    "mountain view": "CA", "sunnyvale": "CA", "seattle": "WA", "redmond": "WA", "bellevue": "WA", "boston": "MA",
    "cambridge, ma": "MA", "chicago": "IL", "austin": "TX", "dallas": "TX", "houston": "TX", "denver": "CO",
    "atlanta": "GA", "pittsburgh": "PA", "philadelphia": "PA", "miami": "FL", "phoenix": "AZ", "detroit": "MI",
    "minneapolis": "MN", "salt lake city": "UT", "portland, or": "OR", "raleigh": "NC", "durham": "NC", "hartford": "CT",
}
CITY_PATTERN = re.compile(r"\b(" + "|".join(re.escape(city) for city in sorted(CITIES, key=len, reverse=True)) + r")\b", re.I)
US_PATTERN = re.compile(r"\b(?:united states|usa|u\.s\.a?\.?|us)\b", re.I)
REMOTE_PATTERN = re.compile(r"\b(?:remote|work from home|wfh|anywhere)\b", re.I)
FOREIGN = (
    "united kingdom|england|scotland|london|uk|canada|toronto|vancouver|montreal|ottawa|waterloo|calgary|germany|berlin|munich|"
    "france|paris|india|bangalore|bengaluru|hyderabad|pune|mumbai|singapore|japan|tokyo|china|beijing|shanghai|shenzhen|hong kong|"
    "taiwan|taipei|korea|seoul|australia|sydney|melbourne|ireland|dublin|netherlands|amsterdam|switzerland|zurich|israel|tel aviv|"
    "mexico|brazil|spain|madrid|barcelona|italy|milan|poland|warsaw|sweden|stockholm|denmark|copenhagen|norway|finland|austria|"
    "vienna|belgium|czech|prague|romania|portugal|lisbon|philippines|vietnam|malaysia|indonesia|uae|dubai|emea|apac|europe|"
    "serbia|belgrade|ukraine|kyiv|greece|athens|turkey|istanbul|egypt|nigeria|kenya|south africa|argentina|chile|colombia|bogota|peru|"
    "costa rica|new zealand|thailand|bangkok|pakistan|saudi arabia|qatar|hungary|budapest|estonia|lithuania|latvia|luxembourg|"
    "ontario|british columbia|quebec|alberta|nova scotia|île-de-france|ile-de-france|linz"
)
FOREIGN_PATTERN = re.compile(r"\b(?:" + FOREIGN + r")\b", re.I)
PROVINCE_PATTERN = re.compile(r",\s*(?:ON|BC|QC|AB|NS|MB|SK|NB|NL|PE)\b")


def detect_state(text: str) -> str | None:
    """Earliest US-state evidence in a resume (the contact header usually comes first)."""
    if not text:
        return None
    stripped = text.strip()
    if stripped.upper() in STATES and len(stripped) == 2:
        return stripped.upper()
    if stripped.lower() in NAMES:
        return NAMES[stripped.lower()]
    candidates = []
    for match in DC_PATTERN.finditer(text):
        candidates.append((match.start(), "DC"))
    for match in CODE_PATTERN.finditer(text):
        if match[1] in STATES:
            candidates.append((match.start(), match[1]))
    for match in NAME_PATTERN.finditer(text):
        if match[1].lower() == "washington" and DC_PATTERN.match(text, match.start()):
            continue
        candidates.append((match.start(), NAMES[match[1].lower()]))
    if not candidates and len(stripped) <= 80:
        city = CITY_PATTERN.search(stripped)
        if city:
            return CITIES[city[1].lower()]
    return min(candidates)[1] if candidates else None


@lru_cache(maxsize=8192)
def place_info(location: str) -> tuple[frozenset[str], bool, bool, bool]:
    """(states, remote, us, international_only) for a listing location string."""
    text = location or ""
    if text.strip() in {"LA", "SF", "NYC"}:  # Community-feed shorthand for cities, not Louisiana.
        text = {"LA": "Los Angeles", "SF": "San Francisco", "NYC": "New York City"}[text.strip()]
    states = set()
    if DC_PATTERN.search(text):
        states.add("DC")
    foreign = bool(FOREIGN_PATTERN.search(text) or PROVINCE_PATTERN.search(text))
    if not foreign:
        # "Toronto, ON, CA": with foreign evidence, a bare code is a country, not a state.
        for match in re.finditer(r"(?:^|[,(/;|]\s*|\s)([A-Z]{2})(?=$|[\s,;)/|])", text):
            if match[1] in STATES:
                states.add(match[1])
    for match in NAME_PATTERN.finditer(text):
        if match[1].lower() == "washington" and DC_PATTERN.match(text, match.start()):
            continue
        states.add(NAMES[match[1].lower()])
    for match in CITY_PATTERN.finditer(text):
        states.add(CITIES[match[1].lower()])
    remote = bool(REMOTE_PATTERN.search(text))
    us = bool(states) or bool(US_PATTERN.search(text))
    return frozenset(states), remote, us, foreign and not us
