"""Compiled keyword taxonomy shared by resume parsing and listing scoring.

All matching is deterministic and boundary-aware. Each lexicon compiles its
variants into one alternation, so a 60,000-character description is scanned
once per lexicon instead of once per keyword.
"""
import math
import re
from collections import Counter
from functools import lru_cache

from src.config import FIELDS, TAXONOMY

LEFT, RIGHT = r"(?<![\w+#])", r"(?![\w+#])"
# A one-letter language ("C", "R") or a common English word ("Go", "Swift") counts
# only when written as a list item: "Python, C, Java" or "experience with Go and Rust".
LIST_BEFORE = r"(?:^|[,/;:•|·]|(?<=\s)\(|\b(?:and|or|in|with|of|including|using|like)\s)\s*"
LIST_AFTER = r"(?=\s*(?:[,/);:•|·]|\.(?:\s|$)|$|\b(?:and|or|programming|language)\b))"


def _pattern(variant: str) -> str:
    # Spaces and hyphens are interchangeable: "full stack" == "full-stack".
    return re.escape(variant).replace(r"\-", r"[\s\-]?").replace(r"\ ", r"[\s\-]+")


def _alternation(variants) -> str:
    return "|".join(_pattern(variant) for variant in sorted(set(variants), key=len, reverse=True))


def _is_exact(variant: str) -> bool:
    """All-capital entries such as IT, AI, SWE, RF and FP&A are matched case-sensitively."""
    return any(ch.isalpha() for ch in variant) and variant == variant.upper()


class Lexicon:
    """Maps many surface variants to canonical keys and counts them in text."""

    def __init__(self, variants: dict[str, list[str]], exact: dict[str, list[str]] | None = None,
                 listed: dict[str, list[str]] | None = None):
        self.lookup, self.exact_lookup = {}, {}
        for key, items in variants.items():
            for item in items:
                if _is_exact(item):
                    self.exact_lookup[item] = key
                else:
                    self.lookup[item.lower()] = key
        for key, items in (exact or {}).items():
            for item in items:
                self.exact_lookup[item] = key
        self.ci = re.compile(LEFT + "(" + _alternation(self.lookup) + ")" + RIGHT, re.I) if self.lookup else None
        self.cs = re.compile(LEFT + "(" + _alternation(self.exact_lookup) + ")" + RIGHT) if self.exact_lookup else None
        self.listed = [(key, re.compile(LIST_BEFORE + "(" + _alternation(items) + ")" + LIST_AFTER, re.M))
                       for key, items in (listed or {}).items() if items]
        self._normal = {re.sub(r"[\s\-]+", " ", variant): key for variant, key in self.lookup.items()}

    def _key(self, matched: str) -> str | None:
        text = re.sub(r"[\s\-]+", " ", matched.lower())
        return self.lookup.get(matched.lower()) or self._normal.get(text) or self._normal.get(text.replace(" ", "")) \
            or next((key for variant, key in self._normal.items() if variant.replace(" ", "") == text.replace(" ", "")), None)

    def counts(self, text: str) -> Counter:
        found = Counter()
        if not text:
            return found
        if self.ci:
            for match in self.ci.finditer(text):
                key = self._key(match[1])
                if key:
                    found[key] += 1
        if self.cs:
            for match in self.cs.finditer(text):
                found[self.exact_lookup[match[1]]] += 1
        for key, pattern in self.listed:
            hits = len(pattern.findall(text))
            if hits:
                found[key] += hits
        return found

    def keys(self, text: str) -> set[str]:
        return set(self.counts(text))


def _skill_lexicon() -> Lexicon:
    ambiguous = set(TAXONOMY.get("ambiguous", []))
    aliases = TAXONOMY.get("aliases", {})
    skills = {skill for field in FIELDS.values() for skill in field["skills"]}
    variants = {skill: ([] if skill in ambiguous else [skill]) + aliases.get(skill, []) for skill in skills}
    exact = {skill: items for skill, items in TAXONOMY.get("exact_case", {}).items() if skill in skills}
    listed = {skill: items for skill, items in TAXONOMY.get("list_context", {}).items() if skill in skills}
    return Lexicon(variants, exact, listed)


