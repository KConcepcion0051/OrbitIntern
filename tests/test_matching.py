"""Result-quality regressions: ranking direction, relevance, hygiene, and merging."""
from collections import Counter
from datetime import date

import httpx
import pytest

from src.fetcher.book import ListingBook
from src.fetcher.client import FeedClient, scan_events
from src.fetcher.enrich import Enricher, candidates, detail_target
from src.fetcher.normalizer import all_terms_past, listing_key, normalize, parse_terms
from src.fetcher.scoring import score_listing
from src.geo import detect_state, place_info
from src.models import InternshipListing, Source, UserProfile
from src.parser.classifier import classify, detect_degree, extract_skills
from src.taxonomy import title_fields

SIMPLIFY = Source(id="simplify", name="Simplify", type="github", category="Community",
                  category_fields={"Software": ["computer_science"], "Quant": ["finance"]})
ATS = Source(id="acme", name="Acme", type="greenhouse", category="Enterprise", slug="acme")
CS_STUDENT = UserProfile(fields=["computer_science"], degree_level="Bachelor's", graduation_year=2029, location="CT",
                         skills=["python", "java", "javascript", "typescript", "react", "sql", "git", "docker", "aws",
                                 "linux", "html", "css", "flask", "pandas", "node.js"])
FIN_STUDENT = UserProfile(fields=["finance"], degree_level="Bachelor's", location="NY",
                          skills=["excel", "financial modeling", "valuation", "accounting", "python", "statistics"])


def listing(title, description="", company="Acme", locations=("New York, NY",), **extra):
    return InternshipListing(id=title + company + "".join(locations), title=title, company=company, category="Enterprise",
                             location=locations[0] if locations else "Location not listed", locations=list(locations),
                             url="https://jobs.example/" + title.replace(" ", "-"), source_type="greenhouse",
                             source_name=company, description=description, **extra)


def community_row(title, category="Software", **extra):
    return {"title": title, "company_name": "Co", "url": "https://jobs.example/" + title.replace(" ", "-"),
            "locations": ["New York, NY"], "active": True, "category": category, "terms": ["Summer 2099"],
            "degrees": ["Bachelor's"], **extra}


def test_broad_skill_profile_still_scores_a_perfect_fit_highly():
    # The old formula measured how much of the *student's* list a job mentioned,
    # so a well-rounded student capped out near 45%. Requirements coverage fixes that.
    role = score_listing(listing("Frontend Engineer Intern", "You will use React, TypeScript, JavaScript and Git daily."), CS_STUDENT)
    assert role.score >= 80 and role.tier == "strong"
    assert role.matched_keywords == ["git", "javascript", "react", "typescript"]


def test_missing_requirements_lower_the_score_and_are_listed():
    good = score_listing(listing("Software Engineer Intern", "Python, Java, SQL, Git, Docker"), CS_STUDENT)
    weak = score_listing(listing("Software Engineer Intern", "Rust, Go, Kubernetes, Scala, Terraform, Python"), CS_STUDENT)
    assert good.score > weak.score
    assert {"rust", "kubernetes"} <= set(weak.missing_skills)


def test_one_shared_keyword_is_not_full_skill_credit():
    one = score_listing(listing("Software Intern", "Use Git."), CS_STUDENT)
    many = score_listing(listing("Software Intern", "Use Git, Python, Java, React and SQL."), CS_STUDENT)
    assert one.score_breakdown["skills"] < many.score_breakdown["skills"]


def test_title_only_roles_rank_by_field_relevance():
    rows = [community_row("Quantitative Trader Intern", "Quant"), community_row("Software Engineer Intern", "Software")]
    quant, swe = [score_listing(role, FIN_STUDENT) for role in normalize(rows, SIMPLIFY)]
    assert quant.score > swe.score + 15
    assert quant.match_evidence == "title_only"
    assert any(item["text"] == "Finance / quant role" for item in quant.fit_notes)


