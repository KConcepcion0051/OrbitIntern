import re
from datetime import date

from src.config import FIELDS
from src.geo import STATES, detect_state  # noqa: F401  (STATES re-exported for callers)
from src.models import UserProfile
from src.taxonomy import SKILLS, field_scores

EDUCATION_LINE = re.compile(
    r"universit|college|institute|school of|polytechnic|\bgpa\b|graduat|class of|expected|anticipated|\bdegree\b|"
    r"bachelor|master|ph\.?\s?d|doctor|associate'?s? (?:degree|of|in)|\b[bm]\.\s?[sa]\.|\bb\.?sc\b|\bm\.?sc\b|\bm\.?eng\b|\bb\.?eng\b|\bmba\b|major|minor",
    re.I)
NOT_A_DEGREE = re.compile(r"\bms\s+(?:office|excel|word|powerpoint|project|teams|access|sql|visio|outlook|azure)\b", re.I)
DEGREES = [
    # "Ph.D. in Physics" or "PhD candidate", but not "worked with PhD students".
    ("Doctorate", re.compile(r"\b(?:ph\.?\s?d\.?(?=\s*(?:,|\(|in\b|of\b|candidate|program|$|[-–—|])|\s+(?:19|20)\d{2})|doctor of (?:philosophy|science|engineering)|doctorate\b|doctoral (?:candidate|program))", re.I | re.M)),
    ("Master's", re.compile(r"\b(?:master(?:'s|s)?\s+(?:of|in|degree|program|candidate)\b|m\.\s?s\.|m\.\s?a\.|m\.?sc\b|m\.?eng\b|mba\b|ms(?=\s+(?:in|of)\b)|ms,)", re.I)),
    ("Bachelor's", re.compile(r"\b(?:bachelor(?:'s|s)?\b|b\.\s?s\.|b\.\s?a\.|b\.?sc\b|b\.?eng\b|b\.?s\.?e\b|bs(?=\s+(?:in|of)\b)|ba(?=\s+(?:in|of)\b)|bs,|ba,|undergraduate\b)", re.I)),
    ("Associate", re.compile(r"\b(?:associate(?:'s)?\s+(?:degree|of|in)\b|a\.\s?a\.\s?s?\.|a\.\s?s\.)", re.I)),
]
GRADUATION = re.compile(r"(?:graduat\w*|class of|expected|anticipated|grad\.?)[^\n\d]{0,35}((?:19|20)\d{2})", re.I)
YEAR = re.compile(r"\b(20\d{2})\b")


def normalize_text(text: str) -> str:
    """Kept for compatibility; matching is case-aware inside the taxonomy."""
    return text.lower()


def occurrences(text: str, keyword: str) -> int:
    return len(re.findall(r"(?<![\w+#])" + re.escape(keyword) + r"(?![\w+#])", text, flags=re.I))


def extract_skills(text: str) -> list[str]:
    return sorted(SKILLS.keys(text or ""))


def education_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if EDUCATION_LINE.search(line)]


def detect_degree(text: str) -> str | None:
    """Highest degree named in education context; a Master's student usually lists a B.S. too."""
    scope = NOT_A_DEGREE.sub(" ", "\n".join(education_lines(text)) or text)
    for label, pattern in DEGREES:
        if pattern.search(scope):
            return label
    return None


def detect_graduation(text: str) -> int | None:
    this_year = date.today().year
    plausible = lambda year: this_year - 2 <= year <= this_year + 7  # noqa: E731
    years = [int(year) for year in GRADUATION.findall(text) if plausible(int(year))]
    if years:
        return years[0]
    # "B.S. Computer Science, May 2028" or "2024 – 2028" on an education line.
    lines = [int(year) for line in education_lines(text) for year in YEAR.findall(line) if plausible(int(year))]
    future = [year for year in lines if year >= this_year]
    return max(future) if future else None


def classify(text: str, field_override: str = "", location_override: str = "") -> UserProfile:
    text = text or ""
    raw = field_scores(text)
    words = max(1, len(text.split()))
    # Length-normalized so a long resume does not dominate by volume alone.
    scores = {key: value / words for key, value in raw.items()}
    ranked = sorted(scores, key=lambda key: (-scores[key], key))
    total = sum(scores.values()) or 1
    selected = [key for key in ranked if scores[key] > 0 and scores[key] >= scores[ranked[0]] * .45][:2]
    if field_override:
        selected = [field_override] + [key for key in selected if key != field_override]
    return UserProfile(
        fields=selected[:2], field_scores={key: round(value / total, 4) for key, value in scores.items()},
        skills=extract_skills(text), degree_level=detect_degree(text), graduation_year=detect_graduation(text),
        location=detect_state(location_override) if location_override.strip() else detect_state(text))


__all__ = ["classify", "extract_skills", "normalize_text", "occurrences", "STATES", "FIELDS"]