SKILLS = _skill_lexicon()
# Resume/description vocabulary for field classification (no generic title words).
VOCAB_GROUPS = {"skills": 1.0, "terms": 2.0, "degrees": 4.0}
_vocab_owners: dict[str, list[tuple[str, float]]] = {}
for _field, _data in FIELDS.items():
    for _group, _weight in (("terms", 2.0), ("degrees", 4.0)):
        for _term in _data[_group]:
            _vocab_owners.setdefault(_term.lower(), []).append((_field, _weight))
VOCAB = Lexicon({term: [term] for term in _vocab_owners})
# Job-title vocabulary: what kind of role a listing is.
_role_owners: dict[str, set[str]] = {}
for _field, _data in FIELDS.items():
    for _term in _data.get("roles", []) + _data["terms"] + _data["degrees"]:
        _role_owners.setdefault(_term if _is_exact(_term) else _term.lower(), set()).add(_field)
ROLES = Lexicon({term: [term] for term in _role_owners})


@lru_cache(maxsize=None)
def skill_fields(skill: str) -> frozenset[str]:
    return frozenset(key for key, field in FIELDS.items() if skill in field["skills"])


@lru_cache(maxsize=None)
def skill_weight(skill: str) -> float:
    """Inverse field frequency: Verilog is more specific evidence than Python."""
    return math.log((1 + len(FIELDS)) / (1 + max(1, len(skill_fields(skill))))) + 1


@lru_cache(maxsize=None)
def vocab_weight(term: str) -> float:
    owners = {field for field, _ in _vocab_owners.get(term, [])} | set(skill_fields(term))
    return math.log((1 + len(FIELDS)) / (1 + max(1, len(owners)))) + 1


def affinity(user_field: str, listing_field: str) -> float:
    if user_field == listing_field:
        return 1.0
    return float(FIELDS.get(user_field, {}).get("related", {}).get(listing_field, 0.0))


def find_skills(text: str) -> set[str]:
    return SKILLS.keys(text)


def field_scores(text: str) -> dict[str, float]:
    """Log-frequency, inverse-field-frequency evidence for each field in free text."""
    scores = dict.fromkeys(FIELDS, 0.0)
    for skill, count in SKILLS.counts(text).items():
        for field in skill_fields(skill):
            scores[field] += VOCAB_GROUPS["skills"] * math.log1p(count) * skill_weight(skill)
    for term, count in VOCAB.counts(text).items():
        for field, weight in _vocab_owners.get(term, []):
            scores[field] += weight * math.log1p(count) * vocab_weight(term)
    return scores


TITLE_SPLIT = re.compile(r"\s*(?:,|\s[-–—|/]\s|:|\|)\s*")
GENERIC_WORDS = {"summer", "fall", "spring", "winter", "intern", "interns", "internship", "internships", "co", "op", "coop",
                 "ops", "student", "program", "undergraduate", "graduate", "university", "campus", "early", "career"}


def generic_segment(segment: str) -> bool:
    """True when a title segment names no role: "Intern", "Summer 2027 Internship"."""
    words = re.findall(r"[a-z0-9]+", segment.lower())
    return all(word in GENERIC_WORDS or re.fullmatch(r"20\d{2}", word) for word in words)


def title_fields(title: str) -> dict[str, float]:
    """Fields named by a job title. The first segment that names a field is the
    role itself (1.0). Later segments usually name a team or product (0.6), unless
    everything before them was generic ("Intern - Software Engineering": 0.9)."""
    strengths, first, generic_so_far = {}, True, True
    for segment in TITLE_SPLIT.split(title or ""):
        hits = {field for role in ROLES.keys(segment) for field in _role_owners.get(role, ())}
        if hits:
            weight = 1.0 if first else 0.6
            if first and not generic_so_far:
                weight = 0.6
            elif not first and generic_so_far:
                weight = 0.9
            for field in hits:
                strengths[field] = max(strengths.get(field, 0.0), weight)
            first = False
        generic_so_far = generic_so_far and not hits and generic_segment(segment)
    return strengths


def description_fields(text: str) -> dict[str, float]:
    """Distinct, field-specific evidence in a description, capped below title evidence."""
    if not text:
        return {}
    totals = dict.fromkeys(FIELDS, 0.0)
    for skill in SKILLS.keys(text):
        for field in skill_fields(skill):
            totals[field] += skill_weight(skill)
    for term in VOCAB.keys(text):
        for field, _ in _vocab_owners.get(term, []):
            totals[field] += vocab_weight(term)
    return {field: round(0.7 * min(1.0, value / 6), 3) for field, value in totals.items() if value}