def test_title_segments_and_generic_words():
    assert title_fields("Product Intern - Physical Trading Cards") == {"finance": 0.6}
    assert title_fields("Intern - Software Engineering")["computer_science"] >= 0.9
    assert title_fields("Embedded Software Engineer Intern") == {"computer_science": 1.0, "electrical": 1.0}
    assert title_fields("mRNA Design Engineer Co-op") == {}
    assert title_fields("Student Trainee (Information Technology)") == {"computer_science": 1.0}


def test_dealbreakers_cost_points():
    base = score_listing(listing("Software Engineer Intern", "Python Java SQL"), CS_STUDENT)
    abroad = score_listing(listing("Software Engineer Intern", "Python Java SQL", locations=("London, UK",)), CS_STUDENT)
    phd = score_listing(listing("Software Engineer Intern", "Python Java SQL", degrees=["PhD"]), CS_STUDENT)
    late = score_listing(listing("Software Engineer Intern", "Python Java SQL", terms=["Summer 2030"]), CS_STUDENT)
    for worse in (abroad, phd, late):
        assert worse.score <= base.score - 10
        assert any(key.startswith("penalty_") for key in worse.score_breakdown)
        assert abs(sum(worse.score_breakdown.values()) - worse.score) <= .51


def test_location_preference_and_display():
    role = score_listing(listing("Software Engineer Intern", "Python", locations=("Paris, France", "Hartford, CT", "Austin, TX")), CS_STUDENT)
    assert role.location == "Hartford, CT +2 more"
    assert {"tone": "good", "text": "In CT"} in role.fit_notes
    assert place_info("Toronto, ON, CA")[3] is True
    assert place_info("San Francisco, CA, US")[0] == {"CA"}
    assert place_info("LA")[0] == {"CA"}


def test_past_terms_closed_and_senior_rows_are_skipped_with_reasons():
    rows = [community_row("Software Engineer Intern", terms=["Summer 2001"]), community_row("Data Intern", active=False),
            community_row("Senior Software Engineer"), community_row("Software Engineer"),
            community_row("Quant Intern", "Quant", terms=["N/A"])]
    stats = Counter()
    roles = normalize(rows, SIMPLIFY, stats)
    assert [role.title for role in roles] == ["Software Engineer", "Quant Intern"]
    assert stats["past_term"] == 1 and stats["closed"] == 1 and stats["not_internship"] == 1
    assert roles[0].feed_fields == ["computer_science"] and roles[1].feed_fields == ["finance"]


def test_term_parsing():
    assert parse_terms(["Summer 2027", "N/A"], "Turbomachinery Intern Fall '27") == ["Summer 2027", "Fall 2027"]
    assert all_terms_past(["Summer 2026", "Fall 2026"], date(2026, 12, 8))
    assert not all_terms_past(["Fall 2026", "Winter 2027"], date(2026, 12, 8))
    assert not all_terms_past([], date(2026, 12, 8))


def test_multi_location_and_cross_feed_duplicates_merge():
    book = ListingBook(CS_STUDENT)
    first = listing("Software Engineer, Internship", "Python Java", company="Palantir", locations=("Denver, CO",))
    second = listing("Software Engineer Intern", "Python Java", company="Palantir Technologies", locations=("New York, NY",))
    community = normalize([{**community_row("Software Engineer Intern - Summer 2099"), "company_name": "Palantir",
                            "degrees": ["Bachelor's"]}], SIMPLIFY)[0]
    assert book.add(first)[0] == "role_found"
    kind, merged = book.add(second)
    assert kind == "role_updated" and merged.id == first.id
    kind, merged = book.add(community)
    assert merged.locations == ["Denver, CO", "New York, NY"]
    assert merged.description == "Python Java" and merged.degrees == ["Bachelor's"]
    assert len(book.values()) == 1 and book.merged == 2
    assert listing_key("Rocket Lab USA", "Propulsion Intern Summer 2027") == listing_key("Rocket Lab", "Propulsion Internship")


