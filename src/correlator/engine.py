from src.config import COMMUNITY, CORRELATOR
from src.models import Source, UserProfile


def correlate(profile: UserProfile) -> tuple[list[Source], list[str]]:
    source_ids, leaders = [], []
    for field in profile.fields:
        mapping = CORRELATOR["fields"].get(field, {})
        source_ids.extend(mapping.get("sources", []))
        leaders.extend(mapping.get("leaders", []))
    for region in CORRELATOR["regional"]:
        if profile.location in region["states"] and set(profile.fields) & set(region["fields"]):
            source_ids.extend(region["sources"])
            leaders.extend(region["leaders"])
    source_ids.extend(CORRELATOR["universal"])
    sources = [Source(id=key, **CORRELATOR["sources"][key]) for key in dict.fromkeys(source_ids)]
    sources.extend(Source(**source) for source in COMMUNITY)
    return sources, list(dict.fromkeys(leaders))
