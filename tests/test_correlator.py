from src.correlator.engine import correlate
from src.parser.classifier import classify


def test_aerospace_leaders_and_government():
    sources, leaders = correlate(classify("Aerospace Engineering, CAD, propulsion, SolidWorks", location_override="CT"))
    ids = {source.id for source in sources}
    assert {"spacex", "rocketlab", "usajobs", "nasa", "dod", "symbotic", "simplify"} <= ids
    assert {"Sikorsky / Lockheed Martin", "Pratt & Whitney / RTX", "Boeing", "NASA"} <= set(leaders)
    assert len(ids) == len(sources)


def test_cs_sources_and_government():
    sources, leaders = correlate(classify("Computer Science cybersecurity JavaScript React Python"))
    assert {"cloudflare", "datadog", "palantir", "ramp", "usajobs", "nasa", "dod"} <= {source.id for source in sources}
    assert "Microsoft" in leaders


def test_unknown_field_still_gets_universal_sources():
    sources, _ = correlate(classify("Unrecognized subject"))
    assert {"usajobs", "nasa", "dod", "simplify"} == {source.id for source in sources}


def test_data_science_profile_routes_to_ml_and_cs_sources():
    profile = classify("B.S. Statistics. Python, pandas, scikit-learn, PyTorch, machine learning, deep learning, SQL")
    assert profile.fields[0] == "data_science"
    sources, leaders = correlate(profile)
    ids = {source.id for source in sources}
    assert {"databricks", "scaleai", "simplify", "usajobs"} <= ids
    assert "NVIDIA" in leaders
    community = next(source for source in sources if source.id == "simplify")
    assert community.category_fields["AI/ML/Data"] == ["data_science"]


def test_every_correlated_source_is_defined():
    from src.config import CORRELATOR
    referenced = set(CORRELATOR["universal"]) | {key for field in CORRELATOR["fields"].values() for key in field["sources"]} \
        | {key for region in CORRELATOR["regional"] for key in region["sources"]}
    assert referenced <= set(CORRELATOR["sources"])
