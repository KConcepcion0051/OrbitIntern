"""Read-only live manifest audit. Prints source health, never user data."""
import asyncio
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import COMMUNITY, CORRELATOR
from src.fetcher.client import FeedClient
from src.models import Source


async def main():
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as http:
        client = FeedClient(http)
        sources = [Source(id=key, **value) for key, value in CORRELATOR["sources"].items() if value["type"] != "portal"]
        sources.extend(Source(**value) for value in COMMUNITY)
        if len(sys.argv) > 1:
            sources = [source for source in sources if source.id in sys.argv[1:]]
        async def check(source):
            try:
                roles, partial = await client.fetch(source)
                print(f"{source.name}: OK, {len(roles)} internship listings" + (" (page limit)" if partial else ""), flush=True)
                if source.id in client.transports:
                    print('Transport:', client.transports[source.id], flush=True)
            except Exception as exc:
                print(f"{source.name}: {type(exc).__name__}" + (f" HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else f" {str(exc)[:120]}"), flush=True)
        await asyncio.gather(*(check(source) for source in sources))


if __name__ == "__main__":
    asyncio.run(main())
