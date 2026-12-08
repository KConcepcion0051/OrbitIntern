import json
import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
def load_environment(path=None):
    load_dotenv(path or ROOT / ".env", override=False, encoding="utf-8-sig")


load_environment()


def manifest(name: str):
    return json.loads((ROOT / "manifests" / name).read_text(encoding="utf-8"))


FIELDS = manifest("fields.json")
TAXONOMY = manifest("taxonomy.json")
CORRELATOR = manifest("correlator.json")
COMMUNITY = manifest("sources/github_community.json")
USAJOBS = manifest("sources/usajobs.json")

def env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, "").strip() or default))
    except ValueError:
        return default


# After all feeds finish, fetch full public postings for up to this many of the
# best title-only matches (Greenhouse/Lever/Ashby links) to verify they are still
# open and score them on real requirements. Set ORBITINTERN_ENRICH=0 to disable.
ENRICH_LIMIT = env_int("ORBITINTERN_ENRICH", 40)
MAX_UPLOAD = 8 * 1024 * 1024
MAX_REQUEST = MAX_UPLOAD + 128 * 1024