def test_parser_edge_cases():
    profile = classify("Morgantown, West Virginia\nB.S. Computer Science, West Virginia University, May 2028\n"
                       "Skills: Python, MS Excel, MS Office\nWorked with PhD students on research")
    assert (profile.degree_level, profile.location, profile.graduation_year) == ("Bachelor's", "WV", 2028)
    assert detect_degree("Ph.D. in Physics, 2029") == "Doctorate"
    assert detect_degree("Master of Science in Data Science\nBachelor of Science") == "Master's"
    assert detect_state("Washington, D.C.") == "DC"
    skills = extract_skills("Languages: Python, C, Go and R. R&D team. Section C. Node.js, Postgres, scikit-learn")
    assert {"c", "go", "r", "node.js", "postgresql", "scikit-learn", "python"} <= set(skills)
    assert "c" not in extract_skills("We value C-level thinking in Section C.")
    assert "go" not in extract_skills("Ready to go the extra mile")
    assert "data_science" in classify("pandas numpy scikit-learn PyTorch machine learning deep learning statistics").fields


async def test_enrichment_scores_open_postings_and_removes_closed_ones(monkeypatch):
    monkeypatch.setattr("src.fetcher.client.ENRICH_LIMIT", 5)
    monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    feed = [community_row("Software Engineer Intern A", url="https://job-boards.greenhouse.io/acme/jobs/1"),
            community_row("Software Engineer Intern B", url="https://job-boards.greenhouse.io/acme/jobs/2"),
            community_row("Software Engineer Intern C", url="https://careers.example/apply/3")]

    async def handle(request):
        if request.url.host == "feed.example":
            return httpx.Response(200, json=feed)
        if request.url.path.endswith("/jobs/1"):
            return httpx.Response(200, json={"title": "Software Engineer Intern A", "content": "&lt;p&gt;Python, Java, React&lt;/p&gt;",
                                             "location": {"name": "New York, NY"}})
        return httpx.Response(404)

    source = SIMPLIFY.model_copy(update={"url": "https://feed.example/listings.json"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        events = [event async for event in scan_events(CS_STUDENT, [source], [], client)]
    removed = [event for event in events if event["event"] == "role_removed"]
    updated = [event for event in events if event["event"] == "role_updated"]
    assert len(removed) == 1
    assert updated[-1]["title"].endswith(" A") and updated[-1]["verified_open"]
    assert updated[-1]["match_evidence"] == "title_and_description"
    assert updated[-1]["matched_keywords"] == ["java", "python", "react"]
    digest = events[-1]["graphical_abstract"]
    assert digest["active_openings"] == 2 and digest["enrichment"]["closed"] == 1


def test_enrichment_targets_only_known_public_boards():
    assert detail_target("https://job-boards.greenhouse.io/doordashusa/jobs/7848317") == ("greenhouse", "doordashusa", "7848317")
    assert detail_target("https://jobs.lever.co/acme/3b6d3dfe-5e49-41c9-98a5-f732fa63fdf4/apply")[0] == "lever"
    assert detail_target("https://jobs.ashbyhq.com/Etched/5f1f5739-3b58-467c-b351-ff183c94d96d/application")[1] == "Etched"
    assert detail_target("https://acme.wd1.myworkdayjobs.com/x/job/y") is None
    low = score_listing(listing("Chef Intern", locations=("London, UK",)), CS_STUDENT)
    low.match_evidence, low.url = "title_only", "https://job-boards.greenhouse.io/a/jobs/1"
    assert candidates([low], 10) == []


@pytest.mark.parametrize("status", [500, 403])
async def test_enrichment_errors_are_not_treated_as_closed(status):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(status))) as client:
        role = listing("Software Intern")
        role.url = "https://job-boards.greenhouse.io/acme/jobs/9"
        state, _ = await Enricher(FeedClient(client)).check(role)
    assert state == "unknown"
