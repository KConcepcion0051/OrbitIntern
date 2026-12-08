"""Adapters for USAJobs' public website and genuine RSS/Atom responses."""
from lxml import etree, html


class SourceFetchError(ValueError):
    """A safe, user-facing error without credentials or raw response content."""


def public_search_token(body: bytes) -> str | None:
    try:
        root = html.fromstring(body)
        tokens = root.xpath('//meta[@name="request-verification-token"]/@content')
        if tokens and tokens[0].strip():
            return tokens[0]
        # The site's own client includes the token only when one is supplied.
        # Some anonymous search pages legitimately omit it.
        if root.xpath('//*[@id="search-results"] | //script[contains(@src,"/js/searchmain.js")]'):
            return None
        raise SourceFetchError("The public USAJobs page did not contain its search interface or search token; its format may have changed.")
    except etree.ParserError as exc:
        raise SourceFetchError("USAJobs returned an unreadable search page.") from exc


def rss_rows(body: bytes) -> list[dict]:
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        root = etree.fromstring(body, parser)
        if root.getroottree().docinfo.doctype:
            raise ValueError("DTD not allowed")
        if etree.QName(root).localname not in {"rss", "feed", "RDF"}:
            raise ValueError("Not a feed")
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise SourceFetchError("The government source did not return a valid RSS or Atom job feed.") from exc
    rows = []
    for item in root.xpath('//*[local-name()="item" or local-name()="entry"]'):
        def value(*names):
            for child in item:
                if etree.QName(child).localname.lower() in names:
                    return "".join(child.itertext()).strip()
            return ""
        links = item.xpath('./*[local-name()="link"]')
        url = next((link.get("href") or link.text for link in links if link.get("rel", "alternate") == "alternate"), "")
        rows.append({"title": value("title"), "url": url, "company": value("organization", "agency", "company") or "Federal agency",
            "description": value("description", "summary", "content"), "location": value("location"),
            # A publication date is not an application deadline.
            "deadline": value("expirationdate", "enddate", "closingdate") or None,
            "salary": value("salary", "salarydisplay") or None})
    return rows


def public_rows(payload: dict) -> tuple[list[dict], bool]:
    if not isinstance(payload, dict) or not isinstance(payload.get("Jobs"), list) or not isinstance(payload.get("Pager"), dict):
        raise SourceFetchError("The public USAJobs search response has changed; expected Jobs and Pager fields.")
    rows = []
    for job in payload["Jobs"]:
        if not isinstance(job, dict):
            continue
        rows.append({"title": job.get("Title"), "company": job.get("Agency"), "url": job.get("PositionURI"),
            "location": job.get("LocationDisplay") or job.get("Location"), "deadline": job.get("PositionEndDate"),
            "salary": job.get("SalaryDisplay"), "commitment": job.get("WorkType", ""), "description": ""})
    return rows, payload["Pager"].get("HasNextPage") is True
