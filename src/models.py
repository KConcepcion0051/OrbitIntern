from pydantic import BaseModel, Field


class UserProfile(BaseModel):
    fields: list[str] = Field(default_factory=list)
    field_scores: dict[str, float] = Field(default_factory=dict)
    skills: list[str] = Field(default_factory=list)
    degree_level: str | None = None
    graduation_year: int | None = None
    location: str | None = None


class Source(BaseModel):
    id: str
    name: str
    type: str
    category: str
    slug: str | None = None
    url: str | None = None
    # Feed-provided role categories mapped to OrbitIntern fields (community feeds).
    category_fields: dict[str, list[str]] = Field(default_factory=dict, exclude=True)


class InternshipListing(BaseModel):
    id: str
    title: str
    company: str
    category: str
    location: str
    locations: list[str] = Field(default_factory=list)
    is_remote: bool = False
    is_international: bool = False
    work_mode: str = "Unspecified"
    url: str
    deadline: str | None = None
    salary: str | None = None
    posted_at: str | None = None
    terms: list[str] = Field(default_factory=list)
    degrees: list[str] = Field(default_factory=list)
    sponsorship: str | None = None
    application_type: str = "External"
    source_type: str
    source_name: str
    is_sample: bool = False
    verified_open: bool = False
    description: str = Field(default="", exclude=True)
    feed_fields: list[str] = Field(default_factory=list, exclude=True)
    dedupe_key: str = Field(default="", exclude=True)
    score: int = 0
    tier: str = "explore"
    role_fields: list[str] = Field(default_factory=list)
    matched_skills: list[str] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    fit_notes: list[dict[str, str]] = Field(default_factory=list)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    match_evidence: str = "title_only"
    score_basis: str = ""
